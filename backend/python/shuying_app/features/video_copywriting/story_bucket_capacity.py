# -*- coding: utf-8 -*-
"""Shared capacity contract for one story-bucket recognition response."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any


STORY_BUCKET_RECOGNITION_TASK_KIND = "video_copywriting_recognition_batch"
STORY_BUCKET_OUTPUT_ENVELOPE_CHARS = 256
STORY_BUCKET_ITEM_ENVELOPE_CHARS = 160


def _positive_int(value: Any) -> int:
    try:
        return max(int(float(value or 0)), 0)
    except (TypeError, ValueError):
        return 0


def story_bucket_duration_seconds(item: Any) -> float:
    current = item if isinstance(item, dict) else {}
    try:
        declared = float(current.get("bucket_seconds") or 0.0)
    except (TypeError, ValueError):
        declared = 0.0
    if declared > 0.0:
        return declared
    clip = current.get("clip") if isinstance(current.get("clip"), dict) else {}
    try:
        start = float(clip.get("start_time") or 0.0)
        end = float(clip.get("end_time") or start)
    except (TypeError, ValueError):
        return 0.0
    return max(end - start, 0.0)


def story_bucket_event_node_count(item: Any) -> int:
    current = item if isinstance(item, dict) else {}
    declared = _positive_int(current.get("event_node_count"))
    value = current.get("event_nodes")
    if isinstance(value, (list, tuple, dict)):
        observed = len(value)
    elif isinstance(value, str):
        observed = sum(1 for line in value.splitlines() if line.strip())
    else:
        observed = 0
    return max(declared, observed)


def story_bucket_minimum_timeline_lines(duration_seconds: float) -> int:
    duration = max(float(duration_seconds or 0.0), 0.0)
    if duration >= 160:
        return max(10, min(36, int(math.ceil(duration / 14.0))))
    if duration >= 80:
        return max(6, min(14, int(math.ceil(duration / 16.0))))
    if duration >= 60:
        return max(4, int(math.ceil(duration / 18.0)))
    if duration >= 40:
        return 3
    return 0


@dataclass(frozen=True)
class StoryBucketItemCapacity:
    index: int
    duration_seconds: float
    event_node_count: int
    subtitle_chars: int
    audio_chars: int
    evidence_chars: int
    minimum_lines: int
    expected_lines: int
    maximum_lines: int
    maximum_chars: int
    max_line_seconds: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class StoryBucketBatchCapacity:
    items: tuple[StoryBucketItemCapacity, ...]
    maximum_chars: int
    duration_seconds: float
    event_node_count: int
    subtitle_chars: int
    audio_chars: int
    evidence_chars: int

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["items"] = [item.to_dict() for item in self.items]
        return payload


def build_story_bucket_item_capacity(
    item: Any,
    *,
    minimum_lines: int | None = None,
) -> StoryBucketItemCapacity:
    current = item if isinstance(item, dict) else {}
    duration = max(story_bucket_duration_seconds(current), 1.0)
    resolved_minimum = (
        story_bucket_minimum_timeline_lines(duration)
        if minimum_lines is None
        else _positive_int(minimum_lines)
    )
    event_node_count = story_bucket_event_node_count(current)
    subtitle_chars = len(str(current.get("subtitle_text") or ""))
    audio_chars = len(str(current.get("audio_text") or ""))
    evidence_values = (
        current.get("video_bucket_text"),
        current.get("structure_card"),
        current.get("event_nodes"),
        current.get("source_clip_summary"),
        current.get("story_bucket_summary"),
    )
    evidence_chars = sum(len(str(value or "")) for value in evidence_values)
    expected_lines = max(20, min(40, int(math.ceil(duration / 7.0))))
    expected_lines = max(expected_lines, resolved_minimum)
    maximum_lines = max(
        expected_lines + 12,
        resolved_minimum + 12,
        int(math.ceil(duration / 4.0)) + 4,
    )
    maximum_lines = min(maximum_lines, 64)
    maximum_chars = max(
        5_200,
        min(12_000, maximum_lines * 190),
        int(math.ceil(duration * 34.0)),
    )
    max_line_seconds = max(
        6.0,
        min(15.0, duration / max(resolved_minimum or expected_lines, 1) * 1.12),
    )
    return StoryBucketItemCapacity(
        index=_positive_int(current.get("index")),
        duration_seconds=duration,
        event_node_count=event_node_count,
        subtitle_chars=subtitle_chars,
        audio_chars=audio_chars,
        evidence_chars=evidence_chars,
        minimum_lines=resolved_minimum,
        expected_lines=expected_lines,
        maximum_lines=maximum_lines,
        maximum_chars=maximum_chars,
        max_line_seconds=max_line_seconds,
    )


def build_story_bucket_batch_capacity(items: Any) -> StoryBucketBatchCapacity:
    capacities = tuple(build_story_bucket_item_capacity(item) for item in (items or []))
    maximum_chars = STORY_BUCKET_OUTPUT_ENVELOPE_CHARS + sum(
        item.maximum_chars + STORY_BUCKET_ITEM_ENVELOPE_CHARS
        for item in capacities
    )
    return StoryBucketBatchCapacity(
        items=capacities,
        maximum_chars=max(maximum_chars, 1),
        duration_seconds=sum(item.duration_seconds for item in capacities),
        event_node_count=sum(item.event_node_count for item in capacities),
        subtitle_chars=sum(item.subtitle_chars for item in capacities),
        audio_chars=sum(item.audio_chars for item in capacities),
        evidence_chars=sum(item.evidence_chars for item in capacities),
    )
