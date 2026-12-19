# -*- coding: utf-8 -*-
"""AI settings dropdown refresh helpers."""

from __future__ import annotations

from shuying_app.features.settings import ai_dialog_model_config as config


class AISettingsDialogModelDropdownMixin:
    def install_dialogue_model_sync_trace(self):
        if getattr(self, "_dialogue_model_sync_trace_id", ""):
            return
        if not hasattr(self, "dialogue_model_var"):
            return
        self._dialogue_model_syncing = False
        self._dialogue_model_sync_trace_id = self.dialogue_model_var.trace_add(
            "write",
            self.on_dialogue_model_selection_changed,
        )

    def install_video_copywriting_model_sync_trace(self):
        if getattr(self, "_video_copywriting_model_sync_trace_id", ""):
            return
        if not hasattr(self, "video_copywriting_model_var"):
            return
        self._video_copywriting_model_syncing = False
        self._video_copywriting_model_sync_trace_id = self.video_copywriting_model_var.trace_add(
            "write",
            self.on_video_copywriting_model_selection_changed,
        )

    def set_model_var_without_sync(self, variable, value, sync_attr):
        previous = getattr(self, sync_attr, False)
        setattr(self, sync_attr, True)
        try:
            variable.set(value)
        finally:
            setattr(self, sync_attr, previous)

    def on_dialogue_model_selection_changed(self, *_):
        if getattr(self, "_dialogue_model_syncing", False):
            return
        selected_model = self.dialogue_model_var.get().strip()
        if not selected_model or not hasattr(self, "ai_api"):
            return
        self._dialogue_model_syncing = True
        try:
            self.save_dialogue_model_selection(selected_model, source="user")
            self.refresh_dialogue_model_dropdown()
        except Exception as error:
            if hasattr(self, "append_backend_log"):
                self.append_backend_log(f"模型选择保存失败：{config.redact_ai_secret(str(error))[:120]}", level="ERROR")
        finally:
            self._dialogue_model_syncing = False

    def on_video_copywriting_model_selection_changed(self, *_):
        if getattr(self, "_video_copywriting_model_syncing", False):
            return
        selected_model = self.video_copywriting_model_var.get().strip()
        if not selected_model or not hasattr(self, "ai_api"):
            return
        if (
            config.is_model_placeholder(selected_model)
            or (
                not config.is_video_copywriting_auto_fast_model(selected_model)
                and not config.is_video_copywriting_vision_model(selected_model)
            )
        ):
            return
        self._video_copywriting_model_syncing = True
        try:
            self.save_video_copywriting_model_selection(selected_model, source="user")
            self.refresh_dialogue_model_dropdown()
        except Exception as error:
            if hasattr(self, "append_backend_log"):
                self.append_backend_log(f"视频识别模型选择保存失败：{config.redact_ai_secret(str(error))[:120]}", level="ERROR")
        finally:
            self._video_copywriting_model_syncing = False

    def save_dialogue_model_selection(self, selected_model=None, source="user"):
        selected_model = str(selected_model or self.dialogue_model_var.get() or "").strip()
        if not config.is_model_placeholder(selected_model) and not config.is_real_ai_model_option(selected_model):
            return
        raw_settings = self.ai_api.load()
        settings = self.get_ai_model_selection_settings(raw_settings)
        active_key = settings.get("active_provider", "shuying_official")
        providers = settings.setdefault("providers", {})
        provider = providers.get(active_key)
        if not isinstance(provider, dict):
            return
        saved_model = "" if config.is_model_placeholder(selected_model) else selected_model
        options = config.split_internal_model_options(provider.get("model_options", []))
        options_changed = False
        if saved_model and saved_model not in options:
            options.insert(0, saved_model)
            provider["model_options"] = options
            options_changed = True
        source = str(source or "user")
        source_changed = provider.get("model_source") != source and not config.is_model_placeholder(selected_model)
        if provider.get("model", "") == saved_model and not options_changed and not source_changed:
            self.ai_api_settings = settings
            return
        provider["model"] = saved_model
        if saved_model:
            provider["model_source"] = source
        self.ai_api.save(settings)
        self.ai_api_settings = self.ai_api.settings

    def save_video_copywriting_model_selection(self, selected_model=None, source="user"):
        selected_model = str(selected_model or self.video_copywriting_model_var.get() or "").strip()
        is_auto_model = self.is_video_copywriting_auto_selection(selected_model)
        if (
            not is_auto_model
            and (
                config.is_model_placeholder(selected_model)
                or not config.is_video_copywriting_vision_model(selected_model)
            )
        ):
            return
        raw_settings = self.ai_api.load()
        settings = self.get_ai_model_selection_settings(raw_settings)
        active_key = settings.get("active_provider", "shuying_official")
        providers = settings.setdefault("providers", {})
        provider = providers.get(active_key)
        if not isinstance(provider, dict):
            return
        saved_model = selected_model
        options_changed = False
        if not is_auto_model:
            options = config.split_internal_model_options(provider.get("vision_model_options", []))
            if saved_model and saved_model not in options:
                options.insert(0, saved_model)
                provider["vision_model_options"] = options
                options_changed = True
        source = str(source or "user")
        source_changed = provider.get("vision_model_source") != source
        if provider.get("vision_model", "") == saved_model and not options_changed and not source_changed:
            self.ai_api_settings = settings
            return
        provider["vision_model"] = saved_model
        provider["vision_model_source"] = source
        self.ai_api.save(settings)
        self.ai_api_settings = self.ai_api.settings

    def refresh_dialogue_model_dropdown(self):
        options = self.get_dialogue_model_options()
        chat_options = self.get_video_copywriting_chat_model_options()
        video_options = self.get_video_copywriting_model_options()
        if hasattr(self, "subtitle_model_menu") and self.subtitle_model_menu.winfo_exists():
            self.subtitle_model_menu.set_options(options, keep_value=True)
        if hasattr(self, "dialogue_model_menu") and self.dialogue_model_menu.winfo_exists():
            self.dialogue_model_menu.set_options(options, keep_value=True)
        if hasattr(self, "video_copywriting_chat_model_menu") and self.video_copywriting_chat_model_menu.winfo_exists():
            self.video_copywriting_chat_model_menu.set_options(chat_options, keep_value=True)
        if hasattr(self, "video_copywriting_model_menu") and self.video_copywriting_model_menu.winfo_exists():
            self.video_copywriting_model_menu.set_options(video_options, keep_value=True)
        if hasattr(self, "wash_model_menu") and self.wash_model_menu.winfo_exists():
            self.wash_model_menu.set_options(options, keep_value=True)
        if hasattr(self, "selected_model_menu") and self.selected_model_menu.winfo_exists():
            self.selected_model_menu.set_options(options, keep_value=True)
        current = self.dialogue_model_var.get()
        if (config.is_model_placeholder(current) or current not in options) and options:
            self.set_model_var_without_sync(
                self.dialogue_model_var,
                self.get_default_dialogue_model_choice(options),
                "_dialogue_model_syncing",
            )
        current = self.video_copywriting_chat_model_var.get()
        if current not in chat_options:
            self.video_copywriting_chat_model_var.set(config.VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER)
        current = self.video_copywriting_model_var.get()
        if current not in video_options and video_options:
            self.set_model_var_without_sync(
                self.video_copywriting_model_var,
                self.get_video_copywriting_default_selected_model(video_options),
                "_video_copywriting_model_syncing",
            )
