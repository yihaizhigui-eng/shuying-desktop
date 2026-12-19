# -*- coding: utf-8 -*-
"""Data feedback screenshot parsing with vision AI helpers."""

from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import unicodedata
from datetime import datetime
from pathlib import Path

_deps = {}
DATA_FEEDBACK_SOURCE_OPTIONS = ()
DATA_FEEDBACK_AGE_OPTIONS = ()
DATA_FEEDBACK_MODEL_PROMPT_LIMIT = 18



def configure_data_feedback_logic_screenshot_ai_dependencies(**deps):
    global DATA_FEEDBACK_SOURCE_OPTIONS, DATA_FEEDBACK_AGE_OPTIONS, DATA_FEEDBACK_MODEL_PROMPT_LIMIT
    _deps.update(deps)
    DATA_FEEDBACK_SOURCE_OPTIONS = deps.get("DATA_FEEDBACK_SOURCE_OPTIONS", DATA_FEEDBACK_SOURCE_OPTIONS)
    DATA_FEEDBACK_AGE_OPTIONS = deps.get("DATA_FEEDBACK_AGE_OPTIONS", DATA_FEEDBACK_AGE_OPTIONS)
    DATA_FEEDBACK_MODEL_PROMPT_LIMIT = deps.get("DATA_FEEDBACK_MODEL_PROMPT_LIMIT", DATA_FEEDBACK_MODEL_PROMPT_LIMIT)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"data feedback logic dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def choose_fastest_video_copywriting_vision_model(*args, **kwargs):
    return _dep("choose_fastest_video_copywriting_vision_model")(*args, **kwargs)


def ensure_data_feedback_dir(*args, **kwargs):
    return _dep("ensure_data_feedback_dir")(*args, **kwargs)


def get_data_feedback_account_dir(*args, **kwargs):
    return _dep("get_data_feedback_account_dir")(*args, **kwargs)


def get_data_feedback_index_path(*args, **kwargs):
    return _dep("get_data_feedback_index_path")(*args, **kwargs)


def get_data_feedback_profile_path(*args, **kwargs):
    return _dep("get_data_feedback_profile_path")(*args, **kwargs)


def normalize_data_feedback_account_name(*args, **kwargs):
    return _dep("normalize_data_feedback_account_name")(*args, **kwargs)


def safe_load_json_file(*args, **kwargs):
    return _dep("safe_load_json_file")(*args, **kwargs)


def safe_save_json_file(*args, **kwargs):
    return _dep("safe_save_json_file")(*args, **kwargs)


class DataFeedbackLogicScreenshotAIMixin:
    def extract_json_object_from_text(self, text):
        raw = str(text or "").strip()
        if not raw:
            return {}
        candidates = []
        fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", raw, flags=re.IGNORECASE)
        if fenced:
            candidates.append(fenced.group(1).strip())
        candidates.append(raw)
        for candidate in candidates:
            match = re.search(r"\{[\s\S]*\}", candidate)
            if not match:
                continue
            snippet = match.group(0)
            try:
                data = json.loads(snippet)
                if isinstance(data, dict):
                    return data
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
        return {}

    def infer_data_feedback_metrics_from_text(self, text):
        data = self.extract_json_object_from_text(text)
        if not isinstance(data, dict):
            data = {}
        plain = self.infer_data_feedback_metrics_from_plain_text(text)
        return {
            "follower_count": data.get(
                "follower_count",
                data.get("当前粉丝数", data.get("当前粉丝", data.get("账号粉丝数", data.get("账号粉丝", data.get("粉丝数", data.get("粉丝量", plain.get("follower_count"))))))),
            ),
            "views": data.get("views", data.get("播放量", plain.get("views"))),
            "completion_rate": data.get("completion_rate", data.get("完播率", plain.get("completion_rate"))),
            "five_second_completion_rate": data.get("five_second_completion_rate", data.get("5秒完播率", data.get("五秒完播率", plain.get("five_second_completion_rate")))),
            "two_second_completion_rate": data.get("two_second_completion_rate", data.get("2秒完播率", data.get("两秒完播率", plain.get("two_second_completion_rate")))),
            "avg_watch_seconds": data.get("avg_watch_seconds", data.get("平均观看时长", plain.get("avg_watch_seconds"))),
            "likes": data.get("likes", data.get("点赞", plain.get("likes"))),
            "comments": data.get("comments", data.get("评论", plain.get("comments"))),
            "shares": data.get("shares", data.get("分享", plain.get("shares"))),
            "favorites": data.get("favorites", data.get("收藏", plain.get("favorites"))),
            "follows": data.get("follows", data.get("关注", plain.get("follows"))),
            "data_age_detail": data.get("data_age_detail", data.get("统计时间", data.get("发布时间", plain.get("data_age_detail")))),
            "confidence": data.get("confidence", data.get("置信度")),
            "notes": data.get("notes", data.get("备注")),
        }

    def encode_image_file_to_data_url(self, image_path):
        path = Path(image_path)
        if not path.exists():
            return ""
        suffix = path.suffix.lower()
        mime = "image/png"
        if suffix in {".jpg", ".jpeg"}:
            mime = "image/jpeg"
        elif suffix == ".webp":
            mime = "image/webp"
        elif suffix == ".gif":
            mime = "image/gif"
        try:
            raw = path.read_bytes()
        except OSError:
            return ""
        encoded = base64.b64encode(raw).decode("ascii")
        return f"data:{mime};base64,{encoded}"

    def get_data_feedback_vision_model(self):
        options = self.get_saved_ai_vision_model_options()
        if not options:
            return ""
        return choose_fastest_video_copywriting_vision_model(options)

    def parse_data_feedback_screenshot(self, image_path):
        raise RuntimeError("截图识别功能已下线，请手动填写数据后保存。")

    def refresh_data_feedback_count(self):
        if not hasattr(self, "data_feedback_count_label") or not self.data_feedback_count_label.winfo_exists():
            return
        account_name = self.get_active_data_feedback_account_name()
        profile = self.load_data_feedback_profile(account_name)
        count = int(profile.get("sample_count") or 0)
        score = self.format_data_feedback_profile_number(profile.get("avg_score"), 1)
        self.data_feedback_count_label.configure(text=f"{account_name}  |  已学习 {count} 条  |  平均反馈分 {score}")
