# -*- coding: utf-8 -*-
"""Whole-video speaker statistics for conservative narration detection."""

from __future__ import annotations

import difflib
import math
import re
import unicodedata
from collections import defaultdict
from typing import Any, Sequence

from .narration_detection import (
    compact_subtitle_text,
    has_dialogue_surface,
    is_likely_narration_or_commentary_text,
    is_likely_structural_narration_text,
)


SPEAKER_NARRATION_ANALYSIS_VERSION = "campplus-narration-v1"

_TIME_RANGE_RE = re.compile(
    r"(?P<start>\d{1,2}:\d{2}(?::\d{2})?(?:[,.]\d{1,3})?)\s*"
    r"(?:-->|-|—|至|到)\s*"
    r"(?P<end>\d{1,2}:\d{2}(?::\d{2})?(?:[,.]\d{1,3})?)"
)
_SPEAKER_LINE_RE = re.compile(
    r"^\s*\[(?:speaker|spk|说话人|声纹)\s*[_#-]?\s*(\d{1,3})\]\s*[：:]\s*(.*)$",
    flags=re.IGNORECASE,
)
_DIRECT_SPEECH_PREFIX_RE = re.compile(r"^(?:你|我|咱|俺|我们|你们|喂|哎|诶|别|不要|快|走|站住|等等|闭嘴|放手|救命|干什么|为什么|怎么|谁)")
_DIRECT_ADDRESS_RE = re.compile(
    r"^(?:吉祥|您好|你好|多谢|谢谢|拜见|告辞|老爷|大人|先生|姑娘|娘娘|少帅|将军|师父|老板|妈妈|爸爸|爸|妈|夫人|小姐)$"
)
_NARRATION_CONTINUATION_RE = re.compile(
    r"(便|又|则|正在|已经|突然|终于|却|因为|所以|以及|只是|将|把|被|那边|可谓|主动|"
    r"之后|以后|过后|同时|最终|的时候|起来|下去|回来|住下|做客|调息|修行|感应|显现|"
    r"点香|征询|召见|掐断|结了|契约|串联|编织|虚影|烟雾|过得|找到了|请过去|行礼|"
    r"联系|离开|进入|梦乡|不受控制|得出|相识|收拢|留下|回来了)"
)
_NARRATION_CONTINUATION_PREFIXES = (
    "所以",
    "以及",
    "只是",
    "这样一来",
    "不过因为",
    "将",
    "被",
    "就",
    "进了",
    "身体",
    "她的",
    "他的",
    "娘子",
    "杨掌柜",
    "莫川",
    "张奉尘",
    "避难所",
    "百岁",
    "与",
    "得出",
    "立下",
    "平复",
    "收拾",
)
_NARRATION_SCENE_HEADINGS = frozenset({"夜晚", "清晨", "黎明", "傍晚", "次日", "当晚"})
_MAX_NARRATION_ANCHOR_DISTANCE = 12
_MAX_NARRATION_ANCHOR_SPAN_SECONDS = 45.0


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def timestamp_seconds(value: Any) -> float | None:
    text = str(value or "").strip().replace(",", ".")
    if not text:
        return None
    parts = text.split(":")
    try:
        if len(parts) == 2:
            minutes, seconds = parts
            return max(float(minutes) * 60.0 + float(seconds), 0.0)
        if len(parts) == 3:
            hours, minutes, seconds = parts
            return max(float(hours) * 3600.0 + float(minutes) * 60.0 + float(seconds), 0.0)
    except (TypeError, ValueError):
        return None
    return None


def parse_timed_range(value: Any) -> tuple[float, float] | None:
    match = _TIME_RANGE_RE.search(str(value or ""))
    if not match:
        return None
    start = timestamp_seconds(match.group("start"))
    end = timestamp_seconds(match.group("end"))
    if start is None or end is None:
        return None
    return start, max(end, start + 0.01)


def _clean_text(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or ""))
    text = re.sub(r"^\[[^\]\n]{1,40}\]\s*", "", text).strip()
    return re.sub(r"\s+", " ", text).strip()


def _compare_text(value: Any) -> str:
    text = _clean_text(value).casefold()
    return re.sub(r"[\s，。！？、,.!?;；:：\"“”'‘’（）()【】\[\]《》<>—\-_|/\\]+", "", text)


def _text_similarity(left: Any, right: Any) -> float:
    left_norm = _compare_text(left)
    right_norm = _compare_text(right)
    if not left_norm or not right_norm:
        return 0.0
    if left_norm in right_norm or right_norm in left_norm:
        shorter = min(len(left_norm), len(right_norm))
        longer = max(len(left_norm), len(right_norm))
        return max(0.72, shorter / max(longer, 1))
    return difflib.SequenceMatcher(None, left_norm, right_norm).ratio()


def parse_speaker_srt(text: Any) -> list[dict[str, Any]]:
    normalized = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\s*\n", normalized.strip()) if normalized.strip() else []
    segments: list[dict[str, Any]] = []
    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        timing_index = next((index for index, line in enumerate(lines) if "-->" in line), -1)
        if timing_index < 0:
            continue
        time_range = parse_timed_range(lines[timing_index])
        if not time_range:
            continue
        content = " ".join(lines[timing_index + 1 :]).strip()
        speaker_match = _SPEAKER_LINE_RE.match(content)
        if not speaker_match:
            continue
        speaker_number, body = speaker_match.groups()
        body = _clean_text(body)
        if not body:
            continue
        start, end = time_range
        segments.append(
            {
                "start": round(start, 3),
                "end": round(end, 3),
                "speakerId": f"speaker_{int(speaker_number)}",
                "speakerLabel": f"声纹{int(speaker_number)}",
                "text": body,
            }
        )
    return sorted(segments, key=lambda item: (_safe_float(item.get("start")), _safe_float(item.get("end"))))


def _row_time_range(row: dict[str, Any]) -> tuple[float, float] | None:
    for value in (row.get("prefix"), row.get("raw"), row.get("timedText"), row.get("time")):
        parsed = parse_timed_range(value)
        if parsed:
            return parsed
    start = row.get("start")
    end = row.get("end")
    if start is None or end is None:
        return None
    start_value = _safe_float(start)
    return start_value, max(_safe_float(end, start_value), start_value + 0.01)


def _align_row(row: dict[str, Any], segments: Sequence[dict[str, Any]]) -> dict[str, Any]:
    time_range = _row_time_range(row)
    if not time_range:
        return {"available": False, "reason": "missing_timing"}
    start, end = time_range
    duration = max(end - start, 0.05)
    body = str(row.get("body") or row.get("text") or "")
    by_speaker: dict[str, dict[str, Any]] = {}
    nearest: tuple[float, float, dict[str, Any]] | None = None
    for segment in segments:
        segment_start = _safe_float(segment.get("start"))
        segment_end = max(_safe_float(segment.get("end"), segment_start), segment_start)
        if segment_start > end + 0.65:
            break
        if segment_end < start - 0.65:
            continue
        overlap = max(0.0, min(end, segment_end) - max(start, segment_start))
        similarity = _text_similarity(body, segment.get("text"))
        gap = max(segment_start - end, start - segment_end, 0.0)
        if nearest is None or (gap, -similarity) < (nearest[0], -nearest[1]):
            nearest = (gap, similarity, segment)
        if overlap <= 0:
            continue
        speaker_id = str(segment.get("speakerId") or "").strip()
        if not speaker_id:
            continue
        bucket = by_speaker.setdefault(
            speaker_id,
            {
                "speakerId": speaker_id,
                "speakerLabel": str(segment.get("speakerLabel") or speaker_id),
                "overlap": 0.0,
                "similarity": 0.0,
                "texts": [],
            },
        )
        bucket["overlap"] += overlap
        bucket["similarity"] = max(float(bucket["similarity"]), similarity)
        bucket["texts"].append(str(segment.get("text") or ""))

    if not by_speaker and nearest and nearest[0] <= 0.45 and nearest[1] >= 0.52:
        segment = nearest[2]
        speaker_id = str(segment.get("speakerId") or "").strip()
        if speaker_id:
            by_speaker[speaker_id] = {
                "speakerId": speaker_id,
                "speakerLabel": str(segment.get("speakerLabel") or speaker_id),
                "overlap": 0.0,
                "similarity": nearest[1],
                "texts": [str(segment.get("text") or "")],
                "nearest": True,
            }

    if not by_speaker:
        return {
            "available": False,
            "reason": "no_speaker_overlap",
            "start": round(start, 3),
            "end": round(end, 3),
        }

    ranked = sorted(
        by_speaker.values(),
        key=lambda item: (float(item.get("overlap", 0.0)), float(item.get("similarity", 0.0))),
        reverse=True,
    )
    top = ranked[0]
    total_overlap = sum(float(item.get("overlap", 0.0)) for item in ranked)
    overlap_ratio = min(float(top.get("overlap", 0.0)) / duration, 1.0)
    share = float(top.get("overlap", 0.0)) / max(total_overlap, 0.001) if total_overlap else 1.0
    mixed = len(ranked) > 1 and total_overlap > 0 and share < 0.62
    similarity = float(top.get("similarity", 0.0))
    if mixed:
        confidence = "low"
    elif overlap_ratio >= 0.55 or (overlap_ratio >= 0.28 and similarity >= 0.58):
        confidence = "high"
    elif overlap_ratio >= 0.2 or similarity >= 0.52:
        confidence = "medium"
    else:
        confidence = "low"
    return {
        "available": True,
        "speakerId": top.get("speakerId"),
        "speakerLabel": top.get("speakerLabel"),
        "start": round(start, 3),
        "end": round(end, 3),
        "overlapRatio": round(overlap_ratio, 4),
        "textSimilarity": round(similarity, 4),
        "alignmentConfidence": confidence,
        "mixedSpeakers": mixed,
        "matchedText": " ".join(top.get("texts") or [])[:320],
    }


def _is_direct_speech_like(text: Any) -> bool:
    """Keep obvious dialogue out of a context-derived narration window."""

    compact = compact_subtitle_text(text)
    if not compact:
        return True
    if has_dialogue_surface(compact) or _DIRECT_SPEECH_PREFIX_RE.match(compact):
        return True
    if _DIRECT_ADDRESS_RE.fullmatch(compact):
        return True
    return bool(re.search(r"(?:吗|呢|吧|嘛|啦|啊|呀|么)[。！？!?]?$", compact))


def _is_narration_continuation_text(text: Any) -> bool:
    """Recognise a possible middle/tail row only after window evidence exists."""

    compact = compact_subtitle_text(text)
    if not compact or len(compact) < 4 or _is_direct_speech_like(compact):
        return False
    if is_likely_structural_narration_text(compact):
        return True
    if not _NARRATION_CONTINUATION_RE.search(compact):
        return False
    if compact.startswith(_NARRATION_CONTINUATION_PREFIXES):
        return True
    # A third-person/name-led sentence with an aspect or event cue is safe as
    # a continuation only because the caller also requires nearby anchors.
    return bool(
        re.match(r"^(?:他|她|它|他们|她们|二人|两人|女孩|男孩|老人|小孩|[\u4e00-\u9fff·・A-Za-z0-9]{2,8})", compact)
    )


def _narration_records_are_near(
    records: Sequence[dict[str, Any]],
    left_index: int,
    right_index: int,
) -> bool:
    if right_index <= left_index or right_index - left_index > _MAX_NARRATION_ANCHOR_DISTANCE:
        return False
    left_end = _safe_float(records[left_index].get("end"))
    right_start = _safe_float(records[right_index].get("start"))
    if right_start > left_end and right_start - left_end > _MAX_NARRATION_ANCHOR_SPAN_SECONDS:
        return False
    return True


def _narration_window_flags(
    records: Sequence[dict[str, Any]],
    anchor_flags: Sequence[bool],
    continuation_flags: Sequence[bool],
) -> set[int]:
    """Return rows supported by repeated nearby narration markers.

    A voice cluster can contain both narration and a character's short reply.
    Pairing anchors and admitting only non-dialogue continuation rows keeps
    the guard at row level instead of turning the whole speaker into a
    narrator.
    """

    supported: set[int] = set()
    count = min(len(records), len(anchor_flags), len(continuation_flags))
    for left in range(count):
        if not anchor_flags[left]:
            continue
        for right in range(left + 1, min(count, left + _MAX_NARRATION_ANCHOR_DISTANCE + 1)):
            if not _narration_records_are_near(records, left, right):
                continue
            if not anchor_flags[right]:
                continue
            for index in range(left, right + 1):
                if anchor_flags[index] or continuation_flags[index]:
                    supported.add(index)

    # A short tail/head can have one visible marker plus two clear
    # continuations (for example “紧接着… / …躺了下去 / 进入梦乡”).
    for anchor_index in range(count):
        if not anchor_flags[anchor_index]:
            continue
        for direction in (-1, 1):
            nearby = []
            cursor = anchor_index + direction
            while 0 <= cursor < count and abs(cursor - anchor_index) <= 3:
                if not _narration_records_are_near(
                    records,
                    min(cursor, anchor_index),
                    max(cursor, anchor_index),
                ):
                    break
                if continuation_flags[cursor]:
                    nearby.append(cursor)
                cursor += direction
            if len(nearby) >= 2:
                supported.add(anchor_index)
                supported.update(nearby)
    return supported


def _speaker_statistics(
    rows: Sequence[dict[str, Any]],
    row_evidence: Sequence[dict[str, Any]],
    segments: Sequence[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    grouped_segments: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for segment in segments:
        speaker_id = str(segment.get("speakerId") or "").strip()
        if speaker_id:
            grouped_segments[speaker_id].append(segment)
    aligned_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row_index, (row, evidence) in enumerate(zip(rows, row_evidence)):
        if not evidence.get("available") or evidence.get("mixedSpeakers"):
            continue
        speaker_id = str(evidence.get("speakerId") or "").strip()
        if speaker_id:
            aligned_rows[speaker_id].append(
                {
                    "rowIndex": row_index,
                    "start": evidence.get("start"),
                    "end": evidence.get("end"),
                    "text": str(row.get("body") or row.get("text") or ""),
                }
            )

    timeline_end = max((_safe_float(item.get("end")) for item in segments), default=0.0)
    total_speech_seconds = sum(
        max(_safe_float(item.get("end")) - _safe_float(item.get("start")), 0.0)
        for item in segments
    )
    total_segment_lines = max(len(segments), 1)
    bin_count = 8 if timeline_end >= 240 else 6 if timeline_end >= 90 else 4
    bin_seconds = max(timeline_end / max(bin_count, 1), 0.01)
    stats: dict[str, dict[str, Any]] = {}
    for speaker_id, speaker_segments in grouped_segments.items():
        aligned_records = aligned_rows.get(speaker_id) or []
        records = aligned_records or [
            {
                "rowIndex": None,
                "start": item.get("start"),
                "end": item.get("end"),
                "text": str(item.get("text") or ""),
            }
            for item in speaker_segments
        ]
        texts = [str(item.get("text") or "") for item in records]
        line_count = len(aligned_records or speaker_segments)
        speech_seconds = sum(
            max(_safe_float(item.get("end")) - _safe_float(item.get("start")), 0.0)
            for item in speaker_segments
        )
        first = min((_safe_float(item.get("start")) for item in speaker_segments), default=0.0)
        last = max((_safe_float(item.get("end")) for item in speaker_segments), default=first)
        covered_bins: set[int] = set()
        for item in speaker_segments:
            start_bin = min(int(_safe_float(item.get("start")) / bin_seconds), bin_count - 1)
            end_bin = min(int(max(_safe_float(item.get("end")) - 0.001, 0.0) / bin_seconds), bin_count - 1)
            covered_bins.update(range(max(start_bin, 0), max(end_bin, start_bin) + 1))
        base_narration_flags = [
            is_likely_narration_or_commentary_text(text)
            for text in texts
        ]
        structural_narration_flags = [
            is_likely_structural_narration_text(text)
            for text in texts
        ]
        continuation_flags = [
            _is_narration_continuation_text(text)
            for text in texts
        ]
        anchor_flags = [
            base or structural
            for base, structural in zip(base_narration_flags, structural_narration_flags)
        ]
        window_indices = _narration_window_flags(records, anchor_flags, continuation_flags)
        narration_count = sum(base_narration_flags)
        structural_narration_count = sum(structural_narration_flags)
        dialogue_count = sum(1 for text in texts if has_dialogue_surface(text))
        text_count = max(len(texts), 1)
        narration_ratio = narration_count / text_count
        structural_narration_ratio = structural_narration_count / text_count
        narration_window_ratio = len(window_indices) / text_count
        dialogue_ratio = dialogue_count / text_count
        line_share = len(speaker_segments) / total_segment_lines
        speech_share = speech_seconds / max(total_speech_seconds, 0.001)
        dominance = max(line_share, speech_share)
        coverage = len(covered_bins) / max(bin_count, 1)
        span = min(max(last - first, 0.0) / max(timeline_end, 0.001), 1.0)
        recurrence = min(line_count / 8.0, 1.0)
        score = (
            0.34 * narration_ratio
            + 0.20 * dominance
            + 0.18 * coverage
            + 0.16 * span
            + 0.12 * recurrence
            - 0.22 * dialogue_ratio
        )
        if dominance >= 0.55 and coverage >= 0.6 and span >= 0.6 and dialogue_ratio <= 0.2:
            score += 0.14
        score = max(0.0, min(score, 1.0))
        enough_voice = line_count >= 4 and speech_seconds >= 4.0
        narration_support = narration_ratio >= 0.35 or (dominance >= 0.5 and dialogue_ratio <= 0.25)
        strong_structural_support = bool(
            enough_voice
            and line_count >= 12
            and structural_narration_ratio >= 0.25
            and narration_window_ratio >= 0.45
            and dialogue_ratio <= 0.12
            and coverage >= 0.6
            and span >= 0.6
        )
        dominant_voiceover_support = bool(
            enough_voice
            and line_count >= 12
            and dominance >= 0.48
            and narration_ratio >= 0.12
            and narration_window_ratio >= 0.18
            and dialogue_ratio <= 0.05
            and coverage >= 0.8
            and span >= 0.8
        )
        # Keep the established score gate for the ordinary classifier.  The
        # explicit structural branch is only opened by repeated nearby rows;
        # it does not lower the global narrator threshold for arbitrary text.
        narrator_candidate = bool(
            enough_voice
            and (
                (narration_support and score >= 0.68)
                or strong_structural_support
                or dominant_voiceover_support
            )
        )
        uniform_narrator = bool(
            narrator_candidate
            and narration_ratio >= 0.6
            and narration_window_ratio >= 0.6
            and dialogue_ratio <= 0.12
        )
        confidence = "high" if narrator_candidate and score >= 0.78 else "medium" if narrator_candidate else "low"
        label = str(speaker_segments[0].get("speakerLabel") or speaker_id)
        stats[speaker_id] = {
            "speakerId": speaker_id,
            "speakerLabel": label,
            "lineCount": line_count,
            "speechSeconds": round(speech_seconds, 3),
            "first": round(first, 3),
            "last": round(last, 3),
            "coverageRatio": round(coverage, 4),
            "spanRatio": round(span, 4),
            "lineShare": round(line_share, 4),
            "speechShare": round(speech_share, 4),
            "narrationTextRatio": round(narration_ratio, 4),
            "structuralNarrationTextRatio": round(structural_narration_ratio, 4),
            "narrationWindowTextRatio": round(narration_window_ratio, 4),
            "dialogueSurfaceRatio": round(dialogue_ratio, 4),
            "narratorScore": round(score, 4),
            "narratorCandidate": narrator_candidate,
            "narratorConfidence": confidence,
            # This private, temporary field is consumed immediately by the
            # row evidence builder below and removed before the public result
            # is returned.  Keeping row indices out of the persisted speaker
            # summary avoids leaking implementation details into the API.
            "_narrationGuardRowIndices": [
                int(records[index]["rowIndex"])
                for index in sorted(
                    (
                        (
                            set(range(len(records)))
                            if uniform_narrator
                            else set(window_indices)
                        )
                        if narrator_candidate
                        else set()
                    )
                )
                if records[index].get("rowIndex") is not None
            ],
        }
    return stats


def build_speaker_narration_analysis(
    rows: Sequence[dict[str, Any]],
    speaker_segments: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    segments = [dict(item) for item in speaker_segments or [] if isinstance(item, dict)]
    if not rows or not segments:
        return {
            "version": SPEAKER_NARRATION_ANALYSIS_VERSION,
            "available": False,
            "status": "没有可用的全片声纹时间轴",
            "rows": [],
            "speakers": [],
        }
    evidence = [_align_row(row, segments) for row in rows]
    stats_by_id = _speaker_statistics(rows, evidence, segments)
    guard_indices_by_speaker: dict[str, set[int]] = {}
    for speaker_id, stats in stats_by_id.items():
        raw_indices = stats.pop("_narrationGuardRowIndices", [])
        guard_indices_by_speaker[speaker_id] = {
            int(index)
            for index in raw_indices
            if isinstance(index, int) and 0 <= index < len(rows)
        }
    aligned_count = 0
    narrator_row_count = 0
    for row_index, item in enumerate(evidence):
        speaker = stats_by_id.get(str(item.get("speakerId") or ""), {})
        if item.get("available"):
            aligned_count += 1
        if speaker:
            item.update(
                {
                    "narratorScore": speaker.get("narratorScore", 0.0),
                    "narratorCandidate": bool(speaker.get("narratorCandidate")),
                    "narratorConfidence": speaker.get("narratorConfidence", "low"),
                }
            )
        speaker_id = str(item.get("speakerId") or "").strip()
        guard_indices = guard_indices_by_speaker.get(speaker_id, set())
        item["narrationGuard"] = bool(
            item.get("available")
            and not item.get("mixedSpeakers")
            and item.get("alignmentConfidence") in {"high", "medium"}
            and row_index in guard_indices
        )
        if item["narrationGuard"]:
            item["narrationGuardReason"] = (
                "speaker_narration_window"
                if row_index in guard_indices and speaker.get("narrationWindowTextRatio", 0.0)
                else "speaker_narration_classifier"
            )
        if item["narrationGuard"]:
            narrator_row_count += 1
    speakers = sorted(
        stats_by_id.values(),
        key=lambda item: (bool(item.get("narratorCandidate")), float(item.get("narratorScore", 0.0))),
        reverse=True,
    )
    return {
        "version": SPEAKER_NARRATION_ANALYSIS_VERSION,
        "available": aligned_count > 0,
        "status": f"全片声纹已对齐 {aligned_count}/{len(rows)} 条字幕",
        "rowCount": len(rows),
        "alignedRowCount": aligned_count,
        "narrationGuardRowCount": narrator_row_count,
        "speakerCount": len(speakers),
        "rows": evidence,
        "speakers": speakers,
    }


def public_speaker_analysis_summary(analysis: dict[str, Any] | None) -> dict[str, Any]:
    analysis = analysis if isinstance(analysis, dict) else {}
    return {
        "version": analysis.get("version") or SPEAKER_NARRATION_ANALYSIS_VERSION,
        "available": bool(analysis.get("available")),
        "status": str(analysis.get("status") or "未取得全片声纹证据"),
        "rowCount": int(analysis.get("rowCount", 0) or 0),
        "alignedRowCount": int(analysis.get("alignedRowCount", 0) or 0),
        "narrationGuardRowCount": int(analysis.get("narrationGuardRowCount", 0) or 0),
        "speakerCount": int(analysis.get("speakerCount", 0) or 0),
        "speakers": [dict(item) for item in (analysis.get("speakers") or []) if isinstance(item, dict)],
    }


__all__ = [
    "SPEAKER_NARRATION_ANALYSIS_VERSION",
    "build_speaker_narration_analysis",
    "parse_speaker_srt",
    "parse_timed_range",
    "public_speaker_analysis_summary",
]
