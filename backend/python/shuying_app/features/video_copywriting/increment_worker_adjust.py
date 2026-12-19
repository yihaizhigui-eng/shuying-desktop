# -*- coding: utf-8 -*-
"""Video copywriting increment adjustment execution."""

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


def configure_video_copywriting_increment_worker_adjust_dependencies(**deps):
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


class VideoCopywritingIncrementWorkerAdjustMixin:
        def run_video_copywriting_increment_adjust_once(
            self,
            ai,
            script,
            target_ratio,
            model_candidates,
            task_id,
            chat_context=None,
            current_ratio=None,
        ):
            if current_ratio is None:
                current_ratio = getattr(self, "video_copywriting_last_script_increment_ratio", None)
            direction = self.get_video_copywriting_increment_adjust_direction(target_ratio, current_ratio)
            task_label = "减少增量" if direction == "reduce" else "增加增量"
            self.after(
                0,
                lambda task_label=task_label, current_ratio=current_ratio: (
                    self.set_video_copywriting_pending_stage(
                        f"正在{task_label}",
                        f"当前增量约 {self.format_wash_increment_ratio_percent(current_ratio) if current_ratio is not None else '未统计'}，目标 {self.format_wash_increment_ratio_percent(target_ratio)}。",
                    ),
                    self.set_video_copywriting_status(
                        f"正在{task_label}到约 {self.format_wash_increment_ratio_percent(target_ratio)}",
                        "#ffd863",
                    ),
                ),
            )
            use_chunked = self.count_wash_text_chars(script) >= VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS
            if use_chunked:
                return self.run_video_copywriting_increment_supplement_chunked(
                    ai,
                    script,
                    target_ratio,
                    model_candidates,
                    task_id,
                    chat_context,
                    current_ratio=current_ratio,
                )
            messages = self.build_video_copywriting_increment_supplement_messages(
                script,
                target_ratio,
                chat_context,
                current_ratio=current_ratio,
            )
            try:
                result, used_model = self.call_video_copywriting_increment_supplement_with_candidates(
                    ai,
                    messages,
                    model_candidates,
                    task_id,
                    temperature=0.54,
                    rating_context=(chat_context or {}).get("rating_context"),
                )
            except Exception as supplement_error:
                if not is_retryable_ai_error(supplement_error):
                    raise
                self.append_backend_log(
                    f"整篇增量调整请求不稳定，自动切换分段处理：{redact_ai_secret(str(supplement_error))[:160]}",
                    level="WARN",
                )
                result, used_model = self.run_video_copywriting_increment_supplement_chunked(
                    ai,
                    script,
                    target_ratio,
                    model_candidates,
                    task_id,
                    chat_context,
                    current_ratio=current_ratio,
                )
            result = self.clean_video_copywriting_ai_text(result, rating_context=(chat_context or {}).get("rating_context"))
            result = self.normalize_increment_blocks_away_from_dialogue(
                self.normalize_wash_increment_line_breaks(result)
            )
            result = self.strip_video_copywriting_increment_work_marks(result)
            result = self.normalize_voiceover_numbers(result)
            result = self.format_video_copywriting_export_script(result)
            return result, used_model

        def refine_video_copywriting_increment_adjustment(
            self,
            ai,
            result,
            target_ratio,
            model_candidates,
            task_id,
            chat_context,
            used_model="",
        ):
            current_text = str(result or "").strip()
            selected_model = str(used_model or "").strip() or str((model_candidates or [""])[0] or "").strip()
            for refine_index in range(VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES):
                if self.is_video_copywriting_increment_supplement_cancelled(task_id):
                    raise RuntimeError("增量调整任务已取消。")
                measured_ratio = self.calculate_video_copywriting_increment_ratio_best_effort(
                    self.ai_api,
                    selected_model,
                    current_text,
                )
                if measured_ratio is None:
                    self.append_backend_log("增量调整复核未获取到可靠占比，保留当前结果并交给异步统计刷新。", level="WARN")
                    break
                delta = float(measured_ratio) - float(target_ratio)
                if abs(delta) <= VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT:
                    self.append_backend_log(
                        f"增量调整复核通过：当前约 {self.format_wash_increment_ratio_percent(measured_ratio)}，目标 {self.format_wash_increment_ratio_percent(target_ratio)}。"
                    )
                    break
                task_label = "减少增量" if delta > 0 else "增加增量"
                self.append_backend_log(
                    f"增量调整复核偏差 {delta:+.1f}%，自动二次{task_label}：当前约 {self.format_wash_increment_ratio_percent(measured_ratio)} / 目标 {self.format_wash_increment_ratio_percent(target_ratio)}。",
                    level="WARN",
                )
                self.after(
                    0,
                    lambda task_label=task_label, measured_ratio=measured_ratio, refine_index=refine_index: self.set_video_copywriting_pending_stage(
                        f"正在二次{task_label}",
                        f"复核当前约 {self.format_wash_increment_ratio_percent(measured_ratio)}，正在校准到 {self.format_wash_increment_ratio_percent(target_ratio)}。",
                    ),
                )
                current_text, refined_model = self.run_video_copywriting_increment_adjust_once(
                    ai,
                    current_text,
                    target_ratio,
                    model_candidates,
                    task_id,
                    chat_context,
                    current_ratio=measured_ratio,
                )
                selected_model = refined_model or selected_model
                if not current_text:
                    raise RuntimeError("增量调整二次校准没有返回可展示内容。")
                current_text, selected_model = self.finalize_video_copywriting_increment_supplement_for_display(
                    task_id,
                    current_text,
                    target_ratio,
                    model_candidates,
                    chat_context,
                    selected_model,
                    current_ratio=measured_ratio,
                )
                if not current_text:
                    raise RuntimeError("增量调整二次校准去AI味后没有可展示内容。")
            return current_text, selected_model
