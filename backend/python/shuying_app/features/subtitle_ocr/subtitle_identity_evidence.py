# -*- coding: utf-8 -*-
"""Deterministic, bounded visual evidence manifests for subtitle identities.

This module deliberately does not decode video or run recognition.  It turns
already-aligned diarization and subtitle rows into a compact frame-extraction
plan.  FFmpeg callers can materialize the returned absolute ``framePath``
values with one frame per representative timestamp.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any, Iterable, Sequence

from .subtitle_identity_catalog import (
    EXPLICIT_SUBTITLE_IDENTITY_LABELS,
    LOW_INFORMATION_SUBTITLE_IDENTITY_LABELS,
)


SUBTITLE_IDENTITY_EVIDENCE_VERSION = "subtitle-identity-evidence-v3"
DEFAULT_CONTIGUOUS_GAP_SECONDS = 1.0
DEFAULT_MAX_GROUPS_PER_SPEAKER = 3
# A subtitle run can span a hard cut or a reaction shot even when diarization
# keeps the same voice cluster.  Keep each visual evidence group short enough
# that its representative frames normally belong to one shot.  This is a
# grouping boundary only; subtitle rows and their original timings remain
# unchanged in the manifest.
DEFAULT_MAX_GROUP_DURATION_SECONDS = 4.0
MAX_REPRESENTATIVE_FRAMES = 3
DEFAULT_IDENTITY_DECISION_BOUNDARY_GUARD_SECONDS = 0.08
MAX_IDENTITY_DECISION_BOUNDARY_GUARD_SECONDS = 0.40
IDENTITY_DECISION_BOUNDARY_GUARD_RATIO = 0.10
IDENTITY_DECISION_FRAME_POLICY = "interior-boundary-guard-v1"
DEFAULT_LOCAL_CONTEXT_RADIUS_SECONDS = 8.0
MAX_LOCAL_CONTEXT_ROWS = 8
MAX_LOCAL_CONTEXT_CHARACTERS = 720
MAX_LOCAL_ROLE_CANDIDATES = 8
MIN_LOCAL_ROLE_CANDIDATE_OCCURRENCES = 2

_TIMESTAMP_RE = re.compile(r"(?P<value>\d{1,2}:\d{2}(?::\d{2})?(?:[,.]\d{1,3})?)")
_LOCAL_ROLE_MARKER_RE = re.compile(r"^[\[【]\s*([^\]】\r\n]{1,40})\s*[\]】]")
_LOCAL_ROLE_NAME_RE = re.compile(r"[\u3400-\u9fff·]{2,16}$")
_LOCAL_ROLE_TITLE_SUFFIXES = (
    "老师",
    "警官",
    "队长",
    "主任",
    "医生",
    "师傅",
    "老板",
    "先生",
    "女士",
    "哥",
    "姐",
    "总",
)
_LOCAL_GENERIC_ROLE_CANDIDATES = frozenset(
    {
        "观众",
        "队员",
        "声音",
        "大哥",
        "大姐",
        "表哥",
        "表姐",
        "老哥",
        "老姐",
    }
) | frozenset(EXPLICIT_SUBTITLE_IDENTITY_LABELS) | LOW_INFORMATION_SUBTITLE_IDENTITY_LABELS
_LOCAL_ROLE_FIELD_KEYS = (
    "roleName",
    "role_name",
    "characterName",
    "character_name",
    "character",
    "role",
    "identity",
    "speakerName",
    "speaker_name",
)


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _timestamp_seconds(value: Any) -> float | None:
    numeric = _as_float(value)
    if numeric is not None:
        return max(numeric, 0.0)
    text = str(value or "").strip().replace(",", ".")
    parts = text.split(":")
    try:
        if len(parts) == 2:
            return max(int(parts[0]) * 60.0 + float(parts[1]), 0.0)
        if len(parts) == 3:
            return max(int(parts[0]) * 3600.0 + int(parts[1]) * 60.0 + float(parts[2]), 0.0)
    except (TypeError, ValueError):
        return None
    return None


def _range_from_value(value: Any) -> tuple[float, float] | None:
    matches = list(_TIMESTAMP_RE.finditer(str(value or "")))
    if len(matches) < 2:
        return None
    start = _timestamp_seconds(matches[0].group("value"))
    end = _timestamp_seconds(matches[1].group("value"))
    if start is None or end is None:
        return None
    return start, max(end, start)


def _row_range(row: dict[str, Any], evidence: dict[str, Any]) -> tuple[float, float] | None:
    for source in (row, evidence):
        start = _timestamp_seconds(source.get("start", source.get("startSeconds")))
        end = _timestamp_seconds(source.get("end", source.get("endSeconds")))
        if start is not None and end is not None:
            return start, max(end, start)
        for key in ("time", "prefix", "raw", "timedText", "range"):
            parsed = _range_from_value(source.get(key))
            if parsed:
                return parsed
    return None


def _row_text(row: dict[str, Any]) -> str:
    for key in ("body", "text", "original_text", "originalText", "subtitle"):
        text = str(row.get(key) or "").strip()
        if text:
            return re.sub(r"\s+", " ", text)
    return ""


def _normalise_local_role_candidate(value: Any) -> str:
    """Return a conservative, human-readable named-role hint or an empty string."""

    candidate = str(value or "").strip().strip("[]【】 ")
    candidate = re.sub(r"\s+", "", candidate)
    if not _LOCAL_ROLE_NAME_RE.fullmatch(candidate):
        return ""
    if candidate in _LOCAL_GENERIC_ROLE_CANDIDATES:
        return ""
    if re.fullmatch(r"(?:speaker|spk|声纹|说话人|人物|角色)[_-]?\d{0,3}", candidate, flags=re.IGNORECASE):
        return ""
    return candidate


def _local_role_mentions(row: dict[str, Any], text: str) -> list[str]:
    """Extract only source-backed role-name *hints* from one local subtitle row.

    A title-form hint such as ``琛哥`` is intentionally accepted only after it
    repeats in the bounded temporal window.  This avoids promoting arbitrary
    words in a single OCR row to a visual identity candidate.
    """

    mentions: list[str] = []
    sources = [row]
    speaker_evidence = row.get("speakerEvidence")
    if isinstance(speaker_evidence, dict):
        sources.append(speaker_evidence)
    for source in sources:
        for key in _LOCAL_ROLE_FIELD_KEYS:
            candidate = _normalise_local_role_candidate(source.get(key))
            if candidate:
                mentions.append(candidate)

    marker = _LOCAL_ROLE_MARKER_RE.match(text)
    if marker:
        candidate = _normalise_local_role_candidate(marker.group(1))
        if candidate:
            mentions.append(candidate)

    for suffix in _LOCAL_ROLE_TITLE_SUFFIXES:
        search_at = 0
        while True:
            suffix_at = text.find(suffix, search_at)
            if suffix_at < 0:
                break
            if suffix_at > 0:
                candidate = _normalise_local_role_candidate(text[suffix_at - 1] + suffix)
                if candidate:
                    mentions.append(candidate)
            search_at = suffix_at + len(suffix)
    return mentions


def _subtitle_context_rows(timed_rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep all timed subtitle rows, including narration, for read-only context."""

    context_rows: list[dict[str, Any]] = []
    for row_index, raw_row in enumerate(timed_rows or []):
        if not isinstance(raw_row, dict):
            continue
        row = dict(raw_row)
        time_range = _row_range(row, {})
        text = _row_text(row)
        if not time_range or not text:
            continue
        start, end = time_range
        context_rows.append(
            {
                "rowIndex": row_index + 1,
                "start": round(start, 3),
                "end": round(end, 3),
                "text": text,
                "source": row,
            }
        )
    return sorted(context_rows, key=lambda item: (item["start"], item["end"], item["rowIndex"]))


def _temporal_distance_to_group(row: dict[str, Any], group: dict[str, Any]) -> float:
    if row["end"] < group["start"]:
        return round(group["start"] - row["end"], 3)
    if row["start"] > group["end"]:
        return round(row["start"] - group["end"], 3)
    return 0.0


def _group_local_context(
    group: dict[str, Any],
    context_rows: Sequence[dict[str, Any]],
    *,
    radius_seconds: float = DEFAULT_LOCAL_CONTEXT_RADIUS_SECONDS,
    allow_single_role_candidate: bool = False,
) -> tuple[str, list[str]]:
    """Build deterministic, complete-row context around one visual clip.

    The context deliberately retains narrator rows as read-only grounding.  It
    never changes the candidate clip rows or makes narration eligible for
    identity marking.
    """

    radius = _as_float(radius_seconds)
    radius = DEFAULT_LOCAL_CONTEXT_RADIUS_SECONDS if radius is None or radius < 0 else radius
    window_start = group["start"] - radius
    window_end = group["end"] + radius
    nearby = [
        item
        for item in context_rows
        if item["end"] >= window_start and item["start"] <= window_end
    ]
    group_centre = (group["start"] + group["end"]) / 2.0
    selected = sorted(
        nearby,
        key=lambda item: (
            _temporal_distance_to_group(item, group),
            abs(((item["start"] + item["end"]) / 2.0) - group_centre),
            item["rowIndex"],
        ),
    )[:MAX_LOCAL_CONTEXT_ROWS]
    selected.sort(key=lambda item: (item["start"], item["end"], item["rowIndex"]))

    used_rows: list[dict[str, Any]] = []
    context_lines: list[str] = []
    context_size = 0
    for item in selected:
        line = f"[{item['start']:.3f}-{item['end']:.3f}] {item['text']}"
        line_size = len(line) + (1 if context_lines else 0)
        if context_size + line_size > MAX_LOCAL_CONTEXT_CHARACTERS:
            continue
        context_lines.append(line)
        used_rows.append(item)
        context_size += line_size

    counts: dict[str, int] = {}
    first_seen: dict[str, int] = {}
    for item in used_rows:
        for candidate in dict.fromkeys(_local_role_mentions(item["source"], item["text"])):
            counts[candidate] = counts.get(candidate, 0) + 1
            first_seen.setdefault(candidate, item["rowIndex"])
    minimum_occurrences = 1 if allow_single_role_candidate else MIN_LOCAL_ROLE_CANDIDATE_OCCURRENCES
    candidates = [
        candidate
        for candidate, count in sorted(
            counts.items(),
            key=lambda item: (-item[1], first_seen[item[0]], item[0]),
        )
        if count >= minimum_occurrences
    ][:MAX_LOCAL_ROLE_CANDIDATES]
    return "\n".join(context_lines), candidates


def _truthy(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().casefold() in {"1", "true", "yes", "on"}
    return bool(value)


def _evidence_rows(diarized_speaker_evidence: Any) -> list[dict[str, Any]]:
    if isinstance(diarized_speaker_evidence, dict):
        for key in ("rows", "rowEvidence", "row_evidence", "evidence"):
            candidate = diarized_speaker_evidence.get(key)
            if isinstance(candidate, Sequence) and not isinstance(candidate, (str, bytes)):
                return [dict(item) if isinstance(item, dict) else {} for item in candidate]
        return []
    if isinstance(diarized_speaker_evidence, Sequence) and not isinstance(diarized_speaker_evidence, (str, bytes)):
        return [dict(item) if isinstance(item, dict) else {} for item in diarized_speaker_evidence]
    return []


def _aligned_candidates(
    timed_rows: Iterable[dict[str, Any]],
    diarized_speaker_evidence: Any,
) -> list[dict[str, Any]]:
    evidence_rows = _evidence_rows(diarized_speaker_evidence)
    candidates: list[dict[str, Any]] = []
    for row_index, raw_row in enumerate(timed_rows or []):
        if not isinstance(raw_row, dict):
            continue
        row = dict(raw_row)
        evidence = evidence_rows[row_index] if row_index < len(evidence_rows) else {}
        forced_visual_identity = bool(
            _truthy(row.get("requiresVisualIdentity"))
            or _truthy(row.get("forceVisualIdentity"))
            or _truthy(evidence.get("requiresVisualIdentity"))
            or _truthy(evidence.get("forceVisualIdentity"))
        )
        guarded_by_narration = _truthy(row.get("narrationGuard")) or _truthy(evidence.get("narrationGuard"))
        if guarded_by_narration and not forced_visual_identity:
            continue
        if _truthy(evidence.get("mixedSpeakers")) and not forced_visual_identity:
            continue
        speaker_id = str(
            evidence.get("speakerId")
            or evidence.get("speaker_id")
            or evidence.get("speaker")
            or ""
        ).strip()
        if not speaker_id and forced_visual_identity:
            role_key = str(
                row.get("dialogueRoleKey")
                or evidence.get("dialogueRoleKey")
                or ""
            ).strip()
            speaker_id = role_key if role_key.startswith("line_") else f"visual_row_{row_index + 1:03d}"
        if not speaker_id:
            continue
        time_range = _row_range(row, evidence)
        text = _row_text(row)
        if not time_range or not text:
            continue
        start, end = time_range
        speaker_label = str(
            evidence.get("speakerLabel")
            or evidence.get("speaker_label")
            or evidence.get("speakerName")
            or speaker_id
        ).strip() or speaker_id
        candidates.append(
            {
                "rowIndex": row_index + 1,
                "start": round(start, 3),
                "end": round(end, 3),
                "text": text,
                "speakerId": speaker_id,
                "speakerLabel": speaker_label,
                "requiresVisualIdentity": _truthy(row.get("requiresVisualIdentity")),
                "forceVisualIdentity": _truthy(row.get("forceVisualIdentity")),
            }
        )
    return sorted(candidates, key=lambda item: (item["start"], item["end"], item["rowIndex"]))


def group_subtitle_identity_candidates(
    candidates: Sequence[dict[str, Any]],
    *,
    contiguous_gap_seconds: float = DEFAULT_CONTIGUOUS_GAP_SECONDS,
    max_group_duration_seconds: float = DEFAULT_MAX_GROUP_DURATION_SECONDS,
) -> list[dict[str, Any]]:
    """Group adjacent rows only when the same diarized speaker continues."""

    gap = _as_float(contiguous_gap_seconds)
    gap = DEFAULT_CONTIGUOUS_GAP_SECONDS if gap is None or gap < 0 else gap
    max_duration = _as_float(max_group_duration_seconds)
    max_duration = (
        DEFAULT_MAX_GROUP_DURATION_SECONDS
        if max_duration is None or max_duration <= 0
        else max_duration
    )
    groups: list[dict[str, Any]] = []
    for candidate in sorted(candidates or [], key=lambda item: (item["start"], item["end"], item["rowIndex"])):
        if (
            groups
            and groups[-1]["speakerId"] == candidate["speakerId"]
            and not candidate.get("requiresVisualIdentity")
            and not candidate.get("forceVisualIdentity")
            and not any(row.get("requiresVisualIdentity") for row in groups[-1]["rows"])
            and not any(row.get("forceVisualIdentity") for row in groups[-1]["rows"])
            and candidate["start"] <= groups[-1]["end"] + gap
            and candidate["end"] - groups[-1]["start"] <= max_duration
        ):
            group = groups[-1]
            group["end"] = max(group["end"], candidate["end"])
            group["rows"].append(dict(candidate))
            continue
        groups.append(
            {
                "speakerId": candidate["speakerId"],
                "speakerLabel": candidate["speakerLabel"],
                "start": candidate["start"],
                "end": candidate["end"],
                "rows": [dict(candidate)],
            }
        )
    return groups


def _group_force_visual_identity(group: dict[str, Any], source_rows: Sequence[dict[str, Any]]) -> bool:
    return any(
        _truthy(source_rows[row["rowIndex"] - 1].get("forceVisualIdentity"))
        for row in group.get("rows") or []
        if 0 < int(row.get("rowIndex") or 0) <= len(source_rows)
    )


def _spread_sample_groups(groups: Sequence[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    if len(groups) <= limit:
        return [dict(item) for item in groups]
    if limit <= 1:
        return [dict(groups[0])]
    selected_indexes = {
        round(index * (len(groups) - 1) / (limit - 1))
        for index in range(limit)
    }
    return [dict(groups[index]) for index in sorted(selected_indexes)]


def sample_subtitle_identity_groups_per_speaker(
    groups: Sequence[dict[str, Any]],
    source_rows: Sequence[dict[str, Any]],
    *,
    max_groups_per_speaker: int = DEFAULT_MAX_GROUPS_PER_SPEAKER,
    expanded_speaker_ids: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    """Keep a bounded, timeline-spread identity evidence sample per speaker.

    Mixed diarization clusters are explicitly marked by the bridge and must
    expose every visual group.  A fixed three-shot sample can skip the one
    cut where a second actor speaks through the same voice bucket.
    """

    limit = max(1, int(max_groups_per_speaker or DEFAULT_MAX_GROUPS_PER_SPEAKER))
    expanded_ids = {
        str(value or "").strip()
        for value in (expanded_speaker_ids or ())
        if str(value or "").strip()
    }
    grouped: dict[str, list[dict[str, Any]]] = {}
    order: list[str] = []
    for group in groups or []:
        speaker_id = str(group.get("speakerId") or "").strip()
        if not speaker_id:
            continue
        if speaker_id not in grouped:
            grouped[speaker_id] = []
            order.append(speaker_id)
        grouped[speaker_id].append(dict(group))

    sampled: list[dict[str, Any]] = []
    for speaker_id in order:
        speaker_groups = sorted(grouped[speaker_id], key=lambda item: (item["start"], item["end"]))
        speaker_limit = (
            len(speaker_groups)
            if speaker_id in expanded_ids
            else limit
        )
        forced = [
            group
            for group in speaker_groups
            if _group_force_visual_identity(group, source_rows)
        ]
        normal = [
            group
            for group in speaker_groups
            if not _group_force_visual_identity(group, source_rows)
        ]
        selected = _spread_sample_groups(forced, speaker_limit)
        remaining_limit = max(speaker_limit - len(selected), 0)
        if remaining_limit > 0:
            selected.extend(_spread_sample_groups(normal, remaining_limit))
        elif not selected:
            selected.extend(_spread_sample_groups(normal, speaker_limit))
        selected_ids = {
            (group["start"], group["end"], tuple(row["rowIndex"] for row in group.get("rows") or []))
            for group in selected
        }
        for group in speaker_groups:
            group_key = (group["start"], group["end"], tuple(row["rowIndex"] for row in group.get("rows") or []))
            if group_key not in selected_ids:
                continue
            sampled_group = dict(group)
            sampled_group["speakerGroupCount"] = len(speaker_groups)
            sampled_group["speakerSampledGroupCount"] = len(selected_ids)
            sampled_group["speakerSamplingPolicy"] = "spread-per-speaker-v1"
            sampled.append(sampled_group)
    return sorted(sampled, key=lambda item: (item["start"], item["end"], item.get("speakerId", "")))


def representative_timestamps(start: float, end: float, *, maximum: int = MAX_REPRESENTATIVE_FRAMES) -> list[float]:
    """Return at most three stable endpoint/centre timestamps for one clip."""

    limit = max(1, min(int(maximum or 1), MAX_REPRESENTATIVE_FRAMES))
    start = max(float(start), 0.0)
    end = max(float(end), start)
    centre = (start + end) / 2.0
    values = [centre] if limit == 1 else [start, end] if limit == 2 else [start, centre, end]
    result: list[float] = []
    for value in values:
        rounded = round(value, 3)
        if rounded not in result:
            result.append(rounded)
    return result


def identity_decision_window(start: float, end: float) -> dict[str, float | str]:
    """Return the shot-safe interior window used for visual identity decisions.

    Subtitle timing is evidence coverage, not a promise that the exact first
    or last presentation frame still belongs to the speaker's shot.  A hard
    cut commonly occurs at a subtitle end, so the decision window keeps a
    bounded, duration-aware guard on both sides.  The original range remains
    in the manifest for audit/coverage; only the image-selection consumer uses
    this interior window.
    """

    clip_start = max(float(start), 0.0)
    clip_end = max(float(end), clip_start)
    duration = clip_end - clip_start
    if duration <= 0.0:
        return {
            "policy": IDENTITY_DECISION_FRAME_POLICY,
            "clipStartSeconds": round(clip_start, 3),
            "clipEndSeconds": round(clip_end, 3),
            "startSeconds": round(clip_start, 3),
            "endSeconds": round(clip_end, 3),
            "boundaryGuardSeconds": 0.0,
        }
    guard = min(
        MAX_IDENTITY_DECISION_BOUNDARY_GUARD_SECONDS,
        max(DEFAULT_IDENTITY_DECISION_BOUNDARY_GUARD_SECONDS, duration * IDENTITY_DECISION_BOUNDARY_GUARD_RATIO),
        duration * 0.25,
    )
    interior_start = clip_start + guard
    interior_end = clip_end - guard
    return {
        "policy": IDENTITY_DECISION_FRAME_POLICY,
        "clipStartSeconds": round(clip_start, 3),
        "clipEndSeconds": round(clip_end, 3),
        "startSeconds": round(interior_start, 3),
        "endSeconds": round(interior_end, 3),
        "boundaryGuardSeconds": round(guard, 3),
    }


def identity_decision_timestamps(start: float, end: float, *, maximum: int = MAX_REPRESENTATIVE_FRAMES) -> list[float]:
    """Sample visual role-decision frames strictly inside the clip boundaries."""

    window = identity_decision_window(start, end)
    return representative_timestamps(
        float(window["startSeconds"]),
        float(window["endSeconds"]),
        maximum=maximum,
    )


def _frame_records(
    frame_root: Path,
    clip_id: str,
    timestamps: Sequence[float],
    suffix: str,
    *,
    identity_decision_eligible: bool,
) -> list[dict[str, Any]]:
    purpose = "identity_decision" if identity_decision_eligible else "range_coverage"
    return [
        {
            "timestampSeconds": timestamp,
            "framePath": str(
                (frame_root / f"{clip_id}_{frame_index + 1:02d}_{int(round(timestamp * 1000)):010d}{suffix}").resolve()
            ),
            "samplingPurpose": purpose,
            "identityDecisionEligible": identity_decision_eligible,
        }
        for frame_index, timestamp in enumerate(timestamps)
    ]


def _stable_clip_id(group: dict[str, Any]) -> str:
    identity = {
        "version": SUBTITLE_IDENTITY_EVIDENCE_VERSION,
        "speakerId": group["speakerId"],
        "startMilliseconds": int(round(float(group["start"]) * 1000)),
        "endMilliseconds": int(round(float(group["end"]) * 1000)),
        "rows": [
            {
                "rowIndex": int(row["rowIndex"]),
                "startMilliseconds": int(round(float(row["start"]) * 1000)),
                "endMilliseconds": int(round(float(row["end"]) * 1000)),
                "text": row["text"],
            }
            for row in group["rows"]
        ],
    }
    encoded = json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"identity-{hashlib.sha256(encoded).hexdigest()[:16]}"


def build_subtitle_identity_evidence_manifests(
    timed_rows: Iterable[dict[str, Any]],
    diarized_speaker_evidence: Any,
    frame_directory: str | Path,
    *,
    contiguous_gap_seconds: float = DEFAULT_CONTIGUOUS_GAP_SECONDS,
    max_group_duration_seconds: float = DEFAULT_MAX_GROUP_DURATION_SECONDS,
    max_groups_per_speaker: int = DEFAULT_MAX_GROUPS_PER_SPEAKER,
    max_representative_frames: int = MAX_REPRESENTATIVE_FRAMES,
    frame_extension: str = ".jpg",
) -> list[dict[str, Any]]:
    """Build deterministic manifests for bounded FFmpeg frame extraction.

    ``frame_directory`` is resolved eagerly, so every manifest path is
    absolute even before a caller creates the frames.  The clip identifier is
    based only on speaker/timing/text evidence, never the local output folder.
    """

    suffix = str(frame_extension or ".jpg")
    if not suffix.startswith("."):
        suffix = f".{suffix}"
    frame_root = Path(frame_directory).expanduser().resolve()
    source_rows = [dict(item) if isinstance(item, dict) else {} for item in (timed_rows or [])]
    candidates = _aligned_candidates(source_rows, diarized_speaker_evidence)
    context_rows = _subtitle_context_rows(source_rows)
    all_groups = group_subtitle_identity_candidates(
        candidates,
        contiguous_gap_seconds=contiguous_gap_seconds,
        max_group_duration_seconds=max_group_duration_seconds,
    )
    expanded_speaker_ids = {
        str(candidate.get("speakerId") or "").strip()
        for candidate in candidates
        if (
            str(candidate.get("speakerId") or "").strip()
            and 0 < int(candidate.get("rowIndex") or 0) <= len(source_rows)
            and (
                _truthy(source_rows[int(candidate["rowIndex"]) - 1].get("expandVisualIdentityGroups"))
                or _truthy(source_rows[int(candidate["rowIndex"]) - 1].get("requiresVisualIdentity"))
                or _truthy(source_rows[int(candidate["rowIndex"]) - 1].get("forceVisualIdentity"))
            )
        )
    }
    manifests: list[dict[str, Any]] = []
    for group in sample_subtitle_identity_groups_per_speaker(
        all_groups,
        source_rows,
        max_groups_per_speaker=max_groups_per_speaker,
        expanded_speaker_ids=expanded_speaker_ids,
    ):
        clip_id = _stable_clip_id(group)
        coverage_timestamps = representative_timestamps(
            group["start"],
            group["end"],
            maximum=max_representative_frames,
        )
        decision_window = identity_decision_window(group["start"], group["end"])
        decision_timestamps = identity_decision_timestamps(
            group["start"],
            group["end"],
            maximum=max_representative_frames,
        )
        coverage_frames = _frame_records(
            frame_root,
            clip_id,
            coverage_timestamps,
            suffix,
            identity_decision_eligible=False,
        )
        decision_frames = _frame_records(
            frame_root,
            clip_id,
            decision_timestamps,
            suffix,
            identity_decision_eligible=True,
        )
        rows = [
            {
                "rowIndex": row["rowIndex"],
                "startSeconds": row["start"],
                "endSeconds": row["end"],
                "text": row["text"],
            }
            for row in group["rows"]
        ]
        requires_visual_identity = any(
            _truthy(source_rows[row["rowIndex"] - 1].get("requiresVisualIdentity"))
            for row in group["rows"]
            if 0 < row["rowIndex"] <= len(source_rows)
        )
        force_visual_identity = requires_visual_identity or any(
            _truthy(source_rows[row["rowIndex"] - 1].get("forceVisualIdentity"))
            for row in group["rows"]
            if 0 < row["rowIndex"] <= len(source_rows)
        )
        local_context, local_role_candidates = _group_local_context(
            group,
            context_rows,
            allow_single_role_candidate=force_visual_identity,
        )
        manifests.append(
            {
                "version": SUBTITLE_IDENTITY_EVIDENCE_VERSION,
                "clipId": clip_id,
                "forceVisualIdentity": force_visual_identity,
                "requiresVisualIdentity": requires_visual_identity,
                "speakerGroupCount": int(group.get("speakerGroupCount") or 1),
                "speakerSampledGroupCount": int(group.get("speakerSampledGroupCount") or 1),
                "speakerSamplingPolicy": str(group.get("speakerSamplingPolicy") or "spread-per-speaker-v1"),
                "speaker": {"id": group["speakerId"], "label": group["speakerLabel"]},
                "range": {"startSeconds": group["start"], "endSeconds": group["end"]},
                "text": "\n".join(row["text"] for row in rows),
                "subtitleRows": rows,
                "localContext": local_context,
                "localRoleCandidates": local_role_candidates,
                "frameDirectory": str(frame_root),
                # Keep the range endpoints as traceable coverage evidence.
                # Contact sheets use the separately labelled decision frames,
                # preventing an adjacent-shot boundary image from supplying a
                # role name for this speaker.
                "representativeFrames": coverage_frames,
                "framePaths": [frame["framePath"] for frame in coverage_frames],
                "identityDecisionWindow": decision_window,
                "identityDecisionFrames": decision_frames,
            }
        )
    return manifests


__all__ = [
    "DEFAULT_CONTIGUOUS_GAP_SECONDS",
    "DEFAULT_MAX_GROUPS_PER_SPEAKER",
    "DEFAULT_MAX_GROUP_DURATION_SECONDS",
    "DEFAULT_IDENTITY_DECISION_BOUNDARY_GUARD_SECONDS",
    "IDENTITY_DECISION_FRAME_POLICY",
    "MAX_REPRESENTATIVE_FRAMES",
    "SUBTITLE_IDENTITY_EVIDENCE_VERSION",
    "build_subtitle_identity_evidence_manifests",
    "group_subtitle_identity_candidates",
    "identity_decision_timestamps",
    "identity_decision_window",
    "representative_timestamps",
    "sample_subtitle_identity_groups_per_speaker",
]
