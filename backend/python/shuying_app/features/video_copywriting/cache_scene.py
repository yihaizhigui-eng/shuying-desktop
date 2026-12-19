# -*- coding: utf-8 -*-
"""Video copywriting scene cache helpers."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import sys
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path

from shuying_app.config import paths as modular_paths

BASE_DIR = None
SEMANTIC_VISION_VERSION = None
VENDOR_DIR = None
VIDEO_COPYWRITING_AUDIO_CACHE_VERSION = None
VIDEO_COPYWRITING_DEPENDENCY_FAILURE_TTL_SECONDS = None
VIDEO_COPYWRITING_DEPENDENCY_INSTALL_CACHE_VERSION = None
VIDEO_COPYWRITING_OCR_CACHE_VERSION = None
VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = None
VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION = None
VIDEO_COPYWRITING_SCENE_CACHE_VERSION = None
VIDEO_COPYWRITING_VISION_EMBED_VERSION = None
VIDEO_COPYWRITING_VISUAL_EMBED_CACHE_VERSION = None
WHISPER_CHINESE_PROMPT = None



def configure_video_copywriting_cache_scene_dependencies(**deps):
    global BASE_DIR, SEMANTIC_VISION_VERSION, VENDOR_DIR, VIDEO_COPYWRITING_AUDIO_CACHE_VERSION, VIDEO_COPYWRITING_DEPENDENCY_FAILURE_TTL_SECONDS, VIDEO_COPYWRITING_DEPENDENCY_INSTALL_CACHE_VERSION, VIDEO_COPYWRITING_OCR_CACHE_VERSION, VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION, VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION, VIDEO_COPYWRITING_SCENE_CACHE_VERSION, VIDEO_COPYWRITING_VISION_EMBED_VERSION, VIDEO_COPYWRITING_VISUAL_EMBED_CACHE_VERSION, WHISPER_CHINESE_PROMPT
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    SEMANTIC_VISION_VERSION = deps.get("SEMANTIC_VISION_VERSION", SEMANTIC_VISION_VERSION)
    VENDOR_DIR = deps.get("VENDOR_DIR", VENDOR_DIR)
    VIDEO_COPYWRITING_AUDIO_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_AUDIO_CACHE_VERSION", VIDEO_COPYWRITING_AUDIO_CACHE_VERSION)
    VIDEO_COPYWRITING_DEPENDENCY_FAILURE_TTL_SECONDS = deps.get("VIDEO_COPYWRITING_DEPENDENCY_FAILURE_TTL_SECONDS", VIDEO_COPYWRITING_DEPENDENCY_FAILURE_TTL_SECONDS)
    VIDEO_COPYWRITING_DEPENDENCY_INSTALL_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_DEPENDENCY_INSTALL_CACHE_VERSION", VIDEO_COPYWRITING_DEPENDENCY_INSTALL_CACHE_VERSION)
    VIDEO_COPYWRITING_OCR_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_OCR_CACHE_VERSION", VIDEO_COPYWRITING_OCR_CACHE_VERSION)
    VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = deps.get("VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION", VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION)
    VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION", VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION)
    VIDEO_COPYWRITING_SCENE_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_SCENE_CACHE_VERSION", VIDEO_COPYWRITING_SCENE_CACHE_VERSION)
    VIDEO_COPYWRITING_VISION_EMBED_VERSION = deps.get("VIDEO_COPYWRITING_VISION_EMBED_VERSION", VIDEO_COPYWRITING_VISION_EMBED_VERSION)
    VIDEO_COPYWRITING_VISUAL_EMBED_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_VISUAL_EMBED_CACHE_VERSION", VIDEO_COPYWRITING_VISUAL_EMBED_CACHE_VERSION)
    WHISPER_CHINESE_PROMPT = deps.get("WHISPER_CHINESE_PROMPT", WHISPER_CHINESE_PROMPT)


class VideoCopywritingCacheSceneMixin:
    def get_video_copywriting_scene_cache_dir(self):
        candidates = [
            modular_paths.runtime_state_dir() / "cache" / "video_copywriting_scenes",
            BASE_DIR / "cache" / "video_copywriting_scenes",
            Path(tempfile.gettempdir()) / "shuying_ai" / "video_copywriting_scenes",
        ]
        for path in candidates:
            try:
                path.mkdir(parents=True, exist_ok=True)
                return path
            except OSError:
                continue
        return None

    def build_video_copywriting_scene_cache_key(self, video_path, duration):
        try:
            path = Path(video_path).resolve()
            stat = path.stat()
        except OSError:
            return ""
        media_info = getattr(self, "video_copywriting_media_info", {}) or {}
        payload = {
            "version": VIDEO_COPYWRITING_SCENE_CACHE_VERSION,
            "path": str(path).lower(),
            "size": int(stat.st_size),
            "mtime_ns": int(getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1000000000))),
            "duration": round(float(duration or 0.0), 2),
            "width": int(media_info.get("width", 0) or 0),
            "height": int(media_info.get("height", 0) or 0),
            "fps": round(float(media_info.get("fps", 0.0) or 0.0), 3),
            "codec": str(media_info.get("codec") or ""),
        }
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def load_video_copywriting_scene_cache(self, video_path, duration):
        cache_dir = self.get_video_copywriting_scene_cache_dir()
        key = self.build_video_copywriting_scene_cache_key(video_path, duration)
        if not cache_dir or not key:
            return None
        cache_path = cache_dir / f"{key}.json"
        if not cache_path.exists():
            return None
        try:
            with open(cache_path, "r", encoding="utf-8") as file:
                payload = json.load(file)
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(payload, dict) or payload.get("version") != VIDEO_COPYWRITING_SCENE_CACHE_VERSION:
            return None
        cached_duration = float(payload.get("duration", 0.0) or 0.0)
        if duration > 0 and abs(cached_duration - float(duration or 0.0)) > 0.5:
            return None
        scenes = self.normalize_video_copywriting_scenes(payload.get("scenes", []), duration)
        if not scenes:
            return None
        source = str(payload.get("source") or "PySceneDetect 本地智能分镜缓存")
        return scenes, source, cache_path

    def save_video_copywriting_scene_cache(self, video_path, duration, scenes, source):
        cache_dir = self.get_video_copywriting_scene_cache_dir()
        key = self.build_video_copywriting_scene_cache_key(video_path, duration)
        if not cache_dir or not key or not scenes:
            return None
        cache_path = cache_dir / f"{key}.json"
        payload = {
            "version": VIDEO_COPYWRITING_SCENE_CACHE_VERSION,
            "source": str(source or "PySceneDetect 本地智能分镜"),
            "duration": round(float(duration or 0.0), 3),
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "scenes": [
                {
                    "start_time": round(float(item.get("start_time", 0.0) or 0.0), 3),
                    "end_time": round(float(item.get("end_time", 0.0) or 0.0), 3),
                }
                for item in scenes
                if float(item.get("end_time", 0.0) or 0.0) > float(item.get("start_time", 0.0) or 0.0)
            ],
        }
        try:
            with open(cache_path, "w", encoding="utf-8") as file:
                json.dump(payload, file, ensure_ascii=False, indent=2)
            return cache_path
        except OSError:
            return None
