"""The editing plan is the sole source of truth for preview and delivery."""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
from pathlib import Path


class EditError(ValueError):
    """An actionable failure; callers must not turn this into a successful job."""


TRANSITION_MODES = ("cut", "dissolve")
TRANSITION_SECONDS = .2
CAPTION_STYLES = ("standard", "emphasis", "clean")
CAPTION_ANIMATIONS = ("none", "reveal", "pop", "pulse")
OPENING_ORIGINAL_MODES = ("auto", "before-first")
CAPTION_PRESETS = {
    "standard": {"captionStyle": "standard", "captionAnimation": "none"},
    "cinematic": {"captionStyle": "standard", "captionAnimation": "reveal"},
    "impact": {"captionStyle": "emphasis", "captionAnimation": "pop"},
    "highlight": {"captionStyle": "emphasis", "captionAnimation": "pulse"},
    "clean": {"captionStyle": "clean", "captionAnimation": "none"},
    "custom": None,
}


def transition_frames(fps: float) -> int:
    """Return an even, frame-exact transition that cannot shift the clock."""
    half = max(1, round(TRANSITION_SECONDS * fps / 2))
    return half * 2


def filesystem_path(path: Path, *, descendants: bool = False) -> Path:
    """Use extended syntax at I/O boundaries, including a tree's future children."""
    if os.name != "nt":
        return path
    absolute = os.path.abspath(path)
    if absolute.startswith('\\\\?\\') or (not descendants and len(absolute) < 248):
        return path
    if absolute.startswith('\\\\'):
        return Path('\\\\?\\UNC\\' + absolute[2:])
    return Path('\\\\?\\' + absolute)


def local_file(value: str, label: str) -> Path:
    if not isinstance(value, str) or not value.strip() or "://" in value:
        raise EditError(f"{label}必须是已选择的本地文件。")
    path = Path(value).expanduser().resolve()
    if not filesystem_path(path).is_file():
        raise EditError(f"{label}文件已不存在：{path.name}。请重新选择文件。")
    return path


def number(value, label: str, *, minimum: float = 0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < minimum:
        raise EditError(f"{label}不是有效数值。")
    return float(value)


def file_digest(path: Path) -> str:
    from .source_guard import locked_digest
    protected = locked_digest(path)
    if protected is not None:
        return protected
    with filesystem_path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def plan_digest(plan: dict) -> str:
    content = {key: plan[key] for key in ("schemaVersion", "sources", "blocks", "output") if key in plan}
    return hashlib.sha256(json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def shot_duration(shot: dict) -> float:
    # Existing projects without an explicit target duration retain normal speed.
    return number(shot.get("duration", shot["out"] - shot["in"]), "镜头播放时长", minimum=.001)


def audio_mix_volume(block: dict) -> float:
    """Return the planned segment gain; absent metadata keeps legacy unity gain."""
    mix = block.get("audioMix", {})
    if not isinstance(mix, dict):
        raise EditError("段落声音设置无效。")
    value = mix.get("volume", 1)
    volume = number(value, "段落音量")
    if volume > 2:
        raise EditError("段落音量必须在 0% 到 200% 之间。")
    muted = mix.get("muted", False)
    if not isinstance(muted, bool):
        raise EditError("段落静音设置无效。")
    return 0.0 if muted else volume


def cut_review_binding(block, shot, source, fps):
    """An actual-cut review is evidence of this exact use, not future edits."""
    from .clip_frames import CLIP_OBSERVATION_VERSION
    from . import CUT_BOUNDARY_OBSERVATION_VERSION
    return {"clipObservationVersion": CLIP_OBSERVATION_VERSION, "cutBoundaryObservationVersion": CUT_BOUNDARY_OBSERVATION_VERSION,
            "sourceId": source["id"], "sourceSha256": source.get("sha256"), "in": shot["in"], "out": shot["out"],
            "duration": shot_duration(shot), "fps": fps, "text": block["text"],
            "audioPath": block.get("audio", {}).get("path"), "intent": shot.get("intent"), "role": shot.get("intentRole"),
            "transitionIn": shot.get("transitionIn", "cut"),
            **({"approximation": copy.deepcopy(shot["approximation"])} if shot.get("approximation") is not None else {})}


def validate_approximation(shot, text):
    """An explicit editorial choice, never a claim that unseen facts are true."""
    value = shot.get("approximation")
    if value is None:
        return
    if (not isinstance(value, dict)
            or set(value) != {"unmatchedClaims", "visibleContent", "relevance", "searchReason"}
            or any(not isinstance(value.get(k), str) or not value[k].strip()
                   for k in ("visibleContent", "relevance", "searchReason"))):
        raise EditError("近似画面缺少实际内容、关联依据或选用原因。")
    claims = value["unmatchedClaims"]
    if (not isinstance(claims, list) or not claims
            or any(not isinstance(c, str) or not c.strip() or c not in text for c in claims)
            or len(set(claims)) != len(claims)):
        raise EditError("近似画面必须逐项标明原文中无法直接对应的文字。")


def validate_plan(value: dict, *, ready: bool = False) -> dict:
    if not isinstance(value, dict) or value.get("schemaVersion") != 1:
        raise EditError("无法识别这个剪辑项目的格式。")
    plan = copy.deepcopy(value)
    if not isinstance(plan.get("sources"), list) or not plan["sources"] or not isinstance(plan.get("blocks"), list) or not plan["blocks"]:
        raise EditError("剪辑项目缺少原片或段落。")
    sources = {}
    for source in plan["sources"]:
        if not isinstance(source, dict) or not isinstance(source.get("id"), str) or not source["id"] or source["id"] in sources:
            raise EditError("原片编号缺失或重复。")
        if not isinstance(source.get("name"), str) or not isinstance(source.get("path"), str):
            raise EditError("原片名称或位置缺失。")
        if "duration" in source:
            number(source["duration"], "原片时长", minimum=.001)
        sources[source["id"]] = source
    cursor, ids, shot_ids, timeline_shots = 0.0, set(), set(), []
    output = plan.get("output", {})
    if not isinstance(output, dict):
        raise EditError("成片设置无效。")
    caption_preset = output.get("captionPreset")
    if caption_preset is not None and caption_preset not in CAPTION_PRESETS:
        raise EditError("花字方案无效，请重新选择花字方案。")
    if caption_preset and CAPTION_PRESETS[caption_preset]:
        expected = CAPTION_PRESETS[caption_preset]
        for key, value in expected.items():
            selected = output.get(key, value)
            if selected != value:
                raise EditError("花字方案与字幕样式或动画不一致，请重新选择花字方案。")
        output.update(expected)
        plan["output"] = output
    caption_style = output.get("captionStyle", "standard")
    if caption_style not in CAPTION_STYLES:
        raise EditError("字幕样式无效，请重新选择字幕样式。")
    caption_animation = output.get("captionAnimation", "none")
    if caption_animation not in CAPTION_ANIMATIONS:
        raise EditError("字幕动画无效，请重新选择字幕动画。")
    opening_original = output.get("openingOriginal", "auto")
    if opening_original not in OPENING_ORIGINAL_MODES:
        raise EditError("开头原声设置无效，请重新选择。")
    fps = number(output.get("fps", 30), "成片帧率", minimum=1)
    tolerance = 1 / fps + .002
    for index, block in enumerate(plan["blocks"], 1):
        if not isinstance(block, dict) or not isinstance(block.get("id"), str) or not block["id"] or block["id"] in ids:
            raise EditError("段落编号缺失或重复。")
        ids.add(block["id"])
        if ready and block.get("needsTiming"):
            raise EditError(f"第 {index} 段的新配音时长尚未应用，请先调整这一段的时长。")
        if block.get("kind") not in ("narration", "original") or not isinstance(block.get("text"), str) or not block["text"].strip():
            raise EditError(f"第 {index} 段的文字或声音类型无效。")
        audio_mix_volume(block)
        if "pictureText" in block and (not isinstance(block["pictureText"], str) or not block["pictureText"].strip()):
            raise EditError(f"第 {index} 段的选镜文案记录无效。")
        start, end = number(block.get("start"), "段落开始时间"), number(block.get("end"), "段落结束时间")
        if end <= start or abs(start - cursor) > tolerance:
            raise EditError(f"第 {index} 段存在时间空缺、重叠或无效时长。")
        cursor = end
        shots = block.get("shots")
        if not isinstance(shots, list):
            raise EditError(f"第 {index} 段镜头信息无效。")
        duration = 0.0
        for shot in shots:
            if not isinstance(shot, dict) or not isinstance(shot.get("id"), str) or not shot["id"] or shot["id"] in shot_ids:
                raise EditError("镜头编号缺失或重复。")
            shot_ids.add(shot["id"])
            validate_approximation(shot, block["text"])
            if block["kind"] != "narration" and shot.get("approximation") is not None:
                raise EditError("近似选镜只用于解说画面，不能改变用户指定的原声要求。")
            source = sources.get(shot.get("sourceId"))
            if source is None:
                raise EditError(f"第 {index} 段引用了不存在的原片。")
            shot_in, shot_out = number(shot.get("in"), "镜头入点"), number(shot.get("out"), "镜头出点")
            if shot_out <= shot_in or ("duration" in source and shot_out > source["duration"] + tolerance):
                raise EditError(f"第 {index} 段镜头超出原片或没有有效时长。")
            target = shot_duration(shot)
            if shot.get("transitionIn", "cut") not in TRANSITION_MODES:
                raise EditError("镜头切换方式无效。")
            if "cutReview" in shot:
                receipt = shot["cutReview"]
                if not isinstance(receipt, dict) or receipt.get("binding") != cut_review_binding(block, shot, source, fps):
                    # Explicit edits remain permitted. Remove stale approval,
                    # rather than pretending the edited range was also reviewed.
                    del shot["cutReview"]
            speed = (shot_out - shot_in) / target
            if not .85 - 1e-6 <= speed <= 1.15 + 1e-6:
                raise EditError("镜头速度超出轻微调整范围，不能用大幅变速补足不相符的画面。")
            if block["kind"] == "original" and abs(speed - 1) > 1e-6:
                raise EditError("保留原声的片段必须按原速播放。")
            duration += target
            timeline_shots.append((block, shot, target))
        if block["kind"] == "original" and len(shots) != 1:
            raise EditError(f"第 {index} 段原声必须是一个连续片段。")
        if ready:
            if not shots or abs(duration - (end - start)) > tolerance:
                raise EditError(f"第 {index} 段画面与声音时长不一致，请完成镜头调整。")
            if block.get("needsRedub"):
                raise EditError(f"第 {index} 段的文字已修改，请先重新配音。")
            if block["kind"] == "narration" and not block.get("audio", {}).get("path"):
                raise EditError(f"第 {index} 段缺少解说配音。")
    if opening_original == "before-first" and plan["blocks"][0].get("kind") != "original":
        raise EditError("计划标记为保留开头原声，但第一段不是有真实镜头的原声片段。")
    transition_size = transition_frames(fps)
    for index, (block, shot, duration) in enumerate(timeline_shots):
        if shot.get("transitionIn", "cut") == "cut":
            continue
        if index == 0:
            raise EditError("成片开头不能设置转场。")
        previous_block, previous_shot, previous_duration = timeline_shots[index - 1]
        skills = block.get("editingSkills", {}).get("skills", [])
        if (previous_block["kind"] != "narration" or block["kind"] != "narration"
                or "scene-transition" not in skills):
            raise EditError("叠化只能用于已核实的解说场景转换，不能掩盖动作、对白或原片接点。")
        if previous_shot.get("continuityId") and previous_shot.get("continuityId") == shot.get("continuityId"):
            raise EditError("同一动作或交流不能用叠化掩盖不连续。")
        half = transition_size // 2
        if round(previous_duration * fps) <= half or round(duration * fps) <= half:
            raise EditError("镜头太短，无法在不改变音画时钟的情况下完成叠化。")
    if "sequenceReview" in plan:
        # Manual edits stay permitted; an approval of different media does not.
        # Actual missing/invalid media still fails the normal render/export gate.
        from .sequence_review import verify_binding
        try:
            verify_binding(plan, plan["sequenceReview"])
        except (EditError, OSError, KeyError, TypeError):
            del plan["sequenceReview"]
    return plan
