# -*- coding: utf-8 -*-
"""Whole-batch cache load/save helpers for video copywriting AI calls."""

from __future__ import annotations

import json
import os
import shutil
import uuid
from datetime import datetime

from shuying_app.features.video_copywriting import ai_batch_cache_config as config


class VideoCopywritingAIBatchResultsCacheMixin:
    def normalize_video_copywriting_batch_cache_results(self, payload, batch):
        if not isinstance(payload, dict) or payload.get("version") != config.VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION:
            return {}
        item_by_index = {
            int((item or {}).get("index", 0) or 0): item
            for item in batch or []
            if int((item or {}).get("index", 0) or 0) > 0
        }
        expected = set(item_by_index)
        expected.discard(0)
        raw_results = payload.get("results")
        if not isinstance(raw_results, dict):
            return {}
        results = {}
        for key, value in raw_results.items():
            try:
                index = int(key)
            except (TypeError, ValueError):
                continue
            if index not in expected:
                continue
            text = self.clean_video_copywriting_recognition_result_text(value)
            if not text:
                continue
            quality = self.validate_video_copywriting_clip_result_text(
                text,
                item=item_by_index.get(index),
                clip_index=index,
            )
            if not quality.get("ok"):
                reason = str(quality.get("identity_conflict") or quality.get("reason") or "quality_failed")
                self.append_backend_log(
                    f"AI整批缓存剧情桶 {index} 未通过质量门，忽略该批旧缓存并重新识别：{reason}",
                    level="INFO",
                )
                return {}
            results[index] = text
        if not expected or expected - set(results):
            return {}
        return results

    def load_video_copywriting_ai_batch_cache(self, video_path, selected_model, batch):
        if config.is_video_copywriting_ai_batch_cache_disabled():
            return {}
        primary_path, expected_cache_key = self.get_video_copywriting_ai_batch_cache_path(video_path, selected_model, batch)
        for cache_path in self.iter_video_copywriting_ai_batch_cache_paths(video_path, selected_model, batch):
            if cache_path is None or not cache_path.exists():
                continue
            try:
                payload = json.loads(cache_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            cached_cache_key = str(payload.get("cache_key") or "").strip()
            if expected_cache_key and cached_cache_key != expected_cache_key:
                continue
            results = self.normalize_video_copywriting_batch_cache_results(payload, batch)
            if not results:
                continue
            self.promote_video_copywriting_ai_batch_clip_cache(
                video_path,
                selected_model,
                batch,
                results,
                status=str(payload.get("status") or "ai_batch"),
                batch_cache_key=str(payload.get("cache_key") or ""),
            )
            if primary_path and cache_path != primary_path and not primary_path.exists():
                try:
                    primary_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(cache_path, primary_path)
                except OSError:
                    pass
            return results
        return self.load_video_copywriting_ai_batch_clip_cache_results(video_path, selected_model, batch)

    def save_video_copywriting_ai_batch_cache(self, video_path, selected_model, batch, results, status="ai_batch"):
        cleaned_results = {}
        for index, text in (results or {}).items():
            try:
                index = int(index)
            except (TypeError, ValueError):
                continue
            cleaned = self.clean_video_copywriting_ai_text(text)
            if cleaned:
                cleaned_results[str(index)] = cleaned
        if not cleaned_results:
            return None
        cache_path, cache_key = self.get_video_copywriting_ai_batch_cache_path(video_path, selected_model, batch)
        if cache_path is None:
            return None
        evidence_summary = self.summarize_video_copywriting_batch_evidence(batch)
        payload = {
            "version": config.VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION,
            "cache_key": cache_key,
            "model": str(selected_model or ""),
            "status": str(status or "ai_batch"),
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "evidence": evidence_summary,
            "results": cleaned_results,
        }
        temp_path = cache_path.with_name(f"{cache_path.name}.{uuid.uuid4().hex}.tmp")
        try:
            temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp_path, cache_path)
            self.promote_video_copywriting_ai_batch_clip_cache(
                video_path,
                selected_model,
                batch,
                cleaned_results,
                status=status,
                batch_cache_key=cache_key,
            )
            return cache_path
        except OSError:
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except OSError:
                pass
        return None
