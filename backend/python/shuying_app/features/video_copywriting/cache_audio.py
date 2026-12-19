# -*- coding: utf-8 -*-
"""Video copywriting audio transcript cache helpers."""

from __future__ import annotations

import hashlib
import json
import math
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
_deps = {}
VIDEO_COPYWRITING_AUDIO_WORD_TIMESTAMPS_VERSION = "faster-whisper-word-timestamps-v1"



def configure_video_copywriting_cache_audio_dependencies(**deps):
    global BASE_DIR, SEMANTIC_VISION_VERSION, VENDOR_DIR, VIDEO_COPYWRITING_AUDIO_CACHE_VERSION, VIDEO_COPYWRITING_DEPENDENCY_FAILURE_TTL_SECONDS, VIDEO_COPYWRITING_DEPENDENCY_INSTALL_CACHE_VERSION, VIDEO_COPYWRITING_OCR_CACHE_VERSION, VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION, VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION, VIDEO_COPYWRITING_SCENE_CACHE_VERSION, VIDEO_COPYWRITING_VISION_EMBED_VERSION, VIDEO_COPYWRITING_VISUAL_EMBED_CACHE_VERSION, WHISPER_CHINESE_PROMPT
    _deps.update(deps)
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


def get_asr_model_label(*args, **kwargs):
    func = _deps.get("get_asr_model_label")
    if callable(func):
        return func(*args, **kwargs)
    value = args[0] if args else ""
    try:
        return Path(str(value or "")).name or str(value or "")
    except Exception:
        return str(value or "")


def _normalized_cached_words(words):
    if not isinstance(words, list) or not words:
        return None
    result = []
    for word in words:
        if not isinstance(word, dict):
            return None
        try:
            start = float(word.get("start"))
            end = float(word.get("end"))
        except (TypeError, ValueError):
            return None
        if not math.isfinite(start) or not math.isfinite(end) or start < 0.0 or end < start:
            return None
        copied = dict(word)
        copied["start"] = start
        copied["end"] = end
        copied["word"] = str(copied.get("word", "") or "")
        result.append(copied)
    return result


class VideoCopywritingCacheAudioMixin:
    def get_video_copywriting_audio_cache_dir(self):
        candidates = [
            modular_paths.runtime_state_dir() / "cache" / "video_copywriting_audio",
            BASE_DIR / "cache" / "video_copywriting_audio",
            Path(tempfile.gettempdir()) / "shuying_ai" / "video_copywriting_audio",
        ]
        for path in candidates:
            try:
                path.mkdir(parents=True, exist_ok=True)
                return path
            except OSError:
                continue
        return None

    def build_video_copywriting_audio_cache_key(
        self,
        video_path,
        duration,
        whisper_model,
        require_word_timestamps=False,
    ):
        try:
            video = Path(video_path).resolve()
            video_stat = video.stat()
            model = Path(whisper_model).resolve()
            model_stat_path = model / "model.bin" if model.is_dir() and (model / "model.bin").exists() else model
            model_stat = model_stat_path.stat()
        except OSError:
            return ""
        payload = {
            "version": VIDEO_COPYWRITING_AUDIO_CACHE_VERSION,
            "video": str(video).lower(),
            "video_size": int(video_stat.st_size),
            "video_mtime_ns": int(getattr(video_stat, "st_mtime_ns", int(video_stat.st_mtime * 1000000000))),
            "duration": round(float(duration or 0.0), 2),
            "model": get_asr_model_label(model),
            "model_size": int(model_stat.st_size),
            "model_mtime_ns": int(getattr(model_stat, "st_mtime_ns", int(model_stat.st_mtime * 1000000000))),
            "decode_policy": "auto-language+silero-vad-500ms",
            "output": (
                VIDEO_COPYWRITING_AUDIO_WORD_TIMESTAMPS_VERSION
                if require_word_timestamps
                else "srt+txt"
            ),
        }
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def load_video_copywriting_audio_cache(
        self,
        video_path,
        duration,
        whisper_model,
        require_word_timestamps=False,
    ):
        cache_dir = self.get_video_copywriting_audio_cache_dir()
        key = self.build_video_copywriting_audio_cache_key(
            video_path,
            duration,
            whisper_model,
            require_word_timestamps=require_word_timestamps,
        )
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
        if not isinstance(payload, dict) or payload.get("version") != VIDEO_COPYWRITING_AUDIO_CACHE_VERSION:
            return None
        if require_word_timestamps and payload.get("word_timestamps_version") != VIDEO_COPYWRITING_AUDIO_WORD_TIMESTAMPS_VERSION:
            return None
        segments = payload.get("segments", [])
        if not isinstance(segments, list):
            return None
        cleaned = []
        for item in segments:
            try:
                start = max(float(item.get("start", 0.0) or 0.0), 0.0)
                end = max(float(item.get("end", start) or start), start)
                text = str(item.get("text", "") or "").strip()
            except (AttributeError, TypeError, ValueError):
                continue
            if text:
                copied = {"start": start, "end": end, "text": text}
                words = _normalized_cached_words(item.get("words"))
                if require_word_timestamps and not words:
                    return None
                if words:
                    copied["words"] = words
                cleaned.append(copied)
        info = {
            "enabled": bool(cleaned),
            "status": f"已读取音频 ASR 缓存，共 {len(cleaned)} 行",
            "line_count": len(cleaned),
            "model": str(payload.get("model") or Path(whisper_model).name),
            "cache": True,
        }
        return cleaned, info, cache_path

    def save_video_copywriting_audio_cache(
        self,
        video_path,
        duration,
        whisper_model,
        segments,
        info,
        require_word_timestamps=False,
    ):
        cache_dir = self.get_video_copywriting_audio_cache_dir()
        key = self.build_video_copywriting_audio_cache_key(
            video_path,
            duration,
            whisper_model,
            require_word_timestamps=require_word_timestamps,
        )
        if not cache_dir or not key:
            return None
        cache_path = cache_dir / f"{key}.json"
        payload = {
            "version": VIDEO_COPYWRITING_AUDIO_CACHE_VERSION,
            "model": get_asr_model_label(whisper_model),
            "decode_policy": "auto-language+silero-vad-500ms",
            "output": (
                VIDEO_COPYWRITING_AUDIO_WORD_TIMESTAMPS_VERSION
                if require_word_timestamps
                else "srt+txt"
            ),
            "word_timestamps_version": (
                VIDEO_COPYWRITING_AUDIO_WORD_TIMESTAMPS_VERSION
                if require_word_timestamps
                else ""
            ),
            "status": (info or {}).get("status", ""),
            "duration": round(float(duration or 0.0), 3),
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "segments": [],
        }
        for item in segments or []:
            text = str(item.get("text", "") or "").strip()
            if not text:
                continue
            cached_segment = {
                "start": round(float(item.get("start", 0.0) or 0.0), 6),
                "end": round(float(item.get("end", 0.0) or 0.0), 6),
                "text": text,
            }
            words = _normalized_cached_words(item.get("words"))
            if require_word_timestamps and not words:
                return None
            if words:
                cached_segment["words"] = [
                    {
                        **word,
                        "start": round(float(word["start"]), 6),
                        "end": round(float(word["end"]), 6),
                    }
                    for word in words
                ]
            payload["segments"].append(cached_segment)
        try:
            with open(cache_path, "w", encoding="utf-8") as file:
                json.dump(payload, file, ensure_ascii=False, indent=2)
            return cache_path
        except OSError:
            return None
