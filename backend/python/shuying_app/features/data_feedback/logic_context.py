# -*- coding: utf-8 -*-
"""Data feedback prompt instruction and context helpers."""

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
    build_platform_review_guidance,
)

_deps = {}
DATA_FEEDBACK_SOURCE_OPTIONS = ()
DATA_FEEDBACK_AGE_OPTIONS = ()
DATA_FEEDBACK_MODEL_PROMPT_LIMIT = 18



def configure_data_feedback_logic_context_dependencies(**deps):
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


class DataFeedbackLogicContextMixin:
    def build_account_stage_writing_instruction(self, account_name=None):
        try:
            account_name = normalize_data_feedback_account_name(account_name or self.get_active_data_feedback_account_name())
            profile = self.load_data_feedback_profile(account_name)
        except Exception:
            profile = {}
        sample_count = int(profile.get("sample_count") or 0)
        thresholds = profile.get("performance_thresholds") if isinstance(profile.get("performance_thresholds"), dict) else {}
        thresholds = self.normalize_data_feedback_performance_thresholds(thresholds)
        bucket = str(thresholds.get("bucket") or "未知体量")
        try:
            follower_count = float(profile.get("avg_follower_count") or 0)
        except (TypeError, ValueError):
            follower_count = 0.0

        cold_start = sample_count < 6 or bucket in {"未知体量", "一万粉以下"} or (0 < follower_count < 10000)
        stable = sample_count >= 20 and bucket in {"十万到百万粉", "百万粉以上"}
        if cold_start:
            return """【账号阶段：冷启动 / 低权重】
- 不增加空泛分析数量，而是把关键转折处的软判断替换成场景硬深度：必须点明一个具体原因、代价、潜台词或关系变化，并能指回当前动作、物件、表情或台词。
- 开头和前段优先保证事件清楚、冲突明确、因果紧；不能让观众先猜人物关系，也不能用背景课拖慢主线。
- 每一处深度都要帮助观众看懂“为什么下一步会发生”，禁止写换一部电影也成立的金句。"""
        if stable:
            return """【账号阶段：稳定账号】
- 优先保留数据反馈库里已经验证有效的节奏、开头和口吻，只在弱节点补场景硬深度。
- 不为了显得更深而改变成熟账号的叙事速度；硬深度必须服务当前冲突和下一步剧情。"""
        return """【账号阶段：成长期】
- 在保证剧情推进速度的前提下，把人物决定、关系变化和反转前后的软分析升级为场景硬深度。
- 深度必须短、具体、能推动理解；避免连续两句分析，避免把中段写成影评课。"""

    def build_data_feedback_instruction(self, mode="video_copywriting", account_name=None):
        account_name = normalize_data_feedback_account_name(account_name or self.get_active_data_feedback_account_name())
        profile = self.load_data_feedback_profile(account_name)
        sample_count = int(profile.get("sample_count") or 0)
        if sample_count <= 0:
            return ""
        source_counts = profile.get("source_counts") if isinstance(profile.get("source_counts"), dict) else {}
        media_type_counts = profile.get("media_type_counts") if isinstance(profile.get("media_type_counts"), dict) else {}
        performance_counts = profile.get("performance_counts") if isinstance(profile.get("performance_counts"), dict) else {}
        performance_thresholds = profile.get("performance_thresholds") if isinstance(profile.get("performance_thresholds"), dict) else {}
        performance_thresholds = self.normalize_data_feedback_performance_thresholds(performance_thresholds)
        examples, bad_examples = self.collect_data_feedback_examples(limit=6, account_name=account_name)
        source_text = "、".join(f"{key}{value}条" for key, value in source_counts.items())
        media_type_text = "、".join(f"{key}{value}条" for key, value in media_type_counts.items())
        performance_text = "、".join(f"{key}{value}条" for key, value in performance_counts.items())
        positive_text = "\n".join(f"- {self.truncate_inline_text(item, 120)}" for item in examples) or "- 暂无高分样本"
        anti_text = "\n".join(f"- {self.truncate_inline_text(item, 120)}" for item in bad_examples) or "- 暂无低分样本"
        platform_review_guidance = build_platform_review_guidance(profile)
        platform_review_block = (
            f"\n{platform_review_guidance}\n" if platform_review_guidance else "\n"
        )
        return (
            "[数据反馈库]\n"
            f"当前调用账号：{account_name}。这是该账号用户确认过的数据表现反馈，不是风格记忆。创作时要一起参考它，目标是提升这个账号下一次播放、完播和互动。\n"
            f"样本数：{sample_count} 条。来源分布：{source_text or '无'}。作品类型分布：{media_type_text or '未标注'}。\n"
            f"平均反馈分：{profile.get('avg_score') or 0}；平均完播率：{profile.get('avg_completion_rate') or 0}%；"
            f"平均5秒完播率：{profile.get('avg_five_second_completion_rate') or 0}%；"
            f"平均2秒完播率：{profile.get('avg_two_second_completion_rate') or 0}%；平均播放量：{profile.get('avg_views') or 0}；"
            f"平均粉丝数：{profile.get('avg_follower_count') or 0}；平均播放/粉丝倍数：{profile.get('avg_view_follower_ratio') or 0}x；"
            f"体量判断分布：{performance_text or '暂无'}；判断方式：{performance_thresholds.get('source') or '体量分桶兜底'}；"
            f"体量档位：{performance_thresholds.get('bucket') or '未知体量'}；"
            f"当前判断线：爆款≥{performance_thresholds.get('viral_ratio') or 0}x，高表现≥{performance_thresholds.get('strong_ratio') or 0}x，达标≥{performance_thresholds.get('expected_ratio') or 0}x。\n"
            "如果样本里有当前粉丝数，判断爆款和低数据必须按播放量除以粉丝数，不要只看绝对播放量；同样播放量在不同粉丝体量下含义不同。\n"
            f"高分样本更像这样：\n{positive_text}\n"
            f"低分样本要避开：\n{anti_text}\n"
            "写作时优先学高分样本的节奏、开头、承接和增量嵌入方式；遇到低分样本里常见的问题，要主动避开同样的说法、结构和节奏。\n"
            f"{platform_review_block}"
            "不要把这份库当成固定模板，只当成“下一次更容易涨播放的经验参考”。"
        )

    def build_data_feedback_context(self, mode="video_copywriting"):
        account_name = self.get_active_data_feedback_account_name()
        profile = self.load_data_feedback_profile(account_name)
        sample_count = int(profile.get("sample_count") or 0)
        if sample_count <= 0:
            return {}
        return {
            "instruction": self.build_data_feedback_instruction(mode=mode, account_name=account_name),
            "account_name": account_name,
            "sample_count": sample_count,
            "avg_score": profile.get("avg_score", 0.0),
            "avg_completion_rate": profile.get("avg_completion_rate", 0.0),
            "avg_five_second_completion_rate": profile.get("avg_five_second_completion_rate", 0.0),
            "avg_two_second_completion_rate": profile.get("avg_two_second_completion_rate", 0.0),
            "avg_views": profile.get("avg_views", 0.0),
            "avg_follower_count": profile.get("avg_follower_count", 0.0),
            "avg_view_follower_ratio": profile.get("avg_view_follower_ratio", 0.0),
            "performance_counts": profile.get("performance_counts", {}),
            "performance_thresholds": profile.get("performance_thresholds", {}),
            "source_counts": profile.get("source_counts", {}),
            "media_type_counts": profile.get("media_type_counts", {}),
            "top_examples": list(profile.get("top_examples") or [])[:6],
            "anti_patterns": list(profile.get("anti_patterns") or [])[:6],
            "platform_review_feedback": profile.get("platform_review_feedback", {}),
        }
