# -*- coding: utf-8 -*-
"""Physical media planning for native-video model requests."""

from __future__ import annotations


GEMINI_FILES_API_SINGLE_FILE_MAX_BYTES = 2_000_000_000
GEMINI_FILES_API_TARGET_FILE_BYTES = 1_900_000_000


def get_story_bucket_bounds(item):
    clip = (item or {}).get("clip") if isinstance((item or {}).get("clip"), dict) else {}
    try:
        start = max(float(clip.get("start_time", 0.0) or 0.0), 0.0)
    except (TypeError, ValueError):
        start = 0.0
    try:
        end = max(float(clip.get("end_time", start) or start), start + 0.05)
    except (TypeError, ValueError):
        end = start + 0.05
    return start, end


def build_gemini_file_media_groups(
    items,
    source_size,
    *,
    source_duration=None,
    target_file_bytes=GEMINI_FILES_API_TARGET_FILE_BYTES,
):
    """Greedily pack whole story buckets into the fewest estimated file groups."""

    ordered = [item for item in (items or []) if isinstance(item, dict)]
    ordered.sort(key=lambda item: (get_story_bucket_bounds(item)[0], int(item.get("index", 0) or 0)))
    if not ordered:
        return []
    last_end = max(get_story_bucket_bounds(item)[1] for item in ordered)
    try:
        duration = max(float(source_duration or last_end), last_end, 0.05)
    except (TypeError, ValueError):
        duration = max(last_end, 0.05)
    try:
        source_bytes = max(int(source_size or 0), 1)
    except (TypeError, ValueError):
        source_bytes = 1
    try:
        target_bytes = max(int(target_file_bytes or 0), 1)
    except (TypeError, ValueError):
        target_bytes = GEMINI_FILES_API_TARGET_FILE_BYTES

    groups = []
    current = []
    current_start = 0.0
    for item in ordered:
        start, end = get_story_bucket_bounds(item)
        proposed_start = current_start if current else start
        predicted = int(source_bytes * max(end - proposed_start, 0.05) / duration)
        if current and predicted > target_bytes:
            groups.append(
                {
                    "items": current,
                    "start_seconds": current_start,
                    "end_seconds": get_story_bucket_bounds(current[-1])[1],
                }
            )
            current = []
        if not current:
            current_start = start
        current.append(item)
    if current:
        groups.append(
            {
                "items": current,
                "start_seconds": current_start,
                "end_seconds": get_story_bucket_bounds(current[-1])[1],
            }
        )
    return groups


__all__ = [
    "GEMINI_FILES_API_SINGLE_FILE_MAX_BYTES",
    "GEMINI_FILES_API_TARGET_FILE_BYTES",
    "build_gemini_file_media_groups",
    "get_story_bucket_bounds",
]
