# -*- coding: utf-8 -*-
"""Per-clip cache helpers used by video copywriting batch AI calls."""

from __future__ import annotations

import json
import os
import shutil
import uuid
from datetime import datetime

from shuying_app.features.video_copywriting import ai_batch_cache_config as config


class VideoCopywritingAIBatchClipCacheMixin:
    def load_video_copywriting_ai_batch_clip_cache(self, video_path, selected_model, item):
        if config.is_video_copywriting_ai_batch_cache_disabled():
            return ""
        primary_path, expected_cache_key = self.get_video_copywriting_ai_batch_clip_cache_path(video_path, selected_model, item)
        for cache_path in self.iter_video_copywriting_ai_batch_clip_cache_paths(video_path, selected_model, item):
            if cache_path is None or not cache_path.exists():
                continue
            try:
                payload = json.loads(cache_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if payload.get("version") != config.VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION:
                continue
            cached_cache_key = str(payload.get("cache_key") or "").strip()
            if expected_cache_key and cached_cache_key != expected_cache_key:
                continue
            expected_index = int((item or {}).get("index", 0) or 0)
            if expected_index and int(payload.get("index", 0) or 0) != expected_index:
                continue
            expected_model = str(selected_model or "").strip()
            cached_model = str(payload.get("model") or "").strip()
            if expected_model and cached_model and cached_model != expected_model:
                continue
            status = str(payload.get("status") or "ai_batch").strip().lower()
            if status in {"local", "failed", "error", "cancelled", "text_only"}:
                continue
            text = self.clean_video_copywriting_ai_text(payload.get("text", ""))
            if not text:
                continue
            quality = self.validate_video_copywriting_clip_result_text(
                text,
                item=item,
                clip_index=expected_index,
            )
            if not quality.get("ok"):
                reason = str(quality.get("identity_conflict") or quality.get("reason") or "quality_failed")
                self.append_backend_log(
                    f"AI批次片段缓存 {expected_index} 未通过质量门，忽略旧缓存并重新识别：{reason}",
                    level="INFO",
                )
                continue
            if primary_path and cache_path != primary_path and not primary_path.exists():
                try:
                    primary_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(cache_path, primary_path)
                except OSError:
                    pass
            return text
        return ""

    def load_video_copywriting_ai_batch_clip_cache_results(self, video_path, selected_model, batch):
        if config.is_video_copywriting_ai_batch_cache_disabled():
            return {}
        results = {}
        for item in batch or []:
            index = int((item or {}).get("index", 0) or 0)
            if index <= 0 or index in results:
                continue
            text = self.load_video_copywriting_ai_batch_clip_cache(video_path, selected_model, item)
            if text:
                results[index] = text
        return results

    def save_video_copywriting_ai_batch_clip_cache(self, video_path, selected_model, item, text, status="ai_batch", batch_cache_key="", batch_label=""):
        text = self.clean_video_copywriting_ai_text(text)
        if not text:
            return None
        cache_path, cache_key = self.get_video_copywriting_ai_batch_clip_cache_path(video_path, selected_model, item)
        if cache_path is None:
            return None
        payload = {
            "version": config.VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION,
            "kind": "batch_clip",
            "cache_key": cache_key,
            "batch_cache_key": str(batch_cache_key or ""),
            "batch_label": str(batch_label or ""),
            "model": str(selected_model or ""),
            "index": int((item or {}).get("index", 0) or 0),
            "status": str(status or "ai_batch"),
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "evidence": self.summarize_video_copywriting_clip_evidence(item),
            "text": text,
        }
        temp_path = cache_path.with_name(f"{cache_path.name}.{uuid.uuid4().hex}.tmp")
        try:
            temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp_path, cache_path)
            return cache_path
        except OSError:
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except OSError:
                pass
        return None

    def promote_video_copywriting_ai_batch_clip_cache(self, video_path, selected_model, batch, results, status="ai_batch", batch_cache_key=""):
        item_by_index = {
            int((item or {}).get("index", 0) or 0): item
            for item in batch or []
            if int((item or {}).get("index", 0) or 0) > 0
        }
        batch_label = self.format_video_copywriting_batch_label(batch)
        saved_count = 0
        for index, text in (results or {}).items():
            try:
                index = int(index)
            except (TypeError, ValueError):
                continue
            item = item_by_index.get(index)
            if not item:
                continue
            if self.save_video_copywriting_ai_batch_clip_cache(
                video_path,
                selected_model,
                item,
                text,
                status=status,
                batch_cache_key=batch_cache_key,
                batch_label=batch_label,
            ):
                saved_count += 1
        return saved_count
