# -*- coding: utf-8 -*-
"""Quality-preserving delivery for scripts larger than one model response.

The final text is always model-authored.  Local code plans contiguous story
scopes, validates length and evidence coverage, removes only exact transport
replay inside one continued segment, and joins accepted model responses.
"""

from __future__ import annotations

import json
import hashlib
import math
import os
import re
import time
from collections import Counter
from pathlib import Path

from shuying_app.features.ai_metrics import split_script_metrics_block, strip_incomplete_script_metrics_block
from shuying_app.features.video_copywriting.output_budget import plan_video_copywriting_output_budget
from shuying_app.services.output_length_control import (
    AUTONOMOUS_OUTPUT_LENGTH_TOLERANCE_CHARS,
    build_output_length_contract,
    estimate_output_token_cap,
)


VIDEO_COPYWRITING_LONG_FORM_VISIBLE_CHARS_PER_SEGMENT = 3700
VIDEO_COPYWRITING_LONG_FORM_MAX_SEGMENTS = 128
VIDEO_COPYWRITING_LONG_FORM_MIN_COUNTED_CHARS_PER_SEGMENT = 600
VIDEO_COPYWRITING_LONG_FORM_CHECKPOINT_VERSION = 3
VIDEO_COPYWRITING_LONG_FORM_SEGMENT_COMPLETE_SENTINEL = "<<<SHUYING_SEGMENT_COMPLETE>>>"
VIDEO_COPYWRITING_LONG_FORM_EVENT_ID_MAX_CHARS = 112
VIDEO_COPYWRITING_LONG_FORM_CONTINUITY_LEDGER_MAX_CHARS = 48000
VIDEO_COPYWRITING_LONG_FORM_STATE_DELTA_MAX_ITEMS = 12
VIDEO_COPYWRITING_LONG_FORM_MAX_EVENTS_PER_VERIFIER_CALL = 8


def _positive_int(value, default=0) -> int:
    try:
        parsed = int(value or 0)
    except (TypeError, ValueError):
        parsed = 0
    return parsed if parsed > 0 else int(default or 0)


def _stable_video_copywriting_event_id_component(value, max_chars) -> str:
    current = str(value or "").strip()
    max_chars = max(12, int(max_chars or 0))
    if len(current) <= max_chars:
        return current
    digest = hashlib.sha256(current.encode("utf-8", errors="ignore")).hexdigest()[:12]
    return current[: max_chars - len(digest) - 1].rstrip("-_.:") + "-" + digest


def video_copywriting_long_form_counted_capacity(display_allowance=0.0) -> int:
    """Return the shared safe counted-character capacity for one model call."""

    try:
        allowance = max(0.0, min(0.65, float(display_allowance or 0.0)))
    except (TypeError, ValueError):
        allowance = 0.0
    return max(
        VIDEO_COPYWRITING_LONG_FORM_MIN_COUNTED_CHARS_PER_SEGMENT,
        int(VIDEO_COPYWRITING_LONG_FORM_VISIBLE_CHARS_PER_SEGMENT / (1.0 + allowance)),
    )


def video_copywriting_long_form_segment_output_token_budget(
    target_info=None,
    *,
    display_allowance=0.0,
    model="",
    provider=None,
) -> int:
    """Derive one segment capacity from its live model/output contract.

    ``max_tokens`` is an API request ceiling, not an application-wide long-form
    threshold.  This uses the current visible segment capacity to construct the
    same model-aware output contract used at the request boundary.  There is no
    fixed token fallback: an unknown model still receives the shared planner's
    request-shaped estimate.
    """

    info = target_info if isinstance(target_info, dict) else {}
    target_chars = max(
        video_copywriting_long_form_target_chars(info),
        _positive_int(info.get("max")),
        1,
    )
    segment_chars = min(
        target_chars,
        video_copywriting_long_form_counted_capacity(display_allowance),
    )
    contract = build_output_length_contract(
        target_info={
            "min": segment_chars,
            "target": segment_chars,
            "max": segment_chars,
        },
        task_kind="video_recognition_script_segment_generation",
        source="video_copywriting_long_form_segment_capacity",
        hard_stop=False,
        structured_json=False,
    )
    if contract is None:
        return 0
    return max(1, estimate_output_token_cap(contract, model=str(model or ""), provider=provider))


def video_copywriting_long_form_target_chars(target_info=None) -> int:
    info = target_info if isinstance(target_info, dict) else {}
    target = _positive_int(info.get("target"))
    if target:
        return target
    minimum = _positive_int(info.get("min"))
    maximum = _positive_int(info.get("max"))
    if minimum and maximum:
        return int(round((minimum + maximum) / 2))
    return maximum or minimum


def normalize_video_copywriting_long_form_target_range(target_info=None) -> tuple[int, int, int]:
    info = target_info if isinstance(target_info, dict) else {}
    contract = build_output_length_contract(
        target_info=info,
        task_kind="video_recognition_script_generation",
        source="video_copywriting_long_form_global",
        hard_stop=False,
        structured_json=False,
    )
    if contract is not None:
        return int(contract.target_chars), int(contract.min_chars), int(contract.max_chars)
    target = max(1, video_copywriting_long_form_target_chars(info))
    tolerance = AUTONOMOUS_OUTPUT_LENGTH_TOLERANCE_CHARS
    return target, max(1, target - tolerance), target + tolerance


def resolve_video_copywriting_long_form_segment_count(
    target_info=None,
    *,
    display_allowance=0.0,
    required_max_tokens=0,
    model="",
    provider=None,
) -> int:
    """Return 1 for a safe one-shot request, otherwise a bounded segment count."""

    info = target_info if isinstance(target_info, dict) else {}
    target_chars = max(
        video_copywriting_long_form_target_chars(info),
        _positive_int(info.get("max")),
    )
    if target_chars <= 0:
        return 1
    try:
        allowance = max(0.0, min(0.65, float(display_allowance or 0.0)))
    except (TypeError, ValueError):
        allowance = 0.0
    required_tokens = _positive_int(required_max_tokens)
    counted_capacity = video_copywriting_long_form_counted_capacity(allowance)
    count_by_visible_chars = int(math.ceil(target_chars / counted_capacity))
    segment_token_capacity = video_copywriting_long_form_segment_output_token_budget(
        info,
        display_allowance=allowance,
        model=model,
        provider=provider,
    )
    count_by_tokens = (
        int(math.ceil(required_tokens / segment_token_capacity))
        if required_tokens and segment_token_capacity > 0
        else 1
    )
    count = max(count_by_visible_chars, count_by_tokens)
    if count <= 1:
        return 1
    count = max(2, count)
    if count > VIDEO_COPYWRITING_LONG_FORM_MAX_SEGMENTS:
        supported_visible_chars = VIDEO_COPYWRITING_LONG_FORM_MAX_SEGMENTS * counted_capacity
        raise ValueError(
            f"用户目标需要约 {count} 个连续片段，超过单任务 {VIDEO_COPYWRITING_LONG_FORM_MAX_SEGMENTS} 段的明确资源上限；"
            f"当前计数口径单任务约可交付 {supported_visible_chars} 个有效字。系统没有静默缩短用户目标，请拆成多个任务。"
        )
    return count


def _video_copywriting_long_form_capacity_stats(evidence_text, story_arcs=None) -> dict:
    unique_narratives = []
    seen_narratives = set()
    intervals = []
    for arc in story_arcs or []:
        current = str(arc or "").strip()
        event_id = _video_copywriting_long_form_arc_event_id(current)
        content = current[len(event_id) :].strip() if event_id else current
        range_match = re.match(
            r"^\[([0-9:.,]+)\s*(?:-->|->|-|~)\s*([0-9:.,]+)\]\s*",
            content,
        )
        if range_match:
            start_seconds = _video_copywriting_long_form_timecode_seconds(range_match.group(1))
            end_seconds = _video_copywriting_long_form_timecode_seconds(range_match.group(2))
            if (
                start_seconds is not None
                and end_seconds is not None
                and math.isfinite(start_seconds)
                and math.isfinite(end_seconds)
                and end_seconds > start_seconds
            ):
                intervals.append((float(start_seconds), float(end_seconds)))
            content = content[range_match.end() :].strip()
        content = re.sub(r"^\d{1,4}[.\s]*", "", content)
        normalized = re.sub(r"\s+", "", content).lower()
        if normalized and normalized not in seen_narratives:
            seen_narratives.add(normalized)
            unique_narratives.append(normalized)

    merged_intervals = []
    for start_seconds, end_seconds in sorted(intervals):
        if merged_intervals and start_seconds <= merged_intervals[-1][1]:
            merged_intervals[-1] = (
                merged_intervals[-1][0],
                max(merged_intervals[-1][1], end_seconds),
            )
        else:
            merged_intervals.append((start_seconds, end_seconds))
    verified_duration = sum(end - start for start, end in merged_intervals)
    narrative_chars = sum(len(item) for item in unique_narratives)
    evidence_chars = len(re.sub(r"\s+", "", str(evidence_text or "")))
    time_supported_target = int(math.floor(verified_duration * 32.0)) if verified_duration > 0 else 0
    density_supported_targets = []
    if evidence_chars + narrative_chars > 0:
        density_supported_targets.append(int(math.floor((evidence_chars + narrative_chars) / 0.06)))
    if narrative_chars > 0:
        density_supported_targets.append(int(math.floor(narrative_chars / 0.012)))
    density_supported_target = min(density_supported_targets) if density_supported_targets else 0
    supported_candidates = [
        value
        for value in (time_supported_target, density_supported_target)
        if int(value or 0) > 0
    ]
    return {
        "evidence_chars": int(evidence_chars),
        "narrative_chars": int(narrative_chars),
        "verified_duration": float(verified_duration),
        "time_supported_target": int(time_supported_target),
        "density_supported_target": int(density_supported_target),
        "supported_target": int(min(supported_candidates) if supported_candidates else 0),
        "story_arc_count": len([item for item in story_arcs or [] if str(item or "").strip()]),
    }


def estimate_video_copywriting_default_target_capacity(evidence_text, story_arcs=None) -> dict:
    arcs = [
        str(item or "").strip()
        for item in (story_arcs or [])
        if str(item or "").strip()
    ]
    if not arcs:
        timestamp_arcs = build_video_copywriting_long_form_timestamp_evidence_arcs(
            evidence_text,
            max_beats=512,
        )
        evidence_arcs = build_video_copywriting_long_form_evidence_beat_arcs(
            evidence_text,
            max_beats=512,
        )
        timestamp_arcs = normalize_video_copywriting_long_form_story_arcs(
            timestamp_arcs,
            max_arcs=512,
        )
        evidence_arcs = normalize_video_copywriting_long_form_story_arcs(
            evidence_arcs,
            max_arcs=512,
        )
        arcs = timestamp_arcs or evidence_arcs
    stats = _video_copywriting_long_form_capacity_stats(evidence_text, arcs)
    stats["story_arcs"] = arcs
    return stats


def adapt_video_copywriting_default_target_info_to_evidence(
    target_info,
    evidence_text,
    story_arcs=None,
    *,
    safety_ratio=0.80,
) -> dict:
    info = dict(target_info or {})
    if (
        info.get("explicit")
        or info.get("duration_target")
        or info.get("inherited")
        or info.get("default_target_adapted")
    ):
        return info
    current_target = video_copywriting_long_form_target_chars(info)
    if current_target < 6000:
        return info
    stats = estimate_video_copywriting_default_target_capacity(evidence_text, story_arcs)
    supported_target = int(stats.get("supported_target") or 0)
    if supported_target <= 0 or current_target <= supported_target:
        return info
    try:
        ratio = max(0.50, min(0.95, float(safety_ratio or 0.80)))
    except (TypeError, ValueError):
        ratio = 0.80
    adaptive_target = max(1, int(math.floor(supported_target * ratio)))
    adaptive_target = min(adaptive_target, current_target, supported_target)
    tolerance = AUTONOMOUS_OUTPUT_LENGTH_TOLERANCE_CHARS
    minimum = max(1, adaptive_target - tolerance)
    maximum = min(supported_target, adaptive_target + tolerance)
    maximum = max(minimum, maximum)
    return {
        **info,
        "min": int(minimum),
        "max": int(maximum),
        "target": int(max(minimum, min(maximum, adaptive_target))),
        "exact": None,
        "explicit": False,
        "is_range": False,
        "source": "adaptive_default_from_evidence",
        "default_target_adapted": True,
        "original_default_target": int(current_target),
        "evidence_supported_target": int(supported_target),
        "evidence_verified_duration_seconds": round(float(stats.get("verified_duration") or 0.0), 3),
        "evidence_density_supported_target": int(stats.get("density_supported_target") or 0),
        "evidence_time_supported_target": int(stats.get("time_supported_target") or 0),
        "evidence_story_arc_count": int(stats.get("story_arc_count") or 0),
    }


def _clamped_float(value, default=1.0, minimum=0.65, maximum=1.45) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        parsed = float(default)
    if not math.isfinite(parsed):
        parsed = float(default)
    return max(float(minimum), min(float(maximum), parsed))


def _allocate_weighted_integer_total(total, weights, *, lower=1, upper=0) -> list[int]:
    """Allocate an exact integer total without letting a dense arc exceed capacity."""

    normalized = [_clamped_float(item) for item in (weights or [])]
    count = len(normalized)
    if count <= 0:
        return []
    total = max(count, int(total or 0))
    lower = max(1, min(int(lower or 1), total // count))
    upper = max(lower, int(upper or total))
    if total > upper * count:
        raise ValueError(
            f"总目标 {total} 个有效字无法装入 {count} 个单片段安全容量 {upper} 的剧情片段；"
            "必须增加自然分段，不能静默抬高单次输出预算。"
        )
    allocation = [lower for _ in range(count)]
    remaining = total - lower * count
    active = {index for index in range(count) if allocation[index] < upper}
    while remaining > 0 and active:
        weight_total = sum(normalized[index] for index in active) or float(len(active))
        grants = {}
        for index in active:
            room = upper - allocation[index]
            share = max(1, int(math.floor(remaining * normalized[index] / weight_total)))
            grants[index] = min(room, share)
        granted = min(remaining, sum(grants.values()))
        if granted <= 0:
            break
        overflow = sum(grants.values()) - granted
        if overflow > 0:
            for index in sorted(grants, key=lambda item: (normalized[item], item)):
                if overflow <= 0:
                    break
                reduction = min(grants[index], overflow)
                grants[index] -= reduction
                overflow -= reduction
        for index, grant in grants.items():
            allocation[index] += grant
            remaining -= grant
        active = {index for index in active if allocation[index] < upper}
    index = 0
    while remaining > 0:
        slot = index % count
        if allocation[slot] < upper:
            allocation[slot] += 1
            remaining -= 1
        index += 1
    return allocation


def build_video_copywriting_long_form_segment_budgets(
    target_info,
    segment_count,
    *,
    weights=None,
    display_allowance=0.0,
) -> list[dict]:
    info = target_info if isinstance(target_info, dict) else {}
    target, global_min, global_max = normalize_video_copywriting_long_form_target_range(info)
    target = max(1, target)
    count = max(1, int(segment_count or 1))
    normalized_weights = list(weights or [])[:count]
    normalized_weights.extend([1.0] * (count - len(normalized_weights)))
    try:
        allowance = max(0.0, min(0.65, float(display_allowance or 0.0)))
    except (TypeError, ValueError):
        allowance = 0.0
    counted_capacity = video_copywriting_long_form_counted_capacity(allowance)
    average = max(1, int(math.ceil(target / count)))
    lower = min(
        average,
        max(VIDEO_COPYWRITING_LONG_FORM_MIN_COUNTED_CHARS_PER_SEGMENT, int(average * 0.42)),
    )
    targets = _allocate_weighted_integer_total(
        target,
        normalized_weights,
        lower=lower,
        upper=counted_capacity,
    )
    lower_ratio = max(0.70, min(1.0, global_min / max(target, 1)))
    upper_ratio = max(1.0, min(1.35, global_max / max(target, 1)))
    budgets = []
    for index in range(count):
        segment_target = targets[index]
        segment_min = max(1, int(math.floor(segment_target * lower_ratio)))
        segment_max = max(segment_target, int(math.ceil(segment_target * upper_ratio)))
        segment_max = min(counted_capacity, segment_max)
        budgets.append(
            {
                "index": index + 1,
                "target": segment_target,
                "min": min(segment_target, segment_min),
                "max": max(segment_target, segment_max),
                "weight": _clamped_float(normalized_weights[index]),
            }
        )
    return budgets


def _extract_json_object(text) -> dict:
    current = str(text or "").strip().lstrip("\ufeff")
    current = re.sub(r"^```(?:json)?\s*", "", current, flags=re.I)
    current = re.sub(r"\s*```$", "", current)
    try:
        parsed = json.loads(current)
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        pass
    start = current.find("{")
    end = current.rfind("}")
    if start < 0 or end <= start:
        return {}
    try:
        parsed = json.loads(current[start : end + 1])
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def extract_video_copywriting_long_form_story_arcs(evidence_text, preferred_count=0) -> list[str]:
    """Prefer the authored story spine over arbitrary character slicing."""

    text = str(evidence_text or "").replace("\r\n", "\n").replace("\r", "\n")
    headings = (
        "电影解说主线段落表：",
        "电影解说剧情骨架：",
        "学习稿式剧情顺序骨架：",
        "剧情事实核验轨：",
    )
    candidates = []
    for heading in headings:
        start = text.find(heading)
        if start < 0:
            continue
        lines = text[start + len(heading) :].splitlines()
        arcs = []
        for raw_line in lines:
            line = re.sub(r"\s+", " ", str(raw_line or "")).strip()
            if not line or line.startswith("使用规则"):
                continue
            if arcs and re.match(r"^[^\n：:]{2,28}[：:]$", line) and not re.match(r"^\d{1,3}[.、]", line):
                break
            if re.match(r"^\d{1,3}[.、]", line):
                arcs.append(line[:900])
        if arcs:
            candidates.append(arcs)
    if not candidates:
        return []
    preferred = max(0, int(preferred_count or 0))
    if preferred:
        for arcs in candidates:
            if len(arcs) >= preferred:
                return arcs
    return max(candidates, key=len)


def build_video_copywriting_long_form_plain_text_evidence_arcs(
    evidence_text,
    *,
    max_beats=512,
) -> list[str]:
    """Build ordered, source-locked beats from a plain recognition transcript.

    Text uploads normally have neither a project timeline nor SRT timestamps.
    They still carry a real narrative order: every returned beat is derived from
    one contiguous source line/sentence and receives a deterministic ID.  The
    IDs describe source order only; they must never be interpreted as invented
    timestamps or external plot knowledge.
    """

    text = str(evidence_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return []
    # Keep verified timestamp rows on their dedicated path below.  Treating an
    # SRT file as generic prose would throw away its stronger time evidence.
    if re.search(
        r"(?m)(?<!\d)\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?\s*-->",
        text,
    ):
        return []

    ignored_headings = {
        "电影解说主线段落表：",
        "电影解说剧情骨架：",
        "学习稿式剧情顺序骨架：",
        "剧情事实核验轴：",
    }
    source_units = []
    for raw_line in text.splitlines():
        line = re.sub(r"\s+", " ", str(raw_line or "")).strip()
        if not line or line in ignored_headings:
            continue
        if re.fullmatch(r"\d{1,8}", line):
            continue
        source_units.append(line)
    if len(source_units) <= 1:
        source_units = _split_video_copywriting_long_form_natural_beat_text(text)

    natural_units = []
    for source_unit in source_units:
        natural_units.extend(
            _split_video_copywriting_long_form_natural_beat_text(source_unit)
        )

    resolved_units = []
    pending_short_units = []
    for unit in natural_units:
        compact = re.sub(r"\s+", "", unit)
        if len(compact) < 6:
            pending_short_units.append(unit)
            continue
        if pending_short_units:
            unit = " ".join([*pending_short_units, unit]).strip()
            pending_short_units = []
        resolved_units.append(unit)
    if pending_short_units:
        tail = " ".join(pending_short_units).strip()
        if resolved_units:
            resolved_units[-1] = f"{resolved_units[-1]} {tail}".strip()
        elif tail:
            resolved_units.append(tail)

    limit = max(1, int(max_beats or 512))
    if len(resolved_units) > limit:
        # Group contiguous source units *before* assigning IDs.  The generic
        # beat expander embeds child IDs when it groups an already-labelled
        # catalog, which makes those internal identifiers look like story text
        # to the model.  Plain text needs one clean canonical ID per group.
        resolved_units = [
            " ".join(group).strip()
            for group in _partition_contiguous(resolved_units, limit)
            if group
        ]

    arcs = []
    for source_index, unit in enumerate(resolved_units):
        digest = hashlib.sha256(
            f"{source_index + 1}\0{unit}".encode("utf-8", errors="ignore")
        ).hexdigest()[:16]
        event_id = canonical_video_copywriting_long_form_alignment_event_id(
            {
                "track": "long_form_evidence_beat",
                "entry_index": source_index,
                "event_id": digest,
            }
        )
        arcs.append(f"{event_id} {unit}"[:900])
    return arcs


def _partition_contiguous(items: list[str], count: int) -> list[list[str]]:
    count = max(1, int(count or 1))
    if not items:
        return [[] for _ in range(count)]
    result = []
    for index in range(count):
        start = int(round(index * len(items) / count))
        end = int(round((index + 1) * len(items) / count))
        result.append(items[start:end])
    return result


def canonical_video_copywriting_long_form_alignment_event_id(entry) -> str:
    item = entry if isinstance(entry, dict) else {}
    track = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(item.get("track") or "event").strip()).strip("-") or "event"
    track = _stable_video_copywriting_event_id_component(track, 32)
    raw_event_id = re.sub(
        r"[\s\[\]]+",
        "-",
        str(item.get("event_id") or "").strip(),
    ).strip("-")
    try:
        entry_index = int(item.get("entry_index") or 0)
    except (TypeError, ValueError):
        entry_index = 0
    prefix = f"{track}:{entry_index + 1:04d}"
    if not raw_event_id:
        return prefix
    raw_capacity = VIDEO_COPYWRITING_LONG_FORM_EVENT_ID_MAX_CHARS - len(prefix) - 1
    raw_event_id = _stable_video_copywriting_event_id_component(raw_event_id, raw_capacity)
    return f"{prefix}:{raw_event_id}"


def build_video_copywriting_long_form_alignment_arcs(entries) -> list[str]:
    def entry_interval(entry):
        try:
            start_seconds = float(entry.get("start"))
        except (TypeError, ValueError):
            start_seconds = _video_copywriting_long_form_timecode_seconds(entry.get("start_text"))
        try:
            end_seconds = float(entry.get("end"))
        except (TypeError, ValueError):
            end_seconds = _video_copywriting_long_form_timecode_seconds(entry.get("end_text"))
        if (
            start_seconds is None
            or end_seconds is None
            or not math.isfinite(start_seconds)
            or not math.isfinite(end_seconds)
            or end_seconds <= start_seconds
        ):
            return None
        return float(start_seconds), float(end_seconds)

    def entry_facts(entry, *, source_prefix=""):
        facts = []
        field_specs = (
            ("叙事", "narrative"),
            ("文本", "text"),
            ("画面", "visual"),
            ("对白", "voice"),
        )
        for label, field in field_specs:
            value = re.sub(r"\s+", " ", str(entry.get(field) or "")).strip()
            if not value:
                continue
            normalized = re.sub(r"\s+", "", value).lower()
            matched_index = -1
            for index, fact in enumerate(facts):
                existing = fact["normalized"]
                exact_match = normalized == existing
                containment_match = normalized in existing or existing in normalized
                semantic_sensitive = bool(
                    re.search(r"(?:不|没|無|无|未|否|非|别|莫|勿|[0-9０-９])", normalized + existing)
                )
                if exact_match or (containment_match and not semantic_sensitive):
                    matched_index = index
                    break
            current_label = (source_prefix + label).strip("·")
            if matched_index < 0:
                facts.append(
                    {
                        "labels": [current_label],
                        "text": value,
                        "normalized": normalized,
                    }
                )
                continue
            fact = facts[matched_index]
            if current_label not in fact["labels"]:
                fact["labels"].append(current_label)
            if len(normalized) > len(fact["normalized"]):
                fact["text"] = value
                fact["normalized"] = normalized
        if not facts:
            fallback = re.sub(r"\s+", " ", str(entry.get("normalized") or "")).strip()
            if fallback:
                facts.append(
                    {
                        "labels": [(source_prefix + "归一证据").strip("·")],
                        "text": fallback,
                        "normalized": re.sub(r"\s+", "", fallback).lower(),
                    }
                )
        return facts

    rows = []
    for source_index, entry in enumerate(entries or []):
        if not isinstance(entry, dict):
            continue
        facts = entry_facts(entry)
        if not facts:
            continue
        rows.append(
            {
                "entry": dict(entry),
                "facts": facts,
                "interval": entry_interval(entry),
                "source_index": source_index,
                "track": str(entry.get("track") or "").strip(),
            }
        )
    if not rows:
        return []

    primary_rows = [row for row in rows if row["track"] == "writing_event_track"]
    selected_rows = primary_rows or rows
    overlays = [row for row in rows if row not in selected_rows]
    selected_rows.sort(
        key=lambda row: (
            row["interval"] is None,
            row["interval"][0] if row["interval"] else row["source_index"],
            row["interval"][1] if row["interval"] else row["source_index"],
            row["source_index"],
        )
    )
    groups = []
    for row in selected_rows:
        interval = row["interval"]
        if (
            groups
            and interval is not None
            and groups[-1]["interval"] is not None
            and abs(interval[0] - groups[-1]["interval"][0]) <= 0.001
            and abs(interval[1] - groups[-1]["interval"][1]) <= 0.001
        ):
            groups[-1]["rows"].append(row)
        else:
            groups.append({"rows": [row], "interval": interval, "overlays": []})

    for overlay in overlays:
        interval = overlay["interval"]
        if interval is None:
            continue
        exact_group = next(
            (
                group
                for group in groups
                if group["interval"] is not None
                and abs(group["interval"][0] - interval[0]) <= 0.001
                and abs(group["interval"][1] - interval[1]) <= 0.001
            ),
            None,
        )
        if exact_group is not None:
            exact_group["overlays"].append(overlay)

    arcs = []
    for group_index, group in enumerate(groups):
        group_rows = group["rows"]
        first_entry = group_rows[0]["entry"]
        parallel = (
            len(group_rows) > 1
            or bool(group["overlays"])
            or any(len(row.get("facts") or []) > 1 for row in group_rows)
        )
        if len(group_rows) == 1:
            event_id = canonical_video_copywriting_long_form_alignment_event_id(first_entry)
        else:
            group_fingerprint = json.dumps(
                [
                    canonical_video_copywriting_long_form_alignment_event_id(row["entry"])
                    for row in group_rows
                ],
                ensure_ascii=False,
            )
            event_id = canonical_video_copywriting_long_form_alignment_event_id(
                {
                    "track": "writing_event_parallel_group",
                    "entry_index": group_index,
                    "event_id": hashlib.sha256(group_fingerprint.encode("utf-8")).hexdigest()[:16],
                }
            )
        collected_facts = []
        for row in group_rows:
            collected_facts.extend(row["facts"])
        for overlay in group["overlays"]:
            collected_facts.extend(entry_facts(overlay["entry"], source_prefix="故事摘要·"))
        rendered_facts = []
        seen_fact_text = set()
        for fact in collected_facts:
            normalized = str(fact.get("normalized") or "")
            if not normalized or normalized in seen_fact_text:
                continue
            seen_fact_text.add(normalized)
            labels = "+".join(str(item) for item in fact.get("labels") or [] if str(item).strip())
            rendered_facts.append(f"[{labels}] {fact.get('text')}")
        content = " ".join(rendered_facts).strip()
        if parallel:
            content = "[并行事实组] " + content
        interval = group["interval"]
        if interval is not None:
            start = _format_video_copywriting_long_form_timecode(interval[0])
            end = _format_video_copywriting_long_form_timecode(interval[1])
        else:
            start = str(first_entry.get("start_text") or first_entry.get("start") or "").strip()
            end = str(first_entry.get("end_text") or first_entry.get("end") or "").strip()
        time_range = f"[{start}-{end}] " if start or end else ""
        if content:
            arcs.append(f"{event_id} {time_range}{content}")
    return arcs


def _split_video_copywriting_long_form_natural_beat_text(text) -> list[str]:
    current = re.sub(r"\s+", " ", str(text or "")).strip()
    if not current:
        return []
    parts = [
        str(item or "").strip()
        for item in re.findall(r"[^，,。！？；!?;]+[，,。！？；!?;]*", current)
        if str(item or "").strip()
    ]
    if len(parts) <= 1:
        return [current]
    merged = []
    for part in parts:
        compact = re.sub(r"\s+", "", part)
        if len(compact) < 6 and merged:
            merged[-1] = (merged[-1] + part).strip()
        else:
            merged.append(part)
    if len(merged) > 1 and len(re.sub(r"\s+", "", merged[0])) < 6:
        merged[1] = (merged[0] + merged[1]).strip()
        merged = merged[1:]
    return merged or [current]


def expand_video_copywriting_long_form_arcs_to_natural_beats(arcs, *, max_beats=512) -> list[str]:
    """Expand verified event rows into stable, evidence-backed action beats."""

    records = []
    for arc in arcs or []:
        current = str(arc or "").strip()
        parent_event_id = _video_copywriting_long_form_arc_event_id(current)
        if not parent_event_id:
            continue
        content = current[len(parent_event_id) :].strip()
        time_match = re.match(r"^(\[[^\]\n]{1,80}\])\s*", content)
        time_prefix = str(time_match.group(1) or "").strip() if time_match else ""
        narrative = content[time_match.end() :].strip() if time_match else content
        pieces = (
            [narrative]
            if narrative.startswith("[并行事实组]")
            else _split_video_copywriting_long_form_natural_beat_text(narrative)
        )
        if len(pieces) <= 1:
            records.append((parent_event_id, content))
            continue
        for piece_index, piece in enumerate(pieces, 1):
            digest = hashlib.sha256(
                f"{parent_event_id}\0{piece_index}\0{piece}".encode("utf-8", errors="ignore")
            ).hexdigest()[:16]
            records.append(
                (
                    "",
                    ((time_prefix + " ") if time_prefix else "") + piece,
                    digest,
                )
            )

    limit = max(1, int(max_beats or 512))
    if len(records) > limit:
        grouped_records = []
        for group in _partition_contiguous(records, limit):
            child_lines = []
            child_ranges = []
            for item in group:
                child_event_id = str(item[0] or "").strip()
                child_content = str(item[1] or "").strip()
                if not child_content:
                    continue
                child_lines.append(
                    (child_event_id + " " + child_content).strip()
                    if child_event_id
                    else child_content
                )
                range_match = re.match(
                    r"^\[([0-9:.，,]+)\s*(?:-|–|—|~|至)\s*([0-9:.，,]+)\]",
                    child_content,
                )
                if range_match:
                    child_start = _video_copywriting_long_form_timecode_seconds(range_match.group(1))
                    child_end = _video_copywriting_long_form_timecode_seconds(range_match.group(2))
                    if (
                        child_start is not None
                        and child_end is not None
                        and math.isfinite(child_start)
                        and math.isfinite(child_end)
                        and child_end > child_start
                    ):
                        child_ranges.append((float(child_start), float(child_end)))
            group_content = "；".join(child_lines)
            if child_ranges and len(child_ranges) == len(child_lines):
                group_content = (
                    f"[{_format_video_copywriting_long_form_timecode(min(item[0] for item in child_ranges))}-"
                    f"{_format_video_copywriting_long_form_timecode(max(item[1] for item in child_ranges))}] "
                    + group_content
                )
            digest = hashlib.sha256(group_content.encode("utf-8", errors="ignore")).hexdigest()[:16]
            grouped_records.append(("", group_content, digest))
        records = grouped_records

    result = []
    for index, record in enumerate(records):
        original_event_id = str(record[0] or "").strip()
        content = str(record[1] or "").strip()
        if original_event_id:
            event_id = original_event_id
        else:
            digest = str(record[2] or "").strip()
            event_id = canonical_video_copywriting_long_form_alignment_event_id(
                {
                    "track": "long_form_evidence_beat",
                    "entry_index": index,
                    "event_id": digest,
                }
            )
        if content:
            result.append(f"{event_id} {content}"[:900])
    return result


def build_video_copywriting_long_form_evidence_beat_arcs(
    evidence_text,
    *,
    preferred_count=0,
    max_beats=512,
) -> list[str]:
    outline_rows = extract_video_copywriting_long_form_story_arcs(
        evidence_text,
        preferred_count=preferred_count,
    )
    if not outline_rows:
        return build_video_copywriting_long_form_plain_text_evidence_arcs(
            evidence_text,
            max_beats=max_beats,
        )
    outline_arcs = []
    for index, row in enumerate(outline_rows):
        digest = hashlib.sha256(str(row or "").encode("utf-8", errors="ignore")).hexdigest()[:16]
        event_id = canonical_video_copywriting_long_form_alignment_event_id(
            {
                "track": "long_form_story_outline",
                "entry_index": index,
                "event_id": digest,
            }
        )
        outline_arcs.append(f"{event_id} {str(row or '').strip()}"[:900])
    return expand_video_copywriting_long_form_arcs_to_natural_beats(
        outline_arcs,
        max_beats=max_beats,
    )


def build_video_copywriting_long_form_timestamp_evidence_arcs(
    evidence_text,
    *,
    max_beats=512,
) -> list[str]:
    """Extract canonical events from real timestamp/SRT rows without percentage scopes."""

    lines = str(evidence_text or "").replace("\r\n", "\n").replace("\r", "\n").splitlines()
    time_range_pattern = re.compile(
        r"(?<!\d)([0-9]{1,2}:[0-9]{2}(?::[0-9]{2})?(?:[.,，][0-9]{1,3})?)"
        r"\s*(?:-->|→|至|[-–—~])\s*"
        r"([0-9]{1,2}:[0-9]{2}(?::[0-9]{2})?(?:[.,，][0-9]{1,3})?)(?!\d)"
    )
    records = []
    index = 0
    while index < len(lines):
        line = re.sub(r"\s+", " ", str(lines[index] or "")).strip()
        match = time_range_pattern.search(line)
        if not match:
            index += 1
            continue
        start_seconds = _video_copywriting_long_form_timecode_seconds(match.group(1))
        end_seconds = _video_copywriting_long_form_timecode_seconds(match.group(2))
        content = line[match.end() :].strip(" \t[]【】()（）:：|-–—>→")
        if re.fullmatch(
            r"(?:(?:align|line|position|size|vertical|region):\S+\s*)+",
            content,
            flags=re.I,
        ):
            content = ""
        next_index = index + 1
        used_following_lines = not content
        if used_following_lines:
            following = []
            while next_index < len(lines) and len(following) < 3:
                candidate = re.sub(r"\s+", " ", str(lines[next_index] or "")).strip()
                if not candidate:
                    if following:
                        break
                    next_index += 1
                    continue
                if time_range_pattern.search(candidate):
                    break
                if re.fullmatch(r"\d{1,8}", candidate):
                    next_index += 1
                    continue
                following.append(candidate)
                next_index += 1
            content = " ".join(following).strip()
        content = re.sub(r"<[^>\n]{1,120}>", "", content)
        content = re.sub(r"\s+", " ", content).strip()
        if (
            start_seconds is not None
            and end_seconds is not None
            and math.isfinite(start_seconds)
            and math.isfinite(end_seconds)
            and end_seconds > start_seconds
            and len(re.sub(r"\s+", "", content)) >= 4
        ):
            records.append(
                {
                    "start_seconds": float(start_seconds),
                    "end_seconds": float(end_seconds),
                    "content": content,
                }
            )
        index = max(index + 1, next_index if used_following_lines else index + 1)

    unique_records = []
    seen_records = set()
    for record in records:
        normalized_content = re.sub(r"\s+", "", str(record.get("content") or "")).lower()
        key = (
            int(round(float(record["start_seconds"]) * 1000.0)),
            int(round(float(record["end_seconds"]) * 1000.0)),
            normalized_content,
        )
        if key in seen_records:
            continue
        seen_records.add(key)
        unique_records.append(record)
    unique_records.sort(
        key=lambda item: (
            float(item["start_seconds"]),
            float(item["end_seconds"]),
            str(item.get("content") or ""),
        )
    )

    merged_records = []
    for record in unique_records:
        if merged_records and float(record["start_seconds"]) < float(merged_records[-1]["end_seconds"]):
            previous = merged_records[-1]
            previous["end_seconds"] = max(
                float(previous["end_seconds"]),
                float(record["end_seconds"]),
            )
            content = str(record.get("content") or "").strip()
            if content and content not in str(previous.get("content") or ""):
                previous["content"] = str(previous.get("content") or "").rstrip("；;。 ") + "；" + content
            continue
        merged_records.append(dict(record))

    arcs = []
    for record_index, record in enumerate(merged_records):
        start_seconds = float(record["start_seconds"])
        end_seconds = float(record["end_seconds"])
        content = str(record.get("content") or "").strip()
        digest = hashlib.sha256(
            f"{start_seconds:.3f}\0{end_seconds:.3f}\0{content}".encode(
                "utf-8",
                errors="ignore",
            )
        ).hexdigest()[:16]
        event_id = canonical_video_copywriting_long_form_alignment_event_id(
            {
                "track": "long_form_timestamp_evidence",
                "entry_index": record_index,
                "event_id": digest,
            }
        )
        time_label = (
            f"[{_format_video_copywriting_long_form_timecode(start_seconds)}-"
            f"{_format_video_copywriting_long_form_timecode(end_seconds)}]"
        )
        arcs.append(f"{event_id} {time_label} {content}")
    return expand_video_copywriting_long_form_arcs_to_natural_beats(
        arcs,
        max_beats=max_beats,
    )


def _video_copywriting_long_form_arc_event_id(arc) -> str:
    # Canonical IDs intentionally contain ':' (track:ordinal[:source-id]).
    # Capture the complete first token; excluding ':' here silently erased all
    # validated event boundaries when the deterministic plan was built.
    match = re.match(
        r"^([A-Za-z0-9_.-]+:\d{4}(?::[^\s\[]{1,120})?)\s+",
        str(arc or "").strip(),
    )
    return str(match.group(1) or "").strip() if match else ""


def normalize_video_copywriting_long_form_story_arcs(arcs, *, max_arcs=512) -> list[str]:
    """Deduplicate canonical evidence beats and enforce real timestamp order."""

    records = []
    seen = set()
    for source_index, arc in enumerate(arcs or []):
        current = str(arc or "").strip()
        event_id = _video_copywriting_long_form_arc_event_id(current)
        if not event_id:
            continue
        content = current[len(event_id) :].strip()
        dedupe_content = re.sub(
            r"^(\[[^\]\n]{1,80}\]\s*)?\d{1,4}[.、]\s*",
            lambda match: str(match.group(1) or ""),
            content,
        )
        dedupe_key = re.sub(r"\s+", "", dedupe_content).lower()
        if not dedupe_key or dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        range_match = re.match(
            r"^\[([0-9:.，,]+)\s*(?:-|–|—|~|至)\s*([0-9:.，,]+)\]",
            content,
        )
        start_seconds = (
            _video_copywriting_long_form_timecode_seconds(range_match.group(1))
            if range_match
            else None
        )
        end_seconds = (
            _video_copywriting_long_form_timecode_seconds(range_match.group(2))
            if range_match
            else None
        )
        timed = bool(
            start_seconds is not None
            and end_seconds is not None
            and math.isfinite(start_seconds)
            and math.isfinite(end_seconds)
            and end_seconds > start_seconds
        )
        records.append(
            {
                "arc": current,
                "source_index": source_index,
                "timed": timed,
                "start_seconds": float(start_seconds) if timed else 0.0,
                "end_seconds": float(end_seconds) if timed else 0.0,
            }
        )
    if records and all(record["timed"] for record in records):
        records.sort(
            key=lambda record: (
                record["start_seconds"],
                record["end_seconds"],
                record["source_index"],
            )
        )
    limit = max(1, int(max_arcs or 512))
    return [str(record["arc"]) for record in records[:limit]]


def _compact_video_copywriting_long_form_boundary_catalog(
    boundary_catalog,
    *,
    max_chars=70000,
) -> str:
    """Keep every canonical ID while bounding the planner's directory size."""

    lines = [
        re.sub(r"\s+", " ", str(item or "")).strip()
        for item in (boundary_catalog or [])
        if str(item or "").strip()
    ]
    if not lines:
        return ""
    limit = max(1024, int(max_chars or 70000))
    joined = "\n".join(lines)
    if len(joined) <= limit:
        return joined
    per_line_limit = max(
        VIDEO_COPYWRITING_LONG_FORM_EVENT_ID_MAX_CHARS + 12,
        (limit - max(0, len(lines) - 1)) // len(lines),
    )
    compacted = []
    for line in lines:
        event_id = _video_copywriting_long_form_arc_event_id(line)
        if not event_id:
            compacted.append(line[:per_line_limit])
            continue
        content = line[len(event_id) :].strip()
        remaining = max(0, per_line_limit - len(event_id) - 1)
        compacted.append((event_id + (" " + content[:remaining] if remaining else "")).strip())
    result = "\n".join(compacted)
    # With the catalog's 512-row ceiling and bounded canonical IDs this is
    # normally already below the limit.  Refuse silent tail loss if future
    # constants ever violate that invariant.
    if len(result) > limit:
        raise ValueError("canonical 事件目录超过安全上下文预算，无法在保留全部事件 ID 的前提下规划。")
    return result


def validate_video_copywriting_long_form_evidence_density(
    evidence_text,
    story_arcs,
    *,
    target_chars,
) -> tuple[bool, str]:
    """Refuse a long target when verified material is too sparse to expand honestly."""

    target = max(1, int(target_chars or 1))
    unique_narratives = []
    seen_narratives = set()
    intervals = []
    for arc in story_arcs or []:
        current = str(arc or "").strip()
        event_id = _video_copywriting_long_form_arc_event_id(current)
        content = current[len(event_id) :].strip() if event_id else current
        range_match = re.match(
            r"^\[([0-9:.，,]+)\s*(?:-|–|—|~|至)\s*([0-9:.，,]+)\]\s*",
            content,
        )
        if range_match:
            start_seconds = _video_copywriting_long_form_timecode_seconds(range_match.group(1))
            end_seconds = _video_copywriting_long_form_timecode_seconds(range_match.group(2))
            if (
                start_seconds is not None
                and end_seconds is not None
                and math.isfinite(start_seconds)
                and math.isfinite(end_seconds)
                and end_seconds > start_seconds
            ):
                intervals.append((float(start_seconds), float(end_seconds)))
            content = content[range_match.end() :].strip()
        content = re.sub(r"^\d{1,4}[.、]\s*", "", content)
        normalized = re.sub(r"\s+", "", content).lower()
        if normalized and normalized not in seen_narratives:
            seen_narratives.add(normalized)
            unique_narratives.append(normalized)

    narrative_chars = sum(len(item) for item in unique_narratives)
    evidence_chars = len(re.sub(r"\s+", "", str(evidence_text or "")))
    minimum_evidence_chars = min(12000, max(240, int(math.ceil(target * 0.06))))
    minimum_narrative_chars = min(4000, max(36, int(math.ceil(target * 0.012))))
    if evidence_chars + narrative_chars < minimum_evidence_chars or narrative_chars < minimum_narrative_chars:
        return False, (
            f"当前可验证证据约 {evidence_chars + narrative_chars} 个有效字符、"
            f"独立剧情拍点内容约 {narrative_chars} 个字符，"
            f"不足以无重复地支撑 {target} 字正文（保守门槛分别为 "
            f"{minimum_evidence_chars}/{minimum_narrative_chars}）。"
        )

    if intervals:
        merged_intervals = []
        for start_seconds, end_seconds in sorted(intervals):
            if merged_intervals and start_seconds <= merged_intervals[-1][1]:
                merged_intervals[-1] = (
                    merged_intervals[-1][0],
                    max(merged_intervals[-1][1], end_seconds),
                )
            else:
                merged_intervals.append((start_seconds, end_seconds))
        verified_duration = sum(end - start for start, end in merged_intervals)
        supported_target = max(
            VIDEO_COPYWRITING_LONG_FORM_VISIBLE_CHARS_PER_SEGMENT,
            int(math.floor(verified_duration * 32.0)),
        )
        if target > supported_target:
            return False, (
                f"当前时间证据去重后约 {verified_duration:.1f} 秒，保守最多支撑约 {supported_target} 字；"
                f"用户要求 {target} 字。继续扩写会放大重复、猜测或空泛评论。"
            )
    return True, ""


def _video_copywriting_repetition_unit(text):
    compact = re.sub(r"[^\u3400-\u9fffA-Za-z0-9]+", "", str(text or ""))
    return re.sub(r"\d+", "0", compact).casefold()


def _is_video_copywriting_dialogue_surface(text):
    return bool(re.match(r"^\s*\[[^\]\n]{1,40}\]\s*", str(text or "")))


def validate_video_copywriting_long_form_final_repetition(final_text) -> tuple[bool, str]:
    """Reject repeated prose after all accepted segments are merged."""

    ok, reason = validate_video_copywriting_long_form_segment_quality(final_text)
    if not ok:
        return False, reason
    normalized = re.sub(r"\r\n?", "\n", str(final_text or ""))
    line_units = [
        _video_copywriting_repetition_unit(line)
        for line in normalized.splitlines()
        if not _is_video_copywriting_dialogue_surface(line)
    ]
    line_counts = Counter(unit for unit in line_units if len(unit) >= 24)
    if any(count >= 3 and len(unit) * count >= 180 for unit, count in line_counts.items()):
        return False, "final script repeats the same non-dialogue line too many times"

    sentence_units = [
        _video_copywriting_repetition_unit(sentence)
        for sentence in re.split(r"[\n\u3002\uff01\uff1f!?;；]+", normalized)
        if not _is_video_copywriting_dialogue_surface(sentence)
    ]
    sentence_counts = Counter(unit for unit in sentence_units if len(unit) >= 24)
    if any(count >= 4 and len(unit) * count >= 180 for unit, count in sentence_counts.items()):
        return False, "final script repeats the same sentence too many times"

    paragraph_units = [
        _video_copywriting_repetition_unit(paragraph)
        for paragraph in re.split(r"\n\s*\n+", normalized)
        if not _is_video_copywriting_dialogue_surface(paragraph)
    ]
    paragraph_counts = Counter(unit for unit in paragraph_units if len(unit) >= 80)
    if any(count >= 2 and len(unit) * count >= 240 for unit, count in paragraph_counts.items()):
        return False, "final script repeats the same paragraph"
    return True, ""


def _has_explicit_video_copywriting_story_scope(user_text) -> bool:
    text = re.sub(r"\s+", "", str(user_text or ""))
    if not text:
        return False
    return bool(
        re.search(
            r"(?:只(?:写|讲)|重点(?:写|讲)|围绕|聚焦|视角|人物线|关系线|感情线|事业线|支线|副线|专题|"
            r"第[零〇一二两三四五六七八九十百千万\d]+集|从.+?角度|以.+?为主)",
            text,
        )
    )


def build_video_copywriting_long_form_fallback_plan(
    evidence_text,
    budgets,
    *,
    user_text="",
    story_arcs=None,
) -> list[dict]:
    budgets = list(budgets or [])
    scoped_request = _has_explicit_video_copywriting_story_scope(user_text)
    arcs = []
    if not scoped_request:
        arcs = [str(item or "").strip() for item in (story_arcs or []) if str(item or "").strip()]
        if not arcs:
            arcs = extract_video_copywriting_long_form_story_arcs(
                evidence_text,
                preferred_count=len(budgets),
            )
    groups = _partition_contiguous(arcs, len(budgets) or 1)
    group_density = [max(1, sum(len(line) for line in group)) for group in groups]
    average_density = sum(group_density) / max(len(group_density), 1)
    plan = []
    for index, budget in enumerate(budgets):
        scope_lines = groups[index] if index < len(groups) else []
        scope = "\n".join(scope_lines).strip()
        if not scope:
            start_percent = int(round(index * 100 / max(len(budgets), 1)))
            end_percent = int(round((index + 1) * 100 / max(len(budgets), 1)))
            scope = (
                f"只在用户本轮明确选择的叙事范围内，按已证实事件的真实时间顺序覆盖第 "
                f"{index + 1}/{len(budgets)} 个连续区间（约为所选范围时间线的 {start_percent}%-{end_percent}%）；"
                "不得扩入用户未选择的主线、支线、人物线、关系线、专题或其他集数。"
            )
        density = group_density[index] if index < len(group_density) else average_density
        fallback_weight = _clamped_float(
            math.sqrt(max(density, 1) / max(average_density, 1.0)),
        )
        start_event_id = _video_copywriting_long_form_arc_event_id(scope_lines[0]) if scope_lines else ""
        end_event_id = _video_copywriting_long_form_arc_event_id(scope_lines[-1]) if scope_lines else ""
        plan.append(
            {
                **dict(budget or {}),
                "scope": scope[:3200],
                "bridge": "承接上一段最后一个已发生后果，直接进入本段下一步行动。" if index else "从用户所选范围内最有冲突的真实节点入戏。",
                "weight": fallback_weight,
                "start_event_id": start_event_id,
                "end_event_id": end_event_id,
            }
        )
    return plan


def normalize_video_copywriting_long_form_plan(raw_plan, fallback_plan) -> list[dict]:
    fallback = [dict(item or {}) for item in (fallback_plan or [])]
    parsed = _extract_json_object(raw_plan)
    raw_segments = parsed.get("segments") if isinstance(parsed.get("segments"), list) else []
    normalized = []
    for index, fallback_item in enumerate(fallback):
        candidate = raw_segments[index] if index < len(raw_segments) and isinstance(raw_segments[index], dict) else {}
        scope = str(
            candidate.get("scope")
            or candidate.get("story_scope")
            or candidate.get("coverage")
            or fallback_item.get("scope")
            or ""
        ).strip()
        bridge = str(candidate.get("bridge") or candidate.get("transition") or fallback_item.get("bridge") or "").strip()
        weight = _clamped_float(
            candidate.get("weight", candidate.get("density_weight", fallback_item.get("weight", 1.0)))
        )
        start_event_id = str(
            candidate.get("start_event_id")
            or candidate.get("startEventId")
            or fallback_item.get("start_event_id")
            or ""
        ).strip()
        end_event_id = str(
            candidate.get("end_event_id")
            or candidate.get("endEventId")
            or fallback_item.get("end_event_id")
            or ""
        ).strip()
        normalized_scope_key = re.sub(r"\s+", "", scope)
        if normalized_scope_key and any(
            re.sub(r"\s+", "", str(item.get("scope") or "")) == normalized_scope_key
            for item in normalized
        ):
            scope = str(fallback_item.get("scope") or "").strip()
            weight = _clamped_float(fallback_item.get("weight", 1.0))
        normalized.append(
            {
                **fallback_item,
                "scope": scope[:3200],
                "bridge": bridge[:500],
                "weight": weight,
                "start_event_id": start_event_id,
                "end_event_id": end_event_id,
            }
        )
    return normalized


def apply_video_copywriting_long_form_plan_budgets(
    plan,
    target_info,
    *,
    display_allowance=0.0,
) -> list[dict]:
    current = [dict(item or {}) for item in (plan or [])]
    budgets = build_video_copywriting_long_form_segment_budgets(
        target_info,
        len(current),
        weights=[item.get("weight", 1.0) for item in current],
        display_allowance=display_allowance,
    )
    return [
        {
            **item,
            **budgets[index],
        }
        for index, item in enumerate(current)
    ]


def clean_video_copywriting_long_form_segment(text) -> str:
    current = str(text or "").strip()
    if not current:
        return ""
    # Metrics are not customer-visible script text.  Remove the explicit
    # metrics envelope before local length validation so a model cannot make a
    # short body appear to satisfy the contract by appending statistics.
    current = strip_incomplete_script_metrics_block(current)
    current, _metrics = split_script_metrics_block(current)
    current = re.sub(
        r"(?m)^[ \t]*"
        + re.escape(VIDEO_COPYWRITING_LONG_FORM_SEGMENT_COMPLETE_SENTINEL)
        + r"[ \t]*(?:\n|$)",
        "",
        current,
    ).rstrip()
    for prefix_size in range(len(VIDEO_COPYWRITING_LONG_FORM_SEGMENT_COMPLETE_SENTINEL), 2, -1):
        marker_prefix = VIDEO_COPYWRITING_LONG_FORM_SEGMENT_COMPLETE_SENTINEL[:prefix_size]
        if current.endswith(marker_prefix):
            current = current[: -len(marker_prefix)].rstrip()
            break
    current = re.sub(r"^```(?:txt|text|markdown)?\s*", "", current, flags=re.I)
    current = re.sub(r"\s*```$", "", current)
    current = re.sub(r"</?SHUYING_(?:SCRIPT_)?SEGMENT(?:_\d+)?>", "", current, flags=re.I)
    current = re.sub(
        r"(?m)^\s*(?:第\s*[一二三四五六七八九十百千万\d]+\s*(?:段|部分|篇)|"
        r"(?:正文)?分段\s*[一二三四五六七八九十百千万\d]+)\s*[:：。.]?\s*$\n?",
        "",
        current,
    )
    return re.sub(r"\n{4,}", "\n\n\n", current).strip()


def merge_video_copywriting_long_form_segments(
    previous_text,
    next_text,
    *,
    dedupe_same_segment_continuation=False,
) -> str:
    """Join text without deleting legitimate repetition across story ranges."""

    previous = str(previous_text or "").strip()
    current = clean_video_copywriting_long_form_segment(next_text)
    if not previous:
        return current
    if not current:
        return previous
    if dedupe_same_segment_continuation:
        previous_lines = previous.splitlines()
        current_lines = current.splitlines()
        previous_nonempty = [line.strip() for line in previous_lines if line.strip()]
        current_nonempty = [line.strip() for line in current_lines if line.strip()]
        max_overlap = min(4, len(previous_nonempty), len(current_nonempty))
        overlap = 0
        for size in range(max_overlap, 0, -1):
            if previous_nonempty[-size:] == current_nonempty[:size]:
                overlap = size
                break
        if overlap:
            skipped = 0
            kept_lines = []
            for line in current_lines:
                if line.strip() and skipped < overlap:
                    skipped += 1
                    continue
                kept_lines.append(line)
            current = "\n".join(kept_lines).strip()
    return previous if not current else f"{previous}\n{current}".strip()


def merge_all_video_copywriting_long_form_segments(segments) -> str:
    merged = ""
    for segment in segments or []:
        merged = merge_video_copywriting_long_form_segments(merged, segment)
    return merged.strip()


def validate_video_copywriting_long_form_segment_quality(
    segment_text,
    *,
    previous_text="",
) -> tuple[bool, str]:
    """Reject only high-confidence repetition/gibberish patterns, without rewriting prose."""

    compact = re.sub(
        r"[^\u3400-\u9fffA-Za-z0-9]+",
        "",
        str(segment_text or ""),
    )
    if len(compact) < 80:
        return True, ""
    repeated_run = re.search(r"(.)\1{15,}", compact)
    if repeated_run:
        return False, "正文出现连续 16 次以上的同一字符，属于明显重复填充。"
    character_counts = Counter(compact)
    dominant_character_count = max(character_counts.values(), default=0)
    if dominant_character_count / max(len(compact), 1) >= 0.35:
        return False, "单一字符占当前片段 35% 以上，属于明显重复填充。"

    # Changing only a sequence number must not turn a repeated template into
    # hundreds of apparently unique sentences.  This is a validation-only
    # fingerprint; customer-visible prose is never rewritten.
    fingerprint = re.sub(r"\d+", "0", compact)
    units = [
        re.sub(r"\d+", "0", re.sub(r"\s+", "", item).strip())
        for item in re.split(r"[\n。！？!?；;]+", str(segment_text or ""))
        if len(re.sub(r"\s+", "", item).strip()) >= 12
    ]
    if units:
        unit_counts = Counter(units)
        duplicate_unit_chars = sum(
            len(unit) * (count - 1)
            for unit, count in unit_counts.items()
            if count > 1
        )
        if (
            any(count >= 3 for count in unit_counts.values())
            and duplicate_unit_chars / max(len(compact), 1) >= 0.12
        ) or duplicate_unit_chars / max(len(compact), 1) >= 0.35:
            return False, "当前片段重复同一完整句或长行，重复内容占比过高。"

    ngram_size = 12
    if len(fingerprint) >= 240:
        current_ngrams = [
            fingerprint[index : index + ngram_size]
            for index in range(len(fingerprint) - ngram_size + 1)
        ]
        ngram_counts = Counter(current_ngrams)
        repeated_ngram_ratio = sum(
            count - 1
            for count in ngram_counts.values()
            if count > 1
        ) / max(len(current_ngrams), 1)
        if repeated_ngram_ratio >= 0.28:
            return False, "当前片段的 12 字连续表达重复密度过高，疑似同义复读或模板灌水。"

        previous_compact = re.sub(
            r"[^\u3400-\u9fffA-Za-z0-9]+",
            "",
            str(previous_text or ""),
        )
        previous_compact = re.sub(r"\d+", "0", previous_compact)
        if len(previous_compact) >= ngram_size:
            previous_ngrams = {
                previous_compact[index : index + ngram_size]
                for index in range(len(previous_compact) - ngram_size + 1)
            }
            cross_segment_overlap = sum(
                1 for ngram in current_ngrams if ngram in previous_ngrams
            ) / max(len(current_ngrams), 1)
            if cross_segment_overlap >= 0.38:
                return False, "当前片段与已验收正文的连续表达重合过高，疑似复述前文。"
    return True, ""


def is_video_copywriting_long_form_plan_payload_valid(
    raw_plan,
    expected_count,
    *,
    known_event_ids=None,
    require_contiguous=False,
    required_start_event_id="",
    required_end_event_id="",
) -> bool:
    parsed = _extract_json_object(raw_plan)
    segments = parsed.get("segments") if isinstance(parsed.get("segments"), list) else []
    if len(segments) != int(expected_count or 0):
        return False
    seen = set()
    known = [str(item or "").strip() for item in (known_event_ids or []) if str(item or "").strip()]
    positions = {event_id: index for index, event_id in enumerate(known)}
    first_start = -1
    previous_start = -1
    previous_end = -1
    for index, segment in enumerate(segments, 1):
        if not isinstance(segment, dict):
            return False
        try:
            segment_index = int(segment.get("index") or index)
        except (TypeError, ValueError):
            return False
        scope = str(segment.get("scope") or segment.get("story_scope") or segment.get("coverage") or "").strip()
        scope_key = re.sub(r"\s+", "", scope)
        if segment_index != index or not scope_key or scope_key in seen:
            return False
        if positions:
            start_event_id = str(segment.get("start_event_id") or segment.get("startEventId") or "").strip()
            end_event_id = str(segment.get("end_event_id") or segment.get("endEventId") or "").strip()
            if start_event_id not in positions or end_event_id not in positions:
                return False
            start_position = positions[start_event_id]
            end_position = positions[end_event_id]
            if (
                start_position > end_position
                or start_position < previous_start
                or end_position < previous_end
                or (previous_end >= 0 and start_position <= previous_end)
                or (require_contiguous and previous_end >= 0 and start_position != previous_end + 1)
            ):
                return False
            if first_start < 0:
                first_start = start_position
            previous_start = start_position
            previous_end = end_position
        seen.add(scope_key)
    if positions:
        required_start = str(required_start_event_id or "").strip()
        required_end = str(required_end_event_id or "").strip()
        if required_start and (required_start not in positions or first_start != positions[required_start]):
            return False
        if required_end and (required_end not in positions or previous_end != positions[required_end]):
            return False
    return True


def is_video_copywriting_long_form_split_within_parent(
    raw_plan,
    parent_plan_item,
    *,
    known_event_ids=None,
) -> bool:
    """Validate that a two-way event split covers, but never escapes, its parent."""

    known = [str(item or "").strip() for item in (known_event_ids or []) if str(item or "").strip()]
    positions = {event_id: index for index, event_id in enumerate(known)}
    parent = parent_plan_item if isinstance(parent_plan_item, dict) else {}
    parent_start = str(parent.get("start_event_id") or parent.get("startEventId") or "").strip()
    parent_end = str(parent.get("end_event_id") or parent.get("endEventId") or "").strip()
    if not positions or parent_start not in positions or parent_end not in positions:
        return False
    if positions[parent_start] >= positions[parent_end]:
        return False
    if not is_video_copywriting_long_form_plan_payload_valid(
        raw_plan,
        2,
        known_event_ids=known,
    ):
        return False
    parsed = _extract_json_object(raw_plan)
    segments = parsed.get("segments") if isinstance(parsed.get("segments"), list) else []
    child_ranges = []
    for segment in segments:
        child_start = str(segment.get("start_event_id") or segment.get("startEventId") or "").strip()
        child_end = str(segment.get("end_event_id") or segment.get("endEventId") or "").strip()
        child_ranges.append((positions[child_start], positions[child_end]))
    parent_range = (positions[parent_start], positions[parent_end])
    return bool(
        child_ranges[0][0] == parent_range[0]
        and child_ranges[-1][1] == parent_range[1]
        and all(
            parent_range[0] <= child_start <= child_end <= parent_range[1]
            for child_start, child_end in child_ranges
        )
        and child_ranges[1][0] == child_ranges[0][1] + 1
    )


def split_video_copywriting_long_form_event_range(plan_item, known_event_ids=None) -> list[dict]:
    """Build a deterministic, lossless two-way split from verified event order."""

    item = dict(plan_item or {})
    known = [str(value or "").strip() for value in (known_event_ids or []) if str(value or "").strip()]
    positions = {event_id: index for index, event_id in enumerate(known)}
    parent_start = str(item.get("start_event_id") or item.get("startEventId") or "").strip()
    parent_end = str(item.get("end_event_id") or item.get("endEventId") or "").strip()
    if parent_start not in positions or parent_end not in positions:
        return []
    start_position = positions[parent_start]
    end_position = positions[parent_end]
    if start_position >= end_position:
        return []
    midpoint = (start_position + end_position) // 2
    ranges = (
        (known[start_position], known[midpoint]),
        (known[midpoint + 1], known[end_position]),
    )
    parent_scope = str(item.get("scope") or "").strip()
    original_weight = _clamped_float(item.get("weight", 1.0))
    result = []
    for index, (child_start, child_end) in enumerate(ranges):
        scope = (
            f"只覆盖原连续范围内事件 {child_start} -> {child_end}；不得提前、越过或扩入相邻范围。"
            + ("\n原父范围约束：" + parent_scope if parent_scope else "")
        )
        result.append(
            {
                **item,
                "index": index + 1,
                "scope": scope[:3200],
                "bridge": (
                    str(item.get("bridge") or "").strip()
                    if index == 0
                    else "承接前一子区间最后一个已发生后果，直接推进原父范围的剩余事件。"
                ),
                "weight": max(0.65, original_weight / 2.0),
                "start_event_id": child_start,
                "end_event_id": child_end,
            }
        )
    return result


def _video_copywriting_long_form_timecode_seconds(value) -> float | None:
    text = str(value or "").strip().replace("，", ".").replace(",", ".")
    if not text:
        return None
    try:
        parts = [float(item) for item in text.split(":")]
    except (TypeError, ValueError):
        return None
    if not 1 <= len(parts) <= 3 or any(not math.isfinite(item) or item < 0 for item in parts):
        return None
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60.0 + part
    return seconds


def _format_video_copywriting_long_form_timecode(seconds) -> str:
    value = max(0.0, float(seconds or 0.0))
    total_millis = int(round(value * 1000.0))
    hours, remainder = divmod(total_millis, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    whole_seconds, millis = divmod(remainder, 1000)
    if hours:
        base = f"{hours:02d}:{minutes:02d}:{whole_seconds:02d}"
    else:
        base = f"{minutes:02d}:{whole_seconds:02d}"
    return f"{base}.{millis:03d}" if millis else base


def _video_copywriting_long_form_time_slice_event_id(parent_event_id, start_seconds, end_seconds) -> str:
    start_millis = int(round(float(start_seconds) * 1000.0))
    end_millis = int(round(float(end_seconds) * 1000.0))
    digest = hashlib.sha256(
        f"{parent_event_id}\0{start_millis}\0{end_millis}".encode("utf-8", errors="ignore")
    ).hexdigest()[:16]
    return canonical_video_copywriting_long_form_alignment_event_id(
        {
            "track": "long_form_time_slice",
            "entry_index": 0,
            "event_id": digest,
        }
    )


def _video_copywriting_long_form_verified_catalog_records(catalog_lines) -> list[dict]:
    """Recover timestamped canonical cue/beat rows, including grouped rows."""

    event_range_pattern = re.compile(
        r"(?<![A-Za-z0-9_.-])"
        r"([A-Za-z0-9_.-]+:\d{4}(?::[^\s\[]{1,120})?)\s+"
        r"\[([0-9:.，,]+)\s*(?:-|–|—|~|至)\s*([0-9:.，,]+)\]"
    )
    records = []
    seen = set()
    for raw_line in catalog_lines or []:
        line = str(raw_line or "").strip()
        if not line:
            continue
        matches = list(event_range_pattern.finditer(line))
        for match_index, match in enumerate(matches):
            event_id = str(match.group(1) or "").strip()
            start_seconds = _video_copywriting_long_form_timecode_seconds(match.group(2))
            end_seconds = _video_copywriting_long_form_timecode_seconds(match.group(3))
            if (
                not event_id
                or start_seconds is None
                or end_seconds is None
                or not math.isfinite(start_seconds)
                or not math.isfinite(end_seconds)
                or end_seconds <= start_seconds
            ):
                continue
            content_end = matches[match_index + 1].start() if match_index + 1 < len(matches) else len(line)
            content = line[match.end() : content_end].strip(" \t\r\n；;")
            start_seconds = round(float(start_seconds), 3)
            end_seconds = round(float(end_seconds), 3)
            key = (
                event_id,
                int(round(start_seconds * 1000.0)),
                int(round(end_seconds * 1000.0)),
                re.sub(r"\s+", "", content).lower(),
            )
            if key in seen:
                continue
            seen.add(key)
            time_label = (
                f"[{_format_video_copywriting_long_form_timecode(start_seconds)}-"
                f"{_format_video_copywriting_long_form_timecode(end_seconds)}]"
            )
            records.append(
                {
                    "event_id": event_id,
                    "start_seconds": start_seconds,
                    "end_seconds": end_seconds,
                    "line": (f"{event_id} {time_label}" + (" " + content if content else "")).strip(),
                }
            )
    return records


def split_video_copywriting_long_form_verified_time_range(
    plan_item,
    boundary_catalog=None,
) -> list[dict]:
    """Split one verified event/beat by its real timestamp interval."""

    item = dict(plan_item or {})
    mode = str(item.get("boundary_mode") or "").strip()
    parent_event_id = str(item.get("parent_event_id") or "").strip()
    start_seconds = item.get("time_start_seconds")
    end_seconds = item.get("time_end_seconds")
    root_start_seconds = item.get("root_time_start_seconds")
    root_end_seconds = item.get("root_time_end_seconds")
    embedded_split_catalog = item.get("verified_split_catalog")
    catalog_lines = [
        str(value or "").strip()
        for value in (
            embedded_split_catalog
            if isinstance(embedded_split_catalog, list)
            else boundary_catalog or []
        )
        if str(value or "").strip()
    ]
    if mode != "verified_time_subrange":
        start_event_id = str(item.get("start_event_id") or "").strip()
        end_event_id = str(item.get("end_event_id") or "").strip()
        if not start_event_id or start_event_id != end_event_id:
            return []
        parent_event_id = start_event_id
        range_match = None
        for catalog_line in catalog_lines:
            if _video_copywriting_long_form_arc_event_id(catalog_line) != parent_event_id:
                continue
            range_match = re.search(
                r"\[([0-9:.，]+)\s*(?:-|–|—|~|至)\s*([0-9:.，]+)\]",
                catalog_line,
            )
            if range_match:
                break
        if not range_match:
            return []
        start_seconds = _video_copywriting_long_form_timecode_seconds(range_match.group(1))
        end_seconds = _video_copywriting_long_form_timecode_seconds(range_match.group(2))
        root_start_seconds = start_seconds
        root_end_seconds = end_seconds
    try:
        start_seconds = float(start_seconds)
        end_seconds = float(end_seconds)
        root_start_seconds = float(root_start_seconds)
        root_end_seconds = float(root_end_seconds)
    except (TypeError, ValueError):
        return []
    if (
        not all(math.isfinite(value) for value in (start_seconds, end_seconds, root_start_seconds, root_end_seconds))
        or start_seconds < root_start_seconds
        or end_seconds > root_end_seconds
        or end_seconds - start_seconds < 0.5
    ):
        return []
    proper_records = []
    for record in _video_copywriting_long_form_verified_catalog_records(catalog_lines):
        child_start = float(record["start_seconds"])
        child_end = float(record["end_seconds"])
        if (
            child_start < start_seconds - 0.001
            or child_end > end_seconds + 0.001
            or (
                abs(child_start - start_seconds) <= 0.001
                and abs(child_end - end_seconds) <= 0.001
            )
        ):
            continue
        proper_records.append(record)
    if not proper_records:
        return []
    proper_event_ids = [str(record.get("event_id") or "") for record in proper_records]
    if len(set(proper_event_ids)) != len(proper_event_ids):
        return []
    proper_intervals = sorted(
        {
            (float(record["start_seconds"]), float(record["end_seconds"]))
            for record in proper_records
        }
    )
    verified_boundaries = []
    for left in proper_intervals:
        for right in proper_intervals:
            if abs(left[1] - right[0]) <= 0.001 and start_seconds < left[1] < end_seconds:
                verified_boundaries.append(round(left[1], 3))
    if not verified_boundaries:
        return []
    midpoint_target = (start_seconds + end_seconds) / 2.0
    midpoint = None
    for candidate in sorted(
        set(verified_boundaries),
        key=lambda value: (abs(value - midpoint_target), value),
    ):
        if any(
            float(record["start_seconds"]) < candidate - 0.001
            and float(record["end_seconds"]) > candidate + 0.001
            for record in proper_records
        ):
            continue
        left_records = [
            record
            for record in proper_records
            if float(record["end_seconds"]) <= candidate + 0.001
        ]
        right_records = [
            record
            for record in proper_records
            if float(record["start_seconds"]) >= candidate - 0.001
        ]
        if left_records and right_records and len(left_records) + len(right_records) == len(proper_records):
            midpoint = candidate
            break
    if midpoint is None:
        return []
    parent_scope = str(item.get("scope") or "").strip()
    original_weight = _clamped_float(item.get("weight", 1.0))
    ranges = ((start_seconds, midpoint), (midpoint, end_seconds))
    result = []
    for index, (child_start, child_end) in enumerate(ranges):
        child_event_id = _video_copywriting_long_form_time_slice_event_id(
            parent_event_id,
            child_start,
            child_end,
        )
        time_label = (
            f"[{_format_video_copywriting_long_form_timecode(child_start)}-"
            f"{_format_video_copywriting_long_form_timecode(child_end)}]"
        )
        child_records = [
            record
            for record in proper_records
            if float(record["start_seconds"]) >= child_start - 0.001
            and float(record["end_seconds"]) <= child_end + 0.001
        ]
        if not child_records:
            return []
        child_records.sort(
            key=lambda record: (
                float(record["start_seconds"]),
                float(record["end_seconds"]),
                str(record.get("event_id") or ""),
            )
        )
        boundary_line = (
            f"【已验证时间子范围】{time_label}；只使用父事件 {parent_event_id} 在该范围内的下列 canonical cue/beat，"
            "逐项按顺序覆盖，不得写入另一半时间范围。"
        )
        child_boundary_catalog = [boundary_line] + [
            str(record.get("line") or "").strip()
            for record in child_records
            if str(record.get("line") or "").strip()
        ]
        result.append(
            {
                **item,
                "index": index + 1,
                "scope": (
                    f"只覆盖父事件 {parent_event_id} 的真实时间子范围 {time_label}；"
                    "依据完整证据在自然动作或因果结束处收束，不得写入另一半时间范围。"
                    + ("\n原父范围约束：" + parent_scope if parent_scope else "")
                )[:3200],
                "bridge": (
                    str(item.get("bridge") or "").strip()
                    if index == 0
                    else "承接前一时间子范围最后一个已发生后果，继续同一父事件。"
                ),
                "weight": max(0.65, original_weight / 2.0),
                "start_event_id": child_event_id,
                "end_event_id": child_event_id,
                "boundary_mode": "verified_time_subrange",
                "parent_event_id": parent_event_id,
                "time_start_seconds": child_start,
                "time_end_seconds": child_end,
                "root_time_start_seconds": root_start_seconds,
                "root_time_end_seconds": root_end_seconds,
                "boundary_catalog": child_boundary_catalog,
                "verified_split_catalog": list(catalog_lines),
            }
        )
    return result


def is_video_copywriting_long_form_checkpoint_plan_valid(
    plan,
    *,
    known_event_ids=None,
    scoped_request=False,
) -> bool:
    """Validate normal canonical ranges plus deterministic time-slice descendants."""

    current_plan = list(plan or [])
    if not current_plan:
        return False
    known = [str(item or "").strip() for item in (known_event_ids or []) if str(item or "").strip()]
    if not known:
        if any(
            str(item.get("boundary_mode") or "").strip()
            for item in current_plan
            if isinstance(item, dict)
        ):
            return False
        return is_video_copywriting_long_form_plan_payload_valid(
            json.dumps({"segments": current_plan}, ensure_ascii=False),
            len(current_plan),
        )
    positions = {event_id: index for index, event_id in enumerate(known)}
    if len(positions) != len(known):
        return False
    normalized_ranges = []
    seen_scopes = set()
    for index, item in enumerate(current_plan, 1):
        if not isinstance(item, dict):
            return False
        try:
            item_index = int(item.get("index") or 0)
        except (TypeError, ValueError):
            return False
        if item_index != index:
            return False
        scope_key = re.sub(r"\s+", "", str(item.get("scope") or ""))
        if not scope_key or scope_key in seen_scopes:
            return False
        seen_scopes.add(scope_key)
        mode = str(item.get("boundary_mode") or "").strip()
        if mode == "verified_time_subrange":
            parent_event_id = str(item.get("parent_event_id") or "").strip()
            if parent_event_id not in positions:
                return False
            try:
                time_start = float(item.get("time_start_seconds"))
                time_end = float(item.get("time_end_seconds"))
                root_start = float(item.get("root_time_start_seconds"))
                root_end = float(item.get("root_time_end_seconds"))
            except (TypeError, ValueError):
                return False
            if not all(math.isfinite(value) for value in (time_start, time_end, root_start, root_end)):
                return False
            time_start_millis = int(round(time_start * 1000.0))
            time_end_millis = int(round(time_end * 1000.0))
            root_start_millis = int(round(root_start * 1000.0))
            root_end_millis = int(round(root_end * 1000.0))
            expected_event_id = _video_copywriting_long_form_time_slice_event_id(
                parent_event_id,
                time_start,
                time_end,
            )
            if (
                str(item.get("start_event_id") or "").strip() != expected_event_id
                or str(item.get("end_event_id") or "").strip() != expected_event_id
                or not (
                    root_start_millis
                    <= time_start_millis
                    < time_end_millis
                    <= root_end_millis
                )
                or root_start_millis >= root_end_millis
            ):
                return False
            child_catalog = item.get("boundary_catalog")
            child_records = _video_copywriting_long_form_verified_catalog_records(
                child_catalog if isinstance(child_catalog, list) else []
            )
            child_record_ids = [
                str(record.get("event_id") or "").strip()
                for record in child_records
                if str(record.get("event_id") or "").strip()
            ]
            if (
                not child_records
                or len(child_record_ids) != len(set(child_record_ids))
                or expected_event_id in child_record_ids
                or any(
                    int(round(float(record["start_seconds"]) * 1000.0)) < time_start_millis
                    or int(round(float(record["end_seconds"]) * 1000.0)) > time_end_millis
                    for record in child_records
                )
            ):
                return False
            normalized_ranges.append(
                {
                    "start_position": positions[parent_event_id],
                    "end_position": positions[parent_event_id],
                    "parent_event_id": parent_event_id,
                    "time_start_millis": time_start_millis,
                    "time_end_millis": time_end_millis,
                    "root_start_millis": root_start_millis,
                    "root_end_millis": root_end_millis,
                }
            )
            continue
        if mode:
            return False
        start_event_id = str(item.get("start_event_id") or "").strip()
        end_event_id = str(item.get("end_event_id") or "").strip()
        if start_event_id not in positions or end_event_id not in positions:
            return False
        start_position = positions[start_event_id]
        end_position = positions[end_event_id]
        if start_position > end_position:
            return False
        normalized_ranges.append(
            {
                "start_position": start_position,
                "end_position": end_position,
                "parent_event_id": "",
                "time_start_millis": None,
                "time_end_millis": None,
                "root_start_millis": None,
                "root_end_millis": None,
            }
        )

    for previous, current in zip(normalized_ranges, normalized_ranges[1:]):
        if current["start_position"] == previous["end_position"]:
            if not (
                previous["parent_event_id"]
                and previous["parent_event_id"] == current["parent_event_id"]
                and previous["root_start_millis"] == current["root_start_millis"]
                and previous["root_end_millis"] == current["root_end_millis"]
                and previous["time_end_millis"] == current["time_start_millis"]
            ):
                return False
        elif current["start_position"] != previous["end_position"] + 1:
            return False

    for index, current in enumerate(normalized_ranges):
        if not current["parent_event_id"]:
            continue
        previous = normalized_ranges[index - 1] if index > 0 else None
        following = normalized_ranges[index + 1] if index + 1 < len(normalized_ranges) else None
        same_as_previous = bool(
            previous
            and previous["parent_event_id"] == current["parent_event_id"]
            and previous["start_position"] == current["start_position"]
        )
        same_as_following = bool(
            following
            and following["parent_event_id"] == current["parent_event_id"]
            and following["start_position"] == current["start_position"]
        )
        if not same_as_previous and current["time_start_millis"] != current["root_start_millis"]:
            return False
        if not same_as_following and current["time_end_millis"] != current["root_end_millis"]:
            return False
    if not scoped_request and (
        normalized_ranges[0]["start_position"] != 0
        or normalized_ranges[-1]["end_position"] != len(known) - 1
    ):
        return False
    return True


def split_video_copywriting_long_form_scope_at_natural_boundary(plan_item) -> list[dict]:
    item = dict(plan_item or {})
    scope = str(item.get("scope") or "").strip()
    if not scope:
        return []
    parts = [line.strip() for line in scope.splitlines() if line.strip()]
    if len(parts) < 2:
        parts = [
            part.strip()
            for part in re.split(r"(?:(?<=。)|(?<=；)|\s+->\s+|\s+→\s+)", scope)
            if part.strip()
        ]
    if len(parts) < 2:
        return []
    midpoint = max(1, min(len(parts) - 1, int(math.ceil(len(parts) / 2))))
    groups = (parts[:midpoint], parts[midpoint:])
    original_weight = _clamped_float(item.get("weight", 1.0))
    return [
        {
            **item,
            "index": index + 1,
            "scope": "\n".join(group).strip(),
            "bridge": (
                str(item.get("bridge") or "").strip()
                if index == 0
                else "承接前一子区间最后一个已发生后果，直接推进本范围剩余事件。"
            ),
            "weight": max(0.65, original_weight / 2.0),
            "start_event_id": _video_copywriting_long_form_arc_event_id(group[0]),
            "end_event_id": _video_copywriting_long_form_arc_event_id(group[-1]),
        }
        for index, group in enumerate(groups)
        if group
    ]


def build_video_copywriting_long_form_boundary_catalog_sha256(boundary_catalog=None) -> str:
    normalized = [
        str(item or "").strip()
        for item in (boundary_catalog or [])
        if str(item or "").strip()
    ]
    encoded = json.dumps(
        normalized,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8", errors="ignore")
    return hashlib.sha256(encoded).hexdigest()


def build_video_copywriting_long_form_checkpoint_signature(
    *,
    user_text,
    target_info,
    evidence_text,
    model_candidates,
    base_messages=None,
    boundary_catalog=None,
    temperature=None,
    top_p=None,
    seed=None,
) -> str:
    prompt_bytes = json.dumps(
        list(base_messages or []),
        ensure_ascii=False,
        sort_keys=True,
        default=str,
    ).encode("utf-8", errors="ignore")
    payload = {
        "user_text": str(user_text or "").strip(),
        "target_info": target_info if isinstance(target_info, dict) else {},
        "evidence_sha256": hashlib.sha256(str(evidence_text or "").encode("utf-8", errors="ignore")).hexdigest(),
        "prompt_sha256": hashlib.sha256(prompt_bytes).hexdigest(),
        "boundary_catalog_sha256": build_video_copywriting_long_form_boundary_catalog_sha256(
            boundary_catalog
        ),
        "models": [str(item or "").strip() for item in (model_candidates or [])[:1]],
        "sampling": {
            "temperature": temperature,
            "top_p": top_p,
            "seed": seed,
        },
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def video_copywriting_long_form_expected_event_ids(plan_item, known_event_ids=None) -> list[str]:
    item = plan_item if isinstance(plan_item, dict) else {}
    embedded_catalog = item.get("boundary_catalog")
    if isinstance(embedded_catalog, list):
        embedded_ids = []
        for line in embedded_catalog:
            event_id = _video_copywriting_long_form_arc_event_id(line)
            if event_id and event_id not in embedded_ids:
                embedded_ids.append(event_id)
        if embedded_ids:
            return embedded_ids
    known = [str(value or "").strip() for value in (known_event_ids or []) if str(value or "").strip()]
    positions = {event_id: index for index, event_id in enumerate(known)}
    start_event_id = str(item.get("start_event_id") or "").strip()
    end_event_id = str(item.get("end_event_id") or "").strip()
    if start_event_id not in positions or end_event_id not in positions:
        return []
    start_position = positions[start_event_id]
    end_position = positions[end_event_id]
    if start_position > end_position:
        return []
    return known[start_position : end_position + 1]


def validate_video_copywriting_long_form_coverage_payload(
    raw_payload,
    segment_text,
    expected_event_ids,
    *,
    require_state_delta=True,
    max_state_delta_items=VIDEO_COPYWRITING_LONG_FORM_STATE_DELTA_MAX_ITEMS,
) -> tuple[bool, str, dict]:
    """Validate model-reviewed coverage against literal, ordered body offsets."""

    parsed = _extract_json_object(raw_payload)
    expected = [str(item or "").strip() for item in (expected_event_ids or []) if str(item or "").strip()]
    body = str(segment_text or "")
    if not parsed or parsed.get("ok") is not True:
        return False, str(parsed.get("reason") or "覆盖核验没有返回 ok=true。")[:300], {}
    if parsed.get("order_ok") is not True or parsed.get("continuity_ok") is not True:
        return False, "覆盖核验未确认事件顺序和跨段承接。", {}
    out_of_scope = parsed.get("out_of_scope_event_ids")
    if not isinstance(out_of_scope, list) or any(str(item or "").strip() for item in out_of_scope):
        return False, "覆盖核验发现正文写入当前范围外事件。", {}
    coverage = parsed.get("coverage")
    if not isinstance(coverage, list) or len(coverage) != len(expected):
        return False, "覆盖核验返回的事件数量与当前 canonical 子目录不一致。", {}
    normalized_coverage = []
    previous_end = 0
    for index, (record, expected_event_id) in enumerate(zip(coverage, expected)):
        if not isinstance(record, dict):
            return False, "覆盖核验记录格式无效。", {}
        event_id = str(record.get("event_id") or "").strip()
        quote = str(record.get("quote") or "")
        try:
            start_offset = int(record.get("start_offset"))
            end_offset = int(record.get("end_offset"))
        except (TypeError, ValueError):
            return False, f"事件 {expected_event_id} 的正文 offset 无效。", {}
        if event_id != expected_event_id:
            return False, "覆盖核验事件 ID 集合或顺序与 canonical 子目录不一致。", {}
        if not quote.strip() or len(quote) > 160 or len(re.sub(r"\s+", "", quote)) < 4:
            return False, f"事件 {event_id} 没有按顺序绑定正文中的真实原句和 offset。", {}
        claimed_offset_valid = bool(
            start_offset >= previous_end
            and end_offset == start_offset + len(quote)
            and end_offset <= len(body)
            and body[start_offset:end_offset] == quote
        )
        if not claimed_offset_valid:
            occurrences = []
            search_from = previous_end
            while True:
                found = body.find(quote, search_from)
                if found < 0:
                    break
                occurrences.append(found)
                search_from = found + 1
                if len(occurrences) > 1:
                    break
            if len(occurrences) != 1:
                return False, f"事件 {event_id} 的原句无法在正文中唯一定位到正确顺序。", {}
            start_offset = occurrences[0]
            end_offset = start_offset + len(quote)
        previous_end = end_offset
        normalized_coverage.append(
            {
                "event_id": event_id,
                "quote": quote,
                "start_offset": start_offset,
                "end_offset": end_offset,
            }
        )

    allowed_state_kinds = {
        "entity_name",
        "revealed_fact",
        "open_thread",
        "resolved_thread",
        "character_state",
        "last_consequence",
    }
    state_delta = parsed.get("state_delta")
    if not isinstance(state_delta, list) or (require_state_delta and not state_delta):
        return False, "覆盖核验没有返回可追溯的连续性状态增量。", {}
    try:
        state_delta_limit = max(
            1,
            int(max_state_delta_items or VIDEO_COPYWRITING_LONG_FORM_STATE_DELTA_MAX_ITEMS),
        )
    except (TypeError, ValueError):
        state_delta_limit = VIDEO_COPYWRITING_LONG_FORM_STATE_DELTA_MAX_ITEMS
    if len(state_delta) > state_delta_limit:
        return False, "覆盖核验返回的连续性状态过多，无法在不丢状态的前提下安全验收。", {}
    normalized_delta = []
    for record in state_delta:
        if not isinstance(record, dict):
            return False, "连续性状态记录格式无效。", {}
        kind = str(record.get("kind") or "").strip()
        event_id = str(record.get("event_id") or "").strip()
        key = re.sub(r"\s+", " ", str(record.get("key") or "")).strip()
        summary = re.sub(r"\s+", " ", str(record.get("summary") or "")).strip()
        quote = str(record.get("quote") or "")
        try:
            start_offset = int(record.get("start_offset"))
            end_offset = int(record.get("end_offset"))
        except (TypeError, ValueError):
            return False, "连续性状态的正文 offset 无效。", {}
        if (
            kind not in allowed_state_kinds
            or event_id not in expected
            or not key
            or not summary
            or not quote.strip()
            or len(key) > 80
            or len(summary) > 180
            or len(quote) > 160
        ):
            return False, "连续性状态没有绑定当前正文中的真实事件原句。", {}
        claimed_offset_valid = bool(
            start_offset >= 0
            and end_offset == start_offset + len(quote)
            and end_offset <= len(body)
            and body[start_offset:end_offset] == quote
        )
        if not claimed_offset_valid:
            occurrences = []
            search_from = 0
            while True:
                found = body.find(quote, search_from)
                if found < 0:
                    break
                occurrences.append(found)
                search_from = found + 1
                if len(occurrences) > 1:
                    break
            if len(occurrences) != 1:
                return False, "连续性状态原句无法在当前正文中唯一定位。", {}
            start_offset = occurrences[0]
            end_offset = start_offset + len(quote)
        normalized_delta.append(
            {
                "kind": kind,
                "event_id": event_id,
                "key": key,
                "summary": summary,
                "quote": quote,
                "start_offset": start_offset,
                "end_offset": end_offset,
            }
        )
    normalized = {
        "segment_sha256": hashlib.sha256(body.encode("utf-8", errors="ignore")).hexdigest(),
        "expected_event_ids": expected,
        "coverage": normalized_coverage,
        "state_delta": normalized_delta,
    }
    return True, "", normalized


def build_video_copywriting_long_form_segment_spans(segments) -> tuple[str, list[dict]]:
    pieces = []
    spans = []
    cursor = 0
    for index, raw_segment in enumerate(segments or []):
        segment = clean_video_copywriting_long_form_segment(raw_segment)
        if not segment:
            continue
        if pieces:
            cursor += 1
        start_offset = cursor
        cursor += len(segment)
        spans.append(
            {
                "segment_index": index + 1,
                "start_offset": start_offset,
                "end_offset": cursor,
            }
        )
        pieces.append(segment)
    return "\n".join(pieces), spans


def validate_video_copywriting_long_form_final_continuity_payload(
    raw_payload,
    final_text,
    segments,
    continuity_ledger,
) -> tuple[bool, str, dict]:
    """Validate the same-model whole-draft continuity audit with literal anchors."""

    parsed = _extract_json_object(raw_payload)
    body = str(final_text or "")
    merged, spans = build_video_copywriting_long_form_segment_spans(segments)
    normalized = {
        "first_problem_segment_index": _positive_int(
            parsed.get("first_problem_segment_index") if isinstance(parsed, dict) else 0
        ),
    }
    if not parsed:
        return False, "全稿连续性核验没有返回有效 JSON。", normalized
    if merged != body or len(spans) != len(list(segments or [])):
        return False, "全稿连续性核验所依据的片段边界与最终正文不一致。", normalized
    if (
        parsed.get("ok") is not True
        or parsed.get("continuity_ok") is not True
        or parsed.get("scope_result_complete") is not True
    ):
        return False, str(parsed.get("reason") or "全稿存在前后矛盾、断裂或所选范围结果未写完。")[:500], normalized
    if normalized["first_problem_segment_index"]:
        return False, "全稿核验同时返回通过和问题片段，结果自相矛盾。", normalized

    contradictions = parsed.get("contradictions")
    unresolved = parsed.get("unresolved_critical_threads")
    if not isinstance(contradictions, list) or contradictions:
        return False, "全稿核验发现人物、事实、时间线或因果矛盾。", normalized
    if not isinstance(unresolved, list) or unresolved:
        return False, "全稿核验发现本次所选范围内应解决却未解决的关键伏笔或因果。", normalized

    expected_state_keys = [
        (
            str(item.get("kind") or "").strip(),
            str(item.get("key") or "").strip(),
        )
        for item in continuity_ledger or []
        if isinstance(item, dict)
        and str(item.get("kind") or "").strip()
        and str(item.get("key") or "").strip()
    ]
    checked_state_keys = parsed.get("checked_state_keys")
    if not isinstance(checked_state_keys, list):
        return False, "全稿核验没有逐项确认连续性台账。", normalized
    actual_state_keys = []
    for item in checked_state_keys:
        if not isinstance(item, dict):
            return False, "全稿核验的连续性台账键格式无效。", normalized
        actual_state_keys.append(
            (
                str(item.get("kind") or "").strip(),
                str(item.get("key") or "").strip(),
            )
        )
    if (
        len(actual_state_keys) != len(expected_state_keys)
        or len(set(actual_state_keys)) != len(actual_state_keys)
        or set(actual_state_keys) != set(expected_state_keys)
    ):
        return False, "全稿核验没有完整检查全部人物、事实、伏笔和状态键。", normalized

    def locate_quote(record, prefix, span):
        quote = str(record.get(prefix + "_quote") or "")
        if not quote.strip() or len(quote) > 600 or len(re.sub(r"\s+", "", quote)) < 4:
            return None
        try:
            start_offset = int(record.get(prefix + "_start_offset"))
            end_offset = int(record.get(prefix + "_end_offset"))
        except (TypeError, ValueError):
            start_offset = -1
            end_offset = -1
        span_start = int(span.get("start_offset") or 0)
        span_end = int(span.get("end_offset") or 0)
        claimed_valid = bool(
            span_start <= start_offset < end_offset <= span_end
            and end_offset == start_offset + len(quote)
            and body[start_offset:end_offset] == quote
        )
        if claimed_valid:
            return quote, start_offset, end_offset
        occurrences = []
        search_from = span_start
        while True:
            found = body.find(quote, search_from, span_end)
            if found < 0:
                break
            occurrences.append(found)
            search_from = found + 1
            if len(occurrences) > 1:
                break
        if len(occurrences) != 1:
            return None
        return quote, occurrences[0], occurrences[0] + len(quote)

    boundary_checks = parsed.get("boundary_checks")
    expected_boundary_count = max(0, len(spans) - 1)
    if not isinstance(boundary_checks, list) or len(boundary_checks) != expected_boundary_count:
        return False, "全稿核验没有逐一检查所有片段接缝。", normalized
    normalized_boundaries = []
    for boundary_index, record in enumerate(boundary_checks):
        if not isinstance(record, dict):
            return False, "全稿接缝核验格式无效。", normalized
        left_index = boundary_index + 1
        right_index = boundary_index + 2
        try:
            claimed_left = int(record.get("left_segment_index"))
            claimed_right = int(record.get("right_segment_index"))
        except (TypeError, ValueError):
            return False, "全稿接缝核验的片段编号无效。", normalized
        link_summary = re.sub(r"\s+", " ", str(record.get("link_summary") or "")).strip()
        if (
            claimed_left != left_index
            or claimed_right != right_index
            or record.get("continuity_ok") is not True
            or len(link_summary) < 4
            or len(link_summary) > 300
        ):
            return False, f"全稿第 {left_index}/{right_index} 段接缝没有确认自然因果承接。", normalized
        left_anchor = locate_quote(record, "left", spans[boundary_index])
        right_anchor = locate_quote(record, "right", spans[boundary_index + 1])
        if left_anchor is None or right_anchor is None or left_anchor[2] > right_anchor[1]:
            return False, f"全稿第 {left_index}/{right_index} 段接缝没有绑定两侧真实原句。", normalized
        normalized_boundaries.append(
            {
                "left_segment_index": left_index,
                "right_segment_index": right_index,
                "left_quote": left_anchor[0],
                "left_start_offset": left_anchor[1],
                "left_end_offset": left_anchor[2],
                "right_quote": right_anchor[0],
                "right_start_offset": right_anchor[1],
                "right_end_offset": right_anchor[2],
                "link_summary": link_summary,
            }
        )

    if not spans:
        return False, "全稿连续性核验没有可检查的正文片段。", normalized
    outcome_anchor = locate_quote(parsed, "outcome", spans[-1])
    if outcome_anchor is None:
        return False, "全稿核验没有把本次所选范围的真实结果绑定到末段原句。", normalized
    normalized.update(
        {
            "final_sha256": hashlib.sha256(body.encode("utf-8", errors="ignore")).hexdigest(),
            "checked_state_keys": [
                {"kind": kind, "key": key}
                for kind, key in expected_state_keys
            ],
            "boundary_checks": normalized_boundaries,
            "outcome_quote": outcome_anchor[0],
            "outcome_start_offset": outcome_anchor[1],
            "outcome_end_offset": outcome_anchor[2],
        }
    )
    return True, "", normalized


def apply_video_copywriting_long_form_continuity_delta(ledger, state_delta) -> list[dict]:
    current = [dict(item) for item in (ledger or []) if isinstance(item, dict)]
    for raw_item in state_delta or []:
        item = dict(raw_item) if isinstance(raw_item, dict) else {}
        kind = str(item.get("kind") or "").strip()
        key = str(item.get("key") or "").strip()
        if not kind or not key:
            continue
        if kind == "resolved_thread":
            current = [
                existing
                for existing in current
                if not (
                    str(existing.get("kind") or "") == "open_thread"
                    and str(existing.get("key") or "") == key
                )
            ]
        current = [
            existing
            for existing in current
            if not (
                str(existing.get("kind") or "") == kind
                and str(existing.get("key") or "") == key
            )
        ]
        current.append(item)
    serialized = json.dumps(
        current,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    if len(serialized) > VIDEO_COPYWRITING_LONG_FORM_CONTINUITY_LEDGER_MAX_CHARS:
        raise RuntimeError(
            "超长正文连续性状态已超过安全上下文预算；为避免静默丢失人物、伏笔或未决因果，"
            "已停止交付，请先把素材按真实事件范围拆成更小任务。"
        )
    return current


class VideoCopywritingLongFormDeliveryMixin:
    def resolve_video_copywriting_long_form_checkpoint_path(self, signature):
        context = getattr(self, "video_copywriting_active_chat_context", {})
        context = context if isinstance(context, dict) else {}
        explicit = str(context.get("long_form_checkpoint_path") or "").strip()
        if explicit:
            return Path(explicit).expanduser()
        evidence_path = str(context.get("project_evidence_path") or "").strip()
        if evidence_path:
            try:
                source = Path(evidence_path).expanduser().resolve()
            except (OSError, RuntimeError, ValueError):
                return None
            base_dir = source if source.is_dir() else source.parent
            if not base_dir.exists() or not base_dir.is_dir():
                return None
        else:
            checkpoint_root = str(context.get("long_form_checkpoint_root") or "").strip()
            if not checkpoint_root:
                return None
            try:
                base_dir = Path(checkpoint_root).expanduser().resolve()
            except (OSError, RuntimeError, ValueError):
                return None
            if base_dir.exists() and not base_dir.is_dir():
                return None
            return base_dir / f"long_form_{str(signature or '')[:20]}.json"
        return base_dir / ".shuying_checkpoints" / f"long_form_{str(signature or '')[:20]}.json"

    def load_video_copywriting_long_form_checkpoint(self, signature):
        context = getattr(self, "video_copywriting_active_chat_context", {})
        context = context if isinstance(context, dict) else {}
        memory_value = context.get("long_form_delivery_checkpoint")
        if (
            isinstance(memory_value, dict)
            and memory_value.get("signature") == signature
            and int(memory_value.get("version") or 0) == VIDEO_COPYWRITING_LONG_FORM_CHECKPOINT_VERSION
        ):
            return dict(memory_value)
        path = self.resolve_video_copywriting_long_form_checkpoint_path(signature)
        if path is None or not path.is_file():
            return {}
        try:
            if path.stat().st_size > 4 * 1024 * 1024:
                return {}
            parsed = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, TypeError, ValueError, json.JSONDecodeError):
            return {}
        if not isinstance(parsed, dict) or parsed.get("signature") != signature:
            return {}
        if int(parsed.get("version") or 0) != VIDEO_COPYWRITING_LONG_FORM_CHECKPOINT_VERSION:
            return {}
        context["long_form_delivery_checkpoint"] = dict(parsed)
        self.video_copywriting_active_chat_context = context
        return dict(parsed)

    def save_video_copywriting_long_form_checkpoint(self, signature, payload):
        checkpoint = {
            "version": VIDEO_COPYWRITING_LONG_FORM_CHECKPOINT_VERSION,
            "signature": str(signature or ""),
            "updated_at": time.time(),
            **dict(payload or {}),
        }
        context = getattr(self, "video_copywriting_active_chat_context", {})
        context = context if isinstance(context, dict) else {}
        callback = context.get("long_form_checkpoint_callback")
        publisher = getattr(self, "publish_video_copywriting_long_form_checkpoint", None)
        path = self.resolve_video_copywriting_long_form_checkpoint_path(signature)
        if path is None and (callable(callback) or callable(publisher)):
            if hasattr(self, "append_backend_log"):
                self.append_backend_log(
                    "超长正文需要发布断点进度，但当前没有可用的项目检查点路径；已停止继续生成。",
                    level="ERROR",
                )
            raise RuntimeError(
                "超长正文没有可用的持久化检查点路径；已停止继续生成，避免发布无法恢复的虚假进度。"
            )
        if path is not None:
            temp_path = path.with_name(f"{path.name}.{os.getpid()}.tmp")
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                with temp_path.open("w", encoding="utf-8") as checkpoint_file:
                    checkpoint_file.write(json.dumps(checkpoint, ensure_ascii=False, sort_keys=True))
                    checkpoint_file.flush()
                    os.fsync(checkpoint_file.fileno())
                os.replace(temp_path, path)
            except OSError as error:
                try:
                    if temp_path.is_file():
                        temp_path.unlink()
                except OSError:
                    pass
                if hasattr(self, "append_backend_log"):
                    self.append_backend_log(
                        "超长正文检查点原子写入失败，已停止继续生成且不会发布虚假进度："
                        + str(error)[:180],
                        level="ERROR",
                    )
                raise RuntimeError(
                    "超长正文检查点无法可靠写入磁盘；已停止继续生成，避免已完成片段在异常后丢失。"
                ) from error

        # Only expose progress after the complete plan and accepted text are
        # durable.  Otherwise the bridge could advertise resumable progress
        # that does not exist on disk.
        context["long_form_delivery_checkpoint"] = checkpoint
        self.video_copywriting_active_chat_context = context
        if callable(callback):
            try:
                callback(dict(checkpoint))
            except Exception:
                pass
        if callable(publisher):
            try:
                publisher(dict(checkpoint))
            except Exception:
                pass
        return True

    def clear_video_copywriting_long_form_checkpoint(self, signature):
        context = getattr(self, "video_copywriting_active_chat_context", {})
        context = context if isinstance(context, dict) else {}
        current = context.get("long_form_delivery_checkpoint")
        if isinstance(current, dict) and current.get("signature") == signature:
            context.pop("long_form_delivery_checkpoint", None)
        if str(context.get("long_form_pending_publish_signature") or "") == str(signature or ""):
            context.pop("long_form_pending_publish_signature", None)
        self.video_copywriting_active_chat_context = context
        if str(getattr(self, "video_copywriting_long_form_pending_publish_signature", "") or "") == str(
            signature or ""
        ):
            self.video_copywriting_long_form_pending_publish_signature = ""
        callback = context.get("long_form_checkpoint_callback")
        if callable(callback):
            try:
                callback({})
            except Exception:
                pass
        publisher = getattr(self, "publish_video_copywriting_long_form_checkpoint", None)
        if callable(publisher):
            try:
                publisher(None)
            except Exception:
                pass
        path = self.resolve_video_copywriting_long_form_checkpoint_path(signature)
        if path is not None and path.is_file():
            try:
                path.unlink()
            except OSError:
                pass

    def should_use_video_copywriting_segmented_long_delivery(
        self,
        target_info,
        *,
        display_allowance=0.0,
        required_max_tokens=0,
        model="",
        provider=None,
    ) -> bool:
        segment_count = resolve_video_copywriting_long_form_segment_count(
            target_info,
            display_allowance=display_allowance,
            required_max_tokens=required_max_tokens,
            model=model,
            provider=provider,
        )
        current_target = target_info if isinstance(target_info, dict) else {}
        explicit_value = current_target.get("explicit")
        explicit = explicit_value is True or str(explicit_value or "").strip().lower() in {
            "1",
            "true",
            "yes",
        }
        # A customer-specified length is one complete model request.  This
        # selector must not route it into the multi-segment delivery pipeline:
        # that pipeline asks the model for separate partial drafts and merges
        # them locally, which is not the requested generation mode.
        return not explicit and segment_count > 1

    def build_video_copywriting_long_form_plan_messages(
        self,
        base_messages,
        *,
        user_text,
        target_info,
        fallback_plan,
        boundary_catalog=None,
    ):
        source_material = "\n\n".join(
            str(message.get("content") or "")
            for message in (base_messages or [])
            if isinstance(message, dict) and str(message.get("role") or "") != "system"
        ).strip()
        budget_lines = [
            (
                f"{item['index']}. 单次安全容量约 {item['max']} 个有效字；实际正文份额由本区间剧情密度决定；"
                f"候选边界 {item.get('start_event_id') or '待规划'} -> {item.get('end_event_id') or '待规划'}"
            )
            for item in fallback_plan
        ]
        boundary_block = _compact_video_copywriting_long_form_boundary_catalog(
            boundary_catalog,
            max_chars=70000,
        )
        return [
            {
                "role": "system",
                "content": (
                    "你是述影超长电影解说的内部总编，只规划一篇连续成稿的叙事边界，不写正文。"
                    "必须以完整识别证据和用户本次要求为事实与范围边界；不得新增人物、剧情、对白、结局或资料外事实。"
                    "只返回严格 JSON：{\"segments\":[{\"index\":1,\"start_event_id\":\"证据中的起始事件ID\","
                    "\"end_event_id\":\"证据中的结束事件ID\",\"scope\":\"连续剧情起止与关键因果\","
                    "\"bridge\":\"与前一段的自然承接方式\",\"weight\":1.0}]}。"
                    "weight 取 0.65-1.45，表示该连续区间相对正文份额：高信息冲突、转折和结局可更高，低信息过场更低。"
                    "不要 Markdown，不要解释。"
                ),
            },
            {
                "role": "user",
                "content": (
                    "【用户本次要求】\n"
                    + str(user_text or "").strip()
                    + "\n\n【全局字数合同】\n"
                    + json.dumps(target_info or {}, ensure_ascii=False, sort_keys=True)
                    + "\n\n【分段单次安全容量】\n"
                    + "\n".join(budget_lines)
                    + ("\n\n【可验证自然事件 ID 与时间顺序】\n" + boundary_block if boundary_block else "")
                    + "\n\n【写作任务和完整证据】\n"
                    + source_material
                    + "\n\n请把用户实际选择的主线、支线、人物线、关系线、组合线、专题或分集范围，"
                    "按真实时间线拆成上述数量的连续区间。不得把用户没选择的故事线混入规划。"
                    "每个剧情节点只能归入一个区间；有事件 ID 时，start_event_id/end_event_id 必须逐字使用证据中的真实 ID，且全表时间单调、不交叉。"
                    "后一段 start_event_id 必须是前一段 end_event_id 在目录中的紧邻下一项，不能跳过中间事件；"
                    "若用户选择整片主线，第一段和最后一段还必须分别从目录首项覆盖到目录末项。"
                    "scope 同时写入已有的时间范围、事件编号或可核对动作作为边界。"
                    "最后一区间必须包含用户所选范围内的真实结果；只有用户选择整片时才覆盖影片最终结局。"
                ),
            },
        ]

    def build_video_copywriting_long_form_coverage_verification_messages(
        self,
        base_messages,
        *,
        segment_text,
        expected_event_ids,
        boundary_catalog,
        continuity_ledger=None,
        previous_tail="",
        allowed_event_ids=None,
        collect_state_delta=True,
    ):
        messages = [dict(message) for message in (base_messages or []) if isinstance(message, dict)]
        verifier_system = (
            "你是述影超长文案的内部只读剧情覆盖核验器，不改写正文。"
            "必须依据完整识别证据和当前 canonical 事件子目录，判断候选正文是否按目录顺序覆盖全部且仅覆盖当前范围。"
            "只返回严格 JSON，不输出 Markdown 或解释。"
        )
        if messages and str(messages[0].get("role") or "") == "system":
            messages[0]["content"] = str(messages[0].get("content") or "").rstrip() + "\n\n" + verifier_system
        else:
            messages.insert(0, {"role": "system", "content": verifier_system})
        compact_ledger = []
        for item in continuity_ledger or []:
            if not isinstance(item, dict):
                continue
            compact_ledger.append(
                {
                    "kind": str(item.get("kind") or ""),
                    "event_id": str(item.get("event_id") or ""),
                    "key": str(item.get("key") or "")[:120],
                    "summary": str(item.get("summary") or "")[:300],
                    "source_quote": str(item.get("quote") or "")[:220],
                }
            )
        allowed_ids = [
            str(item or "").strip()
            for item in (allowed_event_ids or expected_event_ids or [])
            if str(item or "").strip()
        ]
        state_delta_rule = (
            "state_delta 必须返回由本批事件引入、推进或解决的全部后文状态，通常 1-8 条、最多 12 条；"
            "不得重复其他核验批次的状态，也不得省略本批未解决线索。key 最多 80 字、summary 最多 180 字、quote 最多 160 字。"
            if collect_state_delta
            else "本批只补做事件覆盖核验，state_delta 必须返回空数组；当前片段的连续性状态已由同模型在第一批完整采集。"
        )
        instruction = (
            "【本批必须核验且顺序固定的事件 ID】\n"
            + json.dumps(list(expected_event_ids or []), ensure_ascii=False)
            + "\n\n【当前片段允许出现的全部事件 ID】\n"
            + json.dumps(allowed_ids, ensure_ascii=False)
            + "\n\n【当前事件事实子目录】\n"
            + _compact_video_copywriting_long_form_boundary_catalog(
                boundary_catalog,
                max_chars=70000,
            )
            + "\n\n【此前已验收的滚动连续性状态】\n"
            + json.dumps(compact_ledger, ensure_ascii=False, separators=(",", ":"))
            + "\n\n【上一片段真实尾部】\n"
            + str(previous_tail or "")[-2600:]
            + "\n\n【待核验候选正文】\n"
            + str(segment_text or "")
            + "\n\n只返回以下结构："
            '{"ok":true,"order_ok":true,"continuity_ok":true,"out_of_scope_event_ids":[],'
            '"coverage":[{"event_id":"...","quote":"候选正文中的连续原句","start_offset":0,"end_offset":8}],'
            '"state_delta":[{"kind":"entity_name|revealed_fact|open_thread|resolved_thread|character_state|last_consequence",'
            '"event_id":"...","key":"稳定状态键","summary":"简短状态",'
            '"quote":"候选正文中的连续原句","start_offset":0,"end_offset":8}],"reason":""}。'
            "coverage 必须与本批要求的事件 ID 数量完全相同、逐项同序、无遗漏无新增；每项 quote 必须是候选正文真实连续子串，"
            "start_offset/end_offset 按 Python Unicode 字符索引且 end 不含尾字符，各 coverage 区间必须单调且不重叠。"
            "out_of_scope_event_ids 只报告不在‘当前片段允许出现的全部事件 ID’中的事件；允许列表里属于其他核验批次的事件不是越界。"
            + state_delta_rule
            + "所有非空 state_delta 同样必须绑定当前正文中的真实 quote 和 offset。"
            "若正文离题、乱序、漏事件、抢写后文、与上一段矛盾、本批重要状态超过 12 条或无法提供真实引用，ok=false。"
        )
        messages.append({"role": "user", "content": instruction})
        return messages

    def build_video_copywriting_long_form_final_continuity_batch_messages(
        self,
        base_messages,
        *,
        batch_kind,
        batch_payload,
        scoped_request=False,
    ):
        messages = [dict(message) for message in (base_messages or []) if isinstance(message, dict)]
        verifier_system = (
            "你是述影超长文案的同模型最终只读连续性核验器，不生成、不润色、不改写正文。"
            "本次只处理全稿验收中的一个有界批次；必须结合完整识别证据核对输入，且只返回严格 JSON。"
        )
        if messages and str(messages[0].get("role") or "") == "system":
            messages[0]["content"] = str(messages[0].get("content") or "").rstrip() + "\n\n" + verifier_system
        else:
            messages.insert(0, {"role": "system", "content": verifier_system})
        payload_text = json.dumps(batch_payload or {}, ensure_ascii=False, separators=(",", ":"))
        if batch_kind == "boundary":
            instruction = (
                "【最终连续性验收批次：相邻片段接缝】\n"
                "输入只含一对相邻完整片段、它们在整稿中的全局 offset 和进入右段前的已验收状态。"
                "核对人物称谓、已揭示事实、人物状态、动作后果、时间顺序、伏笔和因果是否自然承接；"
                "右段不得复述左段、跳过直接后果、无证据改状态或抢写后续范围。\n"
                "【批次输入 JSON】\n"
                + payload_text
                + "\n只返回："
                '{"ok":true,"continuity_ok":true,"first_problem_segment_index":0,'
                '"contradictions":[],"unresolved_critical_threads":[],"boundary_checks":['
                '{"left_segment_index":1,"right_segment_index":2,"continuity_ok":true,'
                '"left_quote":"左段真实原句","left_start_offset":0,"left_end_offset":8,'
                '"right_quote":"右段真实原句","right_start_offset":9,"right_end_offset":17,'
                '"link_summary":"真实动作、因果或状态承接"}],"reason":""}。'
                "quote 必须是对应片段里的连续原句，offset 必须使用输入给出的整稿全局 offset。"
                "unresolved_critical_threads 只报告按当前接缝时点本应已经解决却无故消失或自相矛盾的线索；"
                "证据表明仍会在后文继续推进的合法 open_thread 不得报错。"
                "失败时 ok=false，并把最早需要重写的右段编号写入 first_problem_segment_index。"
            )
        elif batch_kind == "state":
            instruction = (
                "【最终连续性验收批次：状态历史复核】\n"
                "输入含此前复核后的滚动状态和本批按正文顺序排列的已验收状态记录；每条带来源片段、真实 quote 和上下文。"
                "逐条复核称谓是否漂移、已揭示事实是否反悔、人物状态是否无因跳变、open/resolved thread 是否有真实因果，"
                "并与完整识别证据一致。不得省略、合并或自行新增状态键。\n"
                "【批次输入 JSON】\n"
                + payload_text
                + "\n只返回："
                '{"ok":true,"continuity_ok":true,"first_problem_segment_index":0,'
                '"contradictions":[],"unresolved_critical_threads":[],'
                '"checked_state_keys":[{"kind":"...","key":"..."}],"reason":""}。'
                "checked_state_keys 必须不重不漏地覆盖 input.required_state_keys。"
                "unresolved_critical_threads 只报告在本批时间点已到解决节点却仍断裂的线索；"
                "合法延续到后续片段的 open_thread 不得在中间批次判失败。"
                "失败时写出最早需要重写的来源片段编号。"
            )
        elif batch_kind == "outcome":
            scope_rule = (
                "本轮是明确支线/人物线/关系线/专题/分集范围，只验该所选范围的直接结果，不强求整片最终结局。"
                if scoped_request
                else "本轮是整片主线，必须依据完整证据验到影片真实最终结果。"
            )
            instruction = (
                "【最终连续性验收批次：范围结果与收束】\n"
                + scope_rule
                + "输入含最后片段、最后计划范围、整稿全局 offset 和最终连续性状态。"
                "核对范围内关键因果是否写完、应解决的关键伏笔是否解决、结尾是否从人物选择和直接后果长出，"
                "不得用空泛升华替代真实结果，也不得扩入用户未选范围。\n"
                "【批次输入 JSON】\n"
                + payload_text
                + "\n只返回："
                '{"ok":true,"continuity_ok":true,"scope_result_complete":true,'
                '"first_problem_segment_index":0,"contradictions":[],"unresolved_critical_threads":[],'
                '"outcome_quote":"最后片段中的范围结果原句","outcome_start_offset":0,'
                '"outcome_end_offset":8,"reason":""}。'
                "outcome quote 必须位于输入最后片段并使用整稿全局 offset；失败时写最后一个需要重写的片段编号。"
            )
        else:
            raise ValueError("未知的全稿连续性核验批次。")
        messages.append({"role": "user", "content": instruction})
        return messages

    def verify_video_copywriting_long_form_final_continuity(
        self,
        ai,
        base_messages,
        model_candidates,
        task_id,
        *,
        final_text,
        accepted_segments,
        accepted_verifications,
        plan,
        continuity_ledger,
        request_timeout,
        seed=None,
        scoped_request=False,
    ):
        merged, spans = build_video_copywriting_long_form_segment_spans(accepted_segments)
        if merged != str(final_text or "") or len(spans) != len(accepted_segments):
            return False, "全稿片段边界与最终正文不一致。", {}

        def compact_ledger(ledger):
            return [
                {
                    "kind": str(item.get("kind") or ""),
                    "event_id": str(item.get("event_id") or ""),
                    "key": str(item.get("key") or "")[:80],
                    "summary": str(item.get("summary") or "")[:180],
                    "source_quote": str(item.get("quote") or "")[:160],
                }
                for item in ledger or []
                if isinstance(item, dict)
            ]

        def batch_output_shape(kind, payload):
            current = payload if isinstance(payload, dict) else {}
            common = {
                "ok": True,
                "continuity_ok": True,
                "first_problem_segment_index": 0,
                "contradictions": [],
                "unresolved_critical_threads": [],
                "reason": "",
            }
            if kind == "boundary":
                common["boundary_checks"] = [
                    {
                        "left_segment_index": current.get("left_segment_index"),
                        "right_segment_index": current.get("right_segment_index"),
                        "continuity_ok": True,
                        "left_quote": "",
                        "left_start_offset": 0,
                        "left_end_offset": 0,
                        "right_quote": "",
                        "right_start_offset": 0,
                        "right_end_offset": 0,
                        "link_summary": "",
                    }
                ]
            elif kind == "state":
                common["checked_state_keys"] = list(current.get("required_state_keys") or [])
            elif kind == "outcome":
                common.update(
                    {
                        "scope_result_complete": True,
                        "outcome_quote": "",
                        "outcome_start_offset": 0,
                        "outcome_end_offset": 0,
                    }
                )
            return common

        def call_batch(kind, payload):
            messages = self.build_video_copywriting_long_form_final_continuity_batch_messages(
                base_messages,
                batch_kind=kind,
                batch_payload=payload,
                scoped_request=scoped_request,
            )
            request_budget = plan_video_copywriting_output_budget(
                messages,
                model=str((model_candidates or [""])[0] or ""),
                task_kind="video_recognition_script_segment_verification",
                output_shape=batch_output_shape(kind, payload),
                source="video_copywriting_long_form_final_continuity",
            )
            raw, _model = self.call_video_copywriting_chat_with_candidates(
                ai,
                messages,
                list(model_candidates or [])[:1],
                task_id,
                stage_label=f"超长正文全稿连续性核验·{kind}",
                temperature=0.0,
                top_p=1.0,
                seed=seed,
                max_tokens=request_budget.max_tokens,
                # This is a model request whose JSON shape is calculated above.
                # Let the shared transport derive its wait from that shape and
                # the actual prompt instead of imposing the old 180–600s cap.
                request_timeout=None,
                retries=0,
                retry_delays=(),
                task_kind="video_recognition_script_segment_verification",
                output_shape=batch_output_shape(kind, payload),
            )
            parsed = _extract_json_object(raw)
            if not parsed:
                raise RuntimeError("全稿连续性核验批次没有返回有效 JSON。")
            return parsed

        ledgers_after_segment = []
        rebuilt_ledger = []
        for verification in accepted_verifications:
            rebuilt_ledger = apply_video_copywriting_long_form_continuity_delta(
                rebuilt_ledger,
                verification.get("state_delta"),
            )
            ledgers_after_segment.append([dict(item) for item in rebuilt_ledger])
        expected_ledger_sha = hashlib.sha256(
            json.dumps(continuity_ledger, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
                "utf-8", errors="ignore"
            )
        ).hexdigest()
        rebuilt_ledger_sha = hashlib.sha256(
            json.dumps(rebuilt_ledger, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
                "utf-8", errors="ignore"
            )
        ).hexdigest()
        if rebuilt_ledger_sha != expected_ledger_sha:
            return False, "全稿连续性台账无法从已验收片段确定性重建。", {}

        aggregate_boundaries = []
        try:
            for boundary_index in range(max(0, len(accepted_segments) - 1)):
                left_span = spans[boundary_index]
                right_span = spans[boundary_index + 1]
                payload = {
                    "left_segment_index": boundary_index + 1,
                    "right_segment_index": boundary_index + 2,
                    "left_global_span": left_span,
                    "right_global_span": right_span,
                    "left_segment": clean_video_copywriting_long_form_segment(
                        accepted_segments[boundary_index]
                    ),
                    "right_segment": clean_video_copywriting_long_form_segment(
                        accepted_segments[boundary_index + 1]
                    ),
                    "state_before_right_segment": compact_ledger(
                        ledgers_after_segment[boundary_index]
                    ),
                }
                parsed = call_batch("boundary", payload)
                problem_index = _positive_int(parsed.get("first_problem_segment_index"))
                if (
                    parsed.get("ok") is not True
                    or parsed.get("continuity_ok") is not True
                    or parsed.get("contradictions") != []
                    or parsed.get("unresolved_critical_threads") != []
                ):
                    return (
                        False,
                        str(parsed.get("reason") or "相邻片段接缝不连续。")[:500],
                        {"first_problem_segment_index": problem_index or boundary_index + 2},
                    )
                checks = parsed.get("boundary_checks")
                if not isinstance(checks, list) or len(checks) != 1:
                    return False, "相邻片段接缝核验没有返回唯一检查记录。", {}
                aggregate_boundaries.extend(checks)

            state_records = []
            for segment_index, (segment, verification, span) in enumerate(
                zip(accepted_segments, accepted_verifications, spans),
                1,
            ):
                segment_text = clean_video_copywriting_long_form_segment(segment)
                for item in verification.get("state_delta") or []:
                    if not isinstance(item, dict):
                        continue
                    local_start = int(item.get("start_offset") or 0)
                    local_end = int(item.get("end_offset") or 0)
                    context_start = max(0, local_start - 220)
                    context_end = min(len(segment_text), local_end + 220)
                    state_records.append(
                        {
                            "segment_index": segment_index,
                            "kind": str(item.get("kind") or ""),
                            "event_id": str(item.get("event_id") or ""),
                            "key": str(item.get("key") or ""),
                            "summary": str(item.get("summary") or ""),
                            "quote": str(item.get("quote") or ""),
                            "start_offset": local_start,
                            "end_offset": local_end,
                            "quote_global_start_offset": int(span["start_offset"]) + local_start,
                            "quote_global_end_offset": int(span["start_offset"]) + local_end,
                            "context_global_start_offset": int(span["start_offset"]) + context_start,
                            "context": segment_text[context_start:context_end],
                        }
                    )
            audited_ledger = []
            audit_key_records = []
            seen_audit_keys = set()
            for batch_start in range(0, len(state_records), 12):
                records = state_records[batch_start : batch_start + 12]
                required_keys = []
                seen_batch_keys = set()
                for record in records:
                    pair = (record["kind"], record["key"])
                    if pair not in seen_batch_keys:
                        seen_batch_keys.add(pair)
                        required_keys.append({"kind": pair[0], "key": pair[1]})
                    if pair not in seen_audit_keys:
                        seen_audit_keys.add(pair)
                        audit_key_records.append({"kind": pair[0], "key": pair[1]})
                parsed = call_batch(
                    "state",
                    {
                        "prior_audited_state": compact_ledger(audited_ledger),
                        "state_records": records,
                        "required_state_keys": required_keys,
                    },
                )
                problem_index = _positive_int(parsed.get("first_problem_segment_index"))
                if (
                    parsed.get("ok") is not True
                    or parsed.get("continuity_ok") is not True
                    or parsed.get("contradictions") != []
                    or parsed.get("unresolved_critical_threads") != []
                ):
                    default_problem = min(
                        (int(item.get("segment_index") or 1) for item in records),
                        default=1,
                    )
                    return (
                        False,
                        str(parsed.get("reason") or "全稿状态历史出现矛盾。")[:500],
                        {"first_problem_segment_index": problem_index or default_problem},
                    )
                checked = parsed.get("checked_state_keys")
                checked_pairs = [
                    (str(item.get("kind") or ""), str(item.get("key") or ""))
                    for item in checked or []
                    if isinstance(item, dict)
                ]
                required_pairs = [(item["kind"], item["key"]) for item in required_keys]
                if (
                    not isinstance(checked, list)
                    or len(checked_pairs) != len(required_pairs)
                    or len(set(checked_pairs)) != len(checked_pairs)
                    or set(checked_pairs) != set(required_pairs)
                ):
                    return False, "全稿状态历史核验没有完整检查当前批次状态键。", {}
                canonical_batch_delta = [
                    {
                        "kind": record["kind"],
                        "event_id": record["event_id"],
                        "key": record["key"],
                        "summary": record["summary"],
                        "quote": record["quote"],
                        "start_offset": record["start_offset"],
                        "end_offset": record["end_offset"],
                    }
                    for record in records
                ]
                audited_ledger = apply_video_copywriting_long_form_continuity_delta(
                    audited_ledger,
                    canonical_batch_delta,
                )
            audited_ledger_sha = hashlib.sha256(
                json.dumps(audited_ledger, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
                    "utf-8", errors="ignore"
                )
            ).hexdigest()
            if audited_ledger_sha != expected_ledger_sha:
                return False, "全稿状态历史分批复核后的台账并集不完整。", {}

            last_span = spans[-1]
            outcome_payload = {
                "last_segment_index": len(accepted_segments),
                "last_global_span": last_span,
                "last_segment": clean_video_copywriting_long_form_segment(accepted_segments[-1]),
                "last_plan_scope": {
                    "start_event_id": str(plan[-1].get("start_event_id") or ""),
                    "end_event_id": str(plan[-1].get("end_event_id") or ""),
                    "scope": str(plan[-1].get("scope") or "")[:1200],
                },
                "final_continuity_state": compact_ledger(continuity_ledger),
            }
            outcome = call_batch("outcome", outcome_payload)
            outcome_problem = _positive_int(outcome.get("first_problem_segment_index"))
            if (
                outcome.get("ok") is not True
                or outcome.get("continuity_ok") is not True
                or outcome.get("scope_result_complete") is not True
                or outcome.get("contradictions") != []
                or outcome.get("unresolved_critical_threads") != []
            ):
                return (
                    False,
                    str(outcome.get("reason") or "本次所选范围的真实结果未完整收束。")[:500],
                    {"first_problem_segment_index": outcome_problem or len(accepted_segments)},
                )
            aggregate_payload = {
                "ok": True,
                "continuity_ok": True,
                "scope_result_complete": True,
                "first_problem_segment_index": 0,
                "contradictions": [],
                "unresolved_critical_threads": [],
                "checked_state_keys": audit_key_records,
                "boundary_checks": aggregate_boundaries,
                "outcome_quote": outcome.get("outcome_quote"),
                "outcome_start_offset": outcome.get("outcome_start_offset"),
                "outcome_end_offset": outcome.get("outcome_end_offset"),
                "reason": "",
            }
            return validate_video_copywriting_long_form_final_continuity_payload(
                json.dumps(aggregate_payload, ensure_ascii=False),
                final_text,
                accepted_segments,
                audit_key_records,
            )
        except Exception as error:
            return False, "全稿连续性分批核验调用失败：" + str(error)[:360], {}

    def build_video_copywriting_long_form_segment_messages(
        self,
        base_messages,
        *,
        plan,
        segment_index,
        segment_target,
        segment_min,
        segment_max,
        global_target_info,
        completed_chars,
        previous_tail,
        retry_reason="",
        partial_segment="",
        partial_segment_chars=0,
        boundary_catalog=None,
        continuity_ledger=None,
    ):
        total = len(plan)
        current_plan = plan[segment_index]

        def format_plan_scope(item, item_index, *, adjacent=False):
            current = item if isinstance(item, dict) else {}
            start_event_id = str(current.get("start_event_id") or "").strip()
            end_event_id = str(current.get("end_event_id") or "").strip()
            boundary = f"{start_event_id} -> {end_event_id}" if start_event_id or end_event_id else ""
            scope = re.sub(r"\s+", " ", str(current.get("scope") or "")).strip()
            # All completed/future ranges remain visible, but far-away prose
            # summaries are bounded so a 24-128 segment task cannot crowd the
            # full evidence and current event directory out of context.
            scope_limit = 700 if adjacent else 160
            compact_scope = scope[:scope_limit]
            body = (boundary + ("：" if boundary and compact_scope else "") + compact_scope).strip()
            return f"{item_index + 1}. {body}".strip()

        completed_scopes = [
            format_plan_scope(item, index, adjacent=index == segment_index - 1)
            for index, item in enumerate(plan[:segment_index])
        ]
        future_scopes = [
            format_plan_scope(item, index, adjacent=index == segment_index + 1)
            for index, item in enumerate(plan[segment_index + 1 :], start=segment_index + 1)
        ]
        final_segment = segment_index == total - 1
        continuing = bool(str(partial_segment or "").strip())
        current_start_event_id = str(current_plan.get("start_event_id") or "").strip()
        current_end_event_id = str(current_plan.get("end_event_id") or "").strip()
        execution = [
            "【超长成稿内部连续生成合同】",
            f"这是同一篇最终正文的第 {segment_index + 1}/{total} 个内部片段；片段会由软件原样顺序合并，用户最终只看到一篇正文。",
            "这里的‘完整正文’是全部内部片段合并后的整稿。当前回复只写本片段正文，不写片段编号、标题、计划、解释、总结报告或承接说明。",
            (
                f"本次只新增本片段尚未写出的正文，新增有效字目标约 {segment_target} 字，可接受范围 {segment_min}-{segment_max} 字；"
                f"本片段已有约 {partial_segment_chars} 个有效字，全稿连同该部分当前约 {completed_chars} 字。"
                if continuing
                else f"本片段有效正文目标约 {segment_target} 字，可接受范围 {segment_min}-{segment_max} 字；全稿当前已完成约 {completed_chars} 字。"
            ),
            "本片段必须继续服从原用户提示词、完整识别证据、真实对白边界、口吻、比例和安全要求。不得因为分段而压缩证据、降低叙事密度或改用别的模型。",
            "优先级校正：前文的全稿总字数只约束所有片段合并后的整稿，不是当前片段字数；前文的‘一次完整回复’指最终合稿完整，当前调用必须服从这里的局部范围和局部字数。",
            "【本片段唯一剧情范围】\n" + str(current_plan.get("scope") or "").strip(),
            "【承接方式】\n" + str(current_plan.get("bridge") or "").strip(),
        ]
        if current_start_event_id or current_end_event_id:
            execution.append(
                "【本片段不可越过的 canonical 事件边界】\n"
                f"{current_start_event_id or '范围起点'} -> {current_end_event_id or '范围终点'}\n"
                "必须从起点范围开始并在终点范围内停下；不得跳过中间属于用户所选故事线的关键因果，也不得扩入相邻片段。"
            )
        catalog_lines = [
            str(item or "").strip()
            for item in (boundary_catalog or [])
            if str(item or "").strip()
        ]
        if catalog_lines:
            execution.append(
                "【本片段完整自然事件子目录】\n"
                + _compact_video_copywriting_long_form_boundary_catalog(
                    catalog_lines,
                    max_chars=70000,
                )
                + "\n以上目录只用于确保时间顺序与覆盖完整；仍只写用户选择的故事线，不把无关事件硬塞进正文。"
            )
        if completed_scopes:
            execution.append("【已经写完，禁止复述】\n" + "\n".join(completed_scopes))
        if future_scopes:
            execution.append("【后续片段保留，当前禁止抢写】\n" + "\n".join(future_scopes))
        if previous_tail:
            execution.append(
                "【上一片段尾部，只用于无缝衔接，禁止复读】\n"
                + str(previous_tail or "")[-2600:]
            )
        if continuity_ledger:
            compact_state = [
                {
                    "kind": str(item.get("kind") or ""),
                    "event_id": str(item.get("event_id") or ""),
                    "key": str(item.get("key") or "")[:120],
                    "summary": str(item.get("summary") or "")[:300],
                    "source_quote": str(item.get("quote") or "")[:220],
                }
                for item in continuity_ledger
                if isinstance(item, dict)
            ]
            execution.append(
                "【已验收的长期连续性状态，后文必须保持或按证据明确解决】\n"
                + json.dumps(compact_state, ensure_ascii=False, separators=(",", ":"))
            )
        if continuing:
            execution.append(
                "【当前片段已经生成的正文，必须保留且禁止重写、复读】\n"
                + str(partial_segment or "")[-12000:]
            )
            execution.append(
                "从上面已有正文最后一个未完成的动作、因果或转折直接续接，只输出新增正文。"
                "先补完被输出上限切断的句子或事件，再覆盖本片段尚未写到的事实；不要重新开头，不要重讲已有剧情。"
            )
        if final_segment:
            execution.append(
                "这是最后片段：必须写完用户所选范围内尚未交付的关键因果和真实结果，再从人物选择与直接后果自然收束；不要另起空泛总结。"
            )
        else:
            execution.append(
                "这不是结尾片段：在本段剧情范围的自然转折处停下，不提前升华、总结全片或写最终结局；下一片段会直接承接。"
            )
        if retry_reason:
            execution.append("【本片段重新生成原因】\n" + str(retry_reason or "")[:500])
        execution.append(
            ("只输出当前片段本次新增的中文口播正文。" if continuing else "只输出当前片段的中文口播正文。")
            + "不要复读相邻片段，不要用同义反复、空泛评论、证据清单或重复尾句凑字。"
        )
        execution.append(
            "当前片段必须在自然句和自然事件处完整结束；正文结束后另起一行输出完成校验标记 "
            + VIDEO_COPYWRITING_LONG_FORM_SEGMENT_COMPLETE_SENTINEL
            + "。该标记只供软件确认网关没有静默截断，会在合稿前移除，不计入正文。"
        )
        messages = [dict(message) for message in (base_messages or []) if isinstance(message, dict)]
        if messages and str(messages[0].get("role") or "") == "system":
            messages[0]["content"] = (
                str(messages[0].get("content") or "").rstrip()
                + "\n\n超长交付解释：原合同中的‘一次完整正文’在总目标超过单次输出容量时，"
                "指由同一模型、同一完整证据和同一用户合同生成的多个连续内部片段组成的一篇完整正文；"
                "当前必须严格执行最后一条用户消息里的片段边界和局部字数，不能把全稿字数误当成本次输出字数。"
            )
        messages.append({"role": "user", "content": "\n\n".join(execution)})
        return messages

    def build_video_copywriting_long_form_segment_compression_messages(
        self,
        base_messages,
        *,
        plan_item,
        segment_index,
        segment_count,
        segment_text,
        segment_target,
        segment_min,
        segment_max,
        boundary_catalog=None,
        previous_tail="",
        compression_round=1,
        previous_compression_chars=0,
    ):
        """Ask the writing model to shorten a complete segment without changing facts.

        This is intentionally a deletion-only recovery.  It is used only after
        a complete segment is over its local delivery contract, before any
        accepted checkpoint is written.  The regular canonical-event verifier
        still runs afterwards, so a shorter but incomplete or reordered draft
        is rejected rather than silently accepted.
        """
        current_plan = plan_item if isinstance(plan_item, dict) else {}
        start_event_id = str(current_plan.get("start_event_id") or "").strip()
        end_event_id = str(current_plan.get("end_event_id") or "").strip()
        catalog_lines = [
            str(item or "").strip()
            for item in (boundary_catalog or [])
            if str(item or "").strip()
        ]
        execution = [
            "【事实不变定长压缩】",
            (
                f"这是同一篇最终正文的第 {segment_index + 1}/{segment_count} 个内部片段。"
                "候选段已经完整返回，只因字数超出本段合同才需要压缩；"
                "这不是重写，更不是补写。"
            ),
            (
                f"压缩后有效正文目标约 {int(segment_target)} 字，"
                f"可接受范围 {int(segment_min)}-{int(segment_max)} 字。"
            ),
            "只能删除重复解释、同义复述、空泛评价和不影响因果的低信息修饰；必要时可合并相邻句。",
            (
                "绝对不得新增、替换或猜测人物、关系、动机、对白、时间、地点、行为、后果或结局；"
                "不得改变事件先后、不得跳过当前范围的关键因果、不得提前写入相邻片段。"
            ),
            "不得把事件目录、规则、检查说明、字数说明或完成标记混入正文。",
            "【当前片段唯一 canonical 事件边界】\n"
            + f"{start_event_id or '范围起点'} -> {end_event_id or '范围终点'}",
            "【当前片段范围说明】\n" + str(current_plan.get("scope") or "").strip(),
        ]
        if int(compression_round or 1) > 1:
            excess = max(0, int(previous_compression_chars or 0) - int(segment_max))
            execution.append(
                "【上一轮压缩后仍超出局部上限】\n"
                + (
                    f"上一轮为 {int(previous_compression_chars)} 字，超过上限 {int(segment_max)} 字约 {excess} 字。"
                    "本轮必须继续删除冗余直到落入合同；不得重启叙事、不得保留只是为了凑篇幅的句子。"
                )
            )
        if catalog_lines:
            execution.append(
                "【必须保留且顺序不可改变的事件证据目录】\n"
                + _compact_video_copywriting_long_form_boundary_catalog(
                    catalog_lines,
                    max_chars=70000,
                )
            )
        if previous_tail:
            execution.append(
                "【上一个片段尾部，仅用于确认衔接，不得复述】\n"
                + str(previous_tail or "")[-1200:]
            )
        execution.extend(
            [
                "【待压缩的完整候选正文】\n" + str(segment_text or "").strip(),
                (
                    "只输出压缩后的当前片段中文口播正文。正文自然结束后另起一行输出完成校验标记："
                    + VIDEO_COPYWRITING_LONG_FORM_SEGMENT_COMPLETE_SENTINEL
                    + "。"
                ),
            ]
        )
        messages = [dict(message) for message in (base_messages or []) if isinstance(message, dict)]
        if messages and str(messages[0].get("role") or "") == "system":
            messages[0]["content"] = (
                str(messages[0].get("content") or "").rstrip()
                + "\n\n压缩任务约束：仅做事实不变的删减与句子合并；"
                "不能增加、替换或调整剧情事实，必须保留当前 canonical 事件的先后因果。"
            )
        messages.append({"role": "user", "content": "\n\n".join(execution)})
        return messages

    def split_video_copywriting_long_form_plan_segment(
        self,
        ai,
        base_messages,
        model_candidates,
        task_id,
        *,
        plan_item,
        segment_index,
        user_text,
        request_timeout,
        known_event_ids=None,
        boundary_catalog=None,
    ):
        source_material = "\n\n".join(
            str(message.get("content") or "")
            for message in (base_messages or [])
            if isinstance(message, dict) and str(message.get("role") or "") != "system"
        ).strip()
        current_plan_item = plan_item if isinstance(plan_item, dict) else {}
        current_scope = str(current_plan_item.get("scope") or "").strip()
        known_event_ids = [
            str(item or "").strip()
            for item in (known_event_ids or [])
            if str(item or "").strip()
        ]
        deterministic = split_video_copywriting_long_form_event_range(
            current_plan_item,
            known_event_ids=known_event_ids,
        )
        if len(deterministic) != 2:
            verified_time_split = split_video_copywriting_long_form_verified_time_range(
                current_plan_item,
                boundary_catalog=boundary_catalog,
            )
            if len(verified_time_split) == 2:
                self.append_backend_log(
                    "当前单一 canonical 事件仍触发输出上限，已按该事件真实时间范围无损二分；"
                    "两个子范围继续使用同一模型和完整证据。",
                    level="WARN",
                )
                return verified_time_split
        # With a verified event catalog, never reinterpret timestamps or prose
        # tokens as event IDs.  A single canonical event without a verified
        # time interval must fail explicitly instead of inventing subranges.
        if len(deterministic) != 2 and not known_event_ids:
            deterministic = split_video_copywriting_long_form_scope_at_natural_boundary(current_plan_item)
        parent_start_event_id = str(current_plan_item.get("start_event_id") or "").strip()
        parent_end_event_id = str(current_plan_item.get("end_event_id") or "").strip()
        parent_boundary_catalog = _compact_video_copywriting_long_form_boundary_catalog(
            boundary_catalog,
            max_chars=70000,
        )
        split_messages = [
            {
                "role": "system",
                "content": (
                    "你是述影超长电影解说的内部边界规划器。当前正文片段触发了模型真实输出上限，"
                    "必须丢弃该半截正文，并把原剧情范围沿证据中的自然事件边界拆成两个连续、互不重叠的子范围。"
                    "只返回严格 JSON：{\"segments\":[{\"index\":1,\"start_event_id\":\"起始事件ID\","
                    "\"end_event_id\":\"结束事件ID\",\"scope\":\"起止事件/时间\","
                    "\"bridge\":\"承接方式\",\"weight\":1.0},{\"index\":2,\"scope\":\"起止事件/时间\","
                    "\"start_event_id\":\"起始事件ID\",\"end_event_id\":\"结束事件ID\","
                    "\"bridge\":\"承接方式\",\"weight\":1.0}]}。不得写正文或解释。"
                ),
            },
            {
                "role": "user",
                "content": (
                    "【用户选择范围】\n"
                    + str(user_text or "").strip()
                    + "\n\n【必须细分的原连续范围】\n"
                    + current_scope
                    + "\n\n【原父范围 canonical 边界】\n"
                    + f"{parent_start_event_id or '无可用ID'} -> {parent_end_event_id or '无可用ID'}"
                    + (
                        "\n\n【父范围内完整 canonical 事件目录】\n" + parent_boundary_catalog
                        if parent_boundary_catalog
                        else ""
                    )
                    + "\n\n【完整任务和识别证据】\n"
                    + source_material
                    + "\n\n只细分原范围，不得扩入相邻剧情；优先用已有 event_id、时间范围或明确动作后果作边界。"
                ),
            },
        ]
        try:
            split_budget = plan_video_copywriting_output_budget(
                split_messages,
                model=str((model_candidates or [""])[0] or ""),
                task_kind="video_recognition_script_plan",
                output_shape={
                    "segments": [
                        {
                            "index": 1,
                            "start_event_id": parent_start_event_id,
                            "end_event_id": parent_end_event_id,
                            "scope": "",
                            "bridge": "",
                            "weight": 1.0,
                        },
                        {
                            "index": 2,
                            "start_event_id": parent_start_event_id,
                            "end_event_id": parent_end_event_id,
                            "scope": "",
                            "bridge": "",
                            "weight": 1.0,
                        },
                    ]
                },
                source="video_copywriting_long_form_boundary_split",
            )
            raw_split, _ = self.call_video_copywriting_chat_with_candidates(
                ai,
                split_messages,
                list(model_candidates or [])[:1],
                task_id,
                stage_label=f"超长正文{segment_index + 1}自然边界细分",
                temperature=0.12,
                max_tokens=split_budget.max_tokens,
                # Boundary planning is also model work; its request budget is
                # content-dependent and must not inherit a fixed 90–240s cap.
                request_timeout=None,
                retries=0,
                retry_delays=(),
                task_kind="video_recognition_script_plan",
            )
        except Exception as planning_error:
            if self.is_video_copywriting_chat_cancelled(task_id):
                raise
            if len(deterministic) == 2:
                self.append_backend_log(
                    "当前片段自然边界规划请求失败，已使用同一父范围内可验证的 canonical 事件中点继续："
                    + str(planning_error)[:180],
                    level="WARN",
                )
                return deterministic
            raise RuntimeError(
                "当前片段触发输出上限，边界规划请求失败且父范围没有可验证的备用细分点："
                + str(planning_error)[:220]
            ) from planning_error
        if is_video_copywriting_long_form_split_within_parent(
            raw_split,
            current_plan_item,
            known_event_ids=known_event_ids,
        ):
            if len(deterministic) != 2:
                raise RuntimeError("当前片段触发输出上限，但原事件范围没有可验证的安全细分边界。")
            return normalize_video_copywriting_long_form_plan(raw_split, deterministic)
        if len(deterministic) == 2:
            return deterministic
        raise RuntimeError("当前片段触发输出上限，但无法从已验证事件中找到父范围内的自然细分边界。")

    def generate_video_copywriting_segmented_long_form(
        self,
        ai,
        base_messages,
        model_candidates,
        task_id,
        *,
        user_text,
        target_info,
        display_allowance,
        required_max_tokens,
        request_timeout,
        temperature,
        top_p=None,
        seed=None,
        on_stream_delta=None,
        _final_continuity_rewrite_round=0,
    ):
        current_model = str((model_candidates or [""])[0] or "")
        base_segment_count = resolve_video_copywriting_long_form_segment_count(
            target_info,
            display_allowance=display_allowance,
            required_max_tokens=required_max_tokens,
            model=current_model,
        )
        contract_guarded_one_segment = self.should_use_video_copywriting_segmented_long_delivery(
            target_info,
            display_allowance=display_allowance,
            required_max_tokens=required_max_tokens,
            model=current_model,
        )
        if base_segment_count <= 1 and not contract_guarded_one_segment:
            raise RuntimeError("当前字数合同不需要启用超长连续生成。")
        locked_model_candidates = list(model_candidates or [])[:1]
        if not locked_model_candidates:
            raise RuntimeError("超长连续生成没有可用的当前模型。")
        try:
            allowance = max(0.0, min(0.65, float(display_allowance or 0.0)))
        except (TypeError, ValueError):
            allowance = 0.0
        global_target, global_min, global_max = normalize_video_copywriting_long_form_target_range(target_info)
        counted_capacity = video_copywriting_long_form_counted_capacity(allowance)
        budgets = build_video_copywriting_long_form_segment_budgets(
            target_info,
            base_segment_count,
            display_allowance=allowance,
        )
        active_context = getattr(self, "video_copywriting_active_chat_context", {})
        active_context = active_context if isinstance(active_context, dict) else {}
        evidence_text = str(
            active_context.get("writing_evidence_reference")
            or active_context.get("video_content_reference")
            or active_context.get("recognized_text")
            or ""
        ).strip()

        def count_rules(text):
            return self.count_video_copywriting_script_chars_by_generation_rules(
                text,
                user_text=user_text,
                target_info=target_info,
            ) if text else 0

        story_arcs = []
        known_event_ids = []
        alignment_story_arcs = []
        catalog_limit = min(512, max(64, base_segment_count * 8))
        alignment_loader = getattr(self, "load_video_copywriting_script_alignment_entries", None)
        if callable(alignment_loader):
            try:
                alignment_entries, _ = alignment_loader(active_context.get("project_evidence_path") or "")
                alignment_story_arcs = expand_video_copywriting_long_form_arcs_to_natural_beats(
                    build_video_copywriting_long_form_alignment_arcs(alignment_entries),
                    max_beats=catalog_limit,
                )
            except Exception as error:
                self.append_backend_log(
                    "超长正文未读取到项目事件轨，将使用完整写作证据中的剧情骨架规划：" + str(error)[:160],
                    level="WARN",
                )
        evidence_story_arcs = build_video_copywriting_long_form_evidence_beat_arcs(
            evidence_text,
            preferred_count=base_segment_count,
            max_beats=catalog_limit,
        )
        timestamp_story_arcs = build_video_copywriting_long_form_timestamp_evidence_arcs(
            evidence_text,
            max_beats=catalog_limit,
        )
        alignment_story_arcs = normalize_video_copywriting_long_form_story_arcs(
            alignment_story_arcs,
            max_arcs=catalog_limit,
        )
        evidence_story_arcs = normalize_video_copywriting_long_form_story_arcs(
            evidence_story_arcs,
            max_arcs=catalog_limit,
        )
        timestamp_story_arcs = normalize_video_copywriting_long_form_story_arcs(
            timestamp_story_arcs,
            max_arcs=catalog_limit,
        )
        story_arc_candidates = [
            item
            for item in (alignment_story_arcs, evidence_story_arcs, timestamp_story_arcs)
            if item
        ]
        if not story_arc_candidates:
            raise RuntimeError(
                "当前完整识别证据没有可验证的时间事件、自然动作拍点或电影解说剧情骨架；"
                "无法为超长正文建立连续且不重叠的事实边界。已停止生成，"
                "不会用空 event_id、百分比区间、重复扩写或本地灌水冒充用户要求的长稿。"
            )
        if len(alignment_story_arcs) >= base_segment_count:
            story_arcs = alignment_story_arcs
        elif len(evidence_story_arcs) >= base_segment_count:
            story_arcs = evidence_story_arcs
        elif len(timestamp_story_arcs) >= base_segment_count:
            story_arcs = timestamp_story_arcs
        else:
            story_arcs = max(story_arc_candidates, key=len)
        evidence_density_ok, evidence_density_reason = (
            validate_video_copywriting_long_form_evidence_density(
                evidence_text,
                story_arcs,
                target_chars=global_target,
            )
        )
        if not evidence_density_ok:
            raise RuntimeError(
                "当前完整识别证据密度不足，无法在不重复、不猜剧情、不灌水的前提下完成超长字数合同："
                + evidence_density_reason
                + " 已停止生成，未缩短目标，也未改用低质量模型。"
            )
        known_event_ids = [
            _video_copywriting_long_form_arc_event_id(item)
            for item in story_arcs
            if _video_copywriting_long_form_arc_event_id(item)
        ]
        if len(known_event_ids) < base_segment_count:
            raise RuntimeError(
                f"当前完整识别证据只能提取 {len(known_event_ids)} 个可验证时间/动作/剧情拍点，"
                f"用户字数合同需要至少 {base_segment_count} 个安全连续片段；"
                "继续生成会被迫重复或灌水，已按质量合同停止，未缩短目标也未交付低质量长稿。"
            )
        fallback_plan = build_video_copywriting_long_form_fallback_plan(
            evidence_text,
            budgets,
            user_text=user_text,
            story_arcs=story_arcs,
        )
        boundary_catalog_sha256 = build_video_copywriting_long_form_boundary_catalog_sha256(
            story_arcs
        )
        checkpoint_signature = build_video_copywriting_long_form_checkpoint_signature(
            user_text=user_text,
            target_info=target_info,
            evidence_text=evidence_text,
            model_candidates=locked_model_candidates,
            base_messages=base_messages,
            boundary_catalog=story_arcs,
            temperature=temperature,
            top_p=top_p,
            seed=seed,
        )
        checkpoint = self.load_video_copywriting_long_form_checkpoint(checkpoint_signature)
        plan = []
        accepted_segments = []
        accepted_verifications = []
        continuity_ledger = []
        used_model = ""
        scoped_request = _has_explicit_video_copywriting_story_scope(user_text)
        if isinstance(checkpoint, dict) and checkpoint:
            checkpoint_plan = checkpoint.get("plan") if isinstance(checkpoint.get("plan"), list) else []
            checkpoint_segments = (
                checkpoint.get("accepted_segments")
                if isinstance(checkpoint.get("accepted_segments"), list)
                else checkpoint.get("acceptedSegments")
                if isinstance(checkpoint.get("acceptedSegments"), list)
                else []
            )
            checkpoint_verifications = (
                checkpoint.get("accepted_verifications")
                if isinstance(checkpoint.get("accepted_verifications"), list)
                else []
            )
            valid_checkpoint = bool(
                base_segment_count <= len(checkpoint_plan) <= VIDEO_COPYWRITING_LONG_FORM_MAX_SEGMENTS
                and len(checkpoint_segments) <= len(checkpoint_plan)
                and len(checkpoint_verifications) == len(checkpoint_segments)
                and all(isinstance(item, dict) and str(item.get("scope") or "").strip() for item in checkpoint_plan)
                and all(isinstance(item, str) and clean_video_copywriting_long_form_segment(item) for item in checkpoint_segments)
                and all(
                    not isinstance(item.get("verified_split_catalog"), list)
                    or all(
                        str(line or "").strip() in set(story_arcs + timestamp_story_arcs)
                        for line in item.get("verified_split_catalog") or []
                    )
                    for item in checkpoint_plan
                    if isinstance(item, dict)
                )
                and _positive_int(checkpoint.get("base_segment_count")) == base_segment_count
                and _positive_int(checkpoint.get("global_target")) == global_target
                and _positive_int(checkpoint.get("global_min")) == global_min
                and _positive_int(checkpoint.get("global_max")) == global_max
                and str(checkpoint.get("boundary_catalog_sha256") or "").strip()
                == boundary_catalog_sha256
                and is_video_copywriting_long_form_checkpoint_plan_valid(
                    checkpoint_plan,
                    known_event_ids=known_event_ids,
                    scoped_request=scoped_request,
                )
            )
            cleaned_checkpoint_segments = [
                clean_video_copywriting_long_form_segment(item)
                for item in checkpoint_segments
                if isinstance(item, str)
            ]
            checkpoint_merged = ""
            rebuilt_verifications = []
            rebuilt_ledger = []
            if valid_checkpoint:
                for index, segment in enumerate(cleaned_checkpoint_segments):
                    checkpoint_quality_ok, _checkpoint_quality_reason = (
                        validate_video_copywriting_long_form_segment_quality(
                            segment,
                            previous_text=checkpoint_merged,
                        )
                    )
                    if not checkpoint_quality_ok:
                        valid_checkpoint = False
                        break
                    before_chars = count_rules(checkpoint_merged)
                    checkpoint_merged = merge_video_copywriting_long_form_segments(checkpoint_merged, segment)
                    contribution_chars = max(0, count_rules(checkpoint_merged) - before_chars)
                    plan_item = checkpoint_plan[index]
                    expected_ids = video_copywriting_long_form_expected_event_ids(
                        plan_item,
                        known_event_ids,
                    )
                    stored_verification = checkpoint_verifications[index]
                    verification_payload = {
                        "ok": True,
                        "order_ok": True,
                        "continuity_ok": True,
                        "out_of_scope_event_ids": [],
                        "coverage": (
                            stored_verification.get("coverage")
                            if isinstance(stored_verification, dict)
                            else None
                        ),
                        "state_delta": (
                            stored_verification.get("state_delta")
                            if isinstance(stored_verification, dict)
                            else None
                        ),
                    }
                    coverage_ok, _coverage_reason, normalized_verification = (
                        validate_video_copywriting_long_form_coverage_payload(
                            json.dumps(verification_payload, ensure_ascii=False),
                            segment,
                            expected_ids,
                            max_state_delta_items=(
                                VIDEO_COPYWRITING_LONG_FORM_STATE_DELTA_MAX_ITEMS
                                * max(
                                    1,
                                    math.ceil(
                                        len(expected_ids)
                                        / VIDEO_COPYWRITING_LONG_FORM_MAX_EVENTS_PER_VERIFIER_CALL
                                    ),
                                )
                            ),
                        )
                    )
                    if (
                        not coverage_ok
                        or not isinstance(stored_verification, dict)
                        or str(stored_verification.get("segment_sha256") or "")
                        != normalized_verification.get("segment_sha256")
                        or list(stored_verification.get("expected_event_ids") or []) != expected_ids
                    ):
                        valid_checkpoint = False
                        break
                    rebuilt_verifications.append(normalized_verification)
                    rebuilt_ledger = apply_video_copywriting_long_form_continuity_delta(
                        rebuilt_ledger,
                        normalized_verification.get("state_delta"),
                    )
                    local_min = _positive_int(plan_item.get("min"))
                    local_max = _positive_int(plan_item.get("max"))
                    if local_min <= 0 or local_max < local_min or not (local_min <= contribution_chars <= local_max):
                        valid_checkpoint = False
                        break
                recomputed_chars = count_rules(checkpoint_merged)
                stored_completed_segments = _positive_int(
                    checkpoint.get("completed_segments") or checkpoint.get("completedSegments")
                )
                stored_completed_chars = _positive_int(
                    checkpoint.get("completed_chars") or checkpoint.get("completedChars")
                )
                if (
                    stored_completed_segments != len(cleaned_checkpoint_segments)
                    or stored_completed_chars != recomputed_chars
                    or recomputed_chars > global_max
                    or str(checkpoint.get("continuity_ledger_sha256") or "")
                    != hashlib.sha256(
                        json.dumps(
                            rebuilt_ledger,
                            ensure_ascii=False,
                            sort_keys=True,
                            separators=(",", ":"),
                        ).encode("utf-8", errors="ignore")
                    ).hexdigest()
                    or (
                        len(cleaned_checkpoint_segments) == len(checkpoint_plan)
                        and not (global_min <= recomputed_chars <= global_max)
                    )
                ):
                    valid_checkpoint = False
            if valid_checkpoint:
                plan = [dict(item) for item in checkpoint_plan]
                accepted_segments = cleaned_checkpoint_segments
                accepted_verifications = rebuilt_verifications
                continuity_ledger = rebuilt_ledger
                used_model = str(checkpoint.get("used_model") or checkpoint.get("usedModel") or "").strip()
                self.append_backend_log(
                    f"超长正文已恢复同一模型、同一证据指纹的检查点：已验收 {len(accepted_segments)}/{len(plan)} 个连续片段；"
                    "未验收的半截片段不会并入正文。"
                )
            else:
                self.clear_video_copywriting_long_form_checkpoint(checkpoint_signature)
                checkpoint = {}

        if not plan:
            planning_error = None
            planning_attempts = 2 if scoped_request else 1
            for planning_attempt in range(planning_attempts):
                try:
                    plan_messages = self.build_video_copywriting_long_form_plan_messages(
                        base_messages,
                        user_text=user_text,
                        target_info=target_info,
                        fallback_plan=fallback_plan,
                        boundary_catalog=story_arcs,
                    )
                    plan_request_budget = plan_video_copywriting_output_budget(
                        plan_messages,
                        model=str((locked_model_candidates or [""])[0] or ""),
                        task_kind="video_recognition_script_plan",
                        output_shape={"segments": list(fallback_plan or [])},
                        source="video_copywriting_long_form_plan",
                    )
                    raw_plan, _plan_model = self.call_video_copywriting_chat_with_candidates(
                        ai,
                        plan_messages,
                        locked_model_candidates,
                        task_id,
                        stage_label="超长叙事规划",
                        temperature=0.18 if planning_attempt == 0 else 0.12,
                        max_tokens=plan_request_budget.max_tokens,
                        # The planner output is sized from the live evidence
                        # messages.  The transport computes the matching wait.
                        request_timeout=None,
                        retries=0,
                        retry_delays=(),
                        task_kind="video_recognition_script_plan",
                    )
                    if not is_video_copywriting_long_form_plan_payload_valid(
                        raw_plan,
                        base_segment_count,
                        known_event_ids=known_event_ids,
                        require_contiguous=bool(known_event_ids),
                        required_start_event_id=(known_event_ids[0] if known_event_ids and not scoped_request else ""),
                        required_end_event_id=(known_event_ids[-1] if known_event_ids and not scoped_request else ""),
                    ):
                        raise RuntimeError("规划 JSON 的段数、顺序、范围或去重校验未通过。")
                    plan = normalize_video_copywriting_long_form_plan(raw_plan, fallback_plan)
                    break
                except Exception as error:
                    if self.is_video_copywriting_chat_cancelled(task_id):
                        raise
                    planning_error = error
            if not plan:
                if scoped_request:
                    raise RuntimeError(
                        "用户选择的是支线、人物线、关系线、专题或分集范围，但同模型未能返回可验证的连续事件规划；"
                        "已停止生成，避免误退回整片主线。原因为：" + str(planning_error)[:220]
                    )
                plan = fallback_plan
                self.append_backend_log(
                    "超长文案叙事规划未返回有效 JSON，已按项目事件轨或完整证据中的自然剧情拍点继续："
                    + str(planning_error)[:220],
                    level="WARN",
                )
            plan = apply_video_copywriting_long_form_plan_budgets(
                plan,
                target_info,
                display_allowance=allowance,
            )

        for index, item in enumerate(plan):
            item["index"] = index + 1

        known_event_positions = {event_id: index for index, event_id in enumerate(known_event_ids)}
        story_arc_by_event_id = {
            event_id: arc
            for arc in story_arcs
            for event_id in [_video_copywriting_long_form_arc_event_id(arc)]
            if event_id
        }

        def boundary_catalog_for_plan_item(plan_item):
            current = plan_item if isinstance(plan_item, dict) else {}
            embedded_catalog = current.get("boundary_catalog")
            if isinstance(embedded_catalog, list):
                embedded_lines = [
                    str(item or "").strip()
                    for item in embedded_catalog
                    if str(item or "").strip()
                ]
                if embedded_lines:
                    return embedded_lines
            start_event_id = str(current.get("start_event_id") or "").strip()
            end_event_id = str(current.get("end_event_id") or "").strip()
            if start_event_id not in known_event_positions or end_event_id not in known_event_positions:
                return []
            start_position = known_event_positions[start_event_id]
            end_position = known_event_positions[end_event_id]
            if start_position > end_position:
                return []
            return [
                story_arc_by_event_id[event_id]
                for event_id in known_event_ids[start_position : end_position + 1]
                if event_id in story_arc_by_event_id
            ]

        def verified_split_catalog_for_plan_item(plan_item):
            current = plan_item if isinstance(plan_item, dict) else {}
            lines = boundary_catalog_for_plan_item(current)
            embedded = current.get("verified_split_catalog")
            if isinstance(embedded, list) and embedded:
                return [str(item or "").strip() for item in embedded if str(item or "").strip()]
            if str(current.get("boundary_mode") or "") == "verified_time_subrange":
                try:
                    parent_start = float(current.get("time_start_seconds"))
                    parent_end = float(current.get("time_end_seconds"))
                except (TypeError, ValueError):
                    return lines
            else:
                range_match = re.search(
                    r"\[([0-9:.，,]+)\s*(?:-|–|—|~|至)\s*([0-9:.，,]+)\]",
                    "\n".join(lines),
                )
                if not range_match:
                    return lines
                parent_start = _video_copywriting_long_form_timecode_seconds(range_match.group(1))
                parent_end = _video_copywriting_long_form_timecode_seconds(range_match.group(2))
            if parent_start is None or parent_end is None or parent_end <= parent_start:
                return lines
            for arc in timestamp_story_arcs:
                range_match = re.search(
                    r"\[([0-9:.，,]+)\s*(?:-|–|—|~|至)\s*([0-9:.，,]+)\]",
                    str(arc or ""),
                )
                if not range_match:
                    continue
                child_start = _video_copywriting_long_form_timecode_seconds(range_match.group(1))
                child_end = _video_copywriting_long_form_timecode_seconds(range_match.group(2))
                if (
                    child_start is None
                    or child_end is None
                    or child_start < parent_start - 0.001
                    or child_end > parent_end + 0.001
                    or child_end <= child_start
                ):
                    continue
                current_arc = str(arc or "").strip()
                if current_arc and current_arc not in lines:
                    lines.append(current_arc)
            return lines

        def save_checkpoint(*, in_progress_segment="", in_progress_index=-1):
            merged = merge_all_video_copywriting_long_form_segments(accepted_segments)
            completed_chars = count_rules(merged)
            self.save_video_copywriting_long_form_checkpoint(
                checkpoint_signature,
                {
                    "base_segment_count": base_segment_count,
                    "segment_count": len(plan),
                    "segmentCount": len(plan),
                    "completed_segments": len(accepted_segments),
                    "completedSegments": len(accepted_segments),
                    "completed_chars": completed_chars,
                    "completedChars": completed_chars,
                    "next_segment_index": len(accepted_segments),
                    "nextSegmentIndex": len(accepted_segments),
                    "global_target": global_target,
                    "global_min": global_min,
                    "global_max": global_max,
                    "boundary_catalog_sha256": boundary_catalog_sha256,
                    "plan": [dict(item) for item in plan],
                    "accepted_segments": list(accepted_segments),
                    "accepted_verifications": [dict(item) for item in accepted_verifications],
                    "continuity_ledger_sha256": hashlib.sha256(
                        json.dumps(
                            continuity_ledger,
                            ensure_ascii=False,
                            sort_keys=True,
                            separators=(",", ":"),
                        ).encode("utf-8", errors="ignore")
                    ).hexdigest(),
                    "used_model": used_model,
                    "usedModel": used_model,
                    "in_progress_index": int(in_progress_index),
                    "in_progress_segment": str(in_progress_segment or ""),
                },
            )

        save_checkpoint()
        if accepted_segments and on_stream_delta:
            on_stream_delta("", merge_all_video_copywriting_long_form_segments(accepted_segments))

        segment_index = len(accepted_segments)
        while segment_index < len(plan):
            if self.is_video_copywriting_chat_cancelled(task_id):
                raise RuntimeError("用户已取消当前文案生成。")
            segment_count = len(plan)
            prefix = merge_all_video_copywriting_long_form_segments(accepted_segments)
            completed_chars = count_rules(prefix)
            segments_left = segment_count - segment_index
            remaining_target = max(segments_left, global_target - completed_chars)
            remaining_min = max(segments_left, global_min - completed_chars)
            remaining_max = max(remaining_min, global_max - completed_chars)
            remaining_budgets = build_video_copywriting_long_form_segment_budgets(
                {"target": remaining_target, "min": remaining_min, "max": remaining_max},
                segments_left,
                weights=[item.get("weight", 1.0) for item in plan[segment_index:]],
                display_allowance=allowance,
            )
            current_budget = remaining_budgets[0]
            segment_target = int(current_budget.get("target") or 1)
            segment_min = int(current_budget.get("min") or 1)
            segment_max = int(current_budget.get("max") or segment_target)
            if segment_index == segment_count - 1:
                segment_min = max(1, global_min - completed_chars)
                segment_max = min(counted_capacity, max(segment_min, global_max - completed_chars))
                segment_target = max(segment_min, min(segment_max, global_target - completed_chars))
            plan[segment_index].update(
                {
                    "target": segment_target,
                    "min": segment_min,
                    "max": segment_max,
                }
            )
            if segment_min > counted_capacity:
                raise RuntimeError(
                    f"剩余 {segment_min} 个有效字已超过当前模型单片段安全容量 {counted_capacity}；"
                    "前序片段检查点已保留，但不会用本地填充或截断冒充完整稿。"
                )
            previous_tail = prefix[-2600:] if prefix else ""
            current_boundary_catalog = boundary_catalog_for_plan_item(plan[segment_index])
            current_expected_event_ids = video_copywriting_long_form_expected_event_ids(
                plan[segment_index],
                known_event_ids,
            )
            if not current_boundary_catalog or not current_expected_event_ids:
                raise RuntimeError(
                    f"超长正文第 {segment_index + 1}/{segment_count} 段缺少可验证 canonical 事件子目录；"
                    "已停止生成，避免在无事实边界时继续扩写。"
                )
            retry_reason = str(plan[segment_index].get("continuity_retry_reason") or "").strip()
            accepted = ""
            accepted_verification = {}
            length_split_required = False
            attempts = 3 if segment_index == segment_count - 1 else 2
            for attempt in range(attempts):
                self.after_video_copywriting_chat_task(
                    task_id,
                    lambda segment_index=segment_index, segment_count=segment_count: (
                        self.set_video_copywriting_pending_stage(
                            f"正在生成超长正文 {segment_index + 1}/{segment_count}",
                            "同一模型正在按完整识别证据写当前连续剧情区间。",
                            tail_text="已完成片段会原样保留；本地不会填字、截断或改写正文。",
                            preserve_draft=True,
                        ),
                        self.set_video_copywriting_status(
                            f"超长正文 {segment_index + 1}/{segment_count}",
                            "#ffd863",
                        ),
                    ),
                )
                partial_segment = ""
                for continuation_round in range(3):
                    partial_assembled = merge_video_copywriting_long_form_segments(prefix, partial_segment)
                    partial_contribution = max(0, count_rules(partial_assembled) - completed_chars)
                    if partial_segment:
                        request_target = max(80, segment_target - partial_contribution)
                        request_min = max(1, segment_min - partial_contribution)
                        request_max = max(request_min, segment_max - partial_contribution)
                    else:
                        request_target = segment_target
                        request_min = segment_min
                        request_max = segment_max
                    segment_messages = self.build_video_copywriting_long_form_segment_messages(
                        base_messages,
                        plan=plan,
                        segment_index=segment_index,
                        segment_target=request_target,
                        segment_min=request_min,
                        segment_max=request_max,
                        global_target_info=target_info,
                        completed_chars=completed_chars + partial_contribution,
                        previous_tail=previous_tail,
                        retry_reason=retry_reason,
                        partial_segment=partial_segment,
                        partial_segment_chars=partial_contribution,
                        boundary_catalog=current_boundary_catalog,
                        continuity_ledger=continuity_ledger,
                    )
                    local_contract = build_output_length_contract(
                        target_info={"min": request_min, "target": request_target, "max": request_max},
                        task_kind="video_recognition_script_segment_generation",
                        source="video_copywriting_long_form_segment",
                        hard_stop=False,
                        structured_json=False,
                    )
                    segment_request_budget = plan_video_copywriting_output_budget(
                        segment_messages,
                        model=str((locked_model_candidates or [""])[0] or ""),
                        task_kind="video_recognition_script_segment_generation",
                        output_length_contract=(
                            local_contract.to_dict() if local_contract else None
                        ),
                        source="video_copywriting_long_form_segment",
                    )
                    partial_before_request = partial_segment

                    def segment_stream_delta(piece, full_text, prefix=prefix, partial_before_request=partial_before_request):
                        current = clean_video_copywriting_long_form_segment(full_text)
                        live_segment = merge_video_copywriting_long_form_segments(
                            partial_before_request,
                            current,
                            dedupe_same_segment_continuation=True,
                        )
                        assembled = merge_video_copywriting_long_form_segments(prefix, live_segment)
                        if on_stream_delta:
                            return on_stream_delta(piece, assembled)
                        return True

                    try:
                        self.video_copywriting_last_generation_finish_warning = ""
                    except Exception:
                        pass
                    try:
                        result, candidate_model = self.call_video_copywriting_chat_with_candidates(
                            ai,
                            segment_messages,
                            locked_model_candidates,
                            task_id,
                            stage_label=(
                                f"超长正文{segment_index + 1}/{segment_count}续接"
                                if partial_segment
                                else f"超长正文{segment_index + 1}/{segment_count}"
                            ),
                            temperature=temperature,
                            top_p=top_p,
                            seed=seed,
                            max_tokens=segment_request_budget.max_tokens,
                            # The segment prompt and output budget are rebuilt for
                            # every continuation attempt.  Let the shared
                            # transport derive a matching timeout from that live
                            # request instead of reusing the outer job budget.
                            request_timeout=None,
                            retries=0,
                            retry_delays=(),
                            on_stream_delta=segment_stream_delta,
                            task_kind="video_recognition_script_segment_generation",
                            output_length_contract=local_contract.to_dict() if local_contract else None,
                        )
                    except Exception as error:
                        if re.search(r"(?:finish_reason\s*=\s*length|输出上限|max[_ ]?tokens|length[_ ]?limit)", str(error), flags=re.I):
                            result = ""
                            candidate_model = ""
                            length_split_required = True
                        else:
                            raise
                    finish_warning = str(getattr(self, "video_copywriting_last_generation_finish_warning", "") or "")
                    if re.search(r"(?:finish_reason\s*=\s*length|输出上限)", finish_warning, flags=re.I):
                        length_split_required = True
                    if length_split_required:
                        self.append_backend_log(
                            f"超长正文片段 {segment_index + 1}/{segment_count} 触发模型真实输出上限；"
                            "当前半截段不会验收，将沿事件边界细分后重写。",
                            level="WARN",
                        )
                        break
                    raw_result = str(result or "")
                    segment_complete_sentinel_seen = raw_result.rstrip().endswith(
                        VIDEO_COPYWRITING_LONG_FORM_SEGMENT_COMPLETE_SENTINEL
                    )
                    finish_reason = str(
                        getattr(self, "video_copywriting_last_generation_finish_reason", "") or ""
                    ).strip().lower()
                    explicit_complete_finish = finish_reason in {
                        "stop",
                        "stop_sequence",
                        "end_turn",
                        "completed",
                        "complete",
                        "finished",
                        "finish",
                        "eos",
                        "success",
                    }
                    if not segment_complete_sentinel_seen and not explicit_complete_finish:
                        retry_reason = (
                            "网关没有返回可验证的完成原因，且正文末尾缺少内部完成标记；"
                            "当前返回可能被兼容层静默截断，必须丢弃并重写当前事件范围。"
                        )
                        self.append_backend_log(
                            f"超长正文片段 {segment_index + 1}/{segment_count} 缺少可验证完成信号，"
                            "当前文本不会进入检查点。",
                            level="WARN",
                        )
                        break
                    cleaned = clean_video_copywriting_long_form_segment(result)
                    if hasattr(self, "clean_video_copywriting_model_output_boundary"):
                        cleaned = self.clean_video_copywriting_model_output_boundary(cleaned)
                    if not cleaned:
                        break
                    partial_segment = merge_video_copywriting_long_form_segments(
                        partial_segment,
                        cleaned,
                        dedupe_same_segment_continuation=True,
                    )
                    assembled = merge_video_copywriting_long_form_segments(prefix, partial_segment)
                    assembled_chars = count_rules(assembled)
                    contribution_chars = max(0, assembled_chars - completed_chars)
                    if contribution_chars > segment_max:
                        compression_messages = (
                            self.build_video_copywriting_long_form_segment_compression_messages(
                                base_messages,
                                plan_item=plan[segment_index],
                                segment_index=segment_index,
                                segment_count=segment_count,
                                segment_text=partial_segment,
                                segment_target=segment_target,
                                segment_min=segment_min,
                                segment_max=segment_max,
                                boundary_catalog=current_boundary_catalog,
                                previous_tail=previous_tail,
                            )
                        )
                        compression_contract = build_output_length_contract(
                            target_info={
                                "min": segment_min,
                                "target": segment_target,
                                "max": segment_max,
                            },
                            task_kind="video_recognition_script_segment_generation",
                            source="video_copywriting_long_form_fact_locked_compression",
                            hard_stop=False,
                            structured_json=False,
                        )
                        compression_request_budget = plan_video_copywriting_output_budget(
                            compression_messages,
                            model=str((locked_model_candidates or [""])[0] or ""),
                            task_kind="video_recognition_script_segment_generation",
                            output_length_contract=(
                                compression_contract.to_dict()
                                if compression_contract
                                else None
                            ),
                            source="video_copywriting_long_form_fact_locked_compression",
                        )
                        def compression_stream_delta(piece, full_text, prefix=prefix):
                            current = clean_video_copywriting_long_form_segment(full_text)
                            assembled_preview = merge_video_copywriting_long_form_segments(prefix, current)
                            if on_stream_delta:
                                return on_stream_delta(piece, assembled_preview)
                            return True

                        try:
                            self.video_copywriting_last_generation_finish_warning = ""
                        except Exception:
                            pass
                        try:
                            compressed_result, compression_model = (
                                self.call_video_copywriting_chat_with_candidates(
                                    ai,
                                    compression_messages,
                                    locked_model_candidates,
                                    task_id,
                                    stage_label=(
                                        f"超长正文{segment_index + 1}/{segment_count}事实不变定长压缩"
                                    ),
                                    temperature=min(max(float(temperature or 0.0), 0.0), 0.2),
                                    top_p=top_p,
                                    seed=seed,
                                    max_tokens=compression_request_budget.max_tokens,
                                    # Compression has its own prompt and output
                                    # budget; never inherit the outer job timeout.
                                    request_timeout=None,
                                    retries=0,
                                    retry_delays=(),
                                    on_stream_delta=compression_stream_delta,
                                    task_kind="video_recognition_script_segment_generation",
                                    output_length_contract=(
                                        compression_contract.to_dict()
                                        if compression_contract
                                        else None
                                    ),
                                )
                            )
                        except Exception as compression_error:
                            retry_reason = (
                                "完整片段超出局部字数合同，事实不变定长压缩调用失败："
                                + str(compression_error)[:240]
                            )
                            self.append_backend_log(
                                f"超长正文片段 {segment_index + 1}/{segment_count} 定长压缩未完成；"
                                "当前超长正文不会进入检查点。",
                                level="WARN",
                            )
                            break
                        compression_warning = str(
                            getattr(self, "video_copywriting_last_generation_finish_warning", "") or ""
                        )
                        compression_finish_reason = str(
                            getattr(self, "video_copywriting_last_generation_finish_reason", "") or ""
                        ).strip().lower()
                        raw_compressed_result = str(compressed_result or "")
                        compression_complete = (
                            raw_compressed_result.rstrip().endswith(
                                VIDEO_COPYWRITING_LONG_FORM_SEGMENT_COMPLETE_SENTINEL
                            )
                            or compression_finish_reason
                            in {
                                "stop",
                                "stop_sequence",
                                "end_turn",
                                "completed",
                                "complete",
                                "finished",
                                "finish",
                                "eos",
                                "success",
                            }
                        )
                        if (
                            not compression_complete
                            or re.search(
                                r"(?:finish_reason\s*=\s*length|输出上限)",
                                compression_warning,
                                flags=re.I,
                            )
                        ):
                            retry_reason = (
                                "完整片段超出局部字数合同，但事实不变定长压缩没有返回可验证的完成信号；"
                                "当前正文不会进入检查点。"
                            )
                            self.append_backend_log(
                                f"超长正文片段 {segment_index + 1}/{segment_count} 定长压缩可能被截断；"
                                "当前超长正文不会进入检查点。",
                                level="WARN",
                            )
                            break
                        compressed_segment = clean_video_copywriting_long_form_segment(compressed_result)
                        if hasattr(self, "clean_video_copywriting_model_output_boundary"):
                            compressed_segment = self.clean_video_copywriting_model_output_boundary(
                                compressed_segment
                            )
                        if not compressed_segment:
                            retry_reason = "完整片段超出局部字数合同，但事实不变定长压缩返回空正文。"
                            break
                        partial_segment = compressed_segment
                        candidate_model = compression_model or candidate_model
                        assembled = merge_video_copywriting_long_form_segments(prefix, partial_segment)
                        assembled_chars = count_rules(assembled)
                        contribution_chars = max(0, assembled_chars - completed_chars)
                        self.append_backend_log(
                            f"超长正文片段 {segment_index + 1}/{segment_count} 已完成事实不变定长压缩："
                            f"{contribution_chars} 字，局部合同 {segment_min}-{segment_max} 字。"
                        )
                    if contribution_chars > segment_max:
                        tightened_target = max(
                            segment_min,
                            min(
                                segment_max,
                                contribution_chars
                                - max(120, contribution_chars - segment_max + 80),
                            ),
                        )
                        tightened_messages = (
                            self.build_video_copywriting_long_form_segment_compression_messages(
                                base_messages,
                                plan_item=plan[segment_index],
                                segment_index=segment_index,
                                segment_count=segment_count,
                                segment_text=partial_segment,
                                segment_target=tightened_target,
                                segment_min=segment_min,
                                segment_max=segment_max,
                                boundary_catalog=current_boundary_catalog,
                                previous_tail=previous_tail,
                                compression_round=2,
                                previous_compression_chars=contribution_chars,
                            )
                        )
                        tightened_contract = build_output_length_contract(
                            target_info={
                                "min": segment_min,
                                "target": tightened_target,
                                "max": segment_max,
                            },
                            task_kind="video_recognition_script_segment_generation",
                            source="video_copywriting_long_form_fact_locked_recompression",
                            hard_stop=False,
                            structured_json=False,
                        )
                        tightened_request_budget = plan_video_copywriting_output_budget(
                            tightened_messages,
                            model=str((locked_model_candidates or [""])[0] or ""),
                            task_kind="video_recognition_script_segment_generation",
                            output_length_contract=(
                                tightened_contract.to_dict()
                                if tightened_contract
                                else None
                            ),
                            source="video_copywriting_long_form_fact_locked_recompression",
                        )
                        try:
                            self.video_copywriting_last_generation_finish_warning = ""
                        except Exception:
                            pass
                        try:
                            tightened_result, tightened_model = (
                                self.call_video_copywriting_chat_with_candidates(
                                    ai,
                                    tightened_messages,
                                    locked_model_candidates,
                                    task_id,
                                    stage_label=(
                                        f"超长正文{segment_index + 1}/{segment_count}事实不变二次定长压缩"
                                    ),
                                    temperature=min(max(float(temperature or 0.0), 0.0), 0.2),
                                    top_p=top_p,
                                    seed=seed,
                                    max_tokens=tightened_request_budget.max_tokens,
                                    # Recompression changes the prompt and budget
                                    # again, so derive its wait independently.
                                    request_timeout=None,
                                    retries=0,
                                    retry_delays=(),
                                    on_stream_delta=compression_stream_delta,
                                    task_kind="video_recognition_script_segment_generation",
                                    output_length_contract=(
                                        tightened_contract.to_dict()
                                        if tightened_contract
                                        else None
                                    ),
                                )
                            )
                        except Exception as compression_error:
                            retry_reason = (
                                "完整片段经首次压缩后仍超长，二次事实不变定长压缩调用失败："
                                + str(compression_error)[:240]
                            )
                            self.append_backend_log(
                                f"超长正文片段 {segment_index + 1}/{segment_count} 二次定长压缩未完成；"
                                "当前超长正文不会进入检查点。",
                                level="WARN",
                            )
                            break
                        tightened_warning = str(
                            getattr(self, "video_copywriting_last_generation_finish_warning", "") or ""
                        )
                        tightened_finish_reason = str(
                            getattr(self, "video_copywriting_last_generation_finish_reason", "") or ""
                        ).strip().lower()
                        raw_tightened_result = str(tightened_result or "")
                        tightened_complete = (
                            raw_tightened_result.rstrip().endswith(
                                VIDEO_COPYWRITING_LONG_FORM_SEGMENT_COMPLETE_SENTINEL
                            )
                            or tightened_finish_reason
                            in {
                                "stop",
                                "stop_sequence",
                                "end_turn",
                                "completed",
                                "complete",
                                "finished",
                                "finish",
                                "eos",
                                "success",
                            }
                        )
                        if (
                            not tightened_complete
                            or re.search(
                                r"(?:finish_reason\s*=\s*length|输出上限)",
                                tightened_warning,
                                flags=re.I,
                            )
                        ):
                            retry_reason = (
                                "完整片段经首次压缩后仍超长，二次事实不变定长压缩没有返回可验证的完成信号。"
                            )
                            break
                        tightened_segment = clean_video_copywriting_long_form_segment(tightened_result)
                        if hasattr(self, "clean_video_copywriting_model_output_boundary"):
                            tightened_segment = self.clean_video_copywriting_model_output_boundary(
                                tightened_segment
                            )
                        if not tightened_segment:
                            retry_reason = "完整片段经首次压缩后仍超长，二次事实不变定长压缩返回空正文。"
                            break
                        partial_segment = tightened_segment
                        candidate_model = tightened_model or candidate_model
                        assembled = merge_video_copywriting_long_form_segments(prefix, partial_segment)
                        assembled_chars = count_rules(assembled)
                        contribution_chars = max(0, assembled_chars - completed_chars)
                        self.append_backend_log(
                            f"超长正文片段 {segment_index + 1}/{segment_count} 已完成二次事实不变定长压缩："
                            f"{contribution_chars} 字，局部合同 {segment_min}-{segment_max} 字。"
                        )
                    if contribution_chars > segment_max:
                        # The writing model can systematically overshoot a target at
                        # the lower edge of the accepted range.  Permit one last,
                        # deletion-only pass before regenerating the event scope.  Its
                        # prompt target may sit below the delivery minimum only when
                        # the second pass already aimed at that minimum and still
                        # overshot; acceptance below remains strictly forbidden.
                        third_target = segment_min
                        if tightened_target <= segment_min:
                            observed_overshoot = max(
                                0,
                                contribution_chars - tightened_target,
                            )
                            third_target = max(
                                1,
                                min(
                                    segment_min - 1,
                                    int((segment_min + segment_max) / 2)
                                    - observed_overshoot,
                                ),
                            )
                        third_messages = (
                            self.build_video_copywriting_long_form_segment_compression_messages(
                                base_messages,
                                plan_item=plan[segment_index],
                                segment_index=segment_index,
                                segment_count=segment_count,
                                segment_text=partial_segment,
                                segment_target=third_target,
                                segment_min=segment_min,
                                segment_max=segment_max,
                                boundary_catalog=current_boundary_catalog,
                                previous_tail=previous_tail,
                                compression_round=3,
                                previous_compression_chars=contribution_chars,
                            )
                        )
                        third_contract = build_output_length_contract(
                            target_info={
                                "min": segment_min,
                                "target": third_target,
                                "max": segment_max,
                            },
                            task_kind="video_recognition_script_segment_generation",
                            source="video_copywriting_long_form_fact_locked_third_compression",
                            hard_stop=False,
                            structured_json=False,
                        )
                        third_request_budget = plan_video_copywriting_output_budget(
                            third_messages,
                            model=str((locked_model_candidates or [""])[0] or ""),
                            task_kind="video_recognition_script_segment_generation",
                            output_length_contract=(
                                third_contract.to_dict() if third_contract else None
                            ),
                            source="video_copywriting_long_form_fact_locked_third_compression",
                        )
                        try:
                            self.video_copywriting_last_generation_finish_warning = ""
                        except Exception:
                            pass
                        try:
                            third_result, third_model = (
                                self.call_video_copywriting_chat_with_candidates(
                                    ai,
                                    third_messages,
                                    locked_model_candidates,
                                    task_id,
                                    stage_label=(
                                        f"超长正文{segment_index + 1}/{segment_count}事实不变三次定长压缩"
                                    ),
                                    temperature=min(max(float(temperature or 0.0), 0.0), 0.2),
                                    top_p=top_p,
                                    seed=seed,
                                    max_tokens=third_request_budget.max_tokens,
                                    # The final deletion-only pass also owns a
                                    # fresh prompt/output budget.
                                    request_timeout=None,
                                    retries=0,
                                    retry_delays=(),
                                    on_stream_delta=compression_stream_delta,
                                    task_kind="video_recognition_script_segment_generation",
                                    output_length_contract=(
                                        third_contract.to_dict() if third_contract else None
                                    ),
                                )
                            )
                        except Exception as compression_error:
                            retry_reason = (
                                "完整片段经二次压缩后仍超长，三次事实不变定长压缩调用失败："
                                + str(compression_error)[:240]
                            )
                            self.append_backend_log(
                                f"超长正文片段 {segment_index + 1}/{segment_count} 三次定长压缩未完成；"
                                "当前超长正文不会进入检查点。",
                                level="WARN",
                            )
                            break
                        third_warning = str(
                            getattr(self, "video_copywriting_last_generation_finish_warning", "") or ""
                        )
                        third_finish_reason = str(
                            getattr(self, "video_copywriting_last_generation_finish_reason", "") or ""
                        ).strip().lower()
                        raw_third_result = str(third_result or "")
                        third_complete = (
                            raw_third_result.rstrip().endswith(
                                VIDEO_COPYWRITING_LONG_FORM_SEGMENT_COMPLETE_SENTINEL
                            )
                            or third_finish_reason
                            in {
                                "stop",
                                "stop_sequence",
                                "end_turn",
                                "completed",
                                "complete",
                                "finished",
                                "finish",
                                "eos",
                                "success",
                            }
                        )
                        if (
                            not third_complete
                            or re.search(
                                r"(?:finish_reason\s*=\s*length|输出上限)",
                                third_warning,
                                flags=re.I,
                            )
                        ):
                            retry_reason = (
                                "完整片段经二次压缩后仍超长，三次事实不变定长压缩没有返回可验证的完成信号。"
                            )
                            break
                        third_segment = clean_video_copywriting_long_form_segment(third_result)
                        if hasattr(self, "clean_video_copywriting_model_output_boundary"):
                            third_segment = self.clean_video_copywriting_model_output_boundary(
                                third_segment
                            )
                        if not third_segment:
                            retry_reason = "完整片段经二次压缩后仍超长，三次事实不变定长压缩返回空正文。"
                            break
                        partial_segment = third_segment
                        candidate_model = third_model or candidate_model
                        assembled = merge_video_copywriting_long_form_segments(prefix, partial_segment)
                        assembled_chars = count_rules(assembled)
                        contribution_chars = max(0, assembled_chars - completed_chars)
                        self.append_backend_log(
                            f"超长正文片段 {segment_index + 1}/{segment_count} 已完成三次事实不变定长压缩："
                            f"{contribution_chars} 字，局部合同 {segment_min}-{segment_max} 字。"
                        )
                    quality_ok, quality_reason = validate_video_copywriting_long_form_segment_quality(
                        partial_segment,
                        previous_text=prefix,
                    )
                    if not quality_ok:
                        retry_reason = (
                            "当前片段触发保守重复/灌水门禁："
                            + quality_reason
                            + " 必须由同一模型只重写当前事件范围，不得改用低质量模型或本地填字。"
                        )
                        self.append_backend_log(
                            f"超长正文片段 {segment_index + 1}/{segment_count} 未通过重复密度门禁；"
                            "当前文本不会进入检查点或合稿。",
                            level="WARN",
                        )
                        break
                    save_checkpoint(
                        in_progress_segment=partial_segment,
                        in_progress_index=segment_index,
                    )
                    future_count = segment_count - segment_index - 1
                    feasible = bool(
                        assembled_chars + future_count * counted_capacity >= global_min
                        and assembled_chars + future_count <= global_max
                    )
                    local_ok = segment_min <= contribution_chars <= segment_max
                    global_ok = not (
                        segment_index == segment_count - 1
                        and not (global_min <= assembled_chars <= global_max)
                    )
                    if local_ok and feasible and global_ok:
                        verification_batches = [
                            current_expected_event_ids[index : index + VIDEO_COPYWRITING_LONG_FORM_MAX_EVENTS_PER_VERIFIER_CALL]
                            for index in range(
                                0,
                                len(current_expected_event_ids),
                                VIDEO_COPYWRITING_LONG_FORM_MAX_EVENTS_PER_VERIFIER_CALL,
                            )
                        ]
                        combined_coverage = []
                        combined_state_delta = []
                        coverage_ok = True
                        coverage_reason = ""
                        try:
                            for batch_index, verification_event_ids in enumerate(verification_batches):
                                batch_continuity_ledger = apply_video_copywriting_long_form_continuity_delta(
                                    continuity_ledger,
                                    combined_state_delta,
                                )
                                verification_messages = (
                                    self.build_video_copywriting_long_form_coverage_verification_messages(
                                        base_messages,
                                        segment_text=partial_segment,
                                        expected_event_ids=verification_event_ids,
                                        allowed_event_ids=current_expected_event_ids,
                                        boundary_catalog=current_boundary_catalog,
                                        continuity_ledger=batch_continuity_ledger,
                                        previous_tail=previous_tail,
                                        collect_state_delta=True,
                                    )
                                )
                                verification_output_shape = {
                                    "ok": True,
                                    "order_ok": True,
                                    "continuity_ok": True,
                                    "out_of_scope_event_ids": [],
                                    "coverage": [
                                        {
                                            "event_id": str(event_id or ""),
                                            "quote": "",
                                            "start_offset": 0,
                                            "end_offset": 0,
                                        }
                                        for event_id in verification_event_ids
                                    ],
                                    # The verifier returns state changes for
                                    # this exact batch.  One live slot per
                                    # expected event is the request-shaped
                                    # baseline; the parser still accepts
                                    # every valid state record the model
                                    # supplies.
                                    "state_delta": [
                                        {
                                            "kind": "",
                                            "event_id": str(event_id or ""),
                                            "key": "",
                                            "summary": "",
                                            "quote": "",
                                            "start_offset": 0,
                                            "end_offset": 0,
                                        }
                                        for event_id in verification_event_ids
                                    ],
                                    "reason": "",
                                }
                                verification_request_budget = plan_video_copywriting_output_budget(
                                    verification_messages,
                                    model=str((locked_model_candidates or [""])[0] or ""),
                                    task_kind="video_recognition_script_segment_verification",
                                    output_shape=verification_output_shape,
                                    source="video_copywriting_long_form_coverage_verification",
                                )
                                raw_verification, _verification_model = (
                                    self.call_video_copywriting_chat_with_candidates(
                                        ai,
                                        verification_messages,
                                        locked_model_candidates,
                                        task_id,
                                        stage_label=(
                                            f"超长正文{segment_index + 1}/{segment_count}剧情覆盖核验"
                                            f" {batch_index + 1}/{len(verification_batches)}"
                                        ),
                                        temperature=0.0,
                                        top_p=1.0,
                                        seed=seed,
                                        max_tokens=verification_request_budget.max_tokens,
                                        # Coverage JSON grows with the event
                                        # batch; derive the wait from its live
                                        # prompt/output budget at transport.
                                        request_timeout=None,
                                        retries=0,
                                        retry_delays=(),
                                        task_kind="video_recognition_script_segment_verification",
                                        output_shape=verification_output_shape,
                                    )
                                )
                                batch_ok, batch_reason, batch_verification = (
                                    validate_video_copywriting_long_form_coverage_payload(
                                        raw_verification,
                                        partial_segment,
                                        verification_event_ids,
                                    )
                                )
                                if not batch_ok:
                                    coverage_ok = False
                                    coverage_reason = (
                                        f"第 {batch_index + 1}/{len(verification_batches)} 批：{batch_reason}"
                                    )
                                    break
                                combined_coverage.extend(batch_verification.get("coverage") or [])
                                combined_state_delta = apply_video_copywriting_long_form_continuity_delta(
                                    combined_state_delta,
                                    batch_verification.get("state_delta"),
                                )
                            if coverage_ok:
                                previous_coverage_end = 0
                                for record in combined_coverage:
                                    if int(record.get("start_offset") or 0) < previous_coverage_end:
                                        coverage_ok = False
                                        coverage_reason = "分批覆盖引用合并后出现跨批次倒序或重叠。"
                                        break
                                    previous_coverage_end = int(record.get("end_offset") or 0)
                            if coverage_ok:
                                normalized_verification = {
                                    "segment_sha256": hashlib.sha256(
                                        partial_segment.encode("utf-8", errors="ignore")
                                    ).hexdigest(),
                                    "expected_event_ids": list(current_expected_event_ids),
                                    "coverage": combined_coverage,
                                    "state_delta": combined_state_delta,
                                }
                            else:
                                normalized_verification = {}
                        except Exception as error:
                            coverage_ok = False
                            coverage_reason = "剧情覆盖核验调用失败：" + str(error)[:220]
                            normalized_verification = {}
                        if not coverage_ok:
                            retry_reason = (
                                "当前片段未通过 canonical 剧情覆盖与连续性核验："
                                + str(coverage_reason or "未知原因")[:300]
                                + " 必须由同一模型只重写当前范围。"
                            )
                            self.append_backend_log(
                                f"超长正文片段 {segment_index + 1}/{segment_count} 未通过剧情覆盖核验；"
                                "正文不会进入 accepted 检查点。",
                                level="WARN",
                            )
                            break
                        accepted = partial_segment
                        accepted_verification = normalized_verification
                        used_model = candidate_model or used_model
                        break
                    if contribution_chars < segment_min and continuation_round < 2:
                        retry_reason = (
                            f"当前片段已经保留约 {contribution_chars} 个有效字，仍差至少 {segment_min - contribution_chars} 字；"
                            "只续接本范围内尚未覆盖的动作、选择、直接后果和因果，不重写已有正文。"
                        )
                        self.append_backend_log(
                            f"超长正文片段 {segment_index + 1}/{segment_count} 完整返回但低于局部合同，"
                            "将由同一模型在同一事件范围内续接，已生成正文原样保留。",
                            level="WARN",
                        )
                        continue
                    retry_reason = (
                        f"上一尝试当前片段合并贡献约 {contribution_chars} 字，全稿约 {assembled_chars} 字；"
                        f"当前片段必须重写到 {segment_min}-{segment_max} 字"
                        + (f"，并让全稿落入 {global_min}-{global_max} 字" if segment_index == segment_count - 1 else "")
                        + "。不得复制上一尝试、重复已完成剧情或压缩事实。"
                    )
                    break
                if accepted or length_split_required:
                    break
                self.append_backend_log(
                    f"超长正文片段 {segment_index + 1}/{segment_count} 未达局部合同，准备只重写当前事件范围：{retry_reason}",
                    level="WARN",
                )
            if length_split_required:
                if len(plan) >= VIDEO_COPYWRITING_LONG_FORM_MAX_SEGMENTS:
                    raise RuntimeError(
                        "当前模型连续触发真实输出上限，且自然事件细分已达到安全段数上限；"
                        "已保留此前验收检查点，没有交付半截正文。"
                    )
                split_items = self.split_video_copywriting_long_form_plan_segment(
                    ai,
                    base_messages,
                    locked_model_candidates,
                    task_id,
                    plan_item=plan[segment_index],
                    segment_index=segment_index,
                    user_text=user_text,
                    request_timeout=request_timeout,
                    known_event_ids=known_event_ids,
                    boundary_catalog=verified_split_catalog_for_plan_item(plan[segment_index]),
                )
                plan[segment_index : segment_index + 1] = split_items
                remaining_plan = apply_video_copywriting_long_form_plan_budgets(
                    plan[segment_index:],
                    {
                        "target": max(len(plan) - segment_index, global_target - completed_chars),
                        "min": max(len(plan) - segment_index, global_min - completed_chars),
                        "max": max(len(plan) - segment_index, global_max - completed_chars),
                    },
                    display_allowance=allowance,
                )
                plan = plan[:segment_index] + remaining_plan
                for index, item in enumerate(plan):
                    item["index"] = index + 1
                save_checkpoint()
                if on_stream_delta:
                    on_stream_delta("", prefix)
                self.append_backend_log(
                    f"原第 {segment_index + 1} 个事件范围已细分为两个自然子范围；"
                    f"超长正文调整为 {len(plan)} 个片段，并从当前范围重新生成。"
                )
                continue
            if not accepted:
                raise RuntimeError(
                    f"超长正文第 {segment_index + 1}/{segment_count} 段未能满足 {segment_min}-{segment_max} 字合同；"
                    "已停止交付，未使用本地填充或截断。"
                    + ("最后一次拒绝原因：" + retry_reason[:260] if retry_reason else "")
                )
            plan[segment_index].pop("continuity_retry_reason", None)
            accepted_segments.append(accepted)
            accepted_verifications.append(dict(accepted_verification))
            continuity_ledger = apply_video_copywriting_long_form_continuity_delta(
                continuity_ledger,
                accepted_verification.get("state_delta"),
            )
            save_checkpoint()
            merged_preview = merge_all_video_copywriting_long_form_segments(accepted_segments)
            if on_stream_delta:
                on_stream_delta("", merged_preview)
            segment_index += 1

        final_text = merge_all_video_copywriting_long_form_segments(accepted_segments)
        repetition_ok, repetition_reason = validate_video_copywriting_long_form_final_repetition(final_text)
        if not repetition_ok:
            raise RuntimeError(
                "Long-form final script repetition gate failed: "
                + str(repetition_reason or "repeated prose detected")
            )
        if not is_video_copywriting_long_form_checkpoint_plan_valid(
            plan,
            known_event_ids=known_event_ids,
            scoped_request=scoped_request,
        ):
            raise RuntimeError(
                "超长正文最终 canonical 计划出现范围缺口、重叠或错序；"
                "已阻止把不连续合稿标记为正式成稿。"
            )
        final_expected_ids = [
            event_id
            for item in plan
            for event_id in video_copywriting_long_form_expected_event_ids(item, known_event_ids)
        ]
        final_verified_ids = [
            str(record.get("event_id") or "").strip()
            for verification in accepted_verifications
            for record in verification.get("coverage") or []
            if isinstance(record, dict)
        ]
        if final_verified_ids != final_expected_ids:
            raise RuntimeError(
                "超长正文最终 canonical 事件覆盖并集出现缺口、重复或错序；"
                "已阻止把不连续合稿标记为正式成稿。"
            )
        final_chars = count_rules(final_text)
        if not global_min <= final_chars <= global_max:
            raise RuntimeError(
                f"超长正文合并后约 {final_chars} 字，未落入用户合同 {global_min}-{global_max} 字；"
                "已阻止把不完整或机械裁剪稿标记为正式成稿。"
            )
        final_continuity_ok, final_continuity_reason, final_continuity = (
            self.verify_video_copywriting_long_form_final_continuity(
                ai,
                base_messages,
                locked_model_candidates,
                task_id,
                final_text=final_text,
                accepted_segments=accepted_segments,
                accepted_verifications=accepted_verifications,
                plan=plan,
                continuity_ledger=continuity_ledger,
                request_timeout=request_timeout,
                seed=seed,
                scoped_request=scoped_request,
            )
        )
        if not final_continuity_ok:
            problem_segment_index = _positive_int(
                final_continuity.get("first_problem_segment_index")
                if isinstance(final_continuity, dict)
                else 0
            )
            rewrite_round = max(0, int(_final_continuity_rewrite_round or 0))
            if 1 <= problem_segment_index <= len(plan) and rewrite_round < 2:
                cutoff = problem_segment_index - 1
                accepted_segments = accepted_segments[:cutoff]
                accepted_verifications = accepted_verifications[:cutoff]
                continuity_ledger = []
                for verification in accepted_verifications:
                    continuity_ledger = apply_video_copywriting_long_form_continuity_delta(
                        continuity_ledger,
                        verification.get("state_delta"),
                    )
                plan[cutoff]["continuity_retry_reason"] = (
                    "同模型全稿连续性核验发现该段或其承接存在问题："
                    + str(final_continuity_reason or "未知问题")[:420]
                    + "。必须在当前 canonical 范围内重写并修正人物状态、事实、伏笔和因果承接，"
                    "不得改写已保留的前序正文或抢写后续范围。"
                )
                save_checkpoint()
                if on_stream_delta:
                    on_stream_delta("", merge_all_video_copywriting_long_form_segments(accepted_segments))
                self.append_backend_log(
                    f"全稿连续性核验拒绝当前合稿；将从第 {problem_segment_index}/{len(plan)} 段起由同一模型重写，"
                    "此前已验收正文和完整证据保持不变。",
                    level="WARN",
                )
                return self.generate_video_copywriting_segmented_long_form(
                    ai,
                    base_messages,
                    locked_model_candidates,
                    task_id,
                    user_text=user_text,
                    target_info=target_info,
                    display_allowance=display_allowance,
                    required_max_tokens=required_max_tokens,
                    request_timeout=request_timeout,
                    temperature=temperature,
                    top_p=top_p,
                    seed=seed,
                    on_stream_delta=on_stream_delta,
                    _final_continuity_rewrite_round=rewrite_round + 1,
                )
            raise RuntimeError(
                "超长正文未通过同模型全稿连续性验收；已保留逐段检查点，但不会交付可能前后矛盾的正文。"
                + ("原因：" + str(final_continuity_reason)[:420] if final_continuity_reason else "")
            )
        active_context = getattr(self, "video_copywriting_active_chat_context", {})
        active_context = active_context if isinstance(active_context, dict) else {}
        if callable(active_context.get("long_form_checkpoint_callback")):
            # The bridge still has to persist the exact validated text and mark
            # the job done.  Keep the resumable checkpoint until that external
            # publication transaction succeeds.
            active_context["long_form_pending_publish_signature"] = checkpoint_signature
            self.video_copywriting_active_chat_context = active_context
            self.video_copywriting_long_form_pending_publish_signature = checkpoint_signature
        else:
            self.clear_video_copywriting_long_form_checkpoint(checkpoint_signature)
        self.append_backend_log(
            f"超长正文连续交付完成：同一模型 {len(plan)} 个连续片段，合并后约 {final_chars} 字；"
            "完整识别证据、用户合同和生成参数保持不变；跨 canonical 片段不本地删句，"
            "仅在同一片段续接时移除完全相同的传输重放行。"
        )
        return final_text, used_model


__all__ = [
    "VIDEO_COPYWRITING_LONG_FORM_SEGMENT_COMPLETE_SENTINEL",
    "VideoCopywritingLongFormDeliveryMixin",
    "adapt_video_copywriting_default_target_info_to_evidence",
    "apply_video_copywriting_long_form_plan_budgets",
    "build_video_copywriting_long_form_alignment_arcs",
    "build_video_copywriting_long_form_boundary_catalog_sha256",
    "build_video_copywriting_long_form_checkpoint_signature",
    "build_video_copywriting_long_form_evidence_beat_arcs",
    "build_video_copywriting_long_form_fallback_plan",
    "build_video_copywriting_long_form_segment_budgets",
    "build_video_copywriting_long_form_segment_spans",
    "build_video_copywriting_long_form_timestamp_evidence_arcs",
    "canonical_video_copywriting_long_form_alignment_event_id",
    "clean_video_copywriting_long_form_segment",
    "expand_video_copywriting_long_form_arcs_to_natural_beats",
    "estimate_video_copywriting_default_target_capacity",
    "extract_video_copywriting_long_form_story_arcs",
    "is_video_copywriting_long_form_checkpoint_plan_valid",
    "is_video_copywriting_long_form_plan_payload_valid",
    "is_video_copywriting_long_form_split_within_parent",
    "merge_all_video_copywriting_long_form_segments",
    "merge_video_copywriting_long_form_segments",
    "normalize_video_copywriting_long_form_target_range",
    "normalize_video_copywriting_long_form_plan",
    "normalize_video_copywriting_long_form_story_arcs",
    "resolve_video_copywriting_long_form_segment_count",
    "split_video_copywriting_long_form_scope_at_natural_boundary",
    "split_video_copywriting_long_form_event_range",
    "split_video_copywriting_long_form_verified_time_range",
    "video_copywriting_long_form_target_chars",
    "video_copywriting_long_form_counted_capacity",
    "video_copywriting_long_form_segment_output_token_budget",
    "validate_video_copywriting_long_form_segment_quality",
    "validate_video_copywriting_long_form_final_repetition",
    "validate_video_copywriting_long_form_final_continuity_payload",
    "validate_video_copywriting_long_form_evidence_density",
]
