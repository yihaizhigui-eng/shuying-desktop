# -*- coding: utf-8 -*-
"""AI settings provider selection and URL visibility helpers."""

from __future__ import annotations

import webbrowser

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


def configure_ai_dialog_provider_selection_dependencies(**deps):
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

class AISettingsDialogProviderSelectionMixin:
    def get_selected_ai_provider_key(self):
        key = self.ai_provider_var.get().strip() if hasattr(self, "ai_provider_var") else ""
        return key if key in AI_PROVIDER_PRESETS else "shuying_official"

    def on_ai_provider_selected(self):
        key = self.get_selected_ai_provider_key()
        previous_key = getattr(self, "ai_last_provider_key", "")
        if previous_key and previous_key != key and hasattr(self, "ai_key_var"):
            settings = normalize_ai_api_settings(self.ai_api_settings)
            providers = settings.setdefault("providers", {})
            if previous_key in providers:
                providers[previous_key]["api_key"] = self.ai_key_var.get().strip()
                if self.is_aggregate_provider_key(previous_key) and hasattr(self, "ai_base_url_var"):
                    providers[previous_key]["base_url"] = normalize_ai_base_url(self.ai_base_url_var.get())
            self.ai_api_settings = settings
        if hasattr(self, "ai_key_var"):
            settings = normalize_ai_api_settings(self.ai_api_settings)
            provider = settings.get("providers", {}).get(key, {})
            self.ai_key_var.set(provider.get("api_key", ""))
            if hasattr(self, "ai_base_url_var"):
                self.ai_base_url_var.set(provider.get("base_url", ""))
        self.ai_last_provider_key = key
        self.refresh_ai_url_field_visibility()
        label = AI_PROVIDER_PRESETS.get(key, AI_PROVIDER_PRESETS["shuying_official"]).get("label", "述影 API")
        self.set_ai_settings_status(self.get_account_ai_settings_status_text(label))

    def resolve_ai_provider_base_url(self, provider_key, base_url=None):
        if provider_key not in AI_PROVIDER_PRESETS:
            provider_key = "shuying_official"
        preset = AI_PROVIDER_PRESETS.get(provider_key, AI_PROVIDER_PRESETS["shuying_official"])
        candidate = str(base_url or "").strip()
        if base_url is None and not candidate:
            candidate = self.get_saved_ai_base_url(provider_key, fallback=False)
        if not candidate:
            candidate = preset.get("base_url", "")
        return normalize_ai_base_url(candidate)

    def refresh_ai_url_field_visibility(self):
        if not all(hasattr(self, name) for name in ("ai_url_label", "ai_url_row")):
            return
        if self.is_aggregate_provider_key(self.get_selected_ai_provider_key()):
            self.ai_url_label.grid()
            self.ai_url_row.grid()
        else:
            self.ai_url_label.grid_remove()
            self.ai_url_row.grid_remove()

    def open_shuying_api_website(self):
        provider = AI_PROVIDER_PRESETS.get("shuying_official", {})
        target_url = str(provider.get("doc_url", "") or provider.get("base_url", "")).strip()
        if target_url:
            webbrowser.open_new_tab(target_url)
            return
        self.set_ai_settings_status("述影 API 官网地址暂不可用。", "#ffd863")
