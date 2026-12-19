# -*- coding: utf-8 -*-
"""Video copywriting increment chunk splitting, merging, and chunked execution."""

from __future__ import annotations

import re
import threading
import tkinter as tk
import unicodedata
from tkinter import messagebox

from shuying_app.ui.components.widgets import RoundedTextButton

_deps = {}
AITransientError = RuntimeError
VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES = 1
VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT = 2.0
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS = 1800
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES = 68
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS = 5200
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS = 14000
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS = 2200



def configure_video_copywriting_increment_chunks_dependencies(**deps):
    global AITransientError, VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES, VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS
    _deps.update(deps)
    AITransientError = deps.get("AITransientError", AITransientError)
    VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES = deps.get("VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES", VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES)
    VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT = deps.get("VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT", VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting increment supplement dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def is_model_placeholder(*args, **kwargs):
    return _dep("is_model_placeholder")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoCopywritingIncrementChunksMixin:
    def split_video_copywriting_increment_supplement_chunks(self, script):
        return self.split_wash_text_chunks(
            script,
            char_limit=VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS,
            line_limit=VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES,
            context_lines=4,
        )

    def merge_video_copywriting_increment_supplement_chunks(self, chunk_results):
        merged = []
        for result in chunk_results:
            text = str(result or "").strip()
            if not text:
                continue
            if merged:
                merged.append("")
            merged.append(text)
        return "\n".join(merged).strip()

    def get_video_copywriting_increment_reduce_quota(self, target_ratio, current_ratio, chunk):
        try:
            current = float(current_ratio)
        except (TypeError, ValueError):
            current = None
        try:
            target = float(target_ratio)
        except (TypeError, ValueError):
            target = None
        if current is None or target is None or current <= target:
            return None
        total = max(int(chunk.get("total", 1) or 1), 1)
        index = max(int(chunk.get("index", 1) or 1), 1)
        if index >= total:
            return 0.0
        remain = max(current - target, 0.0)
        slots = max(total - index + 1, 1)
        quota = remain / slots
        return max(0.15, min(quota, remain))

    def should_keep_video_copywriting_reduce_chunk_result(self, chunk, result, reduce_quota=None):
        original_text = str(chunk.get("text", "") or "")
        result_text = str(result or "")
        original_chars = self.count_wash_text_chars(original_text)
        result_chars = self.count_wash_text_chars(result_text)
        if original_chars <= 0 or result_chars <= 0:
            return False, "分段结果为空或原文为空"
        shrink_ratio = max(0.0, (original_chars - result_chars) / original_chars)
        try:
            quota = float(reduce_quota)
        except (TypeError, ValueError):
            quota = 0.0
        max_shrink = 0.14 + min(max(quota, 0.0), 3.0) * 0.025
        chunk_index = int(chunk.get("index", 1) or 1)
        chunk_total = int(chunk.get("total", 1) or 1)
        if chunk_index <= max(1, chunk_total // 2):
            max_shrink = min(max_shrink, 0.18)
        if shrink_ratio > max_shrink:
            return False, f"本段压缩 {shrink_ratio * 100:.1f}% 超过均摊上限 {max_shrink * 100:.1f}%"
        return True, ""

    def run_video_copywriting_increment_supplement_chunked(
        self,
        ai,
        script,
        target_ratio,
        model_candidates,
        task_id,
        chat_context=None,
        current_ratio=None,
    ):
        chunks = self.split_video_copywriting_increment_supplement_chunks(script)
        if not chunks:
            return "", ""
        if current_ratio is None:
            current_ratio = getattr(self, "video_copywriting_last_script_increment_ratio", None)
        direction = self.get_video_copywriting_increment_adjust_direction(target_ratio, current_ratio)
        task_label = "减少增量" if direction == "reduce" else "增加增量"
        self.append_backend_log(
            f"{task_label}启用长文分段：全文约 {self.count_wash_text_chars(script)} 字，先做全篇调整规划，再拆成 {len(chunks)} 段处理，最后合并为完整文案。"
        )
        plan_text = ""
        try:
            self.after(0, lambda task_label=task_label: self.set_video_copywriting_status(f"正在分析全篇{task_label}位置", "#ffd863"))
            plan_messages = self.build_video_copywriting_increment_supplement_plan_messages(
                script,
                target_ratio,
                chat_context,
                chunks=chunks,
                current_ratio=current_ratio,
            )
            plan_text, plan_model = self.call_video_copywriting_increment_supplement_with_candidates(
                ai,
                plan_messages,
                model_candidates,
                task_id,
                temperature=0.18,
                rating_context=(chat_context or {}).get("rating_context"),
            )
            used_plan_model = plan_model
            self.append_backend_log(f"{task_label}全篇规划完成：{redact_ai_secret(plan_text)[:360]}")
        except Exception as plan_error:
            if not is_retryable_ai_error(plan_error):
                raise
            used_plan_model = ""
            self.append_backend_log(
                f"{task_label}全篇规划不稳定，将继续按分段上下文处理：{redact_ai_secret(str(plan_error))[:160]}",
                level="WARN",
            )
        results = []
        used_model = used_plan_model
        working_text = str(script or "")
        baseline_ratio = current_ratio
        if baseline_ratio is None:
            raise RuntimeError("当前没有大模型返回的语义增量占比，请等待增量占比分析完成后再调整。")
        original_chars = self.count_wash_text_chars(working_text)
        for chunk in chunks:
            if self.is_video_copywriting_increment_supplement_cancelled(task_id):
                raise RuntimeError("增量调整任务已取消。")
            chunk_index = int(chunk.get("index", 1) or 1)
            chunk_total = int(chunk.get("total", 1) or 1)
            effective_ratio = baseline_ratio
            if direction == "reduce" and chunk_index >= chunk_total:
                self.append_backend_log(
                    f"减少增量保护结尾段：第 {chunk_index}/{chunk_total} 段保留原文，避免结尾收束被压缩。"
                )
                results.append(chunk.get("text", ""))
                continue
            if direction != "reduce" and effective_ratio >= float(target_ratio) - 0.25:
                self.append_backend_log(
                    f"增加增量已接近目标，后续分段保留原文：当前粗略 {self.format_wash_increment_ratio_percent(effective_ratio)} / 目标 {self.format_wash_increment_ratio_percent(target_ratio)}。"
                )
                results.append(chunk.get("text", ""))
                continue
            label = f"{chunk.get('index', 1)}/{chunk.get('total', 1)}"
            reduce_quota = self.get_video_copywriting_increment_reduce_quota(target_ratio, effective_ratio, chunk) if direction == "reduce" else None
            self.after(
                0,
                lambda label=label, local_ratio=effective_ratio, task_label=task_label, reduce_quota=reduce_quota: (
                    self.set_video_copywriting_pending_stage(
                        f"正在分段{task_label} {label}",
                        (
                            f"当前约 {self.format_wash_increment_ratio_percent(local_ratio)}，目标 {self.format_wash_increment_ratio_percent(target_ratio)}。"
                            + (f"本段均摊减少约 {reduce_quota:.1f}%。" if reduce_quota else "")
                        ),
                    ),
                    self.set_video_copywriting_status(
                        f"正在分段{task_label} {label} · 当前约 {self.format_wash_increment_ratio_percent(local_ratio)}",
                        "#ffd863",
                    ),
                ),
            )
            messages = self.build_video_copywriting_increment_supplement_chunk_messages(
                chunk,
                target_ratio,
                chat_context,
                current_ratio=effective_ratio,
                plan_text=plan_text,
                reduce_quota=reduce_quota,
            )
            result, selected_model = self.call_video_copywriting_increment_supplement_with_candidates(
                ai,
                messages,
                model_candidates,
                task_id,
                temperature=0.50,
                rating_context=(chat_context or {}).get("rating_context"),
            )
            used_model = used_model or selected_model
            result = self.clean_video_copywriting_ai_text(result, rating_context=(chat_context or {}).get("rating_context"))
            result = self.normalize_increment_blocks_away_from_dialogue(
                self.normalize_wash_increment_line_breaks(result)
            )
            result = self.strip_video_copywriting_increment_work_marks(result)
            result = self.normalize_voiceover_numbers(result)
            result = self.format_video_copywriting_export_script(result)
            if not result:
                result = chunk.get("text", "")
            if direction == "reduce":
                keep_result, keep_reason = self.should_keep_video_copywriting_reduce_chunk_result(chunk, result, reduce_quota)
                if not keep_result:
                    self.append_backend_log(
                        f"减少增量分段结果过度压缩，已保留原文：第 {chunk_index}/{chunk_total} 段，{keep_reason}。",
                        level="WARN",
                    )
                    result = chunk.get("text", "")
            results.append(result)
            working_text = self.merge_video_copywriting_increment_supplement_chunks(
                results + [item.get("text", "") for item in chunks[int(chunk.get("index", 1) or 1):]]
            )
        merged = self.merge_video_copywriting_increment_supplement_chunks(results)
        merged = self.strip_video_copywriting_increment_work_marks(merged)
        merged = self.format_video_copywriting_export_script(merged)
        final_chars = self.count_wash_text_chars(merged)
        self.append_backend_log(
            f"{task_label}分段合并完成：调整前约 {original_chars} 字，调整后约 {final_chars} 字，已输出完整文案。"
        )
        return merged, used_model
