# -*- coding: utf-8 -*-
"""Recovery of missing full-recognition AI clip results."""

from __future__ import annotations

from .recognition_errors import VideoCopywritingRecognitionFatalError


def recover_video_copywriting_full_recognition_missing_results(self, video_path, task_id, ctx):
    clip_payloads = ctx["clip_payloads"]
    clip_results = ctx["clip_results"]
    total = ctx["total"]
    recognition_start = ctx["recognition_start"]
    prepare_span = ctx["prepare_span"]
    ai_span = ctx["ai_span"]
    reused_clips = ctx["reused_clips"]
    if len(clip_results) < len(clip_payloads):
        missing_items = [
            item for item in clip_payloads
            if int(item.get("index", 0) or 0) > 0 and int(item.get("index", 0) or 0) not in clip_results
        ]
        unresolved_story_indexes = []
        for item in missing_items:
            index = int(item.get("index", 0) or 0)
            cached_text = self.load_video_copywriting_clip_result(video_path, task_id, index)
            if not cached_text:
                unresolved_story_indexes.append(index)
                self.append_backend_log(
                    f"剧情桶 {index}/{total} 未完成；不生成本地文字/少量图兜底结果。",
                    level="ERROR",
                )
                self.refresh_video_copywriting_ai_total_progress(
                    clip_results,
                    total,
                    recognition_start,
                    prepare_span,
                    ai_span,
                    reused_clips,
                    task_id,
                    detail=f"剧情桶 {index} 未完成，停止聚合",
                    force=True,
                )
                continue
            text = cached_text
            text = self.clean_video_copywriting_ai_text(text)
            if text:
                clip_results[index] = text
                self.refresh_video_copywriting_ai_total_progress(
                    clip_results,
                    total,
                    recognition_start,
                    prepare_span,
                    ai_span,
                    reused_clips,
                    task_id,
                    detail=f"复用已落盘剧情桶 {index}",
                    force=True,
                )
                try:
                    result_path = self.save_video_copywriting_clip_result(video_path, task_id, index, total, item.get("clip"), text)
                    if result_path:
                        self.append_backend_log(f"剧情桶 {index}/{total} 已从同桶txt恢复：{result_path}")
                    else:
                        self.append_backend_log(f"剧情桶 {index}/{total} 已恢复，但未找到可写入的同桶txt路径。", level="ERROR")
                except OSError as save_error:
                    self.append_backend_log(f"片段 {index}/{total} 补齐结果保存失败：{save_error}", level="ERROR")
        if unresolved_story_indexes:
            indexes_text = "、".join(str(index) for index in sorted(set(unresolved_story_indexes)))
            self.append_backend_log(
                f"视频识别未完成：剧情桶 {indexes_text} 尚未成功，已保留断点缓存；本次停止聚合，避免生成残缺文案。",
                level="ERROR",
            )
            self.append_video_copywriting_backend_progress(
                "AI批量全感知识别",
                getattr(self, "backend_live_progress_target_ratio", recognition_start + prepare_span),
                f"未完成剧情桶 {indexes_text}，已停止聚合",
                task_id=task_id,
                force=True,
                level="ERROR",
                task_key="ai-story-bucket-incomplete-stop",
            )
            raise VideoCopywritingRecognitionFatalError(
                f"视频识别未完成：剧情桶 {indexes_text} 尚未成功。"
            )
    return True
