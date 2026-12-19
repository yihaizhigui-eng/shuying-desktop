# -*- coding: utf-8 -*-
"""Video copywriting OCR cache helpers."""

from __future__ import annotations

import hashlib
import json
import tempfile
import time
from pathlib import Path

from shuying_app.config import paths as modular_paths

BASE_DIR = None
VIDEO_COPYWRITING_OCR_CACHE_VERSION = None


def configure_video_copywriting_cache_ocr_dependencies(**deps):
    global BASE_DIR, VIDEO_COPYWRITING_OCR_CACHE_VERSION
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    VIDEO_COPYWRITING_OCR_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_OCR_CACHE_VERSION", VIDEO_COPYWRITING_OCR_CACHE_VERSION)


class VideoCopywritingCacheOcrMixin:
    def get_video_copywriting_ocr_cache_dir(self):
        candidates = [
            modular_paths.runtime_state_dir() / "cache" / "video_copywriting_ocr",
            BASE_DIR / "cache" / "video_copywriting_ocr",
            Path(tempfile.gettempdir()) / "shuying_ai" / "video_copywriting_ocr",
        ]
        for path in candidates:
            try:
                path.mkdir(parents=True, exist_ok=True)
                return path
            except OSError:
                continue
        return None

    def build_video_copywriting_ocr_cache_key(self, video_path, duration, subocr_dir, ocr_fps, min_subtitle_ms, target_language):
        try:
            video = Path(video_path).resolve()
            video_stat = video.stat()
        except OSError:
            return ""
        media_info = getattr(self, "video_copywriting_media_info", {}) or {}
        if (
            not media_info
            or int((media_info or {}).get("width", 0) or 0) <= 0
            or int((media_info or {}).get("height", 0) or 0) <= 0
            or float((media_info or {}).get("fps", 0.0) or 0.0) <= 0
        ):
            try:
                probed = self.probe_video_copywriting_media_info(str(video))
                if probed:
                    media_info = dict(probed)
                    self.video_copywriting_media_info = dict(probed)
            except Exception:
                media_info = media_info or {}
        payload = {
            "version": VIDEO_COPYWRITING_OCR_CACHE_VERSION,
            "video": str(video).lower(),
            "video_size": int(video_stat.st_size),
            "video_mtime_ns": int(getattr(video_stat, "st_mtime_ns", int(video_stat.st_mtime * 1000000000))),
            "duration": round(float(duration or 0.0), 2),
            "width": int(media_info.get("width", 0) or 0),
            "height": int(media_info.get("height", 0) or 0),
            "media_fps": round(float(media_info.get("fps", 0.0) or 0.0), 3),
            "codec": str(media_info.get("codec") or ""),
            "ocr_mode": "pipeline",
            "ocr_fps": int(ocr_fps),
            "min_subtitle_ms": int(min_subtitle_ms),
            "target_language": str(target_language or "auto"),
            "max_anchor_attempts": 4,
            "subocr_resources": self.build_video_copywriting_ocr_resource_fingerprint(subocr_dir),
        }
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def load_video_copywriting_ocr_cache(self, video_path, duration, subocr_dir, ocr_fps, min_subtitle_ms, target_language):
        cache_dir = self.get_video_copywriting_ocr_cache_dir()
        key = self.build_video_copywriting_ocr_cache_key(video_path, duration, subocr_dir, ocr_fps, min_subtitle_ms, target_language)
        if not cache_dir or not key:
            return None
        candidate_paths = [cache_dir / f"{key}.json"]
        try:
            video = Path(video_path).resolve()
            video_stat = video.stat()
            for path in sorted(cache_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True):
                if path not in candidate_paths:
                    candidate_paths.append(path)
        except OSError:
            video = None
            video_stat = None
        for cache_path in candidate_paths:
            if not cache_path.exists():
                continue
            try:
                with open(cache_path, "r", encoding="utf-8") as file:
                    payload = json.load(file)
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(payload, dict) or payload.get("version") != VIDEO_COPYWRITING_OCR_CACHE_VERSION:
                continue
            cached_duration = float(payload.get("duration", 0.0) or 0.0)
            if duration > 0 and cached_duration > 0 and abs(cached_duration - float(duration or 0.0)) > 0.5:
                continue
            if cache_path.name != f"{key}.json":
                video_payload = payload.get("video") if isinstance(payload.get("video"), dict) else {}
                if not video_payload or video is None or video_stat is None:
                    continue
                same_video = (
                    str(video_payload.get("path") or "") == str(video).lower()
                    and int(video_payload.get("size") or -1) == int(video_stat.st_size)
                    and int(video_payload.get("mtime_ns") or -1)
                    == int(getattr(video_stat, "st_mtime_ns", int(video_stat.st_mtime * 1000000000)))
                )
                if not same_video:
                    continue
            raw_subtitles = payload.get("subtitles")
            if not isinstance(raw_subtitles, list):
                continue
            subtitles = self.dedupe_video_copywriting_subtitles(raw_subtitles)
            if subtitles:
                return subtitles, cache_path
        return None

    def save_video_copywriting_ocr_cache(self, video_path, duration, subocr_dir, ocr_fps, min_subtitle_ms, target_language, subtitles):
        cache_dir = self.get_video_copywriting_ocr_cache_dir()
        key = self.build_video_copywriting_ocr_cache_key(video_path, duration, subocr_dir, ocr_fps, min_subtitle_ms, target_language)
        if not cache_dir or not key:
            return None
        cleaned = self.dedupe_video_copywriting_subtitles(subtitles)
        if not cleaned:
            return None
        try:
            video = Path(video_path).resolve()
            video_stat = video.stat()
        except OSError:
            return None
        cache_path = cache_dir / f"{key}.json"
        payload = {
            "version": VIDEO_COPYWRITING_OCR_CACHE_VERSION,
            "duration": round(float(duration or 0.0), 3),
            "video": {
                "path": str(video).lower(),
                "size": int(video_stat.st_size),
                "mtime_ns": int(getattr(video_stat, "st_mtime_ns", int(video_stat.st_mtime * 1000000000))),
            },
            "ocr_mode": "pipeline",
            "ocr_fps": int(ocr_fps),
            "min_subtitle_ms": int(min_subtitle_ms),
            "target_language": str(target_language or "auto"),
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "subtitles": [
                {
                    "start": round(float(item.get("start", 0.0) or 0.0), 3),
                    "end": round(float(item.get("end", 0.0) or 0.0), 3),
                    "text": str(item.get("text", "") or "").strip(),
                }
                for item in cleaned
                if str(item.get("text", "") or "").strip()
            ],
        }
        try:
            with open(cache_path, "w", encoding="utf-8") as file:
                json.dump(payload, file, ensure_ascii=False, indent=2)
            return cache_path
        except OSError:
            return None
