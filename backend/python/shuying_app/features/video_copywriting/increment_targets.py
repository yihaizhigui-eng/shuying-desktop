# -*- coding: utf-8 -*-
"""Video copywriting increment target parsing and label helpers."""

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



def configure_video_copywriting_increment_targets_dependencies(**deps):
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


class VideoCopywritingIncrementTargetsMixin:
    def parse_video_copywriting_increment_supplement_target(self, value, current_ratio=None):
        text = unicodedata.normalize("NFKC", str(value or "")).strip()
        if not text:
            return None, ""
        match = re.search(r"\d+(?:\.\d+)?", text)
        if not match:
            return None, "请输入最终目标占比，例如 18、23、25% 或 调到20%。"
        number = float(match.group(0))
        if number <= 0:
            return None, "目标占比必须大于 0。"
        current = float(current_ratio) if current_ratio is not None else None
        target = number
        if target > 45:
            return None, "视频识别文案增量占比建议不要超过 45%，不然容易压缩剧情。"
        if current is not None and abs(target - current) <= 0.2:
            return None, f"当前增量约 {self.format_wash_increment_ratio_percent(current)}，已经接近目标。"
        return target, ""

    def get_video_copywriting_increment_adjust_direction(self, target_ratio, current_ratio=None):
        try:
            target = float(target_ratio)
        except (TypeError, ValueError):
            target = 0.0
        if current_ratio is None:
            current_ratio = getattr(self, "video_copywriting_last_script_increment_ratio", None)
        try:
            current = float(current_ratio)
        except (TypeError, ValueError):
            current = None
        if current is not None and target < current - 0.2:
            return "reduce"
        return "increase"

    def get_video_copywriting_increment_adjust_label(self, target_ratio, current_ratio=None):
        return "减少增量" if self.get_video_copywriting_increment_adjust_direction(target_ratio, current_ratio) == "reduce" else "增加增量"
