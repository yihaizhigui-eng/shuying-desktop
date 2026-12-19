# -*- coding: utf-8 -*-
"""Data feedback and style-memory paths/options."""

from __future__ import annotations

from .app_config_paths import DATA_FEEDBACK_DIR, STYLE_MEMORY_DIR

DATA_FEEDBACK_DEFAULT_ACCOUNT = "默认账号"
DATA_FEEDBACK_SOURCE_OPTIONS = ("视频识别文案", "爆款洗稿", "精选作品")
DATA_FEEDBACK_AGE_OPTIONS = ("今天数据", "昨天数据", "两天数据", "自定义")
DATA_FEEDBACK_SCRIPT_PLACEHOLDER = (
    "可以粘贴已经发布的完整文案；如果暂时没有文案，只填写上方数据也能保存。\n\n"
    "系统会结合作品数据判断效果：有完整文案的高表现样本会作为下次创作参考，纯数据记录只用于校准账号画像。"
)
DATA_FEEDBACK_MODEL_PROMPT_LIMIT = 18
