# -*- coding: utf-8 -*-
"""AI provider presets and groups."""

from __future__ import annotations

from shuying_app.app.app_config import (
    DEFAULT_AGGREGATOR_CHAT_PATH,
    DEFAULT_AGGREGATOR_MODELS_PATH,
    DEFAULT_AGGREGATOR_RESPONSES_PATH,
)


CHAT_PATH = "/chat/completions"
MODELS_PATH = "/models"


def _provider(
    *,
    label,
    name,
    category,
    api_type,
    base_url,
    doc_url,
    chat_path=CHAT_PATH,
    models_path=MODELS_PATH,
    model_options=(),
    family_adapters=None,
    model_family_overrides=None,
    models_protocol="openai-compatible",
    responses_protocol="",
    responses_path="",
    strict_protocol_routing=True,
    allow_base_url_override=False,
    requires_custom_base_url=False,
    requires_api_key=True,
    supports_billing=False,
    **extra,
):
    provider = {
        "label": label,
        "name": name,
        "category": category,
        "api_type": api_type,
        "base_url": base_url,
        "chat_path": chat_path,
        "models_path": models_path,
        "responses_path": responses_path,
        "responses_protocol": responses_protocol,
        "models_protocol": models_protocol,
        "model": "",
        "model_options": list(model_options),
        "family_adapters": dict(family_adapters or {}),
        "strict_protocol_routing": strict_protocol_routing,
        "allow_base_url_override": allow_base_url_override,
        "requires_custom_base_url": requires_custom_base_url,
        "requires_api_key": requires_api_key,
        "supports_billing": supports_billing,
        "doc_url": doc_url,
        "api_key": "",
    }
    if model_family_overrides:
        provider["model_family_overrides"] = dict(model_family_overrides)
    provider.update(extra)
    return provider


def _one_family(family, protocol, **kwargs):
    adapters = kwargs.pop("family_adapters", None) or {family: protocol}
    return _provider(api_type=protocol, family_adapters=adapters, **kwargs)


def _compatible(label, name, category, base_url, doc_url, model_options=(), **kwargs):
    return _provider(
        label=label,
        name=name,
        category=category,
        api_type="openai-compatible",
        base_url=base_url,
        doc_url=doc_url,
        model_options=model_options,
        strict_protocol_routing=False,
        **kwargs,
    )


# 各家聚合服务使用同一兼容协议。地址、模型和密钥均由开发者自行配置。
AI_PROVIDER_PRESETS = {
    "custom_openai_compatible": _compatible(
        "自定义兼容服务", "自定义兼容服务", "兼容服务", "", "",
        allow_base_url_override=True, requires_custom_base_url=True,
    ),
}
AI_PROVIDER_GROUPS = [("兼容服务", ("custom_openai_compatible",))]
