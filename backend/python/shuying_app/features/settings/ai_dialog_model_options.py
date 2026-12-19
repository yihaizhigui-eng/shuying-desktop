# -*- coding: utf-8 -*-
"""AI settings model option and runtime model helper facade."""

from __future__ import annotations

from shuying_app.features.settings import ai_dialog_model_config as _config
from shuying_app.features.settings.ai_dialog_model_config import (
    AggregateAIAPI,
    choose_fastest_video_copywriting_vision_model,
    configure_ai_dialog_model_options_dependencies,
    extract_model_ids_from_response,
    extract_vision_model_ids_from_response,
    filter_video_copywriting_vision_models,
    is_model_placeholder,
    is_real_ai_model_option,
    is_video_copywriting_auto_fast_model,
    is_video_copywriting_vision_model,
    normalize_ai_api_settings,
    normalize_ai_base_url,
    redact_ai_secret,
    split_internal_model_options,
)
from shuying_app.features.settings.ai_dialog_model_dropdown import AISettingsDialogModelDropdownMixin
from shuying_app.features.settings.ai_dialog_model_ranking import AISettingsDialogModelRankingMixin
from shuying_app.features.settings.ai_dialog_model_selection import AISettingsDialogModelSelectionMixin


def _dep(name):
    return _config.dep(name)


def __getattr__(name):
    if name in {
        "AI_PROVIDER_GROUPS",
        "AI_PROVIDER_PRESETS",
        "AI_SETTINGS_PATH",
        "DEFAULT_AGGREGATOR_CHAT_PATH",
        "DEFAULT_AGGREGATOR_MODELS_PATH",
        "DEFAULT_AGGREGATOR_RESPONSES_PATH",
        "DEFAULT_DIALOGUE_MODEL",
        "DIALOGUE_MODEL_PLACEHOLDER",
        "VIDEO_COPYWRITING_AUTO_FAST_MODEL",
        "VIDEO_COPYWRITING_JIYING_DEFAULT_VISION_MODELS",
        "VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER",
        "VIDEO_COPYWRITING_VISION_MODEL_PLACEHOLDER",
        "VIDEO_COPYWRITING_UI_MODEL_VENDOR_LIMIT",
    }:
        return getattr(_config, name)
    raise AttributeError(name)


class AISettingsDialogModelOptionsMixin(
    AISettingsDialogModelDropdownMixin,
    AISettingsDialogModelSelectionMixin,
    AISettingsDialogModelRankingMixin,
):
    pass


__all__ = [
    "AISettingsDialogModelOptionsMixin",
    "configure_ai_dialog_model_options_dependencies",
    "_dep",
    "AggregateAIAPI",
    "choose_fastest_video_copywriting_vision_model",
    "extract_model_ids_from_response",
    "extract_vision_model_ids_from_response",
    "filter_video_copywriting_vision_models",
    "is_model_placeholder",
    "is_real_ai_model_option",
    "is_video_copywriting_auto_fast_model",
    "is_video_copywriting_vision_model",
    "normalize_ai_api_settings",
    "normalize_ai_base_url",
    "redact_ai_secret",
    "split_internal_model_options",
]
