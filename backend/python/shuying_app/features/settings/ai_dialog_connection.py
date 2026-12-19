# -*- coding: utf-8 -*-
"""AI provider connection tests and chat call bridge."""

from __future__ import annotations

import threading
import tkinter as tk
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from tkinter import messagebox

from shuying_app.services.ai_model_availability import (
    build_model_text_probe_options,
    first_ai_model_not_marked_unavailable,
    record_ai_model_availability,
)
from shuying_app.services.ai_models import is_claude_model, resolve_ai_model_catalog_protocol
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


def configure_ai_dialog_connection_dependencies(**deps):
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


class AISettingsDialogConnectionMixin:
    def test_ai_api_token(self):
        ok, message = self.validate_ai_api_form()
        if not ok:
            messagebox.showinfo("提示", message)
            return
        token = self.ai_key_var.get().strip()
        if getattr(self, "ai_token_testing", False):
            return

        self.ai_token_testing = True
        provider_key = self.get_selected_ai_provider_key()
        base_url = self.ai_base_url_var.get().strip() if self.is_aggregate_provider_key(provider_key) and hasattr(self, "ai_base_url_var") else None
        test_settings = self.build_simple_ai_settings(token, base_url=base_url, provider_key=provider_key)
        if not self.has_ai_connection_config(test_settings):
            self.ai_token_testing = False
            self.set_ai_settings_status("当前平台还没有可用的官方接口配置，暂时无法验证令牌。", self.colors["red"])
            return
        provider_key = test_settings.get("active_provider", "shuying_official")
        provider_label = test_settings.get("providers", {}).get(provider_key, {}).get("label", "当前平台")
        self.set_ai_settings_status(f"正在测试 {provider_label} 令牌：仅用文案生成文本模型发一条极短消息...", "#ffd863")

        def finish(success, message="", consumed=False, vision_available=True, settings=None):
            self.ai_token_testing = False
            if success and settings:
                try:
                    self.ai_api.save(settings)
                    self.ai_api_settings = self.ai_api.settings
                    self.refresh_dialogue_model_dropdown()
                    if hasattr(self, "start_account_ai_settings_save_sync"):
                        self.start_account_ai_settings_save_sync(dict(self.ai_api_settings), provider_label=provider_label, announce=False)
                except OSError as error:
                    self.set_ai_settings_status(f"令牌可用，但保存模型配置失败：{error}", self.colors["red"])
                    return
            if success:
                if not vision_available:
                    suffix = "文案生成文本模型短测已实际消耗一次接口调用。" if consumed else "已通过官方接口验证，未发起文本生成调用。"
                    self.set_ai_settings_status(f"令牌可用，{suffix} 未识别到视频识别视觉模型；本次没有调用视觉模型，视频识别暂不可用。", "#ffd863")
                elif consumed:
                    self.set_ai_settings_status("令牌可用，文案生成文本模型短测已实际消耗一次接口调用；视觉模型只完成列表识别，未跑视频识别。", "#66f2a6")
                else:
                    self.set_ai_settings_status("令牌可用，已通过官方接口验证；未发起文本生成或视频识别调用。", "#66f2a6")
            else:
                self.set_ai_settings_status(f"令牌测试失败：{redact_ai_secret(message)[:160]}", self.colors["red"])

        def worker():
            api = AggregateAIAPI(AI_SETTINGS_PATH)
            api.settings = test_settings
            provider_key = test_settings.get("active_provider", "shuying_official")
            provider = test_settings.get("providers", {}).get(provider_key, {})
            messages = [
                {"role": "system", "content": "只回复 OK。"},
                {"role": "user", "content": "测试令牌。"},
            ]
            try:
                text = ""
                consumed = False
                model_ids = []
                vision_model_ids = []
                if resolve_ai_model_catalog_protocol(provider):
                    try:
                        models_response = api.models()
                    except Exception:
                        models_response = None
                    if models_response is not None:
                        model_ids = [item for item in extract_model_ids_from_response(models_response) if is_real_ai_model_option(item)]
                        vision_model_ids = [item for item in extract_vision_model_ids_from_response(models_response) if is_video_copywriting_vision_model(item)]
                        if model_ids:
                            vision_model_ids = [item for item in vision_model_ids if item in model_ids] or filter_video_copywriting_vision_models(model_ids)
                else:
                    model_ids = [item for item in split_internal_model_options(provider.get("model_options", [])) if is_real_ai_model_option(item)]
                    vision_model_ids = filter_video_copywriting_vision_models(model_ids)
                if not model_ids:
                    model_ids = [item for item in split_internal_model_options(provider.get("model_options", [])) if is_real_ai_model_option(item)]
                if not vision_model_ids:
                    vision_model_ids = filter_video_copywriting_vision_models(model_ids)

                runtime_model = ""
                if is_real_ai_model_option(provider.get("model", "")):
                    runtime_model = str(provider.get("model", "")).strip()
                if runtime_model not in model_ids and model_ids:
                    runtime_model = model_ids[0]
                if runtime_model and not vision_model_ids and is_video_copywriting_vision_model(runtime_model):
                    vision_model_ids = [runtime_model]
                if runtime_model:
                    candidate_models = [runtime_model]
                    candidate_models.extend(item for item in model_ids if item not in candidate_models)
                    last_error = None
                    for candidate_model in candidate_models[:5]:
                        try:
                            probe_options = build_model_text_probe_options(
                                candidate_model,
                                provider,
                            )
                            response = api.chat(
                                messages,
                                **probe_options,
                            )
                            text = api.extract_text(response).strip()
                            if not text:
                                raise RuntimeError("接口有响应，但没有返回内容。")
                            if is_claude_model(candidate_model, provider):
                                record_ai_model_availability(
                                    provider,
                                    candidate_model,
                                    available=True,
                                )
                            provider["model"] = first_ai_model_not_marked_unavailable(
                                provider,
                                candidate_models,
                                preferred=candidate_model,
                            )
                            provider["model_options"] = candidate_models
                            provider["available_model_options"] = model_ids
                            provider["vision_model_options"] = vision_model_ids
                            provider["models_verified"] = True
                            provider["model_source"] = "tested"
                            consumed = True
                            break
                        except Exception as error:
                            last_error = error
                            if is_claude_model(candidate_model, provider):
                                record_ai_model_availability(
                                    provider,
                                    candidate_model,
                                    available=False,
                                    error=redact_ai_secret(error),
                                )
                    if not consumed:
                        raise last_error or RuntimeError("接口有响应，但没有返回内容。")
                else:
                    raise RuntimeError("令牌可连接，但没有识别到可用于文案生成的文本模型。")
            except Exception as error:
                self.after(0, lambda message=str(error): finish(False, message))
            else:
                self.after(
                    0,
                    lambda consumed=consumed, vision_available=bool(vision_model_ids), settings=test_settings: finish(
                        True,
                        "OK",
                        consumed,
                        vision_available,
                        settings,
                    ),
                )

        threading.Thread(target=worker, daemon=True).start()

    def call_ai_chat(self, messages, **kwargs):
        self.ai_api.settings = self.ai_api.load()
        self.ai_api_settings = self.ai_api.settings
        selected_model = str(kwargs.get("model") or self.get_saved_ai_model() or DEFAULT_DIALOGUE_MODEL).strip()
        display_model = "自动" if is_model_placeholder(selected_model) else selected_model
        self.append_backend_log(f"AI 请求开始：当前模型 {display_model}")
        try:
            result = self.ai_api.chat(messages, **kwargs)
        except Exception as error:
            self.append_backend_log(f"AI 请求失败：{redact_ai_secret(str(error))[:160]}", level="ERROR")
            raise
        self.append_backend_log("AI 请求完成")
        return result
