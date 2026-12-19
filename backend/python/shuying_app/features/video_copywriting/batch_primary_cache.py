# -*- coding: utf-8 -*-
"""Batch cache helpers for direct story-bucket recognition."""

from __future__ import annotations


class VideoCopywritingBatchPrimaryCacheMixin:
    def load_valid_video_copywriting_story_bucket_batch_cache(
        self,
        video_path,
        active_model,
        batch,
        batch_label,
    ):
        cached_results = self.load_video_copywriting_ai_batch_cache(video_path, active_model, batch)
        if not cached_results:
            return {}
        expected_indexes = {
            int((item or {}).get("index", 0) or 0)
            for item in batch
            if int((item or {}).get("index", 0) or 0) > 0
        }
        item_by_index = {
            int((item or {}).get("index", 0) or 0): item
            for item in batch
            if int((item or {}).get("index", 0) or 0) > 0
        }
        low_quality_cache = {}
        for cached_index, cached_text in list(cached_results.items()):
            quality = self.validate_video_copywriting_clip_result_text(
                cached_text,
                item=item_by_index.get(int(cached_index or 0)),
                clip_index=cached_index,
            )
            if not quality.get("ok"):
                low_quality_cache[int(cached_index)] = quality
        if low_quality_cache or not expected_indexes.issubset({int(index) for index in cached_results}):
            reason_text = "；".join(
                f"{index}:{quality.get('identity_conflict') or quality.get('reason') or 'quality_failed'}"
                for index, quality in sorted(low_quality_cache.items())
            ) or "缓存不完整"
            self.append_backend_log(
                f"AI批次[{batch_label}] 剧情桶批次缓存未通过质量门：{reason_text}；忽略旧缓存并重新识别。",
                level="INFO",
            )
            return {}
        self.append_backend_log(
            f"AI批次[{batch_label}] 命中剧情桶批次缓存，直接复用 {len(cached_results)}/{len(batch)} 个剧情桶"
        )
        return cached_results
