# -*- coding: utf-8 -*-
"""AI API settings defaults and normalization."""

from __future__ import annotations

import os
from urllib.parse import urlparse

AGGREGATE_PROVIDER_KEYS = {"aggregator", "domestic_aggregator"}
VERIFIED_MODEL_SOURCES = {"discovered", "manual", "selected", "tested", "verified"}

PROVIDER_PRESET_FIELDS = (
    "label",
    "name",
    "api_type",
    "chat_path",
    "responses_path",
    "models_path",
    "family_adapters",
    "family_protocols",
    "model_family_overrides",
    "model_protocol_overrides",
    "customer_bucket_video_protocols",
    "local_video_bucket_protocols",
    "strict_protocol_routing",
    "models_protocol",
    "responses_protocol",
    "claude_native_messages",
    "claude_native_messages_models",
    "claude_compatible_structured_outputs",
    "claude_compatible_model_managed_reasoning",
    "claude_native_base_url",
    "claude_native_model_info",
    "claude_native_thinking_profile",
    "claude_native_adaptive_effort",
    "gemini_native_generate_content",
    "gemini_native_base_url",
    "gemini_native_file_upload",
    "gemini_native_file_upload_base_url",
    "gemini_file_transport",
    "gemini_inline_request_max_bytes",
    "hide_model_from_ui",
    "category",
    "doc_url",
    "payload_overrides",
    # Exact provider/protocol/model declarations used by the AI-chat reasoning
    # picker.  Keeping this preset-owned for built-in providers prevents stale
    # local settings from replacing the audited matrix; custom providers can
    # still supply their own declaration through their preset/plugin entry.
    "reasoning_model_capabilities",
    "allow_base_url_override",
    "requires_custom_base_url",
    "requires_api_key",
    "supports_billing",
)


def public_provider_settings(provider):
    provider = dict(provider)
    provider.pop("candidate_model_options", None)
    return provider


def remove_global_output_token_limit(request):
    """Drop the retired app-wide output limit from persisted settings.

    A single ``request.max_tokens`` value cannot describe a short connection
    check, a structured review, and a user-selected long-form script at the
    same time.  It used to be populated by the application (first as 2,000,
    then by one bridge path as 4,000), rather than being a per-request user
    choice.  Output budgets now belong to the concrete call: feature callers
    may still pass ``max_tokens`` explicitly and length contracts derive a
    budget from their current target.

    Keep unrelated request settings intact so this is a narrow, idempotent
    migration for old local/account settings.
    """

    normalized = dict(request) if isinstance(request, dict) else {}
    normalized.pop("max_tokens", None)
    return normalized


def default_ai_api_settings(provider_presets):
    return {
        "active_provider": "custom_openai_compatible",
        "providers": {key: public_provider_settings(value) for key, value in provider_presets.items()},
        "request": {
            # A request-specific task profile supplies the adaptive wait.  A
            # global value here would become a hidden cap for callers that do
            # not go through that profile path.
            "timeout": None,
            "temperature": 0.7,
        },
    }


def normalize_ai_base_url(base_url):
    return str(base_url or "").strip().rstrip("/")


def validate_service_url(value):
    """仅允许 HTTPS 服务或回环开发服务，禁止把令牌放在地址中。"""
    value = str(value or "").strip().rstrip("/")
    if not value:
        return ""
    parsed = urlparse(value)
    local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if (not parsed.hostname or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment or parsed.params or "\\" in value
            or any(char.isspace() or ord(char) < 32 for char in value)
            or not (parsed.scheme == "https" or (parsed.scheme == "http" and local))):
        raise ValueError("请使用 HTTPS 服务或本机回环地址，不要在地址中填写令牌、查询参数或账号。")
    if parsed.port == 0:
        raise ValueError("端口号无效。")
    return value
def normalize_ai_api_settings(
    raw,
    provider_presets,
    dialogue_model_options,
    split_options,
    is_real_option,
    is_placeholder,
    internal_aggregator_base_url="",
    internal_aggregator_model="",
    internal_domestic_base_url="",
    internal_domestic_model="",
):
    settings = default_ai_api_settings(provider_presets)
    if not isinstance(raw, dict):
        return settings

    active_provider = raw.get("active_provider")
    if isinstance(active_provider, str) and active_provider:
        settings["active_provider"] = active_provider

    raw_providers = raw.get("providers", {})
    if isinstance(raw_providers, dict):
        for key, provider in raw_providers.items():
            if not isinstance(provider, dict):
                continue
            preset = provider_presets.get(key)
            if not preset:
                continue
            base = dict(settings["providers"].get(key, preset))
            base.update(provider)
            if preset:
                for field in PROVIDER_PRESET_FIELDS:
                    base[field] = preset.get(field, base.get(field, ""))
                base.pop("candidate_model_options", None)
                if preset.get("requires_custom_base_url") or preset.get("allow_base_url_override"):
                    base["base_url"] = validate_service_url(base.get("base_url", ""))
                else:
                    base["base_url"] = normalize_ai_base_url(preset.get("base_url", ""))
                if key not in AGGREGATE_PROVIDER_KEYS:
                    model = str(base.get("model", "") or "").strip()
                    base["model"] = "" if is_placeholder(model) else model
                    base["api_type"] = str(preset.get("api_type") or "").strip()
                model_source = str(base.get("model_source", "") or "").strip().lower()
                has_verified_models = bool(base.get("models_verified") or model_source in VERIFIED_MODEL_SOURCES)
                if not is_real_option(base.get("model", "")):
                    base["model"] = ""
                model_options = [item for item in split_options(base.get("model_options", [])) if is_real_option(item)]
                if is_real_option(base["model"]) and base["model"] not in model_options:
                    model_options.insert(0, base["model"])
                available_model_options = [
                    item
                    for item in split_options(base.get("available_model_options", []))
                    if is_real_option(item)
                ]
                preset_options = [item for item in split_options(preset.get("model_options", [])) if is_real_option(item)]
                if not has_verified_models:
                    base["model"] = ""
                    model_options = []
                base["model_options"] = model_options or preset_options
                if available_model_options:
                    base["available_model_options"] = available_model_options
                elif "available_model_options" in base:
                    base["available_model_options"] = []
            settings["providers"][key] = base

    raw_request = raw.get("request", {})
    if isinstance(raw_request, dict):
        settings["request"].update(remove_global_output_token_limit(raw_request))

    for provider in settings.get("providers", {}).values():
        if isinstance(provider, dict):
            provider.pop("candidate_model_options", None)

    if settings["active_provider"] not in settings["providers"]:
        settings["active_provider"] = "custom_openai_compatible"
    return settings
