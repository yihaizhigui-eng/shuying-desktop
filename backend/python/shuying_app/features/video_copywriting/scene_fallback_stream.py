# -*- coding: utf-8 -*-
"""Scene detection OpenCV stream helpers."""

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


def configure_scene_fallback_stream_dependencies(**deps):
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


class VideoCopywritingSceneFallbackStreamMixin:
        def open_video_copywriting_scenedetect_stream(self, video_path, fps=0.0):
            try:
                import cv2
                from scenedetect.backends.opencv import VideoCaptureAdapter
            except Exception:
                cv2 = None
                VideoCaptureAdapter = None

            if cv2 is not None and VideoCaptureAdapter is not None:
                for label, constant_name in VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES:
                    acceleration = getattr(cv2, constant_name, None)
                    cap_ffmpeg = getattr(cv2, "CAP_FFMPEG", None)
                    hw_prop = getattr(cv2, "CAP_PROP_HW_ACCELERATION", None)
                    if acceleration is None or cap_ffmpeg is None or hw_prop is None:
                        continue
                    cap = None
                    try:
                        cap = cv2.VideoCapture(str(video_path), cap_ffmpeg, [hw_prop, acceleration])
                        if not cap or not cap.isOpened():
                            if cap:
                                cap.release()
                            continue
                        ok, frame = cap.read()
                        if not ok or frame is None:
                            cap.release()
                            continue
                        try:
                            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        except Exception:
                            pass
                        frame_rate = fps if fps and fps > 0 else None
                        return VideoCaptureAdapter(cap, frame_rate=frame_rate, max_read_attempts=12), label, cap
                    except Exception:
                        try:
                            if cap:
                                cap.release()
                        except Exception:
                            pass
                        continue

            from scenedetect import open_video
            return open_video(str(video_path), backend="opencv"), "CPU/OpenCV 解码", None
