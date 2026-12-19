"""Project-scoped editing Agent. Tools and state belong exclusively to this package."""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path

from . import AGENT_ID, AGENT_VERSION
from .contract import EditError, file_digest, local_file, number, validate_plan
from .entrypoints import runtime_entry
from .gemini import Gemini
from .media import Media
from .storage import write_json


def isolated_tts_command(python: Path, *arguments) -> list[str]:
    # Python 3.14's host PYTHONPATH must never enter the voice engine's Python 3.10.
    return [str(python), "-I", "-B", *[str(value) for value in arguments]]


def resolve_tts_runtime(runtime: Path) -> tuple[Path, Path]:
    """Use the build's layout, never another installation's voice engine."""
    root = Path(runtime).resolve()
    if root.name == "r" and root.parent.name == "b":
        voice = root / "v"
    elif root.name == "runtime_local":
        voice = root / "voice_clone_indextts1" / "index-tts"
    else:
        raise EditError(f"自动剪辑语音运行目录不符合安装布局：{root}")
    return voice, voice / "python310/python.exe"


def split_script(text: str) -> list[dict]:
    if not isinstance(text, str) or not text.strip():
        raise EditError("请填写最终稿。")
    # Keep supplied text verbatim within each paragraph; no LLM rewrites the final script.
    paragraphs = [line.strip() for line in text.splitlines() if line.strip()]
    chunks = []
    for paragraph in paragraphs:
        sentences = re.findall(r"[^。！？!?]+[。！？!?]*|[。！？!?]+", paragraph)
        current = ""
        for sentence in sentences:
            if current and len(current) + len(sentence) > 100:
                chunks.append(current); current = ""
            current += sentence
        if current:
            chunks.append(current)
    if "".join(chunks) != "".join(paragraphs):
        raise EditError("最终稿分段没有完整保留文字。")
    return [{"id": f"n-{i + 1}", "text": text} for i, text in enumerate(chunks)]


def allocate_shots(candidates: list[dict], duration: float, fps: int, prefix: str, reason: str) -> list[dict]:
    if not candidates:
        raise EditError("当前段落没有获得有效镜头。")
    wanted = round(duration * fps)
    starts = [math.ceil(scene["start"] * fps - 1e-6) for scene in candidates]
    capacities = [math.floor(scene["end"] * fps + 1e-6) - start for scene, start in zip(candidates, starts)]
    if min(capacities) < 1 or sum(capacities) < wanted or wanted < len(candidates):
        raise EditError("选中的镜头无法覆盖实际配音时长，剪辑计划需要重新安排。")
    allocations, remaining = [], wanted
    weights = [scene.get("weight", 1) for scene in candidates]
    for i, capacity in enumerate(capacities):
        # Split the budget over the proposed shots, without freezing frames, looping,
        # speeding up voices or inventing source duration to hide insufficient footage.
        needed = max(1, remaining - sum(capacities[i + 1:]))
        allocation = min(capacity, remaining - (len(capacities) - i - 1), max(needed, round(remaining * weights[i] / sum(weights[i:]))))
        allocations.append(allocation); remaining -= allocation
    if remaining:
        raise EditError("镜头时长分配未闭合。")
    return [{"id": f"{prefix}-{i}", "sourceId": scene["sourceId"], "in": start / fps, "out": (start + count) / fps,
             "evidence": reason, "evidenceId": scene.get("parentEvidenceId", scene["id"]), "evidenceEnd": scene["end"], "confidence": scene["confidence"]}
            for i, (scene, start, count) in enumerate(zip(candidates, starts, allocations))]


class EditingAgent:
    def __init__(self, media: Media, model: Gemini, tts_runtime: Path, tts_python: Path, *, analysis_model: Gemini | None = None,
                 planning_model: Gemini | None = None, progress=lambda *args: None, runtime: Path | None = None):
        self.media, self.model = media, model
        self.analysis_model = analysis_model or model
        self.planning_model = planning_model or model
        self.tts_runtime, self.tts_python = tts_runtime, tts_python
        self.progress = progress
        self.runtime = Path(runtime).resolve() if runtime is not None else None

    def synthesize(self, segments: list[dict], reference: Path, directory: Path) -> list[dict]:
        local_file(str(self.tts_python), "自动剪辑内置配音程序")
        directory.mkdir(parents=True, exist_ok=True)
        copied_reference = directory / ("reference" + reference.suffix)
        if not copied_reference.is_file():
            shutil.copyfile(reference, copied_reference)
        request = directory / "request.json"
        request.write_text(json.dumps({"reference": str(copied_reference), "segments": segments}, ensure_ascii=False), encoding="utf-8")
        environment = {k: v for k, v in os.environ.items() if not k.startswith(("SHUYING_TTS_", "SHUYING_INDEXTTS"))}
        environment.update(PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
        command = isolated_tts_command(self.tts_python, runtime_entry("tts_runner"), "--runtime", self.tts_runtime, "--request", request)
        existing = directory / "voice-result.json"
        if existing.is_file():
            try:
                cached = json.loads(existing.read_text(encoding="utf-8"))["segments"]
                if not isinstance(cached, list) or not all(isinstance(r, dict) for r in cached):
                    raise EditError("已保存的配音记录已损坏，原记录已保留，未重新生成配音。")
                if [r.get("id") for r in cached] != [s["id"] for s in segments] or [r.get("text") for r in cached] != [s["text"] for s in segments]:
                    raise EditError("已保存的配音与当前文案不一致，原记录已保留，未重新生成配音。")
                for item in cached:
                    info = self.media.probe(local_file(item["path"], "配音"))
                    if not info["audio"] or abs(info["duration"] - item["duration"]) > .01:
                        raise EditError("已保存的配音文件检查未通过，不能续用。")
                return cached
            except EditError:
                raise
            except (OSError, KeyError, TypeError, ValueError):
                raise EditError("已保存的配音记录已损坏，原记录已保留，未重新生成配音。") from None
        with (directory / "process.log").open("a", encoding="utf-8") as log:
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                       env=environment, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            for line in iter(process.stdout.readline, b""):
                text = line.decode("utf-8", "replace"); log.write(text); log.flush()
                if text.startswith("__AUTO_EDIT_TTS__"):
                    event = json.loads(text[len("__AUTO_EDIT_TTS__"):])
                    if event["type"] == "segment":
                        self.progress("voice", f"生成第 {event['index'] + 1} / {event['total']} 段配音", event["index"] / event["total"])
            process.wait()
        result_file = directory / "voice-result.json"
        if process.returncode or not result_file.is_file():
            raise EditError("本次解说配音未完成，独立配音记录已保留。")
        result = json.loads(result_file.read_text(encoding="utf-8"))["segments"]
        if [r["id"] for r in result] != [s["id"] for s in segments] or [r["text"] for r in result] != [s["text"] for s in segments]:
            raise EditError("配音段落与最终稿不一致。")
        for item in result:
            info = self.media.probe(local_file(item["path"], "配音"))
            if not info["audio"] or abs(info["duration"] - item["duration"]) > .01:
                raise EditError("配音文件检查未通过。")
        return result

    def _load_checkpoint(self, directory: Path, signature: str) -> dict | None:
        checkpoint = directory / "checkpoint.json"
        if not checkpoint.is_file():
            return None
        try:
            data = json.loads(checkpoint.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise EditError("剪辑断点记录已损坏，请新建任务；原记录已保留。") from None
        if not isinstance(data, dict) or data.get("signature") != signature or data.get("stage") not in ("voice", "captions", "analysis", "planning"):
            raise EditError("剪辑断点与当前素材或处理版本不一致，请新建任务。")
        return data

    def _save_checkpoint(self, directory: Path, signature: str, stage: str):
        write_json(directory / "checkpoint.json", {"signature": signature, "stage": stage})

    def _ensure_resume_directory(self, directory: Path):
        marker = directory / "resume-source.json"
        if directory.exists():
            if not marker.is_file():
                raise EditError("自动剪辑项目目录已有未登记材料，拒绝覆盖。")
        else:
            directory.mkdir(parents=True, exist_ok=False)

    def align_audio(self, segments: list[dict], source: Path, directory: Path) -> list[dict]:
        self._ensure_resume_directory(directory)
        audio = directory / "imported.wav"
        # Decode the entire imported recording once; all later cuts use this exact sample clock.
        self.media.ff("-i", source, "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", audio)
        duration = self.media.probe(audio)["duration"]
        proxy = directory / "alignment.m4a"
        self.media.ff("-i", audio, "-c:a", "aac", "-b:a", "64k", proxy)
        from .audio_alignment import boundaries as word_boundaries
        boundaries = word_boundaries(self, segments, audio, directory, duration)
        result = []
        for i, (segment, start, end) in enumerate(zip(segments, boundaries, boundaries[1:])):
            if end <= start:
                raise EditError("导入配音分段时长无效。")
            path = directory / f"speech-{i:04}.wav"
            info = self.media.audio_clip(audio, path, start, end - start)
            result.append({**segment, "path": str(path), "duration": info["duration"], "importedIn": start, "importedOut": end})
        (directory / "alignment.json").write_text(json.dumps({"audio": str(audio), "sha256": file_digest(audio), "segments": result}, ensure_ascii=False, indent=2), encoding="utf-8")
        return result

    def analyze(self, sources: list[dict], directory: Path, *, preferences=None) -> list[dict]:
        from .evidence import analyze_sources
        current = self.model
        self.model = self.analysis_model
        try:
            return analyze_sources(self, sources, directory, preferences=preferences if preferences is not None else getattr(self, "analysis_preferences", None))
        finally:
            self.model = current

    def compose(self, segments: list[dict], scenes: list[dict], original_mode: str, ratio: int, fps: int, *, requests=(), sources=(), timeline=(), output=None, preferences=None, opening_original="auto") -> dict:
        from .composition import compose_blocks
        current = self.model
        self.model = self.planning_model
        try:
            return compose_blocks(self, segments, scenes, original_mode, ratio, fps, requests=requests, sources=sources, timeline=timeline, output=output, preferences=preferences if preferences is not None else getattr(self, "analysis_preferences", None), opening_original=opening_original)
        finally:
            self.model = current

    def generate(self, form: dict, directory: Path, reference: Path | None = None) -> dict:
        form = copy.deepcopy(form)
        if form.get("voiceMode") not in ("library", "audio"):
            raise EditError("请选择使用参考声音或导入配音。")
        if (form.get("originalMode") not in ("highlight", "none") or
                type(form.get("ratio")) is not int or not 1 <= form["ratio"] <= 50):
            raise EditError("原声安排或时长占比无效。")
        from .contract import OPENING_ORIGINAL_MODES
        opening_original = form.get("openingOriginal", "auto")
        if opening_original not in OPENING_ORIGINAL_MODES:
            raise EditError("开头原声设置无效，请重新选择。")
        if opening_original == "before-first" and form.get("originalMode") == "none":
            raise EditError("纯解说不能保留开头原声，请先选择穿插原片。")
        from .preferences import normalize_preferences
        preferences = normalize_preferences(form.get("analysisPreferences"))
        self.analysis_preferences = preferences
        from .script import parse_script
        segments, original_requests = parse_script(form.get("script"), split_script)
        if not isinstance(form.get("videos"), list) or not form["videos"]:
            raise EditError("请添加原片。")
        self._ensure_resume_directory(directory)
        sources, paths = [], set()
        for i, value in enumerate(form["videos"]):
            path = local_file(value.get("path"), "原片")
            if str(path).casefold() in paths:
                raise EditError("原片重复，请检查素材列表。")
            paths.add(str(path).casefold())
            info = self.media.probe(path)
            if not info["video"]:
                raise EditError("所选原片没有视频画面。")
            sources.append({"id": f"episode-{i + 1}", "episodeId": i + 1, "name": path.name, "path": str(path), "sha256": file_digest(path), **info})
        from .originals import explicit_range
        for request in original_requests:
            explicit_range(request, sources, sources[0]["fps"])
        self.model.verify_model()
        self.progress("voice", "准备解说配音", 0)
        source_signature = hashlib.sha256(json.dumps({"sources": [(s["id"], s["sha256"], s["duration"], s["width"], s["height"], s["fps"]) for s in sources],
            "script": segments, "originalRequests": original_requests, "voiceMode": form["voiceMode"],
            "reference": file_digest(local_file(str(reference), "参考声音")) if form["voiceMode"] == "library" else file_digest(local_file(form.get("audio", {}).get("path"), "导入配音")),
            "model": self.model.model, "analysisModel": self.analysis_model.model, "planningModel": self.planning_model.model,
            "preferences": preferences, "ratio": form["ratio"], "originalMode": form["originalMode"],
            "openingOriginal": opening_original}, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        cached = self._load_checkpoint(directory, source_signature)
        resume = cached is not None
        cached_stage = cached.get("stage") if cached else None
        voice_dir = directory / "voice"
        if resume and cached_stage in ("voice", "captions", "analysis", "planning"):
            result_path = voice_dir / ("alignment.json" if form["voiceMode"] == "audio" else "voice-result.json")
            if result_path.is_file():
                try:
                    saved = json.loads(result_path.read_text(encoding="utf-8"))
                    voices = saved["segments"]
                    if not isinstance(voices, list) or not all(isinstance(v, dict) for v in voices):
                        raise EditError("续跑配音记录已损坏，原记录已保留，未重新生成配音。")
                    if [v.get("id") for v in voices] != [s["id"] for s in segments] or [v.get("text") for v in voices] != [s["text"] for s in segments]:
                        raise EditError("续跑配音与原始文案不一致。")
                    for voice in voices:
                        info = self.media.probe(local_file(voice["path"], "配音"))
                        if not info["audio"] or abs(info["duration"] - voice["duration"]) > .01:
                            raise EditError("续跑配音文件检查未通过。")
                except EditError:
                    raise
                except (OSError, KeyError, TypeError, ValueError):
                    raise EditError("续跑配音记录已损坏，原记录已保留，未重新生成配音。") from None
            else:
                raise EditError("剪辑断点标记配音已完成，但配音记录缺失，未重新生成配音。")
        else:
            voices = None
        if voices is None:
            voices = self.align_audio(segments, local_file(form.get("audio", {}).get("path"), "导入配音"), voice_dir) if form["voiceMode"] == "audio" else self.synthesize(segments, local_file(str(reference), "参考声音"), voice_dir)
        self._save_checkpoint(directory, source_signature, "voice")
        from .captions import normalize_caption_animation, normalize_caption_style
        from .contract import CAPTION_ANIMATIONS, CAPTION_PRESETS
        # Keep the delivery clock tied to the first source's measured frame
        # rate. The source signature already includes this value, so changing
        # media parameters invalidates old checkpoints instead of reusing them.
        source_fps = sources[0].get("fps")
        if not isinstance(source_fps, (int, float)) or not math.isfinite(source_fps) or source_fps <= 0:
            raise EditError("原片帧率无效，无法生成剪辑计划。")
        output = {"width": 1280 if sources[0]["width"] >= sources[0]["height"] else 720,
                  "height": 720 if sources[0]["width"] >= sources[0]["height"] else 1280,
                  "fps": source_fps}
        output["openingOriginal"] = opening_original
        # The desktop form always sends the selected preset. Keep the legacy
        # direct API shape unchanged when callers omit the optional field;
        # render/export still use the standard preset when it is absent.
        if form.get("captionPreset") is not None:
            if form.get("captionPreset") not in CAPTION_PRESETS:
                raise EditError("花字方案无效，请重新选择花字方案。")
            output["captionPreset"] = form["captionPreset"]
        if form.get("captionStyle") is not None:
            output["captionStyle"] = normalize_caption_style(form.get("captionStyle"))
        if form.get("captionAnimation") is not None:
            if form.get("captionAnimation") not in CAPTION_ANIMATIONS:
                raise EditError("字幕动画无效，请重新选择字幕动画。")
            output["captionAnimation"] = normalize_caption_animation(form.get("captionAnimation"))
        from .captions import prepare_captions
        spoken = {"sources": sources, "blocks": [{"id": voice["id"], "text": voice["text"], "kind": "narration", "start": 0,
                  "end": math.ceil(voice["duration"] * output["fps"] - 1e-6) / output["fps"], "audio": {"path": voice["path"], "duration": voice["duration"]}, "shots": []} for voice in voices]}
        prepare_captions(self.media, self.model, spoken, directory / "voice-captions", progress=self.progress)
        self._save_checkpoint(directory, source_signature, "captions")
        voices = [{**voice, "captions": block["captions"]} for voice, block in zip(voices, spoken["blocks"])]
        if (directory / "joint-draft-handoff.json").is_file():
            if original_requests:
                raise EditError("接续草稿不能混入新的固定原声要求。")
            from .joint_handoff import load_handoff
            handoff_voices = [{**voice, "duration": math.ceil(voice["duration"] * output["fps"] - 1e-6) / output["fps"]}
                              for voice in voices]
            _, scenes = load_handoff(directory, voices=handoff_voices, sources=sources, fps=output["fps"],
                ratio=form["ratio"], automatic=form["originalMode"] != "none", timeline=(), output=output,
                opening_original=opening_original)
        else:
            scenes = self.analyze(sources, directory / "source-evidence")
        self._save_checkpoint(directory, source_signature, "analysis")
        self.progress("planning", "按人物、动作和实际解说位置安排镜头", 0)
        self.grounding_directory = directory / "grounding-evidence"
        try:
            composition = self.compose(voices, scenes, form["originalMode"], form["ratio"], output["fps"], requests=original_requests, sources=sources, output=output, opening_original=opening_original)
        finally:
            del self.grounding_directory
        self._save_checkpoint(directory, source_signature, "planning")
        agent_meta = {"id": AGENT_ID, "version": AGENT_VERSION, "model": self.model.model}
        if self.analysis_model.model != self.model.model:
            agent_meta["analysisModel"] = self.analysis_model.model
        if self.planning_model.model != self.model.model:
            agent_meta["planningModel"] = self.planning_model.model
        plan = validate_plan({"schemaVersion": 1, "id": uuid.uuid4().hex, "title": form.get("title", "自动剪辑"),
                              "agent": agent_meta,
                              "sources": sources, "blocks": composition["blocks"], "sequenceReview": composition["sequenceReview"],
                              "output": output, "scenes": scenes, "originalRequests": original_requests}, ready=True)
        from .sequence_review import verify_binding
        verify_binding(plan, composition["sequenceReview"])
        plan.update(previewPath=composition["sequenceReview"]["previewPath"], previewStale=False)
        (directory / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        return plan


