# -*- coding: utf-8 -*-
"""AI model discovery workflow."""

from __future__ import annotations

import threading
import tkinter as tk
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from tkinter import messagebox

from shuying_app.services.ai_model_availability import (
    first_ai_model_not_marked_unavailable,
    filter_models_with_live_claude_probe,
)
from shuying_app.services.ai_models import resolve_ai_model_catalog_protocol
from shuying_app.ui.components.widgets import OcrPillButton, ProviderChoiceButton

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


def configure_ai_dialog_model_discovery_dependencies(**deps):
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


class AISettingsDialogModelDiscoveryMixin:
    def identify_ai_models(self):
        ok, message = self.validate_ai_api_form()
        if not ok:
            messagebox.showinfo("提示", message)
            return
        if getattr(self, "ai_models_identifying", False):
            return

        token = self.ai_key_var.get().strip()
        provider_key = self.get_selected_ai_provider_key()
        base_url = self.ai_base_url_var.get().strip() if self.is_aggregate_provider_key(provider_key) and hasattr(self, "ai_base_url_var") else None
        identify_settings = self.build_simple_ai_settings(token, base_url=base_url, provider_key=provider_key)
        provider = identify_settings.get("providers", {}).get(provider_key, {})
        provider_label = provider.get("label", "当前平台")
        self.ai_models_identifying = True
        self.set_ai_settings_status(f"正在识别 {provider_label} 可用模型...", "#ffd863")

        def finish(success, message="", model_ids=None, vision_model_ids=None):
            self.ai_models_identifying = False
            if not success:
                self.set_ai_settings_status(f"识别模型失败：{redact_ai_secret(message)[:160]}", self.colors["red"])
                return

            model_ids = [item for item in split_internal_model_options(model_ids or []) if is_real_ai_model_option(item)]
            vision_model_ids = [item for item in split_internal_model_options(vision_model_ids or []) if is_video_copywriting_vision_model(item)]
            if model_ids:
                vision_model_ids = [item for item in vision_model_ids if item in model_ids]
            if not vision_model_ids:
                vision_model_ids = filter_video_copywriting_vision_models(model_ids)
            if not model_ids:
                self.set_ai_settings_status("没有识别到可用于文案生成的文本模型。请确认该令牌开通了聊天/文本模型。", self.colors["red"])
                return

            active_key = identify_settings.get("active_provider", provider_key)
            active_provider = identify_settings.setdefault("providers", {}).setdefault(active_key, {})
            current_model = str(active_provider.get("model", "") or "").strip()
            active_provider["model_options"] = model_ids
            active_provider["available_model_options"] = model_ids
            active_provider["vision_model_options"] = vision_model_ids
            active_provider["models_verified"] = True
            active_provider["model_source"] = "discovered"
            if is_model_placeholder(current_model) or current_model not in model_ids:
                active_provider["model"] = first_ai_model_not_marked_unavailable(
                    active_provider,
                    model_ids,
                )
            else:
                active_provider["model"] = first_ai_model_not_marked_unavailable(
                    active_provider,
                    model_ids,
                    preferred=current_model,
                )
            settings = normalize_ai_api_settings(identify_settings)

            try:
                self.ai_api.save(settings)
            except OSError as error:
                self.set_ai_settings_status(f"模型已识别但保存失败：{error}", self.colors["red"])
                return

            self.ai_api_settings = self.ai_api.settings
            self.refresh_dialogue_model_dropdown()
            if vision_model_ids:
                self.set_ai_settings_status(
                    f"已识别 {len(model_ids)} 个文案生成文本模型，另有 {len(vision_model_ids)} 个视频识别视觉模型可用。",
                    "#66f2a6",
                )
            else:
                self.set_ai_settings_status(
                    f"已识别 {len(model_ids)} 个文案生成文本模型；未识别到视频识别视觉模型，视频识别暂不可用，其他文案功能可正常使用。",
                    "#ffd863",
                )

        def worker():
            try:
                api = AggregateAIAPI(AI_SETTINGS_PATH)
                api.settings = identify_settings
                active_provider = identify_settings.get("providers", {}).get(provider_key, {})
                if resolve_ai_model_catalog_protocol(active_provider):
                    response = api.models()
                    model_ids = extract_model_ids_from_response(response)
                    vision_model_ids = extract_vision_model_ids_from_response(response)
                else:
                    model_ids = split_internal_model_options(active_provider.get("model_options", []))
                    vision_model_ids = filter_video_copywriting_vision_models(model_ids)
                if not model_ids:
                    raise RuntimeError("接口没有返回模型列表。")
                model_ids = filter_models_with_live_claude_probe(
                    api,
                    active_provider,
                    model_ids,
                    redact_error=redact_ai_secret,
                )
                if vision_model_ids:
                    vision_model_ids = [
                        item
                        for item in vision_model_ids
                        if item in model_ids
                    ]
                if not model_ids:
                    raise RuntimeError(
                        "接口返回了模型列表，但没有任何 Claude 文案模型通过真实可用性短测。"
                    )
            except Exception as error:
                self.after(0, lambda message=str(error): finish(False, message))
            else:
                self.after(0, lambda model_ids=model_ids, vision_model_ids=vision_model_ids: finish(True, "OK", model_ids, vision_model_ids))

        threading.Thread(target=worker, daemon=True).start()
