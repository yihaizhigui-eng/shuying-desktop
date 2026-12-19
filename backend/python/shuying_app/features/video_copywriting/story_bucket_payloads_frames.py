# -*- coding: utf-8 -*-
"""Representative frame selection for story buckets."""

from __future__ import annotations

from . import story_bucket_payloads_config as cfg


def select_video_copywriting_story_bucket_frames(self, bucket_items, bucket_start, bucket_end, limit=None):
    limit = max(12, int(limit or cfg.VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT))
    all_frames = []
    for item in bucket_items or []:
        source_index = int(item.get("index", 0) or 0)
        for info in item.get("frame_infos") or []:
            if not isinstance(info, dict):
                continue
            copied = dict(info)
            copied["source_clip_index"] = source_index
            all_frames.append(copied)
    if not all_frames:
        return []
    all_frames.sort(
        key=lambda info: (
            float((info or {}).get("time", 0.0) or 0.0),
            -int((info or {}).get("priority", 1) or 1),
        )
    )
    span = max(float(bucket_end or 0.0) - float(bucket_start or 0.0), 1.0)
    target_times = [
        float(bucket_start or 0.0) + span * index / max(limit - 1, 1)
        for index in range(limit)
    ]
    selected = []
    used = set()

    def frame_key(info):
        path = str((info or {}).get("path") or "")
        if path:
            return path.lower()
        return f"{float((info or {}).get('time', 0.0) or 0.0):.3f}|{info.get('source_clip_index', 0)}"

    for target_time in target_times:
        candidate = min(
            all_frames,
            key=lambda info: (
                frame_key(info) in used,
                abs(float((info or {}).get("time", 0.0) or 0.0) - target_time),
                -int((info or {}).get("priority", 1) or 1),
            ),
        )
        key = frame_key(candidate)
        if key in used:
            continue
        used.add(key)
        selected.append(candidate)
    if len(selected) < min(limit, len(all_frames)):
        priority_frames = sorted(
            all_frames,
            key=lambda info: (
                -int((info or {}).get("priority", 1) or 1),
                bool((info or {}).get("visual_duplicate")),
                float((info or {}).get("time", 0.0) or 0.0),
            ),
        )
        for candidate in priority_frames:
            key = frame_key(candidate)
            if key in used:
                continue
            used.add(key)
            selected.append(candidate)
            if len(selected) >= limit:
                break
    selected.sort(key=lambda info: float((info or {}).get("time", 0.0) or 0.0))
    for offset, info in enumerate(selected, 1):
        info["story_bucket_frame_index"] = offset
        reason = str(info.get("reason") or "剧情桶代表帧")
        if "剧情桶" not in reason:
            info["reason"] = f"剧情桶代表帧/{reason}"
    return selected[:limit]
