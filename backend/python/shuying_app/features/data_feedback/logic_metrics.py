# -*- coding: utf-8 -*-
"""Data feedback text normalization and metric extraction helpers."""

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



def configure_data_feedback_logic_metrics_dependencies(**deps):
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


class DataFeedbackLogicMetricsMixin:
    def normalize_data_feedback_text(self, text):
        text = unicodedata.normalize("NFKC", str(text or ""))
        text = re.sub(r"```(?:json|txt|text|markdown)?|```", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s+", "", text)
        return text.strip()

    def get_data_feedback_digest(self, text):
        return hashlib.sha256(self.normalize_data_feedback_text(text).encode("utf-8", errors="ignore")).hexdigest()[:24]

    def get_data_feedback_source_label(self, source):
        source = str(source or "").strip()
        if source in DATA_FEEDBACK_SOURCE_OPTIONS:
            return source
        return DATA_FEEDBACK_SOURCE_OPTIONS[0] if DATA_FEEDBACK_SOURCE_OPTIONS else "视频识别文案"

    def get_data_feedback_age_label(self, age):
        age = str(age or "").strip()
        if age in DATA_FEEDBACK_AGE_OPTIONS:
            return age
        legacy_aliases = {
            "当天数据": "今天数据",
            "今日数据": "今天数据",
            "当日数据": "今天数据",
            "昨天": "昨天数据",
            "昨日数据": "昨天数据",
        }
        normalized = legacy_aliases.get(age)
        if normalized in DATA_FEEDBACK_AGE_OPTIONS:
            return normalized
        if age == "当天数据" and "当天数据" in DATA_FEEDBACK_AGE_OPTIONS:
            return "当天数据"
        return "自定义"

    def parse_data_feedback_number(self, value):
        text = str(value or "").strip()
        if not text:
            return None
        text = text.replace(",", "").replace("，", "").replace(" ", "")
        text = text.replace("%", "")
        if text in {"-", "--", "暂无", "空", "无", "未知"}:
            return None
        match = re.search(r"-?\d+(?:\.\d+)?", text)
        if not match:
            match = re.search(r"[零〇一二两三四五六七八九十百千万亿]+", text)
            if not match:
                return None
            value = float(self.parse_video_copywriting_count_number(match.group(0)))
        else:
            value = float(match.group(0))
        suffix = text[match.end(): match.end() + 1]
        if suffix == "亿" and value < 100000000:
            value *= 100000000
        elif suffix == "万" and value < 10000:
            value *= 10000
        elif suffix == "千" and value < 1000:
            value *= 1000
        elif suffix == "百" and value < 100:
            value *= 100
        return value

    def extract_data_feedback_metric_value(self, text, keywords, percent=False):
        text = str(text or "").strip()
        if not text:
            return None
        keyword_pattern = "|".join(re.escape(item) for item in keywords if item)
        if not keyword_pattern:
            return None
        number_pattern = r"\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千万亿]+"
        unit_pattern = r"[亿万千百]?"
        suffix = r"\s*%?" if percent else unit_pattern
        patterns = [
            rf"(?:{keyword_pattern})\s*(?:是|为|有|达到|到了|大概|约|约有|：|:)?\s*(?P<num>{number_pattern})\s*(?P<unit>{unit_pattern})\s*%?",
            rf"(?P<num>{number_pattern})\s*(?P<unit>{unit_pattern})\s*%?\s*(?:{keyword_pattern})",
        ]
        for pattern in patterns:
            match = re.search(pattern, text)
            if not match:
                continue
            raw = f"{match.group('num')}{match.group('unit') or ''}"
            value = self.parse_data_feedback_number(raw)
            if value is None:
                continue
            if percent:
                value = self.clamp_data_feedback_percent(value)
            return value
        return None

    def extract_data_feedback_age_detail_from_metrics(self, data):
        if not isinstance(data, dict):
            data = {}
        candidates = [
            data.get("data_age_detail"),
            data.get("data_age"),
            data.get("发布时间"),
            data.get("发布后"),
            data.get("统计时间"),
            data.get("time_range"),
            data.get("age_detail"),
            data.get("notes"),
            data.get("备注"),
        ]
        for value in candidates:
            text = str(value or "").strip()
            if not text:
                continue
            match = re.search(
                r"(发布后\s*[^\n，,。；;]{1,24}|第\s*[零〇一二两三四五六七八九十百千万\d]+\s*天|"
                r"\d+\s*[-到至]\s*\d+\s*小时|\d+\s*小时|当天数据|两天数据|"
                r"\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?)",
                text,
            )
            if match:
                return re.sub(r"\s+", " ", match.group(1)).strip()
        return ""

    def infer_data_feedback_metrics_from_plain_text(self, text):
        text = str(text or "").strip()
        if not text:
            return {}
        return {
            "follower_count": self.extract_data_feedback_metric_value(text, ("当前粉丝数", "当前粉丝", "账号粉丝数", "账号粉丝", "现有粉丝", "粉丝数", "粉丝量", "粉丝"), percent=False),
            "views": self.extract_data_feedback_metric_value(text, ("播放量", "播放", "浏览量", "观看量", "观看", "曝光"), percent=False),
            "completion_rate": self.extract_data_feedback_metric_value(text, ("完播率", "完播", "看完率"), percent=True),
            "five_second_completion_rate": self.extract_data_feedback_metric_value(text, ("5秒完播率", "五秒完播率", "5秒留存", "五秒留存", "5s完播率", "5s留存"), percent=True),
            "two_second_completion_rate": self.extract_data_feedback_metric_value(text, ("2秒完播率", "两秒完播率", "2秒留存", "两秒留存", "2s完播率", "2s留存"), percent=True),
            "avg_watch_seconds": self.extract_data_feedback_metric_value(text, ("均看秒", "平均观看时长", "平均播放时长", "平均观看", "人均观看"), percent=False),
            "likes": self.extract_data_feedback_metric_value(text, ("点赞量", "点赞", "赞"), percent=False),
            "comments": self.extract_data_feedback_metric_value(text, ("评论量", "评论"), percent=False),
            "shares": self.extract_data_feedback_metric_value(text, ("分享量", "分享", "转发量", "转发"), percent=False),
            "favorites": self.extract_data_feedback_metric_value(text, ("收藏量", "收藏"), percent=False),
            "follows": self.extract_data_feedback_metric_value(text, ("关注量", "新增关注", "涨粉", "关注"), percent=False),
            "data_age_detail": self.extract_data_feedback_age_detail_from_metrics({"notes": text}),
        }

    def clamp_data_feedback_percent(self, value):
        try:
            value = float(value)
        except (TypeError, ValueError):
            return None
        return max(0.0, min(100.0, value))

    def count_data_feedback_dialogue_lines(self, text):
        return len([line for line in str(text or "").splitlines() if self.is_wash_dialogue_line_for_similarity(line)])
