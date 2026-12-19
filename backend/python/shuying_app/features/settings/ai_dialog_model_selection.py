# -*- coding: utf-8 -*-
"""Saved AI model option selection helpers."""

from __future__ import annotations

from shuying_app.features.settings import ai_dialog_model_config as config


class AISettingsDialogModelSelectionMixin:
    @staticmethod
    def _model_selection_active_key(raw_settings, normalized_settings):
        if isinstance(raw_settings, dict):
            active_key = str(raw_settings.get("active_provider") or "").strip()
            if active_key:
                return active_key
        if isinstance(normalized_settings, dict):
            return str(normalized_settings.get("active_provider") or "shuying_official").strip()
        return "shuying_official"

    @staticmethod
    def _merge_raw_model_fields(provider, raw_provider):
        provider = dict(provider or {})
        raw_provider = raw_provider if isinstance(raw_provider, dict) else {}
        for field in (
            "model",
            "model_options",
            "model_source",
            "models_verified",
            "vision_model",
            "vision_model_options",
            "vision_model_source",
        ):
            if not provider.get(field) and raw_provider.get(field):
                provider[field] = raw_provider[field]
        return provider

    def get_ai_model_selection_settings(self, raw_settings=None):
        raw_settings = self.ai_api_settings if raw_settings is None else raw_settings
        raw_settings = raw_settings if isinstance(raw_settings, dict) else {}
        try:
            settings = config.normalize_ai_api_settings(raw_settings)
        except Exception:
            settings = {}
        settings = settings if isinstance(settings, dict) else {}
        active_key = self._model_selection_active_key(raw_settings, settings)
        settings["active_provider"] = active_key
        providers = settings.setdefault("providers", {})
        raw_providers = raw_settings.get("providers", {}) if isinstance(raw_settings.get("providers", {}), dict) else {}
        raw_provider = raw_providers.get(active_key)
        if isinstance(raw_provider, dict):
            providers[active_key] = self._merge_raw_model_fields(providers.get(active_key), raw_provider)
        return settings

    @staticmethod
    def is_video_copywriting_auto_selection(model):
        value = str(model or "").strip()
        return bool(value) and (
            config.is_video_copywriting_auto_fast_model(value)
            or value.lower() in {"auto", "auto fast", "auto-fast", "自动", "自动选择最快视觉模型"}
        )

    def is_default_gpt_dialogue_model(self, model):
        normalized = str(model or "").strip().lower()
        return "gpt" in normalized or "chatgpt" in normalized

    def get_default_dialogue_model_choice(self, options=None, provider=None, saved_model=None):
        provider = provider or self.get_active_ai_provider_settings()
        options = [
            item
            for item in config.split_internal_model_options(options or self.get_saved_ai_model_options())
            if config.is_real_ai_model_option(item)
        ]
        saved_model = str(saved_model if saved_model is not None else self.get_saved_ai_model() or "").strip()
        if saved_model in options:
            return saved_model
        preferred = []
        for option in options:
            if self.is_default_gpt_dialogue_model(option):
                preferred.append(option)
        if preferred:
            return sorted(
                preferred,
                key=lambda option: (-self.score_ai_model_ui_recency(option), options.index(option)),
            )[0]
        if saved_model in options:
            return saved_model
        return options[0] if options else config.DIALOGUE_MODEL_PLACEHOLDER

    def get_saved_ai_model_options(self):
        settings = self.get_ai_model_selection_settings()
        providers = settings.get("providers", {})
        active_key = settings.get("active_provider", "shuying_official")
        provider = providers.get(active_key, providers.get("shuying_official", {}))
        options = [
            item
            for item in config.split_internal_model_options(provider.get("model_options", []))
            if config.is_real_ai_model_option(item)
        ]
        if provider.get("hide_model_from_ui") and not options:
            return [config.DIALOGUE_MODEL_PLACEHOLDER]
        saved_model = str(provider.get("model", "") or "").strip()
        if config.is_real_ai_model_option(saved_model) and saved_model not in options:
            options.insert(0, saved_model)
        return options

    def get_dialogue_model_options(self):
        options = self.get_saved_ai_model_options()
        if not options:
            return [config.DIALOGUE_MODEL_PLACEHOLDER]
        provider = self.get_active_ai_provider_settings()
        selected_var = getattr(self, "dialogue_model_var", None)
        selected_model = selected_var.get().strip() if hasattr(selected_var, "get") else ""
        default_model = self.get_default_dialogue_model_choice(
            options,
            provider=provider,
            saved_model=str((provider or {}).get("model", "") or "").strip(),
        )
        visible_options = self.compact_video_copywriting_ui_model_options(
            options,
            preferred=(
                selected_model,
                default_model,
                str((provider or {}).get("model", "") or "").strip(),
            ),
        )
        return [config.DIALOGUE_MODEL_PLACEHOLDER, *visible_options]

    def get_saved_ai_vision_model_options(self):
        settings = self.get_ai_model_selection_settings()
        providers = settings.get("providers", {})
        active_key = settings.get("active_provider", "shuying_official")
        provider = providers.get(active_key, providers.get("shuying_official", {}))
        available_options = self.get_saved_ai_model_options()
        explicit_options = [
            item
            for item in config.split_internal_model_options(provider.get("vision_model_options", []))
            if config.is_video_copywriting_vision_model(item)
        ]
        discovered_options = config.filter_video_copywriting_vision_models(available_options)
        options = []
        for item in [*explicit_options, *discovered_options]:
            if item not in options:
                options.append(item)
        saved_model = str(provider.get("model", "") or "").strip()
        if config.is_video_copywriting_vision_model(saved_model) and saved_model not in options:
            options.insert(0, saved_model)
        saved_vision_model = str(provider.get("vision_model", "") or "").strip()
        if config.is_video_copywriting_vision_model(saved_vision_model) and saved_vision_model not in options:
            options.insert(0, saved_vision_model)
        return options

    def get_video_copywriting_model_options(self):
        options = self.get_saved_ai_vision_model_options()
        if not options:
            return [config.VIDEO_COPYWRITING_VISION_MODEL_PLACEHOLDER]
        provider = self.get_active_ai_provider_settings()
        selected_var = getattr(self, "video_copywriting_model_var", None)
        selected_model = selected_var.get().strip() if hasattr(selected_var, "get") else ""
        saved_vision_model = self.get_video_copywriting_saved_ai_model()
        jiying_default_model = self.get_video_copywriting_jiying_default_vision_model(options)
        visible_options = self.compact_video_copywriting_ui_model_options(
            options,
            preferred=(
                selected_model,
                saved_vision_model,
                jiying_default_model,
                str((provider or {}).get("model", "") or "").strip(),
            ),
        )
        return [config.VIDEO_COPYWRITING_AUTO_FAST_MODEL, *visible_options]

    def get_video_copywriting_saved_ai_model(self):
        settings = self.get_ai_model_selection_settings()
        providers = settings.get("providers", {})
        active_key = settings.get("active_provider", "shuying_official")
        provider = providers.get(active_key, providers.get("shuying_official", {}))
        vision_options = self.get_saved_ai_vision_model_options()
        vision_model = str((provider or {}).get("vision_model", "") or "").strip()
        if self.is_video_copywriting_auto_selection(vision_model):
            return vision_model
        if vision_model in vision_options:
            return vision_model
        return ""

    def get_video_copywriting_jiying_default_vision_model(self, vision_options=None):
        options = config.split_internal_model_options(vision_options or self.get_saved_ai_vision_model_options())
        normalized_options = {str(option or "").strip().lower(): option for option in options}
        if isinstance(config.VIDEO_COPYWRITING_JIYING_DEFAULT_VISION_MODELS, (list, tuple, set)):
            candidates = config.VIDEO_COPYWRITING_JIYING_DEFAULT_VISION_MODELS
        else:
            candidates = config.split_internal_model_options(config.VIDEO_COPYWRITING_JIYING_DEFAULT_VISION_MODELS)
        for candidate in candidates:
            model = normalized_options.get(str(candidate or "").strip().lower())
            if model:
                return model
        return ""

    def get_video_copywriting_default_selected_model(self, video_options=None):
        options = config.split_internal_model_options(video_options or self.get_video_copywriting_model_options())
        vision_options = [item for item in options if item != config.VIDEO_COPYWRITING_AUTO_FAST_MODEL]
        saved_model = self.get_video_copywriting_saved_ai_model()
        if saved_model and config.is_video_copywriting_auto_fast_model(saved_model):
            return config.VIDEO_COPYWRITING_AUTO_FAST_MODEL
        if saved_model in vision_options:
            return saved_model
        return self.get_video_copywriting_jiying_default_vision_model(vision_options) or (
            vision_options[0] if vision_options else ""
        )

    def resolve_video_copywriting_runtime_model(self, selected_model=None, provider=None):
        from shuying_app.services.ai_model_availability import is_ai_model_marked_unavailable

        provider = provider or self.get_active_ai_provider_settings()
        vision_options = self.get_saved_ai_vision_model_options()
        available_vision_options = [
            item
            for item in vision_options
            if not is_ai_model_marked_unavailable(provider, item)
        ] or vision_options
        model = str(selected_model or "").strip()
        if config.is_video_copywriting_auto_fast_model(model):
            return config.choose_fastest_video_copywriting_vision_model(available_vision_options)
        if model in vision_options:
            return model
        saved_model = self.get_video_copywriting_saved_ai_model()
        if saved_model and config.is_video_copywriting_auto_fast_model(saved_model):
            return config.choose_fastest_video_copywriting_vision_model(available_vision_options)
        if saved_model in vision_options:
            return saved_model
        model = str((provider or {}).get("model", "") or "").strip()
        if model in available_vision_options:
            return model
        if available_vision_options:
            return self.get_video_copywriting_jiying_default_vision_model(
                available_vision_options
            ) or config.choose_fastest_video_copywriting_vision_model(available_vision_options)
        return ""

    def resolve_ai_runtime_model(self, selected_model=None, provider=None):
        model = str(selected_model or "").strip()
        if config.is_real_ai_model_option(model):
            return model
        provider = provider or self.get_active_ai_provider_settings()
        model = str(provider.get("model", "") or "").strip()
        if config.is_real_ai_model_option(model):
            return model
        for option in config.split_internal_model_options((provider or {}).get("model_options", [])):
            if config.is_real_ai_model_option(option):
                return option
        return ""
