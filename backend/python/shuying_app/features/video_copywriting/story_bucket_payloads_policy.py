# -*- coding: utf-8 -*-
"""Story bucket policy and clip builders."""

from __future__ import annotations

import math
import os

from . import story_bucket_payloads_config as cfg


def _env_float(name, default, min_value, max_value):
    try:
        value = float(os.environ.get(name, "").strip() or default)
    except (TypeError, ValueError):
        value = float(default)
    return max(float(min_value), min(float(value), float(max_value)))


def _env_int(name, default, min_value, max_value):
    try:
        value = int(float(os.environ.get(name, "").strip() or default))
    except (TypeError, ValueError):
        value = int(default)
    return max(int(min_value), min(int(value), int(max_value)))


def _resolve_video_copywriting_max_source_clips_per_bucket(duration):
    duration = max(float(duration or 0.0), 0.0)
    if duration >= 90 * 60:
        default = 4
    elif duration >= 30 * 60:
        default = 5
    elif duration >= 10 * 60:
        default = 6
    else:
        default = 8
    return _env_int("SHUYING_STORY_BUCKET_MAX_SOURCE_CLIPS", default, 2, 24)


def _resolve_video_copywriting_max_detail_nodes_per_bucket(duration):
    duration = max(float(duration or 0.0), 0.0)
    if duration >= 90 * 60:
        default = 64
    elif duration >= 30 * 60:
        default = 72
    elif duration >= 10 * 60:
        default = 84
    else:
        default = 96
    return _env_int("SHUYING_STORY_BUCKET_MAX_DETAIL_NODES", default, 24, 180)


def _resolve_video_copywriting_max_source_text_chars_per_bucket(duration):
    duration = max(float(duration or 0.0), 0.0)
    if duration >= 90 * 60:
        default = 18_000
    elif duration >= 30 * 60:
        default = 20_000
    else:
        default = 24_000
    return _env_int("SHUYING_STORY_BUCKET_MAX_SOURCE_TEXT_CHARS", default, 8_000, 80_000)


def _resolve_video_copywriting_adaptive_story_bucket_target_seconds(duration, base_target):
    duration = max(float(duration or 0.0), 0.0)
    base_target = max(float(base_target or 60.0), 1.0)
    max_target = _env_float(
        "SHUYING_STORY_BUCKET_LONG_MAX_SECONDS",
        600.0,
        base_target,
        900.0,
    )
    if duration <= 0.0:
        return min(base_target, max_target)
    if duration <= 60:
        target = duration
    elif duration <= 5 * 60:
        progress = (duration - 60) / max(4 * 60, 1.0)
        target = base_target + 90.0 * max(0.0, min(progress, 1.0))
    elif duration <= 10 * 60:
        progress = (duration - 5 * 60) / max(5 * 60, 1.0)
        target = 150.0 - 30.0 * max(0.0, min(progress, 1.0))
    elif duration <= 30 * 60:
        progress = (duration - 10 * 60) / max(20 * 60, 1.0)
        target = 120.0 + 140.0 * max(0.0, min(progress, 1.0))
    elif duration <= 90 * 60:
        progress = (duration - 30 * 60) / max(60 * 60, 1.0)
        target = 220.0 + 40.0 * max(0.0, min(progress, 1.0))
    else:
        long_units = max((duration / 60.0 - 90.0) / 30.0, 0.0)
        target = _env_float(
            "SHUYING_STORY_BUCKET_LONG_TARGET_SECONDS",
            150.0,
            max(base_target, 90.0),
            300.0,
        ) + min(80.0, math.log1p(long_units) * 30.0)
        if duration >= 120 * 60:
            target += min(60.0, ((duration - 120 * 60) / max(60 * 60, 1.0)) * 30.0)
    return max(base_target, min(target, max_target))


def _resolve_video_copywriting_dynamic_story_bucket_max_seconds(duration, target_seconds):
    configured = os.environ.get("SHUYING_STORY_BUCKET_LONG_MAX_SECONDS", "").strip()
    try:
        configured_value = float(configured) if configured else None
    except (TypeError, ValueError):
        configured_value = None
    if configured_value is not None:
        return max(float(target_seconds or 0.0), min(configured_value, 900.0))
    duration = max(float(duration or 0.0), 0.0)
    target_seconds = max(float(target_seconds or 0.0), 1.0)
    if duration <= 10 * 60:
        ceiling = max(float(cfg.VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS), target_seconds * 1.25)
    elif duration <= 30 * 60:
        ceiling = max(150.0, target_seconds * 1.25)
    elif duration <= 90 * 60:
        ceiling = max(360.0, target_seconds * 1.25)
    else:
        ceiling = max(600.0, target_seconds * 1.28)
    return min(ceiling, 900.0)


def resolve_video_copywriting_story_bucket_policy(self, duration, source_clip_count=0):
    base_target = float(cfg.VIDEO_COPYWRITING_STORY_BUCKET_TARGET_SECONDS)
    duration = max(float(duration or 0.0), 0.0)
    try:
        source_clip_count = max(0, int(source_clip_count or 0))
    except (TypeError, ValueError):
        source_clip_count = 0
    if duration <= 0.0:
        serial_desired_count = 1
        parallel_floor_count = 1
        desired_count = 1
        target_seconds = base_target
    else:
        adaptive_target = _resolve_video_copywriting_adaptive_story_bucket_target_seconds(
            duration,
            base_target,
        )
        target_ratio = duration / max(adaptive_target, 1.0)
        lower_count = max(1, int(math.floor(target_ratio)))
        if target_ratio - lower_count <= 0.05:
            serial_desired_count = lower_count
        else:
            serial_desired_count = max(1, int(math.ceil(target_ratio)))
        try:
            parallel_target = int(os.environ.get("SHUYING_STORY_BUCKET_PARALLEL_TARGET", "") or 0)
        except (TypeError, ValueError):
            parallel_target = 0
        if parallel_target <= 0:
            if duration <= 2 * 60:
                parallel_target = 1
            elif duration <= 10 * 60:
                parallel_target = 2
            else:
                parallel_target = 3
        parallel_target = max(1, min(parallel_target, 6))
        try:
            minimum_parallel_seconds = float(
                os.environ.get("SHUYING_STORY_BUCKET_PARALLEL_MIN_SECONDS", "45") or 45
            )
        except (TypeError, ValueError):
            minimum_parallel_seconds = 45.0
        minimum_parallel_seconds = max(30.0, min(minimum_parallel_seconds, 180.0))
        parallel_floor_count = max(1, int(duration // minimum_parallel_seconds))
        parallel_floor_count = min(parallel_floor_count, parallel_target)
        if source_clip_count > 0:
            serial_desired_count = min(serial_desired_count, source_clip_count)
            parallel_floor_count = min(parallel_floor_count, source_clip_count)
        max_source_clips = _resolve_video_copywriting_max_source_clips_per_bucket(duration)
        source_density_desired_count = (
            max(1, int(math.ceil(source_clip_count / max(max_source_clips, 1))))
            if source_clip_count > 0
            else 1
        )
        desired_count = max(serial_desired_count, parallel_floor_count, source_density_desired_count)
        if source_clip_count > 0:
            desired_count = min(desired_count, source_clip_count)
        target_seconds = duration / max(desired_count, 1)
    if duration <= 0.0:
        max_source_clips = _resolve_video_copywriting_max_source_clips_per_bucket(duration)
        source_density_desired_count = 1
    min_seconds = max(24.0, min(float(cfg.VIDEO_COPYWRITING_STORY_BUCKET_MIN_SECONDS), target_seconds * 0.58))
    dynamic_max_seconds = _resolve_video_copywriting_dynamic_story_bucket_max_seconds(duration, target_seconds)
    max_seconds = max(
        min_seconds + 5.0,
        min(dynamic_max_seconds, target_seconds * 1.28),
    )
    return {
        "policy": "adaptive_duration_target_count",
        "duration_seconds": round(duration, 3),
        "source_clip_count": source_clip_count,
        "base_target_seconds": round(base_target, 3),
        "adaptive_target_seconds": round(
            _resolve_video_copywriting_adaptive_story_bucket_target_seconds(duration, base_target),
            3,
        ),
        "serial_desired_bucket_count": serial_desired_count,
        "parallel_floor_bucket_count": parallel_floor_count,
        "source_density_desired_bucket_count": source_density_desired_count,
        "desired_bucket_count": desired_count,
        "max_source_clips_per_bucket": max_source_clips,
        "max_detail_nodes_per_bucket": _resolve_video_copywriting_max_detail_nodes_per_bucket(duration),
        "max_source_text_chars_per_bucket": _resolve_video_copywriting_max_source_text_chars_per_bucket(duration),
        "target_seconds": round(target_seconds, 3),
        "min_seconds": round(min_seconds, 3),
        "max_seconds": round(max_seconds, 3),
        "dynamic_max_seconds": round(dynamic_max_seconds, 3),
    }


def build_video_copywriting_story_bucket_clip(self, bucket_items, bucket_start, bucket_end):
    scenes = []
    seen = set()
    for item in bucket_items or []:
        for scene in ((item.get("clip") or {}).get("scenes") or []):
            if not isinstance(scene, dict):
                continue
            try:
                start = round(float(scene.get("start_time", bucket_start) or bucket_start), 3)
                end = round(float(scene.get("end_time", start) or start), 3)
            except (TypeError, ValueError):
                continue
            key = (start, end)
            if key in seen:
                continue
            seen.add(key)
            scenes.append(scene)
    source_indexes = [
        int(item.get("index", 0) or 0)
        for item in bucket_items or []
        if int(item.get("index", 0) or 0) > 0
    ]
    return {
        "kind": "story_bucket",
        "start_time": round(float(bucket_start or 0.0), 3),
        "end_time": round(max(float(bucket_end or 0.0), float(bucket_start or 0.0)), 3),
        "scenes": scenes,
        "source_clip_indexes": source_indexes,
        "source_clip_count": len(bucket_items or []),
    }
