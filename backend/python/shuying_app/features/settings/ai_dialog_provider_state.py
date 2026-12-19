# -*- coding: utf-8 -*-
"""AI settings provider selection and saved state helpers."""

from __future__ import annotations

from shuying_app.features.settings.ai_dialog_model_options import (
    AISettingsDialogModelOptionsMixin,
    configure_ai_dialog_model_options_dependencies,
)
from shuying_app.features.settings.ai_dialog_provider_selection import (
    AISettingsDialogProviderSelectionMixin,
    configure_ai_dialog_provider_selection_dependencies,
)
from shuying_app.features.settings.ai_dialog_saved_state import (
    AISettingsDialogSavedStateMixin,
    configure_ai_dialog_saved_state_dependencies,
)

_deps = {}
AI_PROVIDER_GROUPS = None
AI_PROVIDER_PRESETS = None
AI_SETTINGS_PATH = None
DEFAULT_AGGREGATOR_CHAT_PATH = None
DEFAULT_AGGREGATOR_MODELS_PATH = None
DEFAULT_AGGREGATOR_RESPONSES_PATH = None
DEFAULT_DIALOGUE_MODEL = None
DIALOGUE_MODEL_PLACEHOLDER = None
VIDEO_COPYWRITING_AUTO_FAST_MODEL = None
VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER = None
VIDEO_COPYWRITING_VISION_MODEL_PLACEHOLDER = None


def configure_ai_dialog_provider_state_dependencies(**deps):
    global AI_PROVIDER_GROUPS, AI_PROVIDER_PRESETS, AI_SETTINGS_PATH, DEFAULT_AGGREGATOR_CHAT_PATH, DEFAULT_AGGREGATOR_MODELS_PATH, DEFAULT_AGGREGATOR_RESPONSES_PATH, DEFAULT_DIALOGUE_MODEL, DIALOGUE_MODEL_PLACEHOLDER, VIDEO_COPYWRITING_AUTO_FAST_MODEL, VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER, VIDEO_COPYWRITING_VISION_MODEL_PLACEHOLDER
    _deps.update(deps)
    AI_PROVIDER_GROUPS = deps.get("AI_PROVIDER_GROUPS", AI_PROVIDER_GROUPS)
    AI_PROVIDER_PRESETS = deps.get("AI_PROVIDER_PRESETS", AI_PROVIDER_PRESETS)
    AI_SETTINGS_PATH = deps.get("AI_SETTINGS_PATH", AI_SETTINGS_PATH)
    DEFAULT_AGGREGATOR_CHAT_PATH = deps.get("DEFAULT_AGGREGATOR_CHAT_PATH", DEFAULT_AGGREGATOR_CHAT_PATH)
    DEFAULT_AGGREGATOR_MODELS_PATH = deps.get("DEFAULT_AGGREGATOR_MODELS_PATH", DEFAULT_AGGREGATOR_MODELS_PATH)
    DEFAULT_AGGREGATOR_RESPONSES_PATH = deps.get("DEFAULT_AGGREGATOR_RESPONSES_PATH", DEFAULT_AGGREGATOR_RESPONSES_PATH)
    DEFAULT_DIALOGUE_MODEL = deps.get("DEFAULT_DIALOGUE_MODEL", DEFAULT_DIALOGUE_MODEL)
    DIALOGUE_MODEL_PLACEHOLDER = deps.get("DIALOGUE_MODEL_PLACEHOLDER", DIALOGUE_MODEL_PLACEHOLDER)
    VIDEO_COPYWRITING_AUTO_FAST_MODEL = deps.get("VIDEO_COPYWRITING_AUTO_FAST_MODEL", VIDEO_COPYWRITING_AUTO_FAST_MODEL)
    VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER = deps.get("VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER", VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER)
    VIDEO_COPYWRITING_VISION_MODEL_PLACEHOLDER = deps.get("VIDEO_COPYWRITING_VISION_MODEL_PLACEHOLDER", VIDEO_COPYWRITING_VISION_MODEL_PLACEHOLDER)
    configure_ai_dialog_model_options_dependencies(**deps)
    configure_ai_dialog_provider_selection_dependencies(**deps)
    configure_ai_dialog_saved_state_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"AI settings dialog dependency not configured: {name}")
    return value


def AggregateAIAPI(*args, **kwargs):
    return _dep("AggregateAIAPI")(*args, **kwargs)


def choose_fastest_video_copywriting_vision_model(*args, **kwargs):
    return _dep("choose_fastest_video_copywriting_vision_model")(*args, **kwargs)


def extract_model_ids_from_response(*args, **kwargs):
    return _dep("extract_model_ids_from_response")(*args, **kwargs)


def extract_vision_model_ids_from_response(*args, **kwargs):
    return _dep("extract_vision_model_ids_from_response")(*args, **kwargs)


def filter_video_copywriting_vision_models(*args, **kwargs):
    return _dep("filter_video_copywriting_vision_models")(*args, **kwargs)


def is_model_placeholder(*args, **kwargs):
    return _dep("is_model_placeholder")(*args, **kwargs)


def is_real_ai_model_option(*args, **kwargs):
    return _dep("is_real_ai_model_option")(*args, **kwargs)


def is_video_copywriting_auto_fast_model(*args, **kwargs):
    return _dep("is_video_copywriting_auto_fast_model")(*args, **kwargs)


def is_video_copywriting_vision_model(*args, **kwargs):
    return _dep("is_video_copywriting_vision_model")(*args, **kwargs)


def normalize_ai_api_settings(*args, **kwargs):
    return _dep("normalize_ai_api_settings")(*args, **kwargs)


def normalize_ai_base_url(*args, **kwargs):
    return _dep("normalize_ai_base_url")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


def split_internal_model_options(*args, **kwargs):
    return _dep("split_internal_model_options")(*args, **kwargs)


class AISettingsDialogProviderStateMixin(
    AISettingsDialogProviderSelectionMixin,
    AISettingsDialogSavedStateMixin,
    AISettingsDialogModelOptionsMixin,
):
    pass
