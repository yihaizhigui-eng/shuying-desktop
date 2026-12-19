# -*- coding: utf-8 -*-
"""Model option helpers for AI runtime."""

from __future__ import annotations

import re

from shuying_app.app.app_config import (
    AI_IMAGE_GENERATION_MODEL_MARKERS,
    AI_NON_CHAT_MODEL_MARKERS,
    DIALOGUE_MODEL_PLACEHOLDER,
    VIDEO_COPYWRITING_AUTO_FAST_MODEL,
    VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER,
    VIDEO_COPYWRITING_EXCLUDED_MODEL_MARKERS,
    VIDEO_COPYWRITING_VISION_MODEL_PLACEHOLDER,
)
from shuying_app.services import ai_models as modular_ai_models

def split_internal_model_options(value):
    if isinstance(value, list):
        parts = value
    else:
        parts = re.split(r"[,;，；\n]+", str(value or ""))
    return [str(part).strip() for part in parts if str(part).strip()]


def is_model_placeholder(value):
    return str(value or "").strip() in {
        "",
        "自动",
        DIALOGUE_MODEL_PLACEHOLDER,
        VIDEO_COPYWRITING_VISION_MODEL_PLACEHOLDER,
        VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER,
    }


def normalize_video_copywriting_model_key(model):
    return modular_ai_models.normalize_video_copywriting_model_key(model)


def normalize_ai_model_alias(model):
    return modular_ai_models.normalize_ai_model_alias(model)


def is_gemini_model(model):
    return modular_ai_models.is_gemini_model(model)


def is_gemini_4_model(model):
    return modular_ai_models.is_gemini_4_model(model)


def is_gemini_pro_model(model):
    return modular_ai_models.is_gemini_pro_model(model)


def is_gpt_model(model):
    return modular_ai_models.is_gpt_model(model)


def is_openai_reasoning_model(model):
    return modular_ai_models.is_openai_reasoning_model(model)


def detect_ai_model_family(model, provider=None):
    return modular_ai_models.detect_ai_model_family(model, provider)


def is_deepseek_model(model):
    return modular_ai_models.is_deepseek_model(model)


def is_qwen_model(model):
    return modular_ai_models.is_qwen_model(model)


def is_claude_model(model, provider=None):
    return modular_ai_models.is_claude_model(model, provider)


def is_kimi_model(model):
    return modular_ai_models.is_kimi_model(model)


def is_doubao_model(model):
    return modular_ai_models.is_doubao_model(model)


def is_video_copywriting_excluded_model(model):
    return modular_ai_models.is_video_copywriting_excluded_model(model, VIDEO_COPYWRITING_EXCLUDED_MODEL_MARKERS)


def is_ai_non_chat_model(model):
    return modular_ai_models.is_ai_non_chat_model(model, AI_NON_CHAT_MODEL_MARKERS)


def is_ai_image_generation_model(model):
    return modular_ai_models.is_ai_image_generation_model(model, AI_IMAGE_GENERATION_MODEL_MARKERS)


def is_video_copywriting_auto_fast_model(model):
    return modular_ai_models.is_video_copywriting_auto_fast_model(model, VIDEO_COPYWRITING_AUTO_FAST_MODEL)


def is_video_copywriting_model_picker_item(model):
    return modular_ai_models.is_video_copywriting_model_picker_item(
        model,
        VIDEO_COPYWRITING_AUTO_FAST_MODEL,
        VIDEO_COPYWRITING_VISION_MODEL_PLACEHOLDER,
    )


def is_real_ai_model_option(model):
    return modular_ai_models.is_real_ai_model_option(
        model,
        {
            "",
            "鑷姩",
            DIALOGUE_MODEL_PLACEHOLDER,
            VIDEO_COPYWRITING_VISION_MODEL_PLACEHOLDER,
            VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER,
        },
        VIDEO_COPYWRITING_AUTO_FAST_MODEL,
        VIDEO_COPYWRITING_VISION_MODEL_PLACEHOLDER,
        AI_NON_CHAT_MODEL_MARKERS,
    )


def score_video_copywriting_vision_model_speed(model):
    return modular_ai_models.score_video_copywriting_vision_model_speed(model)


def choose_fastest_video_copywriting_vision_model(models):
    return modular_ai_models.choose_fastest_video_copywriting_vision_model(
        models,
        is_real_ai_model_option,
        is_video_copywriting_excluded_model,
    )


def is_video_copywriting_vision_model(model):
    return modular_ai_models.is_video_copywriting_vision_model(
        model,
        is_model_placeholder,
        is_video_copywriting_excluded_model,
    )


def filter_video_copywriting_vision_models(models):
    return modular_ai_models.filter_video_copywriting_vision_models(models, is_video_copywriting_vision_model)


def extract_model_ids_from_response(payload):
    return modular_ai_models.extract_model_ids_from_response(payload)


def extract_vision_model_ids_from_response(payload):
    return modular_ai_models.extract_vision_model_ids_from_response(
        payload,
        is_video_copywriting_excluded_model,
        is_video_copywriting_vision_model,
    )
