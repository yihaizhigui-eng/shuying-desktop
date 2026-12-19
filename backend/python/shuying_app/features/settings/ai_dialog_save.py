# -*- coding: utf-8 -*-
"""AI settings validation and persistence helpers."""

from __future__ import annotations

import threading
import tkinter as tk
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from tkinter import messagebox

from shuying_app.services.account_ai_settings import (
    AccountAISettingsSyncError,
    load_account_ai_settings,
    save_account_ai_settings,
)
from shuying_app.services.ai_settings import remove_global_output_token_limit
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


def configure_ai_dialog_save_dependencies(**deps):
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


class AISettingsDialogSaveMixin:
    def get_account_ai_settings_status_text(self, provider_label=None):
        prefix = f"当前平台：{provider_label}。" if provider_label else ""
        context = self.get_account_ai_settings_sync_context()
        if context:
            account = context.get("account") or "当前账号"
            return f"{prefix}令牌会同步到 {account}，本机配置作为兜底。"
        return f"{prefix}登录账号后令牌会跟账号绑定；当前先保存在本机。"

    def get_account_ai_settings_sync_context(self):
        loader = _deps.get("load_license_status")
        status = {}
        if callable(loader):
            try:
                status = loader()
            except Exception:
                status = {}
        if not status:
            current_status = getattr(self, "license_status", {})
            status = current_status if isinstance(current_status, dict) else {}
        account = str(status.get("account") or "").strip()
        auth_token = str(status.get("access_token") or "").strip()
        call_server = _deps.get("call_auth_server")
        if not account or not auth_token or not callable(call_server):
            return None
        return {"account": account, "auth_token": auth_token, "call_server": call_server}

    def provider_has_usable_ai_token(self, settings, provider_key=None):
        settings = normalize_ai_api_settings(settings)
        provider_key = provider_key or settings.get("active_provider", "shuying_official")
        provider = settings.get("providers", {}).get(provider_key, {})
        token = str(provider.get("api_key") or "").strip()
        if not token:
            return False
        return "*" not in token and "..." not in token

    def merge_account_ai_settings(self, local_settings, account_settings):
        local = normalize_ai_api_settings(local_settings)
        remote = normalize_ai_api_settings(account_settings)
        local_providers = local.setdefault("providers", {})
        for provider_key, remote_provider in remote.get("providers", {}).items():
            if not isinstance(remote_provider, dict):
                continue
            provider = dict(local_providers.get(provider_key, {}))
            provider.update(remote_provider)
            token = str(provider.get("api_key") or "").strip()
            if "*" in token or "..." in token:
                provider["api_key"] = local_providers.get(provider_key, {}).get("api_key", "")
            local_providers[provider_key] = provider
        if remote.get("active_provider") in local_providers:
            local["active_provider"] = remote.get("active_provider")
        if isinstance(remote.get("request"), dict):
            local.setdefault("request", {}).update(remote.get("request"))
        return normalize_ai_api_settings(local)

    def sync_account_ai_settings_into_dialog_async(self, active_provider_key):
        context = self.get_account_ai_settings_sync_context()
        if not context:
            return
        self.ai_account_settings_sync_generation = getattr(self, "ai_account_settings_sync_generation", 0) + 1
        generation = self.ai_account_settings_sync_generation
        initial_provider = active_provider_key
        initial_token = self.ai_key_var.get().strip() if hasattr(self, "ai_key_var") else ""
        initial_base_url = self.ai_base_url_var.get().strip() if hasattr(self, "ai_base_url_var") else ""
        self.set_ai_settings_status("正在读取账号里保存的 AI 令牌...", "#ffd863")

        def worker():
            error = None
            settings = None
            try:
                loaded = load_account_ai_settings(
                    context["call_server"],
                    context["auth_token"],
                    normalize_settings=normalize_ai_api_settings,
                )
                settings = loaded.get("settings")
            except AccountAISettingsSyncError as caught:
                error = str(caught)
            except Exception as caught:
                error = str(caught)
            try:
                self.after(
                    0,
                    lambda: self.finish_account_ai_settings_load(
                        generation,
                        initial_provider,
                        initial_token,
                        initial_base_url,
                        settings,
                        error,
                    ),
                )
            except (RuntimeError, tk.TclError):
                pass

        threading.Thread(target=worker, daemon=True).start()

    def finish_account_ai_settings_load(self, generation, initial_provider, initial_token, initial_base_url, settings, error=None):
        if generation != getattr(self, "ai_account_settings_sync_generation", 0):
            return
        if not hasattr(self, "ai_key_var"):
            return
        current_provider = self.get_selected_ai_provider_key()
        if current_provider != initial_provider:
            return
        if self.ai_key_var.get().strip() != initial_token:
            return
        if hasattr(self, "ai_base_url_var") and self.ai_base_url_var.get().strip() != initial_base_url:
            return
        label = self.get_active_ai_provider_label()
        if error or not isinstance(settings, dict):
            self.set_ai_settings_status(self.get_account_ai_settings_status_text(label), "#748399")
            return

        merged = self.merge_account_ai_settings(self.ai_api_settings, settings)
        self.ai_api_settings = merged
        try:
            self.ai_api.save(merged)
            self.ai_api_settings = self.ai_api.settings
        except OSError:
            pass

        provider = self.ai_api_settings.get("providers", {}).get(current_provider, {})
        synced_provider = self.ai_api_settings.get("active_provider", current_provider)
        if synced_provider in AI_PROVIDER_PRESETS:
            current_provider = synced_provider
            if hasattr(self, "ai_provider_var"):
                self.ai_provider_var.set(synced_provider)
            self.ai_last_provider_key = synced_provider
            self.refresh_ai_url_field_visibility()
            provider = self.ai_api_settings.get("providers", {}).get(current_provider, {})
            label = self.get_active_ai_provider_label()
        self.ai_key_var.set(provider.get("api_key", ""))
        if hasattr(self, "ai_base_url_var"):
            self.ai_base_url_var.set(provider.get("base_url", ""))
        self.refresh_dialogue_model_dropdown()
        if self.provider_has_usable_ai_token(self.ai_api_settings, current_provider):
            self.set_ai_settings_status(f"{label} 令牌已从账号同步。", "#66f2a6")
        else:
            self.set_ai_settings_status(self.get_account_ai_settings_status_text(label), "#748399")

    def start_account_ai_settings_save_sync(self, settings, provider_label=None, announce=True):
        context = self.get_account_ai_settings_sync_context()
        if not context:
            if announce:
                label = provider_label or self.get_active_ai_provider_label()
                self.set_ai_settings_status(f"{label} 令牌已保存在本机；登录账号后会同步到账号。", "#66f2a6")
            return False
        self.ai_account_settings_sync_generation = getattr(self, "ai_account_settings_sync_generation", 0) + 1
        generation = self.ai_account_settings_sync_generation
        if announce:
            self.set_ai_settings_status("令牌已保存在本机，正在同步到账号...", "#ffd863")

        def worker():
            error = None
            try:
                save_account_ai_settings(
                    context["call_server"],
                    context["auth_token"],
                    settings,
                    account=context.get("account", ""),
                )
            except AccountAISettingsSyncError as caught:
                error = str(caught)
            except Exception as caught:
                error = str(caught)
            try:
                self.after(0, lambda: self.finish_account_ai_settings_save(generation, provider_label, error, announce))
            except (RuntimeError, tk.TclError):
                pass

        threading.Thread(target=worker, daemon=True).start()
        return True

    def finish_account_ai_settings_save(self, generation, provider_label=None, error=None, announce=True):
        if generation != getattr(self, "ai_account_settings_sync_generation", 0):
            return
        if not announce and error:
            return
        label = provider_label or self.get_active_ai_provider_label()
        if error:
            self.set_ai_settings_status(f"{label} 令牌已保存在本机；账号同步暂未完成：{redact_ai_secret(error)[:90]}", "#ffd863")
            return
        self.set_ai_settings_status(f"{label} 令牌已保存，并已同步到账号。", "#66f2a6")

    def build_simple_ai_settings(self, token, base_url=None, model=None, provider_key=None):
        settings = normalize_ai_api_settings(self.ai_api_settings)
        provider_key = provider_key or self.get_selected_ai_provider_key()
        if provider_key not in AI_PROVIDER_PRESETS:
            provider_key = "shuying_official"
        settings["active_provider"] = provider_key
        providers = settings.setdefault("providers", {})
        preset = AI_PROVIDER_PRESETS[provider_key]
        provider = dict(preset)
        provider.update(providers.get(provider_key, {}))
        provider["label"] = preset["label"]
        provider["name"] = provider.get("name") or preset["name"]
        provider["api_type"] = preset["api_type"]
        if self.is_aggregate_provider_key(provider_key):
            provider["base_url"] = self.resolve_ai_provider_base_url(provider_key, base_url)
            model = self.get_saved_ai_model(provider_key, fallback=False) if model is None else str(model or "").strip()
            if not model:
                model = preset.get("model", "")
            provider["model"] = "" if is_model_placeholder(model) else model
        else:
            provider["base_url"] = normalize_ai_base_url(preset.get("base_url", ""))
            existing_model = self.get_saved_ai_model(provider_key, fallback=False)
            preset_model = str(model or existing_model or preset.get("model", "") or "").strip()
            provider["model"] = "" if is_model_placeholder(preset_model) else preset_model
        model_options = [item for item in split_internal_model_options(provider.get("model_options", [])) if is_real_ai_model_option(item)]
        if is_real_ai_model_option(provider["model"]) and provider["model"] not in model_options:
            model_options.insert(0, provider["model"])
        provider["model_options"] = model_options or [item for item in split_internal_model_options(preset.get("model_options", [])) if is_real_ai_model_option(item)]
        provider["chat_path"] = preset.get("chat_path") or DEFAULT_AGGREGATOR_CHAT_PATH
        provider["responses_path"] = preset.get("responses_path") or DEFAULT_AGGREGATOR_RESPONSES_PATH
        provider["models_path"] = preset.get("models_path") or DEFAULT_AGGREGATOR_MODELS_PATH
        provider["hide_model_from_ui"] = bool(preset.get("hide_model_from_ui"))
        provider["category"] = preset.get("category", "")
        provider["doc_url"] = preset.get("doc_url", "")
        provider["payload_overrides"] = preset.get("payload_overrides", {})
        provider["api_key"] = token.strip()
        providers[provider_key] = provider

        request = remove_global_output_token_limit(settings.setdefault("request", {}))
        # Do not recreate the retired global 60-second cap when settings are
        # saved.  Task callers calculate their own adaptive request budget.
        request.setdefault("timeout", None)
        request["temperature"] = request.get("temperature") if request.get("temperature") is not None else 0.7
        settings["request"] = request
        return settings

    def set_ai_settings_status(self, text, color=None):
        if hasattr(self, "ai_settings_status") and self.ai_settings_status.winfo_exists():
            self.ai_settings_status.configure(text=text, fg=color or "#748399")

    def toggle_ai_key_visibility(self):
        if hasattr(self, "ai_api_key_entry") and self.ai_api_key_entry.winfo_exists():
            self.ai_api_key_entry.configure(show="" if self.ai_show_key_var.get() else "*")

    def validate_ai_api_form(self):
        token = self.ai_key_var.get().strip() if hasattr(self, "ai_key_var") else ""
        if not token:
            return False, "请先填写令牌。"
        provider_key = self.get_selected_ai_provider_key()
        if provider_key not in AI_PROVIDER_PRESETS:
            return False, "请先选择 API 平台。"
        if self.is_aggregate_provider_key(provider_key):
            base_url = self.ai_base_url_var.get().strip() if hasattr(self, "ai_base_url_var") else ""
            if not base_url:
                return False, "聚合平台必须填写 URL，例如：https://example.invalid/v1"
            parsed = urllib.parse.urlparse(base_url)
            if not parsed.scheme or not parsed.netloc:
                return False, "请填写有效的聚合 URL，例如：https://example.invalid/v1"
        return True, ""

    def has_ai_connection_config(self, settings):
        provider = settings.get("providers", {}).get(settings.get("active_provider", "shuying_official"), {})
        return provider.get("api_type") == "litellm" or bool(provider.get("base_url"))

    def save_ai_api_settings_from_dialog(self, close_after=False):
        ok, message = self.validate_ai_api_form()
        if not ok:
            messagebox.showinfo("提示", message)
            return
        token = self.ai_key_var.get().strip()
        provider_key = self.get_selected_ai_provider_key()
        base_url = self.ai_base_url_var.get().strip() if self.is_aggregate_provider_key(provider_key) and hasattr(self, "ai_base_url_var") else None
        self.ai_api_settings = self.build_simple_ai_settings(token, base_url=base_url, provider_key=provider_key)
        try:
            self.ai_api.save(self.ai_api_settings)
        except OSError as error:
            messagebox.showerror("保存失败", f"AI 接口设置无法保存：\n{error}")
            return

        self.ai_api_settings = self.ai_api.settings
        self.refresh_dialogue_model_dropdown()
        label = self.get_active_ai_provider_label()
        self.start_account_ai_settings_save_sync(dict(self.ai_api_settings), provider_label=label, announce=True)
        self.identify_ai_models()
        if close_after and self.settings_dialog and self.settings_dialog.winfo_exists():
            self.settings_dialog.destroy()
            self.settings_dialog = None
