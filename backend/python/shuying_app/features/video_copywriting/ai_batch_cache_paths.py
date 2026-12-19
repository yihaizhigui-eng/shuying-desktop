# -*- coding: utf-8 -*-
"""Batch AI cache directory, signature, and path helpers."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from shuying_app.config import paths as modular_paths
from shuying_app.features.video_copywriting import ai_batch_cache_config as config


class VideoCopywritingAIBatchCachePathsMixin:
    def get_video_copywriting_ai_batch_cache_dir(self, video_path):
        if config.is_video_copywriting_ai_batch_cache_disabled():
            return None
        for cache_dir in self.iter_video_copywriting_ai_batch_cache_dirs(video_path, create=True):
            return cache_dir
        return None

    def iter_video_copywriting_ai_batch_cache_dirs(self, video_path, create=False):
        digest = self.build_video_copywriting_video_cache_digest(video_path)
        candidates = [
            modular_paths.runtime_state_dir() / "cache" / "video_copywriting_ai_batches" / digest,
            config.BASE_DIR / "cache" / "video_copywriting_ai_batches" / digest,
            Path(tempfile.gettempdir()) / "shuying_ai" / "video_copywriting_ai_batches" / digest,
        ]
        configured_root = os.environ.get("SHUYING_CACHE_DIR", "").strip()
        if configured_root:
            candidates.insert(0, Path(configured_root) / "video_copywriting_ai_batches" / digest)
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip() or os.environ.get("APPDATA", "").strip()
        if local_app_data:
            candidates.insert(0, Path(local_app_data) / "ShuYingAI" / "cache" / "video_copywriting_ai_batches" / digest)
        for parent in (config.BASE_DIR, *list(config.BASE_DIR.parents)[:5]):
            candidates.append(parent / "cache" / "video_copywriting_ai_batches" / digest)
        seen = set()
        for cache_dir in candidates:
            try:
                resolved = cache_dir.resolve()
            except OSError:
                resolved = cache_dir
            key = str(resolved).lower()
            if key in seen:
                continue
            seen.add(key)
            if not create and not resolved.exists():
                continue
            try:
                if create:
                    resolved.mkdir(parents=True, exist_ok=True)
                yield resolved
            except OSError:
                continue

    def build_video_copywriting_ai_batch_cache_signature(self, video_path, selected_model, batch):
        items = []
        for item in batch or []:
            signature = self.build_video_copywriting_ai_clip_cache_signature(video_path, selected_model, item)
            signature.pop("model", None)
            items.append(signature)
        items.sort(key=lambda value: int(value.get("index", 0) or 0))
        return {
            "version": config.VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION,
            "video": str(Path(str(video_path or "")).name),
            "model": str(selected_model or ""),
            "items": items,
        }

    def get_video_copywriting_ai_batch_cache_path(self, video_path, selected_model, batch):
        cache_dir = self.get_video_copywriting_ai_batch_cache_dir(video_path)
        if cache_dir is None:
            return None, ""
        signature = self.build_video_copywriting_ai_batch_cache_signature(video_path, selected_model, batch)
        digest = hashlib.sha1(
            json.dumps(signature, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8", errors="ignore")
        ).hexdigest()[:28]
        batch_label = re.sub(r"[^0-9A-Za-z._-]+", "_", self.format_video_copywriting_batch_label(batch)).strip("._-") or "batch"
        return cache_dir / f"batch_{batch_label}_{digest}.json", digest

    def iter_video_copywriting_ai_batch_cache_paths(self, video_path, selected_model, batch):
        if config.is_video_copywriting_ai_batch_cache_disabled():
            return
        signature = self.build_video_copywriting_ai_batch_cache_signature(video_path, selected_model, batch)
        digest = hashlib.sha1(
            json.dumps(signature, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8", errors="ignore")
        ).hexdigest()[:28]
        batch_label = re.sub(r"[^0-9A-Za-z._-]+", "_", self.format_video_copywriting_batch_label(batch)).strip("._-") or "batch"
        file_name = f"batch_{batch_label}_{digest}.json"
        seen = set()
        primary_dir = self.get_video_copywriting_ai_batch_cache_dir(video_path)
        if primary_dir:
            primary_path = primary_dir / file_name
            seen.add(str(primary_path).lower())
            yield primary_path
        for cache_dir in self.iter_video_copywriting_ai_batch_cache_dirs(video_path, create=False):
            cache_path = cache_dir / file_name
            key = str(cache_path).lower()
            if key in seen:
                continue
            seen.add(key)
            yield cache_path
        for cache_dir in self.iter_video_copywriting_ai_batch_cache_dirs(video_path, create=False):
            try:
                loose_paths = sorted(cache_dir.glob(f"batch_{batch_label}_*.json"), key=lambda path: path.stat().st_mtime, reverse=True)
            except OSError:
                loose_paths = []
            for cache_path in loose_paths:
                key = str(cache_path).lower()
                if key in seen:
                    continue
                seen.add(key)
                yield cache_path

    def build_video_copywriting_ai_batch_clip_cache_signature(self, video_path, selected_model, item):
        signature = self.build_video_copywriting_ai_clip_cache_signature(video_path, selected_model, item)
        signature["version"] = config.VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION
        signature["model"] = str(selected_model or "")
        return signature

    def get_video_copywriting_ai_batch_clip_cache_path(self, video_path, selected_model, item):
        cache_dir = self.get_video_copywriting_ai_batch_cache_dir(video_path)
        if cache_dir is None:
            return None, ""
        signature = self.build_video_copywriting_ai_batch_clip_cache_signature(video_path, selected_model, item)
        digest = hashlib.sha1(
            json.dumps(signature, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8", errors="ignore")
        ).hexdigest()[:28]
        index = max(int((item or {}).get("index", 0) or 0), 0)
        return cache_dir / f"batch_clip_{index:04d}_{digest}.json", digest

    def iter_video_copywriting_ai_batch_clip_cache_paths(self, video_path, selected_model, item):
        if config.is_video_copywriting_ai_batch_cache_disabled():
            return
        signature = self.build_video_copywriting_ai_batch_clip_cache_signature(video_path, selected_model, item)
        digest = hashlib.sha1(
            json.dumps(signature, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8", errors="ignore")
        ).hexdigest()[:28]
        index = max(int((item or {}).get("index", 0) or 0), 0)
        file_name = f"batch_clip_{index:04d}_{digest}.json"
        seen = set()
        primary_dir = self.get_video_copywriting_ai_batch_cache_dir(video_path)
        if primary_dir:
            primary_path = primary_dir / file_name
            seen.add(str(primary_path).lower())
            yield primary_path
        for cache_dir in self.iter_video_copywriting_ai_batch_cache_dirs(video_path, create=False):
            cache_path = cache_dir / file_name
            key = str(cache_path).lower()
            if key in seen:
                continue
            seen.add(key)
            yield cache_path
        for cache_dir in self.iter_video_copywriting_ai_batch_cache_dirs(video_path, create=False):
            try:
                loose_paths = sorted(cache_dir.glob(f"batch_clip_{index:04d}_*.json"), key=lambda path: path.stat().st_mtime, reverse=True)
            except OSError:
                loose_paths = []
            for cache_path in loose_paths:
                key = str(cache_path).lower()
                if key in seen:
                    continue
                seen.add(key)
                yield cache_path
