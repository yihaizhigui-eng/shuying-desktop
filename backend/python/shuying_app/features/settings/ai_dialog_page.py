# -*- coding: utf-8 -*-
"""AI settings dialog page construction facade."""

from __future__ import annotations

import tkinter as tk

from shuying_app.features.settings import ai_dialog_page_config as _config
from shuying_app.features.settings.ai_dialog_page_config import (
    AggregateAIAPI,
    choose_fastest_video_copywriting_vision_model,
    configure_ai_dialog_page_dependencies,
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
from shuying_app.features.settings.ai_dialog_page_sections import AISettingsDialogPageSectionsMixin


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
        "VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER",
        "VIDEO_COPYWRITING_VISION_MODEL_PLACEHOLDER",
    }:
        return getattr(_config, name)
    raise AttributeError(name)


class AISettingsDialogPageMixin(AISettingsDialogPageSectionsMixin):
    def open_settings_dialog(self):
        if self.settings_dialog and self.settings_dialog.winfo_exists():
            self.settings_dialog.lift()
            self.settings_dialog.focus_force()
            return

        self.ai_api_settings = self.ai_api.load()

        dialog = tk.Toplevel(self)
        dialog.title("设置")
        dialog.configure(bg="#101827")
        dialog.transient(self)
        dialog.grab_set()
        dialog.resizable(False, False)
        self.center_dialog(dialog, 660, 620)
        self.settings_dialog = dialog
        dialog.columnconfigure(0, weight=1)
        dialog.rowconfigure(2, weight=1)

        def close_dialog():
            self.settings_dialog = None
            dialog.destroy()

        self.install_window_manager_app_close(dialog, close_dialog)
        self._build_ai_settings_dialog_header(dialog, close_dialog)
        body_inner = self._build_ai_settings_body(dialog)
        active_provider_key = self._initialize_ai_settings_dialog_vars()
        self._build_ai_settings_token_card(body_inner)
        self._build_ai_settings_providers_card(body_inner)
        self._build_ai_settings_bucket_proxy_card(body_inner)
        self.refresh_ai_url_field_visibility()
        self.set_ai_settings_status(
            self.get_account_ai_settings_status_text(_config.AI_PROVIDER_PRESETS[active_provider_key]["label"])
        )
        self.sync_account_ai_settings_into_dialog_async(active_provider_key)


__all__ = [
    "AISettingsDialogPageMixin",
    "configure_ai_dialog_page_dependencies",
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
