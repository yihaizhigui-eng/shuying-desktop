# -*- coding: utf-8 -*-
"""PySceneDetect fallback scene detection."""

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

_deps = {}
BASE_DIR = Path(".")
VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES = ()
VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES = ()
VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW = 100
VIDEO_HWACCEL_DIRS = ()


def configure_scene_fallback_scenedetect_dependencies(**deps):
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


class VideoCopywritingSceneFallbackScenedetectMixin:
        def detect_video_copywriting_scenes_with_scenedetect(self, video_path, duration, task_id):
            try:
                from scenedetect import SceneManager
                from scenedetect.detectors import AdaptiveDetector, ContentDetector
            except Exception as error:
                raise RuntimeError(f"客户包未正确内嵌 PySceneDetect：{error}") from error

            duration = max(float(duration or 0.0), 0.0)
            media_info = getattr(self, "video_copywriting_media_info", {}) or {}
            fps = float(media_info.get("fps", 0.0) or 0.0)
            min_scene_len = max(0.35, min(0.65, 12.0 / fps if fps > 0 else 0.45))
            start_monotonic = time.monotonic()
            self.append_backend_log("场景检测引擎：PySceneDetect 本地内嵌（硬件解码优先，异常自动回退）")
            self.append_video_copywriting_backend_progress(
                "检测场景切换点",
                0.065,
                "启动本地智能分镜 | 硬件解码探测 | Adaptive + Content | 不降采样、不跳帧",
                task_id=task_id,
                force=True,
            )
            self.after(
                0,
                lambda: self.set_video_copywriting_progress(
                    0.065,
                    "正在本地智能分镜",
                    hint="优先使用显卡/系统硬解读取视频，失败自动回退 CPU 解码",
                    cap=0.17,
                    running=True,
                ),
            )

            def run_scenedetect_pass(label, adaptive_threshold, content_threshold, min_content_val, ratio_start, ratio_end):
                if task_id != self.video_copywriting_task_id:
                    return []
                scene_manager = SceneManager()
                scene_manager.add_detector(
                    AdaptiveDetector(
                        adaptive_threshold=adaptive_threshold,
                        min_scene_len=min_scene_len,
                        min_content_val=min_content_val,
                    )
                )
                scene_manager.add_detector(ContentDetector(threshold=content_threshold, min_scene_len=min_scene_len))
                detected_cuts = {"count": 0, "last_emit": 0.0}

                def on_scene_detected(_frame, frame_timecode):
                    if task_id != self.video_copywriting_task_id:
                        try:
                            scene_manager.stop()
                        except Exception:
                            pass
                        return
                    detected_cuts["count"] += 1
                    now = time.monotonic()
                    if now - detected_cuts["last_emit"] < 0.75:
                        return
                    detected_cuts["last_emit"] = now
                    try:
                        current_seconds = max(float(getattr(frame_timecode, "seconds", 0.0)), 0.0)
                    except Exception:
                        current_seconds = 0.0
                    scan_ratio = max(0.0, min(current_seconds / duration, 1.0)) if duration > 0 else 0.0
                    ratio = ratio_start + (ratio_end - ratio_start) * scan_ratio
                    detail = (
                        f"{label} | 已发现疑似镜头切换 {detected_cuts['count']} 个 | "
                        f"{self.format_video_copywriting_time(current_seconds)}/{self.format_video_copywriting_time(duration)}"
                    )
                    self.append_video_copywriting_backend_progress("检测场景切换点", ratio, detail, task_id=task_id)

                video = None
                raw_capture = None
                try:
                    video, decode_label, raw_capture = self.open_video_copywriting_scenedetect_stream(video_path, fps=fps)
                    self.append_backend_log(f"场景检测解码：{decode_label}")
                    self.append_video_copywriting_backend_progress(
                        "检测场景切换点",
                        ratio_start,
                        f"{label} | 解码方式：{decode_label}",
                        task_id=task_id,
                        force=True,
                    )
                    scene_manager.detect_scenes(video=video, show_progress=False, callback=on_scene_detected)
                except Exception as error:
                    raise RuntimeError(f"{label} 失败：{error}") from error
                finally:
                    try:
                        if video is not None and hasattr(video, "release"):
                            video.release()
                    except Exception:
                        pass
                    try:
                        if raw_capture is not None:
                            raw_capture.release()
                    except Exception:
                        pass
                if task_id != self.video_copywriting_task_id:
                    return []
                scenes = []
                for start_timecode, end_timecode in scene_manager.get_scene_list(start_in_scene=True):
                    try:
                        start = float(getattr(start_timecode, "seconds", 0.0))
                        end = float(getattr(end_timecode, "seconds", 0.0))
                    except Exception:
                        continue
                    if duration > 0:
                        start = max(0.0, min(start, duration))
                        end = max(0.0, min(end, duration))
                    if end - start >= 0.18:
                        scenes.append({"start_time": start, "end_time": end})
                elapsed = max(time.monotonic() - start_monotonic, 0.001)
                self.append_video_copywriting_backend_progress(
                    "检测场景切换点",
                    ratio_end,
                    f"{label}完成 | 镜头片段 {len(scenes)} | 耗时 {elapsed:.1f}s",
                    task_id=task_id,
                    force=True,
                )
                return scenes

            scenes = run_scenedetect_pass(
                "正在分析镜头变化",
                adaptive_threshold=3.0,
                content_threshold=27.0,
                min_content_val=15.0,
                ratio_start=0.07,
                ratio_end=0.15,
            )
            sparse = duration > 45 and len(scenes) < max(2, int(duration // 90) + 1)
            if sparse and task_id == self.video_copywriting_task_id:
                self.append_video_copywriting_backend_progress(
                    "检测场景切换点",
                    0.155,
                    "发现的镜头切换偏少，正在补充检查",
                    task_id=task_id,
                    force=True,
                )
                self.after(
                    0,
                    lambda: self.set_video_copywriting_progress(
                        0.155,
                        "正在补充检查分镜",
                        hint="检测到的镜头变化偏少，正在用更敏感方式补查",
                        cap=0.17,
                        running=True,
                    ),
                )
                sensitive_scenes = run_scenedetect_pass(
                    "正在补充检查",
                    adaptive_threshold=2.25,
                    content_threshold=22.0,
                    min_content_val=10.0,
                    ratio_start=0.155,
                    ratio_end=0.17,
                )
                if len(sensitive_scenes) > len(scenes):
                    scenes = sensitive_scenes

            return scenes, "PySceneDetect 本地智能分镜"
