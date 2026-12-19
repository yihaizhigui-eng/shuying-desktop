# -*- coding: utf-8 -*-
"""FFmpeg fallback scene detection."""

from __future__ import annotations

import ctypes
import hashlib
import json
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

from shuying_app.services.process_manager import (
    build_background_process_env,
    get_background_process_creationflags,
)

_deps = {}
BASE_DIR = Path(".")
VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES = ()
VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES = ()
VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW = 100
VIDEO_HWACCEL_DIRS = ()


def configure_scene_fallback_ffmpeg_dependencies(**deps):
    global BASE_DIR, VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES, VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES, VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW, VIDEO_HWACCEL_DIRS
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES = deps.get("VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES", VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES)
    VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES = deps.get("VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES", VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES)
    VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW = deps.get("VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW", VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW)
    VIDEO_HWACCEL_DIRS = deps.get("VIDEO_HWACCEL_DIRS", VIDEO_HWACCEL_DIRS)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting scene detection dependency not configured: {name}")
    return value


def add_runtime_dll_directory(*args, **kwargs):
    return _dep("add_runtime_dll_directory")(*args, **kwargs)


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_video_copywriting_plugin_resource_plan(*args, **kwargs):
    return _dep("get_video_copywriting_plugin_resource_plan")(*args, **kwargs)


def iter_ffmpeg_video_input_commands(*args, **kwargs):
    return _dep("iter_ffmpeg_video_input_commands")(*args, **kwargs)


class VideoCopywritingSceneFallbackFfmpegMixin:
        def detect_video_copywriting_scenes_with_ffmpeg(self, video_path, duration, task_id):
            ffmpeg = get_ffmpeg_path()
            if not ffmpeg:
                return []
            creationflags = get_background_process_creationflags()
            detected_points_seen = set()
            duration = max(float(duration or 0.0), 0.0)
            try:
                long_video_limit = max(
                    900.0,
                    float(os.environ.get("SHUYING_FFMPEG_SCENE_LONG_VIDEO_LIMIT", "1800") or 1800.0),
                )
            except (TypeError, ValueError):
                long_video_limit = 1800.0
            long_video = duration >= long_video_limit
            min_cut_gap = 0.85 if long_video else 0.18
            min_scene_seconds = 0.65 if long_video else 0.18

            def detect_scored_points(min_threshold):
                scored_points = []
                fps = float((getattr(self, "video_copywriting_media_info", {}) or {}).get("fps", 0.0) or 0.0)
                total_frames = int(duration * fps) if duration > 0 and fps > 0 else 0
                for base_command in iter_ffmpeg_video_input_commands(ffmpeg, video_path, ["-hide_banner", "-nostats"]):
                    process = None
                    try:
                        process = subprocess.Popen(
                            [
                                *base_command,
                                "-filter:v",
                                f"select='gt(scene,{min_threshold:.3f})',metadata=print:key=lavfi.scene_score",
                                "-an",
                                "-f",
                                "null",
                                "-",
                                "-progress",
                                "pipe:1",
                            ],
                            stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT,
                            text=True,
                            encoding="utf-8",
                            errors="replace",
                            bufsize=1,
                            creationflags=creationflags,
                            env=build_background_process_env(thread_budget=4),
                        )
                        self.register_child_process(process, "全感知场景检测")
                        current_frame = 0
                        current_time = 0.0
                        started_at = time.monotonic()
                        last_emit = 0.0
                        last_backend_log = 0.0
                        final_emit_done = False
                        final_backend_log_done = False
                        pending_point = None
                        if process.stdout:
                            for raw in process.stdout:
                                if task_id != self.video_copywriting_task_id:
                                    self.terminate_process_quietly(process)
                                    return []
                                line = str(raw or "").strip()
                                point_match = re.search(r"pts_time:([0-9]+(?:\.[0-9]+)?)", line)
                                if point_match:
                                    try:
                                        point = float(point_match.group(1))
                                        if point > 0.2 and (duration <= 0 or point < duration - 0.2):
                                            pending_point = point
                                        else:
                                            pending_point = None
                                    except (TypeError, ValueError):
                                        pending_point = None
                                score_match = re.search(
                                    r"lavfi\.scene_score=([0-9]+(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?)",
                                    line,
                                )
                                if score_match and pending_point is not None:
                                    try:
                                        score = float(score_match.group(1))
                                        scored_points.append((pending_point, score))
                                        detected_points_seen.add(round(pending_point, 2))
                                    except (TypeError, ValueError):
                                        pass
                                    pending_point = None
                                if line.startswith("frame="):
                                    try:
                                        current_frame = max(current_frame, int(float(line.split("=", 1)[1].strip() or 0)))
                                    except (TypeError, ValueError):
                                        pass
                                elif line.startswith("out_time_ms=") or line.startswith("out_time_us="):
                                    try:
                                        current_time = max(current_time, float(line.split("=", 1)[1].strip() or 0) / 1000000.0)
                                    except (TypeError, ValueError):
                                        pass
                                elif line.startswith("out_time="):
                                    parts = line.split("=", 1)[1].strip().split(":")
                                    try:
                                        if len(parts) == 3:
                                            current_time = max(current_time, int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2]))
                                    except (TypeError, ValueError):
                                        pass
                                if duration > 0 and current_time > 0:
                                    scan_ratio = max(0.0, min(current_time / duration, 1.0))
                                elif total_frames > 0 and current_frame > 0:
                                    scan_ratio = max(0.0, min(current_frame / total_frames, 1.0))
                                else:
                                    scan_ratio = 0.0
                                now = time.monotonic()
                                force_final_emit = scan_ratio >= 0.999 and not final_emit_done
                                if now - last_emit >= 0.9 or force_final_emit:
                                    last_emit = now
                                    if force_final_emit:
                                        final_emit_done = True
                                    stage_ratio = 0.06 + scan_ratio * 0.10
                                    elapsed = max(now - started_at, 0.001)
                                    speed = current_frame / elapsed if current_frame > 0 else 0.0
                                    if total_frames:
                                        frame_text = f"总帧 {min(current_frame, total_frames)}/{total_frames}"
                                    else:
                                        frame_text = f"总帧 {current_frame}"
                                    if duration > 0:
                                        time_text = f"{self.format_video_copywriting_time(min(current_time, duration))}/{self.format_video_copywriting_time(duration)}"
                                    else:
                                        time_text = f"{self.format_video_copywriting_time(current_time)}/{self.format_video_copywriting_time(duration)}"
                                    detail = (
                                        f"最低阈值 {min_threshold:.3f} 单次评分扫描 | "
                                        f"{frame_text} | {time_text} | "
                                        f"{speed:.1f}帧/s | 累计发现 {len(detected_points_seen)} 个切换点"
                                    )
                                    self.append_video_copywriting_backend_progress("检测场景切换点", stage_ratio, detail, task_id=task_id)
                                    force_final_backend_log = scan_ratio >= 0.999 and not final_backend_log_done
                                    if now - last_backend_log >= 30.0 or force_final_backend_log:
                                        last_backend_log = now
                                        if force_final_backend_log:
                                            final_backend_log_done = True
                                        self.append_backend_log(f"ffmpeg 场景检测进度：{detail}")
                        returncode = process.wait(timeout=5)
                        self.unregister_child_process(process)
                        if task_id != self.video_copywriting_task_id:
                            return []
                        if returncode == 0 or scored_points:
                            break
                    except Exception:
                        if process and process.poll() is None:
                            self.terminate_process_quietly(process)
                        self.unregister_child_process(process)
                        continue
                highest_scores = {}
                for point, score in scored_points:
                    rounded_point = round(point, 2)
                    highest_scores[rounded_point] = max(
                        score,
                        highest_scores.get(rounded_point, 0.0),
                    )
                return sorted(highest_scores.items())

            def filter_scored_points(scored_points, threshold):
                filtered = []
                for point, score in scored_points:
                    if score <= threshold:
                        continue
                    if filtered and point - filtered[-1] < min_cut_gap:
                        continue
                    filtered.append(point)
                return filtered

            if duration <= 0:
                scored_points = detect_scored_points(0.30)
                points = filter_scored_points(scored_points, 0.30)
            else:
                candidates = []
                if long_video:
                    thresholds = (0.18,)
                    target = max(120, min(1400, int(math.ceil(duration / 6.5))))
                    min_count = max(80, int(math.ceil(duration / 18.0)))
                    max_count = max(360, int(math.ceil(duration / 3.8)))
                else:
                    thresholds = (0.045, 0.055, 0.06, 0.09, 0.12, 0.16, 0.22, 0.30)
                    target = max(8, min(1600, int(math.ceil(duration / 1.6))))
                    min_count = max(4, int(math.ceil(duration / 8.0)))
                    max_count = max(30, int(math.ceil(duration / 0.32)))
                minimum_threshold = min(thresholds)
                self.after(
                    0,
                    lambda minimum_threshold=minimum_threshold, maximum_threshold=max(thresholds): self.set_video_copywriting_progress(
                        0.06,
                        "正在分镜处理",
                        hint=f"正在单次扫描镜头变化评分 {minimum_threshold:.3f}-{maximum_threshold:.3f}",
                        cap=0.17,
                        running=True,
                    ),
                )
                scored_points = detect_scored_points(minimum_threshold)
                for threshold in thresholds:
                    values = filter_scored_points(scored_points, threshold)
                    if not values:
                        continue
                    count = len(values)
                    penalty = 0
                    if count < min_count:
                        penalty += (min_count - count) * 3
                    if count > max_count:
                        penalty += (count - max_count) * 2
                    candidates.append((penalty + abs(count - target), threshold, values))
                if not candidates:
                    return []
                candidates.sort(key=lambda item: (item[0], item[1]))
                points = candidates[0][2]

            scenes = []
            start = 0.0
            for point in points:
                if point - start >= min_scene_seconds:
                    scenes.append({"start_time": start, "end_time": point})
                    start = point
            end = duration if duration > 0 else start
            if end > start + min_scene_seconds:
                scenes.append({"start_time": start, "end_time": end})
            return scenes
