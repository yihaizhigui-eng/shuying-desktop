# -*- coding: utf-8 -*-
"""Hardware-accelerated scene runtime setup."""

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


def configure_scene_hwaccel_runtime_dependencies(**deps):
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


class VideoCopywritingSceneHwaccelRuntimeMixin:
    def get_video_copywriting_hwaccel_alias_path(self, video_path):
        source = Path(video_path)
        try:
            source = source.resolve()
        except OSError:
            source = Path(video_path)
        text = str(source)
        if text.isascii():
            return source, None
        try:
            stat = source.stat()
        except OSError:
            return source, None
        alias_dir = Path(tempfile.gettempdir()) / "shuying_hwaccel_alias"
        try:
            alias_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            return source, None
        digest = hashlib.sha1(f"{text}|{stat.st_size}|{stat.st_mtime_ns}".encode("utf-8", errors="ignore")).hexdigest()[:20]
        suffix = source.suffix if source.suffix and source.suffix.isascii() else ".mp4"
        alias = alias_dir / f"video_{digest}{suffix}"
        try:
            if alias.exists():
                alias_stat = alias.stat()
                if alias_stat.st_size == stat.st_size:
                    return alias, "ASCII 硬链接别名"
                alias.unlink()
            os.link(source, alias)
            return alias, "ASCII 硬链接别名"
        except OSError:
            try:
                if alias.exists() and alias.stat().st_size == stat.st_size:
                    return alias, "ASCII 路径别名"
            except OSError:
                pass
        return source, None

    def prepare_video_copywriting_hwaccel_plugin_runtime(self, plugin_name=""):
        plugin_name = str(plugin_name or "").lower()
        for hwaccel_dir in VIDEO_HWACCEL_DIRS:
            candidates = [hwaccel_dir]
            if "pynv" in plugin_name or "nv" in plugin_name:
                candidates.extend(
                    [
                        hwaccel_dir / "PyNvVideoCodec",
                        hwaccel_dir / "nvidia" / "cuda_runtime" / "bin",
                        hwaccel_dir.parent / "vendor" / "nvidia" / "cuda_runtime" / "bin",
                    ]
                )
            elif "decord" in plugin_name:
                candidates.append(hwaccel_dir / "decord")
            else:
                candidates.extend([hwaccel_dir / "PyNvVideoCodec", hwaccel_dir / "decord"])
            for dll_dir in candidates:
                add_runtime_dll_directory(dll_dir)

    def convert_video_copywriting_rgb_frame_to_transnet_input(self, frame, cv2_module, np_module):
        arr = np_module.asarray(frame)
        if arr.ndim != 3 or arr.shape[2] < 3:
            raise ValueError("视频插件返回的帧格式不是 RGB/BGR 三通道")
        if arr.shape[2] > 3:
            arr = arr[:, :, :3]
        resized = cv2_module.resize(arr, (48, 27), interpolation=cv2_module.INTER_AREA)
        return resized.astype(np_module.float32, copy=False)
