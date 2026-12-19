# -*- coding: utf-8 -*-
"""Audio-first subtitle transcription with OCR evidence and optional roles."""

from __future__ import annotations

import base64
import concurrent.futures
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import unicodedata
from pathlib import Path

from .ffmpeg_input_path import ffmpeg_safe_input_path
from .narration_detection import is_likely_narration_or_commentary_text
from .subtitle_audio_fusion_core import (
    SUBTITLE_AUDIO_FUSION_VERSION,
    apply_subtitle_audio_fusion_results,
    build_subtitle_audio_fusion_cache_key,
    build_subtitle_audio_gap_segments,
    build_subtitle_audio_groups,
    build_subtitle_audio_slots,
    filter_subtitle_audio_fusion_results,
    is_subtitle_audio_gap_slot,
    normalize_subtitle_audio_fusion_result,
    split_subtitle_audio_group,
)
from .output_length_budget import subtitle_compact_json_output_plan
from .role_name_normalization import (
    canonicalize_role_name,
    canonicalize_text_role_names,
    dedupe_role_candidates,
)


BASE_DIR = Path(".")
AI_SETTINGS_PATH = None
_deps = {}


def configure_subtitle_dialogue_audio_fusion_dependencies(**deps):
    global BASE_DIR, AI_SETTINGS_PATH
    _deps.update(deps)
    BASE_DIR = Path(deps.get("BASE_DIR", BASE_DIR))
    AI_SETTINGS_PATH = deps.get("AI_SETTINGS_PATH", AI_SETTINGS_PATH)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle audio fusion dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_ffmpeg_worker_threads(*args, **kwargs):
    return _dep("get_ffmpeg_worker_threads")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


def _env_bool(name, default=True):
    value = str(os.environ.get(name, "") or "").strip().lower()
    if not value:
        return bool(default)
    if value in {"0", "false", "off", "no", "disabled"}:
        return False
    if value in {"1", "true", "on", "yes", "enabled"}:
        return True
    return bool(default)


def _env_int(name, default, minimum, maximum):
    try:
        value = int(float(os.environ.get(name, "") or default))
    except (TypeError, ValueError):
        value = int(default)
    return max(int(minimum), min(int(maximum), value))


def _env_float(name, default, minimum, maximum):
    try:
        value = float(os.environ.get(name, "") or default)
    except (TypeError, ValueError):
        value = float(default)
    return max(float(minimum), min(float(maximum), value))


def _clock(seconds):
    seconds = max(float(seconds or 0.0), 0.0)
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    remainder = seconds % 60
    return f"{hours:02d}:{minutes:02d}:{remainder:06.3f}"


def _subtitle_audio_fusion_response_shape(group, role_context=None, *, mark_dialogue=False):
    """Concrete maximum accepted JSON payload for the current audio group."""

    roles = [str(item or "").strip() for item in (role_context or {}).get("roles", [])]
    # ``normalize_subtitle_audio_fusion_speaker`` accepts at most sixteen
    # characters. This parser boundary is the response format, not a token
    # setting, and leaves room for a role absent from the current hints.
    speaker_chars = max([16, *[len(role) for role in roles if role]])
    segments = []
    for slot in (group or {}).get("slots", []) or []:
        original = str((slot or {}).get("original_text") or "").strip()
        text_chars = 70 if is_subtitle_audio_gap_slot(slot) else max(len(original) * 4 + 20, 80)
        item = {
            "id": str((slot or {}).get("slot_id") or ""),
            "text": "x" * text_chars,
            "confidence": "medium",
        }
        if mark_dialogue:
            item.update(
                {
                    "kind": "narration",
                    "speaker": "x" * speaker_chars,
                    "speaker_id": "S20",
                }
            )
        segments.append(item)
    return {"clip_id": str((group or {}).get("clip_id") or ""), "segments": segments}


def _subtitle_audio_fusion_response_format(group, role_context=None, *, mark_dialogue=False):
    shape = _subtitle_audio_fusion_response_shape(
        group,
        role_context,
        mark_dialogue=mark_dialogue,
    )
    segments = list(shape["segments"])
    text_chars = max([len(item["text"]) for item in segments] or [1])
    speaker_chars = max([len(item.get("speaker", "")) for item in segments] or [1])
    properties = {
        "id": {"type": "string"},
        "text": {"type": "string", "maxLength": text_chars},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
    }
    required = ["id", "text", "confidence"]
    if mark_dialogue:
        properties.update(
            {
                "kind": {"type": "string", "enum": ["dialogue", "narration", "other"]},
                "speaker": {"type": "string", "maxLength": speaker_chars},
                "speaker_id": {"type": "string", "maxLength": len("S20")},
            }
        )
        required.extend(("kind", "speaker", "speaker_id"))
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "subtitle_audio_fusion",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["clip_id", "segments"],
                "properties": {
                    "clip_id": {"type": "string"},
                    "segments": {
                        "type": "array",
                        "minItems": len(segments),
                        "maxItems": len(segments),
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": required,
                            "properties": properties,
                        },
                    },
                },
            },
        },
    }


def _subtitle_audio_role_resolution_response_shape(slots, result_map=None, role_context=None):
    roles = [str(item or "").strip() for item in (role_context or {}).get("roles", [])]
    roles.extend(
        str((item or {}).get("speaker") or "").strip()
        for item in (result_map or {}).values()
        if isinstance(item, dict)
    )
    speaker_chars = max([16, *[len(role) for role in roles if role]])
    return {
        "segments": [
            {
                "id": str((slot or {}).get("slot_id") or ""),
                "speaker": "x" * speaker_chars,
                "confidence": "medium",
            }
            for slot in slots or []
        ]
    }


def _subtitle_audio_role_resolution_response_format(slots, result_map=None, role_context=None):
    shape = _subtitle_audio_role_resolution_response_shape(slots, result_map, role_context)
    segments = list(shape["segments"])
    speaker_chars = max([len(item["speaker"]) for item in segments] or [1])
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "subtitle_audio_role_resolution",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["segments"],
                "properties": {
                    "segments": {
                        "type": "array",
                        "minItems": len(segments),
                        "maxItems": len(segments),
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["id", "speaker", "confidence"],
                            "properties": {
                                "id": {"type": "string"},
                                "speaker": {"type": "string", "maxLength": speaker_chars},
                                "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                            },
                        },
                    }
                },
            },
        },
    }


class SubtitleDialogueAudioFusionMixin:
    def get_subtitle_audio_fusion_model(self):
        selected_model = ""
        try:
            selected_model = self.dialogue_model_var.get().strip()
        except Exception:
            selected_model = ""
        try:
            route = self.resolve_subtitle_audio_fusion_route(selected_model)
            model = str((route or {}).get("model") or "").strip()
            if model:
                return model
        except Exception as error:
            try:
                self.append_backend_log(
                    f"字幕原声定稿路由未就绪，将检查普通 AI 路由：{redact_ai_secret(str(error))[:180]}",
                    level="WARN",
                )
            except Exception:
                pass
        try:
            self.ai_api_settings = self.ai_api.load()
            provider = self.get_active_ai_provider_settings()
            if not provider.get("api_key"):
                return ""
            if provider.get("api_type") != "litellm" and not provider.get("base_url"):
                return ""
            return self.resolve_ai_runtime_model(selected_model, provider)
        except Exception:
            return ""

    def is_subtitle_audio_fusion_enabled(self):
        return _env_bool("SHUYING_SUBTITLE_AUDIO_FUSION", True)

    def get_subtitle_audio_fusion_workers(self):
        return _env_int("SHUYING_SUBTITLE_AUDIO_FUSION_WORKERS", 3, 1, 4)

    def get_subtitle_audio_fusion_group_seconds(self):
        return _env_float("SHUYING_SUBTITLE_AUDIO_FUSION_SECONDS", 120.0, 20.0, 180.0)

    def get_subtitle_audio_fusion_group_slots(self):
        return _env_int("SHUYING_SUBTITLE_AUDIO_FUSION_SLOTS", 72, 8, 120)

    def is_subtitle_audio_gap_fill_enabled(self):
        return _env_bool("SHUYING_SUBTITLE_AUDIO_GAP_FILL", True)

    def get_subtitle_audio_gap_threshold_seconds(self):
        return _env_float("SHUYING_SUBTITLE_AUDIO_GAP_THRESHOLD", 1.35, 0.6, 5.0)

    def is_subtitle_audio_role_resolution_enabled(self):
        return _env_bool("SHUYING_SUBTITLE_AUDIO_ROLE_RESOLUTION", True)

    def get_subtitle_audio_fusion_cache_dir(self):
        cache_dir = BASE_DIR / "cache" / "subtitle_audio_fusion"
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir

    def resolve_subtitle_audio_fusion_route(self, selected_model):
        selected_model = str(selected_model or "").strip()
        dedicated_resolver = getattr(self, "resolve_video_copywriting_audio_calibration_route", None)
        if callable(dedicated_resolver):
            try:
                route = dedicated_resolver(selected_model)
            except Exception:
                route = None
            if isinstance(route, dict) and str(route.get("model") or "").strip():
                return route
        try:
            provider_key, provider = self.ai_api.get_provider()
        except Exception as error:
            raise RuntimeError(f"无法读取当前 AI 音频路由：{error}") from error
        provider = provider if isinstance(provider, dict) else {}
        model = selected_model or str(provider.get("model") or "").strip()
        if not model and hasattr(self.ai_api, "resolve_request_model"):
            try:
                model = str(self.ai_api.resolve_request_model(provider) or "").strip()
            except Exception:
                model = ""
        if not model:
            for option_key in ("model_options", "available_model_options", "vision_model_options"):
                options = provider.get(option_key) or []
                if isinstance(options, str):
                    options = [
                        item.strip()
                        for item in options.replace("，", ",").replace("；", ";").replace("\n", ",").split(",")
                        if item.strip()
                    ]
                if not isinstance(options, (list, tuple)):
                    continue
                model = next((str(item).strip() for item in options if str(item).strip()), "")
                if model:
                    break
        if not model:
            raise RuntimeError("当前没有可用于原声定稿的模型")
        if not str(provider.get("api_key") or "").strip():
            raise RuntimeError("当前 AI 路由没有 API 令牌")
        if provider.get("api_type") != "litellm" and not str(provider.get("base_url") or "").strip():
            raise RuntimeError("当前 AI 路由没有接口地址")
        return {
            "provider_key": provider_key,
            "provider_label": str(provider.get("label") or provider.get("name") or provider_key),
            "model": model,
        }

    def load_subtitle_audio_fusion_cache(self, video_path, route, group):
        cache_key = build_subtitle_audio_fusion_cache_key(video_path, route, group)
        path = self.get_subtitle_audio_fusion_cache_dir() / f"{cache_key}.json"
        try:
            if not path.exists() or time.time() - path.stat().st_mtime > 24 * 60 * 60:
                return None
            payload = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError, TypeError):
            return None
        if payload.get("version") != SUBTITLE_AUDIO_FUSION_VERSION:
            return None
        expected_ids = {str(slot.get("slot_id")) for slot in group.get("slots") or []}
        results = payload.get("results") if isinstance(payload.get("results"), dict) else {}
        if not expected_ids or set(results) != expected_ids:
            return None
        return results

    def save_subtitle_audio_fusion_cache(self, video_path, route, group, results):
        cache_key = build_subtitle_audio_fusion_cache_key(video_path, route, group)
        path = self.get_subtitle_audio_fusion_cache_dir() / f"{cache_key}.json"
        payload = {
            "version": SUBTITLE_AUDIO_FUSION_VERSION,
            "saved_at": time.time(),
            "clip_id": group.get("clip_id"),
            "results": results,
        }
        try:
            path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        except OSError:
            pass

    def extract_subtitle_audio_fusion_slice(self, video_path, group):
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg:
            raise RuntimeError("未找到 ffmpeg，无法切出原声音频")
        start = max(float(group.get("start", 0.0) or 0.0), 0.0)
        end = max(float(group.get("end", start) or start), start + 0.6)
        temp_dir = Path(tempfile.gettempdir()) / "cineflow_subtitle_audio_fusion"
        temp_dir.mkdir(parents=True, exist_ok=True)
        safe_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(group.get("clip_id") or "clip"))
        wav_path = temp_dir / f"{safe_id}_{threading.get_ident()}_{time.time_ns()}.wav"
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        with ffmpeg_safe_input_path(video_path, allow_copy=False) as ffmpeg_video_path:
            command = [
                str(ffmpeg),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{start:.3f}",
                "-t",
                f"{end - start:.3f}",
                "-i",
                ffmpeg_video_path,
                "-vn",
                "-threads",
                str(get_ffmpeg_worker_threads()),
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                str(wav_path),
            ]
            result = self.run_subtitle_aux_process(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                creationflags=creationflags,
                timeout=max(120, min(900, int((end - start) * 3 + 90))),
            )
        if result.returncode != 0 or not wav_path.exists() or wav_path.stat().st_size <= 0:
            detail = str(result.stderr or result.stdout or "").strip()[:240]
            raise RuntimeError(f"原声音频切片失败{f'：{detail}' if detail else ''}")
        return wav_path

    def build_subtitle_audio_fusion_messages(self, wav_path, group, role_context=None, mark_dialogue=False):
        slot_lines = []
        for slot in group.get("slots") or []:
            if is_subtitle_audio_gap_slot(slot):
                slot_lines.append(
                    f"{slot.get('slot_id')} | [{_clock(slot.get('start'))} -> {_clock(slot.get('end'))}] | "
                    "OCR=【疑似漏识别空档：如果这段有清楚硬字幕/人物对白，请补一条逐字原话；没有就返回空字符串】"
                )
            else:
                slot_lines.append(
                    f"{slot.get('slot_id')} | [{_clock(slot.get('start'))} -> {_clock(slot.get('end'))}] | OCR={slot.get('original_text', '')}"
                )
        roles = []
        for role in dedupe_role_candidates((role_context or {}).get("roles", []))[:24]:
            clean = self.strip_dialogue_marker_word(role)
            if clean and not self.is_unknown_dialogue_role(clean) and clean not in roles:
                roles.append(clean)
        role_instruction = ""
        output_fields = '{"id":"s00001_01","text":"逐字原话","confidence":"high|medium|low"}'
        if mark_dialogue:
            role_instruction = (
                "\n同时判断每条是人物原声对白、解说旁白还是其他声音。"
                "人物对白填写 kind=dialogue；speaker 尽量填写电影里的真实角色名。"
                "同时为同一位可听见的说话人分配稳定 speaker_id（S1、S2、S3），speaker_id 只作为内部声线线索。"
                "如果这一小段里暂时无法确认真实角色名，speaker 可以先留空，但不要把 speaker_id 当角色名。"
                "解说旁白填写 kind=narration 且 speaker、speaker_id 都为空。"
            )
            output_fields = (
                '{"id":"s00001_01","text":"逐字原话","confidence":"high|medium|low",'
                '"kind":"dialogue|narration|other","speaker":"确定角色名或空字符串","speaker_id":"S1/S2或空字符串"}'
            )
        prompt = f"""你是影视原声逐字转写与硬字幕 OCR 校准器。

片段ID：{group.get('clip_id')}
原片绝对时间：{_clock(group.get('start'))} -> {_clock(group.get('end'))}

任务规则：
1. 目标是校准画面中已经出现的硬字幕；OCR 文字是可见字幕证据，原声音频只用于纠正明显错字、漏字、同音字、人名、地名、数字和断句。
2. 只做逐字字幕校准，禁止润色、改写、概括、扩写、翻译或补剧情。
3. 每个字幕ID必须返回且只能返回一次，不得合并、拆分、删除或新增字幕ID。
4. 音频清楚且能解释 OCR 错字时才修正 OCR；如果 OCR 是可读的短称呼、人名、标题或画面文字，而音频内容明显不同，必须保留 OCR。
5. 音频不清楚但 OCR 可读时保留 OCR；两者都无法确定时保留 OCR 并把 confidence 设为 low。
6. 对“疑似漏识别空档”ID：只有该时间段确有清楚硬字幕或人物原声对白时，才补一条逐字原话；没有或听不清就返回空字符串，confidence=low。
7. 输出文字不得包含字幕ID、时间码、解释、Markdown 或额外前后缀。
8. 对人物对白要尽量结合原声音色、台词上下文和角色候选识别真实角色名；speaker_id 只用于内部聚类，不能作为最终角色名。{role_instruction}

角色候选：
{chr(10).join('- ' + role for role in roles) if roles else '无可靠候选；不确定角色时 speaker 留空。'}

字幕时间槽：
{chr(10).join(slot_lines)}

只输出 JSON，不要代码块：
{{"clip_id":"{group.get('clip_id')}","segments":[{output_fields}]}}
"""
        encoded = base64.b64encode(Path(wav_path).read_bytes()).decode("ascii")
        return [
            {
                "role": "system",
                "content": "你只负责听影视原声并逐字校准字幕。禁止改写和剧情创作，只输出指定 JSON。",
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {"type": "input_audio", "input_audio": {"data": encoded, "format": "wav"}},
                ],
            },
        ]

    def call_subtitle_audio_fusion_ai(self, wav_path, group, route, role_context=None, mark_dialogue=False):
        output_shape = _subtitle_audio_fusion_response_shape(
            group,
            role_context,
            mark_dialogue=mark_dialogue,
        )
        output_length_contract, output_max_tokens = subtitle_compact_json_output_plan(
            output_shape,
            model=str((route or {}).get("model") or ""),
            task_kind="subtitle_audio_fusion",
            source="subtitle_audio_fusion_json",
        )
        response = AIManager(self.ai_api).chat(
            self.build_subtitle_audio_fusion_messages(
                wav_path,
                group,
                role_context=role_context,
                mark_dialogue=mark_dialogue,
            ),
            provider_key=route.get("provider_key"),
            model=route.get("model"),
            temperature=0.0,
            max_tokens=output_max_tokens,
            retries=1,
            retry_delays=(2.0,),
            task_kind="subtitle_audio_fusion",
            response_format=_subtitle_audio_fusion_response_format(
                group,
                role_context,
                mark_dialogue=mark_dialogue,
            ),
            output_length_contract=output_length_contract,
        )
        raw = self.ai_api.extract_text(response)
        return normalize_subtitle_audio_fusion_result(raw, group)

    def is_subtitle_audio_fusion_split_error(self, error):
        text = str(error or "").lower()
        signals = (
            "413",
            "payload too large",
            "request too large",
            "entity too large",
            "body too large",
            "content length",
            "request size",
            "漏回字幕id",
        )
        return any(signal in text for signal in signals)

    def process_subtitle_audio_fusion_group(
        self,
        video_path,
        route,
        group,
        *,
        role_context=None,
        mark_dialogue=False,
        depth=0,
    ):
        cached = self.load_subtitle_audio_fusion_cache(video_path, route, group)
        if cached:
            return {"results": cached, "cache_hits": 1, "splits": 0, "errors": []}
        wav_path = None
        try:
            wav_path = self.extract_subtitle_audio_fusion_slice(video_path, group)
            parsed = self.call_subtitle_audio_fusion_ai(
                wav_path,
                group,
                route,
                role_context=role_context,
                mark_dialogue=mark_dialogue,
            )
            if not parsed.get("complete"):
                missing = ",".join(parsed.get("missing_ids") or [])[:180]
                raise RuntimeError(f"大模型漏回字幕ID：{missing or 'unknown'}")
            results = parsed.get("results") or {}
            speaker_scope = str(group.get("clip_id") or "").strip()
            if speaker_scope:
                results = {
                    slot_id: {**dict(result or {}), "speaker_scope": speaker_scope}
                    for slot_id, result in results.items()
                }
            self.save_subtitle_audio_fusion_cache(video_path, route, group, results)
            return {"results": results, "cache_hits": 0, "splits": 0, "errors": []}
        except Exception as error:
            if depth < 3 and len(group.get("slots") or []) > 1 and self.is_subtitle_audio_fusion_split_error(error):
                combined = {"results": {}, "cache_hits": 0, "splits": 1, "errors": []}
                for part in split_subtitle_audio_group(group):
                    child = self.process_subtitle_audio_fusion_group(
                        video_path,
                        route,
                        part,
                        role_context=role_context,
                        mark_dialogue=mark_dialogue,
                        depth=depth + 1,
                    )
                    combined["results"].update(child.get("results") or {})
                    combined["cache_hits"] += int(child.get("cache_hits", 0) or 0)
                    combined["splits"] += int(child.get("splits", 0) or 0)
                    combined["errors"].extend(child.get("errors") or [])
                return combined
            return {
                "results": {},
                "cache_hits": 0,
                "splits": 0,
                "errors": [redact_ai_secret(str(error))[:300]],
            }
        finally:
            if wav_path:
                try:
                    Path(wav_path).unlink(missing_ok=True)
                except OSError:
                    pass

    def normalize_subtitle_audio_fusion_speaker(self, speaker):
        speaker = self.strip_dialogue_marker_word(str(speaker or ""))
        speaker = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9·・]", "", speaker)
        if self.normalize_subtitle_audio_fusion_speaker_id(speaker):
            return ""
        if not speaker or len(speaker) > 16 or self.is_unknown_dialogue_role(speaker):
            return ""
        return speaker

    def normalize_subtitle_audio_fusion_speaker_id(self, speaker_id):
        raw = unicodedata.normalize("NFKC", str(speaker_id or "")).strip()
        if not raw:
            return ""
        compact = re.sub(r"[\s_\-#：:]+", "", raw, flags=re.IGNORECASE)
        match = re.fullmatch(r"(?:S|SPK|SPEAKER|说话人|人物)0*(\d{1,2})", compact, flags=re.IGNORECASE)
        if not match:
            return ""
        number = int(match.group(1))
        if number <= 0 or number > 20:
            return ""
        return f"说话人{number}"

    def propagate_subtitle_audio_speakers_by_voice(self, result_map):
        speaker_by_id = {}
        for slot_id, result in (result_map or {}).items():
            if not isinstance(result, dict):
                continue
            speaker_id = self.normalize_subtitle_audio_fusion_speaker_id(result.get("speaker_id"))
            speaker = self.normalize_subtitle_audio_fusion_speaker(result.get("speaker"))
            speaker_scope = str(result.get("speaker_scope") or f"slot:{slot_id}").strip()
            voice_key = (speaker_scope, speaker_id)
            if speaker_id and speaker and voice_key not in speaker_by_id:
                speaker_by_id[voice_key] = speaker
        if not speaker_by_id:
            return dict(result_map or {})
        resolved = {}
        for slot_id, result in (result_map or {}).items():
            row = dict(result or {})
            speaker_id = self.normalize_subtitle_audio_fusion_speaker_id(row.get("speaker_id"))
            speaker = self.normalize_subtitle_audio_fusion_speaker(row.get("speaker"))
            speaker_scope = str(row.get("speaker_scope") or f"slot:{slot_id}").strip()
            voice_key = (speaker_scope, speaker_id)
            if not speaker and voice_key in speaker_by_id:
                row["speaker"] = speaker_by_id[voice_key]
                row["speaker_confidence"] = row.get("speaker_confidence") or "propagated"
            resolved[slot_id] = row
        return resolved

    def parse_subtitle_audio_role_resolution_result(self, raw, slot_ids):
        text = str(raw or "").strip()
        if text.startswith("```"):
            text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE).strip()
            text = re.sub(r"\s*```$", "", text).strip()
        payload = {}
        try:
            payload = json.loads(text)
        except Exception:
            match = re.search(r"\{[\s\S]*\}", text)
            if match:
                try:
                    payload = json.loads(match.group(0))
                except Exception:
                    payload = {}
        expected = {str(slot_id) for slot_id in slot_ids or []}
        resolved = {}
        for item in (payload.get("segments") if isinstance(payload, dict) else []) or []:
            if not isinstance(item, dict):
                continue
            slot_id = str(item.get("id") or item.get("slot_id") or "").strip()
            if not slot_id or slot_id not in expected:
                continue
            speaker = self.normalize_subtitle_audio_fusion_speaker(item.get("speaker"))
            if not speaker:
                continue
            confidence = str(item.get("confidence") or "medium").strip().lower()
            if confidence not in {"high", "medium", "low"}:
                confidence = "medium"
            resolved[slot_id] = {"speaker": speaker, "confidence": confidence}
        return resolved

    def build_subtitle_audio_role_resolution_messages(self, slots, result_map, role_context=None):
        role_lines = []
        roles = []
        for role in (role_context or {}).get("roles", [])[:32]:
            clean = self.normalize_subtitle_audio_fusion_speaker(role)
            if clean and clean not in roles:
                roles.append(clean)
                role_lines.append(f"- {clean}")
        snippet_lines = []
        for item in (role_context or {}).get("snippets", [])[:5]:
            source = str(item.get("source", "")).strip()
            text = re.sub(r"\s+", " ", str(item.get("text", "")).strip())[:700]
            if text:
                snippet_lines.append(f"来源：{source}\n{text}")
        title = str((role_context or {}).get("title") or "").strip()
        timeline_lines = []
        for slot in slots or []:
            result = (result_map or {}).get(slot.get("slot_id")) or {}
            if result.get("kind") != "dialogue":
                continue
            text = self.clean_subtitle_audio_fusion_text(result.get("text")) or self.clean_subtitle_audio_fusion_text(slot.get("original_text"))
            if not text:
                continue
            speaker_id = self.normalize_subtitle_audio_fusion_speaker_id(result.get("speaker_id")) or "未分声线"
            speaker = self.normalize_subtitle_audio_fusion_speaker(result.get("speaker"))
            timeline_lines.append(
                f"{slot.get('slot_id')} | [{_clock(slot.get('start'))} -> {_clock(slot.get('end'))}] | "
                f"内部声线={speaker_id} | 已知角色={speaker or '空'} | 台词={text}"
            )
        prompt = f"""你是影视对白真实角色名归属助手。

任务：根据已经由大模型听原声校准过的台词、内部声线编号、时间顺序、影片信息和角色候选，给每条人物对白补真实电影角色名。

影片：{title or "未填写"}

角色候选：
{chr(10).join(role_lines) if role_lines else "无可靠角色候选；没有可靠证据时 speaker 留空，不要猜测姓名。"}

联网资料摘录：
{chr(10).join(snippet_lines) if snippet_lines else "无"}

已听原声后的对白时间线：
{chr(10).join(timeline_lines)}

规则：
1. 每条人物对白都必须返回一个 id；只有有可靠字幕、声音、画面或上下文证据时才填写 speaker，没有可靠证据时 speaker 必须为空字符串。
2. 内部声线只是同一个声音的聚类线索，禁止输出“说话人1/S1/人物1/角色1”等编号作为 speaker。
3. speaker 必须是电影里的真实角色名，或确有证据的明确身份名，例如“广播”“警察”“医生”。
4. 优先使用角色候选中的真实角色名；同一内部声线在上下文不冲突时应保持同一个真实角色名。
5. 可以根据称呼关系、上下句问答、角色候选、影片资料、台词内容和人物关系判断谁在说话，但这些只能作为辅助证据。
6. 证据不完整或存在两个以上合理候选时，speaker 留空并把 confidence 设为 low；不要选择“最可能”姓名来填满结果。
7. 旁白、解说、剧情概括和只提到人物姓名的句子不能作为该行说话人的证据。
8. 不要改台词，不要合并拆分，不要解释。

只输出 JSON，不要代码块：
{{"segments":[{{"id":"s00001_01","speaker":"真实角色名","confidence":"high|medium|low"}}]}}
"""
        return [
            {
                "role": "system",
                "content": "你只负责把有证据的电影对白归属到真实角色名。证据不足时 speaker 必须为空，禁止猜测姓名，禁止输出说话人编号。",
            },
            {"role": "user", "content": prompt},
        ]

    def call_subtitle_audio_role_resolution_ai(self, route, slots, result_map, role_context=None):
        output_shape = _subtitle_audio_role_resolution_response_shape(
            slots,
            result_map,
            role_context,
        )
        output_length_contract, output_max_tokens = subtitle_compact_json_output_plan(
            output_shape,
            model=str((route or {}).get("model") or ""),
            task_kind="subtitle_audio_role_resolution",
            source="subtitle_audio_role_resolution_json",
        )
        response = AIManager(self.ai_api).chat(
            self.build_subtitle_audio_role_resolution_messages(slots, result_map, role_context=role_context),
            provider_key=route.get("provider_key"),
            model=route.get("model"),
            temperature=0.0,
            max_tokens=output_max_tokens,
            retries=1,
            retry_delays=(2.0,),
            task_kind="subtitle_audio_role_resolution",
            response_format=_subtitle_audio_role_resolution_response_format(
                slots,
                result_map,
                role_context,
            ),
            output_length_contract=output_length_contract,
        )
        raw = self.ai_api.extract_text(response)
        return self.parse_subtitle_audio_role_resolution_result(raw, [slot.get("slot_id") for slot in slots or []])

    def get_subtitle_audio_role_candidates(self, role_context=None, result_map=None):
        roles = []
        for role in (role_context or {}).get("roles", [])[:32]:
            clean = self.normalize_subtitle_audio_fusion_speaker(role)
            if clean and clean not in roles:
                roles.append(clean)
        for result in (result_map or {}).values():
            if not isinstance(result, dict):
                continue
            clean = self.normalize_subtitle_audio_fusion_speaker(result.get("speaker"))
            if clean and clean not in roles:
                roles.append(clean)
        return dedupe_role_candidates(roles)

    def get_subtitle_audio_context_role_candidates(self, role_context=None):
        roles = []
        for role in (role_context or {}).get("roles", [])[:32]:
            clean = self.normalize_subtitle_audio_fusion_speaker(role)
            if clean and clean not in roles:
                roles.append(clean)
        return dedupe_role_candidates(roles)

    def canonicalize_subtitle_audio_role_result_map(self, result_map, role_context=None):
        role_candidates = self.get_subtitle_audio_context_role_candidates(role_context)
        if not role_candidates:
            return dict(result_map or {})
        resolved = {}
        for slot_id, result in (result_map or {}).items():
            row = dict(result or {})
            text = row.get("text")
            if text:
                row["text"] = canonicalize_text_role_names(text, role_candidates)
            speaker = self.normalize_subtitle_audio_fusion_speaker(row.get("speaker"))
            if speaker:
                row["speaker"] = canonicalize_role_name(speaker, role_candidates)
            resolved[slot_id] = row
        return resolved

    def fallback_subtitle_audio_speakers_from_candidates(self, slots, result_map, role_context=None):
        resolved = dict(result_map or {})
        unresolved = 0
        for slot in slots or []:
            slot_id = slot.get("slot_id")
            row = dict(resolved.get(slot_id) or {})
            if row.get("kind") != "dialogue":
                continue
            if self.normalize_subtitle_audio_fusion_speaker(row.get("speaker")):
                continue
            unresolved += 1
        if unresolved:
            try:
                self.append_backend_log(f"原声角色名证据不足：保留 {unresolved} 条未标注对白，不再猜测角色", level="WARN")
            except Exception:
                pass
        return resolved

    def resolve_subtitle_audio_fusion_real_speakers(self, route, slots, result_map, role_context=None):
        role_candidates = self.get_subtitle_audio_context_role_candidates(role_context)
        resolved = self.canonicalize_subtitle_audio_role_result_map(
            self.propagate_subtitle_audio_speakers_by_voice(result_map),
            role_context=role_context,
        )
        if not self.is_subtitle_audio_role_resolution_enabled():
            return resolved
        dialogue_slots = [
            slot
            for slot in slots or []
            if (resolved.get(slot.get("slot_id")) or {}).get("kind") == "dialogue"
        ]
        if not dialogue_slots:
            return resolved
        missing = [
            slot
            for slot in dialogue_slots
            if not self.normalize_subtitle_audio_fusion_speaker(
                (resolved.get(slot.get("slot_id")) or {}).get("speaker")
            )
        ]
        if not missing:
            return resolved
        try:
            ai_roles = self.call_subtitle_audio_role_resolution_ai(route, dialogue_slots, resolved, role_context=role_context)
        except Exception as error:
            try:
                self.append_backend_log(
                    f"原声角色名二次归属失败，证据不足的对白将保持未标注：{redact_ai_secret(str(error))[:220]}",
                    level="WARN",
                )
            except Exception:
                pass
            return self.fallback_subtitle_audio_speakers_from_candidates(dialogue_slots, resolved, role_context=role_context)
        applied = 0
        for slot_id, item in ai_roles.items():
            speaker = self.normalize_subtitle_audio_fusion_speaker(item.get("speaker"))
            if not speaker:
                continue
            speaker = canonicalize_role_name(speaker, role_candidates)
            row = dict(resolved.get(slot_id) or {})
            if not self.normalize_subtitle_audio_fusion_speaker(row.get("speaker")):
                row["speaker"] = speaker
                row["speaker_confidence"] = item.get("confidence") or "medium"
                resolved[slot_id] = row
                applied += 1
        resolved = self.canonicalize_subtitle_audio_role_result_map(
            self.propagate_subtitle_audio_speakers_by_voice(resolved),
            role_context=role_context,
        )
        still_missing = [
            slot
            for slot in dialogue_slots
            if not self.normalize_subtitle_audio_fusion_speaker(
                (resolved.get(slot.get("slot_id")) or {}).get("speaker")
            )
        ]
        if still_missing:
            try:
                retry_roles = self.call_subtitle_audio_role_resolution_ai(route, still_missing, resolved, role_context=role_context)
            except Exception as error:
                retry_roles = {}
                try:
                    self.append_backend_log(
                        f"原声角色名补全重试失败，证据不足的对白将保持未标注：{redact_ai_secret(str(error))[:180]}",
                        level="WARN",
                    )
                except Exception:
                    pass
            for slot_id, item in retry_roles.items():
                speaker = self.normalize_subtitle_audio_fusion_speaker(item.get("speaker"))
                if not speaker:
                    continue
                speaker = canonicalize_role_name(speaker, role_candidates)
                row = dict(resolved.get(slot_id) or {})
                if not self.normalize_subtitle_audio_fusion_speaker(row.get("speaker")):
                    row["speaker"] = speaker
                    row["speaker_confidence"] = item.get("confidence") or "low"
                    resolved[slot_id] = row
                    applied += 1
            resolved = self.canonicalize_subtitle_audio_role_result_map(
                self.propagate_subtitle_audio_speakers_by_voice(resolved),
                role_context=role_context,
            )
        still_missing = [
            slot
            for slot in dialogue_slots
            if not self.normalize_subtitle_audio_fusion_speaker(
                (resolved.get(slot.get("slot_id")) or {}).get("speaker")
            )
        ]
        if still_missing:
            resolved = self.fallback_subtitle_audio_speakers_from_candidates(still_missing, resolved, role_context=role_context)
        if applied:
            try:
                self.append_backend_log(f"原声角色名二次归属完成：补全 {applied} 条真实角色名")
            except Exception:
                pass
        return resolved

    def clean_subtitle_audio_fusion_text(self, text):
        text = unicodedata.normalize("NFKC", str(text or ""))
        text = text.replace("\x00", "").replace("\ufeff", "").replace("\ufffd", "")
        text = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060]", "", text)
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
        return re.sub(r"\s+", " ", text).strip()

    def build_subtitle_audio_fusion_output_text(self, slots, result_map, mark_dialogue=False, role_context=None):
        role_candidates = self.get_subtitle_audio_context_role_candidates(role_context)
        plain_lines = []
        marked_lines = []
        last_gap_key = ""
        for slot in slots or []:
            original = self.clean_subtitle_audio_fusion_text(slot.get("original_text"))
            result = result_map.get(slot.get("slot_id")) or {}
            text = self.clean_subtitle_audio_fusion_text(result.get("text")) or original
            if is_subtitle_audio_gap_slot(slot):
                text = self.clean_subtitle_audio_fusion_text(result.get("text"))
                if not text:
                    continue
                gap_key = re.sub(r"[\s，。！？、,.!?;；:：\"“”'‘’（）()【】\[\]《》<>—\-_\|/\\]+", "", text).lower()
                if gap_key and gap_key == last_gap_key:
                    continue
                last_gap_key = gap_key
            else:
                last_gap_key = ""
            if role_candidates:
                text = canonicalize_text_role_names(text, role_candidates)
            plain_lines.append(text)
            marked = text
            if (
                mark_dialogue
                and result.get("kind") == "dialogue"
                and not is_likely_narration_or_commentary_text(text)
            ):
                speaker = self.normalize_subtitle_audio_fusion_speaker(result.get("speaker"))
                if speaker and role_candidates:
                    speaker = canonicalize_role_name(speaker, role_candidates)
                if speaker:
                    marked = f"[{speaker}]{text}"
            marked_lines.append(marked)
        return "\n".join(plain_lines), "\n".join(marked_lines)

    def fuse_subtitle_segments_with_audio(
        self,
        video_path,
        segments,
        selected_model,
        *,
        mark_dialogue=False,
        generation=None,
    ):
        segments_for_audio = list(segments or [])
        if self.is_subtitle_audio_gap_fill_enabled():
            segments_for_audio = build_subtitle_audio_gap_segments(
                segments_for_audio,
                video_duration_seconds=getattr(self, "video_duration_seconds", 0.0),
                gap_threshold_seconds=self.get_subtitle_audio_gap_threshold_seconds(),
            )
        gap_candidates = sum(1 for item in segments_for_audio if isinstance(item, dict) and item.get("gap_candidate"))
        if gap_candidates:
            try:
                self.append_backend_log(f"字幕原声补漏：发现 {gap_candidates} 个 OCR 时间空档候选，已加入听写校准")
            except Exception:
                pass
        slots = build_subtitle_audio_slots(segments_for_audio)
        if not slots:
            return "", list(segments or []), "", {"groups": 0, "failed_groups": 0}
        groups = build_subtitle_audio_groups(
            slots,
            max_seconds=self.get_subtitle_audio_fusion_group_seconds(),
            max_slots=self.get_subtitle_audio_fusion_group_slots(),
            max_gap_seconds=self.get_subtitle_audio_fusion_group_seconds(),
        )
        if not groups:
            return "", list(segments or []), "", {"groups": 0, "failed_groups": 0}
        route = self.resolve_subtitle_audio_fusion_route(selected_model)
        role_context = None
        if mark_dialogue:
            source_lines = [slot.get("original_text", "") for slot in slots]
            role_context = self.build_subtitle_dialogue_role_context_for_lines(
                selected_model,
                source_lines,
                source_path=video_path,
            )
        total = len(groups)
        workers = min(self.get_subtitle_audio_fusion_workers(), total)
        provider_label = route.get("provider_label") or route.get("provider_key") or "AI"
        self.append_backend_log(
            f"字幕原声定稿启动：{total} 个音频块，workers={workers}，{provider_label}，model={route.get('model')}"
        )
        self.schedule_subtitle_status_from_worker(
            f"大模型正在听原声定稿 0/{total}",
            0.80,
            display_text="0%",
        )
        result_map = {}
        errors = []
        cache_hits = 0
        split_count = 0
        completed = 0
        lock = threading.Lock()

        def process(index, group):
            if self.is_subtitle_task_cancelled(generation):
                return index, {"results": {}, "cache_hits": 0, "splits": 0, "errors": ["cancelled"]}
            result = self.process_subtitle_audio_fusion_group(
                video_path,
                route,
                group,
                role_context=role_context,
                mark_dialogue=mark_dialogue,
            )
            return index, result

        def merge_completed_result(result):
            nonlocal cache_hits, split_count, completed
            with lock:
                result_map.update(result.get("results") or {})
                cache_hits += int(result.get("cache_hits", 0) or 0)
                split_count += int(result.get("splits", 0) or 0)
                errors.extend(result.get("errors") or [])
                completed += 1
                ratio = completed / max(total, 1)
            self.schedule_subtitle_status_from_worker(
                f"大模型正在听原声定稿 {completed}/{total}",
                0.80 + 0.09 * ratio,
                display_text=f"{min(99, int(ratio * 100))}%",
            )

        _first_index, first_result = process(1, groups[0])
        merge_completed_result(first_result)
        if not first_result.get("results") and first_result.get("errors"):
            detail = str((first_result.get("errors") or ["当前模型未返回字幕结果"])[0])
            raise RuntimeError(f"当前接口的音频识别能力检测未通过：{detail}")

        remaining_groups = list(enumerate(groups[1:], 2))
        if remaining_groups:
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(workers, len(remaining_groups))) as executor:
                futures = {executor.submit(process, index, group): index for index, group in remaining_groups}
                for future in concurrent.futures.as_completed(futures):
                    if self.is_subtitle_task_cancelled(generation):
                        for pending in futures:
                            pending.cancel()
                        break
                    try:
                        _index, result = future.result()
                    except Exception as error:
                        result = {"results": {}, "cache_hits": 0, "splits": 0, "errors": [str(error)]}
                    merge_completed_result(result)

        if self.is_subtitle_task_cancelled(generation):
            raise RuntimeError("用户已终止字幕任务")
        if mark_dialogue:
            result_map = self.canonicalize_subtitle_audio_role_result_map(result_map, role_context=role_context)
            result_map = self.resolve_subtitle_audio_fusion_real_speakers(
                route,
                slots,
                result_map,
                role_context=role_context,
            )
        result_map, rejected_slots = filter_subtitle_audio_fusion_results(slots, result_map)
        if role_context:
            result_map = self.canonicalize_subtitle_audio_role_result_map(result_map, role_context=role_context)
        updated_segments = apply_subtitle_audio_fusion_results(segments_for_audio, slots, result_map)
        plain_text, marked_text = self.build_subtitle_audio_fusion_output_text(
            slots,
            result_map,
            mark_dialogue=mark_dialogue,
            role_context=role_context,
        )
        failed_slot_count = sum(1 for slot in slots if slot.get("slot_id") not in result_map)
        filled_gap_slots = max(0, len(updated_segments) - len(list(segments or [])))
        rejected_gap_slots = sum(
            1
            for slot in slots
            if is_subtitle_audio_gap_slot(slot)
            and slot.get("slot_id") in rejected_slots
        )
        rejected_ocr_slots = max(0, len(rejected_slots) - rejected_gap_slots)
        failed_groups = len(errors)
        stats = {
            "groups": total,
            "slots": len(slots),
            "confirmed_slots": len(slots) - failed_slot_count,
            "failed_slots": failed_slot_count,
            "failed_groups": failed_groups,
            "gap_slots": gap_candidates,
            "filled_gap_slots": filled_gap_slots,
            "rejected_audio_text_slots": rejected_ocr_slots,
            "rejected_gap_slots": rejected_gap_slots,
            "cache_hits": cache_hits,
            "split_groups": split_count,
            "provider": provider_label,
            "model": route.get("model"),
            "errors": errors[:12],
        }
        level = "WARN" if errors else "INFO"
        self.append_backend_log(
            (
                f"字幕原声定稿完成：音频块 {total}/{total}，字幕 {stats['confirmed_slots']}/{len(slots)}，"
                f"缓存 {cache_hits}，自适应拆分 {split_count}，失败字幕 {failed_slot_count}，"
                f"保留OCR {rejected_ocr_slots}，补漏 {filled_gap_slots}/{gap_candidates}，空档未补 {rejected_gap_slots}"
            ),
            level=level,
        )
        return plain_text, updated_segments, marked_text, stats


__all__ = [
    "SubtitleDialogueAudioFusionMixin",
    "configure_subtitle_dialogue_audio_fusion_dependencies",
]
