# -*- coding: utf-8 -*-
"""Video copywriting increment supplement background worker."""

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


def configure_video_copywriting_increment_worker_background_dependencies(**deps):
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


class VideoCopywritingIncrementWorkerBackgroundMixin:
        def _video_copywriting_increment_supplement_worker(self, task_id, script, target_ratio, model_candidates, chat_context=None):
            try:
                chat_context = dict(chat_context or {})
                if "rating_context" not in chat_context:
                    try:
                        chat_context["rating_context"] = self.get_movie_rating_context(
                            chat_context.get("movie_name") or self.get_movie_name(),
                            chat_context.get("recognized_text") or self.video_copywriting_last_result,
                            chat_context.get("video_path") or self.video_copywriting_video_path.get().strip(),
                        )
                    except Exception as rating_error:
                        chat_context["rating_context"] = {"available": False, "selected": None, "candidates": []}
                        self.append_backend_log(f"平台评分实时检索失败，调整增量时将禁止编造具体评分：{redact_ai_secret(str(rating_error))[:120]}", level="WARN")
                ai = AIManager(self.ai_api)
                result, used_model = self.run_video_copywriting_increment_adjust_once(
                    ai,
                    script,
                    target_ratio,
                    model_candidates,
                    task_id,
                    chat_context,
                    current_ratio=getattr(self, "video_copywriting_last_script_increment_ratio", None),
                )
                if not result:
                    raise RuntimeError("AI 接口有响应，但没有返回调整增量后的文案。")
                result, used_model = self.finalize_video_copywriting_increment_supplement_for_display(
                    task_id,
                    result,
                    target_ratio,
                    model_candidates,
                    chat_context,
                    used_model,
                )
                if not result:
                    raise RuntimeError("增量调整去AI味后没有可展示内容。")
                result, used_model = self.refine_video_copywriting_increment_adjustment(
                    ai,
                    result,
                    target_ratio,
                    model_candidates,
                    task_id,
                    chat_context,
                    used_model,
                )
                if not result:
                    raise RuntimeError("增量调整复核校准后没有可展示内容。")
                self.after(
                    0,
                    lambda result=result, used_model=used_model, task_id=task_id: self.finish_video_copywriting_increment_supplement(
                        task_id,
                        True,
                        result,
                        used_model,
                        target_ratio,
                    ),
                )
            except Exception as error:
                self.after(
                    0,
                    lambda error=error, task_id=task_id: self.finish_video_copywriting_increment_supplement(
                        task_id,
                        False,
                        str(error),
                        "",
                        target_ratio,
                    ),
                )
