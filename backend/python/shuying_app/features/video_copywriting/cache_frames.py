# -*- coding: utf-8 -*-
"""Video copywriting frame and visual embedding cache helpers."""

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



def configure_video_copywriting_cache_frames_dependencies(**deps):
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


class VideoCopywritingCacheFramesMixin:
    def get_video_copywriting_frame_cache_dir(self, video_path):
        if os.environ.get("SHUYING_DISABLE_FRAME_CACHE", "").strip().lower() in {"1", "true", "yes", "on"}:
            return None
        path = Path(str(video_path or ""))
        try:
            stat = path.stat()
            source = f"{path.resolve()}|{stat.st_size}|{getattr(stat, 'st_mtime_ns', int(stat.st_mtime * 1000000000))}"
        except OSError:
            source = str(path)
        digest = hashlib.sha1(source.encode("utf-8", errors="ignore")).hexdigest()[:24]
        candidates = [
            modular_paths.runtime_state_dir() / "cache" / "video_copywriting_frames" / digest,
            BASE_DIR / "cache" / "video_copywriting_frames" / digest,
            Path(tempfile.gettempdir()) / "shuying_ai" / "video_copywriting_frames" / digest,
        ]
        for cache_dir in candidates:
            try:
                cache_dir.mkdir(parents=True, exist_ok=True)
                return cache_dir
            except OSError:
                continue
        return None

    def get_video_copywriting_visual_embedding_cache_dir(self):
        if os.environ.get("SHUYING_DISABLE_VISUAL_EMBED_CACHE", "").strip().lower() in {"1", "true", "yes", "on"}:
            return None
        candidates = [
            modular_paths.runtime_state_dir() / "cache" / "video_copywriting_visual_embeddings",
            BASE_DIR / "cache" / "video_copywriting_visual_embeddings",
            Path(tempfile.gettempdir()) / "shuying_ai" / "video_copywriting_visual_embeddings",
        ]
        configured_root = os.environ.get("SHUYING_CACHE_DIR", "").strip()
        if configured_root:
            candidates.insert(0, Path(configured_root) / "video_copywriting_visual_embeddings")
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip() or os.environ.get("APPDATA", "").strip()
        if local_app_data:
            candidates.insert(0, Path(local_app_data) / "ShuYingAI" / "cache" / "video_copywriting_visual_embeddings")
        for cache_dir in candidates:
            try:
                cache_dir.mkdir(parents=True, exist_ok=True)
                return cache_dir
            except OSError:
                continue
        return None

    def build_video_copywriting_visual_embedding_cache_key(self, frame_path):
        path = Path(str(frame_path or ""))
        try:
            stat = path.stat()
            source = {
                "version": VIDEO_COPYWRITING_VISUAL_EMBED_CACHE_VERSION,
                "embed_version": VIDEO_COPYWRITING_VISION_EMBED_VERSION,
                "semantic_version": SEMANTIC_VISION_VERSION,
                "path": str(path.resolve()).lower(),
                "size": int(stat.st_size),
                "mtime_ns": int(getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1000000000))),
            }
        except OSError:
            source = {
                "version": VIDEO_COPYWRITING_VISUAL_EMBED_CACHE_VERSION,
                "embed_version": VIDEO_COPYWRITING_VISION_EMBED_VERSION,
                "semantic_version": SEMANTIC_VISION_VERSION,
                "path": str(path).lower(),
            }
        return hashlib.sha1(json.dumps(source, ensure_ascii=False, sort_keys=True).encode("utf-8", errors="ignore")).hexdigest()[:28]

    def load_video_copywriting_visual_embedding_cache(self, frame_path):
        cache_key = self.build_video_copywriting_visual_embedding_cache_key(frame_path)
        memory_cache = getattr(self, "video_copywriting_visual_embedding_cache", {}) or {}
        cached = memory_cache.get(cache_key)
        if isinstance(cached, dict):
            embedding = dict(cached)
            embedding["cache_hit"] = True
            return embedding
        cache_dir = self.get_video_copywriting_visual_embedding_cache_dir()
        if not cache_dir:
            return None
        cache_path = cache_dir / f"{cache_key}.json"
        if not cache_path.exists():
            return None
        try:
            payload = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if payload.get("version") != VIDEO_COPYWRITING_VISUAL_EMBED_CACHE_VERSION:
            return None
        embedding = payload.get("embedding")
        if not isinstance(embedding, dict) or not embedding.get("vector"):
            return None
        try:
            lock = getattr(self, "video_copywriting_visual_embedding_cache_lock", None)
            if lock:
                with lock:
                    memory_cache = getattr(self, "video_copywriting_visual_embedding_cache", {}) or {}
                    memory_cache[cache_key] = dict(embedding)
                    if len(memory_cache) > 2000:
                        for old_key in list(memory_cache.keys())[:400]:
                            memory_cache.pop(old_key, None)
                    self.video_copywriting_visual_embedding_cache = memory_cache
        except Exception:
            pass
        embedding = dict(embedding)
        embedding["cache_hit"] = True
        return embedding

    def save_video_copywriting_visual_embedding_cache(self, frame_path, embedding):
        if not isinstance(embedding, dict) or not embedding.get("vector"):
            return None
        stored_embedding = {key: value for key, value in dict(embedding).items() if key != "cache_hit"}
        cache_key = self.build_video_copywriting_visual_embedding_cache_key(frame_path)
        try:
            lock = getattr(self, "video_copywriting_visual_embedding_cache_lock", None)
            if lock:
                with lock:
                    memory_cache = getattr(self, "video_copywriting_visual_embedding_cache", {}) or {}
                    memory_cache[cache_key] = dict(stored_embedding)
                    if len(memory_cache) > 2000:
                        for old_key in list(memory_cache.keys())[:400]:
                            memory_cache.pop(old_key, None)
                    self.video_copywriting_visual_embedding_cache = memory_cache
        except Exception:
            pass
        cache_dir = self.get_video_copywriting_visual_embedding_cache_dir()
        if not cache_dir:
            return None
        cache_path = cache_dir / f"{cache_key}.json"
        payload = {
            "version": VIDEO_COPYWRITING_VISUAL_EMBED_CACHE_VERSION,
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "embedding": stored_embedding,
        }
        temp_path = cache_path.with_name(f"{cache_path.name}.{uuid.uuid4().hex}.tmp")
        try:
            temp_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            os.replace(temp_path, cache_path)
            return cache_path
        except OSError:
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except OSError:
                pass
        return None
