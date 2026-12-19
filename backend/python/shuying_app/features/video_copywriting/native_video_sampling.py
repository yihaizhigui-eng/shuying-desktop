# -*- coding: utf-8 -*-
"""Content-aware sampling for native-video story bucket requests."""

from __future__ import annotations

import math
import os
import re


def _finite_float(value, default=0.0):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return float(default)
    return number if math.isfinite(number) else float(default)


def collect_story_bucket_scene_ranges(item):
    item = item if isinstance(item, dict) else {}
    clip = item.get("clip") if isinstance(item.get("clip"), dict) else {}
    bucket_start = max(_finite_float(clip.get("start_time")), 0.0)
    bucket_end = max(_finite_float(clip.get("end_time"), bucket_start), bucket_start)
    scene_sources = [clip.get("scenes") or []]
    for source_item in item.get("source_clip_payloads") or []:
        source_clip = (
            source_item.get("clip")
            if isinstance(source_item, dict) and isinstance(source_item.get("clip"), dict)
            else {}
        )
        scene_sources.append(source_clip.get("scenes") or [])

    scenes = []
    seen = set()
    for source in scene_sources:
        for scene in source:
            if not isinstance(scene, dict):
                continue
            start = max(_finite_float(scene.get("start_time"), bucket_start), bucket_start)
            end = min(
                max(_finite_float(scene.get("end_time"), start), start),
                bucket_end,
            )
            if end - start < 0.18:
                continue
            key = (round(start, 3), round(end, 3))
            if key in seen:
                continue
            seen.add(key)
            scenes.append(
                {
                    "start": key[0],
                    "end": key[1],
                    "duration": round(key[1] - key[0], 3),
                }
            )
    scenes.sort(key=lambda scene: (scene["start"], scene["end"]))
    return scenes


_MICRO_DETAIL_PATTERN = re.compile(
    r"卫生巾|卫生用品|卫生棉|护垫|纱布|绷带|创可贴|纸巾|毛巾|"
    r"伤口|创口|腹部|肚子|侧腹|腰侧|流血|血迹|大片血|浑身是血|"
    r"止血|包扎|处理伤口|处理血迹|按住|按在|贴上|贴住|撕开|拆开|"
    r"翻找|拿出|塞进|盖住|包住"
)


def _flatten_sampling_text(value, depth=0):
    if value is None or depth > 4:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, (int, float, bool)):
        return [str(value)]
    if isinstance(value, dict):
        parts = []
        for key in (
            "summary",
            "visual",
            "action",
            "text",
            "narrative",
            "shot",
            "video_bucket_text",
            "subtitle_text",
            "audio_text",
            "event_nodes",
            "source_clip_payloads",
        ):
            if key in value:
                parts.extend(_flatten_sampling_text(value.get(key), depth + 1))
        return parts
    if isinstance(value, (list, tuple, set)):
        parts = []
        for item in list(value)[:120]:
            parts.extend(_flatten_sampling_text(item, depth + 1))
        return parts
    return [str(value)]


def story_bucket_has_micro_detail_signal(item):
    text = "\n".join(_flatten_sampling_text(item))
    return bool(_MICRO_DETAIL_PATTERN.search(text))


def story_bucket_visual_only_node_count(item):
    count = 0
    for node in list((item if isinstance(item, dict) else {}).get("event_nodes") or []):
        if not isinstance(node, dict):
            continue
        if not node.get("visual_observation_required") and not node.get("short_visual_observation_required"):
            continue
        dialogue = node.get("dialogue_asr") or node.get("audio") or node.get("ocr_check_low")
        if dialogue:
            continue
        count += 1
    return count


def build_story_bucket_video_sampling_plan(item):
    """Choose enough model samples for the shortest detected shot.

    Gemini accepts 0 < fps <= 24 and otherwise defaults to 1 FPS.  Three
    samples across the shortest detected shot gives a fast action a beginning,
    middle, and end observation without raising every movie to one fixed rate.
    """

    scenes = collect_story_bucket_scene_ranges(item)
    try:
        samples_per_short_shot = float(
            os.environ.get("SHUYING_STORY_BUCKET_SAMPLES_PER_SHORT_SHOT", "3") or 3
        )
    except (TypeError, ValueError):
        samples_per_short_shot = 3.0
    samples_per_short_shot = max(2.0, min(samples_per_short_shot, 6.0))
    try:
        max_fps = float(os.environ.get("SHUYING_STORY_BUCKET_MAX_SAMPLING_FPS", "4") or 4)
    except (TypeError, ValueError):
        max_fps = 4.0
    max_fps = max(1.0, min(max_fps, 24.0))

    shortest_shot = min((scene["duration"] for scene in scenes), default=0.0)
    requested_fps = 1.0
    if shortest_shot > 0.0:
        requested_fps = samples_per_short_shot / shortest_shot
    boost_reasons = []
    micro_detail_signal = story_bucket_has_micro_detail_signal(item)
    if micro_detail_signal:
        boost_reasons.append("micro_detail_signal")
        try:
            micro_detail_min_fps = float(
                os.environ.get("SHUYING_STORY_BUCKET_MICRO_DETAIL_MIN_FPS", "2.5") or 2.5
            )
        except (TypeError, ValueError):
            micro_detail_min_fps = 2.5
        requested_fps = max(requested_fps, max(1.0, min(micro_detail_min_fps, 6.0)))
    visual_only_nodes = story_bucket_visual_only_node_count(item)
    if visual_only_nodes:
        boost_reasons.append("visual_only_nodes")
        try:
            visual_only_min_fps = float(
                os.environ.get("SHUYING_STORY_BUCKET_VISUAL_ONLY_MIN_FPS", "2.0") or 2.0
            )
        except (TypeError, ValueError):
            visual_only_min_fps = 2.0
        requested_fps = max(requested_fps, max(1.0, min(visual_only_min_fps, 5.0)))
    requested_fps = max(1.0, min(requested_fps, max_fps))
    fps = math.ceil(requested_fps * 4.0 - 1e-9) / 4.0
    fps = max(1.0, min(fps, max_fps, 24.0))
    return {
        "fps": round(fps, 2),
        "scene_count": len(scenes),
        "shortest_shot_seconds": round(shortest_shot, 3),
        "samples_per_short_shot": round(samples_per_short_shot, 2),
        "boost_reasons": boost_reasons,
        "policy": "detected_shortest_shot",
    }


__all__ = [
    "build_story_bucket_video_sampling_plan",
    "collect_story_bucket_scene_ranges",
    "story_bucket_has_micro_detail_signal",
    "story_bucket_visual_only_node_count",
]
