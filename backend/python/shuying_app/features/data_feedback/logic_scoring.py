# -*- coding: utf-8 -*-
"""Data feedback entry building, weighting, and scoring helpers."""

from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import unicodedata
from datetime import datetime
from pathlib import Path

from shuying_app.features.data_feedback.logic_review_notes import (
    extract_platform_review_signals,
)

_deps = {}
DATA_FEEDBACK_SOURCE_OPTIONS = ()
DATA_FEEDBACK_AGE_OPTIONS = ()
DATA_FEEDBACK_MODEL_PROMPT_LIMIT = 18
DATA_FEEDBACK_MIN_ADAPTIVE_RATIO_SAMPLES = 8
DATA_FEEDBACK_DEFAULT_VIEW_PERFORMANCE_THRESHOLDS = {
    "viral_ratio": 8.0,
    "strong_ratio": 3.0,
    "expected_ratio": 1.0,
    "low_ratio": 0.5,
    "source": "体量分桶兜底",
    "bucket": "未知体量",
}
DATA_FEEDBACK_FOLLOWER_BUCKET_THRESHOLDS = (
    {
        "max_followers": 10000,
        "bucket": "一万粉以下",
        "viral_ratio": 8.0,
        "strong_ratio": 3.0,
        "expected_ratio": 1.0,
        "low_ratio": 0.45,
    },
    {
        "max_followers": 100000,
        "bucket": "一万到十万粉",
        "viral_ratio": 5.0,
        "strong_ratio": 2.0,
        "expected_ratio": 0.7,
        "low_ratio": 0.3,
    },
    {
        "max_followers": 1000000,
        "bucket": "十万到百万粉",
        "viral_ratio": 2.5,
        "strong_ratio": 1.0,
        "expected_ratio": 0.35,
        "low_ratio": 0.15,
    },
    {
        "max_followers": None,
        "bucket": "百万粉以上",
        "viral_ratio": 1.2,
        "strong_ratio": 0.55,
        "expected_ratio": 0.2,
        "low_ratio": 0.08,
    },
)



def configure_data_feedback_logic_scoring_dependencies(**deps):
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


class DataFeedbackLogicScoringMixin:
    def build_data_feedback_entry(self, source, text, metrics=None, context=None):
        text = str(text or "").strip()
        metrics = metrics if isinstance(metrics, dict) else {}
        context = context if isinstance(context, dict) else {}
        digest = self.get_data_feedback_digest(text or json.dumps(metrics, ensure_ascii=False, sort_keys=True))
        source_label = self.get_data_feedback_source_label(source)
        age_label = self.get_data_feedback_age_label(context.get("data_age"))
        follower_count = self.parse_data_feedback_number(metrics.get("follower_count"))
        metric_views = self.parse_data_feedback_number(metrics.get("views"))
        completion_rate = self.clamp_data_feedback_percent(self.parse_data_feedback_number(metrics.get("completion_rate")))
        five_second_completion_rate = self.clamp_data_feedback_percent(self.parse_data_feedback_number(metrics.get("five_second_completion_rate")))
        two_second_completion_rate = self.clamp_data_feedback_percent(self.parse_data_feedback_number(metrics.get("two_second_completion_rate")))
        avg_watch = self.parse_data_feedback_number(metrics.get("avg_watch_seconds"))
        likes = self.parse_data_feedback_number(metrics.get("likes"))
        comments = self.parse_data_feedback_number(metrics.get("comments"))
        shares = self.parse_data_feedback_number(metrics.get("shares"))
        favorites = self.parse_data_feedback_number(metrics.get("favorites"))
        follows = self.parse_data_feedback_number(metrics.get("follows"))
        performance_thresholds = self.get_data_feedback_account_performance_thresholds(context, follower_count=follower_count)
        score_context = dict(context)
        score_context["performance_thresholds"] = performance_thresholds
        score = self.score_data_feedback_entry(
            text,
            {
                "views": metric_views,
                "follower_count": follower_count,
                "completion_rate": completion_rate,
                "five_second_completion_rate": five_second_completion_rate,
                "two_second_completion_rate": two_second_completion_rate,
                "avg_watch_seconds": avg_watch,
                "likes": likes,
                "comments": comments,
                "shares": shares,
                "favorites": favorites,
                "follows": follows,
            },
            context=score_context,
        )
        view_follower_ratio = self.get_data_feedback_view_follower_ratio(metric_views, follower_count)
        created_at = datetime.now().isoformat(timespec="seconds")
        review_signals = extract_platform_review_signals(
            context.get("note"),
            reviewed_at=(
                context.get("platform_reviewed_at")
                or context.get("reviewed_at")
                or created_at
            ),
        )
        return {
            "id": digest,
            "created_at": created_at,
            "source": source_label,
            "account_name": normalize_data_feedback_account_name(context.get("account_name") or self.get_active_data_feedback_account_name()),
            "platform": str(context.get("platform") or "").strip(),
            "media_type": str(context.get("media_type") or "").strip(),
            "movie_name": str(context.get("movie_name") or "").strip(),
            "presenter_name": str(context.get("presenter_name") or "").strip(),
            "data_age": age_label,
            "data_age_detail": str(context.get("data_age_detail") or "").strip(),
            "script": text,
            "script_is_metric_summary": bool(context.get("script_is_metric_summary")),
            "metric_summary": str(context.get("metric_summary") or "").strip(),
            "script_digest": self.get_data_feedback_digest(text),
            "char_count": self.count_wash_text_chars(text),
            "line_count": len([line for line in text.splitlines() if line.strip()]),
            "dialogue_line_count": self.count_data_feedback_dialogue_lines(text),
            "increment_line_count": len([line for line in text.splitlines() if self.is_increment_label_line(line.strip())]),
            "dialogue_ratio": round(self.count_data_feedback_dialogue_lines(text) / max(len([line for line in text.splitlines() if line.strip()]), 1), 3),
            "follower_count": follower_count,
            "views": metric_views,
            "view_follower_ratio": view_follower_ratio,
            "performance_level": self.classify_data_feedback_view_performance(
                view_follower_ratio,
                thresholds=performance_thresholds,
            ),
            "performance_thresholds_source": performance_thresholds.get("source", ""),
            "follower_bucket": performance_thresholds.get("bucket", ""),
            "completion_rate": completion_rate,
            "five_second_completion_rate": five_second_completion_rate,
            "two_second_completion_rate": two_second_completion_rate,
            "avg_watch_seconds": avg_watch,
            "likes": likes,
            "comments": comments,
            "shares": shares,
            "favorites": favorites,
            "follows": follows,
            "published_at": str(context.get("published_at") or "").strip(),
            "note": str(context.get("note") or "").strip(),
            **review_signals,
            "score": round(float(score), 3),
            "weight": float(context.get("weight") or self.get_data_feedback_weight(age_label, context.get("data_age_detail"))),
            "sample_file": f"samples/{digest}.txt",
        }

    def get_data_feedback_weight(self, age_label, age_detail=None):
        age_label = self.get_data_feedback_age_label(age_label)
        if age_label in {"当天数据", "今天数据"}:
            return 0.4
        if age_label == "昨天数据":
            return 0.75
        if age_label == "两天数据":
            return 1.0
        detail = str(age_detail or "").strip()
        if re.search(r"(小时|0\s*-\s*6|0到6|当天|当日|今天|今日)", detail):
            return 0.45
        if re.search(r"(昨天|昨日|24\s*小时|第\s*2\s*天|第二天)", detail):
            return 0.75
        if re.search(r"(两天|2天|二天|48\s*小时)", detail):
            return 1.0
        if re.search(r"(三天|3天|第\s*3\s*天|第三天|72\s*小时)", detail):
            return 0.9
        return 0.7

    def get_data_feedback_view_follower_ratio(self, views, follower_count):
        views = self.parse_data_feedback_number(views)
        follower_count = self.parse_data_feedback_number(follower_count)
        if views is None or follower_count is None or follower_count <= 0:
            return None
        return round(max(views, 0.0) / follower_count, 4)

    def _data_feedback_percentile(self, values, percentile):
        values = sorted(float(value) for value in values if value is not None and float(value) >= 0)
        if not values:
            return 0.0
        if len(values) == 1:
            return values[0]
        position = (len(values) - 1) * max(0.0, min(1.0, float(percentile)))
        lower = int(math.floor(position))
        upper = int(math.ceil(position))
        if lower == upper:
            return values[lower]
        weight = position - lower
        return values[lower] * (1 - weight) + values[upper] * weight

    def get_data_feedback_follower_bucket_thresholds(self, follower_count=None):
        follower_count = self.parse_data_feedback_number(follower_count)
        if follower_count is None or follower_count <= 0:
            return dict(DATA_FEEDBACK_DEFAULT_VIEW_PERFORMANCE_THRESHOLDS)
        for bucket in DATA_FEEDBACK_FOLLOWER_BUCKET_THRESHOLDS:
            max_followers = bucket.get("max_followers")
            if max_followers is None or follower_count <= float(max_followers):
                data = dict(DATA_FEEDBACK_DEFAULT_VIEW_PERFORMANCE_THRESHOLDS)
                data.update(bucket)
                data["source"] = "体量分桶兜底"
                return data
        return dict(DATA_FEEDBACK_DEFAULT_VIEW_PERFORMANCE_THRESHOLDS)

    def normalize_data_feedback_performance_thresholds(self, thresholds=None, follower_count=None):
        base = self.get_data_feedback_follower_bucket_thresholds(follower_count)
        if isinstance(thresholds, dict):
            for key in ("viral_ratio", "strong_ratio", "expected_ratio", "low_ratio", "source", "bucket"):
                if key in thresholds:
                    base[key] = thresholds[key]
        try:
            low = max(float(base.get("low_ratio") or 0.01), 0.01)
            expected = max(float(base.get("expected_ratio") or low), low)
            strong = max(float(base.get("strong_ratio") or expected), expected)
            viral = max(float(base.get("viral_ratio") or strong), strong)
        except (TypeError, ValueError):
            return dict(DATA_FEEDBACK_DEFAULT_VIEW_PERFORMANCE_THRESHOLDS)
        if expected <= low:
            expected = low * 1.2
        if strong <= expected:
            strong = expected * 1.4
        if viral <= strong:
            viral = strong * 1.5
        return {
            "viral_ratio": round(viral, 4),
            "strong_ratio": round(strong, 4),
            "expected_ratio": round(expected, 4),
            "low_ratio": round(low, 4),
            "source": str(base.get("source") or "体量分桶兜底"),
            "bucket": str(base.get("bucket") or "未知体量"),
        }

    def build_data_feedback_performance_thresholds(self, ratios=None, follower_counts=None):
        values = []
        for ratio in ratios or []:
            try:
                ratio_value = float(ratio)
            except (TypeError, ValueError):
                continue
            if ratio_value >= 0:
                values.append(ratio_value)
        follower_values = []
        for follower_count in follower_counts or []:
            follower_count = self.parse_data_feedback_number(follower_count)
            if follower_count is not None and follower_count > 0:
                follower_values.append(follower_count)
        median_follower_count = self._data_feedback_percentile(follower_values, 0.5) if follower_values else None
        if len(values) < DATA_FEEDBACK_MIN_ADAPTIVE_RATIO_SAMPLES:
            return self.normalize_data_feedback_performance_thresholds(follower_count=median_follower_count)
        return self.normalize_data_feedback_performance_thresholds(
            {
                "viral_ratio": self._data_feedback_percentile(values, 0.90),
                "strong_ratio": self._data_feedback_percentile(values, 0.75),
                "expected_ratio": self._data_feedback_percentile(values, 0.50),
                "low_ratio": self._data_feedback_percentile(values, 0.25),
                "source": "账号历史校准",
                "bucket": self.get_data_feedback_follower_bucket_thresholds(median_follower_count).get("bucket", "未知体量"),
            }
        )

    def get_data_feedback_account_performance_thresholds(self, context=None, follower_count=None):
        context = context if isinstance(context, dict) else {}
        if isinstance(context.get("performance_thresholds"), dict):
            return self.normalize_data_feedback_performance_thresholds(context.get("performance_thresholds"), follower_count=follower_count)
        if follower_count is None:
            follower_count = context.get("follower_count")
        account_name = context.get("account_name") or ""
        try:
            if not account_name:
                account_name = self.get_active_data_feedback_account_name()
            profile = self.load_data_feedback_profile(account_name)
        except Exception:
            profile = {}
        thresholds = profile.get("performance_thresholds") if isinstance(profile, dict) else None
        return self.normalize_data_feedback_performance_thresholds(thresholds, follower_count=follower_count)

    def classify_data_feedback_view_performance(self, ratio, thresholds=None):
        try:
            ratio = float(ratio)
        except (TypeError, ValueError):
            return ""
        thresholds = self.normalize_data_feedback_performance_thresholds(thresholds)
        if ratio >= float(thresholds["viral_ratio"]):
            return "爆款"
        if ratio >= float(thresholds["strong_ratio"]):
            return "高表现"
        if ratio >= float(thresholds["expected_ratio"]):
            return "达标"
        if ratio >= float(thresholds["low_ratio"]):
            return "一般"
        return "低于账号体量"

    def score_data_feedback_view_reach(self, views, follower_count, thresholds=None):
        views = self.parse_data_feedback_number(views)
        if views is None:
            return 0.0
        ratio = self.get_data_feedback_view_follower_ratio(views, follower_count)
        if ratio is None:
            return math.log10(max(views, 1.0) + 1.0) * 8.0
        thresholds = self.normalize_data_feedback_performance_thresholds(thresholds)
        viral_ratio = float(thresholds["viral_ratio"])
        strong_ratio = float(thresholds["strong_ratio"])
        expected_ratio = float(thresholds["expected_ratio"])
        low_ratio = float(thresholds["low_ratio"])
        absolute_signal = math.log10(max(views, 1.0) + 1.0) * 2.0
        if ratio >= viral_ratio:
            relative_signal = 42.0 + min(math.log10((ratio / max(viral_ratio, 0.01)) + 1.0) * 8.0, 10.0)
        elif ratio >= strong_ratio:
            relative_signal = 32.0 + ((ratio - strong_ratio) / max(viral_ratio - strong_ratio, 0.01)) * 8.0
        elif ratio >= expected_ratio:
            relative_signal = 22.0 + ((ratio - expected_ratio) / max(strong_ratio - expected_ratio, 0.01)) * 8.0
        elif ratio >= low_ratio:
            relative_signal = 12.0 + ((ratio - low_ratio) / max(expected_ratio - low_ratio, 0.01)) * 8.0
        else:
            relative_signal = max(0.0, ratio / max(low_ratio, 0.01) * 8.0)
        if ratio < low_ratio:
            relative_signal -= min(((low_ratio - ratio) / max(low_ratio, 0.01)) * 8.0, 8.0)
        return max(0.0, absolute_signal + relative_signal)

    def score_data_feedback_entry(self, text, metrics, context=None):
        context = context or {}
        char_count = self.count_wash_text_chars(text)
        line_count = max(len([line for line in str(text or "").splitlines() if line.strip()]), 1)
        dialogue_lines = self.count_data_feedback_dialogue_lines(text)
        dialogue_ratio = dialogue_lines / line_count
        increment_line_count = len([line for line in str(text or "").splitlines() if self.is_increment_label_line(line.strip())])
        completion_rate = self.clamp_data_feedback_percent(metrics.get("completion_rate"))
        views = self.parse_data_feedback_number(metrics.get("views"))
        likes = self.parse_data_feedback_number(metrics.get("likes"))
        comments = self.parse_data_feedback_number(metrics.get("comments"))
        shares = self.parse_data_feedback_number(metrics.get("shares"))
        favorites = self.parse_data_feedback_number(metrics.get("favorites"))
        follows = self.parse_data_feedback_number(metrics.get("follows"))
        avg_watch = self.parse_data_feedback_number(metrics.get("avg_watch_seconds"))
        score = 0.0
        if completion_rate is not None:
            score += min(completion_rate, 100.0) * 0.42
        five_second_completion_rate = self.clamp_data_feedback_percent(metrics.get("five_second_completion_rate"))
        two_second_completion_rate = self.clamp_data_feedback_percent(metrics.get("two_second_completion_rate"))
        follower_count = self.parse_data_feedback_number(metrics.get("follower_count"))
        performance_thresholds = self.get_data_feedback_account_performance_thresholds(context, follower_count=follower_count)
        if five_second_completion_rate is not None:
            score += min(five_second_completion_rate, 100.0) * 0.18
        if two_second_completion_rate is not None:
            score += min(two_second_completion_rate, 100.0) * 0.12
        if views is not None:
            score += self.score_data_feedback_view_reach(views, follower_count, thresholds=performance_thresholds)
        if likes is not None:
            score += math.log10(max(likes, 1.0) + 1.0) * 6.0
        if comments is not None:
            score += math.log10(max(comments, 1.0) + 1.0) * 4.0
        if shares is not None:
            score += math.log10(max(shares, 1.0) + 1.0) * 5.0
        if favorites is not None:
            score += math.log10(max(favorites, 1.0) + 1.0) * 3.5
        if follows is not None:
            score += math.log10(max(follows, 1.0) + 1.0) * 6.5
        if avg_watch is not None:
            score += min(max(avg_watch, 0.0), 1200.0) / 22.0
        if char_count >= 500:
            score += min(char_count / 12000.0, 1.0) * 7.0
        if line_count >= 18:
            score += min(line_count / 90.0, 1.0) * 5.0
        if dialogue_ratio > 0.08:
            score += 4.0
        if increment_line_count > 0:
            score += min(increment_line_count, 8) * 1.2
        source = self.get_data_feedback_source_label(context.get("source") or metrics.get("source"))
        if source == "精选作品":
            score += 2.0
        elif source == "爆款洗稿":
            score += 1.2
        elif source == "视频识别文案":
            score += 0.8
        age_label = self.get_data_feedback_age_label(context.get("data_age"))
        score *= self.get_data_feedback_weight(age_label, context.get("data_age_detail"))
        return round(score, 3)
