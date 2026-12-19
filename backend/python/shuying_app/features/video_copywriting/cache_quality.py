# -*- coding: utf-8 -*-
"""Video copywriting quality and dependency failure cache helpers."""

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



def configure_video_copywriting_cache_quality_dependencies(**deps):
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


class VideoCopywritingCacheQualityMixin:
    def get_video_copywriting_quality_cache_dir(self, name):
        name = re.sub(r"[^a-zA-Z0-9_.-]+", "_", str(name or "").strip()) or "quality_cache"
        candidates = [
            modular_paths.runtime_state_dir() / "cache" / name,
            BASE_DIR / "cache" / name,
        ]
        configured_root = os.environ.get("SHUYING_CACHE_DIR", "").strip()
        if configured_root:
            candidates.insert(0, Path(configured_root) / name)
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip() or os.environ.get("APPDATA", "").strip()
        if local_app_data:
            candidates.insert(0, Path(local_app_data) / "ShuYingAI" / "cache" / name)
        for path in candidates:
            try:
                path.mkdir(parents=True, exist_ok=True)
                return path
            except OSError:
                continue
        return None

    def build_video_copywriting_dependency_install_cache_key(self, package):
        source = {
            "version": VIDEO_COPYWRITING_DEPENDENCY_INSTALL_CACHE_VERSION,
            "engine": VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION,
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "executable": str(sys.executable),
            "vendor": str(VENDOR_DIR),
            "package": str(package or ""),
        }
        return hashlib.sha1(json.dumps(source, ensure_ascii=False, sort_keys=True).encode("utf-8", errors="ignore")).hexdigest()[:28]

    def get_video_copywriting_dependency_install_cache_path(self, package):
        cache_dir = self.get_video_copywriting_quality_cache_dir("video_copywriting_dependency_install")
        if not cache_dir or not str(package or "").strip():
            return None
        return cache_dir / f"{self.build_video_copywriting_dependency_install_cache_key(package)}.json"

    def load_video_copywriting_dependency_install_failure(self, package):
        cache_path = self.get_video_copywriting_dependency_install_cache_path(package)
        if not cache_path or not cache_path.exists():
            return None
        try:
            payload = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if payload.get("version") != VIDEO_COPYWRITING_DEPENDENCY_INSTALL_CACHE_VERSION:
            return None
        try:
            failed_at_epoch = float(payload.get("failed_at_epoch", 0.0) or 0.0)
        except (TypeError, ValueError):
            failed_at_epoch = 0.0
        if failed_at_epoch and time.time() - failed_at_epoch > VIDEO_COPYWRITING_DEPENDENCY_FAILURE_TTL_SECONDS:
            return None
        return payload

    def save_video_copywriting_dependency_install_failure(self, package, error):
        cache_path = self.get_video_copywriting_dependency_install_cache_path(package)
        if not cache_path:
            return False
        payload = {
            "version": VIDEO_COPYWRITING_DEPENDENCY_INSTALL_CACHE_VERSION,
            "engine": VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION,
            "package": str(package or ""),
            "failed_at": datetime.now().isoformat(timespec="seconds"),
            "failed_at_epoch": time.time(),
            "failed_at_monotonic": time.monotonic(),
            "ttl_seconds": VIDEO_COPYWRITING_DEPENDENCY_FAILURE_TTL_SECONDS,
            "error": str(error or "")[-1200:],
        }
        try:
            temp_path = cache_path.with_name(f"{cache_path.name}.{uuid.uuid4().hex}.tmp")
            temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp_path, cache_path)
            return True
        except OSError:
            return False

    def clear_video_copywriting_dependency_install_failure(self, package):
        cache_path = self.get_video_copywriting_dependency_install_cache_path(package)
        if not cache_path:
            return
        try:
            if cache_path.exists():
                cache_path.unlink()
        except OSError:
            pass

    def get_video_copywriting_quality_self_test_cache_path(self, video_path="", selected_model=""):
        cache_dir = self.get_video_copywriting_quality_cache_dir("video_copywriting_quality_self_test")
        if not cache_dir:
            return None
        return cache_dir / f"{self.build_video_copywriting_quality_self_test_key(video_path, selected_model)}.json"

    def load_video_copywriting_quality_self_test_cache(self, video_path="", selected_model="", require_passed=True):
        cache_path = self.get_video_copywriting_quality_self_test_cache_path(video_path, selected_model)
        if not cache_path or not cache_path.exists():
            return None
        try:
            payload = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if payload.get("version") != VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION:
            return None
        if payload.get("engine") != VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION:
            return None
        if require_passed and payload.get("status") != "passed":
            return None
        return payload

    def save_video_copywriting_quality_self_test_cache(self, video_path, selected_model, payload, status="passed"):
        cache_path = self.get_video_copywriting_quality_self_test_cache_path(video_path, selected_model)
        if not cache_path:
            return False
        payload = dict(payload or {})
        payload.update(
            {
                "version": VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION,
                "engine": VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION,
                "engine_signature": self.get_video_copywriting_quality_engine_signature(video_path, selected_model),
                "status": str(status or "passed"),
                "saved_at": datetime.now().isoformat(timespec="seconds"),
            }
        )
        try:
            temp_path = cache_path.with_name(f"{cache_path.name}.{uuid.uuid4().hex}.tmp")
            temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp_path, cache_path)
            return True
        except OSError:
            return False
