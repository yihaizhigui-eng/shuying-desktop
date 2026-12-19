# -*- coding: utf-8 -*-
"""Video copywriting media probing helpers."""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

from shuying_app.services.process_manager import (
    build_background_process_env,
    get_background_process_creationflags,
)

_deps = {}
LOCAL_SENSING_VERSION = ""
RUNTIME_DIR = Path(".")
SEMANTIC_VISION_VERSION = ""
SPEAKER_TRACK_VERSION = ""
VENDOR_DIR = Path(".")
VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION = ""
VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION = ""
VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = ""
VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = ""
VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION = ""
VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = ""
VIDEO_COPYWRITING_SCENE_CACHE_VERSION = ""
VIDEO_HWACCEL_DIRS = ()


def configure_runtime_media_probe_dependencies(**deps):
    global LOCAL_SENSING_VERSION, RUNTIME_DIR, SEMANTIC_VISION_VERSION, SPEAKER_TRACK_VERSION, VENDOR_DIR, VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION, VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION, VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION, VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION, VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION, VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE, VIDEO_COPYWRITING_SCENE_CACHE_VERSION, VIDEO_HWACCEL_DIRS
    _deps.update(deps)
    LOCAL_SENSING_VERSION = deps.get("LOCAL_SENSING_VERSION", LOCAL_SENSING_VERSION)
    RUNTIME_DIR = deps.get("RUNTIME_DIR", RUNTIME_DIR)
    SEMANTIC_VISION_VERSION = deps.get("SEMANTIC_VISION_VERSION", SEMANTIC_VISION_VERSION)
    SPEAKER_TRACK_VERSION = deps.get("SPEAKER_TRACK_VERSION", SPEAKER_TRACK_VERSION)
    VENDOR_DIR = deps.get("VENDOR_DIR", VENDOR_DIR)
    VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION", VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION)
    VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION", VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION)
    VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = deps.get("VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION", VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION)
    VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = deps.get("VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION", VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION)
    VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION", VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION)
    VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = deps.get("VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE", VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE)
    VIDEO_COPYWRITING_SCENE_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_SCENE_CACHE_VERSION", VIDEO_COPYWRITING_SCENE_CACHE_VERSION)
    VIDEO_HWACCEL_DIRS = deps.get("VIDEO_HWACCEL_DIRS", VIDEO_HWACCEL_DIRS)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting runtime diagnostics dependency not configured: {name}")
    return value



def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_ffprobe_path(*args, **kwargs):
    return _dep("get_ffprobe_path")(*args, **kwargs)


def get_funasr_model_path(*args, **kwargs):
    return _dep("get_funasr_model_path")(*args, **kwargs)


def get_video_clip_prepare_workers(*args, **kwargs):
    return _dep("get_video_clip_prepare_workers")(*args, **kwargs)


def get_video_copywriting_plugin_resource_plan(*args, **kwargs):
    return _dep("get_video_copywriting_plugin_resource_plan")(*args, **kwargs)


def iter_ffmpeg_video_input_commands(*args, **kwargs):
    return _dep("iter_ffmpeg_video_input_commands")(*args, **kwargs)


class VideoCopywritingRuntimeMediaProbeMixin:
    def probe_video_copywriting_media_info(self, video_path):
        info = {
            "duration": 0.0,
            "width": 0,
            "height": 0,
            "fps": 0.0,
            "codec": "",
            "bit_rate": 0,
            "has_audio": False,
            "audio_codec": "",
            "audio_channels": 0,
        }
        ffprobe = get_ffprobe_path()
        if not ffprobe:
            return info
        try:
            creationflags = get_background_process_creationflags()
            result = subprocess.run(
                [
                    str(ffprobe),
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration,bit_rate:stream=codec_type,width,height,codec_name,avg_frame_rate,r_frame_rate,bit_rate,channels",
                    "-of",
                    "json",
                    video_path,
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
                env=build_background_process_env(thread_budget=1),
                timeout=12,
            )
            if result.returncode != 0:
                return info
            payload = json.loads(result.stdout or "{}")
            format_info = payload.get("format", {}) if isinstance(payload, dict) else {}
            streams = payload.get("streams", []) if isinstance(payload, dict) else []
            stream = next(
                (item for item in streams if isinstance(item, dict) and item.get("codec_type") == "video"),
                streams[0] if streams else {},
            )
            audio_stream = next(
                (item for item in streams if isinstance(item, dict) and item.get("codec_type") == "audio"),
                {},
            )
            info["duration"] = max(float(format_info.get("duration") or 0), 0.0)
            info["width"] = int(stream.get("width") or 0)
            info["height"] = int(stream.get("height") or 0)
            info["codec"] = str(stream.get("codec_name") or "").strip()
            info["fps"] = self.parse_video_copywriting_frame_rate(stream.get("avg_frame_rate") or stream.get("r_frame_rate"))
            bit_rate = stream.get("bit_rate") or format_info.get("bit_rate") or 0
            info["bit_rate"] = int(float(bit_rate or 0))
            info["has_audio"] = bool(audio_stream)
            info["audio_codec"] = str(audio_stream.get("codec_name") or "").strip()
            info["audio_channels"] = int(audio_stream.get("channels") or 0)
        except Exception:
            return info
        return info

    def probe_video_copywriting_duration(self, video_path):
        ffprobe = get_ffprobe_path()
        if not ffprobe:
            return 0.0
        try:
            creationflags = get_background_process_creationflags()
            result = subprocess.run(
                [
                    str(ffprobe),
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    video_path,
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
                env=build_background_process_env(thread_budget=1),
                timeout=10,
            )
            if result.returncode == 0:
                return max(float((result.stdout or "0").strip() or 0), 0.0)
        except Exception:
            return 0.0
        return 0.0
