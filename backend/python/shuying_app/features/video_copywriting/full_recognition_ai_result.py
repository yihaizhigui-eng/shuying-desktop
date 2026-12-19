# -*- coding: utf-8 -*-
"""Result handling for full-recognition AI batches."""

from __future__ import annotations

from .story_bucket_character_continuity import (
    register_story_bucket_confirmed_characters,
)


def handle_video_copywriting_ai_batch_result(
    self,
    video_path,
    selected_model,
    task_id,
    batch,
    batch_results,
    ctx,
    used_split_retry=False,
):
    clip_results = ctx["clip_results"]
    total = ctx["total"]
    recognition_start = ctx["recognition_start"]
    prepare_span = ctx["prepare_span"]
    ai_span = ctx["ai_span"]
    reused_clips = ctx["reused_clips"]
    batch_label = self.format_video_copywriting_batch_label(batch)
    missing_items = []
    for item in batch:
        index = int(item.get("index", 0) or 0)
        text = self.clean_video_copywriting_ai_text((batch_results or {}).get(index, ""))
        cache_status = "ai_batch"
        if not text:
            missing_items.append(item)
            self.append_backend_log(f"AI批次[{batch_label}] 剧情桶 {index} 未返回有效内容；不走旧文字/少量图兜底，保留为未完成。", level="ERROR")
            self.refresh_video_copywriting_ai_total_progress(
                clip_results,
                total,
                recognition_start,
                prepare_span,
                ai_span,
                reused_clips,
                task_id,
                detail=f"批次 {batch_label} 未完成剧情桶 {index}",
                force=True,
            )
            continue
        quality = self.validate_video_copywriting_clip_result_text(text, item=item, clip_index=index)
        if not quality.get("ok"):
            reason = str(quality.get("identity_conflict") or quality.get("reason") or "quality_failed")
            missing_items.append(item)
            self.append_backend_log(
                f"AI批次[{batch_label}] 剧情桶 {index} 质量未通过：{reason}；不使用本地保守时间线补写，等待重试。",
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
                detail=f"批次 {batch_label} 低质量剧情桶 {index}",
                force=True,
            )
            continue
        if quality.get("audio_dialogue_overlap_warning"):
            self.append_backend_log(
                f"AI批次[{batch_label}] 剧情桶 {index} 未完全命中ASR对白锚点，但时间线/画面覆盖通过，已保留ASR证据继续识别。",
                level="WARN",
            )
        clip_results[index] = text
        register_story_bucket_confirmed_characters(
            self,
            task_id=task_id,
            bucket_index=index,
            result_text=text,
            quality_passed=True,
        )
        self.refresh_video_copywriting_ai_total_progress(
            clip_results,
            total,
            recognition_start,
            prepare_span,
            ai_span,
            reused_clips,
            task_id,
            detail=f"批次 {batch_label} 返回片段 {index}",
        )
        self.save_video_copywriting_ai_clip_cache(video_path, selected_model, item, text, status=cache_status)
        self.save_video_copywriting_ai_batch_clip_cache(
            video_path,
            selected_model,
            item,
            text,
            status=cache_status,
            batch_label=batch_label,
        )
        try:
            result_path = self.save_video_copywriting_clip_result(video_path, task_id, index, total, item.get("clip"), text)
            if result_path:
                self.append_backend_log(f"✅ 剧情桶[{index}/{total}] 成功完成\n💾 结果已保存至 {result_path}")
            else:
                self.append_backend_log(f"剧情桶[{index}/{total}] 已识别成功，但缺少 videoBucket 本地路径，未写入同桶txt。", level="ERROR")
        except OSError as save_error:
            self.append_backend_log(f"任务[{self.get_video_copywriting_task_label(video_path, index)}] 结果保存失败：{save_error}", level="ERROR")
    self.refresh_video_copywriting_ai_total_progress(
        clip_results,
        total,
        recognition_start,
        prepare_span,
        ai_span,
        reused_clips,
        task_id,
        detail=f"批次 {batch_label} 已返回 | 真实落盘 {len(clip_results)}/{total}",
        force=True,
    )
    batch_indexes = [int((item or {}).get("index", 0) or 0) for item in batch]
    return (
        not used_split_retry
        and not missing_items
        and all(index > 0 and index in clip_results for index in batch_indexes)
    )
