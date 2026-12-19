# -*- coding: utf-8 -*-
"""Video copywriting organized timeline cache helpers."""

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



def configure_video_copywriting_cache_timeline_dependencies(**deps):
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


class VideoCopywritingCacheTimelineMixin:
    def build_video_copywriting_organized_timeline_cache_key(self, raw_timeline, audio_segments=None, subtitles=None):
        audio_digest_source = "\n".join(
            f"{float((item or {}).get('start', 0.0) or 0.0):.2f}|{float((item or {}).get('end', 0.0) or 0.0):.2f}|{str((item or {}).get('text', '') or '')[:80]}"
            for item in (audio_segments or [])[:2400]
            if isinstance(item, dict)
        )
        subtitle_digest_source = "\n".join(
            f"{float((item or {}).get('start', 0.0) or 0.0):.2f}|{float((item or {}).get('end', 0.0) or 0.0):.2f}|{str((item or {}).get('text', '') or '')[:80]}"
            for item in (subtitles or [])[:2400]
            if isinstance(item, dict)
        )
        source = {
            "version": VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION,
            "timeline": hashlib.sha1(str(raw_timeline or "").encode("utf-8", errors="ignore")).hexdigest(),
            "audio": hashlib.sha1(audio_digest_source.encode("utf-8", errors="ignore")).hexdigest(),
            "subtitles": hashlib.sha1(subtitle_digest_source.encode("utf-8", errors="ignore")).hexdigest(),
            "hardware": self.probe_video_copywriting_hardware_profile().get("signature", ""),
        }
        return hashlib.sha1(json.dumps(source, ensure_ascii=False, sort_keys=True).encode("utf-8", errors="ignore")).hexdigest()

    def get_video_copywriting_organized_timeline_cache_dir(self):
        candidates = [
            modular_paths.runtime_state_dir() / "cache" / "video_copywriting_organized_timeline",
            BASE_DIR / "cache" / "video_copywriting_organized_timeline",
        ]
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip() or os.environ.get("APPDATA", "").strip()
        if local_app_data:
            candidates.insert(0, Path(local_app_data) / "ShuYingAI" / "cache" / "video_copywriting_organized_timeline")
        for path in candidates:
            try:
                path.mkdir(parents=True, exist_ok=True)
                return path
            except OSError:
                continue
        return None

    def get_video_copywriting_organized_timeline_cache_path(self, cache_key):
        cache_dir = self.get_video_copywriting_organized_timeline_cache_dir()
        if not cache_dir or not cache_key:
            return None
        return cache_dir / f"{cache_key}.json"

    def load_video_copywriting_organized_timeline_cache(self, cache_key):
        cache_path = self.get_video_copywriting_organized_timeline_cache_path(cache_key)
        if not cache_path or not cache_path.exists():
            return None
        try:
            payload = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, json.JSONDecodeError):
            return None
        if not isinstance(payload, dict) or payload.get("version") != VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION:
            return None
        if not str(payload.get("timeline") or "").strip():
            return None
        return payload

    def save_video_copywriting_organized_timeline_cache(self, cache_key, timeline, stats, evidence_graph):
        cache_path = self.get_video_copywriting_organized_timeline_cache_path(cache_key)
        if not cache_path or not str(timeline or "").strip():
            return False
        payload = {
            "version": VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "timeline": str(timeline or "").strip(),
            "stats": stats if isinstance(stats, dict) else {},
            "evidence_graph": evidence_graph if isinstance(evidence_graph, dict) else {},
        }
        try:
            temp_path = cache_path.with_name(f"{cache_path.name}.{uuid.uuid4().hex}.tmp")
            temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp_path, cache_path)
            return True
        except OSError:
            return False
