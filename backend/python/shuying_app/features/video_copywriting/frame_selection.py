# -*- coding: utf-8 -*-
"""Video copywriting frame point selection helpers."""

from __future__ import annotations

import concurrent.futures
import hashlib
import math
import os
import subprocess
import tempfile
import threading
from pathlib import Path

_deps = {}
BASE_DIR = Path(".")
SemanticVisionEngine = None
VIDEO_COPYWRITING_VISION_EMBED_CLUSTER_DELTA = 0.115
VIDEO_COPYWRITING_VISION_EMBED_DUPLICATE_DELTA = 0.035
VIDEO_COPYWRITING_VISION_EMBED_MIN_DELTA = 0.075
VIDEO_COPYWRITING_VISION_EMBED_VERSION = ""
local_sensing_cosine_distance = None



def configure_video_copywriting_frame_selection_dependencies(**deps):
    global BASE_DIR, SemanticVisionEngine, VIDEO_COPYWRITING_VISION_EMBED_CLUSTER_DELTA, VIDEO_COPYWRITING_VISION_EMBED_DUPLICATE_DELTA, VIDEO_COPYWRITING_VISION_EMBED_MIN_DELTA, VIDEO_COPYWRITING_VISION_EMBED_VERSION, local_sensing_cosine_distance
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    SemanticVisionEngine = deps.get("SemanticVisionEngine", SemanticVisionEngine)
    VIDEO_COPYWRITING_VISION_EMBED_CLUSTER_DELTA = deps.get("VIDEO_COPYWRITING_VISION_EMBED_CLUSTER_DELTA", VIDEO_COPYWRITING_VISION_EMBED_CLUSTER_DELTA)
    VIDEO_COPYWRITING_VISION_EMBED_DUPLICATE_DELTA = deps.get("VIDEO_COPYWRITING_VISION_EMBED_DUPLICATE_DELTA", VIDEO_COPYWRITING_VISION_EMBED_DUPLICATE_DELTA)
    VIDEO_COPYWRITING_VISION_EMBED_MIN_DELTA = deps.get("VIDEO_COPYWRITING_VISION_EMBED_MIN_DELTA", VIDEO_COPYWRITING_VISION_EMBED_MIN_DELTA)
    VIDEO_COPYWRITING_VISION_EMBED_VERSION = deps.get("VIDEO_COPYWRITING_VISION_EMBED_VERSION", VIDEO_COPYWRITING_VISION_EMBED_VERSION)
    local_sensing_cosine_distance = deps.get("local_sensing_cosine_distance", local_sensing_cosine_distance)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting frame evidence dependency not configured: {name}")
    return value


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_video_frame_batch_extract_size(*args, **kwargs):
    return _dep("get_video_frame_batch_extract_size")(*args, **kwargs)


def get_video_frame_extract_workers(*args, **kwargs):
    return _dep("get_video_frame_extract_workers")(*args, **kwargs)


def iter_ffmpeg_video_input_commands(*args, **kwargs):
    return _dep("iter_ffmpeg_video_input_commands")(*args, **kwargs)


class VideoCopywritingFrameSelectionMixin:
    def get_video_copywriting_extreme_frame_limit(self, start, end, scenes=None, subtitles=None):
        span = max(float(end or start) - float(start or 0.0), 0.0)
        scene_count = len(scenes or [])
        subtitle_count = len([
            item for item in subtitles or []
            if float(item.get("end", 0.0) or 0.0) >= start and float(item.get("start", 0.0) or 0.0) <= end
        ])
        by_time = int(math.ceil(span / 0.50)) + 6
        by_scene = min(scene_count * 3 + 8, 48)
        by_subtitle = min(subtitle_count * 3 + 10, 48)
        return max(24, min(max(by_time, by_scene, by_subtitle), 48))

    def select_video_copywriting_frame_points(self, start, end, scenes, max_frames=28, subtitles=None):
        start = max(float(start or 0.0), 0.0)
        end = max(float(end or start), start)
        candidates = []

        def add_point(point, priority=1, reason="密集补帧"):
            try:
                point = float(point)
            except (TypeError, ValueError):
                return
            if not (start <= point <= end):
                return
            candidates.append((point, int(priority), str(reason or "密集补帧")))

        def reason_weight(reason):
            reason = str(reason or "")
            if "字幕" in reason:
                return 4
            if "片段" in reason:
                return 3
            if "镜头" in reason:
                return 2
            if "密集" in reason:
                return 1
            return 0

        span = max(end - start, 0.0)
        if span > 0:
            add_point(start + min(0.12, span * 0.08), 5, "片段起点")
            add_point(end - min(0.12, span * 0.08), 5, "片段终点")
        if span >= 1.0:
            edge_offset = min(0.65, span * 0.08)
            add_point(start + edge_offset, 4, "片段近起点")
            add_point(end - edge_offset, 4, "片段近终点")
        for scene in scenes or []:
            scene_start = max(float(scene.get("start_time", start) or start), start)
            scene_end = min(float(scene.get("end_time", scene_start) or scene_start), end)
            if scene_end <= scene_start:
                continue
            scene_span = scene_end - scene_start
            add_point(scene_start + min(0.08, scene_span * 0.2), 4, "镜头入点")
            add_point(scene_start + scene_span * 0.55, 3, "镜头中段")
            add_point(scene_end - min(0.08, scene_span * 0.2), 4, "镜头尾点")
            if scene_span >= 1.4:
                add_point(scene_start + scene_span * 0.25, 2, "镜头内补帧")
                add_point(scene_start + scene_span * 0.78, 2, "镜头内补帧")
        for item in subtitles or []:
            try:
                sub_start = max(float(item.get("start", start) or start), start)
                sub_end = min(float(item.get("end", sub_start) or sub_start), end)
            except (AttributeError, TypeError, ValueError):
                continue
            if sub_end < start or sub_start > end:
                continue
            sub_span = max(sub_end - sub_start, 0.0)
            add_point(sub_start + min(0.08, sub_span * 0.25), 5, "字幕起点")
            add_point(sub_start + sub_span * 0.5, 5, "字幕中段")
            if sub_span >= 0.25:
                add_point(sub_end - min(0.08, sub_span * 0.25), 5, "字幕尾点")
        dense_step = 0.46 if span <= 18 else 0.56 if span <= 24 else 0.72
        dense = start + min(0.35, max(span * 0.03, 0.08))
        while dense <= end - 0.05:
            add_point(dense, 1, "密集补帧")
            dense += dense_step
        if not candidates:
            span = max(end - start, 1.0)
            count = min(max_frames, max(1, int(math.ceil(span / 1.2))))
            return [
                {"time": start + span * (index + 0.5) / count, "priority": 1, "reason": "均匀兜底"}
                for index in range(count)
            ]
        merged = {}
        for point, priority, reason in candidates:
            key = round(point, 2)
            previous = merged.get(key)
            current_score = (priority, reason_weight(reason))
            previous_score = (previous[1], reason_weight(previous[2])) if previous else (-1, -1)
            if previous is None or current_score > previous_score:
                merged[key] = (point, priority, reason)
        priority_points = sorted(merged.values(), key=lambda item: item[0])
        if len(priority_points) > max_frames:
            reserved = [item for item in priority_points if item[1] >= 5]
            if len(reserved) >= max_frames:
                selected = self.evenly_select_video_copywriting_points(reserved, max_frames)
            else:
                rest = [item for item in priority_points if item[1] < 5]
                selected = reserved + self.evenly_select_video_copywriting_points(rest, max_frames - len(reserved))
                selected.sort(key=lambda item: item[0])
            priority_points = selected
        points = []
        seen = set()
        for point, priority, reason in priority_points:
            key = round(point, 2)
            if key in seen:
                continue
            seen.add(key)
            points.append(
                {
                    "time": max(start + 0.05, min(point, max(end - 0.05, start))),
                    "priority": priority,
                    "reason": reason,
                }
            )
        return points

    def evenly_select_video_copywriting_points(self, items, limit):
        items = list(items or [])
        if limit <= 0 or not items:
            return []
        if len(items) <= limit:
            return items
        selected = []
        for index in range(limit):
            source_index = round(index * (len(items) - 1) / max(limit - 1, 1))
            selected.append(items[source_index])
        return selected
