# -*- coding: utf-8 -*-
"""Strict per-provider, per-protocol reasoning-control capabilities.

Reasoning parameters are not interchangeable across model manufacturers.  A
capability is therefore resolved from the immutable
``provider + protocol + model`` tuple.  Unknown tuples deliberately resolve to
``control_kind == "none"`` and never inherit an OpenAI-style effort list.

The built-in rows below are intentionally conservative and model-scoped.  A
provider can add future models or manufacturers through an explicit
``reasoning_model_capabilities`` declaration without changing the generic UI.

Official sources checked for the built-in matrix:

* OpenAI model cards and reasoning guide:
  https://developers.openai.com/api/docs/models/gpt-5.4
  https://developers.openai.com/api/docs/models/gpt-5.5
* Google Gemini thinking levels:
  https://ai.google.dev/gemini-api/docs/thinking
* Anthropic effort and thinking compatibility:
  https://platform.claude.com/docs/en/build-with-claude/effort
  https://platform.claude.com/docs/en/build-with-claude/thinking-troubleshooting
* DeepSeek thinking mode:
  https://api-docs.deepseek.com/guides/thinking_mode/
* Alibaba Cloud Model Studio deep thinking:
  https://help.aliyun.com/zh/model-studio/deep-thinking
* Zhipu GLM deep thinking:
  https://docs.bigmodel.cn/cn/guide/capabilities/thinking
* Kimi thinking models:
  https://platform.moonshot.cn/docs/guide/use-kimi-k2-thinking-model
* xAI reasoning:
  https://docs.x.ai/developers/model-capabilities/text/reasoning
"""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Sequence

from shuying_app.services.ai_models import (
    AI_PROTOCOL_ANTHROPIC_MESSAGES,
    AI_PROTOCOL_CLAUDE_COMPATIBLE_CHAT,
    AI_PROTOCOL_DASHSCOPE_GENERATION,
    AI_PROTOCOL_DEEPSEEK_CHAT,
    AI_PROTOCOL_GEMINI_COMPATIBLE_CHAT,
    AI_PROTOCOL_GEMINI_GENERATE_CONTENT,
    AI_PROTOCOL_GLM_CHAT,
    AI_PROTOCOL_GROK_CHAT,
    AI_PROTOCOL_KIMI_CHAT,
    AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS,
    AI_PROTOCOL_OPENAI_COMPATIBLE,
    AI_PROTOCOL_OPENAI_RESPONSES,
    AI_PROTOCOL_QWEN_CHAT,
    normalize_ai_protocol,
    resolve_ai_model_adapter,
)


CONTROL_NONE = "none"
CONTROL_PROVIDER_DEFAULT = "provider_default"
CONTROL_EFFORT_ENUM = "effort_enum"
CONTROL_THINKING_LEVEL = "thinking_level"
CONTROL_TOGGLE = "toggle"
CONTROL_BUDGET_TOKENS = "budget_tokens"

REQUEST_OPENAI_REASONING_EFFORT = "reasoning_effort"
REQUEST_GEMINI_THINKING_LEVEL = "gemini_thinking_level"
REQUEST_QWEN_ENABLE_THINKING = "enable_thinking"
REQUEST_GLM_THINKING_AND_EFFORT = "glm_thinking_and_reasoning_effort"
REQUEST_DEEPSEEK_THINKING_AND_EFFORT = "deepseek_thinking_and_reasoning_effort"
REQUEST_KIMI_THINKING = "kimi_thinking"
REQUEST_CLAUDE_ADAPTIVE_EFFORT = "claude_native_adaptive_effort"
AUTO_REASONING_SELECTION = "auto"


OFFICIAL_REASONING_SOURCES = MappingProxyType(
    {
        "openai": (
            "https://developers.openai.com/api/docs/models/gpt-5.4",
            "https://developers.openai.com/api/docs/models/gpt-5.5",
        ),
        "google": ("https://ai.google.dev/gemini-api/docs/thinking",),
        "anthropic": (
            "https://platform.claude.com/docs/en/build-with-claude/effort",
            "https://platform.claude.com/docs/en/build-with-claude/thinking-troubleshooting",
        ),
        "deepseek": ("https://api-docs.deepseek.com/guides/thinking_mode/",),
        "dashscope": ("https://help.aliyun.com/zh/model-studio/deep-thinking",),
        "zhipu": ("https://docs.bigmodel.cn/cn/guide/capabilities/thinking",),
        "moonshot": (
            "https://platform.moonshot.cn/docs/guide/use-kimi-k2-thinking-model",
        ),
        "xai": ("https://docs.x.ai/developers/model-capabilities/text/reasoning",),
    }
)


class ReasoningModelCapabilityError(ValueError):
    """Base error for strict reasoning capability handling."""


class InvalidReasoningSelectionError(ReasoningModelCapabilityError):
    """A request selected a value the resolved model does not support."""


class ReasoningCapabilityConfigurationError(ReasoningModelCapabilityError):
    """A provider capability declaration is malformed or ambiguous."""


CapabilityError = ReasoningModelCapabilityError
ConfigurationError = ReasoningCapabilityConfigurationError
InvalidSelectionError = InvalidReasoningSelectionError


@dataclass(frozen=True)
class ReasoningOption:
    value: str
    label: str
    overrides: tuple[tuple[str, Any], ...] = ()

    def override_dict(self) -> dict[str, Any]:
        return {key: value for key, value in self.overrides}

    def to_bridge_dict(self) -> dict[str, Any]:
        return {"value": self.value, "label": self.label}


@dataclass(frozen=True)
class ReasoningModelCapability:
    provider: str
    protocol: str
    model: str
    control_kind: str = CONTROL_NONE
    label: str = ""
    options: tuple[ReasoningOption, ...] = ()
    default_value: Any = None
    request_mapping: str = ""
    declaration: str = "unknown"
    source_urls: tuple[str, ...] = ()

    @property
    def supported(self) -> bool:
        return self.control_kind != CONTROL_NONE

    @property
    def adjustable(self) -> bool:
        return bool(self.options) and self.control_kind not in {
            CONTROL_NONE,
            CONTROL_PROVIDER_DEFAULT,
        }

    def to_bridge_dict(self) -> dict[str, Any]:
        options = [option.to_bridge_dict() for option in self.options]
        record = {
            "provider": self.provider,
            "protocol": self.protocol,
            "model": self.model,
            "supported": self.supported,
            "adjustable": self.adjustable,
            "control_kind": self.control_kind,
            "controlKind": self.control_kind,
            "label": self.label,
            "options": options,
            "default_value": self.default_value,
            "defaultValue": self.default_value,
            "request_mapping": self.request_mapping,
            "requestMapping": self.request_mapping,
            "declaration": self.declaration,
            "source_urls": list(self.source_urls),
            "sourceUrls": list(self.source_urls),
        }
        return record


@dataclass(frozen=True)
class _BuiltinRule:
    providers: frozenset[str]
    protocols: frozenset[str]
    model_patterns: tuple[str, ...]
    control_kind: str
    label: str
    options: tuple[ReasoningOption, ...]
    default_value: Any
    request_mapping: str
    source_key: str


_PROVIDER_ALIASES = {
    "openai": "openai",
    "google": "google",
    "google-gemini": "google",
    "gemini": "google",
    "anthropic": "anthropic",
    "claude": "anthropic",
    "deepseek": "deepseek",
    "qwen": "dashscope",
    "dashscope": "dashscope",
    "aliyun": "dashscope",
    "alibaba-cloud": "dashscope",
    "glm": "zhipu",
    "zhipu": "zhipu",
    "bigmodel": "zhipu",
    "kimi": "moonshot",
    "moonshot": "moonshot",
    "grok": "xai",
    "xai": "xai",
    "x-ai": "xai",
    "shuying": "shuying_official",
    "shuying-api": "shuying_official",
    "shuying-official": "shuying_official",
    "shuying-official-api": "shuying_official",
}


def _option(value: str, label: str, **overrides: Any) -> ReasoningOption:
    if not isinstance(value, str) or not value.strip():
        raise ReasoningCapabilityConfigurationError(
            "reasoning option canonical value must be a non-empty string"
        )
    return ReasoningOption(value=value, label=label, overrides=tuple(overrides.items()))


_EFFORT_LABELS = {
    "none": "关闭推理",
    "minimal": "极简",
    "low": "低",
    "medium": "中",
    "high": "高",
    "xhigh": "极高",
    "max": "最高",
}


def _effort_options(values: Sequence[str], mapping: str = REQUEST_OPENAI_REASONING_EFFORT):
    key = {
        REQUEST_CLAUDE_ADAPTIVE_EFFORT: "claude_native_adaptive_effort",
    }.get(mapping, "reasoning_effort")
    return tuple(_option(value, _EFFORT_LABELS[value], **{key: value}) for value in values)


def _toggle_options(request_key: str, *, on_value: Any = True, off_value: Any = False):
    return (
        _option("disabled", "关闭", **{request_key: off_value}),
        _option("enabled", "开启", **{request_key: on_value}),
    )


_OPENAI_PROTOCOLS = frozenset(
    {
        AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS,
    }
)
_GEMINI_PROTOCOLS = frozenset(
    {AI_PROTOCOL_GEMINI_GENERATE_CONTENT, AI_PROTOCOL_GEMINI_COMPATIBLE_CHAT}
)
_CLAUDE_PROTOCOLS = frozenset(
    {AI_PROTOCOL_ANTHROPIC_MESSAGES}
)


def _claude_adaptive_options(values: Sequence[str]):
    return tuple(
        _option(
            value,
            _EFFORT_LABELS[value],
            claude_native_thinking_profile="adaptive",
            claude_native_adaptive_effort=value,
        )
        for value in values
    )


_BUILTIN_RULES = (
    _BuiltinRule(
        frozenset({"openai", "shuying_official"}),
        _OPENAI_PROTOCOLS,
        ("gpt-5.4", "gpt-5.4-????-??-??"),
        CONTROL_EFFORT_ENUM,
        "推理强度",
        _effort_options(("none", "low", "medium", "high", "xhigh")),
        "none",
        REQUEST_OPENAI_REASONING_EFFORT,
        "openai",
    ),
    _BuiltinRule(
        frozenset({"openai", "shuying_official"}),
        _OPENAI_PROTOCOLS,
        ("gpt-5.5", "gpt-5.5-????-??-??"),
        CONTROL_EFFORT_ENUM,
        "推理强度",
        _effort_options(("none", "low", "medium", "high", "xhigh")),
        "medium",
        REQUEST_OPENAI_REASONING_EFFORT,
        "openai",
    ),
    _BuiltinRule(
        frozenset({"google", "shuying_official"}),
        _GEMINI_PROTOCOLS,
        ("gemini-4-argon", "gemini-3.1-pro-preview"),
        CONTROL_THINKING_LEVEL,
        "思考级别",
        (
            _option("low", "低", gemini_thinking_level="low"),
            _option("medium", "中", gemini_thinking_level="medium"),
            _option("high", "高", gemini_thinking_level="high"),
        ),
        "high",
        REQUEST_GEMINI_THINKING_LEVEL,
        "google",
    ),
    _BuiltinRule(
        frozenset({"google", "shuying_official"}),
        _GEMINI_PROTOCOLS,
        ("gemini-3.7-flash", "gemini-3.8-flash"),
        CONTROL_THINKING_LEVEL,
        "思考级别",
        (
            _option("low", "低", gemini_thinking_level="low"),
            _option("medium", "中", gemini_thinking_level="medium"),
            _option("high", "高", gemini_thinking_level="high"),
        ),
        "medium",
        REQUEST_GEMINI_THINKING_LEVEL,
        "google",
    ),
    _BuiltinRule(
        frozenset({"anthropic", "shuying_official"}),
        _CLAUDE_PROTOCOLS,
        ("claude-opus-4-6", "claude-sonnet-4-6"),
        CONTROL_EFFORT_ENUM,
        "响应投入",
        _claude_adaptive_options(("low", "medium", "high", "max")),
        "high",
        REQUEST_CLAUDE_ADAPTIVE_EFFORT,
        "anthropic",
    ),
    _BuiltinRule(
        frozenset({"anthropic", "shuying_official"}),
        _CLAUDE_PROTOCOLS,
        ("claude-opus-5", "claude-fable-5", "claude-mythos-5"),
        CONTROL_EFFORT_ENUM,
        "响应投入",
        _claude_adaptive_options(("low", "medium", "high", "xhigh", "max")),
        "high",
        REQUEST_CLAUDE_ADAPTIVE_EFFORT,
        "anthropic",
    ),
    _BuiltinRule(
        frozenset({"deepseek", "shuying_official"}),
        frozenset({AI_PROTOCOL_DEEPSEEK_CHAT}),
        ("deepseek-v4-flash", "deepseek-v4-pro"),
        CONTROL_EFFORT_ENUM,
        "思考模式与强度",
        (
            _option(
                "none",
                "关闭",
                thinking={"type": "disabled"},
            ),
            _option(
                "low",
                "低",
                thinking={"type": "enabled"},
                reasoning_effort="low",
            ),
            _option(
                "high",
                "高",
                thinking={"type": "enabled"},
                reasoning_effort="high",
            ),
            _option(
                "max",
                "最高",
                thinking={"type": "enabled"},
                reasoning_effort="max",
            ),
        ),
        "high",
        REQUEST_DEEPSEEK_THINKING_AND_EFFORT,
        "deepseek",
    ),
    # Register only the exact hybrid Qwen model explicitly documented on the
    # current Model Studio page.  Other Qwen3 names must be provider-declared.
    _BuiltinRule(
        frozenset({"dashscope", "shuying_official"}),
        frozenset({AI_PROTOCOL_QWEN_CHAT}),
        ("qwen3.8-max",),
        CONTROL_TOGGLE,
        "深度思考",
        _toggle_options("enable_thinking"),
        "enabled",
        REQUEST_QWEN_ENABLE_THINKING,
        "dashscope",
    ),
    _BuiltinRule(
        frozenset({"zhipu", "shuying_official"}),
        frozenset({AI_PROTOCOL_GLM_CHAT}),
        ("glm-5.2", "glm-5.2-*"),
        CONTROL_EFFORT_ENUM,
        "思考模式与强度",
        (
            _option("none", "关闭", thinking={"type": "disabled"}),
            _option(
                "minimal",
                "极简",
                thinking={"type": "enabled"},
                reasoning_effort="minimal",
            ),
            _option(
                "low", "低", thinking={"type": "enabled"}, reasoning_effort="low"
            ),
            _option(
                "medium",
                "中",
                thinking={"type": "enabled"},
                reasoning_effort="medium",
            ),
            _option(
                "high", "高", thinking={"type": "enabled"}, reasoning_effort="high"
            ),
            _option(
                "xhigh",
                "极高",
                thinking={"type": "enabled"},
                reasoning_effort="xhigh",
            ),
            _option(
                "max",
                "最高",
                thinking={"type": "enabled"},
                reasoning_effort="max",
            ),
        ),
        "max",
        REQUEST_GLM_THINKING_AND_EFFORT,
        "zhipu",
    ),
    _BuiltinRule(
        frozenset({"moonshot", "shuying_official"}),
        frozenset({AI_PROTOCOL_KIMI_CHAT}),
        ("kimi-k3",),
        CONTROL_EFFORT_ENUM,
        "推理强度",
        _effort_options(("low", "high", "max")),
        "max",
        REQUEST_OPENAI_REASONING_EFFORT,
        "moonshot",
    ),
    _BuiltinRule(
        frozenset({"moonshot", "shuying_official"}),
        frozenset({AI_PROTOCOL_KIMI_CHAT}),
        ("kimi-k2.6",),
        CONTROL_TOGGLE,
        "深度思考",
        (
            _option("disabled", "关闭", thinking={"type": "disabled"}),
            _option("enabled", "开启", thinking={"type": "enabled"}),
        ),
        "enabled",
        REQUEST_KIMI_THINKING,
        "moonshot",
    ),
    _BuiltinRule(
        frozenset({"xai", "shuying_official"}),
        frozenset({AI_PROTOCOL_GROK_CHAT}),
        ("grok-4.5",),
        CONTROL_EFFORT_ENUM,
        "推理强度",
        _effort_options(("low", "medium", "high")),
        "high",
        REQUEST_OPENAI_REASONING_EFFORT,
        "xai",
    ),
    _BuiltinRule(
        frozenset({"xai", "shuying_official"}),
        frozenset({AI_PROTOCOL_GROK_CHAT}),
        ("grok-4.6",),
        CONTROL_EFFORT_ENUM,
        "推理强度",
        _effort_options(("low", "medium", "high", "xhigh")),
        "high",
        REQUEST_OPENAI_REASONING_EFFORT,
        "xai",
    ),
)


def _slug(value: Any) -> str:
    text = str(value or "").strip().lower().replace("_", "-")
    return re.sub(r"-+", "-", text).strip("-")


def _normalize_model(value: Any) -> str:
    model = str(value or "").strip().lower()
    if model.startswith("models/"):
        model = model[7:]
    return model


def _provider_identity(
    provider_config: Mapping[str, Any] | None,
    provider_key: Any = None,
) -> str:
    provider = provider_config if isinstance(provider_config, Mapping) else {}
    candidates = (
        provider_key,
        provider.get("provider_key"),
        provider.get("provider_id"),
        provider.get("id"),
        provider.get("key"),
        provider.get("provider"),
        provider.get("name"),
    )
    for candidate in candidates:
        normalized = _slug(candidate)
        if normalized:
            return _PROVIDER_ALIASES.get(normalized, normalized)

    base_url = str(provider.get("base_url") or "").strip().lower()
    known_hosts = (
        ("service.invalid", "shuying_official"),
        ("api.openai.com", "openai"),
        ("generativelanguage.googleapis.com", "google"),
        ("api.anthropic.com", "anthropic"),
        ("api.deepseek.com", "deepseek"),
        ("dashscope.aliyuncs.com", "dashscope"),
        ("open.bigmodel.cn", "zhipu"),
        ("api.moonshot.cn", "moonshot"),
        ("api.x.ai", "xai"),
    )
    for host, identity in known_hosts:
        if host in base_url:
            return identity
    return ""


def _resolve_protocol(
    provider_config: Mapping[str, Any] | None,
    model: Any,
    protocol: Any,
) -> str:
    if protocol is not None and str(protocol).strip():
        return normalize_ai_protocol(protocol)
    provider = dict(provider_config) if isinstance(provider_config, Mapping) else {}
    return normalize_ai_protocol(resolve_ai_model_adapter(model, provider))


def _unknown_capability(provider: str, protocol: str, model: str) -> ReasoningModelCapability:
    return ReasoningModelCapability(
        provider=provider,
        protocol=protocol,
        model=model,
        control_kind=CONTROL_NONE,
        label="",
        options=(),
        default_value=None,
        request_mapping="",
        declaration="unknown",
        source_urls=(),
    )


def _model_matches(model: str, patterns: Sequence[str]) -> bool:
    normalized = _normalize_model(model)
    return any(
        fnmatch.fnmatchcase(normalized, _normalize_model(pattern)) for pattern in patterns
    )


def _pattern_specificity(pattern: str) -> tuple[int, int, int]:
    normalized = _normalize_model(pattern)
    wildcard_count = sum(normalized.count(marker) for marker in ("*", "?", "["))
    literal_count = len(re.sub(r"[?*\[\]]", "", normalized))
    return (1 if wildcard_count == 0 else 0, literal_count, -wildcard_count)


def _as_values(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, str):
        return [item.strip() for item in re.split(r"[,;\n]+", value) if item.strip()]
    if isinstance(value, Mapping):
        return [key for key, enabled in value.items() if bool(enabled)]
    if isinstance(value, Iterable):
        return list(value)
    return [value]


def _configured_rows(raw: Any) -> list[dict[str, Any]]:
    if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes, bytearray)):
        rows = []
        for item in raw:
            if not isinstance(item, Mapping):
                raise ReasoningCapabilityConfigurationError(
                    "reasoning capability rows must be mappings"
                )
            rows.append(dict(item))
        return rows
    if not isinstance(raw, Mapping):
        raise ReasoningCapabilityConfigurationError(
            "reasoning_model_capabilities must be a mapping or list"
        )

    rows: list[dict[str, Any]] = []
    known_protocols = {
        AI_PROTOCOL_ANTHROPIC_MESSAGES,
        AI_PROTOCOL_CLAUDE_COMPATIBLE_CHAT,
        AI_PROTOCOL_DASHSCOPE_GENERATION,
        AI_PROTOCOL_DEEPSEEK_CHAT,
        AI_PROTOCOL_GEMINI_COMPATIBLE_CHAT,
        AI_PROTOCOL_GEMINI_GENERATE_CONTENT,
        AI_PROTOCOL_GLM_CHAT,
        AI_PROTOCOL_GROK_CHAT,
        AI_PROTOCOL_KIMI_CHAT,
        AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS,
        AI_PROTOCOL_OPENAI_COMPATIBLE,
        AI_PROTOCOL_OPENAI_RESPONSES,
        AI_PROTOCOL_QWEN_CHAT,
    }
    for outer_key, outer_value in raw.items():
        normalized_outer_protocol = normalize_ai_protocol(outer_key)
        if normalized_outer_protocol in known_protocols:
            if not isinstance(outer_value, Mapping):
                raise ReasoningCapabilityConfigurationError(
                    f"protocol capability {outer_key!r} must map models to declarations"
                )
            for model_pattern, declaration in outer_value.items():
                if not isinstance(declaration, Mapping):
                    raise ReasoningCapabilityConfigurationError(
                        f"capability for {model_pattern!r} must be a mapping"
                    )
                rows.append(
                    {
                        **dict(declaration),
                        "model": declaration.get("model") or model_pattern,
                        "protocol": declaration.get("protocol") or outer_key,
                    }
                )
            continue

        if not isinstance(outer_value, Mapping):
            raise ReasoningCapabilityConfigurationError(
                f"capability for {outer_key!r} must be a mapping"
            )
        protocols = outer_value.get("protocols")
        if isinstance(protocols, Mapping):
            shared = {key: value for key, value in outer_value.items() if key != "protocols"}
            for row_protocol, declaration in protocols.items():
                if not isinstance(declaration, Mapping):
                    raise ReasoningCapabilityConfigurationError(
                        f"protocol capability for {outer_key!r} must be a mapping"
                    )
                rows.append(
                    {
                        **shared,
                        **dict(declaration),
                        "model": declaration.get("model") or outer_key,
                        "protocol": declaration.get("protocol") or row_protocol,
                    }
                )
            continue
        rows.append({**dict(outer_value), "model": outer_value.get("model") or outer_key})
    return rows


def _configured_matrix(provider_config: Mapping[str, Any] | None) -> tuple[bool, Any]:
    provider = provider_config if isinstance(provider_config, Mapping) else {}
    if "reasoning_model_capabilities" in provider:
        raw = provider.get("reasoning_model_capabilities")
        if isinstance(raw, str) and not raw.strip():
            return False, None
        return True, raw
    return False, None


_CONFIGURED_MAPPING_PROTOCOLS = MappingProxyType(
    {
        REQUEST_OPENAI_REASONING_EFFORT: frozenset(
            {
                AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS,
                AI_PROTOCOL_DEEPSEEK_CHAT,
                AI_PROTOCOL_KIMI_CHAT,
                AI_PROTOCOL_GROK_CHAT,
            }
        ),
        REQUEST_GEMINI_THINKING_LEVEL: frozenset(
            {AI_PROTOCOL_GEMINI_GENERATE_CONTENT, AI_PROTOCOL_GEMINI_COMPATIBLE_CHAT}
        ),
        REQUEST_QWEN_ENABLE_THINKING: frozenset({AI_PROTOCOL_QWEN_CHAT}),
        REQUEST_GLM_THINKING_AND_EFFORT: frozenset({AI_PROTOCOL_GLM_CHAT}),
        REQUEST_DEEPSEEK_THINKING_AND_EFFORT: frozenset({AI_PROTOCOL_DEEPSEEK_CHAT}),
        REQUEST_KIMI_THINKING: frozenset({AI_PROTOCOL_KIMI_CHAT}),
        REQUEST_CLAUDE_ADAPTIVE_EFFORT: frozenset({AI_PROTOCOL_ANTHROPIC_MESSAGES}),
    }
)


def _validate_configured_mapping(protocol: str, request_mapping: str) -> None:
    allowed_protocols = _CONFIGURED_MAPPING_PROTOCOLS.get(request_mapping)
    if not allowed_protocols:
        raise ReasoningCapabilityConfigurationError(
            f"unsupported reasoning request_mapping {request_mapping!r}"
        )
    if protocol not in allowed_protocols:
        raise ReasoningCapabilityConfigurationError(
            f"reasoning request_mapping {request_mapping!r} is not implemented for protocol {protocol!r}"
        )


def _configured_option_overrides(request_mapping: str, value: str) -> dict[str, Any]:
    if request_mapping == REQUEST_OPENAI_REASONING_EFFORT:
        return {"reasoning_effort": value}
    if request_mapping == REQUEST_GEMINI_THINKING_LEVEL:
        return {"gemini_thinking_level": value}
    if request_mapping == REQUEST_QWEN_ENABLE_THINKING:
        if value not in {"disabled", "enabled"}:
            raise ReasoningCapabilityConfigurationError(
                "enable_thinking mapping requires disabled/enabled options"
            )
        return {"enable_thinking": value == "enabled"}
    if request_mapping in {
        REQUEST_GLM_THINKING_AND_EFFORT,
        REQUEST_DEEPSEEK_THINKING_AND_EFFORT,
    }:
        if value == "none":
            return {"thinking": {"type": "disabled"}}
        return {"thinking": {"type": "enabled"}, "reasoning_effort": value}
    if request_mapping == REQUEST_KIMI_THINKING:
        if value not in {"disabled", "enabled"}:
            raise ReasoningCapabilityConfigurationError(
                "kimi thinking mapping requires disabled/enabled options"
            )
        return {"thinking": {"type": value}}
    if request_mapping == REQUEST_CLAUDE_ADAPTIVE_EFFORT:
        return {
            "claude_native_thinking_profile": "adaptive",
            "claude_native_adaptive_effort": value,
        }
    raise ReasoningCapabilityConfigurationError(
        f"unsupported reasoning request_mapping {request_mapping!r}"
    )


def _option_from_config(item: Any, request_mapping: str) -> ReasoningOption:
    if isinstance(item, Mapping):
        if "value" not in item:
            raise ReasoningCapabilityConfigurationError("reasoning option requires value")
        value = item.get("value")
        if not isinstance(value, str) or not value.strip():
            raise ReasoningCapabilityConfigurationError(
                "reasoning option canonical value must be a non-empty string"
            )
        label = str(item.get("label") or value).strip()
        forbidden = {"overrides", "request_key", "request_value"}.intersection(item)
        if forbidden:
            raise ReasoningCapabilityConfigurationError(
                "configured reasoning options cannot contain raw upstream overrides"
            )
        overrides = _configured_option_overrides(request_mapping, value)
        return ReasoningOption(value, label, tuple(overrides.items()))
    if not isinstance(item, str) or not item.strip():
        raise ReasoningCapabilityConfigurationError(
            "reasoning option canonical value must be a non-empty string"
        )
    value = item
    overrides = _configured_option_overrides(request_mapping, value)
    return ReasoningOption(value, str(value), tuple(overrides.items()))


def _capability_from_config(
    provider: str,
    protocol: str,
    model: str,
    row: Mapping[str, Any],
) -> ReasoningModelCapability:
    kind = _slug(row.get("control_kind") or row.get("controlKind") or CONTROL_NONE).replace(
        "-", "_"
    )
    allowed_kinds = {
        CONTROL_NONE,
        CONTROL_PROVIDER_DEFAULT,
        CONTROL_EFFORT_ENUM,
        CONTROL_THINKING_LEVEL,
        CONTROL_TOGGLE,
        CONTROL_BUDGET_TOKENS,
    }
    if kind not in allowed_kinds:
        raise ReasoningCapabilityConfigurationError(f"unknown control_kind {kind!r}")
    request_mapping = str(
        row.get("request_mapping") or row.get("requestMapping") or ""
    ).strip()
    if kind not in {CONTROL_NONE, CONTROL_PROVIDER_DEFAULT}:
        _validate_configured_mapping(protocol, request_mapping)
    raw_options = row.get("options") or ()
    if isinstance(raw_options, (str, bytes, bytearray)) or not isinstance(
        raw_options, Sequence
    ):
        raise ReasoningCapabilityConfigurationError("options must be a list")
    options = tuple(_option_from_config(item, request_mapping) for item in raw_options)
    values = [option.value for option in options]
    if len({_selection_identity(value) for value in values}) != len(values):
        raise ReasoningCapabilityConfigurationError("reasoning option values must be unique")
    if kind in {CONTROL_NONE, CONTROL_PROVIDER_DEFAULT} and options:
        raise ReasoningCapabilityConfigurationError(
            f"{kind} capability cannot expose selectable options"
        )
    if kind not in {CONTROL_NONE, CONTROL_PROVIDER_DEFAULT} and not options:
        raise ReasoningCapabilityConfigurationError(
            f"{kind} capability requires at least one option"
        )
    default = row.get("default_value", row.get("defaultValue"))
    if default is not None and not any(_selections_equal(default, value) for value in values):
        raise ReasoningCapabilityConfigurationError(
            "default_value must match one declared option"
        )
    sources = row.get("source_urls", row.get("sourceUrls", row.get("source_url")))
    source_urls = tuple(str(value).strip() for value in _as_values(sources) if str(value).strip())
    return ReasoningModelCapability(
        provider=provider,
        protocol=protocol,
        model=model,
        control_kind=kind,
        label=str(row.get("label") or "").strip(),
        options=options,
        default_value=default,
        request_mapping=request_mapping,
        declaration="provider_config",
        source_urls=source_urls,
    )


def _configured_capability(
    provider_config: Mapping[str, Any] | None,
    provider: str,
    protocol: str,
    model: str,
) -> ReasoningModelCapability | None:
    present, raw = _configured_matrix(provider_config)
    if not present:
        return None
    candidates: list[tuple[tuple[int, int, int], int, Mapping[str, Any]]] = []
    for index, row in enumerate(_configured_rows(raw)):
        row_protocol = normalize_ai_protocol(row.get("protocol"))
        if not row_protocol:
            raise ReasoningCapabilityConfigurationError(
                "configured reasoning capability requires protocol"
            )
        if row_protocol != protocol:
            continue
        row_provider = _slug(row.get("provider"))
        if row_provider and _PROVIDER_ALIASES.get(row_provider, row_provider) != provider:
            continue
        pattern = str(row.get("model") or "").strip()
        if not pattern:
            raise ReasoningCapabilityConfigurationError(
                "configured reasoning capability requires model"
            )
        if not _model_matches(model, (pattern,)):
            continue
        candidates.append((_pattern_specificity(pattern), index, row))
    if not candidates:
        return _unknown_capability(provider, protocol, model)
    candidates.sort(key=lambda item: (item[0], -item[1]), reverse=True)
    if len(candidates) > 1 and candidates[0][0] == candidates[1][0]:
        raise ReasoningCapabilityConfigurationError(
            f"ambiguous reasoning capability declarations for {model!r}"
        )
    return _capability_from_config(provider, protocol, model, candidates[0][2])


def resolve_reasoning_model_capability(
    provider_config: Mapping[str, Any] | None,
    model: Any,
    provider_key: Any = None,
    protocol: Any = None,
) -> ReasoningModelCapability:
    """Resolve one strict capability; unknown combinations return ``none``."""

    provider = _provider_identity(provider_config, provider_key)
    normalized_model = _normalize_model(model)
    normalized_protocol = _resolve_protocol(provider_config, model, protocol)
    unknown = _unknown_capability(provider, normalized_protocol, normalized_model)
    if not provider or not normalized_protocol or not normalized_model:
        return unknown

    configured = _configured_capability(
        provider_config, provider, normalized_protocol, normalized_model
    )
    if configured is not None:
        return configured

    candidates: list[tuple[tuple[int, int, int], _BuiltinRule]] = []
    for rule in _BUILTIN_RULES:
        if provider not in rule.providers or normalized_protocol not in rule.protocols:
            continue
        for pattern in rule.model_patterns:
            if _model_matches(normalized_model, (pattern,)):
                candidates.append((_pattern_specificity(pattern), rule))
    if not candidates:
        return unknown
    candidates.sort(key=lambda item: item[0], reverse=True)
    if len(candidates) > 1 and candidates[0][0] == candidates[1][0]:
        raise ReasoningCapabilityConfigurationError(
            f"ambiguous built-in reasoning capability for {normalized_model!r}"
        )
    rule = candidates[0][1]
    return ReasoningModelCapability(
        provider=provider,
        protocol=normalized_protocol,
        model=normalized_model,
        control_kind=rule.control_kind,
        label=rule.label,
        options=rule.options,
        default_value=rule.default_value,
        request_mapping=rule.request_mapping,
        declaration="builtin",
        source_urls=tuple(OFFICIAL_REASONING_SOURCES[rule.source_key]),
    )


def _selection_identity(value: Any) -> tuple[str, Any]:
    if isinstance(value, bool):
        return ("bool", value)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return ("number", value)
    return ("text", str(value).strip().lower())


def _selections_equal(left: Any, right: Any) -> bool:
    return _selection_identity(left) == _selection_identity(right)


def validate_reasoning_selection(
    capability: ReasoningModelCapability,
    selection: Any,
) -> Any:
    """Return the canonical declared value or reject before network I/O."""

    if not isinstance(capability, ReasoningModelCapability):
        raise TypeError("capability must be a ReasoningModelCapability")
    if selection is None:
        return None
    if capability.control_kind in {CONTROL_NONE, CONTROL_PROVIDER_DEFAULT}:
        raise InvalidReasoningSelectionError(
            f"model {capability.model!r} does not expose an adjustable reasoning control"
        )
    for option in capability.options:
        if _selections_equal(selection, option.value):
            return option.value
    allowed = ", ".join(repr(option.value) for option in capability.options)
    raise InvalidReasoningSelectionError(
        f"reasoning selection {selection!r} is invalid for {capability.model!r}; "
        f"allowed values: {allowed}"
    )


def reasoning_selection_overrides(
    capability: ReasoningModelCapability,
    selection: Any,
) -> dict[str, Any]:
    """Map a canonical selection to existing AIManager keyword overrides."""

    canonical = validate_reasoning_selection(capability, selection)
    if canonical is None:
        return {}
    for option in capability.options:
        if _selections_equal(canonical, option.value):
            return option.override_dict()
    raise InvalidReasoningSelectionError(
        f"reasoning selection {selection!r} has no request mapping"
    )


def choose_automatic_reasoning_selection(
    capability: ReasoningModelCapability,
    *,
    message_chars: int = 0,
    has_attachments: bool = False,
    has_tools: bool = False,
    task_kind: str = "",
) -> str | None:
    """Choose one declared level before sending a request.

    This is a request policy, not an error retry.  Short text classification
    stays cheap, while attachments, tools, and long prompts receive more
    reasoning.  The final value is always taken from the model's declared
    options so no vendor-specific value is guessed.
    """

    if not capability.adjustable:
        return None
    values = {
        str(option.value or "").strip().lower(): option.value
        for option in capability.options
    }
    if not values:
        return None
    task = str(task_kind or "").strip().lower()
    chars = max(0, int(message_chars or 0))
    if task.startswith("subtitle_") or "classification" in task or "metadata" in task:
        target = "low"
    elif has_tools or has_attachments or chars > 8000:
        target = "high"
    elif chars > 1200:
        target = "medium"
    else:
        target = "low"

    preference = {
        "high": ("high", "xhigh", "max", "medium", "low", "minimal", "none", "enabled", "disabled"),
        "medium": ("medium", "high", "xhigh", "max", "low", "minimal", "none", "enabled", "disabled"),
        "low": ("low", "minimal", "none", "disabled", "medium", "high", "xhigh", "max", "enabled"),
    }[target]
    for value in preference:
        if value in values:
            return values[value]
    return next(iter(values.values()))


def resolve_reasoning_selection_overrides(
    provider_config: Mapping[str, Any] | None,
    model: Any,
    selection: Any,
    provider_key: Any = None,
    protocol: Any = None,
) -> dict[str, Any]:
    capability = resolve_reasoning_model_capability(
        provider_config,
        model,
        provider_key=provider_key,
        protocol=protocol,
    )
    return reasoning_selection_overrides(capability, selection)


def get_reasoning_model_capability_for_bridge(
    provider_config: Mapping[str, Any] | None,
    model: Any,
    provider_key: Any = None,
    protocol: Any = None,
) -> dict[str, Any]:
    return resolve_reasoning_model_capability(
        provider_config,
        model,
        provider_key=provider_key,
        protocol=protocol,
    ).to_bridge_dict()


def get_reasoning_model_capabilities_for_bridge(
    provider_config: Mapping[str, Any] | None,
    models: Iterable[Any],
    provider_key: Any = None,
    protocol: Any = None,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for model in models or ():
        normalized = _normalize_model(model)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        records.append(
            get_reasoning_model_capability_for_bridge(
                provider_config,
                model,
                provider_key=provider_key,
                protocol=protocol,
            )
        )
    return records


# Compact aliases for bridge and tests that prefer shorter verbs.
resolve_capability = resolve_reasoning_model_capability
selection_overrides = reasoning_selection_overrides
get_capability_for_bridge = get_reasoning_model_capability_for_bridge


__all__ = [
    "CONTROL_BUDGET_TOKENS",
    "CONTROL_EFFORT_ENUM",
    "CONTROL_NONE",
    "CONTROL_PROVIDER_DEFAULT",
    "CONTROL_THINKING_LEVEL",
    "CONTROL_TOGGLE",
    "OFFICIAL_REASONING_SOURCES",
    "InvalidReasoningSelectionError",
    "ReasoningCapabilityConfigurationError",
    "ReasoningModelCapability",
    "ReasoningModelCapabilityError",
    "ReasoningOption",
    "get_reasoning_model_capabilities_for_bridge",
    "get_reasoning_model_capability_for_bridge",
    "reasoning_selection_overrides",
    "resolve_reasoning_model_capability",
    "resolve_reasoning_selection_overrides",
    "choose_automatic_reasoning_selection",
    "validate_reasoning_selection",
    "AUTO_REASONING_SELECTION",
]
