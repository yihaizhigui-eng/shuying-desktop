# -*- coding: utf-8 -*-
"""Entry routing for primary video copywriting batch recognition."""

from __future__ import annotations


class VideoCopywritingBatchPrimaryRoutesMixin:

    def recognize_video_copywriting_clip_batch(self, video_path, batch, clip_total, selected_model, task_id):
        batch = list(batch or [])
        if not batch or task_id != self.video_copywriting_task_id:
            return {}
        batch_label = self.format_video_copywriting_batch_label(batch)
        if any(self.get_video_copywriting_unit_kind(item) == "story_bucket" for item in batch):
            return self.recognize_video_copywriting_story_bucket_batch_direct(
                video_path,
                batch,
                clip_total,
                selected_model,
                task_id,
            )
        self.append_backend_log(
            f"AI批次[{batch_label}] 旧片段/抽帧识别入口已关闭；视频识别必须先聚合为剧情桶 videoBucket。",
            level="ERROR",
        )
        return {}
