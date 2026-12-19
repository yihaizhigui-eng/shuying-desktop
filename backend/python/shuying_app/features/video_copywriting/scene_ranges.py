# -*- coding: utf-8 -*-
"""Scene normalization, clip ranges, and optional local slicing."""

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


def configure_video_copywriting_scene_ranges_dependencies(**deps):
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


class VideoCopywritingSceneRangesMixin:
    def normalize_video_copywriting_scenes(self, scenes, duration=0.0):
        normalized = []
        last_end = 0.0
        for item in scenes or []:
            try:
                start = float(item.get("start_time", item.get("start", 0.0)) or 0.0)
                end = float(item.get("end_time", item.get("end", 0.0)) or 0.0)
            except (AttributeError, TypeError, ValueError):
                continue
            if duration > 0:
                start = max(0.0, min(start, duration))
                end = max(0.0, min(end, duration))
            if end <= start:
                continue
            if start < last_end and last_end - start < 0.06:
                start = last_end
            if end <= start:
                continue
            normalized.append({"start_time": start, "end_time": end})
            last_end = max(last_end, end)
        if duration > 0 and normalized:
            first = normalized[0]
            if first["start_time"] > 0.18:
                normalized.insert(0, {"start_time": 0.0, "end_time": first["start_time"]})
            last = normalized[-1]
            if duration - last["end_time"] > 0.18:
                normalized.append({"start_time": last["end_time"], "end_time": duration})
        return normalized

    def build_video_copywriting_fixed_scenes(self, duration):
        duration = max(float(duration or 0.0), 0.0)
        if duration <= 0:
            return []
        scenes = []
        step = 1.5
        start = 0.0
        while start < duration:
            end = min(start + step, duration)
            scenes.append({"start_time": start, "end_time": end})
            start = end
        return scenes

    def build_video_copywriting_clip_ranges(self, scenes, duration, target_seconds=18.0):
        duration = max(float(duration or 0.0), 0.0)
        if duration <= 0 and scenes:
            duration = max(float(item.get("end_time", 0.0) or 0.0) for item in scenes)
        if duration <= 0:
            return []
        sorted_scenes = self.normalize_video_copywriting_scenes(scenes, duration)
        if not sorted_scenes:
            sorted_scenes = self.build_video_copywriting_fixed_scenes(duration)

        clips = []
        current_start = 0.0
        current_scenes = []
        for scene in sorted_scenes:
            current_scenes.append(scene)
            scene_end = float(scene.get("end_time", 0.0) or 0.0)
            if scene_end - current_start >= target_seconds and duration - scene_end > 6:
                clips.append({"start_time": current_start, "end_time": scene_end, "scenes": current_scenes})
                current_start = scene_end
                current_scenes = []
        if current_scenes:
            clips.append({"start_time": current_start, "end_time": duration, "scenes": current_scenes})
        if len(clips) > 1 and clips[-1]["end_time"] - clips[-1]["start_time"] < 6:
            tail = clips.pop()
            clips[-1]["end_time"] = tail["end_time"]
            clips[-1]["scenes"].extend(tail.get("scenes", []))
        return clips

    def prepare_video_copywriting_clip_slices(self, video_path, clips, task_id):
        clips = [dict(item) for item in clips or []]
        total = len(clips)
        if not total:
            return clips
        if os.environ.get("SHUYING_ENABLE_LOCAL_SLICES", "").strip().lower() not in {"1", "true", "yes", "on"}:
            self.append_video_copywriting_backend_progress(
                "切片处理",
                0.22,
                f"已启用高速全片时间轴证据，跳过未使用的本地切片 | 片段 {total}",
                task_id=task_id,
                force=True,
            )
            return clips
        ffmpeg = get_ffmpeg_path()
        slice_root = Path(tempfile.gettempdir()) / "video_copywriting_slices" / f"task_{task_id}"
        slice_root.mkdir(parents=True, exist_ok=True)
        manifest = []
        self.append_video_copywriting_backend_progress("切片处理", 0.18, f"正在【本地】切割视频片段 0/{total}", task_id=task_id, force=True)
        self.after(
            0,
            lambda: self.set_video_copywriting_progress(
                0.18,
                "切片处理中",
                hint=f"正在【本地】切割视频片段 0/{total}",
                cap=0.22,
                running=True,
            ),
        )
        if not ffmpeg:
            self.append_backend_log("切片处理跳过：未找到 ffmpeg，将直接使用原视频时间轴继续识别", level="ERROR")
            return clips
        creationflags = get_background_process_creationflags()
        for index, clip in enumerate(clips, 1):
            if task_id != self.video_copywriting_task_id:
                return clips
            start = max(float(clip.get("start_time", 0.0) or 0.0), 0.0)
            end = max(float(clip.get("end_time", start) or start), start)
            length = max(end - start, 0.05)
            output_path = slice_root / f"slice_{index:04d}_{int(start * 1000)}_{int(end * 1000)}.mp4"
            ratio = (index - 1) / max(total, 1)
            global_ratio = 0.18 + ratio * 0.04
            detail = f"正在【本地】切割视频片段 {index}/{total} | {self.format_video_copywriting_time(start)}-{self.format_video_copywriting_time(end)}"
            self.append_video_copywriting_backend_progress("切片处理", global_ratio, detail, task_id=task_id, force=index == 1)
            self.after(
                0,
                lambda global_ratio=global_ratio, detail=detail: self.set_video_copywriting_progress(
                    global_ratio,
                    "切片处理中",
                    hint=detail,
                    cap=0.22,
                    running=True,
                ),
            )
            saved = False
            try:
                result = subprocess.run(
                    [
                        str(ffmpeg),
                        "-y",
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-ss",
                        f"{start:.3f}",
                        "-t",
                        f"{length:.3f}",
                        "-i",
                        video_path,
                        "-map",
                        "0",
                        "-c",
                        "copy",
                        "-avoid_negative_ts",
                        "make_zero",
                        str(output_path),
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=creationflags,
                    env=build_background_process_env(thread_budget=2),
                    timeout=max(18, min(180, length * 3 + 12)),
                )
                saved = result.returncode == 0 and output_path.exists() and output_path.stat().st_size > 0
            except Exception:
                saved = False
            if saved:
                clip["slice_path"] = str(output_path)
            manifest.append(
                {
                    "index": index,
                    "start_time": start,
                    "end_time": end,
                    "slice_path": str(output_path) if saved else "",
                    "saved": bool(saved),
                }
            )
        try:
            manifest_path = slice_root / "slices.json"
            with open(manifest_path, "w", encoding="utf-8") as file:
                json.dump(manifest, file, ensure_ascii=False, indent=2)
            self.video_copywriting_slice_manifest_path = str(manifest_path)
        except OSError:
            pass
        saved_count = sum(1 for item in manifest if item.get("saved"))
        self.append_video_copywriting_backend_progress("切片处理", 0.22, f"本地切片完成 {saved_count}/{total}，清单：{slice_root}", task_id=task_id, force=True)
        return clips
