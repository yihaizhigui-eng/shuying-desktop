# -*- coding: utf-8 -*-
"""Joint audio/video evidence for final subtitle speaker identities."""

from __future__ import annotations

import base64
import json
import math
import mimetypes
import re
import subprocess
import uuid
from pathlib import Path
from typing import Any, Callable

from .ffmpeg_input_path import ffmpeg_safe_input_path
from .subtitle_identity_catalog import (
    is_explicit_subtitle_identity_label,
    is_generic_subtitle_identity_label,
    is_usable_subtitle_identity_label,
)


SUBTITLE_AUDIO_VISUAL_IDENTITY_VERSION = "subtitle-audio-visual-identity-v1"
SUBTITLE_NATIVE_VIDEO_IDENTITY_VERSION = "subtitle-native-video-identity-v4"
MAX_GROUP_SECONDS = 48.0
MAX_GROUP_ROWS = 60
GROUP_CONTEXT_SECONDS = 2.2
FRAMES_PER_SECOND = 2
SHEET_FRAME_COUNT = 16
NATIVE_REEL_CONTEXT_SECONDS = 1.2
NATIVE_REEL_MERGE_GAP_SECONDS = 0.35
# Keep each native-video request close to one scene-sized evidence window.
# The previous 105-second batch made the provider wait on a 9 MB reel and
# disconnect at the 180-second request deadline before any identity decision
# was returned.  Smaller bounded reels preserve the original timestamps while
# keeping the audio/video evidence and response under one request's transport
# budget.  This follows the same bounded-window shape used by mature
# audio-visual diarization pipelines: align locally, then merge by source time.
NATIVE_REEL_MAX_SECONDS = 48.0
NATIVE_REEL_MAX_ROWS = 80
NATIVE_REEL_MAX_WIRE_BYTES = 20 * 1024 * 1024
NATIVE_VIDEO_SAMPLING_FPS = 8.0
NATIVE_REEL_ENCODE_FPS = 16
NATIVE_REEL_SEEK_COALESCE_GAP_SECONDS = 30.0
NATIVE_REEL_SEEK_COALESCE_MAX_SPAN_SECONDS = 96.0


_TIME_PREFIX = re.compile(
    r"^\[\s*(?P<start>(?:\d{2}:)?\d{2}:\d{2}[.,]\d{3})\s*(?:-->|-|—|至|到)\s*"
    r"(?P<end>(?:\d{2}:)?\d{2}:\d{2}[.,]\d{3})\s*\]$"
)
_PART_PATTERN = re.compile(r"\[([^\]\r\n]{1,40})\]([^\[]+)")
_INLINE_TURN_AUDIT_HINT = re.compile(
    r"(?:吗|么).{0,4}(?:对|是|嗯|好|哎|诶|哦|呀)"
    r"|.{1,8}(?:哎哎|诶诶|嗯嗯|哎呦)$"
    r"|(.{2,4})\1$"
)
_MILITARY_RANK = (
    r"(?:上尉|中尉|少尉|大尉|少校|中校|上校|大校|少将|中将|上将|"
    r"团长|营长|连长|排长|旅长|师长|军长|司令|政委)"
)
_MILITARY_ARRIVAL_ANNOUNCEMENT = re.compile(
    rf"^(?:报告)?[\u3400-\u9fff]{{0,8}}{_MILITARY_RANK}(?:已经|已)?(?:到|到了|来了)[!！。.]?$"
)
_COMPLETE_JSON_CODE_FENCE = re.compile(
    r"```(?:json)?\s*([\s\S]*?)\s*```",
    flags=re.IGNORECASE,
)


def strip_complete_json_code_fence(raw: Any) -> str:
    """Strip only a complete outer ```json ... ``` fence; never accept prose wrappers."""
    text = str(raw or "").strip()
    match = _COMPLETE_JSON_CODE_FENCE.fullmatch(text)
    if match:
        return str(match.group(1) or "").strip()
    return text


def _seconds(value: str) -> float:
    parts = str(value).replace(",", ".").split(":")
    if len(parts) == 2:
        parts.insert(0, "0")
    hours, minutes, seconds = parts
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def row_time_range(row: dict[str, Any]) -> tuple[float, float]:
    match = _TIME_PREFIX.fullmatch(str(row.get("prefix") or "").strip())
    if not match:
        raise ValueError("joint audio/video identity requires timed subtitle rows")
    start = _seconds(match.group("start"))
    end = max(_seconds(match.group("end")), start + 0.05)
    return start, end


def build_audio_visual_groups(
    rows: list[dict[str, Any]],
    *,
    max_seconds: float = MAX_GROUP_SECONDS,
    max_rows: int = MAX_GROUP_ROWS,
) -> list[dict[str, Any]]:
    """Split every timed row into contiguous scene-sized requests."""

    bounded_seconds = max(8.0, min(float(max_seconds), MAX_GROUP_SECONDS))
    bounded_rows = max(1, min(int(max_rows), MAX_GROUP_ROWS))
    groups: list[dict[str, Any]] = []
    current: list[dict[str, Any]] = []
    group_start = 0.0
    for index, source in enumerate(rows):
        start, end = row_time_range(source)
        item = {
            "rowIndex": index,
            "rowId": f"r{index + 1:04d}",
            "start": start,
            "end": end,
            "text": str(source.get("body") or "").strip(),
        }
        if not item["text"]:
            raise ValueError("joint audio/video identity received an empty subtitle row")
        if current and (len(current) >= bounded_rows or end - group_start > bounded_seconds):
            groups.append(_finish_group(groups, current, rows))
            current = []
        if not current:
            group_start = start
        current.append(item)
    if current:
        groups.append(_finish_group(groups, current, rows))
    return groups


def is_military_arrival_announcement(value: Any) -> bool:
    """Recognise a short arrival report whose subject is not its speaker."""

    text = re.sub(r"\s+", "", str(value or "").strip())
    return bool(2 <= len(text) <= 16 and _MILITARY_ARRIVAL_ANNOUNCEMENT.fullmatch(text))


def _native_reel_windows(
    items: list[dict[str, Any]],
    *,
    source_end: float,
) -> list[dict[str, float]]:
    windows: list[dict[str, float]] = []
    for item in items:
        start = max(0.0, float(item["start"]) - NATIVE_REEL_CONTEXT_SECONDS)
        end = min(max(source_end, float(item["end"])), float(item["end"]) + NATIVE_REEL_CONTEXT_SECONDS)
        if windows and start <= windows[-1]["end"] + NATIVE_REEL_MERGE_GAP_SECONDS:
            windows[-1]["end"] = max(windows[-1]["end"], end)
        else:
            windows.append({"start": start, "end": end})
    return windows


def _native_reel_duration(items: list[dict[str, Any]], source_end: float) -> float:
    return sum(
        max(0.0, item["end"] - item["start"])
        for item in _native_reel_windows(items, source_end=source_end)
    )


def build_native_video_identity_groups(
    rows: list[dict[str, Any]],
    marked_rows: list[dict[str, Any]],
    *,
    source_duration: float | None = None,
    dialogue_row_indexes: set[int] | None = None,
    include_boundary_review: bool = True,
    dialogue_classification_verified: bool = True,
) -> dict[str, Any]:
    """Build compact, ordered dialogue reels without sample-specific timestamps."""

    if len(rows) != len(marked_rows):
        raise ValueError("原生视频身份识别的源字幕与标注行数不一致")
    source_end = max(
        [float(source_duration or 0.0), *[row_time_range(row)[1] for row in rows]],
    )
    core_rows: dict[int, dict[str, Any]] = {}
    # Every candidate, including short arrival/roll-call wording, must reach
    # the source-video decision.  The subtitle text can describe a person
    # being announced, but it cannot establish who produced the sound.  Keep
    # this list for the response shape and diagnostics, but never populate it
    # from a text pattern.
    fixed_decisions: list[dict[str, Any]] = []
    for index, (source, marked) in enumerate(zip(rows, marked_rows)):
        start, end = row_time_range(source)
        text = str(source.get("body") or "").strip()
        marked_parts = parse_marked_parts(str(marked.get("body") or ""))
        evidence = source.get("speakerEvidence") if isinstance(source.get("speakerEvidence"), dict) else {}
        dialogue_detected = (
            index in dialogue_row_indexes
            if dialogue_row_indexes is not None
            else bool(marked_parts) or bool(
                evidence.get("dialogueDetected") and not evidence.get("narrationGuard")
            )
        )
        if not dialogue_detected:
            continue
        item = {
            "rowIndex": index,
            "rowId": f"r{index + 1:04d}",
            "start": start,
            "end": end,
            "text": text,
            # Subtitle wording never establishes how many voices speak within
            # a row.  A report such as “孙明上尉到” can contain the caller
            # and the person answering in the same timed subtitle.  Keep the
            # protocol capacity open and let the real audio/video evidence
            # decide the number of turns.
            "maxParts": 3,
            "classification": "dialogue" if dialogue_classification_verified else "dialogue_candidate",
            # The native-video pass must not inherit a named role from an
            # earlier marker pass. That marker can be stale or can identify
            # the person on screen instead of the person speaking. Only a
            # concrete unnamed identity (for example "军官" or "传令兵") is
            # safe to carry as a semantic constraint.
            "genericRole": next(
                (
                    str(part.get("role") or "").strip()
                    for part in marked_parts
                    if is_explicit_subtitle_identity_label(part.get("role"))
                    and is_generic_subtitle_identity_label(part.get("role"))
                ),
                "",
            ),
        }
        core_rows[index] = item

    fixed_indexes = {int(item["rowIndex"]) for item in fixed_decisions}
    model_rows: list[dict[str, Any]] = []
    candidate_indexes = set(core_rows)
    if include_boundary_review:
        for index in core_rows:
            if index - 1 >= 0:
                candidate_indexes.add(index - 1)
            if index + 1 < len(rows):
                candidate_indexes.add(index + 1)
    for index in sorted(candidate_indexes.difference(fixed_indexes)):
        if index in core_rows:
            model_rows.append(core_rows[index])
            continue
        source = rows[index]
        start, end = row_time_range(source)
        text = str(source.get("body") or "").strip()
        model_rows.append(
            {
                "rowIndex": index,
                "rowId": f"r{index + 1:04d}",
                "start": start,
                "end": end,
                "text": text,
                "maxParts": 3,
                "classification": "boundary_review",
                "genericRole": "",
            }
        )

    batches: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for item in model_rows:
        candidate = [*current, item]
        if current and (
            len(candidate) > NATIVE_REEL_MAX_ROWS
            or _native_reel_duration(candidate, source_end) > NATIVE_REEL_MAX_SECONDS
        ):
            batches.append(current)
            current = [item]
        else:
            current = candidate
    if current:
        batches.append(current)

    groups: list[dict[str, Any]] = []
    for group_index, batch in enumerate(batches, 1):
        windows = _native_reel_windows(batch, source_end=source_end)
        reel_cursor = 0.0
        mapped_windows: list[dict[str, float]] = []
        for window in windows:
            duration = window["end"] - window["start"]
            mapped_windows.append(
                {
                    "sourceStart": window["start"],
                    "sourceEnd": window["end"],
                    "reelStart": reel_cursor,
                    "reelEnd": reel_cursor + duration,
                }
            )
            reel_cursor += duration
        mapped_rows: list[dict[str, Any]] = []
        for item in batch:
            window = next(
                window
                for window in mapped_windows
                if window["sourceStart"] <= item["start"] and window["sourceEnd"] >= item["end"]
            )
            mapped_rows.append(
                {
                    **item,
                    "reelStart": window["reelStart"] + item["start"] - window["sourceStart"],
                    "reelEnd": window["reelStart"] + item["end"] - window["sourceStart"],
                }
            )
        groups.append(
            {
                "groupId": f"native{group_index:03d}",
                "rows": mapped_rows,
                "segments": mapped_windows,
                "duration": reel_cursor,
            }
        )
    return {
        "groups": groups,
        "fixedDecisions": fixed_decisions,
        "targetRowCount": len(core_rows) + len(fixed_decisions),
        "modelRowCount": len(model_rows),
    }


def _finish_group(groups: list[dict[str, Any]], items: list[dict[str, Any]], rows: list[dict[str, Any]]) -> dict[str, Any]:
    first_index = int(items[0]["rowIndex"])
    last_index = int(items[-1]["rowIndex"])
    return {
        "groupId": f"av{len(groups) + 1:03d}",
        "start": max(0.0, float(items[0]["start"]) - GROUP_CONTEXT_SECONDS),
        "end": float(items[-1]["end"]) + GROUP_CONTEXT_SECONDS,
        "rows": [dict(item) for item in items],
        "contextBefore": [str(row.get("body") or "").strip() for row in rows[max(0, first_index - 2) : first_index]],
        "contextAfter": [str(row.get("body") or "").strip() for row in rows[last_index + 1 : last_index + 3]],
    }


def build_role_candidates(
    source_entries: list[dict[str, Any]] | None,
    public_cast: list[dict[str, Any]] | None,
    explicit_roles: list[str] | tuple[str, ...],
    source_text: str = "",
    *,
    include_visual_identity_labels: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    source_terms: set[str] = set()
    source_aliases: dict[str, list[str]] = {}
    for item in source_entries or []:
        if not isinstance(item, dict):
            continue
        role_key = re.sub(r"\s+", "", str(item.get("role") or "").strip()).casefold()
        aliases = source_aliases.setdefault(role_key, [])
        for value in item.get("aliases") or []:
            alias = re.sub(r"\s+", "", str(value or "").strip())
            if alias and alias.casefold() != role_key and alias not in aliases:
                aliases.append(alias)
        for value in [item.get("role"), *(item.get("aliases") or [])]:
            clean = re.sub(r"\s+", "", str(value or "").strip())
            if len(clean) >= 2:
                source_terms.add(clean)

    def add(role: Any, actor: Any = "", description: Any = "", source: str = "source") -> None:
        clean_role = re.sub(r"\s+", "", str(role or "").strip())
        clean_actor = re.sub(r"\s+", "", str(actor or "").strip())
        clean_description = re.sub(r"\s+", " ", str(description or "").strip())[:160]
        key = clean_role.casefold()
        if not clean_role or key in seen or not is_usable_subtitle_identity_label(clean_role):
            return
        seen.add(key)
        candidates.append(
            {
                "roleId": f"R{len(candidates) + 1:03d}",
                "role": clean_role,
                "actor": clean_actor,
                "description": clean_description,
                # Public-cast entries are added first. Keep the same role's
                # source aliases even when its later source entry is deduped.
                "aliases": list(source_aliases.get(key, [])),
                "source": source,
            }
        )

    source_text_compact = re.sub(r"\s+", "", str(source_text or ""))
    source_generic_terms = {
        label
        for label in explicit_roles
        if label and label in source_text_compact
    }
    for item in public_cast or []:
        if isinstance(item, dict):
            role = re.sub(r"\s+", "", str(item.get("role") or "").strip())
            description = re.sub(r"\s+", " ", str(item.get("description") or "").strip())
            # A public cast table is a closed reference catalogue, not evidence
            # that every listed character is present in this subtitle.  A cast
            # row may enter the candidate set only when the source directory
            # names the role literally or a source-backed alias is explicitly
            # present in the cast row's description.  This preserves valid
            # mappings such as ``老方 -> 方明远`` while preventing unrelated
            # rows (for example ``老四``) from competing for a short utterance.
            description_is_scene_evidence = role in source_terms or any(
                term in description for term in source_terms
            ) or any(
                term in role for term in source_generic_terms
            )
            if not description_is_scene_evidence:
                continue
            add(
                role,
                item.get("actor"),
                description if description_is_scene_evidence else "",
                "public_cast_source_directory" if role in source_terms else "public_cast",
            )
    for item in source_entries or []:
        if isinstance(item, dict):
            add(item.get("role"), "", "", "source_directory")
    # Native video sees people who never identify themselves in the subtitle.
    # Its closed semantic vocabulary is available before the first request;
    # these labels still require that row's real audio/video evidence. Named
    # public characters retain the separate source-directory eligibility gate.
    # Text/shared callers keep their existing literal-source boundary.
    for role in explicit_roles:
        if role in source_generic_terms or include_visual_identity_labels:
            add(role, "", "", "visual_identity_vocabulary" if include_visual_identity_labels else "explicit_identity")
    return candidates, {item["roleId"]: item["role"] for item in candidates}


def build_unique_named_role_mappings(
    source_entries: list[dict[str, Any]] | None,
    public_cast: list[dict[str, Any]] | None,
) -> dict[str, str]:
    """Promote a generic in-video role only when the public cast match is unique."""

    public_rows = [item for item in public_cast or [] if isinstance(item, dict)]
    public_names = {
        re.sub(r"\s+", "", str(item.get("role") or "").strip())
        for item in public_rows
        if str(item.get("role") or "").strip()
    }
    mappings: dict[str, str] = {}
    for entry in source_entries or []:
        if not isinstance(entry, dict):
            continue
        source_role = re.sub(r"\s+", "", str(entry.get("role") or "").strip())
        if not source_role or source_role in public_names:
            continue
        terms = {
            re.sub(r"\s+", "", str(value or "").strip())
            for value in [source_role, *(entry.get("aliases") or [])]
            if len(re.sub(r"\s+", "", str(value or "").strip())) >= 2
        }
        matches = {
            re.sub(r"\s+", "", str(item.get("role") or "").strip())
            for item in public_rows
            if any(
                term in re.sub(
                    r"\s+",
                    "",
                    f"{item.get('role') or ''}{item.get('description') or ''}",
                )
                for term in terms
            )
        }
        # A source transcript often uses a kinship shorthand such as “大娘”
        # while the public cast uses the full in-film name “刘大娘”.  Promote
        # that shorthand only when exactly one public role contains it; an
        # ambiguous shorthand remains untouched.
        if len(matches) != 1:
            shorthand_matches = {
                public_name
                for public_name in public_names
                if source_role in public_name or any(
                    alias and alias in public_name
                    for alias in terms
                )
            }
            if len(shorthand_matches) == 1:
                matches = shorthand_matches
        matches.discard("")
        if len(matches) == 1:
            mappings[source_role] = next(iter(matches))
    return mappings


def response_format_for_group(group: dict[str, Any]) -> dict[str, Any]:
    rows = list(group.get("rows") or [])
    part_text_max = max([160, *[len(str(item.get("text") or "")) for item in rows]])
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "subtitle_audio_visual_identity",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["rows"],
                "properties": {
                    "rows": {
                        "type": "array",
                        "minItems": len(rows),
                        "maxItems": len(rows),
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["id", "kind", "voiceId", "confidence", "parts"],
                            "properties": {
                                "id": {"type": "string", "maxLength": 8},
                                "kind": {"type": "string", "enum": ["dialogue", "narration", "other"]},
                                "voiceId": {"type": "string", "maxLength": 4},
                                "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                                "parts": {
                                    "type": "array",
                                    "minItems": 1,
                                    "maxItems": 3,
                                    "items": {
                                        "type": "object",
                                        "additionalProperties": False,
                                        "required": ["text", "roleId"],
                                        "properties": {
                                            "text": {"type": "string", "maxLength": part_text_max},
                                            "roleId": {"type": "string", "maxLength": 8},
                                        },
                                    },
                                },
                            },
                        },
                    }
                },
            },
        },
    }


def response_shape_for_group(group: dict[str, Any]) -> dict[str, Any]:
    return {
        "rows": [
            {
                "id": item["rowId"],
                "kind": "dialogue",
                "voiceId": "S20",
                "confidence": "medium",
                "parts": [{"text": "x" * max(1, len(item["text"])), "roleId": "R999"}],
            }
            for item in group.get("rows") or []
        ]
    }


def build_messages(
    group: dict[str, Any],
    audio_path: Path | None,
    sheet_paths: list[Path],
    *,
    work_title: str,
    candidates: list[dict[str, Any]],
    inline_turn_audit: bool = False,
    has_audio: bool = True,
) -> list[dict[str, Any]]:
    if has_audio != (audio_path is not None):
        raise ValueError("字幕证据与原片音轨事实不一致")
    role_lines = []
    for item in candidates:
        evidence = f"，演员面部参照={item['actor']}" if item.get("actor") else ""
        description = f"，人物资料={item['description']}" if item.get("description") else ""
        aliases = f"，片内称呼={'、'.join(item['aliases'])}" if item.get("aliases") else ""
        source_label = {
            "public_cast": "公开演员表具名角色",
            "public_cast_source_directory": "公开演员表与片内角色目录共同确认的具名角色",
            "source_directory": "片内角色目录",
            "explicit_identity": "通用具体身份或声源",
        }.get(item.get("source"), "角色目录")
        role_lines.append(f"{item['roleId']}={item['role']}（{source_label}{evidence}{description}{aliases}）")
    row_lines = "\n".join(
        f"{item['rowId']} | {item['start']:.3f}-{item['end']:.3f}s | {item['text']}"
        for item in group.get("rows") or []
    )
    before = " / ".join(group.get("contextBefore") or []) or "无"
    after = " / ".join(group.get("contextAfter") or []) or "无"
    audit_instruction = (
        "本次只复核疑似在同一字幕行内换声的短句，上一遍既可能漏拆，也可能多拆。"
        "本次复核不改变行级分类 kind（保持首轮已确认的 dialogue 或 other，不得改判为 narration）；必须逐字听声线边界，"
        "并结合切镜前后的开口者；确认只有一个人时返回一个 part，确认换人时才返回两个或三个 parts。"
        "不能仅凭词语重复、称呼、语气词或画面切换拆分。例如同一人连续说“大爷好大爷好”或"
        "“你们好晚上没上班”仍是一个 part；只有声音确实变化时，“大娘好/哎哎”“你们好/哎呦”才拆开。"
        if inline_turn_audit
        else ""
    )
    prompt = f"""你是影视原声与连续画面联合说话人识别器。

已核实作品名：{work_title or '未知'}
本批连续原声绝对时间：{group['start']:.3f}-{group['end']:.3f} 秒
{audit_instruction}

角色ID目录（最终只能返回 roleId；演员姓名只用于看脸，字幕显示角色名）：
{chr(10).join(role_lines)}

前置只读上下文：{before}
后置只读上下文：{after}

逐行字幕：
{row_lines}

规则：
1. 必须同时听连续原声、看带绝对时间的连续画面，再逐行判断。kind=dialogue 只用于原片人物对白；剧情讲述、作者讲解、转场概括和同一主解说声音必须是 narration；设备或物体声音用 other。
   每行必须独立核对声线和嘴型：人物直接说出的完整交际句且有声线切换或嘴型同步时必须是 dialogue，即使它前后紧邻 narration；禁止把相邻几行一并判成解说。人物用比喻、讲道理或解释规则时仍然可能是原片对白，不能仅凭句子像讲解就判成 narration。
2. 镜头里出现的人不等于说话者。必须观察嘴部是否与声音同步；说话者在画外时，按连续声音与前后可见开口镜头确认，禁止把可见听者标成说话者。
3. voiceId 只表示本批中的同一声音，使用 S1-S20；narration 可以使用 N1；不得把 voiceId 当人物名。
4. 每行 parts 中的 text 必须从该行原文逐字连续复制。所有 parts 的 text 顺序拼接后必须与该行原文完全一致，不许改字、补字、删字或换标点。
5. high/medium 的 dialogue/other 每个 part 必须选择目录中的具体 roleId。narration 的唯一 part 必须使用 roleId=KEEP。禁止主角、配角、路人、人物1、原片、说话人编号等占位。
6. 一行若混入两个人的连续声音，按实际边界返回两个或三个 parts；没有混声只返回一个 part。字幕即使没有标点，也要听声线边界；尤其是“问句紧接肯定答复”“称呼或问候紧接回应”这类换声，必须拆成不同 parts。当前行开头若语法和声线仍在完成上一位说话人的问句，不能因为画面已经切到回答者，就把问句和回答全标成回答者。例如“对吗对呀”要核对是否为“上一位：对吗 / 回答者：对呀”，“大娘好哎哎”“你们好哎呦”也要核对问候与回应是否换声。被称呼的人、被介绍的人不是当前说话者。
7. 证据不足时返回 confidence=low、voiceId=""，parts 只有一个保留完整原文且 roleId=KEEP 的片段。本地会保留字幕并明确标为人物待核验；不得猜人物，也不得把不确定行改成旁白。
8. 已核实作品且公开演员表中存在该人物时，只要画面、声音、称呼或剧情能对应，就必须优先返回公开演员表里的具名角色；只有原片确实未给出姓名或无法可靠对应时，才可使用职业、关系等具体代称。重要配角同样执行，不得因为戏份少退化成“助理”等泛称。演员表只证明演员与角色的对应，不证明该角色出现在当前镜头；禁止因职业、年龄或“业主/员工”等泛化资料相近而猜一个具名角色。
9. 相邻画面中同一张脸、同一服装且同一连续声线，在没有清楚换人证据时必须保持同一 roleId 和 voiceId；不能在一个连续发言中途改成另一个演员表角色。标为“公开演员表与片内角色目录共同确认”的角色已确认在本片段出现，同脸连续发言时不得改猜为只存在于完整演员表、但片内目录未出现的角色。
10. 每个 id 恰好返回一次，只返回 JSON。
"""
    if not has_audio:
        prompt = f"""你是影视连续画面与字幕联合人物识别器。原片没有音轨。
已核实作品名：{work_title or '未知'}
本批绝对时间：{group['start']:.3f}-{group['end']:.3f} 秒
角色ID目录（演员姓名只用于看脸，最终只能返回角色ID）：
{chr(10).join(role_lines)}
前置只读上下文：{before}
后置只读上下文：{after}
逐行字幕：
{row_lines}

规则：
1. 只能根据连续画面、嘴型和字幕上下文判断。不能声称听到了原声、声线或音色；每行 voiceId 必须为空字符串。
2. kind=dialogue 表示人物对白；剧情讲述、作者讲解、转场概括用 narration；设备或物体字幕用 other。不能仅因画面出现人物就判为人物发言。
3. 镜头里的人可能只是听者，人物身份必须有实际开口画面、连续镜头或明确上下文支持；没有依据则 confidence=low，禁止猜测。
4. parts.text 必须逐字连续复制原行，顺序拼接后必须与原文完全一致，禁止改字、补字、删字或换标点。
5. high/medium 的 dialogue/other 每个 part 选择目录中的具体 roleId；narration 只有一个 part，roleId=KEEP。证据不足时返回 confidence=low、一个保留完整原文且 roleId=KEEP 的 part，voiceId=""，人物待核验；不得猜人物，也不得把不确定行改成旁白。
6. 只有连续画面和上下文明确显示行内换人，才拆成两三个 parts，否则返回一个 part。不能按语气词或切镜自行拆分。
7. confidence 只能为 high、medium、low。资料只证明演员与角色的对应，不能证明人物正在发言；同一人物连续发言保持同一 roleId。
8. 每个 id 恰好返回一次，只返回 JSON。
"""
    content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    if audio_path is not None:
        encoded_audio = base64.b64encode(audio_path.read_bytes()).decode("ascii")
        content.append({"type": "input_audio", "input_audio": {"data": encoded_audio, "format": "wav"}})
    for index, sheet in enumerate(sheet_paths, 1):
        mime = mimetypes.guess_type(sheet.name)[0] or "image/jpeg"
        encoded = base64.b64encode(sheet.read_bytes()).decode("ascii")
        content.append({"type": "text", "text": f"连续画面接触表 {index}/{len(sheet_paths)}："})
        content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}})
    return [
        {"role": "system", "content": "只依据提供的原片证据逐行识别人物，只返回指定 JSON。"},
        {"role": "user", "content": content},
    ]


def native_video_voice_ids(group: dict[str, Any], *, has_audio: bool = True) -> list[str]:
    # At most one distinct voice per allowed part. This is an input-derived
    # identifier namespace, not a limit on how many people a film can contain.
    count = sum(int(row.get("maxParts") or 1) for row in group.get("rows") or []) if has_audio else 0
    return ["NONE", *(f"V{index}" for index in range(1, count + 1))]


def native_video_response_format(
    group: dict[str, Any], *, role_by_id: dict[str, str], has_audio: bool = True,
) -> dict[str, Any]:
    """The model selects identity and source boundaries; it never rewrites OCR."""
    source_rows = group.get("rows") or []
    max_length = max(len(row["text"]) for row in source_rows)
    max_parts = min(3, max(int(row.get("maxParts") or 1) for row in source_rows))
    voices = native_video_voice_ids(group, has_audio=has_audio)
    row_schema = {
            "type": "object", "additionalProperties": False,
            "required": ["kind", "confidence", "parts"],
            "properties": {
                "kind": {"type": "string", "enum": ["dialogue", "narration", "other"]},
                "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                "parts": {
                    "type": "array", "minItems": 1, "maxItems": max_parts,
                    "items": {
                        "type": "object", "additionalProperties": False,
                        "required": ["sourceEnd", "roleId", "voiceId", "voiceDescription"],
                        "properties": {
                            "sourceEnd": {"type": "integer", "minimum": 1, "maximum": max_length},
                            "roleId": {"type": "string", "enum": ["KEEP", *role_by_id]},
                            "voiceId": {"type": "string", "enum": voices},
                            "voiceDescription": {"type": "string", "maxLength": 80},
                        },
                    },
                },
            },
    }
    return {
        "type": "json_schema",
        "json_schema": {"name": "subtitle_native_video_identity", "strict": True,
                        "schema": {"type": "object", "additionalProperties": False,
                                   "required": ["rows"], "properties": {
                                       "rows": {"type": "array", "minItems": len(source_rows),
                                                "maxItems": len(source_rows), "items": row_schema}}}},
    }


def decode_native_video_source_response(raw, group):
    """Project strictly validated offsets onto this request's immutable source."""
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("原生视频身份识别返回了重复字段")
            result[key] = value
        return result

    payload = (
        json.loads(strip_complete_json_code_fence(raw), object_pairs_hook=unique_object)
        if not isinstance(raw, dict)
        else raw
    )
    if not isinstance(payload, dict) or set(payload) != {"rows"} or not isinstance(payload["rows"], list):
        raise ValueError("原生视频身份识别未返回固定顺序分段位置列表")
    expected = group.get("rows") or []
    if len(payload["rows"]) != len(expected):
        raise ValueError("原生视频身份识别返回了多余或遗漏行")
    rows = []
    for source, value in zip(expected, payload["rows"]):
        if not isinstance(value, dict) or set(value) != {"kind", "confidence", "parts"}:
            raise ValueError("原生视频身份识别行结构无效")
        parts = value["parts"]
        if not isinstance(parts, list) or not 1 <= len(parts) <= int(source.get("maxParts") or 1):
            raise ValueError("原生视频身份识别分段数量无效")
        start = 0
        normalized = []
        for part in parts:
            if not isinstance(part, dict) or set(part) != {"sourceEnd", "roleId", "voiceId", "voiceDescription"}:
                raise ValueError("原生视频身份识别分段位置结构无效")
            end = part["sourceEnd"]
            if type(end) is not int or not start < end <= len(source["text"]):
                raise ValueError(f"第 {int(source['rowIndex']) + 1} 行分段位置无效，已保留提取的字幕")
            normalized.append({"text": source["text"][start:end],
                               **{k: part[k] for k in ["roleId", "voiceId", "voiceDescription"]}})
            start = end
        if start != len(source["text"]):
            raise ValueError(f"第 {int(source['rowIndex']) + 1} 行分段未覆盖完整原文，已保留提取的字幕")
        rows.append({"id": source["rowId"], "kind": value["kind"], "confidence": value["confidence"], "parts": normalized})
    return {"rows": rows}


def normalize_native_video_wire_response(
    raw: Any,
    group: dict[str, Any],
    role_by_id: dict[str, str],
    *,
    has_audio: bool = True,
) -> Any:
    """Repair only flat-schema cross-field LLM quirks; never invent text or roles."""

    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("原生视频身份识别返回了重复字段")
            result[key] = value
        return result

    if isinstance(raw, (dict, list)):
        payload = raw
    else:
        try:
            payload = json.loads(strip_complete_json_code_fence(raw), object_pairs_hook=unique_object)
        except Exception:
            return raw
    expected = group.get("rows") or []
    wrapped_top_level_list = False
    if (
        isinstance(payload, list)
        and len(payload) == len(expected)
        and all(isinstance(item, dict) and set(item) == {"kind", "confidence", "parts"} for item in payload)
    ):
        payload = {"rows": payload}
        wrapped_top_level_list = True
    if not isinstance(payload, dict) or set(payload) != {"rows"} or not isinstance(payload["rows"], list):
        return raw
    if len(payload["rows"]) != len(expected):
        return raw
    allowed_voice_ids = set(native_video_voice_ids(group, has_audio=has_audio))

    def is_unverified_non_speaker_other(
        source_row: dict[str, Any],
        row_kind: str,
        row_parts: list[dict[str, Any]],
    ) -> bool:
        # Silent on-screen text (watermarks, IDs, game-show tile graphics) on
        # rows that were never verified as dialogue. Prompt rule 2 tells the
        # model to return narration for such text, while older answers used
        # other; both are non-speaker as long as the model attached no voice.
        # Real narration always carries the narrator's voiceId, and verified
        # dialogue rows (classification == "dialogue") never reach this path.
        return bool(
            has_audio
            and source_row.get("classification") in {"dialogue_candidate", "boundary_review"}
            and row_kind in {"other", "narration"}
            and all(
                part["roleId"] == "KEEP"
                and part["voiceId"] == "NONE"
                and not part["voiceDescription"].strip()
                for part in row_parts
            )
        )

    def abstain_row(source_row: dict[str, Any], *, preferred_kind: str = "") -> dict[str, Any]:
        abstain_kind = preferred_kind if preferred_kind in {"dialogue", "other"} else (
            "dialogue"
            if source_row.get("classification") in {"dialogue", "dialogue_candidate"}
            else "other"
        )
        return {
            "kind": abstain_kind,
            "confidence": "low",
            "parts": [
                {
                    "sourceEnd": len(source_row["text"]),
                    "roleId": "KEEP",
                    "voiceId": "NONE",
                    "voiceDescription": "",
                }
            ],
        }

    normalized_rows: list[Any] = []
    changed = wrapped_top_level_list
    for source, value in zip(expected, payload["rows"]):
        if not isinstance(value, dict) or set(value) != {"kind", "confidence", "parts"}:
            normalized_rows.append(value)
            continue
        text_len = len(source["text"])
        max_parts = max(1, int(source.get("maxParts") or 1))
        kind = value["kind"]
        confidence = value["confidence"]
        parts = value["parts"]
        if (
            kind not in {"dialogue", "narration", "other"}
            or confidence not in {"high", "medium", "low"}
            or not isinstance(parts, list)
            or not parts
            or any(
                not isinstance(part, dict)
                or set(part) != {"sourceEnd", "roleId", "voiceId", "voiceDescription"}
                or not isinstance(part["roleId"], str)
                or not isinstance(part["voiceId"], str)
                or not isinstance(part["voiceDescription"], str)
                or type(part["sourceEnd"]) is not int
                for part in parts
            )
        ):
            normalized_rows.append(value)
            continue

        if confidence == "low":
            if is_unverified_non_speaker_other(source, kind, parts):
                canonical = {
                    "kind": "narration",
                    "confidence": "high",
                    "parts": [
                        {
                            "sourceEnd": text_len,
                            "roleId": "KEEP",
                            "voiceId": "NONE",
                            "voiceDescription": "",
                        }
                    ],
                }
                if canonical != value:
                    changed = True
                normalized_rows.append(canonical)
                continue
            target_kind = "dialogue" if (source.get("classification") == "dialogue" and kind == "narration") else kind
            canonical = {
                "kind": target_kind,
                "confidence": "low",
                "parts": [
                    {
                        "sourceEnd": text_len,
                        "roleId": "KEEP",
                        "voiceId": "NONE",
                        "voiceDescription": "",
                    }
                ],
            }
            if canonical != value:
                changed = True
            normalized_rows.append(canonical)
            continue

        if kind == "narration":
            if source.get("classification") == "dialogue":
                changed = True
                normalized_rows.append(abstain_row(source, preferred_kind="dialogue"))
                continue
            first_voice = parts[0]["voiceId"] if has_audio and parts[0]["voiceId"] in allowed_voice_ids else "NONE"
            first_desc = parts[0]["voiceDescription"][:80] if has_audio else ""
            canonical = {
                "kind": "narration",
                "confidence": confidence,
                "parts": [
                    {
                        "sourceEnd": text_len,
                        "roleId": "KEEP",
                        "voiceId": first_voice,
                        "voiceDescription": first_desc,
                    }
                ],
            }
            if canonical != value:
                changed = True
            normalized_rows.append(canonical)
            continue

        sanitized_parts: list[dict[str, Any]] = []
        missing_role = False
        for part in parts:
            role_id = part["roleId"]
            if role_id == "KEEP" or not role_by_id.get(role_id):
                missing_role = True
                break
            v_id = part["voiceId"] if has_audio and part["voiceId"] in allowed_voice_ids else "NONE"
            v_desc = part["voiceDescription"][:80] if has_audio else ""
            sanitized_parts.append(
                {
                    "sourceEnd": part["sourceEnd"],
                    "roleId": role_id,
                    "voiceId": v_id,
                    "voiceDescription": v_desc,
                }
            )
        if missing_role:
            changed = True
            normalized_rows.append(
                {
                    "kind": "narration",
                    "confidence": confidence,
                    "parts": [
                        {
                            "sourceEnd": text_len,
                            "roleId": "KEEP",
                            "voiceId": "NONE",
                            "voiceDescription": "",
                        }
                    ],
                }
                if is_unverified_non_speaker_other(source, kind, parts)
                else abstain_row(source, preferred_kind=kind)
            )
            continue

        if len(sanitized_parts) > max_parts:
            unique_roles = {item["roleId"] for item in sanitized_parts}
            if len(unique_roles) == 1:
                sanitized_parts = [{**sanitized_parts[0], "sourceEnd": text_len}]
            else:
                changed = True
                normalized_rows.append(
                {
                    "kind": "narration",
                    "confidence": confidence,
                    "parts": [
                        {
                            "sourceEnd": text_len,
                            "roleId": "KEEP",
                            "voiceId": "NONE",
                            "voiceDescription": "",
                        }
                    ],
                }
                if is_unverified_non_speaker_other(source, kind, parts)
                else abstain_row(source, preferred_kind=kind)
            )
                continue

        if len(sanitized_parts) == 1:
            if sanitized_parts[0]["sourceEnd"] != text_len:
                sanitized_parts = [{**sanitized_parts[0], "sourceEnd": text_len}]
        else:
            ends = [item["sourceEnd"] for item in sanitized_parts]
            strictly_valid = (
                all(0 < end <= text_len for end in ends)
                and all(prev < curr for prev, curr in zip(ends, ends[1:]))
                and ends[-1] == text_len
            )
            if not strictly_valid:
                unique_roles = {item["roleId"] for item in sanitized_parts}
                internal_ends = ends[:-1]
                internal_valid = (
                    all(0 < end < text_len for end in internal_ends)
                    and all(prev < curr for prev, curr in zip(internal_ends, internal_ends[1:]))
                )
                if len(unique_roles) == 1:
                    sanitized_parts = [{**sanitized_parts[0], "sourceEnd": text_len}]
                elif internal_valid:
                    sanitized_parts = [
                        *sanitized_parts[:-1],
                        {**sanitized_parts[-1], "sourceEnd": text_len},
                    ]
                else:
                    changed = True
                    normalized_rows.append(
                {
                    "kind": "narration",
                    "confidence": confidence,
                    "parts": [
                        {
                            "sourceEnd": text_len,
                            "roleId": "KEEP",
                            "voiceId": "NONE",
                            "voiceDescription": "",
                        }
                    ],
                }
                if is_unverified_non_speaker_other(source, kind, parts)
                else abstain_row(source, preferred_kind=kind)
            )
                    continue

        canonical = {
            "kind": kind,
            "confidence": confidence,
            "parts": sanitized_parts,
        }
        if canonical != value:
            changed = True
        normalized_rows.append(canonical)

    return {"rows": normalized_rows} if changed else payload


def merge_inline_turn_audit_decisions(
    decisions: list[dict[str, Any]],
    audit_decisions: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[int], list[str]]:
    """Merge second-pass turn splits while locking first-pass row classification."""

    audited_by_id = {
        str(item.get("rowId") or ""): item
        for item in audit_decisions
        if isinstance(item, dict)
    }
    merged_decisions: list[dict[str, Any]] = []
    corrected_rows: list[int] = []
    preserved_rows: list[str] = []
    for item in decisions:
        row_id = str(item.get("rowId") or "")
        audited = audited_by_id.get(row_id)
        if audited is None:
            merged_decisions.append(item)
            continue
        first_kind = str(item.get("kind") or "")
        audit_kind = str(audited.get("kind") or "")
        audit_confidence = str(audited.get("confidence") or "")
        if audit_confidence == "low" and str(item.get("confidence") or "") != "low":
            preserved_rows.append(row_id)
            merged_decisions.append(item)
            continue
        if audit_kind != first_kind:
            preserved_rows.append(row_id)
            if first_kind in {"dialogue", "other"} and audit_kind in {"dialogue", "other"}:
                merged = {
                    **item,
                    "kind": first_kind,
                    "voiceId": audited.get("voiceId"),
                    "confidence": audited.get("confidence"),
                    "parts": audited.get("parts"),
                }
            else:
                merged_decisions.append(item)
                continue
        else:
            merged = {
                **item,
                "voiceId": audited.get("voiceId"),
                "confidence": audited.get("confidence"),
                "parts": audited.get("parts"),
            }
        if merged.get("parts") != item.get("parts"):
            corrected_rows.append(int(item.get("rowIndex") or 0) + 1)
        merged_decisions.append(merged)
    return merged_decisions, corrected_rows, preserved_rows


def native_video_response_shape(group: dict[str, Any], *, has_audio: bool = True) -> dict[str, Any]:
    """Representative position-only response for output-budget calculation."""
    voice = max(native_video_voice_ids(group, has_audio=has_audio), key=len)
    return {"rows": [{
        "kind": "dialogue", "confidence": "medium", "parts": [
            {"sourceEnd": len(item["text"]), "roleId": "R999", "voiceId": voice,
             "voiceDescription": "青年男声，音色较低，语速较快" if has_audio else ""}
            for _ in range(int(item.get("maxParts") or 1))]}
        for item in group.get("rows") or []]}


def build_native_video_messages(
    group: dict[str, Any],
    reel_path: Path,
    *,
    work_title: str,
    candidates: list[dict[str, Any]],
    all_rows: list[dict[str, Any]],
    has_audio: bool,
    voice_evidence: dict[str, Any] | None = None,
    inline_turn_audit: bool = False,
    turn_frame_sheets: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    def video_timestamp(seconds: float) -> str:
        milliseconds = round(float(seconds) * 1000)
        minutes, remainder = divmod(milliseconds, 60_000)
        return f"{minutes:02d}:{remainder / 1000:06.3f}"

    role_lines = "\n".join(
        f"{item['roleId']}={item['role']} | 演员={item.get('actor') or '未知'} | {item.get('description') or ''}"
        + (f" | 片内称呼={'、'.join(item['aliases'])}" if item.get('aliases') else "")
        for item in candidates
    )
    transcript_rows = list(enumerate(all_rows))
    if inline_turn_audit and group.get("transcriptRowIds") is not None:
        allowed_ids = {str(row_id) for row_id in group.get("transcriptRowIds") or []}
        transcript_rows = [
            (index, row) for index, row in enumerate(all_rows)
            if f"r{index + 1:04d}" in allowed_ids
        ]
    transcript = "\n".join(
        f"r{index + 1:04d} | {video_timestamp(row_time_range(row)[0])}-{video_timestamp(row_time_range(row)[1])} | "
        f"{str(row.get('body') or '').strip()}"
        for index, row in transcript_rows
    )
    role_context_lines = "\n".join(
        f"{item.get('rowId')} | 首轮声画参照人物={'、'.join(item.get('roles') or []) or '未确认'}"
        + (f" | 首轮声线={item.get('voiceId')}" if item.get("voiceId") else "")
        for item in group.get("contextRoleRows") or []
        if isinstance(item, dict)
    ) or "无"
    row_role_reference: dict[str, list[str]] = {}
    for item in group.get("contextRoleRows") or []:
        if not isinstance(item, dict):
            continue
        row_id = str(item.get("rowId") or "").strip()
        roles = [str(role).strip() for role in item.get("roles") or [] if str(role).strip()]
        if row_id and roles:
            row_role_reference.setdefault(row_id, [])
            for role in roles:
                if role not in row_role_reference[row_id]:
                    row_role_reference[row_id].append(role)
    row_lines = "\n".join(
        f"返回位置{position}={item['rowId']} | 证据视频 {video_timestamp(item['reelStart'])}-{video_timestamp(item['reelEnd'])} | "
        f"原片 {video_timestamp(item['start'])}-{video_timestamp(item['end'])} | "
        f"分类要求={'已确认原片对白' if item.get('classification') == 'dialogue' else '文字对白候选' if item.get('classification') == 'dialogue_candidate' else '对白边界复核'} | "
        f"未具名身份保留={item.get('genericRole') or '无'} | 最多{item['maxParts']}个发声者 | "
        f"原文字符数={len(item['text'])} | 字符位置={json.dumps(dict(enumerate(item['text'], 1)), ensure_ascii=False)} | {item['text']}"
        for position, item in enumerate(group.get("rows") or [], 1)
    )
    evidence_description = (
        "每个片段都保留连续原声和连续画面。"
        if has_audio else
        "原片没有音轨，证据视频只包含连续画面，不存在可以听取的声音。"
    )
    identity_instruction = (
        "同时听原声、看对应时间的嘴型和连续镜头，识别真正发声者。"
        if has_audio else
        "根据对应时间的连续画面、嘴型、字幕和前后回合判断人物；不得声称听到声音或识别出声线。每个 part 的 voiceId 必须为 NONE（没有声线），voiceDescription 必须为空字符串。"
    )
    classification_evidence = "原声与嘴型" if has_audio else "画面、嘴型和字幕上下文"
    turn_evidence = "声音确实换人" if has_audio else "连续画面确实显示说话人物换人"
    name_evidence = "画面、声线、连续回合和称呼" if has_audio else "画面、连续回合和称呼"
    continuity_evidence = "同脸、同声线" if has_audio else "同脸"
    group_evidence = "原声是多人重叠或前后字幕明确写到" if has_audio else "画面明确显示多人同时开口且前后字幕写到"
    part_voice_instruction = (
        "OCR一行不是一个说话回合。voiceId和voiceDescription都放到各个parts中，不放在行级；"
        "voiceDescription只描述实际音轨音色、男女声，不写剧情角色。先听出每次真实换声，再按对应人物分parts；"
        "哎、嗯等简短回应也是独立发声，若与前文换声必须分part。单人自我重复或停顿不得拆人。"
        "同一声线在不同字幕行保持同一voiceId，画面切到别人不改变voiceId。"
        f"voiceId只能使用V1 至 {native_video_voice_ids(group)[-1]}，无法确认声音时使用NONE（没有声线）；"
        "编号不是人物姓名，不得写姓名、音色描述或组合编号。旁白也使用这套声音编号，voiceDescription单独描述音色。"
        if has_audio else
        "OCR一行可能含不同人物的话。完全根据连续画面判断是否换人，不按标点、语气词或停顿编造多人。"
        "voiceId和voiceDescription只放在各个parts中，voiceId必须为NONE（没有声线），voiceDescription必须为空字符串，不放在行级。"
    )
    audit_instruction = (
        "这是第二次同句换声复核。只复核列出的短句，上一轮可能漏拆或多拆。"
        "本次复核不改变行级分类 kind（保持首轮已确认的 dialogue 或 other，不得改判为 narration），只核对行内是否换声与对应角色。"
        "必须重新听证据视频中的声线边界；确认单人就只返回一个part，确认真实换声才拆成两个或三个parts。"
        "不能因为词语重复、称呼、语气词或画面切换就拆分。只有原声边界和声线对照共同支持换人时才拆；如果声段连续、同一可见人物从句首到句尾持续开口，整行只保留一个part，不要按‘姓名+到’的语义臆造问答。"
        "若整句是‘报告某某上尉到/来了’这类勤务通报，听到的是传令兵完整报告时只返回一个传令兵part，不把被通报姓名拆给会谈人物。"
        if inline_turn_audit else ""
    )
    voice_comparisons = ""
    if has_audio and voice_evidence:
        measured_role_lines: list[str] = []
        track_rows: dict[str, list[str]] = {}
        for evidence_row in voice_evidence.get("rows") or []:
            if not isinstance(evidence_row, dict):
                continue
            row_id = str(evidence_row.get("id") or "").strip()
            for segment in evidence_row.get("segments") or []:
                if not isinstance(segment, dict):
                    continue
                track_id = str(segment.get("trackId") or "").strip()
                if track_id and row_id:
                    track_rows.setdefault(track_id, [])
                    if row_id not in track_rows[track_id]:
                        track_rows[track_id].append(row_id)
            references: list[str] = []
            for neighbor in evidence_row.get("nearest") or []:
                if not isinstance(neighbor, dict):
                    continue
                neighbor_id = str(neighbor.get("id") or "").strip()
                roles = row_role_reference.get(neighbor_id, [])
                if roles:
                    references.append(
                        f"{neighbor_id}={'、'.join(roles)}({neighbor.get('cosine')})"
                    )
            if references:
                measured_role_lines.append(
                    f"{evidence_row.get('id')} 的实测声音最近邻已确认人物：" + "，".join(references)
                )
        voice_comparisons = (
            "本机先用说话人时间段切分，再测量每个实际发声段的声音对照（不是人物身份，也不是概率）：\n"
            + json.dumps(voice_evidence.get("rows") or [], ensure_ascii=False, separators=(",", ":"))
            + "\n每行的segments是该行实际检测到的连续发声段；trackId只代表本卷内的声音轨道，不是人物姓名。"
            "segments是声音模型的预测，不是已确认的人物回合；短回应、重叠声音可能漏分或错分。即使只有一个segment，也必须听完整原声并核对连续嘴型；确有两个发声者时仍应拆parts。"
            "若某行的overlapDiagnostics.type为nested_short_overlap，短段被长段完全包含，sequentialBoundary=false；这只是分段器重叠伪影，不能单独作为连续换声或第二个字幕part的依据。"
            "同一个trackId表示模型把这些片段聚为相似声音，不能据此强制相同roleId；"
            "实际原声与嘴型确认换人时，应按实际发声者分段；不能把模型自己填写的voiceId、人物名或上一行标签反过来当作trackId证据。\n"
            + (
                "本卷声音聚类覆盖行（辅助证据）：\n"
                + "\n".join(
                    f"{track_id} -> {'、'.join(row_ids)}"
                    for track_id, row_ids in sorted(track_rows.items())
                )
                + "\n"
                if track_rows else ""
            )
            + "nearest是本卷声音最相似的其他行，cosine越大越相似。短句、多人同声、背景音乐会影响数值，不能仅凭最近邻强行分组或给人物命名。"
            "对照声音最接近的行，结合各自时间内的开口者确认人物；切到听者镜头不表示声音换人。"
            + ("\n本轮已有角色参照与实测声音最近邻的对应关系（只作为声线连续性证据）：\n"
               + "\n".join(measured_role_lines)
               if measured_role_lines else "")
            + (
                "\n本机从同一原片音频计算出的行内声能边界候选（这是原片音频测得的复核重点，不是字幕文字推断；仍需结合该时刻的连续画面和实际声线确认是否换人）：\n"
                + "\n".join(
                    f"{item.get('rowId')}={float(item.get('boundarySeconds')):.3f}s "
                    f"（行内 {float(item.get('rowStart')):.3f}-{float(item.get('rowEnd')):.3f}s）"
                    for item in voice_evidence.get("audioBoundaries") or []
                    if isinstance(item, dict)
                    and isinstance(item.get("boundarySeconds"), (int, float))
                    and isinstance(item.get("rowStart"), (int, float))
                    and isinstance(item.get("rowEnd"), (int, float))
                )
                if any(isinstance(item, dict) for item in voice_evidence.get("audioBoundaries") or [])
                else ""
            )
            + "你返回的 voiceId 必须反映原声，不能用自己填的 voiceId 反过来证明姓名正确。\n"
        )
        external_refs = [
            item for item in voice_evidence.get("externalVoiceReferences") or []
            if isinstance(item, dict) and item.get("nearest")
        ]
        if external_refs:
            voice_comparisons += (
                "跨证据卷的已确认单人声线对照（只作为声音证据，不是自动角色赋值）：\n"
                + json.dumps(external_refs, ensure_ascii=False, separators=(",", ":"))
                + "\n这些对照来自本片前面已经完成声画核对的单人片段。当前片段若与某个已确认片段相似，应优先保持同一实际发声者；画面中的听者不能覆盖声音对照。\n"
            )
            if inline_turn_audit and any(
                len(item.get("segments") or []) >= 2
                and any((segment.get("nearest") or []) for segment in item.get("segments") or [])
                for item in external_refs
            ):
                voice_comparisons += (
                    "目标行的跨卷声音对照已经按音频边界分成多个区间。若相邻区间的最高相似角色不同，"
                    "必须按这些真实声音区间拆成对应 parts；即使画面只看见一个听者，也不能把后一个回应并回前一个人。"
                    "第一段角色优先结合边界前的连续发言和前后行声线确定，第二段按该区间的最高相似声音确定。\n"
                )
    if inline_turn_audit and has_audio and voice_evidence:
        voice_comparisons += (
            "二次复核必须优先使用下面的本机逐句声音对照，不能把相邻行的角色标签当成声音证据。"
            "若目标行的声音与前后行明显不同，应按目标行实际声音重新选角色；若声音相同，才保持连续角色。\n"
        )
    prompt = f"""你是影视原片人物识别器。证据视频由同一原片按时间顺序拼接，{evidence_description}所有时间为分:秒.毫秒；请按目标行的“证据视频”时间定位附件，原片时间仅用于对应全片字幕上下文。

作品名：{work_title or '未知'}
角色ID目录（最终只能返回 roleId）：
{role_lines}

全片字幕上下文（只用于理解剧情、称呼和前后关系，不需要返回）：
{transcript}

复核目标附近首轮声画参照（只读，不能代替本次重新听声看画；目标行本身不提供预设人物）：
{role_context_lines}

需要判断的原片对白行：
{row_lines}

{audit_instruction}

{voice_comparisons}
规则：
1. 对每个目标行{identity_instruction}镜头里出现的人不等于说话者，被称呼、被介绍或被通报的人不等于说话者。
2. 分类要求=已确认原片对白的行，kind 必须是 dialogue 或 other；文字对白候选只是基于文字的初判，必须和对白边界复核一样，根据{classification_evidence}独立返回 dialogue、other 或 narration。other 仅用于原片中实际发声的设备或群体反应（如收音机、手机、电脑、众人）；解说员转述人物的话，以及画面水印、角标、编号等原片无人发声的纯画面文字，均返回 narration，不因画面中的人物开口或文字像台词就视为该人物发声。narration 的唯一 part 使用 roleId=KEEP。
3. 不返回字幕文字。每个part只返回sourceEnd、roleId、voiceId、voiceDescription；sourceEnd为该段结束处从行首累计的字符数（首字符为1，标点和简繁字都各算1）。同一行sourceEnd严格递增，末段必须等于该行原文总字符数；只有一人时sourceEnd为完整字符数。程序按这些位置读取原字幕。只有{turn_evidence}时才拆分，且不得超过该行给出的发声人数上限。
4. “某某上尉到”“某某团长来了”等只是字幕线索，不是人物答案。先听实际原声、找真实换声并核对当前时间的嘴型：只有证据确实显示这是画外或镜头内的勤务通报时才可使用传令兵；勤务通报整句是传令兵在报告时，整句只保留一个传令兵 part，不要把被通报的姓名或军衔另分给会谈军官。此类行若标有“未具名身份保留=传令兵”，该身份是当前行发声者的具体身份，优先选择目录中的传令兵；不要把姓名或军衔当成发声者，也不要拆成会谈人物加姓名人物；只有视频明确显示当前画面人物先说姓名、随后另一人应答，且这两个声音都属于该字幕行，才按实际换声拆分。军官在会谈中转达上级请求、回答询问或连续说明情况时仍是军官，不能因为他提到上级或部队就改叫传令兵。开场连续说“副总指挥想知道、贵军中是否有人想看看、独立团”等会谈说明属于军官连续发言；只有明确的“报告/到/来了”勤务通报才考虑传令兵或士兵。
5. 连续对白的角色必须由整段声音和前后回合共同确认：开场同一男性连续回应、道歉或解释时，不能因为第一句短、画面切换或角色目录里有另一个男性配角就换人；如果当前行是短促开场片段，且后面连续两行以上由同一声音完成，先按这段连续声音确认同一角色，再保持整段角色一致。先确认声音边界，再在同一连续回合内保持同一角色。镜头中的听者、被称呼者和被介绍者都不能抢走当前发声者的台词。
6. 被介绍或被称呼的人名后紧接的短回应，必须按回应发生时的实际声音归给回应者；不要因为上一句提到某人、画面看着某人或角色目录中某人姓名更醒目，就把“嗯、哎、对”等回应归给被介绍者。
7. 短促的“好”“漂亮”“好样的”等若{group_evidence}众人、群众、全场、观众、士兵们齐声反应，使用众人；不能把群体反应分给镜头中的单个人。
8. 具名人物只在{name_evidence}共同支持时使用；{continuity_evidence}的连续发言必须保持相同角色。未具名身份保留不为“无”时，只能保留该职业身份或在证据直接证明时改为片内角色目录中的具名人物；禁止凭服装、场所或口吻把“军官”猜成“参谋”等更细身份。设备发声使用收音机、手机、电脑等具体设备名。禁止主角、配角、人物、原片、说话人编号等占位词。
9. 顶层必须返回形如 {{"rows": [...]}} 的 JSON 对象；rows必须是固定顺序数组，长度等于上面目标行数量；第1项对应返回位置1，第2项对应返回位置2，以此类推，不能调换、增删或重复位置。每项只含kind、confidence、parts，禁止输出rowId、id字段或字幕文字，程序按请求的固定位置绑定原行身份。只返回JSON。
10. high/medium 的 dialogue/other 必须选择目录内的具体 roleId，禁止使用KEEP或自行生成编号。证据不足以确认人物时必须按返回规则选择 confidence=low、一个sourceEnd为完整字符数且 roleId=KEEP、voiceId="NONE"、voiceDescription="" 的 part，不得编造人物或把不确定行改成旁白。
11. {part_voice_instruction}
"""
    encoded = base64.b64encode(Path(reel_path).read_bytes()).decode("ascii")
    frame_content: list[dict[str, Any]] = []
    for sheet in turn_frame_sheets or []:
        frame_content.extend([
            {"type": "text", "text": (
                f"{sheet['rowId']} 连续原片画面，图中T为原片秒数。按从左到右、从上到下查看。"
                "字幕显示时间不一定与发声起止重合；结合视频原声核对每个实际开口者，"
                "静态画面中的人物不能单独证明发声。"
            )},
            {"type": "image_url", "image_url": {
                "url": "data:image/jpeg;base64," + base64.b64encode(Path(sheet["path"]).read_bytes()).decode("ascii"),
                "detail": "high",
            }},
        ])
    return [
        {"role": "system", "content": "只识别影视原片中实际发声者，只返回指定 JSON。"},
        {
            "role": "user",
            "content": [
                {
                    "type": "video_url",
                    "video_url": {
                        "url": f"data:video/mp4;base64,{encoded}",
                        "mime_type": "video/mp4",
                        # Gemini's documented STATIC mode makes the provider use
                        # fixed-rate extraction instead of model-selected frames.
                        # Keep the requested fps beside it; the gateway must
                        # preserve both fields through its native converter.
                        "video_metadata": {
                            "fps": NATIVE_VIDEO_SAMPLING_FPS,
                            "media_processing": "STATIC",
                        },
                    },
                },
                {"type": "text", "text": prompt},
                *frame_content,
            ],
        },
    ]


def validate_native_video_response(
    raw: Any,
    group: dict[str, Any],
    role_by_id: dict[str, str],
    *,
    has_audio: bool = True,
    voice_evidence: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    payload = json.loads(strip_complete_json_code_fence(raw)) if not isinstance(raw, dict) else raw
    returned = payload.get("rows") if isinstance(payload, dict) else None
    if not isinstance(returned, list):
        raise ValueError("原生视频身份识别没有返回 rows")
    expected = {item["rowId"]: item for item in group.get("rows") or []}
    if len(returned) != len(expected):
        raise ValueError("原生视频身份识别返回的行数不完整")
    decisions: list[dict[str, Any]] = []
    allowed_voice_ids = set(native_video_voice_ids(group))
    seen: set[str] = set()
    for result in returned:
        if not isinstance(result, dict):
            raise ValueError("原生视频身份识别行结构无效")
        row_id = str(result.get("id") or "")
        if row_id not in expected or row_id in seen:
            raise ValueError("原生视频身份识别返回了未知或重复行")
        seen.add(row_id)
        source = expected[row_id]
        kind = str(result.get("kind") or "")
        confidence = str(result.get("confidence") or "")
        parts = result.get("parts")
        if confidence == "low":
            # Low confidence is an explicit abstention contract.  The model
            # must preserve the OCR text and use the wire-level KEEP/NONE
            # values; rejecting the whole response here used to turn one
            # uncertain speaker into a failed subtitle task.
            if not isinstance(parts, list) or len(parts) != 1 or not isinstance(parts[0], dict):
                raise ValueError(f"第 {int(source['rowIndex']) + 1} 行低置信结果必须保留为一个片段，已保留提取的字幕")
            abstention = parts[0]
            if (
                abstention.get("text") != source["text"]
                or abstention.get("roleId") != "KEEP"
                or abstention.get("voiceId") != "NONE"
                or abstention.get("voiceDescription") != ""
            ):
                raise ValueError(f"第 {int(source['rowIndex']) + 1} 行人物待核验：证据不足的结果未按 KEEP/NONE 协议保留原文，已保留提取的字幕")
        if "voiceId" in result:
            raise ValueError("人物标注的声线必须对应每段话，不能把一行多人合并为一条声线")
        if kind not in {"dialogue", "narration", "other"} or confidence not in {"high", "medium", "low"}:
            raise ValueError("原生视频身份识别返回了无效可信度")
        if source.get("classification") == "dialogue" and kind == "narration":
            raise ValueError(f"原生视频身份识别擅自把已确认对白改成旁白：{row_id}")
        if not isinstance(parts, list) or not 1 <= len(parts) <= int(source.get("maxParts") or 1):
            raise ValueError(f"原生视频身份识别擅自拆分了 {row_id}")
        normalized_parts: list[dict[str, str]] = []
        abstained_unknown_role = False
        for part_index, part in enumerate(parts, start=1):
            if not isinstance(part, dict):
                raise ValueError("原生视频身份识别 part 结构无效")
            text = str(part.get("text") or "")
            role_id = str(part.get("roleId") or "")
            voice_id, voice_description = part.get("voiceId"), part.get("voiceDescription")
            for field, value, label, limit in (
                ("voiceId", voice_id, "声线编号", 8),
                ("voiceDescription", voice_description, "声线描述", 80),
            ):
                location = f"第 {int(source['rowIndex']) + 1} 行第 {part_index} 段"
                if field not in part:
                    raise ValueError(f"{location}缺少{label}，已保留提取的字幕")
                if not isinstance(value, str):
                    raise ValueError(f"{location}的{label}必须为文字，已保留提取的字幕")
                if len(value) > limit:
                    raise ValueError(f"{location}的{label}有 {len(value)} 字，超过 {limit} 字限制，已保留提取的字幕")
            if not has_audio and (voice_id != "NONE" or voice_description):
                raise ValueError("无音轨视频的人物标注返回了不存在的声线，已保留提取的字幕")
            if voice_id not in allowed_voice_ids:
                raise ValueError(f"第 {int(source['rowIndex']) + 1} 行第 {part_index} 段的声线编号不在本批允许范围，已保留提取的字幕")
            # NONE is the declared wire value for absent evidence, not a
            # generated voice. Internal consumers retain their empty value.
            if voice_id == "NONE":
                voice_id = ""
            role = "" if role_id == "KEEP" else role_by_id.get(role_id, "")
            if not text:
                raise ValueError(f"{location}返回了空文字，已保留提取的字幕")
            if kind != "narration" and confidence != "low" and not role:
                # An out-of-catalogue role is not usable identity evidence.
                # Abstain for this row while preserving the source subtitle;
                # one invalid model label must not discard the whole batch.
                if source.get("classification") != "dialogue":
                    raise ValueError(
                        f"第 {int(source['rowIndex']) + 1} 行第 {part_index} 段的人物编号不在本次目录，已保留提取的字幕"
                    )
                abstained_unknown_role = True
                break
            if confidence == "low" and role_id != "KEEP":
                raise ValueError(f"{location}的低置信结果必须使用 KEEP，已保留提取的字幕")
            if kind == "narration" and role_id != "KEEP":
                raise ValueError(f"{location}的旁白使用了人物标记，已保留提取的字幕")
            generic_role = str(source.get("genericRole") or "").strip()
            if (
                generic_role
                and is_explicit_subtitle_identity_label(role)
                and role != generic_role
            ):
                role = generic_role
                role_id = "SOURCE_GENERIC"
            normalized_parts.append({"text": text, "roleId": role_id, "role": role,
                                     "voiceId": voice_id, "voiceDescription": voice_description})
        if abstained_unknown_role:
            decisions.append(
                {
                    "rowId": row_id,
                    "rowIndex": source["rowIndex"],
                    "kind": "dialogue"
                    if source.get("classification") in {"dialogue", "dialogue_candidate"}
                    else "narration",
                    "voiceId": "",
                    "confidence": "low",
                    "parts": [
                        {
                            "text": source["text"],
                            "roleId": "KEEP",
                            "role": "",
                            "voiceId": "",
                            "voiceDescription": "",
                        }
                    ],
                    "sourceRolePreservedAfterUnknownModelRole": True,
                }
            )
            continue
        if kind == "narration" and len(normalized_parts) != 1:
            raise ValueError("原生视频身份识别给旁白拆分了人物")
        if "".join(item["text"] for item in normalized_parts) != source["text"]:
            # A visual model may occasionally normalize OCR wording or
            # punctuation even though the prompt forbids it.  That is not
            # evidence for changing the source subtitle, and one bad row must
            # not discard an otherwise valid batch.  Enter the existing
            # explicit abstention contract: keep the exact source row and
            # leave its identity unresolved for review.
            if source.get("classification") != "dialogue":
                raise ValueError(
                    f"第 {int(source['rowIndex']) + 1} 行改动了源字幕，已保留提取的字幕"
                )
            decisions.append(
                {
                    "rowId": row_id,
                    "rowIndex": source["rowIndex"],
                    "kind": "dialogue"
                    if source.get("classification") in {"dialogue", "dialogue_candidate"}
                    else "narration",
                    "voiceId": "",
                    "confidence": "low",
                    "parts": [
                        {
                            "text": source["text"],
                            "roleId": "KEEP",
                            "role": "",
                            "voiceId": "",
                            "voiceDescription": "",
                        }
                    ],
                    "sourceTextPreservedAfterModelMutation": True,
                }
            )
            continue
        decisions.append(
            {
                "rowId": row_id,
                "rowIndex": source["rowIndex"],
                "kind": kind,
                # Retain the row-level projection only for existing internal
                # consumers. A multi-speaker row has no single voice identity.
                "voiceId": normalized_parts[0]["voiceId"] if len(normalized_parts) == 1 else "",
                "confidence": confidence,
                "parts": normalized_parts,
            }
        )
    if seen != set(expected):
        raise ValueError("原生视频身份识别漏回字幕行")
    return sorted(decisions, key=lambda item: int(item["rowIndex"]))


def probe_subtitle_source_has_audio(
    video_path: Path,
    *,
    ffprobe_path: Path,
    run: Callable[..., Any] = subprocess.run,
) -> bool:
    """Distinguish an absent audio stream from an unreadable source."""
    with ffmpeg_safe_input_path(video_path, allow_copy=False) as safe_video:
        completed = run(
            [str(ffprobe_path), "-v", "error", "-show_entries", "stream=codec_type", "-of", "json", safe_video],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )
    if completed.returncode != 0:
        raise RuntimeError("无法读取视频的画面和音轨信息，已保留提取的字幕")
    try:
        payload = json.loads(completed.stdout)
        streams = payload["streams"]
        kinds = {item["codec_type"] for item in streams}
        if not isinstance(streams, list) or "video" not in kinds:
            raise ValueError("missing video stream")
    except (ValueError, KeyError, TypeError) as error:
        raise RuntimeError("视频轨道信息不完整，已保留提取的字幕") from error
    return "audio" in kinds


def extract_directory_reference_frame(
    video_path: Path,
    rows: list[dict[str, Any]],
    *,
    ffmpeg_path: Path | None = None,
) -> dict[str, Any]:
    """Read one full source frame for work context, never as speaker evidence."""
    from shuying_app.workers.media_runtime_paths import get_ffmpeg_path

    if not rows:
        raise ValueError("字幕角色目录没有可用的时间轴")
    start, end = row_time_range(rows[0])
    timestamp = max(0.0, (start + end) / 2)
    executable = ffmpeg_path or get_ffmpeg_path()
    if not executable:
        raise RuntimeError("无法读取影片参考画面：缺少视频处理组件，已保留提取的字幕")
    try:
        with ffmpeg_safe_input_path(video_path, allow_copy=False) as safe_video:
            completed = subprocess.run(
                [str(executable), "-hide_banner", "-loglevel", "error", "-nostdin",
                 "-ss", f"{timestamp:.3f}", "-i", safe_video, "-map", "0:v:0",
                 "-frames:v", "1", "-an", "-sn", "-vf",
                 "scale='min(1280,iw)':'min(1280,ih)':force_original_aspect_ratio=decrease",
                 "-c:v", "mjpeg", "-q:v", "2", "-f", "image2pipe", "pipe:1"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30,
                creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
            )
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError("无法读取影片参考画面，已保留提取的字幕") from error
    jpeg = completed.stdout
    if completed.returncode != 0 or not jpeg.startswith(b"\xff\xd8") or not jpeg.endswith(b"\xff\xd9"):
        raise RuntimeError("无法读取影片参考画面，已保留提取的字幕")
    return {"timestampSeconds": timestamp, "jpegBytes": jpeg}


def extract_native_video_reel(
    video_path: Path,
    group: dict[str, Any],
    output_directory: Path,
    *,
    ffmpeg_path: Path,
    has_audio: bool,
    worker_threads: int = 2,
    run: Callable[..., Any] = subprocess.run,
) -> Path:
    """Encode one bounded dialogue reel with portable CPU H.264."""

    segments = [item for item in group.get("segments") or [] if isinstance(item, dict)]
    if not segments:
        raise ValueError("原生视频身份识别没有可编码的证据片段")
    output_directory = Path(output_directory)
    output_directory.mkdir(parents=True, exist_ok=True)
    destination = output_directory / f"{group['groupId']}.mp4"
    temp_destination = output_directory / f".{group['groupId']}.{uuid.uuid4().hex[:8]}.tmp.mp4"
    threads = max(1, int(worker_threads))
    seek_clusters: list[dict[str, Any]] = []
    segment_cluster_bindings: list[tuple[int, float, float]] = []
    for item in segments:
        start = max(0.0, float(item["sourceStart"]))
        end = max(start + 0.001, float(item["sourceEnd"]))
        if (
            seek_clusters
            and start >= seek_clusters[-1]["end"]
            and (start - seek_clusters[-1]["end"]) <= NATIVE_REEL_SEEK_COALESCE_GAP_SECONDS
            and (end - seek_clusters[-1]["start"]) <= NATIVE_REEL_SEEK_COALESCE_MAX_SPAN_SECONDS
        ):
            cluster = seek_clusters[-1]
            cluster["end"] = max(cluster["end"], end)
            cluster_index = len(seek_clusters) - 1
        else:
            cluster = {"start": start, "end": end}
            seek_clusters.append(cluster)
            cluster_index = len(seek_clusters) - 1
        segment_cluster_bindings.append((cluster_index, start, end))

    filters: list[str] = []
    concat_inputs: list[str] = []
    for index, (cluster_index, start, end) in enumerate(segment_cluster_bindings):
        cluster_start = float(seek_clusters[cluster_index]["start"])
        rel_start = max(0.0, start - cluster_start)
        rel_end = max(rel_start + 0.001, end - cluster_start)
        filters.append(
            f"[{cluster_index}:v]trim=start={rel_start:.3f}:end={rel_end:.3f},setpts=PTS-STARTPTS,"
            f"fps={NATIVE_REEL_ENCODE_FPS},scale=640:480:force_original_aspect_ratio=decrease:flags=fast_bilinear,"
            f"pad=640:480:(ow-iw)/2:(oh-ih)/2,format=yuv420p[v{index}]"
        )
        if has_audio:
            filters.append(
                f"[{cluster_index}:a]atrim=start={rel_start:.3f}:end={rel_end:.3f},asetpts=PTS-STARTPTS,"
                f"aresample=24000,aformat=sample_fmts=fltp:channel_layouts=mono[a{index}]"
            )
        concat_inputs.append(f"[v{index}]" + (f"[a{index}]" if has_audio else ""))
    filters.append("".join(concat_inputs) + f"concat=n={len(segments)}:v=1:a={int(has_audio)}[v]" + ("[a]" if has_audio else ""))
    creationflags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    try:
        with ffmpeg_safe_input_path(video_path, allow_copy=False) as safe_video:
            input_args: list[str] = []
            for cluster in seek_clusters:
                cluster_start = float(cluster["start"])
                cluster_span = max(0.05, float(cluster["end"]) - cluster_start + 0.05)
                input_args.extend(
                    [
                        "-threads", str(threads),
                        "-ss", f"{cluster_start:.3f}",
                        "-t", f"{cluster_span:.3f}",
                        "-i", safe_video,
                    ]
                )
            command = [
                str(ffmpeg_path), "-y", "-hide_banner", "-loglevel", "error",
                *input_args,
                "-filter_complex", ";".join(filters), "-map", "[v]",
                *(["-map", "[a]"] if has_audio else []),
                "-threads", str(threads),
                "-c:v", "libx264", "-preset", "superfast", "-b:v", "520k", "-maxrate", "650k",
                "-bufsize", "1200k", "-pix_fmt", "yuv420p",
                *(["-c:a", "aac", "-b:a", "80k", "-ac", "1"] if has_audio else ["-an"]),
                "-movflags", "+faststart",
                str(temp_destination),
            ]
            completed = run(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=max(120, min(900, int(float(group.get("duration") or 0.0) * 4 + 90))),
                creationflags=creationflags,
            )
        if int(getattr(completed, "returncode", 1) or 0) != 0:
            raise RuntimeError("原生视频身份识别证据卷编码失败")
        if not temp_destination.is_file() or temp_destination.stat().st_size <= 0:
            raise RuntimeError("原生视频身份识别没有生成证据卷")
        temp_destination.replace(destination)
        return destination
    finally:
        try:
            temp_destination.unlink(missing_ok=True)
        except OSError:
            pass


def needs_inline_turn_audit(decision: dict[str, Any]) -> bool:
    """Select compact dialogue rows whose wording commonly hides a reply turn."""

    if decision.get("confidence") == "low" or str(decision.get("kind") or "") not in {"dialogue", "other"}:
        return False
    parts = decision.get("parts") if isinstance(decision.get("parts"), list) else []
    if not parts:
        return False
    text = re.sub(r"\s+", "", str(parts[0].get("text") or ""))
    if len(parts) > 1:
        text = "".join(re.sub(r"\s+", "", str(item.get("text") or "")) for item in parts if isinstance(item, dict))
    return bool(2 <= len(text) <= 14 and (len(parts) > 1 or _INLINE_TURN_AUDIT_HINT.search(text)))


def build_inline_turn_audit_group(
    group: dict[str, Any],
    decisions: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Build one bounded second-pass request from likely inline turn changes."""

    source_by_id = {
        str(item.get("rowId") or ""): item
        for item in group.get("rows") or []
        if isinstance(item, dict)
    }
    selected = [
        source_by_id.get(str(decision.get("rowId") or ""))
        for decision in decisions
        if isinstance(decision, dict) and needs_inline_turn_audit(decision)
    ]
    selected = [dict(item) for item in selected if isinstance(item, dict)]
    if not selected:
        return None
    all_rows = [item for item in group.get("rows") or [] if isinstance(item, dict)]
    positions = {str(item.get("rowId") or ""): index for index, item in enumerate(all_rows)}
    selected_ids = {str(item.get("rowId") or "") for item in selected}
    evidence_indexes: set[int] = set()
    context: list[str] = []
    for item in selected:
        index = positions.get(str(item.get("rowId") or ""), 0)
        # A two-row clip is too little identity evidence for short greetings
        # and replies: the target can contain a voice change while the only
        # visible face belongs to the listener.  Keep the target rows narrow
        # in the response, but include a wider same-scene reference window in
        # the reel and transcript so the model can compare each voice and face
        # against the surrounding conversation.
        evidence_indexes.update(range(max(0, index - 8), min(len(all_rows), index + 9)))
        window = all_rows[max(0, index - 8) : index + 9]
        context.append(
            " / ".join(
                f"{row.get('rowId')}={row.get('text')}"
                for row in window
            )
        )
    evidence_rows = [dict(all_rows[index]) for index in sorted(evidence_indexes)]
    decisions_by_id = {
        str(decision.get("rowId") or ""): decision
        for decision in decisions
        if isinstance(decision, dict)
    }
    context_role_rows: list[dict[str, Any]] = []
    for evidence_row in evidence_rows:
        row_id = str(evidence_row.get("rowId") or "")
        decision = decisions_by_id.get(row_id)
        if not decision or row_id in selected_ids:
            continue
        parts = decision.get("parts") if isinstance(decision.get("parts"), list) else []
        roles = [
            str(part.get("role") or "").strip()
            for part in parts
            if isinstance(part, dict) and str(part.get("role") or "").strip()
        ]
        voice_id = str(decision.get("voiceId") or "").strip()
        if not roles and not voice_id:
            continue
        context_role_rows.append(
            {
                "rowId": row_id,
                "roles": roles,
                "voiceId": voice_id,
            }
        )
    source_start = max(0.0, min(float(item["start"]) for item in selected) - GROUP_CONTEXT_SECONDS)
    source_end = max(float(item["end"]) for item in selected) + GROUP_CONTEXT_SECONDS
    windows = _native_reel_windows(evidence_rows, source_end=source_end)
    mapped_windows: list[dict[str, float]] = []
    reel_cursor = 0.0
    for window in windows:
        duration = window["end"] - window["start"]
        mapped_windows.append({"sourceStart": window["start"], "sourceEnd": window["end"], "reelStart": reel_cursor, "reelEnd": reel_cursor + duration})
        reel_cursor += duration
    mapped_rows: list[dict[str, Any]] = []
    for item in selected:
        window = next(window for window in mapped_windows if window["sourceStart"] <= item["start"] and window["sourceEnd"] >= item["end"])
        mapped_rows.append({**item, "reelStart": window["reelStart"] + item["start"] - window["sourceStart"], "reelEnd": window["reelStart"] + item["end"] - window["sourceStart"]})
    return {
        **group,
        "groupId": f"{group.get('groupId')}-turn-audit",
        "start": source_start,
        "end": source_end,
        "rows": mapped_rows,
        "auditRowIds": sorted(selected_ids),
        # Keep the original subtitle row identities alongside the compact
        # evidence reel.  The audit request contains only selected rows, so
        # positional indexes would be interpreted against the full subtitle
        # list and could attach the wrong dialogue context to a short reply.
        "transcriptRowIds": [
            str(row.get("rowId") or "")
            for row in evidence_rows
            if str(row.get("rowId") or "")
        ],
        "transcriptRowIndexes": sorted(evidence_indexes),
        "contextRoleRows": context_role_rows,
        "segments": mapped_windows,
        "duration": reel_cursor,
        "contextBefore": context,
        "contextAfter": [],
    }


def validate_response(raw: Any, group: dict[str, Any], role_by_id: dict[str, str], *, has_audio: bool = True) -> list[dict[str, Any]]:
    payload = json.loads(strip_complete_json_code_fence(raw)) if not isinstance(raw, dict) else raw
    returned = payload.get("rows") if isinstance(payload, dict) else None
    if not isinstance(returned, list):
        raise ValueError("声画联合识别没有返回 rows")
    expected = {item["rowId"]: item for item in group.get("rows") or []}
    if len(returned) != len(expected):
        raise ValueError("声画联合识别返回的行数不完整")
    decisions: list[dict[str, Any]] = []
    seen: set[str] = set()
    for result in returned:
        if not isinstance(result, dict):
            raise ValueError("声画联合识别行结构无效")
        row_id = str(result.get("id") or "")
        if row_id not in expected or row_id in seen:
            raise ValueError("声画联合识别返回了未知或重复行")
        seen.add(row_id)
        kind = str(result.get("kind") or "")
        confidence = str(result.get("confidence") or "")
        voice_id = str(result.get("voiceId") or "")
        if not has_audio and voice_id:
            raise ValueError("原片没有音轨，不能返回虚构声线")
        parts = result.get("parts")
        if kind not in {"dialogue", "narration", "other"} or confidence not in {"high", "medium", "low"}:
            raise ValueError("声画联合识别返回了未知分类")
        if not isinstance(parts, list) or not 1 <= len(parts) <= 3:
            raise ValueError("声画联合识别没有返回有效 parts")
        if confidence == "low" and (
            result.get("voiceId") != ""
            or len(parts) != 1
            or not isinstance(parts[0], dict)
            or parts[0].get("roleId") != "KEEP"
            or parts[0].get("text") != expected[row_id]["text"]
        ):
            raise ValueError(f"声画联合识别对 {row_id} 的人物证据不足，必须用 KEEP 保留完整原文且声线为空")
        normalized_parts: list[dict[str, str]] = []
        for part in parts:
            if not isinstance(part, dict):
                raise ValueError("声画联合识别 part 结构无效")
            text = str(part.get("text") or "")
            role_id = str(part.get("roleId") or "")
            if not text:
                raise ValueError("声画联合识别返回了空文字片段")
            if kind == "narration" or confidence == "low":
                if role_id != "KEEP" or len(parts) != 1:
                    raise ValueError("解说行或低置信行不能带人物标签")
                role = ""
            else:
                role = role_by_id.get(role_id, "")
                if not role:
                    raise ValueError("声画联合识别返回了目录外人物")
            normalized_parts.append({"text": text, "roleId": role_id, "role": role})
        if "".join(item["text"] for item in normalized_parts) != expected[row_id]["text"]:
            actual_text = "".join(item["text"] for item in normalized_parts)
            raise ValueError(
                f"声画联合识别改动了源字幕文字：{row_id}，"
                f"原文={expected[row_id]['text']!r}，返回={actual_text!r}"
            )
        decisions.append(
            {
                "rowId": row_id,
                "rowIndex": expected[row_id]["rowIndex"],
                "kind": kind,
                "voiceId": voice_id,
                "confidence": confidence,
                "parts": normalized_parts,
                "suppressReviewMarker": confidence == "low",
            }
        )
    if seen != set(expected):
        raise ValueError("声画联合识别漏回字幕行")
    return decisions


def render_marked_body(decision: dict[str, Any], *, active_identity: str = "") -> str:
    parts = [dict(item) for item in decision.get("parts") or [] if isinstance(item, dict)]
    if decision.get("kind") == "narration":
        return "".join(str(item.get("text") or "") for item in parts)
    if (
        str(decision.get("confidence") or "") == "low"
        and len(parts) == 1
        and str(parts[0].get("roleId") or "") == "KEEP"
    ):
        source_text = "".join(str(item.get("text") or "") for item in parts)
        # SY-RC-MEDIA-082: an original-video line whose speaker cannot be
        # confirmed is still visibly distinguished from narration with the
        # [原片] review marker. It is a status marker, never a character name.
        return "[原片]" + source_text
    if (
        active_identity
        and str(decision.get("confidence") or "") != "low"
        and len(parts) == 1
        and is_usable_subtitle_identity_label(active_identity)
    ):
        parts[0]["role"] = active_identity
    return "".join(f"[{item['role']}]{item['text']}" for item in parts)


def parse_marked_parts(value: Any) -> list[dict[str, str]]:
    text = str(value or "").strip()
    matches = list(_PART_PATTERN.finditer(text))
    if not matches or matches[0].start() != 0 or matches[-1].end() != len(text):
        return []
    parts = []
    for match in matches:
        role = re.sub(r"\s+", "", match.group(1)).strip()
        body = match.group(2)
        if not role or not body or (role != "原片" and not is_usable_subtitle_identity_label(role)):
            return []
        parts.append({"role": role, "text": body})
    return parts


def extract_group_media(
    video_path: Path,
    group: dict[str, Any],
    output_directory: Path,
    *,
    ffmpeg_path: Path,
    has_audio: bool = True,
    worker_threads: int = 2,
    frames_per_second: float = FRAMES_PER_SECOND,
    run: Callable[..., Any] = subprocess.run,
) -> tuple[Path | None, list[Path]]:
    """Extract existing audio and timestamped frames; never synthesize audio."""

    try:
        from PIL import Image, ImageDraw, ImageFont
    except Exception as error:
        raise RuntimeError("声画联合识别缺少图像处理组件") from error
    root = Path(output_directory) / str(group["groupId"])
    frames = root / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    audio = root / "audio.wav" if has_audio else None
    start = float(group["start"])
    duration = max(0.6, float(group["end"]) - start)
    creationflags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    with ffmpeg_safe_input_path(video_path, allow_copy=False) as safe_video:
        audio_command = [
            str(ffmpeg_path), "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", safe_video,
            "-vn", "-threads", str(max(1, int(worker_threads))), "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(audio),
        ]
        frame_command = [
            str(ffmpeg_path), "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", safe_video,
            "-vf", f"fps={frames_per_second}:start_time=0,scale=480:360:force_original_aspect_ratio=decrease,pad=480:360:(ow-iw)/2:(oh-ih)/2", "-q:v", "3", str(frames / "%04d.jpg"),
        ]
        for command in ([audio_command, frame_command] if has_audio else [frame_command]):
            completed = run(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=max(120, min(900, int(duration * 4 + 90))),
                creationflags=creationflags,
            )
            if int(getattr(completed, "returncode", 1) or 0) != 0:
                raise RuntimeError("声画联合识别媒体证据提取失败")
    source_frames = sorted(frames.glob("*.jpg"))
    if (audio is not None and (not audio.is_file() or audio.stat().st_size <= 0)) or not source_frames:
        raise RuntimeError("声画联合识别没有取得完整声音和画面")
    try:
        font = ImageFont.truetype(str(Path(r"C:\Windows\Fonts\arial.ttf")), 20)
    except Exception:
        font = ImageFont.load_default()
    sheets: list[Path] = []
    for offset in range(0, len(source_frames), SHEET_FRAME_COUNT):
        batch = source_frames[offset : offset + SHEET_FRAME_COUNT]
        canvas = Image.new("RGB", (1920, 1560), "black")
        draw = ImageDraw.Draw(canvas)
        for local_index, frame_path in enumerate(batch):
            with Image.open(frame_path) as source:
                image = source.convert("RGB")
                image.load()
            x = (local_index % 4) * 480
            y = (local_index // 4) * 390
            canvas.paste(image, (x, y + 30))
            absolute_time = start + (offset + local_index) / frames_per_second
            draw.text((x + 8, y + 5), f"T={absolute_time:07.3f}s", fill="white", font=font)
        destination = root / f"sheet_{len(sheets) + 1:02d}.jpg"
        canvas.save(destination, format="JPEG", quality=86)
        sheets.append(destination)
    for frame_path in source_frames:
        frame_path.unlink(missing_ok=True)
    try:
        frames.rmdir()
    except OSError:
        pass
    return audio, sheets


def extract_native_turn_frame_sheets(
    video_path: Path,
    group: dict[str, Any],
    output_directory: Path,
    *,
    ffmpeg_path: Path,
) -> list[dict[str, Any]]:
    """Send short-turn source frames explicitly, independent of video sampling."""
    rows = [row for row in (group.get("rows") or []) if isinstance(row, dict)]
    if not rows:
        return []

    def _extract_row_sheets(row: dict[str, Any]) -> list[dict[str, Any]]:
        frame_group = {
            "groupId": f"{group['groupId']}-{row['rowId']}-frames",
            "start": max(0.0, float(row["start"]) - 0.4),
            "end": float(row["end"]) + 0.4,
        }
        _, paths = extract_group_media(
            video_path, frame_group, output_directory,
            ffmpeg_path=ffmpeg_path, has_audio=False,
            frames_per_second=NATIVE_VIDEO_SAMPLING_FPS,
        )
        return [{"rowId": row["rowId"], "path": path} for path in paths]

    if len(rows) == 1:
        return _extract_row_sheets(rows[0])
    from concurrent.futures import ThreadPoolExecutor

    sheets: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=min(2, len(rows)), thread_name_prefix="subtitle-turn-frames") as pool:
        for row_sheets in pool.map(_extract_row_sheets, rows):
            sheets.extend(row_sheets)
    return sheets


__all__ = [
    "FRAMES_PER_SECOND",
    "MAX_GROUP_ROWS",
    "MAX_GROUP_SECONDS",
    "SUBTITLE_AUDIO_VISUAL_IDENTITY_VERSION",
    "SUBTITLE_NATIVE_VIDEO_IDENTITY_VERSION",
    "build_audio_visual_groups",
    "build_native_video_identity_groups",
    "build_native_video_messages",
    "build_messages",
    "build_role_candidates",
    "extract_group_media",
    "extract_native_video_reel",
    "is_military_arrival_announcement",
    "merge_inline_turn_audit_decisions",
    "native_video_response_format",
    "normalize_native_video_wire_response",
    "native_video_response_shape",
    "parse_marked_parts",
    "render_marked_body",
    "response_format_for_group",
    "response_shape_for_group",
    "row_time_range",
    "validate_response",
    "validate_native_video_response",
]


