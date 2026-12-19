# -*- coding: utf-8 -*-
"""AI gateway chat payload and LiteLLM request helpers."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import replace
import json
import math
import threading
import time
import re
from urllib.parse import urlsplit
from shuying_app.services.ai_errors import (
    AIIncompleteStreamError,
    AINoVisibleTextError,
    AIPermanentError,
    AIReasoningBudgetExhaustedError,
    AITransientError,
)
from shuying_app.services.ai_models import (
    AI_CHAT_COMPLETIONS_PROTOCOLS,
    AI_PROTOCOL_ANTHROPIC_MESSAGES,
    AI_PROTOCOL_BAIDU_CHAT,
    AI_PROTOCOL_CLAUDE_COMPATIBLE_CHAT,
    AI_PROTOCOL_DASHSCOPE_GENERATION,
    AI_PROTOCOL_DEEPSEEK_CHAT,
    AI_PROTOCOL_DOUBAO_CHAT,
    AI_PROTOCOL_GEMINI_GENERATE_CONTENT,
    AI_PROTOCOL_GEMINI_COMPATIBLE_CHAT,
    AI_PROTOCOL_GLM_CHAT,
    AI_PROTOCOL_GROK_CHAT,
    AI_PROTOCOL_KIMI_CHAT,
    AI_PROTOCOL_LITELLM,
    AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS,
    AI_PROTOCOL_OPENAI_COMPATIBLE,
    AI_PROTOCOL_OPENAI_RESPONSES,
    AI_PROTOCOL_QWEN_CHAT,
    detect_ai_model_family,
    is_claude_model,
    is_glm_openai_chat_model,
    is_qwen_thinking_model,
    is_gemini_25_model,
    is_gemini_3_model,
    is_gemini_model,
    is_gpt_model,
    is_deepseek_reasoning_model,
    is_openai_reasoning_model,
    normalize_ai_model_alias,
    normalize_ai_protocol,
    resolve_ai_model_catalog_protocol,
    resolve_ai_model_adapter,
    resolve_ai_model_protocol,
)
from shuying_app.services.ai_gateway_task_profiles import (
    get_ai_task_gateway_system_prompt,
    get_ai_task_payload_overrides,
    normalize_ai_task_kind,
    pop_ai_task_kind,
    strip_ai_task_internal_options,
)
from shuying_app.services.ai_model_availability import is_ai_model_marked_unavailable
from shuying_app.services.output_length_control import (
    OUTPUT_LENGTH_CONTRACT_OPTION_KEYS,
    apply_openai_reasoning_output_budget_to_payload,
    apply_output_length_contract_to_payload,
    apply_output_length_contract_to_responses_payload,
    coerce_output_length_contract,
    estimate_reasoning_recovery_reserve_tokens,
    estimate_output_token_floor,
    estimate_visible_text_output_token_budget,
    infer_output_length_contract_from_messages,
    plan_claude_reasoning_output_token_budget,
)
from shuying_app.services.vision_model_capabilities import (
    NON_NATIVE_INPUT_ORDERED_FRAMES,
    PROTOCOL_GEMINI_NATIVE,
    VIDEO_INPUT_GEMINI_FILE,
    VIDEO_INPUT_INLINE,
    VIDEO_INPUT_URL,
    NativeVideoRequiredError,
    is_shuying_official_provider,
    negotiate_native_video_transport,
)


def _payload_declared_max_tokens(payload):
    if not isinstance(payload, dict):
        return None
    return payload.get(
        "max_tokens",
        payload.get("max_output_tokens", payload.get("max_completion_tokens")),
    )


# Anthropic's native structured-output endpoint accepts a deliberately smaller
# JSON Schema subset than OpenAI-compatible ``response_format`` callers often
# produce.  Keep this local projection dependency-free: it mirrors the public
# Anthropic Python SDK's ``transform_schema`` contract at commit f5c30d0
# (``src/anthropic/lib/_parse/_transform.py``), but fails explicitly for
# malformed shapes instead of letting an invalid schema reach a billable
# Messages request.
_CLAUDE_NATIVE_SCHEMA_SUPPORTED_TYPES = frozenset(
    {
        "object",
        "array",
        "string",
        "integer",
        "number",
        "boolean",
        "null",
    }
)
_CLAUDE_NATIVE_SCHEMA_SUPPORTED_STRING_FORMATS = frozenset(
    {
        "date-time",
        "time",
        "date",
        "duration",
        "email",
        "hostname",
        "uri",
        "ipv4",
        "ipv6",
        "uuid",
    }
)


def _claude_native_schema_compatibility_error(path, reason):
    """Return one non-retryable local schema error without exposing its body."""

    return AIPermanentError(
        "Claude 原生结构化输出 schema 本地兼容错误"
        f"（{path}）：{reason}；已在发送前停止，不会改走 OpenAI 兼容参数或移除 schema。"
    )


def _claude_native_schema_hint_value(value, path):
    """Ensure a dropped constraint can be represented safely as text."""

    try:
        # JSON Schema is JSON data.  Do not invoke arbitrary object repr/str
        # while producing an instruction for the upstream model.
        json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise _claude_native_schema_compatibility_error(
            path,
            "包含无法序列化为 JSON 的约束值",
        ) from error
    return str(value)


def _claude_native_schema_append_unsupported_description(description, unsupported, path):
    """Carry unsupported JSON-Schema constraints into the model instruction.

    The SDK uses a compact ``{key: value}`` suffix for this exact purpose.  It
    is intentionally an instruction rather than a wire-level validator: only
    the native subset is sent to Anthropic.
    """

    if not unsupported:
        return description
    details = ", ".join(
        f"{key}: {_claude_native_schema_hint_value(value, path)}"
        for key, value in unsupported.items()
    )
    suffix = "{" + details + "}"
    return (description + "\n\n" if description is not None else "") + suffix


def _normalize_claude_native_output_schema(schema, path, *, preserve_pattern=False):
    """Recursively project one OpenAI-style schema into Anthropic's subset."""

    if not isinstance(schema, dict):
        raise _claude_native_schema_compatibility_error(
            path,
            "每个 schema 节点都必须是对象",
        )

    # Never mutate the OpenAI response_format retained by the caller.  Every
    # recursive branch returns a new dict/list before the native payload is
    # assembled.
    source = dict(schema)
    strict_schema = {}

    # Process definitions before $ref, matching the SDK's RootModel handling.
    # Pydantic commonly emits a root ref with sibling $defs.
    if "$defs" in source:
        defs = source.pop("$defs")
        if not isinstance(defs, dict):
            raise _claude_native_schema_compatibility_error(
                f"{path}.$defs",
                "$defs 必须是对象",
            )
        strict_defs = {}
        strict_schema["$defs"] = strict_defs
        for name, definition in defs.items():
            if not isinstance(name, str) or not name:
                raise _claude_native_schema_compatibility_error(
                    f"{path}.$defs",
                    "$defs 名称必须是非空字符串",
                )
            strict_defs[name] = _normalize_claude_native_output_schema(
                definition,
                f"{path}.$defs[{name!r}]",
                preserve_pattern=preserve_pattern,
            )

    if "$ref" in source:
        ref = source.pop("$ref")
        if not isinstance(ref, str) or not ref.strip():
            raise _claude_native_schema_compatibility_error(
                f"{path}.$ref",
                "$ref 必须是非空字符串",
            )
        # The documented transform's $ref early return intentionally has no
        # place for sibling constraints.  Reject them locally rather than
        # silently discarding caller intent or forwarding an unsupported mix.
        if source:
            raise _claude_native_schema_compatibility_error(
                path,
                "$ref 不能与其他 schema 约束并列使用",
            )
        strict_schema["$ref"] = ref
        return strict_schema

    type_value = source.pop("type", None)
    compositions = []
    for keyword in ("anyOf", "oneOf", "allOf"):
        if keyword not in source:
            continue
        variants = source.pop(keyword)
        if not isinstance(variants, list) or not variants:
            raise _claude_native_schema_compatibility_error(
                f"{path}.{keyword}",
                f"{keyword} 必须是非空数组",
            )
        compositions.append((keyword, variants))

    if len(compositions) > 1:
        raise _claude_native_schema_compatibility_error(
            path,
            "不能同时使用多个 anyOf、oneOf 或 allOf 组合约束",
        )
    if compositions and type_value is not None:
        raise _claude_native_schema_compatibility_error(
            path,
            "type 不能与 anyOf、oneOf 或 allOf 并列使用",
        )

    if compositions:
        keyword, variants = compositions[0]
        # Anthropic's subset represents oneOf through anyOf; allOf remains
        # allOf.  This follows the official transform rather than forwarding
        # OpenAI's oneOf keyword to /v1/messages.
        target_keyword = "anyOf" if keyword == "oneOf" else keyword
        strict_schema[target_keyword] = [
            _normalize_claude_native_output_schema(
                variant,
                f"{path}.{keyword}[{index}]",
                preserve_pattern=preserve_pattern,
            )
            for index, variant in enumerate(variants)
        ]
    else:
        if not isinstance(type_value, str) or type_value not in _CLAUDE_NATIVE_SCHEMA_SUPPORTED_TYPES:
            raise _claude_native_schema_compatibility_error(
                f"{path}.type",
                "必须是 Anthropic 原生结构化输出支持的 schema 类型",
            )
        strict_schema["type"] = type_value

    if "enum" in source:
        enum = source.pop("enum")
        if isinstance(enum, list):
            for index, value in enumerate(enum):
                _claude_native_schema_hint_value(value, f"{path}.enum[{index}]")
            strict_schema["enum"] = deepcopy(enum)
        else:
            # A non-array enum is not valid JSON Schema, but retaining its
            # textual constraint is safer than emitting it as a native field.
            source["enum"] = enum

    description = source.pop("description", None)
    if description is not None and not isinstance(description, str):
        raise _claude_native_schema_compatibility_error(
            f"{path}.description",
            "description 必须是字符串",
        )
    if description is not None:
        strict_schema["description"] = description

    title = source.pop("title", None)
    if title is not None and not isinstance(title, str):
        raise _claude_native_schema_compatibility_error(
            f"{path}.title",
            "title 必须是字符串",
        )
    if title is not None:
        strict_schema["title"] = title

    if type_value == "object":
        properties = source.pop("properties", {})
        if not isinstance(properties, dict):
            raise _claude_native_schema_compatibility_error(
                f"{path}.properties",
                "properties 必须是对象",
            )
        strict_properties = {}
        strict_schema["properties"] = strict_properties
        for name, property_schema in properties.items():
            if not isinstance(name, str):
                raise _claude_native_schema_compatibility_error(
                    f"{path}.properties",
                    "属性名称必须是字符串",
                )
            strict_properties[name] = _normalize_claude_native_output_schema(
                property_schema,
                f"{path}.properties[{name!r}]",
                preserve_pattern=preserve_pattern,
            )

        # Anthropic requires strict object shapes.  This deliberately replaces
        # an OpenAI/default additionalProperties setting only in the native
        # payload; the original response_format remains untouched.
        source.pop("additionalProperties", None)
        strict_schema["additionalProperties"] = False

        if "required" in source:
            required = source.pop("required")
            if not isinstance(required, list):
                raise _claude_native_schema_compatibility_error(
                    f"{path}.required",
                    "required 必须是属性名称数组",
                )
            normalized_required = []
            seen_required = set()
            for index, name in enumerate(required):
                if not isinstance(name, str) or name not in properties:
                    raise _claude_native_schema_compatibility_error(
                        f"{path}.required[{index}]",
                        "required 只能引用当前 properties 中的属性名称",
                    )
                # JSON Schema requires unique required names; de-duplication
                # preserves its meaning while keeping the native schema valid.
                if name not in seen_required:
                    normalized_required.append(name)
                    seen_required.add(name)
            strict_schema["required"] = normalized_required

    elif type_value == "array":
        if "items" in source:
            items = source.pop("items")
            if isinstance(items, dict):
                strict_schema["items"] = _normalize_claude_native_output_schema(
                    items,
                    f"{path}.items",
                    preserve_pattern=preserve_pattern,
                )
            elif items is not None:
                raise _claude_native_schema_compatibility_error(
                    f"{path}.items",
                    "items 必须是一个 schema 对象",
                )

        if "minItems" in source:
            min_items = source.pop("minItems")
            if isinstance(min_items, int) and not isinstance(min_items, bool) and min_items in {0, 1}:
                strict_schema["minItems"] = min_items
            else:
                source["minItems"] = min_items

    elif type_value == "string":
        pattern = source.pop("pattern", None)
        if preserve_pattern and pattern is not None:
            if not isinstance(pattern, str):
                raise _claude_native_schema_compatibility_error(
                    f"{path}.pattern",
                    "pattern 必须是字符串",
                )
            # The selected dialogue-ledger contract uses a simple, anchored
            # regex to keep increment markers paired.  Anthropic documents
            # support for this regex subset; retain it only when the caller
            # has an explicit native structured-output capability declaration.
            strict_schema["pattern"] = pattern
        elif pattern is not None:
            source["pattern"] = pattern
        if "format" in source:
            string_format = source.pop("format")
            if (
                isinstance(string_format, str)
                and string_format in _CLAUDE_NATIVE_SCHEMA_SUPPORTED_STRING_FORMATS
            ):
                strict_schema["format"] = string_format
            else:
                source["format"] = string_format

    # All unrecognised JSON-Schema keywords (minimum, maximum, pattern,
    # maxLength, maxItems, and so on) become one model-readable instruction,
    # exactly as the official SDK does, rather than leaking into the native
    # schema subset.
    if source:
        strict_schema["description"] = _claude_native_schema_append_unsupported_description(
            strict_schema.get("description"),
            source,
            path,
        )
    return strict_schema


def normalize_claude_native_output_schema(schema, *, preserve_pattern=False):
    """Return a fresh Anthropic-native projection of one JSON-schema object.

    This pure helper is deliberately called only while constructing
    ``output_config.format.schema`` for native Messages.  It has no effect on
    OpenAI-compatible payloads, Gemini payloads, or the caller's original
    ``response_format`` used for local validation.
    """

    return _normalize_claude_native_output_schema(
        schema,
        "$",
        preserve_pattern=preserve_pattern,
    )


class AggregateAIAPIPayloadsMixin:
    GEMINI_THINKING_OPTION_KEYS = (
        "gemini_thinking_level",
        "gemini_thinking_budget",
        "gemini_include_thoughts",
    )
    GEMINI_SAFETY_OPTION_KEYS = (
        "gemini_safety_settings",
        "_gemini_safety_settings",
        "safety_settings",
        "safetySettings",
    )
    # Task profiles describe product behavior, not an end user's selected
    # model capability.  Do not let their old fixed thinking controls shadow
    # a provider's explicit payload_overrides or a caller's request.  The
    # provider and caller values are merged separately below and retain their
    # normal precedence.
    TASK_REASONING_DEFAULT_KEYS = frozenset(
        {
            "reasoning_effort",
            "thinking",
            "enable_thinking",
            "thinking_budget",
            "gemini_thinking_level",
            "gemini_thinking_budget",
            "gemini_include_thoughts",
        }
    )
    # These names are request controls, not endpoint/model capabilities.  A
    # provider's declared output capability stays on the provider record (for
    # example ``model_max_output_tokens``), where the protocol-specific layer
    # can use it as a cap.  They must never be copied from a static
    # ``payload_overrides`` preset over a request-derived delivery budget.
    DYNAMIC_OUTPUT_BUDGET_PAYLOAD_KEYS = frozenset(
        {
            "max_tokens",
            "max_completion_tokens",
            "max_output_tokens",
        }
    )
    DYNAMIC_REASONING_PAYLOAD_KEYS = frozenset(
        {
            "reasoning",
            "reasoning_effort",
            "thinking",
            "thinking_config",
            "thinking_budget",
            "budget_tokens",
            "enable_thinking",
            "gemini_thinking_level",
            "gemini_thinking_budget",
            "gemini_include_thoughts",
            "claude_native_thinking_profile",
            "claude_native_thinking_budget",
            "claude_native_adaptive_effort",
        }
    )
    # Set only after the AI-chat bridge has validated a canonical choice
    # against the exact provider/protocol/model capability.  Family adapters
    # consume this private marker before transport; it is never upstream JSON.
    USER_REASONING_SELECTION_MARKER = "_user_reasoning_selection"
    _CLAUDE_SHARED_OUTPUT_HEADROOM_MARKER = "_claude_shared_output_headroom_task"
    _CLAUDE_NATIVE_SHARED_OUTPUT_CEILING_PLANNED = "_claude_native_shared_output_ceiling_planned"

    @staticmethod
    def provider_requires_api_key(provider):
        provider = provider if isinstance(provider, dict) else {}
        return provider.get("requires_api_key") is not False

    def is_google_gemini_provider(self, provider):
        base_url = str(provider.get("base_url", "") or "").strip().lower()
        return "generativelanguage.googleapis.com" in base_url

    def should_send_gemini_openai_extra_body_thinking(self, provider):
        base_url = str(provider.get("base_url", "") or "").strip().lower()
        if self.is_google_gemini_provider(provider):
            return True
        if provider.get("gemini_thinking_transport") == "google_extra_body":
            return True
        return "service.invalid" in base_url

    def should_use_gemini_native(self, provider, model):
        return bool(
            resolve_ai_model_adapter(model, provider)
            == AI_PROTOCOL_GEMINI_GENERATE_CONTENT
            and self.get_gemini_native_base_url(provider)
        )

    @staticmethod
    def _claude_native_capability_enabled(value):
        """Return whether one explicitly declared model capability is enabled."""

        if isinstance(value, bool):
            return value
        if isinstance(value, dict):
            for key in ("enabled", "native_messages", "claude_native_messages"):
                if key in value:
                    return AggregateAIAPIPayloadsMixin._claude_native_capability_enabled(value.get(key))
            return False
        return str(value or "").strip().lower() in {"1", "true", "yes", "on", "enabled"}

    @classmethod
    def _provider_claude_native_messages_enabled(cls, provider, model):
        """Read the provider's Anthropic Messages route capability.

        ``/v1/messages`` is a different protocol from OpenAI Chat
        Completions.  A first-party/provider-wide declaration means that this
        provider implements Anthropic's route for its Claude family; an exact
        model entry may still override that declaration.  Providers without
        either declaration remain on their existing transport, so a model
        name alone never invents a third-party ``/messages`` capability.

        This is local routing metadata only; it is never forwarded upstream.
        """

        provider = provider if isinstance(provider, dict) else {}
        target = str(normalize_ai_model_alias(model) or "").strip().lower()
        if not target:
            return False
        declared = provider.get("claude_native_messages_models")
        if isinstance(declared, dict):
            for candidate, capability in declared.items():
                candidate_key = str(normalize_ai_model_alias(candidate) or "").strip().lower()
                if candidate_key == target:
                    return cls._claude_native_capability_enabled(capability)
        if isinstance(declared, str):
            declared = re.split(r"[,;，；\n]+", declared)
        if isinstance(declared, (list, tuple, set)):
            if any(
                str(normalize_ai_model_alias(candidate) or "").strip().lower() == target
                for candidate in declared
            ):
                return True
        return cls._claude_native_capability_enabled(
            provider.get("claude_native_messages")
        )

    def should_use_claude_native(self, provider, model):
        """Whether this Claude request may use native Anthropic Messages.

        Both the model family and the provider's Messages route must be
        declared.  The official provider can therefore route every current or
        future Claude alias natively, while GPT/Gemini/Qwen and undeclared
        third-party gateways remain isolated on their own adapters.
        """

        provider = provider if isinstance(provider, dict) else {}
        protocol = resolve_ai_model_adapter(model, provider)
        family_adapters = (
            provider.get("family_adapters") or provider.get("family_protocols") or {}
            if isinstance(provider, dict)
            else {}
        )
        declared_by_protocol = (
            normalize_ai_protocol((provider or {}).get("api_type"))
            == AI_PROTOCOL_ANTHROPIC_MESSAGES
            or (
                isinstance(family_adapters, dict)
                and normalize_ai_protocol(family_adapters.get("claude"))
                == AI_PROTOCOL_ANTHROPIC_MESSAGES
            )
        )
        return bool(
            protocol == AI_PROTOCOL_ANTHROPIC_MESSAGES
            and (
                declared_by_protocol
                or self._provider_claude_native_messages_enabled(provider, model)
            )
            and self.get_claude_native_messages_endpoint(provider)
        )

    def should_omit_claude_compatible_response_format(self, provider, model, task_kind=""):
        """Whether one declared compatible gateway cannot enforce Claude schemas.

        QuantumNous/new-api's public OpenAI-to-Claude converter currently
        reads the Chat request's model, tokens, sampling, tools and thinking,
        but not ``ResponseFormat``.  The official ShuYing gateway uses that
        compatible ingress for Claude, so forwarding a selected dialogue
        ledger's OpenAI schema would falsely imply an upstream guarantee (and
        can be rejected by stricter gateway deployments).  Keep this narrowly
        capability-gated: absent or true metadata preserves a provider's
        normal OpenAI structured-output behavior.

        Source: https://github.com/QuantumNous/new-api/blob/main/relaykit/relayconvert/internal/oai_chat/to_claude_messages_req.go
        """

        if str(task_kind or "").strip() != "selected_dialogue_narration_generation":
            return False
        provider = provider if isinstance(provider, dict) else {}
        if not is_claude_model(model, provider):
            return False
        family_adapters = provider.get("family_adapters") or provider.get("family_protocols") or {}
        if not isinstance(family_adapters, dict):
            return False
        adapter = normalize_ai_protocol(family_adapters.get("claude"))
        if adapter != AI_PROTOCOL_CLAUDE_COMPATIBLE_CHAT:
            return False
        # False is an explicit, audited capability declaration.  Missing or
        # truthy values must never disable a third-party provider's schema.
        return provider.get("claude_compatible_structured_outputs") is False

    def uses_claude_compatible_model_managed_reasoning(self, provider, model):
        """Whether this exact Claude-compatible route delegates thought to its model.

        This is an audited transport capability, not a Claude model-name
        inference.  The named compatible adapter is important: a generic
        OpenAI-compatible endpoint must never acquire Claude-specific shared
        output planning merely because a caller selected a Claude-looking
        model ID.
        """

        provider = provider if isinstance(provider, dict) else {}
        return bool(
            is_claude_model(model, provider)
            and provider.get("claude_compatible_model_managed_reasoning") is True
            and resolve_ai_model_adapter(model, provider)
            == AI_PROTOCOL_OPENAI_COMPATIBLE
        )

    def has_claude_model_managed_shared_output_ceiling(self, provider, model):
        """Whether Claude reasoning and visible output share this wire ceiling.

        Native Messages always has the documented shared ``max_tokens``
        contract.  A compatible route is included only after the provider has
        explicitly declared the same model-managed behavior.  All other
        provider/model pairs retain their existing request shape.
        """

        return bool(
            self.needs_claude_native_required_max_tokens(provider, model)
            or self.uses_claude_compatible_model_managed_reasoning(provider, model)
        )

    @classmethod
    def strip_claude_compatible_model_managed_reasoning_controls(cls, payload):
        """Remove client-owned thought controls from one compatible wire body.

        The compatible route may automatically reason, but it must not receive
        a native ``thinking`` object, a fixed ``budget_tokens`` value, or an
        OpenAI ``reasoning_effort`` setting.  Inspect only request-control
        locations; JSON schemas and message content are data, not transport
        controls, and must remain untouched.
        """

        result = dict(payload or {})
        for key in cls.DYNAMIC_REASONING_PAYLOAD_KEYS:
            result.pop(key, None)
        for body_key in ("extra_body", "vendor", "body", "request_body"):
            if body_key in result:
                result[body_key] = cls._without_dynamic_reasoning_payload_controls(
                    result.get(body_key)
                )
        return result

    @classmethod
    def _claude_compatible_model_managed_payload_is_automatic(cls, payload):
        """Return whether an observation came from an automatic wire shape."""

        payload = payload if isinstance(payload, dict) else {}
        if any(key in payload for key in cls.DYNAMIC_REASONING_PAYLOAD_KEYS):
            return False
        for body_key in ("extra_body", "vendor", "body", "request_body"):
            body = payload.get(body_key)
            if cls._without_dynamic_reasoning_payload_controls(body) != body:
                return False
        return True

    def _claude_native_profile_cache_key(self, provider, model):
        provider = provider if isinstance(provider, dict) else {}
        endpoint_getter = getattr(self, "get_claude_native_messages_endpoint", None)
        endpoint = endpoint_getter(provider) if callable(endpoint_getter) else ""
        if not endpoint:
            endpoint = (
                provider.get("claude_native_base_url")
                or provider.get("base_url")
                or ""
            )
        return (
            str(endpoint or "").strip().rstrip("/").lower(),
            str(model or "").strip().lower(),
        )

    def claude_native_thinking_profile(self, provider, model):
        """Return a learned native-thinking profile for this provider/model.

        Anthropic's Messages schema makes ``thinking`` optional.  Do not add a
        client-side on/off switch or a fixed reserve by default: an omitted
        field leaves the exact provider/model in control of its own reasoning
        policy and preserves the request-derived visible-output budget.
        Fable/Mythos routes are model-managed adaptive by default, so the
        request omits ``thinking`` and must not inherit legacy manual budgets
        unless the provider declares a concrete manual-enabled minimum for the
        exact endpoint/model.  For ordinary Claude variants, a
        transport-proven learned profile wins over static provider defaults so
        a pre-generation compatibility rejection is not repeated.
        """

        provider = provider if isinstance(provider, dict) else {}
        profiles = getattr(self, "_claude_native_thinking_profiles", None)
        if not isinstance(profiles, dict):
            profiles = {}
            self._claude_native_thinking_profiles = profiles
        cache_key = self._claude_native_profile_cache_key(provider, model)
        configured_profile = self.claude_native_configured_thinking_profile(
            provider,
            model,
        )
        if (
            configured_profile == "manual_enabled"
            and self.claude_native_manual_thinking_minimum_budget_tokens(
                provider,
                model,
            )
            > 0
        ):
            return "manual_enabled"
        if self.is_claude_default_adaptive_model(model):
            profiles.pop(cache_key, None)
            return "provider_default"
        learned = str(profiles.get(cache_key) or "").strip().lower()
        if learned in {"provider_default", "disabled", "manual_enabled", "adaptive"}:
            return learned
        persisted_reader = getattr(
            self,
            "get_persisted_claude_native_thinking_profile",
            None,
        )
        if callable(persisted_reader):
            learned = str(persisted_reader(provider, model) or "").strip().lower()
            if learned in {"provider_default", "disabled", "manual_enabled", "adaptive"}:
                profiles[cache_key] = learned
                return learned

        target = str(normalize_ai_model_alias(model) or "").strip().lower()
        declared = provider.get("claude_native_messages_models")
        if isinstance(declared, dict):
            for candidate, capability in declared.items():
                candidate_key = str(normalize_ai_model_alias(candidate) or "").strip().lower()
                if candidate_key != target or not isinstance(capability, dict):
                    continue
                configured = str(capability.get("thinking_profile") or "").strip().lower()
                if configured in {"disabled", "manual_enabled", "adaptive"}:
                    return configured
                break
        if configured_profile in {"disabled", "manual_enabled", "adaptive"}:
            return configured_profile
        return "provider_default"

    def claude_native_configured_thinking_profile(self, provider, model):
        """Return only an explicit provider/model thinking profile."""

        provider = provider if isinstance(provider, dict) else {}
        target = str(normalize_ai_model_alias(model) or "").strip().lower()
        declared = provider.get("claude_native_messages_models")
        if isinstance(declared, dict):
            for candidate, capability in declared.items():
                candidate_key = str(normalize_ai_model_alias(candidate) or "").strip().lower()
                if candidate_key != target or not isinstance(capability, dict):
                    continue
                configured = str(capability.get("thinking_profile") or "").strip().lower()
                if configured in {"disabled", "manual_enabled", "adaptive"}:
                    return configured
                break
        configured = str(provider.get("claude_native_thinking_profile") or "").strip().lower()
        if configured in {"disabled", "manual_enabled", "adaptive"}:
            return configured
        return ""

    @staticmethod
    def _claude_native_capability_manual_thinking_minimum_budget(capability):
        """Read an explicitly declared enabled-thinking minimum, if present."""

        if not isinstance(capability, dict):
            return 0
        candidates = [
            capability.get("manual_enabled_min_budget_tokens"),
            capability.get("manual_thinking_minimum_budget_tokens"),
        ]
        capabilities = capability.get("capabilities")
        thinking = capabilities.get("thinking") if isinstance(capabilities, dict) else None
        manual_enabled = (
            thinking.get("manual_enabled") if isinstance(thinking, dict) else None
        )
        if isinstance(manual_enabled, dict):
            candidates.extend(
                (
                    manual_enabled.get("minimum_budget_tokens"),
                    manual_enabled.get("min_budget_tokens"),
                )
            )
        for value in candidates:
            if isinstance(value, bool):
                continue
            try:
                minimum = int(value)
            except (TypeError, ValueError):
                continue
            if minimum > 0:
                return minimum
        return 0

    def claude_native_declared_manual_thinking_minimum_budget_tokens(
        self,
        provider,
        model,
    ):
        """Resolve an explicit provider/model protocol capability, never a guess."""

        provider = provider if isinstance(provider, dict) else {}
        target = str(normalize_ai_model_alias(model) or "").strip().lower()
        declared = provider.get("claude_native_messages_models")
        if target and isinstance(declared, dict):
            for candidate, capability in declared.items():
                candidate_key = str(
                    normalize_ai_model_alias(candidate) or ""
                ).strip().lower()
                if candidate_key == target:
                    minimum = self._claude_native_capability_manual_thinking_minimum_budget(
                        capability
                    )
                    if minimum > 0:
                        return minimum
                    break
        return self._claude_native_capability_manual_thinking_minimum_budget(provider)

    def claude_native_manual_thinking_minimum_budget_tokens(self, provider, model):
        """Return a verified or explicitly declared manual-thinking minimum.

        Native ``enabled`` requests are legal only when this exact
        endpoint/model has supplied a concrete lower bound.  In particular,
        this intentionally has no product-name fallback or application-wide
        number: a gateway compatibility message or capability declaration owns
        the value.
        """

        cache_key = self._claude_native_profile_cache_key(provider, model)
        learned = getattr(self, "_claude_native_manual_thinking_minimum_budgets", None)
        if isinstance(learned, dict):
            value = self._claude_native_positive_integer(learned.get(cache_key))
            if value > 0:
                return value
        persisted_reader = getattr(
            self,
            "get_persisted_claude_native_manual_thinking_minimum_budget_tokens",
            None,
        )
        if callable(persisted_reader):
            value = self._claude_native_positive_integer(
                persisted_reader(provider, model)
            )
            if value > 0:
                if not isinstance(learned, dict):
                    learned = {}
                    self._claude_native_manual_thinking_minimum_budgets = learned
                learned[cache_key] = value
                return value
        return self.claude_native_declared_manual_thinking_minimum_budget_tokens(
            provider,
            model,
        )

    def claude_native_model_managed_thinking_profile(self, provider, model):
        """Keep model-managed tasks on the resolved provider/model policy.

        In particular, title identification must not inherit a legacy manual
        profile that would append Anthropic's fixed protocol-minimum reserve.
        This task is deliberately model-managed across providers: omit native
        ``thinking`` and let the selected model decide.  Explicit profiles
        remain available to ordinary non-title requests.
        """

        return "provider_default"

    @staticmethod
    def is_claude_default_adaptive_model(model):
        """Whether this Claude line defaults to Anthropic-managed adaptive thinking.

        Anthropic's Fable/Mythos migration path makes adaptive thinking the
        model default; callers should omit the native ``thinking`` field while
        still giving the request one shared max_tokens ceiling for hidden
        reasoning and visible text.  Keep it model-name scoped so ordinary
        Claude aliases retain their learned/default profile, while every
        Fable/Mythos route gets one consistent shared-output plan.
        """

        tokens = {
            part
            for part in re.split(r"[^a-z0-9]+", str(model or "").strip().lower())
            if part
        }
        return bool(tokens.intersection({"fable", "mythos"}))

    @staticmethod
    def _claude_native_declared_disabled_thinking_support(value):
        """Read an explicit provider/model disabled-thinking capability."""

        if not isinstance(value, dict):
            return None
        direct_keys = (
            "thinking_disabled",
            "disabled_thinking",
            "supports_disabled_thinking",
            "thinking_disabled_supported",
        )
        for key in direct_keys:
            if key in value:
                return AggregateAIAPIPayloadsMixin._claude_native_capability_enabled(
                    value.get(key)
                )
        capabilities = value.get("capabilities")
        if not isinstance(capabilities, dict):
            capabilities = value
        thinking = capabilities.get("thinking") if isinstance(capabilities, dict) else None
        if not isinstance(thinking, dict):
            return None
        for key in (
            "disabled",
            "disable",
            "supports_disabled",
            "disabled_supported",
            "can_disable",
        ):
            if key in thinking:
                return AggregateAIAPIPayloadsMixin._claude_native_capability_enabled(
                    thinking.get(key)
                )
        modes = thinking.get("modes") or thinking.get("types")
        if isinstance(modes, str):
            modes = re.split(r"[,;，；\s]+", modes)
        if isinstance(modes, (list, tuple, set)):
            normalized = {
                str(item or "").strip().lower()
                for item in modes
                if str(item or "").strip()
            }
            if "disabled" in normalized:
                return True
        return None

    @staticmethod
    def _claude_native_official_model_supports_disabled_thinking(model):
        """Apply only Anthropic's documented model-line disabled capability."""

        tokens = re.findall(r"[a-z]+|\d+", str(model or "").lower())
        if "claude" not in tokens and "anthropic" not in tokens:
            return False
        if any(token in {"fable", "mythos"} for token in tokens):
            return False
        for index, token in enumerate(tokens):
            if token not in {"opus", "sonnet"}:
                continue
            versions = [int(item) for item in tokens[index + 1 :] if item.isdigit()]
            return bool(versions and versions[0] >= 5)
        return False

    def claude_native_supports_disabled_thinking(self, provider, model):
        """Whether this exact native Claude request can send thinking=disabled.

        Anthropic documents disabled thinking for Claude Opus 5 and Sonnet 5,
        while Fable/Mythos reject it.  Prefer exact provider/model capability
        metadata when present; otherwise use only that official model-line rule.
        """

        provider = provider if isinstance(provider, dict) else {}
        target = str(normalize_ai_model_alias(model) or "").strip().lower()
        declared = provider.get("claude_native_messages_models")
        if target and isinstance(declared, dict):
            for candidate, capability in declared.items():
                candidate_key = str(
                    normalize_ai_model_alias(candidate) or ""
                ).strip().lower()
                if candidate_key != target:
                    continue
                support = self._claude_native_declared_disabled_thinking_support(
                    capability
                )
                if support is not None:
                    return bool(support)
                break
        support = self._claude_native_declared_disabled_thinking_support(provider)
        if support is not None:
            return bool(support)
        return self._claude_native_official_model_supports_disabled_thinking(model)

    def claude_dialogue_ledger_should_disable_native_thinking(self, provider, model, task_kind):
        """Structured dialogue JSON should disable native thinking when legal."""

        return bool(
            self.claude_native_task_thinking_scope(task_kind) == "dialogue_ledger"
            and self.needs_claude_native_required_max_tokens(provider, model)
            and self.claude_native_supports_disabled_thinking(provider, model)
        )

    @staticmethod
    def _claude_native_no_contract_floor_tokens(context_tokens, task_kind=""):
        """Return a request-shaped floor for native Claude calls with no contract.

        Anthropic Messages makes ``max_tokens`` required, so the gateway must
        synthesize a positive output ceiling when a caller is an open-ended
        chat/utility route and has not supplied a length contract.  A literal
        ``source_chars * 2`` ceiling works for long prompts but collapses a
        valid short request such as "你好" into a single-digit shared output
        budget.  This floor stays dynamic: it grows from the current native
        request context and uses a smaller curve for exact probe-style tasks.
        """

        try:
            context = max(int(context_tokens or 0), 1)
        except (TypeError, ValueError):
            context = 1
        task = str(task_kind or "").strip().lower()
        probe_like = any(
            marker in task
            for marker in ("probe", "health", "connection_verification")
        )
        scale = 96 if probe_like else 192
        base = 192 if probe_like else 384
        return base + int(math.ceil(math.sqrt(context) * scale))

    @staticmethod
    def _claude_native_initial_reasoning_reserve_from_counts(
        context_tokens,
        visible_tokens,
    ):
        visible = AggregateAIAPIPayloadsMixin._claude_native_positive_integer(
            visible_tokens
        )
        if visible <= 0:
            return 0
        try:
            context = max(int(context_tokens or 0), 1)
        except (TypeError, ValueError):
            context = 1
        short_context_floor = int(math.ceil(math.sqrt(context * visible)))
        adaptive_delivery_floor = max(visible * 4, short_context_floor * 2)
        if context <= visible:
            return adaptive_delivery_floor
        product = context * visible
        geometric_headroom = math.isqrt(product)
        if geometric_headroom * geometric_headroom < product:
            geometric_headroom += 1
        context_floor = context
        return max(
            adaptive_delivery_floor,
            geometric_headroom * 2,
            context_floor,
            short_context_floor,
        )

    @staticmethod
    def _claude_native_dialogue_ledger_initial_reasoning_reserve_from_counts(
        context_tokens,
        visible_tokens,
    ):
        """Derive Claude dialogue-ledger headroom from the live request shape.

        Dialogue ledgers contain long protected source material but return only
        the writable narration JSON.  A fixed visible multiplier underbudgets
        long contexts, while a linear prompt-context reserve turns customer
        evidence into an oversized output ceiling.  Use a sublinear context
        term so the first-pass shared ceiling changes with the actual ledger
        prompt and visible contract without becoming a model-name bucket or
        static reserve.
        """

        visible = AggregateAIAPIPayloadsMixin._claude_native_positive_integer(
            visible_tokens
        )
        if visible <= 0:
            return 0
        try:
            context = max(int(context_tokens or 0), 1)
        except (TypeError, ValueError):
            context = 1
        return visible + int(math.ceil(math.sqrt(context * visible)))

    @staticmethod
    def _bounded_claude_compatible_initial_reasoning_reserve(
        reserve_tokens,
        visible_tokens,
    ):
        visible = AggregateAIAPIPayloadsMixin._claude_native_positive_integer(
            visible_tokens
        )
        reserve = AggregateAIAPIPayloadsMixin._claude_native_positive_integer(
            reserve_tokens
        )
        if visible <= 0 or reserve <= 0:
            return 0
        # Compatible Claude routes do not expose native thinking controls.  The
        # first request still needs shared headroom, but a long input prompt
        # must not become an unbounded output ceiling.  A later provider usage
        # observation is handled separately and can exceed this first-pass
        # estimate.  Compress by the current visible/reserve shape only; no
        # static token bucket or model-name tier is introduced here.
        geometric = int(math.ceil(math.sqrt(reserve * visible)))
        compressed = int(math.ceil((geometric + visible) / 2.0))
        if compressed >= reserve:
            return reserve
        return max(visible, compressed)


    @staticmethod
    def _gateway_task_kind_from_options(options):
        """Resolve task semantics without mutating caller overrides."""

        options = options if isinstance(options, dict) else {}
        direct = str(options.get("_gateway_task_kind") or "").strip()
        if direct:
            return direct
        for key in ("task_kind", "ai_task_kind", "_ai_task_kind"):
            value = normalize_ai_task_kind(options.get(key))
            if value:
                return value
        profile = options.get("task_profile")
        if profile is None:
            profile = options.get("_task_profile")
        if isinstance(profile, dict):
            return normalize_ai_task_kind(profile.get("kind") or profile.get("task_kind"))
        return normalize_ai_task_kind(profile)

    def should_apply_claude_model_managed_shared_output_headroom(
        self,
        provider,
        model,
        task_kind="",
    ):
        """Whether the final Claude wire ceiling must include thinking headroom."""

        if not is_claude_model(model, provider):
            return False
        if not self.has_claude_model_managed_shared_output_ceiling(provider, model):
            return False
        # Document retrieval already bounds the evidence and the caller sets a
        # request-derived visible budget.  Do not expand that budget with the
        # generic chat headroom curve; native adaptive Claude still remains
        # enabled, but shares the bounded ceiling.
        if str(task_kind or "").strip().lower() == "model_official_document_agent":
            return False
        if (
            self.claude_native_configured_thinking_profile(provider, model) == "manual_enabled"
            and self.claude_native_manual_thinking_minimum_budget_tokens(provider, model) > 0
        ):
            return False
        if self.claude_dialogue_ledger_should_disable_native_thinking(
            provider,
            model,
            task_kind,
        ):
            return False
        if self.is_claude_model_managed_shared_output_task(task_kind):
            return True
        if self.is_claude_default_adaptive_model(model):
            return True
        return self.claude_native_thinking_profile(provider, model) == "adaptive"

    def remember_claude_native_thinking_profile(
        self,
        provider,
        model,
        profile,
        *,
        persist=False,
        manual_enabled_min_budget_tokens=None,
    ):
        profile = str(profile or "").strip().lower()
        if profile not in {"provider_default", "disabled", "manual_enabled", "adaptive"}:
            return
        minimum = self._claude_native_positive_integer(
            manual_enabled_min_budget_tokens
        )
        if profile == "manual_enabled" and minimum <= 0:
            minimum = self.claude_native_manual_thinking_minimum_budget_tokens(
                provider,
                model,
            )
        profiles = getattr(self, "_claude_native_thinking_profiles", None)
        if not isinstance(profiles, dict):
            profiles = {}
            self._claude_native_thinking_profiles = profiles
        cache_key = self._claude_native_profile_cache_key(provider, model)
        profiles[cache_key] = profile
        manual_budgets = getattr(self, "_claude_native_manual_thinking_minimum_budgets", None)
        if not isinstance(manual_budgets, dict):
            manual_budgets = {}
            self._claude_native_manual_thinking_minimum_budgets = manual_budgets
        if profile == "manual_enabled" and minimum > 0:
            manual_budgets[cache_key] = minimum
        else:
            manual_budgets.pop(cache_key, None)
        if persist:
            persistent_writer = getattr(
                self,
                "persist_claude_native_thinking_profile",
                None,
            )
            if callable(persistent_writer):
                persistent_writer(
                    provider,
                    model,
                    profile,
                    manual_enabled_min_budget_tokens=minimum,
                )

    @staticmethod
    def claude_native_task_thinking_scope(task_kind):
        task = str(task_kind or "").strip().lower()
        if task in {
            "selected_dialogue_narration_generation",
            "wash_dialogue_narration_generation",
        }:
            return "dialogue_ledger"
        # Compact identity calls leave the provider's thinking mode automatic,
        # but native Messages charges that automatic reasoning and visible JSON
        # to the same max_tokens ceiling.  Keep an observation isolated to the
        # precise product task so a title lookup can never alter a dialogue or
        # ordinary chat request for the same model.
        if task in {
            "rewrite_title_inference",
            "video_recognition_source_identity",
            "movie_rating",
            "movie_rating_lookup",
        }:
            return task
        if task in {
            "connection_probe_verification",
            "data_feedback_cloud_learning",
            "dialogue_review",
            "hot_rewrite_increment_ledger_patch",
            "hot_rewrite_length_underflow_local_patch",
            "hot_rewrite_narration_reuse_patch",
            "hot_rewrite_targeted_line_repair",
            "model_official_chat",
            "model_official_delivery_repair",
            "model_official_delivery_review",
            "selected_delivery_metrics_review",
            "selected_semantic_patch",
            "skill_dispatch",
            "style_memory_prompt_optimizer",
            "subtitle_audio_fusion",
            "subtitle_dialogue_marker",
            "subtitle_identity_visual",
            "subtitle_ocr_correction",
            "video_copywriting_asr_audio_calibration",
            "video_copywriting_humanization_review",
            "video_copywriting_metrics_review",
            "video_copywriting_recognition_batch",
            "video_recognition_script_quality_review",
            "voice_clone_punctuation",
            "wash_rewrite_metrics_review",
        }:
            return task
        if AggregateAIAPIPayloadsMixin.is_claude_model_managed_shared_output_task(task):
            if "opening" in task:
                return "script_supplement_opening"
            if "ending" in task:
                return "script_supplement_ending"
            if "video_recognition_script" in task or "video_copywriting" in task:
                return "video_script_delivery"
            if "two_in_one" in task:
                return "two_in_one_delivery"
            return "copywriting_delivery"
        return ""

    def claude_native_task_scoped_thinking_capability(self, provider, model, task_kind):
        """Resolve one non-leaking native-thinking capability for a task.

        A task cache uses the same endpoint + actual model identity as ordinary
        compatibility state, but lives in a separate scope.  That distinction
        lets a machine-assembled dialogue ledger reuse a proven workaround
        without altering a later ordinary chat request.
        """

        profile = self.claude_native_task_scoped_thinking_profile(task_kind, model)
        scope = self.claude_native_task_thinking_scope(task_kind)
        declared_profile = self.claude_native_configured_thinking_profile(provider, model)
        declared_minimum = self._claude_native_positive_integer(
            self.claude_native_manual_thinking_minimum_budget_tokens(
                provider,
                model,
            )
        )
        if (
            scope != "dialogue_ledger"
            and declared_profile == "manual_enabled"
            and declared_minimum > 0
        ):
            return {
                "scope": scope,
                "thinking_profile": "manual_enabled",
                "manual_enabled_min_budget_tokens": declared_minimum,
            }
        if not scope:
            return {
                "scope": "",
                "thinking_profile": profile,
                "manual_enabled_min_budget_tokens": 0,
            }
        cache_key = (self._claude_native_profile_cache_key(provider, model), scope)
        capabilities = getattr(self, "_claude_native_task_thinking_capabilities", None)
        if not isinstance(capabilities, dict):
            capabilities = {}
            self._claude_native_task_thinking_capabilities = capabilities
        if self.is_claude_default_adaptive_model(model):
            capabilities.pop(cache_key, None)
            return {
                "scope": scope,
                "thinking_profile": "provider_default",
                "manual_enabled_min_budget_tokens": 0,
            }
        # Dialogue-ledger generation has a task-local protocol shape.  Opus 5
        # and Sonnet 5 can legally disable native thinking for visible JSON;
        # Fable/Mythos cannot, so they stay provider-default with an automatic
        # shared ceiling.  Older app versions could persist a different
        # explicit profile under this scope.  Drop that in-memory entry and
        # skip the persisted reader so stale state cannot alter the request.
        if scope == "dialogue_ledger":
            capabilities.pop(cache_key, None)
            if self.claude_dialogue_ledger_should_disable_native_thinking(
                provider,
                model,
                task_kind,
            ):
                return {
                    "scope": scope,
                    "thinking_profile": "disabled",
                    "manual_enabled_min_budget_tokens": 0,
                }
            return {
                "scope": scope,
                "thinking_profile": "provider_default",
                "manual_enabled_min_budget_tokens": 0,
            }
        learned = capabilities.get(cache_key)
        if isinstance(learned, dict):
            learned_profile = str(learned.get("thinking_profile") or "").strip().lower()
            learned_minimum = self._claude_native_positive_integer(
                learned.get("manual_enabled_min_budget_tokens")
            )
            if learned_profile in {"provider_default", "disabled", "manual_enabled", "adaptive"} and (
                learned_profile != "manual_enabled" or learned_minimum > 0
            ):
                return {
                    "scope": scope,
                    "thinking_profile": learned_profile,
                    "manual_enabled_min_budget_tokens": learned_minimum,
                }
        persisted_reader = getattr(
            self,
            "get_persisted_claude_native_task_thinking_capability",
            None,
        )
        persisted = persisted_reader(provider, model, scope) if callable(persisted_reader) else None
        if isinstance(persisted, dict):
            persisted_profile = str(
                persisted.get("thinking_profile") or ""
            ).strip().lower()
            persisted_minimum = self._claude_native_positive_integer(
                persisted.get("manual_enabled_min_budget_tokens")
            )
            if persisted_profile in {"provider_default", "disabled", "manual_enabled", "adaptive"} and (
                persisted_profile != "manual_enabled" or persisted_minimum > 0
            ):
                capabilities[cache_key] = {
                    "thinking_profile": persisted_profile,
                    "manual_enabled_min_budget_tokens": persisted_minimum,
                }
                return {
                    "scope": scope,
                    "thinking_profile": persisted_profile,
                    "manual_enabled_min_budget_tokens": persisted_minimum,
                }
        return {
            "scope": scope,
            "thinking_profile": profile,
            "manual_enabled_min_budget_tokens": 0,
        }

    def remember_claude_native_task_scoped_thinking_capability(
        self,
        provider,
        model,
        task_kind,
        profile,
        *,
        manual_enabled_min_budget_tokens=None,
        persist=False,
    ):
        scope = self.claude_native_task_thinking_scope(task_kind)
        profile = str(profile or "").strip().lower()
        minimum = self._claude_native_positive_integer(
            manual_enabled_min_budget_tokens
        )
        if not scope or profile not in {
            "provider_default",
            "disabled",
            "manual_enabled",
            "adaptive",
        }:
            return
        if profile == "manual_enabled" and minimum <= 0:
            return
        capabilities = getattr(self, "_claude_native_task_thinking_capabilities", None)
        if not isinstance(capabilities, dict):
            capabilities = {}
            self._claude_native_task_thinking_capabilities = capabilities
        capabilities[(self._claude_native_profile_cache_key(provider, model), scope)] = {
            "thinking_profile": profile,
            "manual_enabled_min_budget_tokens": minimum,
        }
        if persist:
            persistent_writer = getattr(
                self,
                "persist_claude_native_task_thinking_capability",
                None,
            )
            if callable(persistent_writer):
                persistent_writer(
                    provider,
                    model,
                    scope,
                    profile,
                    manual_enabled_min_budget_tokens=minimum,
                )

    def claude_native_task_reasoning_reserve_tokens(self, provider, model, task_kind):
        """Return a prior observed lower-bound reserve for one task scope.

        This intentionally has no model-name or application default.  A value
        exists only when a completed Messages call for this endpoint/model and
        task scope exhausted its reported output ceiling before any visible
        text arrived.  Callers must still compare it with the current request's
        automatic reserve, because a stale lower bound is not proof that a
        larger prompt can use less shared output headroom.
        """

        scope = self.claude_native_task_thinking_scope(task_kind)
        if not scope:
            return 0
        cache_key = (self._claude_native_profile_cache_key(provider, model), scope)
        reserves = getattr(self, "_claude_native_task_reasoning_reserves", None)
        if not isinstance(reserves, dict):
            reserves = {}
            self._claude_native_task_reasoning_reserves = reserves
        value = self._claude_native_positive_integer(reserves.get(cache_key))
        if value > 0:
            return value
        reader = getattr(
            self,
            "get_persisted_claude_native_task_reasoning_reserve_tokens",
            None,
        )
        if not callable(reader):
            return 0
        value = self._claude_native_positive_integer(reader(provider, model, scope))
        if value > 0:
            reserves[cache_key] = value
        return value

    def claude_native_model_managed_initial_reasoning_reserve_tokens(
        self,
        provider,
        model,
        task_kind,
        messages,
        visible_tokens,
        *,
        system=None,
    ):
        """Derive first-pass native Claude headroom without a fixed reserve.

        Anthropic's Messages contract uses one ``max_tokens`` ceiling for both
        automatic reasoning and returned text.  Compact title/metadata tasks
        deliberately omit every thinking control, so their initial request
        still need room for both sides of that shared ceiling.  The reserve is
        built from the live visible-output contract and the *complete* native
        input context: all messages plus the top-level ``system`` content.
        The first-pass floor grows when either the source context or the
        requested visible delivery grows, without using a model-name token
        tier, a persisted configured quota, or a hard-coded thinking floor.

        A same-scope exhaustion observation may raise the next request's
        reserve, but it must not lower this helper's current request-derived
        estimate.  This helper never sends a ``thinking`` field and never
        triggers a replay.
        """

        if not self.should_apply_claude_model_managed_shared_output_headroom(
            provider,
            model,
            task_kind,
        ):
            return 0
        visible = self._claude_native_positive_integer(visible_tokens)
        if visible <= 0:
            return 0
        is_dialogue_ledger = (
            self.claude_native_task_thinking_scope(task_kind) == "dialogue_ledger"
        )
        context_tokens = self._claude_native_request_context_token_estimate(
            messages,
            system=system,
        )
        if is_dialogue_ledger:
            reserve = self._claude_native_dialogue_ledger_initial_reasoning_reserve_from_counts(
                context_tokens,
                visible,
            )
        else:
            reserve = self._claude_native_initial_reasoning_reserve_from_counts(
                context_tokens,
                visible,
            )
        if self.uses_claude_compatible_model_managed_reasoning(provider, model):
            reserve = self._bounded_claude_compatible_initial_reasoning_reserve(
                reserve,
                visible,
            )
        return reserve

    def remember_claude_native_task_reasoning_reserve_tokens(
        self,
        provider,
        model,
        task_kind,
        observed_reasoning_reserve_tokens,
        *,
        persist=False,
    ):
        """Remember only a provider-observed native task reserve."""

        scope = self.claude_native_task_thinking_scope(task_kind)
        reserve = self._claude_native_positive_integer(
            observed_reasoning_reserve_tokens
        )
        if not scope or reserve <= 0:
            return 0
        reserves = getattr(self, "_claude_native_task_reasoning_reserves", None)
        if not isinstance(reserves, dict):
            reserves = {}
            self._claude_native_task_reasoning_reserves = reserves
        reserves[(self._claude_native_profile_cache_key(provider, model), scope)] = reserve
        if persist:
            writer = getattr(
                self,
                "persist_claude_native_task_reasoning_reserve_tokens",
                None,
            )
            if callable(writer):
                try:
                    writer(provider, model, scope, reserve)
                except Exception:
                    # This is post-completion telemetry.  A sidecar failure
                    # must never cause another paid request.
                    pass
        return reserve

    def claude_native_adaptive_thinking_display(self, provider, model):
        """Return the known safe display mode for adaptive Claude thinking.

        Anthropic's native Messages contract accepts ``display="omitted"``
        for adaptive thinking.  A few compatible gateways have historically
        lagged that field, so remember a verified pre-generation rejection per
        provider/model and omit only this optional field on later calls.
        """

        capabilities = getattr(self, "_claude_native_adaptive_display_capabilities", None)
        if not isinstance(capabilities, dict):
            capabilities = {}
            self._claude_native_adaptive_display_capabilities = capabilities
        mode = capabilities.get(self._claude_native_profile_cache_key(provider, model), "omitted")
        return mode if mode in {"omitted", "none"} else "omitted"

    def remember_claude_native_adaptive_thinking_display_unsupported(self, provider, model):
        """Do not resend an adaptive ``thinking.display`` field this session."""

        capabilities = getattr(self, "_claude_native_adaptive_display_capabilities", None)
        if not isinstance(capabilities, dict):
            capabilities = {}
            self._claude_native_adaptive_display_capabilities = capabilities
        capabilities[self._claude_native_profile_cache_key(provider, model)] = "none"

    @staticmethod
    def claude_native_structured_output_mode_from_capability(capability):
        """Map the official ModelInfo capability fragment to a safe mode."""

        if not isinstance(capability, dict):
            return "unknown"
        capabilities = capability.get("capabilities")
        structured_outputs = (
            capabilities.get("structured_outputs")
            if isinstance(capabilities, dict)
            else None
        )
        supported = (
            structured_outputs.get("supported")
            if isinstance(structured_outputs, dict)
            else None
        )
        if supported is True:
            return "schema"
        if supported is False:
            return "plain"
        return "unknown"

    @staticmethod
    def claude_native_resolved_model_info_max_tokens(model_info, model):
        """Return ``ModelInfo.max_tokens`` for the requested Models alias.

        Anthropic's Models endpoint can resolve a requested alias to a
        concrete model ID.  The successful document is therefore scoped to
        the endpoint plus the *requested alias*, not only to a literal match
        between ``ModelInfo.id`` and the request string.  Requiring those two
        strings to be identical would discard official alias resolution and
        make the dynamic planner fall back to a guessed ceiling.

        A non-empty returned ID is still mandatory.  Malformed or partial
        documents remain unknown rather than becoming an invented limit.
        """

        if not isinstance(model_info, dict):
            return 0
        requested_model = str(model or "").strip()
        reported_model = model_info.get("id")
        if not requested_model or not isinstance(reported_model, str) or not reported_model.strip():
            return 0
        max_tokens = model_info.get("max_tokens")
        # Anthropic's ModelInfo serializes this as an integer.  Reject bools,
        # strings, and fractional values rather than coercing a proxy's
        # malformed response into an arbitrary hard limit.
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int):
            return 0
        return max(0, max_tokens)

    def remember_claude_native_model_info_max_tokens(self, provider, model, model_info):
        """Cache one successfully-read ModelInfo output ceiling.

        This cache is process-local and independent from the schema capability
        cache.  It is deliberately populated only by an actual Models lookup;
        provider settings and model-name heuristics never become a substitute
        for ``ModelInfo.max_tokens``.
        """

        max_tokens = self.claude_native_resolved_model_info_max_tokens(model_info, model)
        if max_tokens <= 0:
            return 0
        limits = getattr(self, "_claude_native_model_info_max_tokens", None)
        if not isinstance(limits, dict):
            limits = {}
            self._claude_native_model_info_max_tokens = limits
        # The cache key includes the native endpoint and requested alias.  A
        # Models response may resolve that alias to a different concrete ID,
        # so retain both values instead of treating the resolution as invalid.
        limits[self._claude_native_profile_cache_key(provider, model)] = {
            "requested_alias": str(model or "").strip(),
            "resolved_id": str(model_info.get("id")),
            "max_tokens": max_tokens,
        }
        return max_tokens

    def claude_native_known_model_info_max_tokens(self, provider, model):
        """Return a previously verified Models ceiling for this alias."""

        limits = getattr(self, "_claude_native_model_info_max_tokens", None)
        if not isinstance(limits, dict):
            return 0
        entry = limits.get(self._claude_native_profile_cache_key(provider, model))
        if not isinstance(entry, dict):
            return 0
        requested_alias = str(model or "").strip()
        # The endpoint/model cache key is normalized for ordinary capability
        # state.  Retain the original requested alias as a second guard so a
        # cached resolved ID cannot leak to another alias with the same folded
        # spelling.  v1 entries only existed when id == request, so preserve
        # that safe legacy read for a live process across the code update.
        cached_alias = entry.get("requested_alias")
        if cached_alias is not None:
            if cached_alias != requested_alias:
                return 0
        elif entry.get("id") != requested_alias:
            return 0
        value = entry.get("max_tokens")
        if isinstance(value, bool) or not isinstance(value, int):
            return 0
        return max(0, value)

    def validate_claude_native_model_info_max_tokens(self, native_payload, provider, model):
        """Stop before transport when a known Models ceiling rejects budget.

        No cap is guessed and this helper never performs a Models lookup.  A
        missing cache entry therefore leaves ordinary unstructured Messages
        requests exactly as they were, while a budget above an already-read
        resolved model ceiling stays a clear permanent local failure instead of a
        silent truncation of user-visible output.
        """

        if not isinstance(native_payload, dict):
            return
        known_limit = self.claude_native_known_model_info_max_tokens(provider, model)
        requested_budget = self._claude_native_positive_integer(
            native_payload.get("max_tokens")
        )
        if known_limit > 0 and requested_budget > known_limit:
            raise AIPermanentError(
                "当前 Claude 原生模型的已读取精确能力上限低于本次动态输出预算；"
                "已在发送前停止，不会静默缩短用户要求的正文。"
            )

    def claude_native_declared_structured_output_mode(self, provider, model):
        """Read an exact provider-model declaration without guessing aliases."""

        provider = provider if isinstance(provider, dict) else {}
        target = str(normalize_ai_model_alias(model) or "").strip().lower()
        declared = provider.get("claude_native_messages_models")
        if not target or not isinstance(declared, dict):
            return "unknown"
        for candidate, capability in declared.items():
            candidate_key = str(normalize_ai_model_alias(candidate) or "").strip().lower()
            if candidate_key == target:
                return self.claude_native_structured_output_mode_from_capability(capability)
        return "unknown"

    def claude_native_structured_output_mode(self, provider, model):
        """Return only a process-confirmed native structured-output mode.

        ``unknown`` is intentionally distinct from ``plain``.  An unverified
        capability declaration or a failed Models lookup must not poison the
        in-memory cache; the request-time resolver below can then discover a
        later explicit capability update.  Confirmed schema rejection and
        confirmed ModelInfo support are retained only for this app process.
        """

        capabilities = getattr(self, "_claude_native_structured_output_capabilities", None)
        if not isinstance(capabilities, dict):
            capabilities = {}
            self._claude_native_structured_output_capabilities = capabilities
        mode = capabilities.get(self._claude_native_profile_cache_key(provider, model), "unknown")
        # The first implementation stored ``False`` for a schema rejection.
        # Treat that in-memory value as the lossless native plain-text route if
        # an app instance stays alive across this code update.
        if mode is False:
            return "plain"
        # Older in-process state may contain the retired ``openai`` marker.
        # Treat it as native plain mode after this adapter separation update.
        if mode == "openai":
            return "plain"
        return mode if mode in {"schema", "plain", "unknown"} else "unknown"

    def resolve_claude_native_structured_output_mode(self, provider, model):
        """Choose schema only after an exact capability explicitly supports it.

        Anthropic's Models API exposes ``capabilities.structured_outputs`` for
        a concrete model.  This resolver treats a missing declaration, failed
        read-only lookup, malformed response, or an explicit ``false`` as the
        lossless native plain-JSON route.  It never falls through to OpenAI
        parameters and never caches a failed lookup as unsupported.
        """

        provider = provider if isinstance(provider, dict) else {}
        learned = self.claude_native_structured_output_mode(provider, model)
        if learned in {"schema", "plain"}:
            return learned

        declared = self.claude_native_declared_structured_output_mode(provider, model)
        if declared in {"schema", "plain"}:
            return declared

        # Only a provider that explicitly opts into the official Models API
        # gets a discovery request.  Third-party Messages adapters stay on the
        # same native endpoint but safely omit the optional schema field.
        if provider.get("claude_native_model_info") is not True:
            return "plain"
        reader = getattr(self, "get_claude_native_model_info", None)
        if not callable(reader):
            return "plain"
        try:
            model_info = reader(provider, model)
        except Exception:
            return "plain"
        self.remember_claude_native_model_info_max_tokens(
            provider,
            model,
            model_info,
        )
        discovered = self.claude_native_structured_output_mode_from_capability(model_info)
        if discovered == "schema":
            self.remember_claude_native_structured_output_supported(provider, model)
            return discovered
        if discovered == "plain":
            self.remember_claude_native_structured_output_unsupported(provider, model)
            return discovered
        return "plain"

    def claude_native_structured_output_is_unsupported(self, provider, model):
        """Whether native ``output_config.format`` is known unsupported."""

        return self.claude_native_structured_output_mode(provider, model) == "plain"

    def remember_claude_native_structured_output_supported(self, provider, model):
        """Cache a successful Models capability answer for this process only."""

        capabilities = getattr(self, "_claude_native_structured_output_capabilities", None)
        if not isinstance(capabilities, dict):
            capabilities = {}
            self._claude_native_structured_output_capabilities = capabilities
        capabilities[self._claude_native_profile_cache_key(provider, model)] = "schema"

    def remember_claude_native_structured_output_unsupported(self, provider, model):
        """Remember a confirmed native ``output_config.format`` rejection."""

        capabilities = getattr(self, "_claude_native_structured_output_capabilities", None)
        if not isinstance(capabilities, dict):
            capabilities = {}
            self._claude_native_structured_output_capabilities = capabilities
        capabilities[self._claude_native_profile_cache_key(provider, model)] = "plain"

    @staticmethod
    def claude_native_payload_uses_structured_output(native_payload):
        """Whether this native request actually sends a schema format field."""

        if not isinstance(native_payload, dict):
            return False
        output_config = native_payload.get("output_config")
        if not isinstance(output_config, dict):
            return False
        output_format = output_config.get("format")
        return (
            isinstance(output_format, dict)
            and str(output_format.get("type") or "").strip().lower() == "json_schema"
        )

    @staticmethod
    def claude_native_payload_uses_omitted_adaptive_thinking(native_payload):
        """Whether this request carries the optional adaptive display field."""

        if not isinstance(native_payload, dict):
            return False
        thinking = native_payload.get("thinking")
        return bool(
            isinstance(thinking, dict)
            and str(thinking.get("type") or "").strip().lower() == "adaptive"
            and str(thinking.get("display") or "").strip().lower() == "omitted"
        )

    @staticmethod
    def build_claude_native_plain_structured_fallback_payload(native_payload):
        """Clone one Messages request and remove unverified output config.

        The request has already crossed the OpenAI-to-Messages conversion
        boundary when this helper is reached.  Rebuilding it from the original
        payload would repeat that conversion and its dynamic-budget/profile
        planning even though the gateway rejected only
        ``output_config.format``.  That extra reconstruction can turn a
        recoverable field rejection into a local false terminal (or subtly
        change the replayed request).  Copy the proven native request instead,
        preserving its endpoint, messages, system prompt, output budget, and
        stream flag.  The current capability probe establishes only
        ``output_config.format`` support; it does not independently confirm
        optional sibling fields such as ``effort`` for a third-party adapter.
        Remove the whole container rather than replaying an unverified field
        that can turn one schema correction into a third request.
        """

        if not isinstance(native_payload, dict):
            return None
        plain_payload = deepcopy(native_payload)
        plain_payload.pop("output_config", None)
        return plain_payload

    @staticmethod
    def _claude_native_error_http_status(error):
        """Read the pre-generation HTTP status without widening retries."""

        for attribute in ("http_status_code", "http_status", "status_code", "status"):
            try:
                value = int(getattr(error, attribute, 0) or 0)
            except (TypeError, ValueError):
                value = 0
            if value:
                return value
        # Native transport also labels its request-validation failures this
        # way.  Keep the textual fallback strict for a wrapped transport error
        # while the separate pre-generation marker remains mandatory below.
        message = str(error or "").strip().lower()
        status_match = re.search(
            r"(?:^|[^0-9])(?:http|status|返回)\s*(?:status\s*)?(?:code\s*)?[:：]?\s*(400|422)(?![0-9])",
            message,
        )
        if status_match:
            return int(status_match.group(1))
        return 0

    def claude_native_pre_generation_request_rejected(self, error, *, status_codes=(400,)):
        """Whether transport proved a permitted HTTP validation error before generation."""

        if not isinstance(error, AIPermanentError) or isinstance(error, AINoVisibleTextError):
            return False
        # The transport sets this only for an HTTP error raised before it has
        # read a completion body or any SSE event.  Do not infer safety merely
        # from error wording: a later error could follow a billable response.
        if getattr(error, "claude_native_pre_generation", False) is not True:
            return False
        if any(
            bool(getattr(error, attribute, False))
            for attribute in (
                "claude_native_response_started",
                "claude_native_sse_started",
                "response_started",
                "sse_started",
            )
        ):
            return False
        allowed_statuses = set()
        for status in status_codes or ():
            try:
                allowed_statuses.add(int(status))
            except (TypeError, ValueError):
                continue
        return self._claude_native_error_http_status(error) in allowed_statuses

    def should_fallback_claude_native_structured_output(self, error, native_payload):
        """Allow exactly one safe schema-route fallback for a native request.

        Anthropic's Messages API exposes structured output through
        ``output_config.format``.  Some Messages-compatible adapters reject
        that optional field.  Only a clear HTTP 400/422 request-validation
        response is safe to reroute: a response body, SSE event, timeout, or
        no-visible-text completion may already be billable and must never be
        replayed through a second endpoint.
        """

        if not self.claude_native_payload_uses_structured_output(native_payload):
            return False
        if not self.claude_native_pre_generation_request_rejected(
            error,
            status_codes=(400, 422),
        ):
            return False

        message = str(error or "").strip().lower()
        structured_markers = (
            "output_config",
            "output config",
            "json_schema",
            "json schema",
            "structured output",
            "structured-output",
            "structured_output",
            "结构化输出",
        )
        unsupported_markers = (
            "not supported",
            "unsupported",
            "does not support",
            "doesn't support",
            "not available",
            "unavailable",
            "unknown field",
            "unrecognized field",
            "unknown parameter",
            "unrecognized parameter",
            "不支持",
            "未支持",
        )
        # Normalize dotted paths, JSON-pointer paths, and bracket notation so
        # e.g. ``output_config.format.schema.foo`` and
        # ``/output_config/format/schema/foo`` both remain schema errors.  Do
        # this before generic unsupported-word matching: an upstream may call
        # an unsupported *schema keyword* an "unknown field", which must not
        # make us silently discard the caller's JSON schema.
        field_path_message = re.sub(r"[^a-z0-9_]+", ".", message)
        nested_schema_path = re.search(
            r"(?:^|\.)output_config(?:\.format)?\.schema(?:\.|$)",
            field_path_message,
        )
        if nested_schema_path:
            return False
        explicitly_unsupported = bool(
            any(marker in message for marker in structured_markers)
            and any(marker in message for marker in unsupported_markers)
        )
        if explicitly_unsupported:
            return True

        # A number of Messages-compatible proxies surface an unknown optional
        # request field as a Pydantic/JSON-Schema-style validation error rather
        # than using the words "unsupported" or "unknown field".  These are
        # still safe to downgrade *only* when they name the outer
        # ``output_config``/``format`` field itself.  A path into
        # ``.schema`` is a malformed caller schema and must stay terminal: it
        # is not evidence that the model lacks structured output.
        root_output_config = bool(
            re.search(r"\boutput[_\s-]*config\b", message)
        )
        field_rejection_markers = (
            "extra input",
            "extra field",
            "additional properties",
            "additional property",
            "unexpected field",
            "unexpected parameter",
            "invalid field",
            "invalid parameter",
            "not permitted",
            "not allowed",
            "不允许额外",
            "额外字段不允许",
            "多余字段",
            "字段不被允许",
            "字段不允许",
        )
        return bool(
            root_output_config
            and any(marker in message for marker in field_rejection_markers)
        )

    def claude_native_plain_structured_output_was_rejected(self, error):
        """Whether a no-schema native request was rejected before generation.

        The caller has already observed a schema-field rejection and is now
        sending plain JSON on the same Messages endpoint.  A second
        transport-proven 400/422 stops the task; an SSE/body/timeout/no-text result
        also stops and is never replayed.
        """

        return self.claude_native_pre_generation_request_rejected(
            error,
            status_codes=(400, 422),
        )

    def should_fallback_claude_native_adaptive_thinking_display(self, error, native_payload):
        """Permit one no-display adaptive retry only before generation starts.

        Removing ``thinking.display`` is a protocol-compatibility fallback,
        not a content retry.  The transport must prove a 400 validation error
        before a body or SSE event, otherwise the initial request could have
        consumed paid output and must never be replayed.
        """

        if not self.claude_native_payload_uses_omitted_adaptive_thinking(native_payload):
            return False
        if not self.claude_native_pre_generation_request_rejected(error):
            return False
        message = str(error or "").strip().lower()
        display_markers = (
            "thinking.display",
            "thinking display",
            "display=",
            "display ",
            "display field",
            "display parameter",
            "display omitted",
        )
        unsupported_markers = (
            "not supported",
            "unsupported",
            "unknown field",
            "unrecognized field",
            "unknown parameter",
            "unrecognized parameter",
            "invalid field",
            "invalid parameter",
            "不支持",
            "未知字段",
        )
        return bool(
            any(marker in message for marker in display_markers)
            and any(marker in message for marker in unsupported_markers)
        )

    @staticmethod
    def claude_native_manual_enabled_minimum_budget_from_error(error):
        """Extract one gateway-declared enabled-thinking lower bound.

        Compatibility errors are untrusted unless they name the native
        ``enabled`` mode *and* its ``budget_tokens`` constraint.  The number
        is deliberately taken from the concrete endpoint response; no model
        family table or application default is eligible here.
        """

        message = str(error or "").strip().lower()
        if not all(marker in message for marker in ("thinking", "enabled", "budget")):
            return 0
        compact_message = re.sub(r"[,_]", "", message)
        patterns = (
            r"budget[_\s-]*tokens?\s*(?:>=|≥|at\s+least|minimum(?:\s+of)?|"
            r"must\s+be\s+(?:at\s+least\s+)?)\s*(\d+)",
            r"(?:minimum|at\s+least)\s*(?:of\s*)?(\d+)\s*(?:tokens?|budget)",
        )
        for pattern in patterns:
            match = re.search(pattern, compact_message)
            if not match:
                continue
            try:
                minimum = int(match.group(1))
            except (TypeError, ValueError):
                continue
            if minimum > 0:
                return minimum
        return 0

    @classmethod
    def claude_native_retry_thinking_capability(
        cls,
        error,
        current_profile="disabled",
        *,
        task_scoped=False,
    ):
        """Classify one transport-proven thinking correction before generation.

        A manual-enabled transition is permitted only when the same error both
        requires it and gives its concrete lower bound.  Other gateways keep
        their automatic/native path; this prevents an advisory mention of
        ``budget_tokens`` from becoming a fixed application policy.
        """

        message = str(error or "").strip().lower()
        unsupported = any(
            marker in message
            for marker in (
                "not supported",
                "unsupported",
                "does not support",
                "doesn't support",
                "not available",
                "unavailable",
                "unknown field",
                "unrecognized field",
                "unknown parameter",
                "unrecognized parameter",
                "不支持",
                "未知字段",
                "未知参数",
            )
        )
        if not unsupported:
            return None
        current_profile = str(current_profile or "").strip().lower()
        if current_profile == "adaptive" and any(
            marker in message
            for marker in ("adaptive", "output_config", "output config", "effort")
        ):
            # Older Claude variants can reject adaptive effort before any
            # generation starts.  Let that model's native default decide;
            # never reroute it through an OpenAI parameter translation.
            return {"thinking_profile": "provider_default", "manual_enabled_min_budget_tokens": 0}
        if current_profile in {"", "provider_default"} and "adaptive" in message:
            requires_adaptive = any(
                marker in message
                for marker in (
                    "use",
                    "require",
                    "required",
                    "must",
                    "defaults to adaptive",
                    "should be adaptive",
                )
            )
            adaptive_not_supported = any(
                marker in message
                for marker in (
                    "adaptive is not supported",
                    "adaptive not supported",
                    "\"adaptive\" is not supported",
                    "'adaptive' is not supported",
                )
            )
            if requires_adaptive and not adaptive_not_supported:
                return {"thinking_profile": "adaptive", "manual_enabled_min_budget_tokens": 0}
        if current_profile == "manual_enabled" and "adaptive" in message:
            return {"thinking_profile": "adaptive", "manual_enabled_min_budget_tokens": 0}
        if current_profile != "disabled":
            return None
        if "disabled" not in message:
            # A legacy Messages-compatible gateway may reject the whole
            # optional ``thinking`` field rather than one profile.  Omitting
            # only that native field is the lossless compatibility route; the
            # request stays on /v1/messages and is cached per endpoint/model.
            unknown_thinking_field = "thinking" in message and any(
                marker in message
                for marker in (
                    "unknown field",
                    "unrecognized field",
                    "unknown parameter",
                    "unrecognized parameter",
                    "未知字段",
                    "未知参数",
                )
            )
            return (
                {
                    "thinking_profile": "provider_default",
                    "manual_enabled_min_budget_tokens": 0,
                }
                if unknown_thinking_field
                else None
            )
        minimum = cls.claude_native_manual_enabled_minimum_budget_from_error(error)
        requires_manual_enabled = (
            minimum > 0
            and "enabled" in message
            and "budget" in message
            and any(
                marker in message
                for marker in (
                    "only",
                    "require",
                    "must use",
                    "must be enabled",
                    "is accepted",
                )
            )
        )
        if requires_manual_enabled:
            return {
                "thinking_profile": "manual_enabled",
                "manual_enabled_min_budget_tokens": minimum,
            }
        if task_scoped:
            # A ledger has already asked for the only no-thought profile.  If
            # the endpoint reports that it defaults to automatic/adaptive
            # thinking instead, omit the optional field rather than force an
            # unsupported vendor spelling or invent a hidden-token reserve.
            return {
                "thinking_profile": "provider_default",
                "manual_enabled_min_budget_tokens": 0,
            }
        # Anthropic's adaptive profile deliberately has no ``budget_tokens``.
        # A normal explicit compatibility profile can safely advance to it;
        # a later pre-generation adaptive rejection falls back to omission.
        return {"thinking_profile": "adaptive", "manual_enabled_min_budget_tokens": 0}

    @classmethod
    def claude_native_retry_thinking_profile(cls, error, current_profile="disabled"):
        """Backward-compatible profile view of the structured retry result."""

        capability = cls.claude_native_retry_thinking_capability(
            error,
            current_profile,
        )
        return str((capability or {}).get("thinking_profile") or "")

    @staticmethod
    def _claude_native_positive_integer(value):
        try:
            return max(0, int(value))
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def provider_output_token_cap(provider):
        """Return one explicitly declared output capability, if usable.

        These values describe what the selected upstream model can return;
        they are not request defaults and must never turn into a fixed output
        budget.  Keep the declaration order stable so an exact model ceiling
        wins over a broader provider fallback.
        """

        provider = provider if isinstance(provider, dict) else {}
        for key in (
            "model_max_output_tokens",
            "max_output_tokens",
            "output_token_limit",
        ):
            value = provider.get(key)
            if isinstance(value, bool):
                continue
            try:
                limit = int(value)
            except (TypeError, ValueError):
                continue
            if limit > 0:
                return limit
        return 0

    def enforce_non_claude_provider_output_token_cap(
        self,
        provider,
        payload,
        contract=None,
    ):
        """Apply a declared non-Claude output ceiling at the wire boundary.

        Length planners intentionally derive each request's output allowance
        from its current contract.  A provider capability is a separate hard
        ceiling: clamp a satisfiable request only after every family adapter
        has selected its final field, and stop before transport when that
        ceiling cannot meet the contract's minimum visible delivery.
        """

        result = dict(payload or {})
        if is_claude_model(result.get("model"), provider):
            # Claude's shared visible/thinking ceiling has its own native and
            # compatible request planning.  Preserve that behavior here.
            return result
        provider_cap = self.provider_output_token_cap(provider)
        if provider_cap <= 0:
            return result
        normalized_contract = coerce_output_length_contract(contract)
        is_video_generation = bool(
            normalized_contract is not None
            and str(normalized_contract.task_kind or "").strip().lower()
            == "video_recognition_script_generation"
        )
        if normalized_contract is not None and not is_video_generation:
            floor = estimate_output_token_floor(
                normalized_contract,
                result.get("model", ""),
                provider,
            )
            if floor > provider_cap:
                raise AIPermanentError(
                    "当前模型的已配置输出上限不足以满足本次任务的最低输出要求，"
                    "已在发送前停止，不会静默缩短用户需要的输出。"
                )
        for token_key in (
            "max_tokens",
            "max_completion_tokens",
            "max_output_tokens",
        ):
            value = result.get(token_key)
            if isinstance(value, bool):
                continue
            try:
                requested = int(value)
            except (TypeError, ValueError):
                continue
            if requested > provider_cap:
                result[token_key] = provider_cap
        return result

    @staticmethod
    def _claude_native_message_text_chars(messages):
        """Count request text for the native-Messages required-budget fallback.

        Prefer user content: system policy can be long without describing how
        much visible output the customer requested.  If a protocol caller has
        no user turn, fall back to the complete message list so an otherwise
        valid native request still receives a request-derived value.
        """

        def count_content(value):
            if isinstance(value, str):
                return len(value)
            if isinstance(value, (list, tuple)):
                return sum(count_content(item) for item in value)
            if isinstance(value, dict):
                return sum(
                    count_content(value.get(key))
                    for key in ("text", "content", "input_text")
                    if key in value
                )
            return 0

        normalized = [item for item in (messages or ()) if isinstance(item, dict)]
        user_messages = [
            item for item in normalized
            if str(item.get("role") or "").strip().lower() == "user"
        ]
        selected = user_messages or normalized
        return sum(count_content(item.get("content")) for item in selected)

    @staticmethod
    def _claude_native_request_context_token_estimate(messages, *, system=None):
        """Estimate full native-Messages input without a second provider call.

        Anthropic exposes a dedicated ``messages.count_tokens`` endpoint, but
        using it before every customer generation would add another network
        operation.  This local preflight therefore counts every text-bearing
        native input field -- including the top-level ``system`` prompt that is
        not represented as a Messages role -- and derives a conservative,
        language-aware token estimate.  Non-ASCII code points are retained as
        individual token-equivalent units; ASCII material is estimated from
        both lexical runs and UTF-8 length.  It is deliberately a request
        estimate rather than a model-name table or a fixed output allowance.
        """

        utf8_bytes = 0
        non_ascii_chars = 0
        ascii_lexemes = 0

        def add_text(value):
            nonlocal utf8_bytes, non_ascii_chars, ascii_lexemes
            if isinstance(value, str):
                if not value:
                    return
                utf8_bytes += len(value.encode("utf-8", errors="replace"))
                non_ascii_chars += sum(1 for char in value if not char.isascii())
                ascii_lexemes += len(re.findall(r"[A-Za-z0-9_]+", value))
                return
            if isinstance(value, (list, tuple)):
                for item in value:
                    add_text(item)
                return
            if isinstance(value, dict):
                # Native Messages content blocks carry text under ``text``;
                # OpenAI-shaped source messages can still use ``content`` or
                # ``input_text`` before the native conversion boundary.
                for key in ("text", "content", "input_text"):
                    if key in value:
                        add_text(value.get(key))

        for message in messages or ():
            if isinstance(message, dict):
                add_text(message.get("content"))
        add_text(system)
        if utf8_bytes <= 0:
            return 0
        # A UTF-8 quartet is a conservative local English-like estimate, while
        # a Chinese/Japanese/Korean-heavy prompt is governed by its individual
        # non-ASCII units.  Neither branch is an output-token reservation.
        return max(
            non_ascii_chars + ascii_lexemes,
            math.ceil(utf8_bytes / 4),
        )

    def claude_native_required_max_tokens(
        self,
        messages,
        provider=None,
        contract=None,
        *,
        task_kind="",
        model=None,
        system=None,
    ):
        """Return a protocol-required, request-derived native Messages limit.

        Anthropic's official Messages type declares ``max_tokens`` required.
        Most providers can receive no token field and use their own default,
        but a capability-confirmed native Claude call cannot.  Derive a
        portable allowance from the current request's visible target (or its
        user content when no target is known).  This is deliberately based on
        request data, not a provider's static default, a Claude model-name
        table, or an app-wide 2,000-token default.
        """

        provider = provider if isinstance(provider, dict) else {}
        provider_limit = self._claude_native_positive_integer(
            provider.get("model_max_output_tokens")
            or provider.get("max_output_tokens")
            or provider.get("output_token_limit")
        )
        normalized_contract = coerce_output_length_contract(contract)
        target_chars = 0
        if normalized_contract:
            target_chars = max(
                int(normalized_contract.hard_max_chars or 0),
                int(normalized_contract.max_chars or 0),
                int(normalized_contract.target_chars or 0),
                # Video-copywriting generation keeps the customer's length
                # range as telemetry but widens the protocol-required ceiling
                # from the live request material.  Include that transport-only
                # planning width here so native Claude cannot clip the body
                # back down to the visible word target.
                int(normalized_contract.structured_json_planning_chars or 0),
            )
        source_chars = target_chars or self._claude_native_message_text_chars(messages)
        # Anthropic requires a positive ``max_tokens`` value.  Empty requests
        # keep only the protocol-valid minimum.  Non-empty requests derive the
        # fallback from the current text/context so short chats do not become
        # single-digit Claude output ceilings.
        planned = max(1, source_chars * 2)
        if normalized_contract is None and source_chars > 0:
            native_context_tokens = self._claude_native_request_context_token_estimate(
                messages,
                system=system,
            )
            planned = max(
                planned,
                self._claude_native_no_contract_floor_tokens(
                    native_context_tokens,
                    task_kind=task_kind,
                ),
            )
        return min(planned, provider_limit) if provider_limit else planned

    def needs_claude_native_required_max_tokens(self, provider, model):
        """Whether this request declared the native Messages capability."""

        provider = provider if isinstance(provider, dict) else {}
        return (
            resolve_ai_model_adapter(model, provider)
            == AI_PROTOCOL_ANTHROPIC_MESSAGES
        )

    def plan_claude_native_manual_thinking(
        self,
        chat_payload,
        provider=None,
        *,
        manual_enabled_min_budget_tokens=None,
    ):
        """Reserve the protocol-minimum manual-thinking budget dynamically.

        The caller's existing ``max_tokens`` is a visible-output allowance
        derived from the current feature and length contract.  Manual Claude
        thinking shares that same limit, so retain the full allowance and add
        only the endpoint/model's verified protocol minimum.  The reserve is
        internal: it must never become a minimum quota for the caller's visible
        text.  Any positive visible allowance makes the final total strictly
        greater than ``budget_tokens``.  A configured provider ceiling is
        honored rather than guessed.
        """

        chat_payload = chat_payload if isinstance(chat_payload, dict) else {}
        provider = provider if isinstance(provider, dict) else {}
        visible_tokens = self._claude_native_positive_integer(
            chat_payload.get(
                "max_tokens",
                chat_payload.get("max_output_tokens", chat_payload.get("max_completion_tokens")),
            )
        )
        minimum_budget = self._claude_native_positive_integer(
            manual_enabled_min_budget_tokens
        )
        if minimum_budget <= 0:
            minimum_budget = self.claude_native_manual_thinking_minimum_budget_tokens(
                provider,
                chat_payload.get("model"),
            )
        if visible_tokens <= 0:
            raise AIPermanentError(
                "当前 Claude 原生请求缺少可用的正文输出预算，"
                "无法同时保留思考和正文额度。"
            )
        if minimum_budget <= 0:
            raise AIPermanentError(
                "当前 Claude 原生端点尚未提供 manual enabled 的最小思考额度；"
                "已在发送前停止，不会猜测或写入固定 token 值。"
            )
        total_tokens = visible_tokens + minimum_budget
        provider_cap = self._claude_native_positive_integer(
            provider.get("model_max_output_tokens")
            or provider.get("max_output_tokens")
            or provider.get("output_token_limit")
        )
        if provider_cap and total_tokens > provider_cap:
            raise AIPermanentError(
                "当前 Claude 原生模型的已配置输出上限不足以同时保留正文预算和最小思考预算，"
                "已停止本次请求，不会缩短用户要求的正文。"
            )
        return visible_tokens, minimum_budget, total_tokens

    def plan_claude_native_adaptive_max_tokens(
        self,
        chat_payload,
        provider=None,
        *,
        task_kind="",
    ):
        """Plan Claude adaptive's shared thinking+visible output ceiling.

        Adaptive thinking has no ``budget_tokens`` field: Anthropic lets the
        model decide whether and how much to think inside the request's
        required ``max_tokens`` ceiling.  Therefore the wire value cannot be
        only the caller's visible-text allowance.  Use the current request's
        visible budget, full native input context, task semantics, and any
        prior same-scope exhaustion observation to derive a shared ceiling.
        """

        chat_payload = chat_payload if isinstance(chat_payload, dict) else {}
        provider = provider if isinstance(provider, dict) else {}
        task_ceiling = self._claude_native_positive_integer(
            chat_payload.get(
                "max_tokens",
                chat_payload.get("max_output_tokens", chat_payload.get("max_completion_tokens")),
            )
        )
        if task_ceiling <= 0:
            return task_ceiling
        provider_cap = self._claude_native_positive_integer(
            provider.get("model_max_output_tokens")
            or provider.get("max_output_tokens")
            or provider.get("output_token_limit")
        )
        if provider_cap and provider_cap < task_ceiling:
            raise AIPermanentError(
                "当前 Claude 原生模型的已配置输出上限低于本次任务的可见输出预算，"
                "已停止本次请求，不会静默缩短用户需要的输出。"
            )
        if bool(chat_payload.get(self._CLAUDE_NATIVE_SHARED_OUTPUT_CEILING_PLANNED)):
            planned = task_ceiling
        else:
            observed_reasoning_tokens = self.claude_native_task_reasoning_reserve_tokens(
                provider,
                chat_payload.get("model"),
                task_kind,
            )
            current_initial_reasoning_tokens = (
                self.claude_native_model_managed_initial_reasoning_reserve_tokens(
                    provider,
                    chat_payload.get("model"),
                    task_kind,
                    chat_payload.get("messages") or (),
                    task_ceiling,
                    system=chat_payload.get("system"),
                )
            )
            if current_initial_reasoning_tokens <= 0:
                # This planner is reached only for an explicit native
                # ``thinking.type=adaptive`` request.  Even when the
                # provider/model is not one of ShuYing's default-adaptive
                # aliases, adaptive thinking still shares the Anthropic
                # Messages ``max_tokens`` ceiling with visible text, so the
                # first wire budget must include request-derived headroom.
                current_initial_reasoning_tokens = (
                    self._claude_native_initial_reasoning_reserve_from_counts(
                        self._claude_native_request_context_token_estimate(
                            chat_payload.get("messages") or (),
                            system=chat_payload.get("system"),
                        ),
                        task_ceiling,
                    )
                )
            observed_reasoning_tokens = max(
                observed_reasoning_tokens,
                current_initial_reasoning_tokens,
            )
            planned = plan_claude_reasoning_output_token_budget(
                task_ceiling,
                observed_reasoning_tokens=observed_reasoning_tokens,
                provider_output_limit=provider_cap,
            )
        if provider_cap and planned > provider_cap:
            raise AIPermanentError(
                "当前 Claude 原生模型的已配置输出上限低于本次任务的动态预算，"
                "已停止本次请求，不会静默缩短用户需要的输出。"
            )
        return planned

    def plan_claude_dialogue_narration_output_budget(
        self,
        contract,
        model,
        provider,
        caller_max_tokens,
    ) -> int:
        """Plan one native/compatible Claude ledger ceiling from current data.

        Anthropic's Messages parameters define one max_tokens ceiling shared by
        adaptive thinking and returned content.  Plain narration contracts keep
        their existing visible-text estimate rather than receiving an invented
        generic schema reserve.  A structured dialogue ledger is different:
        its current contract already declares the JSON envelope reserve, so
        the shared ceiling must include exactly that live reserve before a
        provider capability is checked.  This is Claude-only and never changes
        another model family or a user's visible-character target.
        """

        task_kind = str(getattr(contract, "task_kind", "") or "").strip().lower()
        if task_kind not in {
            "selected_dialogue_narration_generation",
            "wash_dialogue_narration_generation",
        }:
            return 0
        if not is_claude_model(model, provider):
            return 0
        try:
            minimum = max(0, int(getattr(contract, "min_chars", 0) or 0))
            maximum = max(minimum, int(getattr(contract, "max_chars", 0) or 0))
            caller_limit = max(0, int(caller_max_tokens or 0))
        except (TypeError, ValueError):
            return 0
        if maximum <= 0:
            return 0
        structured_json = bool(getattr(contract, "structured_json", False))
        try:
            structured_json_reserve = max(
                0,
                int(getattr(contract, "structured_json_reserve_tokens", 0) or 0),
            )
        except (TypeError, ValueError):
            structured_json_reserve = 0
        # Keep the special Claude dialogue floor aligned with the shared
        # contract planner.  In particular, a structured ledger's own live
        # envelope reserve is part of the minimum deliverable, not optional
        # headroom that can disappear below a provider's declared ceiling.
        floor = estimate_output_token_floor(contract, model, provider)
        safe_ceiling = estimate_visible_text_output_token_budget(
            maximum,
            model,
            provider,
            task_kind=task_kind,
            extra_reserve=structured_json_reserve,
            structured_json=structured_json,
        )
        if safe_ceiling < floor:
            safe_ceiling = floor
        planned = min(caller_limit, safe_ceiling) if caller_limit > 0 else safe_ceiling
        planned = max(floor, planned)
        provider_limit = self._claude_native_positive_integer(
            (provider or {}).get("model_max_output_tokens")
            or (provider or {}).get("max_output_tokens")
            or (provider or {}).get("output_token_limit")
        )
        if provider_limit > 0:
            if provider_limit < floor:
                raise AIPermanentError(
                    "当前 Claude 模型的已配置输出上限不足以满足本次旁白最低字数，"
                    "已停止请求以免产生无法交付的费用。"
                )
            return min(planned, provider_limit)
        return planned

    def apply_claude_dialogue_narration_output_budget(
        self,
        payload,
        contract,
        provider,
        caller_max_tokens,
    ):
        """Replace only an over-generous generic ledger clamp for Claude."""

        payload = dict(payload or {})
        budget = self.plan_claude_dialogue_narration_output_budget(
            contract,
            payload.get("model"),
            provider,
            caller_max_tokens,
        )
        if budget > 0:
            payload["max_tokens"] = budget
            payload.pop("max_completion_tokens", None)
        return payload

    def claude_native_content_part_from_openai(self, part):
        """Translate a supported OpenAI content part to an Anthropic block.

        Return ``None`` for a part we cannot represent losslessly.  The caller
        then keeps the established OpenAI-compatible transport instead of
        silently dropping image, audio, tool, or structured data.
        """

        if isinstance(part, str):
            return {"type": "text", "text": part}
        if not isinstance(part, dict):
            return None
        part_type = str(part.get("type") or "").strip().lower()
        if part_type in {"text", "input_text", "output_text"} or (
            not part_type and "text" in part
        ):
            text = part.get("text")
            return {"type": "text", "text": str(text or "")} if text is not None else None
        if part_type == "image" and isinstance(part.get("source"), dict):
            source = dict(part.get("source") or {})
            source_type = str(source.get("type") or "").strip().lower()
            if source_type == "base64":
                media_type = str(source.get("media_type") or "").strip().lower()
                data = str(source.get("data") or "").strip()
                if not media_type.startswith("image/") or not data:
                    return None
                return {"type": "image", "source": source}
            if source_type == "url":
                url = str(source.get("url") or "").strip()
                if url.lower().startswith(("https://", "http://")):
                    return {
                        "type": "image",
                        "source": {"type": "url", "url": url},
                    }
            return None
        if part_type in {"image_url", "input_image"} or part.get("image_url"):
            image = part.get("image_url")
            if isinstance(image, str):
                image = {"url": image}
            if not isinstance(image, dict):
                return None
            url = str(image.get("url") or image.get("uri") or image.get("fileUri") or "").strip()
            if not url:
                return None
            mime_type, encoded = self.split_gemini_data_url(url)
            if encoded:
                if not mime_type.lower().startswith("image/"):
                    return None
                return {
                    "type": "image",
                    "source": {"type": "base64", "media_type": mime_type, "data": encoded},
                }
            if url.lower().startswith(("https://", "http://")):
                return {
                    "type": "image",
                    "source": {"type": "url", "url": url},
                }
            return None
        return None

    def claude_native_content_from_openai(self, content):
        """Convert a message body or return ``None`` when native is unsafe."""

        if isinstance(content, str):
            return content
        if content is None:
            return ""
        if isinstance(content, list):
            blocks = []
            for part in content:
                converted = self.claude_native_content_part_from_openai(part)
                if converted is None:
                    return None
                blocks.append(converted)
            return blocks or [{"type": "text", "text": ""}]
        return None

    @staticmethod
    def _claude_native_merge_contents(left, right):
        if isinstance(left, str) and isinstance(right, str):
            if not left:
                return right
            if not right:
                return left
            return left + "\n\n" + right
        left_blocks = [{"type": "text", "text": left}] if isinstance(left, str) else list(left or [])
        right_blocks = [{"type": "text", "text": right}] if isinstance(right, str) else list(right or [])
        return left_blocks + right_blocks

    def build_claude_native_messages_payload(
        self,
        messages,
        chat_payload,
        provider=None,
        thinking_profile=None,
        model_managed_reasoning=False,
        manual_enabled_min_budget_tokens=None,
        adaptive_display_omitted=False,
        task_kind="",
    ):
        """Build a native Messages request without leaking OpenAI-only keys.

        Native Messages puts system instructions at the top level.  Unless an
        exact provider/model profile explicitly opts in, ``thinking`` is left
        out so the upstream model owns automatic reasoning and no fixed hidden
        reserve is added to the task's dynamic visible-output budget.  OpenAI
        ``reasoning_effort`` is never translated or forwarded.

        ``None`` means the request uses an unsupported source shape; the
        native caller stops before sending instead of changing manufacturers'
        parameter contracts or discarding content.
        """

        chat_payload = dict(chat_payload or {})
        if any(chat_payload.get(key) for key in ("tools", "tool_choice", "functions", "function_call")):
            return None
        payload_messages = chat_payload.get("messages")
        wire_messages = payload_messages if isinstance(payload_messages, list) else messages
        system_parts = []
        native_messages = []
        for message in wire_messages or []:
            if not isinstance(message, dict):
                return None
            # OpenAI assistant tool calls live on the message object rather
            # than inside ``content``.  Do not silently lose that state when
            # choosing native Messages; tool round trips require a complete
            # tool_use/tool_result adapter; stop before transport rather than
            # silently dropping it or changing protocol families.
            if message.get("tool_calls") or message.get("function_call") or message.get("tool_call_id"):
                return None
            role = str(message.get("role") or "user").strip().lower()
            content = self.claude_native_content_from_openai(message.get("content"))
            if content is None:
                return None
            if role in {"system", "developer"}:
                if isinstance(content, str):
                    if content:
                        system_parts.append(content)
                    continue
                text_parts = [
                    str(block.get("text") or "")
                    for block in content
                    if isinstance(block, dict) and str(block.get("type") or "").lower() == "text"
                ]
                if len(text_parts) != len(content):
                    return None
                system_text = "".join(text_parts)
                if system_text:
                    system_parts.append(system_text)
                continue
            if role in {"assistant", "model"}:
                native_role = "assistant"
            elif role == "user":
                native_role = "user"
            else:
                return None
            if native_messages and native_messages[-1].get("role") == native_role:
                native_messages[-1]["content"] = self._claude_native_merge_contents(
                    native_messages[-1].get("content"), content
                )
            else:
                native_messages.append({"role": native_role, "content": content})
        if not native_messages:
            native_messages = [{"role": "user", "content": ""}]

        native_model = chat_payload.get("model")
        max_tokens = chat_payload.get(
            "max_tokens",
            chat_payload.get("max_output_tokens", chat_payload.get("max_completion_tokens")),
        )
        requested_profile = str(
            chat_payload.get("claude_native_thinking_profile") or ""
        ).strip().lower()
        requested_effort = str(
            chat_payload.get("claude_native_adaptive_effort") or ""
        ).strip().lower()
        profile = str(
            requested_profile
            or thinking_profile
            or self.claude_native_thinking_profile(provider, native_model)
        ).strip().lower()
        thinking = None
        if profile == "disabled":
            thinking = {"type": "disabled"}
        elif profile == "manual_enabled":
            _visible_tokens, budget_tokens, max_tokens = self.plan_claude_native_manual_thinking(
                chat_payload,
                provider,
                manual_enabled_min_budget_tokens=manual_enabled_min_budget_tokens,
            )
            thinking = {
                "type": "enabled",
                "budget_tokens": budget_tokens,
                "display": "omitted",
            }
        elif profile == "adaptive":
            max_tokens = self.plan_claude_native_adaptive_max_tokens(
                chat_payload,
                provider,
                task_kind=task_kind,
            )
            thinking = {"type": "adaptive"}
            adaptive_display_mode = self.claude_native_adaptive_thinking_display(
                provider,
                native_model,
            )
            if (
                (adaptive_display_omitted and adaptive_display_mode != "none")
                or adaptive_display_mode == "omitted"
            ):
                # Anthropic's official native SDK defines this optional field
                # for adaptive thinking.  It prevents diagnostic thinking from
                # being returned as product copy while preserving normal text
                # blocks in the final Messages response.
                thinking["display"] = "omitted"
        # Anthropic documents assistant-message prefilling as incompatible
        # with thinking.  Historical assistant turns are normal conversation
        # context, but a terminal assistant turn would become a prefill; stop
        # before transport instead of dropping customer-provided content.
        if (
            (thinking is not None or self.is_claude_default_adaptive_model(native_model))
            and native_messages[-1].get("role") == "assistant"
        ):
            return None
        native_payload = {
            "model": native_model,
            "max_tokens": max_tokens,
            "messages": native_messages,
            "thinking": thinking,
        }
        output_config = {}
        if (
            profile == "adaptive"
            and (
                requested_effort
                or not self.is_claude_model_managed_shared_output_task(task_kind)
            )
        ):
            effort = requested_effort or str(
                (provider or {}).get("claude_native_adaptive_effort") or ""
            ).strip().lower()
            if effort in {"low", "medium", "high", "xhigh", "max"}:
                output_config["effort"] = effort
        if system_parts:
            native_payload["system"] = "\n\n".join(system_parts)
        response_format = chat_payload.get("response_format")
        if response_format:
            if not isinstance(response_format, dict):
                return None
            format_type = str(response_format.get("type") or "").strip().lower()
            if format_type == "json_schema":
                json_schema = response_format.get("json_schema")
                if not isinstance(json_schema, dict):
                    raise _claude_native_schema_compatibility_error(
                        "$.response_format.json_schema",
                        "json_schema 必须是对象",
                    )
                schema = json_schema.get("schema")
                if not isinstance(schema, dict):
                    raise _claude_native_schema_compatibility_error(
                        "$.response_format.json_schema.schema",
                        "schema 必须是对象",
                    )
                # OpenAI-compatible callers can legally carry a wider JSON
                # Schema dialect.  Project only the documented Anthropic
                # subset at this native wire boundary; leave the caller's
                # original response_format untouched for every other route
                # and for local result validation.
                preserve_selected_ledger_pattern = bool(
                    str(task_kind or "").strip()
                    == "selected_dialogue_narration_generation"
                    and self.claude_native_declared_structured_output_mode(
                        provider,
                        native_model,
                    )
                    == "schema"
                )
                output_config["format"] = {
                    "type": "json_schema",
                    "schema": normalize_claude_native_output_schema(
                        schema,
                        preserve_pattern=preserve_selected_ledger_pattern,
                    ),
                }
            elif format_type == "json_object":
                # Anthropic's structured-output equivalent of an unconstrained
                # JSON object is a JSON Schema object root.  Do not pass the
                # OpenAI-only response_format field through to /v1/messages.
                output_config["format"] = {"type": "json_schema", "schema": {"type": "object"}}
            else:
                return None
        if output_config:
            native_payload["output_config"] = output_config
        for source_key, target_key in (
            ("temperature", "temperature"),
            ("top_p", "top_p"),
            ("top_k", "top_k"),
            ("stop_sequences", "stop_sequences"),
            ("stop", "stop_sequences"),
        ):
            # Extended-thinking and the current model-managed Claude line
            # cannot carry sampling controls.  Enforce this at the native
            # boundary so no task/profile path can leak caller defaults into
            # Anthropic Messages.
            if (
                target_key in {"temperature", "top_p", "top_k"}
                and (
                    thinking is not None
                    or self.claude_model_rejects_sampling_controls(native_model)
                )
            ):
                continue
            value = chat_payload.get(source_key)
            if value is not None and value != "":
                native_payload[target_key] = value if target_key != "stop_sequences" or isinstance(value, list) else [value]
        if chat_payload.get("stream"):
            native_payload["stream"] = True
        return {key: value for key, value in native_payload.items() if value is not None}

    def execute_claude_native_request(
        self,
        messages,
        payload,
        provider,
        native_model,
        send_native_request,
        thinking_profile=None,
        model_managed_reasoning=False,
        task_scoped_thinking_profile=False,
        task_scoped_thinking_capability=None,
        task_kind="",
    ):
        """Run one Claude Messages request with bounded safe negotiation.

        Every transition here is a native-request compatibility correction and
        is allowed only after the transport has proved a permitted HTTP
        request-validation response *before*
        generation.  It never replays a response, SSE stream, timeout, or
        no-visible-text completion, so it cannot turn a billed bad completion
        into a second charge.  The helper is reached only through
        :meth:`should_use_claude_native`; GPT, Gemini, Qwen and other model
        families keep their existing route unchanged.
        """

        payload = payload if isinstance(payload, dict) else {}
        provider = provider if isinstance(provider, dict) else {}
        task_scoped_policy = bool(task_scoped_thinking_profile)
        task_capability = (
            dict(task_scoped_thinking_capability)
            if isinstance(task_scoped_thinking_capability, dict)
            else {}
        )
        task_scope = str(
            task_capability.get("scope")
            or self.claude_native_task_thinking_scope(task_kind)
            or ""
        ).strip().lower()
        thinking_profile = str(
            thinking_profile
            or task_capability.get("thinking_profile")
            or self.claude_native_thinking_profile(provider, native_model)
        ).strip().lower()
        manual_enabled_min_budget_tokens = self._claude_native_positive_integer(
            task_capability.get("manual_enabled_min_budget_tokens")
        )
        # A dialogue ledger is a customer-visible, structured JSON body
        # request.  Use disabled thinking only when this provider/model can
        # legally accept it; otherwise keep the provider default and ignore
        # stale task-scoped manual/adaptive cache entries from older builds.
        if task_scope == "dialogue_ledger":
            if not (
                thinking_profile == "disabled"
                and self.claude_dialogue_ledger_should_disable_native_thinking(
                    provider,
                    native_model,
                    task_kind,
                )
            ):
                thinking_profile = "provider_default"
            manual_enabled_min_budget_tokens = 0
        # This becomes true only after a schema-bearing Messages request was
        # actually sent and the upstream explicitly rejected its format
        # field before generation.  A capability lookup can choose a plain
        # payload before the first POST; a later ordinary 400 in that case
        # must retain its own upstream cause instead of being mislabelled as
        # a failed schema fallback.
        structured_output_fallback_attempted = False
        thinking_profile_negotiated = False
        native_replay_payload = None

        while True:
            if native_replay_payload is not None:
                # A schema-bearing request was already constructed and then
                # rejected before generation. Replay the exact cloned native
                # body once instead of rebuilding it through the generic
                # planner, which could change a dynamic budget or profile.
                native_payload = native_replay_payload
                native_replay_payload = None
            else:
                native_payload = self.build_claude_native_messages_payload(
                    payload.get("messages") or messages,
                    payload,
                    provider=provider,
                    thinking_profile=thinking_profile,
                    model_managed_reasoning=model_managed_reasoning,
                    manual_enabled_min_budget_tokens=manual_enabled_min_budget_tokens,
                    adaptive_display_omitted=False,
                    task_kind=task_kind,
                )
                if native_payload is None:
                    raise AIPermanentError(
                        "当前 Claude 请求包含尚未转换为 Anthropic Messages 的内容类型；"
                        "已在发送前停止，不会改走 OpenAI 兼容参数。"
                    )

                structured_output_mode = "unknown"
                if self.claude_native_payload_uses_structured_output(native_payload):
                    structured_output_mode = self.resolve_claude_native_structured_output_mode(
                        provider,
                        native_model,
                    )
                    if structured_output_mode != "schema":
                        native_payload = self.build_claude_native_plain_structured_fallback_payload(
                            native_payload,
                        )
            if native_payload is None:
                raise AIPermanentError(
                    "当前 Claude 请求无法完整转换为 Anthropic Messages；"
                    "已在发送前停止，不会改走 OpenAI 兼容参数。"
                )

            # ``resolve_claude_native_structured_output_mode`` may have just
            # read ModelInfo for this requested alias. Check the final native
            # payload (after any schema-only fallback) immediately
            # before transport, so a known cap cannot be bypassed by a
            # compatibility transition and is never silently truncated.
            self.validate_claude_native_model_info_max_tokens(
                native_payload,
                provider,
                native_model,
            )

            try:
                response = send_native_request(native_payload)
            except AIPermanentError as error:
                if (
                    str(task_kind or "").strip().lower()
                    != "selected_dialogue_narration_generation"
                    and self.should_fallback_claude_native_structured_output(error, native_payload)
                ):
                    structured_output_fallback_attempted = True
                    self.remember_claude_native_structured_output_unsupported(
                        provider,
                        native_model,
                    )
                    native_replay_payload = self.build_claude_native_plain_structured_fallback_payload(
                        native_payload,
                    )
                    if native_replay_payload is None:
                        raise AIPermanentError(
                            "Claude 原生 Messages 无法安全移除不受支持的结构化字段；"
                            "已停止请求，不会改走 OpenAI 兼容参数。"
                        ) from error
                    continue

                if (
                    task_scope != "dialogue_ledger"
                    and self.should_fallback_claude_native_adaptive_thinking_display(
                        error,
                        native_payload,
                    )
                ):
                    self.remember_claude_native_adaptive_thinking_display_unsupported(
                        provider,
                        native_model,
                    )
                    continue

                retry_capability = (
                    self.claude_native_retry_thinking_capability(
                        error,
                        thinking_profile,
                        task_scoped=task_scoped_policy,
                    )
                    if (
                        task_scope != "dialogue_ledger"
                        and
                        thinking_profile in {"disabled", "manual_enabled", "adaptive"}
                        and self.claude_native_pre_generation_request_rejected(error)
                    )
                    else None
                )
                if not isinstance(retry_capability, dict):
                    if (
                        structured_output_fallback_attempted
                        and self.claude_native_plain_structured_output_was_rejected(error)
                    ):
                        # The schema correction has already used its one
                        # cloned native replay. A separately explicit thinking
                        # profile may have had its own pre-generation
                        # negotiation above; if no such safe correction
                        # remains, stop without another content retry.
                        raise AIPermanentError(
                            "Claude 原生 Messages 在移除结构化字段后仍拒绝本次请求；"
                            "已停止请求，不会改走 OpenAI 兼容参数。"
                        ) from error
                    raise
                thinking_profile = str(
                    retry_capability.get("thinking_profile") or ""
                ).strip().lower()
                manual_enabled_min_budget_tokens = self._claude_native_positive_integer(
                    retry_capability.get("manual_enabled_min_budget_tokens")
                )
                if not thinking_profile:
                    raise
                thinking_profile_negotiated = True
                continue

            if task_scoped_policy and task_scope:
                self.remember_claude_native_task_scoped_thinking_capability(
                    provider,
                    native_model,
                    task_kind,
                    thinking_profile,
                    manual_enabled_min_budget_tokens=manual_enabled_min_budget_tokens,
                    persist=thinking_profile_negotiated,
                )
            elif not task_scoped_policy:
                self.remember_claude_native_thinking_profile(
                    provider,
                    native_model,
                    thinking_profile,
                    persist=thinking_profile_negotiated,
                    manual_enabled_min_budget_tokens=manual_enabled_min_budget_tokens,
                )
            return True, response, thinking_profile

    @staticmethod
    def normalize_claude_native_finish_reason(stop_reason):
        value = str(stop_reason or "").strip().lower()
        if value == "max_tokens":
            return "length"
        if value == "end_turn":
            return "stop"
        return value or None

    def convert_claude_native_response(self, payload):
        """Normalize a Messages response to the app's existing chat shape."""

        payload = payload if isinstance(payload, dict) else {}
        text = self._extract_native_message_text(payload.get("content")).strip()
        stop_reason = payload.get("stop_reason")
        choice = {
            "message": {"content": text},
            "finish_reason": self.normalize_claude_native_finish_reason(stop_reason),
            "native_finish_reason": stop_reason,
        }
        response = {"choices": [choice]}
        if payload.get("usage") is not None:
            response["usage"] = payload.get("usage")
        for key in ("id", "model", "object", "created"):
            if payload.get(key) is not None:
                response[key] = payload.get(key)
        return response

    def normalize_gemini_thinking_level(self, value, default="low"):
        level = str(value or "").strip().lower()
        aliases = {
            "": default,
            "none": "minimal",
            "off": "minimal",
            "disable": "minimal",
            "disabled": "minimal",
            "min": "minimal",
            "fast": "low",
            "balance": "medium",
            "balanced": "medium",
            "max": "high",
            "deep": "high",
            "低": "low",
            "中": "medium",
            "高": "high",
        }
        level = aliases.get(level, level)
        if level not in {"minimal", "low", "medium", "high"}:
            return default
        return level

    def parse_gemini_thinking_budget(self, value):
        if value is None or value == "":
            return None
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return None

    def parse_gemini_include_thoughts(self, value):
        if isinstance(value, bool):
            return value
        text = str(value or "").strip().lower()
        return text in {"1", "true", "yes", "on", "include", "show"}

    def pop_gemini_thinking_options(self, payload):
        options = {}
        for key in self.GEMINI_THINKING_OPTION_KEYS:
            if key in payload:
                options[key] = payload.pop(key)
        return options

    @staticmethod
    def normalize_gemini_safety_settings(value):
        allowed_categories = {
            "HARM_CATEGORY_HARASSMENT",
            "HARM_CATEGORY_HATE_SPEECH",
            "HARM_CATEGORY_SEXUALLY_EXPLICIT",
            "HARM_CATEGORY_DANGEROUS_CONTENT",
            "HARM_CATEGORY_CIVIC_INTEGRITY",
        }
        allowed_thresholds = {
            "HARM_BLOCK_THRESHOLD_UNSPECIFIED",
            "BLOCK_LOW_AND_ABOVE",
            "BLOCK_MEDIUM_AND_ABOVE",
            "BLOCK_ONLY_HIGH",
            "BLOCK_NONE",
            "OFF",
        }
        settings = []
        if isinstance(value, Mapping):
            value = (
                value.get("settings")
                or value.get("safety_settings")
                or value.get("safetySettings")
                or []
            )
        for item in list(value or []):
            if not isinstance(item, Mapping):
                continue
            category = str(item.get("category") or "").strip().upper()
            threshold = str(item.get("threshold") or "").strip().upper()
            if category in allowed_categories and threshold in allowed_thresholds:
                settings.append({"category": category, "threshold": threshold})
        return settings

    def pop_gemini_safety_options(self, payload):
        options = {}
        for key in self.GEMINI_SAFETY_OPTION_KEYS:
            if key in payload:
                options[key] = payload.pop(key)
        return options

    def apply_gemini_safety_options(self, provider, payload):
        options = self.pop_gemini_safety_options(payload)
        model = payload.get("model")
        if not is_gemini_model(model):
            return payload
        configured = []
        for key in self.GEMINI_SAFETY_OPTION_KEYS:
            if key in options:
                configured = self.normalize_gemini_safety_settings(options.get(key))
                if configured:
                    break
        if not configured:
            return payload
        extra_body = dict(payload.get("extra_body") or {})
        google = dict(extra_body.get("google") or {})
        existing = self.normalize_gemini_safety_settings(
            google.get("safety_settings") or google.get("safetySettings")
        )
        if not existing:
            google["safety_settings"] = configured
        extra_body["google"] = google
        payload["extra_body"] = extra_body
        return payload

    def build_gemini_native_thinking_config(self, model, options=None):
        options = dict(options or {})
        thinking_config = {}
        if "gemini_include_thoughts" in options:
            thinking_config["includeThoughts"] = self.parse_gemini_include_thoughts(
                options.get("gemini_include_thoughts")
            )
        if is_gemini_3_model(model):
            if "gemini_thinking_level" in options:
                level = self.normalize_gemini_thinking_level(
                    options.get("gemini_thinking_level"),
                    default=None,
                )
                if level:
                    thinking_config["thinkingLevel"] = level.upper()
            return thinking_config

        explicit_budget = self.parse_gemini_thinking_budget(options.get("gemini_thinking_budget"))
        if explicit_budget is not None:
            thinking_config["thinkingBudget"] = explicit_budget
        elif is_gemini_25_model(model):
            # Google's official GenAI SDK defines -1 as AUTOMATIC.  Unlike a
            # guessed model-name budget table, this lets each exact 2.5 model
            # allocate thought tokens itself.  Model-specific validation stays
            # with the provider, so explicit values are never locally capped.
            thinking_config["thinkingBudget"] = -1
        return thinking_config

    def build_gemini_openai_thinking_config(self, model, options=None):
        options = dict(options or {})
        thinking_config = {}
        if "gemini_include_thoughts" in options:
            thinking_config["include_thoughts"] = self.parse_gemini_include_thoughts(
                options.get("gemini_include_thoughts")
            )
        if is_gemini_3_model(model):
            if "gemini_thinking_level" in options:
                level = self.normalize_gemini_thinking_level(
                    options.get("gemini_thinking_level"),
                    default=None,
                )
                if level:
                    thinking_config["thinking_level"] = level
            return thinking_config

        explicit_budget = self.parse_gemini_thinking_budget(options.get("gemini_thinking_budget"))
        if explicit_budget is not None:
            thinking_config["thinking_budget"] = explicit_budget
        elif is_gemini_25_model(model):
            thinking_config["thinking_budget"] = -1
        return thinking_config

    def apply_gemini_openai_thinking_options(self, provider, payload, options):
        model = payload.get("model")
        if not is_gemini_model(model):
            return
        if self.should_send_gemini_openai_extra_body_thinking(provider):
            configured_thinking = self.build_gemini_openai_thinking_config(model, options)
            if not configured_thinking:
                return
            extra_body = dict(payload.get("extra_body") or {})
            google = dict(extra_body.get("google") or {})
            thinking_config = dict(google.get("thinking_config") or {})
            for key, value in configured_thinking.items():
                # A raw Google thinking_config supplied through provider
                # payload_overrides is already an explicit provider choice.
                # The automatic 2.5 sentinel is only a default, never a
                # reason to replace that value.
                if key == "thinking_budget" and "gemini_thinking_budget" not in options:
                    thinking_config.setdefault(key, value)
                else:
                    thinking_config[key] = value
            google["thinking_config"] = thinking_config
            extra_body["google"] = google
            payload["extra_body"] = extra_body
            payload.pop("reasoning_effort", None)
            return
        if "gemini_thinking_level" not in options:
            return
        level = self.normalize_gemini_thinking_level(
            options.get("gemini_thinking_level"),
            default=None,
        )
        if not level:
            return
        if level == "minimal":
            level = "low"
        payload.setdefault("reasoning_effort", level)

    def apply_gemini_thinking_options(self, provider, payload):
        options = self.pop_gemini_thinking_options(payload)
        model = payload.get("model")
        if not is_gemini_model(model):
            return payload
        # Gemini 2.5 has an explicit official automatic sentinel.  Emit it
        # even when no caller/provider option was supplied; Gemini 3 and other
        # variants receive no reasoning control unless one was explicit.
        if not options and not is_gemini_25_model(model):
            return payload
        if self.should_use_gemini_native(provider, model):
            configured_thinking = self.build_gemini_native_thinking_config(model, options)
            if configured_thinking:
                thinking_config = dict(payload.get("_gemini_thinking_config") or {})
                for key, value in configured_thinking.items():
                    if key == "thinkingBudget" and "gemini_thinking_budget" not in options:
                        thinking_config.setdefault(key, value)
                    else:
                        thinking_config[key] = value
                payload["_gemini_thinking_config"] = thinking_config
        else:
            self.apply_gemini_openai_thinking_options(provider, payload, options)
        return payload

    def normalize_glm_thinking_config(self, value):
        if isinstance(value, dict):
            mode = str(value.get("type") or "").strip().lower()
            if mode in {"enabled", "disabled"}:
                normalized = dict(value)
                normalized["type"] = mode
                return normalized
        text = str(value or "").strip().lower()
        if text in {"enabled", "enable", "on", "true", "1", "yes", "thinking"}:
            return {"type": "enabled"}
        if text in {"disabled", "disable", "off", "false", "0", "no", "non-thinking"}:
            return {"type": "disabled"}
        return None

    def apply_glm_extra_body_options(self, payload):
        extra_body = payload.get("extra_body")
        if not isinstance(extra_body, dict):
            return
        if "thinking" not in payload and "thinking" in extra_body:
            payload["thinking"] = extra_body.get("thinking")
        if "reasoning_effort" not in payload and "reasoning_effort" in extra_body:
            payload["reasoning_effort"] = extra_body.get("reasoning_effort")

    def apply_glm_openai_chat_compatibility(self, payload, task_kind=""):
        model = payload.get("model")
        if not is_glm_openai_chat_model(model):
            return payload
        self.apply_glm_extra_body_options(payload)
        max_completion_tokens = payload.pop("max_completion_tokens", None)
        if max_completion_tokens:
            payload["max_tokens"] = max_completion_tokens
        if (
            self.is_model_managed_reasoning_task(task_kind)
            and not bool(payload.get(self.USER_REASONING_SELECTION_MARKER, False))
        ):
            # GLM's official omitted/default behavior is dynamic thinking.
            # Do not replace it with an application-fixed disabled switch for
            # title inference.
            payload.pop("thinking", None)
            payload.pop("reasoning_effort", None)
        else:
            thinking = self.normalize_glm_thinking_config(payload.get("thinking"))
            if thinking is None:
                # GLM's default varies by exact model (and may be dynamic), so
                # absence must remain absence.  Only an explicit provider or
                # caller choice is sent on the wire.
                payload.pop("thinking", None)
            else:
                payload["thinking"] = thinking
        for key in (
            "extra_body",
            "_gemini_thinking_config",
            "gemini_thinking_level",
            "gemini_thinking_budget",
            "gemini_include_thoughts",
            "input",
        ):
            payload.pop(key, None)
        payload["messages"] = list(payload.get("messages") or [])
        payload["stream"] = bool(payload.get("stream", False))
        return payload

    def is_structured_gateway_task(self, task_kind):
        text = str(task_kind or "").strip().lower()
        if not text:
            return False
        tokens = {part for part in re.split(r"[^a-z0-9]+", text) if part}
        markers = {
            "quality",
            "review",
            "ratio",
            "dispatch",
            "marker",
            "correction",
            "fusion",
            "rating",
            "lookup",
            "calibration",
            "plan",
            "verification",
            "verify",
        }
        return bool(tokens.intersection(markers))

    def model_task_temperature(self, family, task_kind, model):
        task = str(task_kind or "").strip().lower()
        family = str(family or "").strip().lower()
        if task in {
            "video_copywriting_full_generation",
            "video_recognition_script_generation",
            "video_recognition_script_segment_generation",
        }:
            # Full customer scripts are creative work.  Let every selected
            # provider apply its own documented default rather than guessing a
            # cross-model temperature in the client.
            return None
        if self.is_structured_gateway_task(task):
            return 0.2
        if any(marker in task for marker in ("recognition_batch", "subtitle", "dialogue", "asr", "ocr")):
            return 0.25
        if family == "deepseek" and is_deepseek_reasoning_model(model):
            return 0.6
        if family in {"gemini", "qwen", "glm", "doubao", "baidu"}:
            return 0.65
        if family in {"claude", "kimi", "grok", "generic_reasoning"}:
            return 0.72
        return None

    def is_customer_full_script_task(self, task_kind):
        return str(task_kind or "").strip().lower() in {
            "video_copywriting_full_generation",
            "video_recognition_script_generation",
            "video_recognition_script_segment_generation",
            # The PC hot-rewrite bridge uses these concrete names for its
            # first customer-visible body request.  They must share the
            # provider-default sampling policy of the other full-script
            # writers rather than inheriting a generic task temperature.
            "wash_rewrite",
            "wash_dialogue_narration_generation",
        }

    def is_customer_rewrite_delivery_task(self, task_kind):
        """Whether this is a customer-visible Selected/Hot delivery task.

        These task kinds produce a customer-visible rewritten body or an
        independently selected opening/ending.  Review, recognition, repair,
        chat, and the pre-existing video-recognition full-script route remain
        outside this boundary.
        """

        return str(task_kind or "").strip().lower() in {
            "selected_full_generation",
            "wash_full_generation",
            # These are the actual first-body task kinds emitted by the PC
            # hot-rewrite path, including the structured narration ledger
            # variant used when source dialogue is immutable.  They are
            # customer-visible delivery, not a repair or audit request.
            "wash_rewrite",
            "wash_dialogue_narration_generation",
            "copywriting_short_generation",
            "selected_movie_opening",
            "wash_movie_opening",
            "selected_tv_ending",
            "wash_tv_ending",
        }

    def is_plain_one_shot_rewrite_delivery_contract(self, contract, task_kind):
        """Whether a length contract controls one customer-visible plain body.

        Structured dialogue ledgers and controlled repair calls intentionally
        stay outside this boundary.  The former have their own schema
        completion rules, while the latter are not the customer's first,
        one-shot rewrite delivery.
        """

        if not contract or bool(getattr(contract, "structured_json", False)):
            return False
        contract_task_kind = str(
            getattr(contract, "task_kind", "") or task_kind or ""
        ).strip().lower()
        if self.is_customer_rewrite_delivery_task(contract_task_kind):
            return True
        # These are the plain-body aliases used by the PC hot-rewrite bridge.
        # Keep this explicit instead of treating every generic ``rewrite``
        # task as a delivery request (for example, a bounded repair call).
        return contract_task_kind in {
            "wash_rewrite",
            "hot_rewrite",
            "selected_full",
            "selected_generation",
            "selected_work",
        }

    def derive_claude_plain_rewrite_delivery_length_contract(
        self,
        contract,
        *,
        provider,
        model,
        task_kind,
    ):
        """Copy a Claude plain-body contract without the model stop sentinel.

        Anthropic Messages' documented ``stop_sequences`` ends a response
        when the sequence is emitted.  Our legacy marker therefore must not
        be placed in a Claude customer-writing prompt or mapped to a native
        ``stop_sequences`` field: a model may produce it before the requested
        dynamic character target is complete.  This is payload-only.  The
        caller's immutable contract remains unchanged, so AIManager retains
        its local range guard and no failed completion is replayed.

        The model-family check is deliberately model-first through
        ``is_claude_model``.  A mixed gateway whose URL or name mentions
        Anthropic cannot change GPT, Gemini, Qwen, or another vendor's legacy
        stop-marker payload.
        """

        if not contract:
            return contract
        if not is_claude_model(model, provider):
            return contract
        if not self.is_plain_one_shot_rewrite_delivery_contract(
            contract,
            task_kind,
        ):
            return contract
        return replace(contract, suppress_length_stop_sentinel=True)

    def model_task_reasoning_level(self, family, task_kind, model):
        task = str(task_kind or "").strip().lower()
        family = str(family or "").strip().lower()
        if self.is_structured_gateway_task(task):
            return "low"
        if any(marker in task for marker in ("recognition_batch", "subtitle", "dialogue", "asr", "ocr")):
            return "medium" if family == "gemini" else "low"
        if family == "gemini" and ("pro" in str(model or "").lower()):
            return "low"
        return "low"

    @staticmethod
    def is_model_managed_reasoning_task(task_kind):
        """Whether reasoning allocation must stay under model control.

        Title, source-identity, and movie-metadata inference already receive
        request-derived output ceilings from their compact JSON result
        contracts.  Adding a client-selected thinking level, budget, or
        on/off switch would turn that dynamic plan back into a vendor-specific
        fixed quota.
        """

        return str(task_kind or "").strip().lower() in {
            # The public AI-chat picker treats an omitted control as the
            # exact provider/model default.  Provider payload presets must not
            # silently turn that omission into an application-selected mode.
            "model_official_chat",
            # The desktop rewrite entry point.
            "rewrite_title_inference",
            # Recognition workspace source confirmation before script
            # generation.  Its output ceiling comes from the compact identity
            # JSON contract, not a model-family table.
            "video_recognition_source_identity",
            # The wash workspace exposes this historical alias while the task
            # profile itself is named ``movie_rating_lookup``.  Treat both as
            # one title/metadata inference class so the final wire payload
            # never reintroduces a provider-specific thinking preset.
            "movie_rating",
            "movie_rating_lookup",
            # Customer-visible dialogue ledgers also leave thinking allocation
            # to the selected model.  Their visible JSON contract supplies the
            # dynamic shared ceiling; native Claude uses adaptive thinking
            # without a client ``budget_tokens`` reserve.
            "selected_dialogue_narration_generation",
            "wash_dialogue_narration_generation",
        }

    @classmethod
    def is_claude_model_managed_shared_output_task(cls, task_kind):
        """Whether Claude needs one shared ceiling for model-owned thinking.

        This is intentionally Claude-specific.  The generic
        ``is_model_managed_reasoning_task`` predicate also controls sampling
        defaults for OpenAI, Gemini, GLM, Qwen, and other families; expanding
        it for full customer writing would therefore change unrelated models.

        The list below covers the named ShuYing delivery tasks, while the
        token check catches newly routed one-shot writing tasks whose names
        clearly describe user-visible generation.  Review/audit/verification
        machine tasks stay outside this boundary unless they are already one
        of the compact model-managed Claude tasks above.
        """

        task = str(task_kind or "").strip().lower()
        if not task:
            return False
        if cls.is_model_managed_reasoning_task(task):
            return True
        if task in {
            "connection_probe_verification",
            "data_feedback_cloud_learning",
            "dialogue_review",
            "hot_rewrite_increment_ledger_patch",
            "hot_rewrite_length_underflow_local_patch",
            "hot_rewrite_narration_reuse_patch",
            "hot_rewrite_targeted_line_repair",
            "model_official_chat",
            "model_official_delivery_repair",
            "model_official_delivery_review",
            "video_copywriting_full_generation",
            "video_copywriting_asr_audio_calibration",
            "video_recognition_script_generation",
            "video_recognition_script_segment_generation",
            "video_recognition_script_quality_review",
            "video_copywriting_humanization_review",
            "video_copywriting_metrics_review",
            "video_copywriting_recognition_batch",
            "selected_full_generation",
            "selected_delivery_metrics_review",
            "selected_semantic_patch",
            "wash_full_generation",
            "wash_rewrite_metrics_review",
            "copywriting_short_generation",
            "skill_dispatch",
            "style_memory_prompt_optimizer",
            "subtitle_audio_fusion",
            "subtitle_dialogue_marker",
            "subtitle_identity_visual",
            "subtitle_ocr_correction",
            "two_in_one",
            "two_in_one_generation",
            "voice_clone_punctuation",
            "wash_rewrite",
            "hot_rewrite",
            "selected_full",
            "selected_generation",
            "selected_work",
            "wash_opening",
            "selected_opening",
            "wash_movie_opening",
            "selected_movie_opening",
            "merge_movie_opening",
            "wash_movie_ending",
            "selected_movie_ending",
            "wash_tv_ending",
            "selected_tv_ending",
        }:
            return True
        tokens = {part for part in re.split(r"[^a-z0-9]+", task) if part}
        if not tokens:
            return False
        machine_tokens = {
            "audit",
            "calibration",
            "check",
            "correction",
            "dispatch",
            "fusion",
            "health",
            "identity",
            "lookup",
            "marker",
            "metrics",
            "plan",
            "probe",
            "quality",
            "ratio",
            "recognition_batch",
            "review",
            "score",
            "similarity",
            "verification",
            "verify",
        }
        if tokens.intersection(machine_tokens):
            return False
        delivery_tokens = {
            "copywriting",
            "delivery",
            "ending",
            "generation",
            "narration",
            "opening",
            "rewrite",
            "script",
            "supplement",
        }
        return bool(tokens.intersection(delivery_tokens))

    @classmethod
    def should_mark_claude_shared_output_headroom_contract(cls, contract, task_kind=""):
        """Return whether a length contract should receive Claude headroom.

        A plain-text length contract is normally customer-visible prose.  For
        structured JSON, require a known delivery task name so small parser,
        audit, and health-probe calls do not acquire extra Claude output
        headroom merely because they have a schema.
        """

        normalized = coerce_output_length_contract(contract, task_kind=task_kind)
        if not normalized:
            return False
        task = str(
            getattr(normalized, "task_kind", "") or task_kind or ""
        ).strip().lower()
        if cls.is_claude_model_managed_shared_output_task(task):
            return True
        source = str(getattr(normalized, "source", "") or "").strip().lower()
        if "health_probe" in source or "probe" in task:
            return False
        return not bool(getattr(normalized, "structured_json", False))

    @classmethod
    def claude_native_task_scoped_thinking_profile(cls, task_kind, model=None):
        """Return a non-persistent native thinking policy for one task shape.

        ``thinking`` is optional in the native Messages request.  Customer
        dialogue ledgers are schema-constrained JSON body requests, so they
        retain a provider-default policy instead of a client-selected native
        thinking object.  Compact identity/metadata tasks keep the same
        provider-default, model-managed policy.

        A task-scoped policy never updates the endpoint/model compatibility
        cache: generating a ledger must not change the thinking behavior of a
        later request for the same model.  Claude lines that default to
        adaptive thinking use provider-default requests while still receiving
        the same shared-output protection as full copywriting deliveries.
        """

        task = str(task_kind or "").strip().lower()
        if task in {
            "selected_dialogue_narration_generation",
            "wash_dialogue_narration_generation",
        }:
            return "provider_default"
        if cls.is_claude_default_adaptive_model(model):
            return "provider_default"
        if cls.is_claude_model_managed_shared_output_task(task):
            return "provider_default"
        return None

    @staticmethod
    def strip_model_managed_sampling_defaults(payload, explicit_payload_keys=None):
        """Leave compact identity requests on each selected model's sampler.

        The caller's result contract already supplies the only task-owned
        control: a request-derived output ceiling.  Global settings, provider
        payload defaults, and task profiles must not quietly turn into fixed
        sampling values for title/metadata inference.  A direct caller value
        remains an explicit opt-in for the rare integration that needs one.
        """

        result = dict(payload or {})
        explicit_payload_keys = set(explicit_payload_keys or ())
        for key in ("temperature", "top_p", "top_k", "seed"):
            if key not in explicit_payload_keys:
                result.pop(key, None)
        return result

    @classmethod
    def remove_task_reasoning_defaults(cls, payload_overrides):
        """Drop app task-profile reasoning defaults without touching overrides.

        Task profiles are internal presets and previously inserted fixed
        Gemini/OpenAI controls into every matching request.  They are not the
        same as a provider's ``payload_overrides`` or a caller's keyword
        arguments, both of which are merged outside this method and must stay
        intact.  Keep unrelated task settings, including nested extra-body
        settings, losslessly.
        """

        sanitized = dict(payload_overrides or {})
        for key in cls.TASK_REASONING_DEFAULT_KEYS:
            sanitized.pop(key, None)
        extra_body = sanitized.get("extra_body")
        if not isinstance(extra_body, dict):
            return sanitized
        extra_body = dict(extra_body)
        for key in ("thinking", "enable_thinking", "thinking_budget", "reasoning_effort"):
            extra_body.pop(key, None)
        google = extra_body.get("google")
        if isinstance(google, dict):
            google = dict(google)
            google.pop("thinking_config", None)
            if google:
                extra_body["google"] = google
            else:
                extra_body.pop("google", None)
        if extra_body:
            sanitized["extra_body"] = extra_body
        else:
            sanitized.pop("extra_body", None)
        return sanitized

    @classmethod
    def _without_dynamic_reasoning_payload_controls(cls, value):
        """Copy a provider payload fragment without request thinking controls."""

        if isinstance(value, dict):
            return {
                key: cls._without_dynamic_reasoning_payload_controls(item)
                for key, item in value.items()
                if str(key or "").strip().lower()
                not in cls.DYNAMIC_REASONING_PAYLOAD_KEYS
            }
        if isinstance(value, list):
            return [cls._without_dynamic_reasoning_payload_controls(item) for item in value]
        return deepcopy(value)

    @classmethod
    def _without_dynamic_output_payload_controls(cls, value):
        """Copy one tunneled request body without static output ceilings.

        Compatible providers commonly place vendor options under ``extra_body``
        (and sometimes one nested ``vendor`` mapping).  Those mappings are
        still part of the upstream request body: a nested ``max_tokens`` can
        override the live top-level plan just as surely as a top-level one.
        Recurse only through the known tunneled-body fragment so unrelated
        provider metadata or a response JSON Schema is not reinterpreted as a
        request control.
        """

        if isinstance(value, dict):
            return {
                key: cls._without_dynamic_output_payload_controls(item)
                for key, item in value.items()
                if str(key or "").strip().lower()
                not in cls.DYNAMIC_OUTPUT_BUDGET_PAYLOAD_KEYS
            }
        if isinstance(value, list):
            return [cls._without_dynamic_output_payload_controls(item) for item in value]
        return deepcopy(value)

    @classmethod
    def sanitize_provider_payload_overrides_for_dynamic_budget(cls, payload_overrides):
        """Keep provider transport options without overriding a live budget.

        Length-controlled deliveries and compact title/metadata requests build
        their output ceiling from the current caller contract.  Old provider
        payload presets can contain OpenAI-, Gemini-, Qwen-, GLM-, or
        Claude-shaped token and thinking fields, including nested
        ``extra_body`` mappings.  Those fields are static request policy, not
        a model capability, so remove them before the normal merge.  Explicit
        capability fields remain on the provider object and are intentionally
        not read or modified here.
        """

        if not isinstance(payload_overrides, dict):
            return {}
        sanitized = deepcopy(payload_overrides)
        for key in cls.DYNAMIC_OUTPUT_BUDGET_PAYLOAD_KEYS:
            sanitized.pop(key, None)
        sanitized = cls._without_dynamic_reasoning_payload_controls(sanitized)
        # A provider override can use a direct vendor mapping or the common
        # OpenAI-compatible ``extra_body`` escape hatch.  Both are upstream
        # request fragments, so their nested max fields must not reinstate a
        # stale fixed cap after the feature has supplied a live contract.
        for body_key in ("extra_body", "vendor", "body", "request_body"):
            if body_key in sanitized:
                sanitized[body_key] = cls._without_dynamic_output_payload_controls(
                    sanitized.get(body_key)
                )
        return sanitized

    def normalize_extra_body_without_google_thinking(self, payload):
        extra_body = payload.get("extra_body")
        if not isinstance(extra_body, dict):
            return
        extra_body = dict(extra_body)
        google = extra_body.get("google")
        if isinstance(google, dict):
            google = dict(google)
            google.pop("thinking_config", None)
            if google:
                extra_body["google"] = google
            else:
                extra_body.pop("google", None)
        if extra_body:
            payload["extra_body"] = extra_body
        else:
            payload.pop("extra_body", None)

    def strip_gemini_only_payload_options(self, payload):
        for key in (
            "_gemini_thinking_config",
            "gemini_thinking_level",
            "gemini_thinking_budget",
            "gemini_include_thoughts",
            "gemini_safety_settings",
            "_gemini_safety_settings",
            "safety_settings",
            "safetySettings",
        ):
            payload.pop(key, None)
        self.normalize_extra_body_without_google_thinking(payload)

    def move_max_completion_tokens_to_max_tokens(self, payload):
        value = payload.pop("max_completion_tokens", None)
        if value is not None and "max_tokens" not in payload:
            payload["max_tokens"] = value
        return payload

    def move_max_tokens_to_max_completion_tokens(self, payload):
        value = payload.pop("max_tokens", None)
        if value is not None and "max_completion_tokens" not in payload:
            payload["max_completion_tokens"] = value
        return payload

    def apply_qwen_thinking_options(self, payload, task_kind, explicit_payload_keys):
        model = payload.get("model")
        if not is_qwen_thinking_model(model):
            return
        extra_body = payload.get("extra_body")
        extra_body = dict(extra_body) if isinstance(extra_body, dict) else {}
        if (
            self.is_model_managed_reasoning_task(task_kind)
            and not bool(payload.get(self.USER_REASONING_SELECTION_MARKER, False))
        ):
            # Qwen documents these as optional per-request controls.  Omitting
            # both leaves the selected model on its own default instead of
            # pinning title recognition to a client-side mode or token count.
            extra_body.pop("enable_thinking", None)
            extra_body.pop("thinking_budget", None)
            payload.pop("enable_thinking", None)
            payload.pop("thinking_budget", None)
            if extra_body:
                payload["extra_body"] = extra_body
            else:
                payload.pop("extra_body", None)
            return
        if extra_body:
            payload["extra_body"] = extra_body
            return
        payload.pop("extra_body", None)

    def claude_model_rejects_sampling_controls(self, model):
        """Whether the Claude model no longer accepts non-default sampling controls.

        Anthropic rejects non-default sampling controls for the current Claude
        4.6-and-newer model line.  Model aliases vary by provider (for example,
        ``claude-opus-4-6`` and ``anthropic/claude-4.6``), so identify the
        first major/minor version following the Claude/Anthropic marker rather
        than depending on one spelling.
        """

        tokens = re.findall(r"[a-z]+|\d+", str(model or "").lower())
        try:
            marker_index = next(
                index
                for index, token in enumerate(tokens)
                if token in {"claude", "anthropic"}
            )
        except StopIteration:
            return False
        versions = [int(token) for token in tokens[marker_index + 1 :] if token.isdigit()]
        if not versions:
            return False
        major = versions[0]
        # Anthropic's older model IDs often put a release date immediately
        # after the major version (for example, claude-sonnet-4-20250514).
        # A semantic minor version is small; do not interpret an eight-digit
        # date as one.
        minor = versions[1] if len(versions) > 1 and versions[1] < 100 else 0
        return major > 4 or (major == 4 and minor >= 6)

    def apply_claude_request_compatibility(self, provider, payload, task_kind=""):
        """Apply Claude-safe controls and a request-derived shared output budget.

        This runs after caller and provider overrides are merged.  It therefore
        covers every chat route, including task profiles that set controls
        explicitly and customer-delivery routes that restore user choices near
        the end of payload construction.
        """

        payload = dict(payload or {})
        model = payload.get("model")
        shared_headroom_marker = bool(
            payload.pop(self._CLAUDE_SHARED_OUTPUT_HEADROOM_MARKER, False)
        )
        if not is_claude_model(model, provider):
            return payload
        dialogue_ledger_disabled_thinking = self.claude_dialogue_ledger_should_disable_native_thinking(
            provider,
            model,
            task_kind,
        )
        shared_output_headroom_task = bool(
            not dialogue_ledger_disabled_thinking
            and (
                shared_headroom_marker
                or self.should_apply_claude_model_managed_shared_output_headroom(
                    provider,
                    model,
                    task_kind,
                )
            )
        )
        compatible_model_managed_reasoning = bool(
            shared_output_headroom_task
            and self.uses_claude_compatible_model_managed_reasoning(provider, model)
        )
        if compatible_model_managed_reasoning:
            # The public compatible gateway keeps thought model-managed.  Do
            # not let an old provider setting, task profile, or direct caller
            # override reintroduce a fixed native/OpenAI thought budget.
            payload = self.strip_claude_compatible_model_managed_reasoning_controls(
                payload
            )
        shared_model_managed_output_ceiling = (
            self.has_claude_model_managed_shared_output_ceiling(provider, model)
        )
        observed_reasoning_tokens = self._claude_native_positive_integer(
            payload.pop("_claude_observed_reasoning_tokens", 0)
        )
        previous_max_tokens = payload.pop("_claude_reasoning_previous_max_tokens", 0)
        # An internal recovery opt-in belongs to the gateway control flow, not
        # the upstream JSON body.  Normal Claude requests never get a hidden
        # recovery request just because a provider emitted thinking first.
        payload.pop("_allow_claude_reasoning_recovery", None)

        if (
            self.needs_claude_native_required_max_tokens(provider, model)
            and not any(
                self._claude_native_positive_integer(payload.get(token_key)) > 0
                for token_key in ("max_tokens", "max_output_tokens", "max_completion_tokens")
            )
        ):
            payload["max_tokens"] = self.claude_native_required_max_tokens(
                payload.get("messages") or (),
                provider=provider,
                task_kind=task_kind,
                model=model,
                system=payload.get("system"),
            )

        # Anthropic Messages uses one output ceiling for hidden reasoning and
        # visible text.  A persisted observation is only a same-scope lower
        # bound: the current response contract and input evidence still derive
        # the live shared allowance, so stale data cannot shrink a larger task.
        if shared_model_managed_output_ceiling and shared_output_headroom_task:
            observed_reasoning_tokens = max(
                observed_reasoning_tokens,
                self.claude_native_task_reasoning_reserve_tokens(
                    provider,
                    model,
                    task_kind,
                ),
            )
        else:
            observed_reasoning_tokens = 0
        token_key = next(
            (
                key
                for key in ("max_tokens", "max_output_tokens", "max_completion_tokens")
                if payload.get(key) is not None
            ),
            "",
        )
        visible_tokens = self._claude_native_positive_integer(
            payload.get(token_key) if token_key else 0
        )
        provider_output_limit = self._claude_native_positive_integer(
            (
                provider.get("model_max_output_tokens")
                or provider.get("max_output_tokens")
                or provider.get("output_token_limit")
            ) if isinstance(provider, dict) else 0
        )
        if (
            token_key
            and visible_tokens > 0
            and provider_output_limit > 0
            and provider_output_limit < visible_tokens
            and shared_model_managed_output_ceiling
            and shared_output_headroom_task
        ):
            # A declared endpoint ceiling is authoritative, but it cannot be
            # used to silently squeeze the visible contract before any shared
            # reasoning allowance is considered.  Stop locally instead of
            # issuing a billable request guaranteed to be too small.
            raise AIPermanentError(
                "当前 Claude 模型的已声明输出上限不足以满足本次可见交付合同，"
                "已在发送前停止。"
            )
        if (
            shared_model_managed_output_ceiling
            and shared_output_headroom_task
        ):
            observed_reasoning_tokens = max(
                observed_reasoning_tokens,
                self.claude_native_model_managed_initial_reasoning_reserve_tokens(
                    provider,
                    model,
                    task_kind,
                    payload.get("messages") or (),
                    visible_tokens,
                    system=payload.get("system"),
                ),
            )

        # Claude has no seed/reasoning_effort request controls.  The latter is
        # normally removed above, but do it again here because a late task
        # override can otherwise put it back into the final payload.
        payload.pop("seed", None)
        payload.pop("reasoning_effort", None)
        if self.claude_model_rejects_sampling_controls(model):
            # Claude Opus 4.6+ rejects non-default sampling controls.
            # Omission is more portable than retaining their narrow legacy
            # compatibility values and lets Anthropic choose the model default.
            payload.pop("temperature", None)
            payload.pop("top_p", None)
            payload.pop("top_k", None)

        if token_key:
            planned_max_tokens = plan_claude_reasoning_output_token_budget(
                payload.get(token_key),
                observed_reasoning_tokens=observed_reasoning_tokens,
                provider_output_limit=provider_output_limit,
            )
            try:
                previous_max_tokens = int(previous_max_tokens or 0)
            except (TypeError, ValueError):
                previous_max_tokens = 0
            # A configured provider maximum can make the recovery payload
            # identical to the failed payload.  Do not spend a second request
            # when it has no additional shared output headroom.
            if previous_max_tokens > 0 and planned_max_tokens <= previous_max_tokens:
                raise AIReasoningBudgetExhaustedError(
                    model=model,
                    finish_reason="length",
                    max_tokens=previous_max_tokens,
                )
            payload[token_key] = planned_max_tokens
            if self.needs_claude_native_required_max_tokens(provider, model):
                payload[self._CLAUDE_NATIVE_SHARED_OUTPUT_CEILING_PLANNED] = True
        return payload

    def apply_claude_request_optimizations(self, payload):
        payload = dict(payload or {})
        self.move_max_completion_tokens_to_max_tokens(payload)
        payload.pop("reasoning_effort", None)
        return payload

    def apply_openai_request_optimizations(self, payload):
        payload = dict(payload or {})
        self.move_max_completion_tokens_to_max_tokens(payload)
        return payload

    def apply_deepseek_request_optimizations(self, payload, *, user_selected=False):
        payload = dict(payload or {})
        self.move_max_completion_tokens_to_max_tokens(payload)
        if not user_selected:
            payload.pop("reasoning_effort", None)
        return payload

    def apply_doubao_request_optimizations(self, payload, *, user_selected=False):
        payload = dict(payload or {})
        self.move_max_completion_tokens_to_max_tokens(payload)
        if not user_selected:
            payload.pop("reasoning_effort", None)
        return payload

    def apply_baidu_request_optimizations(self, payload):
        payload = dict(payload or {})
        self.move_max_completion_tokens_to_max_tokens(payload)
        payload.pop("reasoning_effort", None)
        return payload

    def apply_grok_request_optimizations(self, payload, *, user_selected=False):
        payload = dict(payload or {})
        self.move_max_completion_tokens_to_max_tokens(payload)
        if not user_selected:
            payload.pop("reasoning_effort", None)
        return payload

    def apply_generic_compatible_request_optimizations(self, payload, *, user_selected=False):
        payload = dict(payload or {})
        self.move_max_completion_tokens_to_max_tokens(payload)
        if not user_selected:
            payload.pop("reasoning_effort", None)
        return payload

    def apply_model_family_request_optimizations(self, provider, payload, task_kind="", explicit_payload_keys=None):
        payload = dict(payload or {})
        explicit_payload_keys = set(explicit_payload_keys or ())
        user_reasoning_selection = bool(
            payload.get(self.USER_REASONING_SELECTION_MARKER, False)
        )
        model = payload.get("model")
        family = detect_ai_model_family(model, provider)
        model_managed_reasoning = self.is_model_managed_reasoning_task(task_kind)

        if model_managed_reasoning:
            # Provider/task presets are defaults.  A title request must not
            # inherit a fixed reasoning effort chosen for another workload.
            if not user_reasoning_selection:
                payload.pop("reasoning_effort", None)
            payload = self.strip_model_managed_sampling_defaults(
                payload,
                explicit_payload_keys,
            )

        if not model_managed_reasoning and "temperature" not in explicit_payload_keys:
            temperature = self.model_task_temperature(family, task_kind, model)
            if temperature is not None:
                payload["temperature"] = temperature

        if family == "gemini":
            if payload.get("response_format"):
                payload["response_format"] = self.add_gemini_property_ordering_to_response_format(
                    payload.get("response_format")
                )
            if model_managed_reasoning and not user_reasoning_selection:
                self.strip_gemini_only_payload_options(payload)
                payload.pop("max_completion_tokens", None)
                return payload
            payload.pop("max_completion_tokens", None)
            return payload

        self.strip_gemini_only_payload_options(payload)

        if family == "openai_reasoning":
            if "max_completion_tokens" not in payload and payload.get("max_tokens") is not None:
                payload["max_completion_tokens"] = payload.get("max_tokens")
            payload.pop("max_tokens", None)
            if "temperature" not in explicit_payload_keys:
                payload.pop("temperature", None)
            return payload

        if family == "glm":
            # GLM's compatibility normalization is applied after this family
            # dispatcher so it can inspect the final model ID.
            if model_managed_reasoning and not user_reasoning_selection:
                payload.pop("thinking", None)
                payload.pop("reasoning_effort", None)
                extra_body = payload.get("extra_body")
                if isinstance(extra_body, dict):
                    extra_body = dict(extra_body)
                    extra_body.pop("thinking", None)
                    extra_body.pop("reasoning_effort", None)
                    if extra_body:
                        payload["extra_body"] = extra_body
                    else:
                        payload.pop("extra_body", None)
            return dict(payload)

        if family == "kimi":
            if payload.get("max_tokens") is not None and "max_completion_tokens" not in payload:
                payload["max_completion_tokens"] = payload.get("max_tokens")
            payload.pop("max_tokens", None)
            if not user_reasoning_selection:
                payload.pop("reasoning_effort", None)
            return payload

        if family == "qwen":
            self.move_max_completion_tokens_to_max_tokens(payload)
            payload.pop("reasoning_effort", None)
            self.apply_qwen_thinking_options(payload, task_kind, explicit_payload_keys)
            return payload

        if family == "claude":
            return self.apply_claude_request_optimizations(payload)
        if family == "openai":
            return self.apply_openai_request_optimizations(payload)
        if family == "deepseek":
            return self.apply_deepseek_request_optimizations(
                payload,
                user_selected=user_reasoning_selection,
            )
        if family == "doubao":
            return self.apply_doubao_request_optimizations(
                payload,
                user_selected=user_reasoning_selection,
            )
        if family == "baidu":
            return self.apply_baidu_request_optimizations(payload)
        if family == "grok":
            return self.apply_grok_request_optimizations(
                payload,
                user_selected=user_reasoning_selection,
            )
        return self.apply_generic_compatible_request_optimizations(
            payload,
            user_selected=user_reasoning_selection,
        )

    def apply_model_family_responses_optimizations(self, provider, payload, task_kind="", explicit_payload_keys=None):
        payload = dict(payload or {})
        explicit_payload_keys = set(explicit_payload_keys or ())
        model = payload.get("model")
        family = detect_ai_model_family(model, provider)
        if payload.get("max_output_tokens") is None:
            legacy_limit = payload.get("max_tokens", payload.get("max_completion_tokens"))
            if legacy_limit is not None:
                payload["max_output_tokens"] = legacy_limit
        payload.pop("max_tokens", None)
        payload.pop("max_completion_tokens", None)
        if self.is_model_managed_reasoning_task(task_kind):
            payload.pop("reasoning_effort", None)
            self.strip_gemini_only_payload_options(payload)
            return self.apply_claude_request_compatibility(provider, payload)
        if family == "openai_reasoning":
            return payload
        if family != "openai":
            payload.pop("reasoning_effort", None)
        self.strip_gemini_only_payload_options(payload)
        return self.apply_claude_request_compatibility(provider, payload)

    @staticmethod
    def split_gemini_data_url(url):
        text = str(url or "").strip()
        match = re.match(r"^data:([^;,]+);base64,(.+)$", text, flags=re.IGNORECASE | re.DOTALL)
        if not match:
            return "", ""
        return match.group(1).strip() or "application/octet-stream", match.group(2).strip()

    @staticmethod
    def _native_video_media_payload(part):
        """Return one native-video payload and its declared input shape."""

        if not isinstance(part, dict):
            return None
        part_type = str(part.get("type") or "").strip().lower().replace("-", "_")
        if part_type == NON_NATIVE_INPUT_ORDERED_FRAMES or "ordered_frames" in part:
            raise NativeVideoRequiredError(
                "ordered_frames is not native video input; request stopped before network I/O"
            )
        direct_file = part.get("fileData") or part.get("file_data") or {}
        direct_file_mime = str(
            (direct_file or {}).get("mimeType")
            or (direct_file or {}).get("mime_type")
            or ""
        ).lower() if isinstance(direct_file, dict) else ""
        if part_type not in {"video", "video_url"} and not (
            "video" in part
            or "video_url" in part
            or (
                ("fileData" in part or "file_data" in part)
                and direct_file_mime.startswith("video/")
            )
        ):
            return None

        if part_type == "video" or "video" in part:
            payload = part.get("video") if "video" in part else part
            if isinstance(payload, (list, tuple)):
                raise NativeVideoRequiredError(
                    "ordered_frames is not native video input; request stopped before network I/O"
                )
        else:
            payload = (
                part.get("video_url")
                or part.get("fileData")
                or part.get("file_data")
                or {}
            )
        payload = payload if isinstance(payload, dict) else {"url": payload}
        url = str(
            payload.get("url")
            or payload.get("uri")
            or payload.get("fileUri")
            or payload.get("file_uri")
            or ""
        ).strip()
        data = payload.get("data")
        mime_type = str(
            payload.get("mime_type") or payload.get("mimeType") or "video/mp4"
        ).strip()
        if data is not None and not url:
            url = f"data:{mime_type};base64,{data}"
        if not url:
            raise NativeVideoRequiredError(
                "native video media block has no file URI, URL, or inline data"
            )
        if url.lower().startswith("data:"):
            mime, inline_data = AggregateAIAPIPayloadsMixin.split_gemini_data_url(url)
            if not inline_data or not str(mime or mime_type).lower().startswith("video/"):
                raise NativeVideoRequiredError("inline native video must be base64 video data")
            return {
                "input": VIDEO_INPUT_INLINE,
                "url": url,
                "mime_type": mime_type or mime,
            }
        return {"input": VIDEO_INPUT_URL, "url": url, "mime_type": mime_type}

    @staticmethod
    def is_gemini_files_uri(uri):
        """Accept only a Gemini Files API or ShuYing signed relay resource."""

        value = str(uri or "").strip()
        if re.fullmatch(r"files/[A-Za-z0-9._~-]+", value):
            return True
        parsed = urlsplit(value)
        if parsed.scheme != "https" or parsed.query or parsed.fragment:
            return False
        host = (parsed.hostname or "").lower()
        if host == "generativelanguage.googleapis.com":
            return bool(
                re.fullmatch(
                    r"/(?:v\d+(?:beta\d*)?/)?files/[A-Za-z0-9._~-]+",
                    parsed.path,
                )
            )
        if host == "service.invalid" or host.endswith("service.invalid"):
            return parsed.path.startswith("/upload/v1beta/files/relay-media/")
        return False

    @staticmethod
    def _is_shuying_server_media_url(value):
        try:
            host = (urlsplit(str(value or "").strip()).hostname or "").lower()
        except ValueError:
            return False
        return host == "service.invalid" or host.endswith("service.invalid")

    @staticmethod
    def _native_video_route_lock_value(route_lock, *keys):
        for key in keys:
            value = route_lock.get(key)
            if value is not None and str(value).strip():
                return str(value).strip()
        return ""

    def require_native_video_payload_capability(
        self,
        messages,
        provider,
        model,
        *,
        provider_key="",
        protocol=None,
        route_lock=None,
    ):
        """Fail closed on video media before any provider request is sent."""

        media = []
        image_media_count = 0
        for message in messages or []:
            if not isinstance(message, dict):
                continue
            content = message.get("content")
            parts = content if isinstance(content, list) else []
            for part in parts:
                if isinstance(part, dict):
                    part_type = str(part.get("type") or "").strip().lower().replace("-", "_")
                    if part_type in {"image", "image_url", "input_image"} or any(
                        key in part for key in ("image", "image_url", "input_image")
                    ):
                        image_media_count += 1
                detected = self._native_video_media_payload(part)
                if detected is not None:
                    media.append(detected)

        has_route_lock = route_lock is not None
        if not media and not has_route_lock:
            return ()
        if not isinstance(route_lock, Mapping):
            raise NativeVideoRequiredError(
                "native video request requires its immutable task route lock before network I/O"
            )
        supplemental_images_allowed = (
            route_lock.get("allows_supplemental_images") is True
            and bool(media)
            and all(item["input"] == VIDEO_INPUT_INLINE for item in media)
            and (protocol or resolve_ai_model_protocol(model, provider)) == PROTOCOL_GEMINI_NATIVE
        )
        if image_media_count and not supplemental_images_allowed:
            raise NativeVideoRequiredError(
                "native video routes reject image or extracted-frame media blocks"
            )
        if not media:
            raise NativeVideoRequiredError(
                "native video route cannot be sent as text-only evidence"
            )

        media_route = self._native_video_route_lock_value(
            route_lock, "media_transport_route"
        )
        if media_route not in {
            "local_video_bucket_inline",
            "local_video_bucket_relay_url",
            "local_video_bucket_gemini_file_uri",
            "user_bucket_signed_url",
        }:
            raise NativeVideoRequiredError(
                "native video task lock requires a locked local videoBucket or user bucket media route"
            )
        locked_provider = self._native_video_route_lock_value(
            route_lock, "provider_identity", "provider"
        )
        locked_protocol = self._native_video_route_lock_value(route_lock, "protocol")
        locked_model = self._native_video_route_lock_value(
            route_lock, "selected_model", "selected_visual_model", "model"
        )
        locked_input = self._native_video_route_lock_value(
            route_lock, "native_video_input", "capability_route", "input"
        )
        if not all((locked_provider, locked_protocol, locked_model, locked_input)):
            raise NativeVideoRequiredError(
                "native video task lock must carry provider, protocol, model, and input"
            )
        expected_server_hop = media_route in {
            "local_video_bucket_inline",
            "local_video_bucket_relay_url",
        }
        if route_lock.get("shuying_server_media_hop") is not expected_server_hop:
            raise NativeVideoRequiredError(
                "native video task lock declares an inconsistent ShuYing media hop"
            )

        resolved_protocol = protocol or resolve_ai_model_protocol(model, provider)
        official_gemini_inline = (
            detect_ai_model_family(model, provider) == "gemini"
            and is_shuying_official_provider(provider, provider_key)
        )
        if official_gemini_inline and (
            media_route != "local_video_bucket_inline"
            or locked_protocol != AI_PROTOCOL_GEMINI_GENERATE_CONTENT
            or locked_input != VIDEO_INPUT_INLINE
            or resolved_protocol != AI_PROTOCOL_GEMINI_GENERATE_CONTENT
        ):
            raise NativeVideoRequiredError(
                "述影 API 官方 Gemini 只允许 gemini-generate-content 的 inlineData；"
                "Files、relay URL 和客户桶 URL 均已关闭。"
            )
        for item in media:
            requested_input = item["input"]
            if official_gemini_inline and (
                requested_input != VIDEO_INPUT_INLINE
                or not item["url"].lower().startswith("data:")
            ):
                raise NativeVideoRequiredError(
                    "述影 API 官方 Gemini 视频必须使用本机 videoBucket 的 inlineData；"
                    "fileUri、relay URL 和普通 HTTP 视频 URL 均已关闭。"
                )
            server_media = self._is_shuying_server_media_url(item["url"])
            if server_media and media_route != "local_video_bucket_relay_url":
                raise NativeVideoRequiredError(
                    "native video media URL cannot point to a ShuYing server"
                )
            if resolved_protocol == PROTOCOL_GEMINI_NATIVE and requested_input == VIDEO_INPUT_URL:
                if not self.is_gemini_files_uri(item["url"]):
                    raise NativeVideoRequiredError(
                        "Gemini fileData requires a Gemini Files API URI; ordinary HTTP bucket URLs "
                        "cannot be sent as fileUri"
                    )
                requested_input = VIDEO_INPUT_GEMINI_FILE
            plan = negotiate_native_video_transport(
                provider,
                resolved_protocol,
                model,
                requested_input,
                provider_key=provider_key,
            )
            requested_identity = {
                "provider": plan.provider,
                "protocol": plan.protocol,
                "model": plan.selected_model,
                "input": plan.video_input,
            }
            locked_identity = {
                "provider": locked_provider,
                "protocol": locked_protocol,
                "model": locked_model,
                "input": locked_input,
            }
            drift = {
                key: (locked_identity[key], requested_identity[key])
                for key in locked_identity
                if locked_identity[key] != requested_identity[key]
            }
            if drift:
                details = "; ".join(
                    f"{key}: locked={old!r}, requested={new!r}"
                    for key, (old, new) in drift.items()
                )
                raise NativeVideoRequiredError(
                    f"native video task route drift: {details}; model fallback is forbidden"
                )
            if media_route == "user_bucket_signed_url":
                parsed = urlsplit(item["url"])
                if requested_input != VIDEO_INPUT_URL or parsed.scheme != "https" or not parsed.query:
                    raise NativeVideoRequiredError(
                        "user_bucket_signed_url requires the locked video_url input and a signed HTTPS URL"
                    )
        return tuple(media)

    def openai_content_part_to_gemini_part(self, part):
        if isinstance(part, str):
            return {"text": part}
        if not isinstance(part, dict):
            return None
        part_type = str(part.get("type") or "").strip()
        if part_type == "text" or "text" in part:
            text = part.get("text")
            return {"text": str(text or "")} if text is not None else None
        if part_type in {"image_url", "video_url", "audio_url"} or part.get("image_url") or part.get("video_url") or part.get("audio_url"):
            media_kind = (
                part_type
                if part_type in {"image_url", "video_url", "audio_url"}
                else "video_url" if part.get("video_url") else "audio_url" if part.get("audio_url") else "image_url"
            )
            payload = part.get("image_url") or part.get("video_url") or part.get("audio_url") or {}
            if isinstance(payload, dict):
                url = payload.get("url") or payload.get("uri") or payload.get("fileUri")
                mime_type = payload.get("mime_type") or payload.get("mimeType") or ""
                video_metadata = payload.get("video_metadata") or payload.get("videoMetadata")
            else:
                url = payload
                mime_type = ""
                video_metadata = None
            mime, data = self.split_gemini_data_url(url)
            normalized_video_metadata = {}
            media_processing = None
            if media_kind == "video_url" and isinstance(video_metadata, dict):
                start_offset = video_metadata.get("start_offset") or video_metadata.get("startOffset")
                end_offset = video_metadata.get("end_offset") or video_metadata.get("endOffset")
                fps = video_metadata.get("fps")
                media_processing = video_metadata.get("media_processing") or video_metadata.get("mediaProcessing")
                if str(start_offset or "").strip():
                    normalized_video_metadata["startOffset"] = str(start_offset).strip()
                if str(end_offset or "").strip():
                    normalized_video_metadata["endOffset"] = str(end_offset).strip()
                if fps is not None:
                    normalized_video_metadata["fps"] = fps
            if data:
                result = {"inlineData": {"mimeType": mime_type or mime, "data": data}}
                if normalized_video_metadata:
                    result["videoMetadata"] = normalized_video_metadata
                if media_processing is not None:
                    if str(media_processing).strip().upper() not in {"STATIC", "AGENTIC", "MEDIA_PROCESSING_UNSPECIFIED"}:
                        raise NativeVideoRequiredError("video_metadata.media_processing must be STATIC or AGENTIC")
                    result["mediaProcessing"] = str(media_processing).strip().upper()
                return result
            if url:
                default_mime = "video/mp4" if media_kind == "video_url" else "audio/mpeg" if media_kind == "audio_url" else "image/jpeg"
                if media_kind == "video_url" and not self.is_gemini_files_uri(url):
                    raise NativeVideoRequiredError(
                        "Gemini fileData requires a Gemini Files API URI; ordinary HTTP bucket URLs "
                        "cannot be sent as fileUri"
                    )
                result = {
                    "fileData": {
                        "mimeType": mime_type or default_mime,
                        "fileUri": str(url),
                    }
                }
                if normalized_video_metadata:
                    result["videoMetadata"] = normalized_video_metadata
                if media_processing is not None:
                    if str(media_processing).strip().upper() not in {"STATIC", "AGENTIC", "MEDIA_PROCESSING_UNSPECIFIED"}:
                        raise NativeVideoRequiredError("video_metadata.media_processing must be STATIC or AGENTIC")
                    result["mediaProcessing"] = str(media_processing).strip().upper()
                return result
        if part_type == "input_audio" or part.get("input_audio"):
            payload = part.get("input_audio") or {}
            if isinstance(payload, dict):
                data = payload.get("data")
                fmt = str(payload.get("format") or "wav").strip().lower()
                default_mime_type = "audio/mpeg" if fmt == "mp3" else f"audio/{fmt}"
                mime_type = payload.get("mime_type") or payload.get("mimeType") or default_mime_type
                if data:
                    return {"inlineData": {"mimeType": mime_type, "data": str(data)}}
        return None

    def openai_message_content_to_gemini_parts(self, content):
        if isinstance(content, list):
            parts = []
            for item in content:
                converted = self.openai_content_part_to_gemini_part(item)
                if converted:
                    parts.append(converted)
            return parts or [{"text": ""}]
        return [{"text": str(content or "")}]

    def normalize_gemini_native_schema(self, schema):
        if isinstance(schema, list):
            return [self.normalize_gemini_native_schema(item) for item in schema]
        if not isinstance(schema, dict):
            return schema
        result = {}
        for key, value in schema.items():
            if key == "type" and isinstance(value, str):
                result[key] = value.upper()
            elif key in {"properties", "$defs", "definitions"} and isinstance(value, dict):
                result[key] = {
                    prop_key: self.normalize_gemini_native_schema(prop_value)
                    for prop_key, prop_value in value.items()
                }
            else:
                result[key] = self.normalize_gemini_native_schema(value)
        return result

    def add_gemini_property_ordering_to_schema(self, schema):
        if isinstance(schema, list):
            return [self.add_gemini_property_ordering_to_schema(item) for item in schema]
        if not isinstance(schema, dict):
            return schema
        result = {}
        for key, value in schema.items():
            if key == "properties" and isinstance(value, dict):
                result[key] = {
                    prop_key: self.add_gemini_property_ordering_to_schema(prop_value)
                    for prop_key, prop_value in value.items()
                }
            else:
                result[key] = self.add_gemini_property_ordering_to_schema(value)
        properties = result.get("properties")
        if isinstance(properties, dict) and "propertyOrdering" not in result:
            result["propertyOrdering"] = list(properties.keys())
        return result

    def add_gemini_property_ordering_to_response_format(self, response_format):
        if not isinstance(response_format, dict):
            return response_format
        if str(response_format.get("type") or "").strip().lower() != "json_schema":
            return response_format
        json_schema = response_format.get("json_schema")
        if not isinstance(json_schema, dict) or not isinstance(json_schema.get("schema"), dict):
            return response_format
        result = deepcopy(response_format)
        result["json_schema"]["schema"] = self.add_gemini_property_ordering_to_schema(
            result["json_schema"]["schema"]
        )
        return result

    def build_gemini_response_schema(self, schema):
        if isinstance(schema, list):
            return [self.build_gemini_response_schema(item) for item in schema]
        if not isinstance(schema, dict):
            return schema

        result = {}
        raw_type = schema.get("type")
        if isinstance(raw_type, list):
            non_null_types = [
                str(item).strip().lower()
                for item in raw_type
                if isinstance(item, str) and str(item).strip().lower() != "null"
            ]
            if any(isinstance(item, str) and str(item).strip().lower() == "null" for item in raw_type):
                result["nullable"] = True
            if len(non_null_types) == 1 and non_null_types[0] in {
                "string", "number", "integer", "boolean", "array", "object"
            }:
                result["type"] = non_null_types[0]
        elif isinstance(raw_type, str):
            lowered_type = raw_type.strip().lower()
            if lowered_type == "null":
                result["nullable"] = True
            elif lowered_type in {"string", "number", "integer", "boolean", "array", "object"}:
                result["type"] = lowered_type

        if isinstance(schema.get("nullable"), bool):
            result["nullable"] = schema["nullable"]

        for union_key in ("anyOf", "oneOf"):
            branches = schema.get(union_key)
            if isinstance(branches, list) and branches:
                non_null_branches = []
                saw_null = False
                for branch in branches:
                    if isinstance(branch, dict) and str(branch.get("type") or "").strip().lower() == "null":
                        saw_null = True
                    elif isinstance(branch, dict):
                        converted = self.build_gemini_response_schema(branch)
                        if isinstance(converted, dict) and converted:
                            non_null_branches.append(converted)
                if saw_null:
                    result["nullable"] = True
                if len(non_null_branches) == 1 and "type" not in result and "properties" not in schema:
                    merged = dict(non_null_branches[0])
                    if result.get("nullable"):
                        merged["nullable"] = True
                    for meta_key in ("title", "description"):
                        if isinstance(schema.get(meta_key), str) and meta_key not in merged:
                            merged[meta_key] = schema[meta_key]
                    return merged
                if non_null_branches:
                    result["anyOf"] = non_null_branches
                break

        for text_key in ("title", "description"):
            if isinstance(schema.get(text_key), str):
                result[text_key] = schema[text_key]

        if "const" in schema and "enum" not in schema and isinstance(schema["const"], str):
            result["enum"] = [schema["const"]]
            result.setdefault("type", "string")
        elif isinstance(schema.get("enum"), list):
            enum_values = [item for item in schema["enum"] if isinstance(item, str)]
            if enum_values:
                result["enum"] = enum_values
                result.setdefault("type", "string")

        for int_key in ("minItems", "maxItems", "minLength", "maxLength"):
            val = schema.get(int_key)
            if isinstance(val, int) and not isinstance(val, bool):
                result[int_key] = val

        for num_key in ("minimum", "maximum"):
            val = schema.get(num_key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                result[num_key] = val

        if isinstance(schema.get("items"), dict):
            converted_items = self.build_gemini_response_schema(schema["items"])
            if isinstance(converted_items, dict) and converted_items:
                result["items"] = converted_items

        properties = schema.get("properties")
        if isinstance(properties, dict):
            result["type"] = result.get("type") or "object"
            converted_props = {}
            for prop_key, prop_value in properties.items():
                converted_prop = self.build_gemini_response_schema(prop_value)
                if isinstance(converted_prop, dict):
                    converted_props[str(prop_key)] = converted_prop
            result["properties"] = converted_props
            raw_required = schema.get("required")
            if isinstance(raw_required, list):
                req = [str(k) for k in raw_required if str(k) in converted_props]
                if req:
                    result["required"] = req
            raw_ordering = schema.get("propertyOrdering")
            if isinstance(raw_ordering, list):
                ordering = [str(k) for k in raw_ordering if str(k) in converted_props]
            else:
                ordering = list(converted_props.keys())
            if ordering:
                result["propertyOrdering"] = ordering

        return result

    def gemini_native_response_config_from_response_format(self, response_format):
        if not isinstance(response_format, dict):
            return {}
        format_type = str(response_format.get("type") or "").strip().lower()
        if format_type == "json_object":
            return {"responseMimeType": "application/json"}
        if format_type != "json_schema":
            return {}
        json_schema = response_format.get("json_schema")
        if not isinstance(json_schema, dict):
            return {"responseMimeType": "application/json"}
        schema = json_schema.get("schema")
        config = {"responseMimeType": "application/json"}
        if isinstance(schema, dict):
            ordered_schema = self.add_gemini_property_ordering_to_schema(schema)
            config["responseJsonSchema"] = ordered_schema
            response_schema = self.build_gemini_response_schema(ordered_schema)
            if isinstance(response_schema, dict) and response_schema:
                config["responseSchema"] = response_schema
        return config

    def gemini_native_safety_settings_from_payload(self, payload):
        payload = payload if isinstance(payload, Mapping) else {}
        extra_body = payload.get("extra_body")
        google = extra_body.get("google") if isinstance(extra_body, Mapping) else {}
        if not isinstance(google, Mapping):
            google = {}
        return self.normalize_gemini_safety_settings(
            google.get("safety_settings") or google.get("safetySettings")
        )

    def build_gemini_native_payload(self, messages, chat_payload):
        system_parts = []
        contents = []
        for message in messages or []:
            if not isinstance(message, dict):
                continue
            role = str(message.get("role") or "user").strip().lower()
            parts = self.openai_message_content_to_gemini_parts(message.get("content"))
            if role == "system":
                system_parts.extend(parts)
                continue
            gemini_role = "model" if role in {"assistant", "model"} else "user"
            if contents and contents[-1].get("role") == gemini_role:
                contents[-1].setdefault("parts", []).extend(parts)
            else:
                contents.append({"role": gemini_role, "parts": parts})
        if not contents:
            contents = [{"role": "user", "parts": [{"text": ""}]}]
        generation_config = {
            "temperature": chat_payload.get("temperature"),
            "maxOutputTokens": chat_payload.get("max_tokens"),
            "topP": chat_payload.get("top_p"),
            "topK": chat_payload.get("top_k"),
            "seed": chat_payload.get("seed"),
        }
        stop = chat_payload.get("stop") or chat_payload.get("stop_sequences")
        if stop:
            generation_config["stopSequences"] = stop if isinstance(stop, list) else [stop]
        generation_config = {key: value for key, value in generation_config.items() if value is not None}
        thinking_config = chat_payload.get("_gemini_thinking_config")
        if isinstance(thinking_config, dict) and thinking_config:
            generation_config["thinkingConfig"] = dict(thinking_config)
        generation_config.update(
            self.gemini_native_response_config_from_response_format(
                chat_payload.get("response_format")
            )
        )
        native_payload = {"contents": contents, "generationConfig": generation_config}
        safety_settings = self.gemini_native_safety_settings_from_payload(chat_payload)
        if safety_settings:
            native_payload["safetySettings"] = safety_settings
        if system_parts:
            native_payload["systemInstruction"] = {"parts": system_parts}
        return native_payload

    def normalize_gemini_native_finish_reason(self, finish_reason):
        value = str(finish_reason or "").strip().upper()
        if not value:
            return None
        if value == "STOP":
            return "stop"
        if value in {"MAX_TOKENS", "MAX_OUTPUT_TOKENS"}:
            return "length"
        if value in {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII"}:
            return "content_filter"
        return value.lower()

    def extract_gemini_native_text(self, payload):
        if not isinstance(payload, dict):
            return ""
        chunks = []
        for candidate in payload.get("candidates") or []:
            if not isinstance(candidate, dict):
                continue
            content = candidate.get("content") if isinstance(candidate.get("content"), dict) else {}
            for part in content.get("parts") or []:
                if not isinstance(part, dict) or part.get("thought"):
                    continue
                text = part.get("text")
                if isinstance(text, str) and text:
                    chunks.append(text)
        return "".join(chunks)

    def convert_gemini_native_response(self, payload):
        feedback = payload.get("promptFeedback") if isinstance(payload, dict) else None
        block_reason = feedback.get("blockReason") if isinstance(feedback, dict) else None
        if block_reason and block_reason != "BLOCK_REASON_UNSPECIFIED":
            raise AINoVisibleTextError(
                model=str(payload.get("modelVersion") or ""),
                usage=payload.get("usageMetadata"),
                block_reason=block_reason,
                failure_layer="model_input_blocked",
            )
        text = self.extract_gemini_native_text(payload).strip()
        finish_reason = None
        finish_message = None
        safety_ratings = None
        saw_reasoning = False
        if isinstance(payload, dict):
            for candidate in payload.get("candidates") or []:
                if isinstance(candidate, dict):
                    content = candidate.get("content") if isinstance(candidate.get("content"), dict) else {}
                    saw_reasoning = saw_reasoning or any(
                        isinstance(part, dict) and bool(part.get("thought"))
                        for part in content.get("parts") or []
                    )
                    finish_reason = candidate.get("finishReason") or finish_reason
                    finish_message = candidate.get("finishMessage") or finish_message
                    safety_ratings = candidate.get("safetyRatings") or safety_ratings
                    break
        if finish_reason in {
            "SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII",
            "IMAGE_SAFETY", "IMAGE_PROHIBITED_CONTENT",
        }:
            raise AINoVisibleTextError(
                model=str(payload.get("modelVersion") or ""),
                finish_reason=finish_reason,
                usage=payload.get("usageMetadata"),
                failure_layer="model_output_blocked",
            )
        if not text:
            raise AINoVisibleTextError(
                model=str(payload.get("modelVersion") or "") if isinstance(payload, dict) else "",
                finish_reason=str(finish_reason or ""),
                usage=payload.get("usageMetadata") if isinstance(payload, dict) else None,
                saw_reasoning=saw_reasoning,
            )
        choice = {
            "message": {"content": text},
            "finish_reason": self.normalize_gemini_native_finish_reason(finish_reason),
            "native_finish_reason": finish_reason,
        }
        if finish_message is not None:
            choice["finish_message"] = finish_message
        if safety_ratings is not None:
            choice["safety_ratings"] = safety_ratings
        response = {"choices": [choice]}
        if isinstance(payload, dict):
            if payload.get("usageMetadata") is not None:
                response["usage"] = payload.get("usageMetadata")
            if payload.get("modelVersion"):
                response["model"] = payload.get("modelVersion")
        return response

    def apply_gateway_task_system_prompt(self, messages, task_kind):
        prompt = get_ai_task_gateway_system_prompt(task_kind)
        current_messages = list(messages or [])
        if not prompt:
            return current_messages
        if current_messages and isinstance(current_messages[0], dict) and current_messages[0].get("role") == "system":
            first = dict(current_messages[0])
            first["content"] = str(first.get("content") or "").rstrip() + "\n\n" + prompt
            return [first] + current_messages[1:]
        return [{"role": "system", "content": prompt}] + current_messages

    def is_request_model_placeholder(self, model):
        value = str(model or "").strip()
        if value in {
            "",
            "自动",
            "鑷姩",
            "自动选择模型",
            "自动选择最快视觉模型",
            "未识别到视觉模型",
        }:
            return True
        if value and set(value) == {"?"}:
            return True
        return "自动选择" in value or "未识别到" in value

    def normalize_request_model_alias(self, model):
        return normalize_ai_model_alias(model)

    def resolve_request_model(self, provider, requested_model=None):
        requested_model = self.normalize_request_model_alias(requested_model)
        if requested_model and not self.is_request_model_placeholder(requested_model):
            return requested_model
        provider_model = self.normalize_request_model_alias(provider.get("model", ""))
        if provider_model and not self.is_request_model_placeholder(provider_model):
            return provider_model
        for option_key in ("model_options", "available_model_options", "vision_model_options"):
            options = provider.get(option_key, [])
            if isinstance(options, str):
                options = [
                    item.strip()
                    for item in options.replace("，", ",").replace("；", ";").replace("\n", ",").split(",")
                    if item.strip()
                ]
            if isinstance(options, (list, tuple)):
                for option in options:
                    option = self.normalize_request_model_alias(option)
                    if option and not self.is_request_model_placeholder(option):
                        return option
        return ""

    def build_chat_payload(self, messages, provider_key=None, **overrides):
        gateway_task_kind = str(overrides.pop("_gateway_task_kind", None) or "").strip()
        if not gateway_task_kind:
            gateway_task_kind = pop_ai_task_kind(overrides)
        else:
            strip_ai_task_internal_options(overrides)
        original_messages = list(messages or [])
        explicit_payload_keys = {key for key, value in overrides.items() if value is not None}
        locked_long_form_task = gateway_task_kind in {
            "video_copywriting_full_generation",
            "video_recognition_script_generation",
            "video_recognition_script_plan",
            "video_recognition_script_segment_generation",
            "video_recognition_script_segment_verification",
        }
        strict_long_form_machine_task = gateway_task_kind in {
            "video_recognition_script_plan",
            "video_recognition_script_segment_verification",
        }
        for key in ("request_timeout", "_request_timeout", "transport_timeout", "_transport_timeout"):
            overrides.pop(key, None)
        length_contract = None
        for key in OUTPUT_LENGTH_CONTRACT_OPTION_KEYS:
            if key in overrides and length_contract is None:
                length_contract = coerce_output_length_contract(overrides.pop(key), task_kind=gateway_task_kind)
            else:
                overrides.pop(key, None)
        strip_ai_task_internal_options(overrides)
        if length_contract is None and not strict_long_form_machine_task:
            length_contract = infer_output_length_contract_from_messages(
                original_messages,
                task_kind=gateway_task_kind,
            )
        messages = self.apply_gateway_task_system_prompt(messages, gateway_task_kind)
        _, provider = self.get_provider(provider_key)
        request_config = dict(self.settings.get("request", {}))
        model = self.resolve_request_model(provider, overrides.pop("model", None))
        requested_temperature = overrides.pop("temperature", None)
        explicit_sampling_values = {
            "temperature": requested_temperature,
            **{
                key: overrides.get(key)
                for key in ("top_p", "seed", "reasoning_effort")
                if key in explicit_payload_keys
            },
        }
        customer_rewrite_delivery_task = self.is_customer_rewrite_delivery_task(
            gateway_task_kind
        )
        # There is deliberately no app-wide output-token fallback.  A fixed
        # value cannot fit both a short utility call and a customer-selected
        # long-form delivery.  When a length contract exists, its shared
        # cross-vendor planner below derives the budget from this request's
        # current target; without one, omit the field and let the selected
        # provider apply its documented default.  The sole protocol exception
        # is a capability-confirmed native Claude Messages call, whose required
        # request-derived value is added at the final compatibility boundary.
        # A caller-supplied non-null value remains an explicit request budget.
        requested_max_tokens = overrides.pop("max_tokens", None)
        explicit_max_tokens = "max_tokens" in explicit_payload_keys
        if (
            requested_temperature is None
            and not locked_long_form_task
            and not customer_rewrite_delivery_task
        ):
            requested_temperature = request_config.get("temperature", 0.7)
        payload = {
            "model": model,
            "messages": messages,
            "stream": False,
        }
        if requested_max_tokens is not None:
            payload["max_tokens"] = requested_max_tokens
        if requested_temperature is not None:
            payload["temperature"] = requested_temperature
        provider_payload_overrides = provider.get("payload_overrides", {})
        # A feature can supply a fully request-shaped output allowance without
        # also carrying an OutputLengthContract (for example compact analysis
        # JSON whose exact envelope is measured at the feature boundary).
        # That explicit live allowance is just as authoritative as a length
        # contract: nested provider ``extra_body`` caps or thinking budgets
        # must not survive the merge and silently override it.
        dynamic_budget_request = (
            bool(length_contract)
            or bool(explicit_max_tokens and requested_max_tokens is not None)
            or self.is_model_managed_reasoning_task(gateway_task_kind)
            or bool(
                is_claude_model(model, provider)
                and self.has_claude_model_managed_shared_output_ceiling(
                    provider,
                    model,
                )
            )
        )
        if dynamic_budget_request:
            provider_payload_overrides = (
                self.sanitize_provider_payload_overrides_for_dynamic_budget(
                    provider_payload_overrides
                )
            )
        if isinstance(provider_payload_overrides, dict):
            payload.update(provider_payload_overrides)
        task_payload_overrides = get_ai_task_payload_overrides(gateway_task_kind, model=model)
        if isinstance(task_payload_overrides, dict):
            payload.update(self.remove_task_reasoning_defaults(task_payload_overrides))
        payload.update({key: value for key, value in overrides.items() if value is not None})
        # Internal validation evidence must not count as an explicit upstream
        # field.  It stays in the local payload only until the family adapter
        # has preserved the already validated vendor control.
        explicit_payload_keys.discard(self.USER_REASONING_SELECTION_MARKER)
        if "model" in explicit_payload_keys:
            # A preset may offer a default model, but it cannot replace the
            # model the active feature/user selected for this request.  The
            # dynamic budget was calculated for this exact model as well.
            payload["model"] = model
        if explicit_max_tokens:
            # ``max_tokens`` supplied by a feature is that feature's live
            # request plan.  Provider/task presets are defaults and must not
            # replace it with a stale fixed ceiling.  Family adapters below
            # may rename this one authoritative value for their protocol.
            payload["max_tokens"] = requested_max_tokens
            payload.pop("max_completion_tokens", None)
            payload.pop("max_output_tokens", None)
        if locked_long_form_task:
            payload["messages"] = messages
            if "model" in explicit_payload_keys:
                payload["model"] = model
            if "temperature" in explicit_payload_keys:
                payload["temperature"] = requested_temperature
            else:
                # Provider presets are allowed for transport compatibility, but
                # must not silently replace the selected model's own sampling
                # default for a customer-facing full script.
                payload.pop("temperature", None)
            if "max_tokens" in explicit_payload_keys:
                payload["max_tokens"] = requested_max_tokens
                payload.pop("max_completion_tokens", None)
            if gateway_task_kind in {
                "video_recognition_script_plan",
                "video_recognition_script_segment_verification",
            }:
                payload["stream"] = False
        if self.is_customer_full_script_task(gateway_task_kind):
            # Do not let a page setting, upstream heuristic, or provider preset
            # turn into a made-up cross-model sampler.  Length is enforced by
            # the request contract and read-only review, not by overriding the
            # selected model's own sampling defaults.
            for sampling_key in ("temperature", "top_p", "seed"):
                payload.pop(sampling_key, None)
        if length_contract:
            payload_length_contract = (
                self.derive_claude_plain_rewrite_delivery_length_contract(
                    length_contract,
                    provider=provider,
                    model=payload.get("model"),
                    task_kind=gateway_task_kind,
                )
            )
            payload = apply_output_length_contract_to_payload(
                payload,
                provider=provider,
                task_kind=gateway_task_kind,
                contract=payload_length_contract,
            )
            if explicit_max_tokens:
                # The contract still supplies its prompt and stop controls,
                # but an actual caller budget must not be raised, lowered, or
                # replaced by the generic length estimator.  New API forwards
                # a nonzero OpenAI-compatible max_tokens value to Claude, and
                # the same pass-through rule is the safest cross-vendor
                # behavior here; family adapters below only rename the field
                # when their protocol requires it.
                # Keep the existing Claude dialogue capability check: a
                # validated provider hard ceiling below the delivery floor is
                # not a negotiable caller preference and must fail before a
                # paid request rather than silently produce an impossible
                # script.  Its return value is intentionally ignored so a
                # valid explicit caller budget remains unchanged.
                self.plan_claude_dialogue_narration_output_budget(
                    payload_length_contract,
                    payload.get("model"),
                    provider,
                    requested_max_tokens,
                )
                payload["max_tokens"] = requested_max_tokens
                payload.pop("max_completion_tokens", None)
            else:
                payload = self.apply_claude_dialogue_narration_output_budget(
                    payload,
                    payload_length_contract,
                    provider,
                    requested_max_tokens,
                )
        claude_reserve_task_kind = (
            str(getattr(length_contract, "task_kind", "") or "").strip()
            if length_contract is not None
            else ""
        ) or gateway_task_kind
        if (
            length_contract is not None
            and is_claude_model(payload.get("model"), provider)
            and self.should_mark_claude_shared_output_headroom_contract(
                length_contract,
                task_kind=claude_reserve_task_kind,
            )
        ):
            payload[self._CLAUDE_SHARED_OUTPUT_HEADROOM_MARKER] = True
        if (
            gateway_task_kind == "video_recognition_script_segment_generation"
            and explicit_max_tokens
        ):
            # Segment generation is still a concrete caller request.  Do not
            # silently clamp its supplied ceiling to an unrelated length
            # estimate; protocol-specific normalization happens later.
            payload["max_tokens"] = requested_max_tokens
            payload.pop("max_completion_tokens", None)
        if (
            gateway_task_kind in {
                "video_copywriting_full_generation",
                "video_recognition_script_generation",
                "video_recognition_script_plan",
                "video_recognition_script_segment_generation",
                "video_recognition_script_segment_verification",
                "video_recognition_script_quality_review",
            }
            and (is_gpt_model(model) or is_openai_reasoning_model(model))
            and payload.get("max_tokens")
            and "max_completion_tokens" not in payload
        ):
            payload["max_completion_tokens"] = payload.get("max_tokens")
        payload = self.apply_model_family_request_optimizations(
            provider,
            payload,
            task_kind=gateway_task_kind,
            explicit_payload_keys=explicit_payload_keys,
        )
        if (
            not self.is_model_managed_reasoning_task(gateway_task_kind)
            or bool(payload.get(self.USER_REASONING_SELECTION_MARKER, False))
        ):
            self.apply_gemini_thinking_options(provider, payload)
        self.apply_gemini_safety_options(provider, payload)
        self.apply_glm_openai_chat_compatibility(payload, task_kind=gateway_task_kind)
        preserve_explicit_gemini_reasoning_effort = (
            is_gemini_model(model)
            and "gemini_thinking_level" in explicit_payload_keys
            and payload.get("reasoning_effort") is not None
        )
        if customer_rewrite_delivery_task:
            # Apply this after task profiles and model-family transformations:
            # they may add legacy defaults after the caller has built its
            # request.  Deliberate caller values remain an explicit override.
            # A generic OpenAI-compatible Gemini gateway translates an
            # explicit Gemini thinking level to ``reasoning_effort`` above;
            # retain that translated caller value while continuing to remove
            # every unrequested default.
            for sampling_key in ("temperature", "top_p", "seed", "reasoning_effort"):
                if sampling_key in explicit_payload_keys:
                    payload[sampling_key] = explicit_sampling_values[sampling_key]
                elif (
                    sampling_key == "reasoning_effort"
                    and preserve_explicit_gemini_reasoning_effort
                ):
                    continue
                else:
                    payload.pop(sampling_key, None)
        payload = self.apply_claude_request_compatibility(
            provider,
            payload,
            task_kind=claude_reserve_task_kind,
        )
        payload = apply_openai_reasoning_output_budget_to_payload(
            payload,
            contract=length_contract,
            provider=provider,
            provider_key=provider_key,
            reasoning_selection_explicit=bool(
                payload.get(self.USER_REASONING_SELECTION_MARKER, False)
            ),
        )
        if self.should_omit_claude_compatible_response_format(
            provider,
            payload.get("model"),
            task_kind=claude_reserve_task_kind,
        ):
            # The selected prompt still demands the exact JSON ledger and the
            # response is still strictly parsed/assembled locally.  Remove
            # only a known-unenforced compatible-gateway control; retain the
            # dynamic visible-output budget and every other model family.
            payload.pop("response_format", None)
        if (
            self.needs_claude_native_required_max_tokens(provider, payload.get("model"))
            and not any(
                self._claude_native_positive_integer(payload.get(token_key)) > 0
                for token_key in ("max_tokens", "max_output_tokens", "max_completion_tokens")
            )
        ):
            payload["max_tokens"] = self.claude_native_required_max_tokens(
                payload.get("messages") or messages,
                provider=provider,
                contract=length_contract,
                task_kind=claude_reserve_task_kind,
                model=payload.get("model"),
                system=payload.get("system"),
            )
        payload = self.enforce_non_claude_provider_output_token_cap(
            provider,
            payload,
            contract=length_contract,
        )
        payload.pop(self.USER_REASONING_SELECTION_MARKER, None)
        return payload

    def litellm_chat(self, messages, provider_key=None, provider=None, **overrides):
        litellm_module = self.litellm_loader()
        if litellm_module is None:
            raise ValueError("当前环境未安装 LiteLLM，暂时无法使用该适配器。")
        key, active_provider = self.get_provider(provider_key)
        provider = provider or active_provider
        timeout = self.pop_request_timeout_override(overrides)
        payload = self.build_chat_payload(messages, provider_key=key, **overrides)
        request_kwargs = dict(payload)
        request_kwargs["timeout"] = timeout
        request_kwargs["api_key"] = provider.get("api_key", "")
        if provider.get("base_url"):
            request_kwargs["api_base"] = provider.get("base_url")
        try:
            response = litellm_module.completion(**request_kwargs)
        except Exception as error:
            message = self.redactor(str(error))
            if self.retry_checker(error):
                raise AITransientError(message) from error
            raise RuntimeError(message) from error
        if hasattr(response, "model_dump"):
            response = response.model_dump()
        elif not isinstance(response, dict):
            response = json.loads(json.dumps(response, default=lambda item: getattr(item, "__dict__", str(item))))
        return self.raise_for_claude_reasoning_only_response(response, payload, provider=provider)

    def litellm_chat_stream(self, messages, provider_key=None, provider=None, on_delta=None, **overrides):
        litellm_module = self.litellm_loader()
        if litellm_module is None:
            raise ValueError("当前环境未安装 LiteLLM，暂时无法使用该适配器。")
        key, active_provider = self.get_provider(provider_key)
        provider = provider or active_provider
        timeout = self.pop_request_timeout_override(overrides)
        should_stop_stream = overrides.pop("_stream_should_stop", None)
        cancel_event = overrides.pop("_stream_cancel_event", None)
        stream_activity_callback = overrides.pop("_stream_activity_callback", None)
        require_terminal_finish_reason = bool(
            overrides.pop("_require_terminal_finish_reason", False)
        )
        emit_immediately = bool(overrides.pop("_stream_emit_immediately", False))
        # Kept as a consumed compatibility option only.  Anthropic streams may
        # legally emit message/thinking events before the first text delta, so
        # a separate first-visible-text deadline must not shorten the request.
        overrides.pop("_claude_first_visible_text_timeout", None)
        overrides.pop("_stream_total_timeout", None)
        overrides["stream"] = True
        payload = self.build_chat_payload(messages, provider_key=key, **overrides)
        request_kwargs = dict(payload)
        request_kwargs["timeout"] = timeout
        request_kwargs["api_key"] = provider.get("api_key", "")
        if provider.get("base_url"):
            request_kwargs["api_base"] = provider.get("base_url")
        chunks = []
        last_payload = None
        finish_metadata = {}
        saw_reasoning = False
        stream_started = time.monotonic()
        sse_event_count = 0
        sse_event_types = set()
        stream_chars = 0
        last_emit_at = 0.0
        last_emit_chars = 0

        def emit_delta(piece="", force=False):
            nonlocal last_emit_at, last_emit_chars
            if not on_delta or not chunks:
                return True
            now = time.monotonic()
            if (
                not emit_immediately
                and not force
                and now - last_emit_at < 0.18
                and stream_chars - last_emit_chars < 260
            ):
                return True
            full_text = "".join(chunks)
            last_emit_at = now
            last_emit_chars = stream_chars
            return on_delta(piece, full_text) is not False

        try:
            response = litellm_module.completion(**request_kwargs)
            if isinstance(response, dict) or hasattr(response, "model_dump"):
                response = response.model_dump() if hasattr(response, "model_dump") else response
                return self.raise_for_claude_reasoning_only_response(response, payload, provider=provider)
            cancel_watch_finished = threading.Event()

            def close_litellm_stream():
                while not cancel_watch_finished.is_set():
                    if cancel_event.wait(0.1):
                        close = getattr(response, "close", None)
                        if callable(close):
                            try:
                                close()
                            except Exception:
                                pass
                        return

            if cancel_event is not None and callable(getattr(cancel_event, "wait", None)):
                threading.Thread(
                    target=close_litellm_stream,
                    name="shuying-litellm-stream-cancel",
                    daemon=True,
                ).start()
            try:
                for item in response:
                    if hasattr(item, "model_dump"):
                        stream_payload = item.model_dump()
                    elif isinstance(item, dict):
                        stream_payload = item
                    else:
                        stream_payload = json.loads(json.dumps(item, default=lambda part: getattr(part, "__dict__", str(part))))
                    last_payload = stream_payload
                    if isinstance(stream_payload, dict):
                        sse_event_count += 1
                        event_type = str(stream_payload.get("type") or "").strip().lower()
                        if event_type:
                            sse_event_types.add(event_type)
                        finish_metadata.update(self.extract_sse_chat_payload_finish_metadata(stream_payload))
                        saw_reasoning = saw_reasoning or self.sse_chat_payload_has_reasoning(stream_payload)
                        if callable(stream_activity_callback):
                            stream_activity_callback(
                                event_type=event_type,
                                saw_reasoning=self.sse_chat_payload_has_reasoning(stream_payload),
                            )
                    piece = self.extract_sse_chat_payload_delta(stream_payload)
                    if not piece:
                        continue
                    chunks.append(piece)
                    stream_chars += len(piece)
                    if callable(should_stop_stream) and should_stop_stream("".join(chunks)):
                        break
                    if emit_delta(piece) is False:
                        break
            finally:
                cancel_watch_finished.set()
        except AINoVisibleTextError:
            raise
        except Exception as error:
            if not bool(cancel_event is not None and cancel_event.is_set()):
                if self.retry_checker(error):
                    raise AITransientError(self.redactor(str(error))) from error
                raise RuntimeError(self.redactor(str(error))) from error
        emit_delta(force=True)
        content = "".join(chunks).strip()
        if content:
            finish_reason = str(finish_metadata.get("finish_reason") or "").strip()
            if require_terminal_finish_reason and not finish_reason:
                if self.stream_content_satisfies_declared_json_schema(content, payload):
                    finish_reason = "content_complete"
                    finish_metadata["finish_reason"] = finish_reason
                else:
                    raise AIIncompleteStreamError(
                        model=payload.get("model"),
                        content_chars=len(content),
                    )
            choice = {"message": {"content": content}}
            if finish_metadata.get("finish_reason") is not None:
                choice["finish_reason"] = finish_metadata.get("finish_reason")
            for key in ("finish_details", "native_finish_reason", "safety_ratings"):
                if finish_metadata.get(key) is not None:
                    choice[key] = finish_metadata.get(key)
            response_payload = {"choices": [choice]}
            if isinstance(last_payload, dict):
                for key in ("id", "model", "object", "created", "usage"):
                    if key in last_payload:
                        response_payload[key] = last_payload.get(key)
            if "usage" not in response_payload and finish_metadata.get("usage") is not None:
                response_payload["usage"] = finish_metadata.get("usage")
            for key in ("id", "model", "object", "created"):
                if key in finish_metadata and key not in response_payload:
                    response_payload[key] = finish_metadata.get(key)
            return response_payload
        finish_reason = str(finish_metadata.get("finish_reason") or "").strip().lower()
        usage = finish_metadata.get("usage")
        if isinstance(last_payload, dict) and isinstance(last_payload.get("usage"), dict):
            usage = last_payload.get("usage")
        if (
            saw_reasoning
            and finish_reason in {"length", "max_tokens", "max_output_tokens", "max_completion_tokens"}
        ):
            raise AIReasoningBudgetExhaustedError(
                model=payload.get("model"),
                finish_reason=finish_reason,
                usage=usage if isinstance(usage, dict) else {},
                max_tokens=payload.get(
                    "max_tokens",
                    payload.get("max_output_tokens", payload.get("max_completion_tokens")),
                ),
            )
        if is_claude_model(payload.get("model"), provider):
            raise AINoVisibleTextError(
                model=payload.get("model"),
                finish_reason=finish_reason,
                usage=usage if isinstance(usage, dict) else {},
                elapsed_seconds=time.monotonic() - stream_started,
                event_count=sse_event_count,
                event_types=sorted(sse_event_types),
                saw_reasoning=saw_reasoning,
                max_tokens=_payload_declared_max_tokens(payload),
            )
        if isinstance(last_payload, dict):
            return last_payload
        raise AITransientError("AI 接口返回流式响应但没有正文内容。")

    @staticmethod
    def _normalize_reasoning_finish_reason(value):
        normalized = str(value or "").strip().lower()
        if normalized in {"length", "max_tokens", "max_output_tokens", "max_completion_tokens"}:
            return "length"
        return normalized

    def _response_finish_reason(self, response):
        if not isinstance(response, dict):
            return ""
        metadata_extractor = getattr(self, "extract_sse_chat_payload_finish_metadata", None)
        metadata = metadata_extractor(response) if callable(metadata_extractor) else {}
        candidates = [
            metadata.get("finish_reason"),
            response.get("finish_reason"),
            response.get("stop_reason"),
        ]
        incomplete = response.get("incomplete_details")
        if isinstance(incomplete, dict):
            candidates.extend((incomplete.get("reason"), incomplete.get("type")))
        for candidate in candidates:
            normalized = self._normalize_reasoning_finish_reason(candidate)
            if normalized:
                return normalized
        return ""

    @staticmethod
    def _content_part_has_visible_text(part) -> bool:
        if isinstance(part, str):
            return bool(part.strip())
        if not isinstance(part, dict):
            return False
        part_type = str(part.get("type") or "").strip().lower()
        if (
            "thinking" in part_type
            or "reasoning" in part_type
            or "analysis" in part_type
            or (part_type and part_type not in {"text", "output_text", "text_delta"})
        ):
            return False
        return bool(str(part.get("text") or part.get("content") or "").strip())

    def _response_has_visible_text(self, response) -> bool:
        extractors = [
            getattr(self, "extract_text", None),
            getattr(self, "extract_response_text", None),
        ]
        for extractor in extractors:
            if not callable(extractor):
                continue
            try:
                if str(extractor(response) or "").strip():
                    return True
            except Exception:
                continue
        if not isinstance(response, dict):
            return False
        for key in ("output_text", "text"):
            if isinstance(response.get(key), str) and response.get(key).strip():
                return True
        native_content = response.get("content")
        if isinstance(native_content, str) and native_content.strip():
            return True
        if isinstance(native_content, list):
            for block in native_content:
                if self._content_part_has_visible_text(block):
                    return True
        for choice in response.get("choices") or []:
            if not isinstance(choice, dict):
                continue
            message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
            content = message.get("content", choice.get("text"))
            if isinstance(content, str) and content.strip():
                return True
            if isinstance(content, list) and any(
                self._content_part_has_visible_text(item) for item in content
            ):
                return True
        for item in response.get("output") or []:
            if not isinstance(item, dict):
                continue
            for content in item.get("content") or []:
                if self._content_part_has_visible_text(content):
                    return True
        return False

    def _response_has_reasoning(self, response) -> bool:
        checker = getattr(self, "sse_chat_payload_has_reasoning", None)
        if callable(checker) and checker(response):
            return True
        if not isinstance(response, dict):
            return False
        native_content = response.get("content")
        if isinstance(native_content, list):
            for block in native_content:
                if not isinstance(block, dict):
                    continue
                block_type = str(block.get("type") or "").strip().lower()
                if "thinking" in block_type or "reasoning" in block_type:
                    return True
                for key in ("reasoning_content", "reasoning", "thinking", "analysis"):
                    value = block.get(key)
                    if isinstance(value, str) and value:
                        return True
                    if isinstance(value, list) and value:
                        return True
        output = response.get("output")
        if not isinstance(output, list):
            return False
        for item in output:
            if not isinstance(item, dict):
                continue
            item_type = str(item.get("type") or "").strip().lower()
            if "reasoning" in item_type or "thinking" in item_type:
                return True
            for content in item.get("content") or []:
                if isinstance(content, dict):
                    content_type = str(content.get("type") or "").strip().lower()
                    if "reasoning" in content_type or "thinking" in content_type:
                        return True
        return False

    @staticmethod
    def _is_claude_shaped_thinking_response(response) -> bool:
        """Recognize the native Claude thinking body without trusting its model ID.

        Some mixed compatible gateways can return an Anthropic-shaped body for
        a non-Claude model.  ``content`` blocks with ``type=thinking`` plus
        Anthropic's ``stop_reason`` are not OpenAI Chat/Responses reasoning
        signals, so they must not be converted into a Claude recovery error
        solely because they contain hidden thought text.
        """

        if not isinstance(response, dict):
            return False
        if not response.get("stop_reason"):
            return False
        if response.get("choices") or response.get("output"):
            return False
        content = response.get("content")
        if not isinstance(content, list):
            return False
        for block in content:
            if not isinstance(block, dict):
                continue
            block_type = str(block.get("type") or "").strip().lower()
            if block_type in {"thinking", "redacted_thinking"}:
                return True
        return False

    @staticmethod
    def _response_has_tool_calls(response) -> bool:
        if not isinstance(response, dict):
            return False
        output = response.get("output")
        if isinstance(output, list):
            for item in output:
                if not isinstance(item, dict):
                    continue
                item_type = str(item.get("type") or "").strip().lower()
                if "tool" in item_type or item_type.endswith("_call"):
                    return True
        choices = response.get("choices")
        if isinstance(choices, list):
            for choice in choices:
                message = choice.get("message") if isinstance(choice, dict) else None
                if isinstance(message, dict) and message.get("tool_calls"):
                    return True
        return False

    def raise_for_claude_reasoning_only_response(self, response, payload, provider=None):
        """Reject a billed reasoning-only completion that has no visible text.

        Claude thinking is diagnostic-only.  It must neither leak into the
        returned copy nor trigger an implicit second paid request.  A
        non-Claude model can receive a Claude-shaped native body from a mixed
        gateway; preserve that body unchanged.  Keep genuine OpenAI
        Chat/Responses reasoning-only results terminal, however, because they
        use their own ``choices``/``output`` envelopes.
        """

        request_payload = payload if isinstance(payload, dict) else {}
        if (
            not is_claude_model(request_payload.get("model"), provider)
            and self._is_claude_shaped_thinking_response(response)
        ):
            return response
        if self._response_has_visible_text(response):
            return response
        if self._response_has_tool_calls(response):
            return response
        finish_reason = self._response_finish_reason(response)
        usage = response.get("usage") if isinstance(response, dict) else {}
        max_tokens = request_payload.get(
            "max_tokens",
            request_payload.get("max_output_tokens", request_payload.get("max_completion_tokens")),
        )
        saw_reasoning = self._response_has_reasoning(response)
        if saw_reasoning and finish_reason == "length":
            raise AIReasoningBudgetExhaustedError(
                model=request_payload.get("model"),
                finish_reason=finish_reason,
                usage=usage if isinstance(usage, dict) else {},
                max_tokens=max_tokens,
            )
        if is_claude_model(request_payload.get("model"), provider) and isinstance(response, dict):
            raise AINoVisibleTextError(
                model=request_payload.get("model"),
                finish_reason=finish_reason,
                usage=usage if isinstance(usage, dict) else {},
                saw_reasoning=saw_reasoning,
                max_tokens=_payload_declared_max_tokens(request_payload),
            )
        return response

    @staticmethod
    def _claude_native_exact_positive_integer(value):
        if isinstance(value, bool):
            return 0
        try:
            return max(0, int(value))
        except (TypeError, ValueError):
            return 0

    def learn_claude_native_observed_reasoning_reserve(
        self,
        provider,
        model,
        task_kind,
        native_request_attempts,
        error,
    ):
        """Learn a reserve without replaying a completed paid request.

        Anthropic's documented ``usage.output_tokens`` is the actual output
        consumption under the request's shared ``max_tokens`` ceiling.  Only
        a model-managed task with a terminal no-visible-text exhaustion error,
        an exact usage/ceiling match, and a confirmed model-managed wire
        shape qualifies.  The reserve remains scoped to the exact endpoint,
        normalized model, and product task scope, so a selected/wash dialogue
        ledger observation never changes ordinary chat or another model.
        There is intentionally no model-name fallback, configured reserve, or
        automatic retry.
        """

        if not isinstance(error, AIReasoningBudgetExhaustedError):
            return 0
        scope = self.claude_native_task_thinking_scope(task_kind)
        if not scope:
            return 0
        attempts = [
            item for item in (native_request_attempts or ()) if isinstance(item, dict)
        ]
        if not attempts:
            return 0
        model_managed_task = self.is_claude_model_managed_shared_output_task(task_kind)
        thinking = attempts[-1].get("thinking")
        accepted_automatic_shape = (
            ("thinking" not in attempts[-1] and thinking is None)
            or (
                isinstance(thinking, dict)
                and str(thinking.get("type") or "").strip().lower() == "adaptive"
                and "budget_tokens" not in thinking
            )
        )
        if not (model_managed_task and accepted_automatic_shape):
            return 0
        requested_max_tokens = self._claude_native_exact_positive_integer(
            attempts[-1].get("max_tokens")
        )
        usage = getattr(error, "usage", None)
        usage = usage if isinstance(usage, dict) else {}
        # Native Messages reports ``output_tokens``; the declared compatible
        # Chat-Completions ingress reports the same completed ceiling as
        # ``completion_tokens``.  Both describe total completion consumption,
        # which is the only safe quantity to learn after a reasoning-only
        # exhaustion.  Do not inspect hidden reasoning text or estimate it.
        output_tokens = self._claude_native_exact_positive_integer(
            usage.get("output_tokens", usage.get("completion_tokens"))
        )
        error_max_tokens = self._claude_native_exact_positive_integer(
            getattr(error, "max_tokens", 0)
        )
        if (
            requested_max_tokens <= 0
            or output_tokens != requested_max_tokens
            or (error_max_tokens > 0 and error_max_tokens != requested_max_tokens)
        ):
            return 0
        finish_reason = str(getattr(error, "finish_reason", "") or "").strip().lower()
        if finish_reason not in {
            "length",
            "max_tokens",
            "max_output_tokens",
            "max_completion_tokens",
        }:
            return 0
        reserve = self.remember_claude_native_task_reasoning_reserve_tokens(
            provider,
            model,
            task_kind,
            output_tokens,
            persist=True,
        )
        if reserve > 0:
            # The trace proves that this exact task scope accepted its
            # model-managed native thinking shape.  Save that task-only
            # capability with the reserve so the next user action starts on
            # the same Messages body; ordinary chat remains outside this
            # scope.
            self.remember_claude_native_task_scoped_thinking_capability(
                provider,
                model,
                task_kind,
                "adaptive" if isinstance(thinking, dict) else "provider_default",
                persist=True,
            )
            # The exception crosses the gateway retry boundary.  Mark this
            # exact billed observation so even an explicit legacy recovery
            # flag cannot issue a third POST in the same user action.
            error.claude_native_no_auto_replay = True
            error.claude_native_observed_reasoning_reserve_tokens = reserve
        return reserve

    def learn_claude_compatible_observed_reasoning_reserve(
        self,
        provider,
        payload,
        task_kind,
        error,
    ):
        """Remember one compatible Claude exhaustion without replaying it.

        A compatible observation is eligible only for the provider/model/task
        capability that explicitly declares model-managed reasoning, and only
        when its final body contains no client-selected reasoning controls.
        The generic learner below then verifies the billed usage exactly fills
        this request's dynamic ceiling before persisting it for the *next*
        equivalent task.  Regardless of whether the usage is complete enough
        to learn, this completed user action is terminal and must not be
        auto-replayed.
        """

        payload = payload if isinstance(payload, dict) else {}
        model = payload.get("model")
        if not (
            isinstance(error, AIReasoningBudgetExhaustedError)
            and self.is_claude_model_managed_shared_output_task(task_kind)
            and self.uses_claude_compatible_model_managed_reasoning(
                provider,
                model,
            )
        ):
            return 0
        # This exact paid attempt can never be retried.  In particular, an
        # obsolete caller-supplied recovery flag must not turn an incomplete
        # usage envelope into a second POST.
        error.claude_native_no_auto_replay = True
        if not self._claude_compatible_model_managed_payload_is_automatic(payload):
            return 0
        return self.learn_claude_native_observed_reasoning_reserve(
            provider,
            model,
            task_kind,
            [payload],
            error,
        )

    @staticmethod
    def _claude_extended_thinking_is_explicit(options) -> bool:
        """Return whether this caller deliberately selected extended thinking.

        New API's OpenAI-compatible Claude adapter enables thinking from an
        explicit ``-thinking`` model suffix or a reasoning configuration.  Do
        not infer that intent from a normal Claude model name.
        """

        options = options if isinstance(options, dict) else {}
        model = str(options.get("model") or "").strip().lower()
        if model.endswith("-thinking"):
            return True
        reasoning = options.get("reasoning")
        if isinstance(reasoning, dict):
            return bool(
                reasoning.get("enabled")
                or reasoning.get("max_tokens")
                or reasoning.get("budget_tokens")
            )
        thinking = options.get("thinking")
        if isinstance(thinking, dict):
            thinking_type = str(thinking.get("type") or "").strip().lower()
            return thinking_type in {"enabled", "adaptive"}
        return False

    @staticmethod
    def should_retry_claude_reasoning_budget(options, error, recovery_attempted=False, provider=None) -> bool:
        model = str((options or {}).get("model") or getattr(error, "model", "") or "").strip()
        return bool(
            not recovery_attempted
            and isinstance(error, AIReasoningBudgetExhaustedError)
            and not bool(getattr(error, "claude_native_no_auto_replay", False))
            and model
            and is_claude_model(model, provider)
            # One higher-budget recovery is only valid when a caller chose
            # extended thinking *and* explicitly opted into the extra paid
            # request.  Ordinary copywriting calls always stop after one.
            and bool((options or {}).get("_allow_claude_reasoning_recovery"))
            and AggregateAIAPIPayloadsMixin._claude_extended_thinking_is_explicit(options)
        )

    @staticmethod
    def build_claude_reasoning_recovery_options(messages, options, error) -> dict:
        recovery = dict(options or {})
        model = str(recovery.get("model") or getattr(error, "model", "") or "").strip()
        if model:
            recovery["model"] = model
        recovery["_claude_observed_reasoning_tokens"] = estimate_reasoning_recovery_reserve_tokens(
            previous_max_tokens=getattr(error, "max_tokens", 0),
            usage=getattr(error, "usage", None),
        )
        recovery["_claude_reasoning_previous_max_tokens"] = getattr(error, "max_tokens", 0)
        recovery["_claude_reasoning_recovery_attempted"] = True
        return recovery

    def claude_first_visible_text_timeout(
        self,
        provider,
        payload,
        request_timeout,
        *,
        requested_timeout=None,
        stream_total_timeout=None,
    ) -> float:
        """Compatibility shim: Claude has no first-visible-text deadline.

        Anthropic can stream message and thinking blocks before a text block.
        The transport's normal request/read timeout and the caller's optional
        whole-stream limit remain the only time bounds.
        """

        return 0.0

    # The following adapter boundaries are intentionally explicit.  ShuYing's
    # aggregate gateway currently normalizes these vendors to a compatible
    # JSON/SSE envelope, so the lowest-level HTTP primitive is shared.  The
    # named methods keep vendor routing, request policy, and future response
    # normalization independent instead of treating every model as OpenAI.
    def post_compatible_chat_adapter_json(self, endpoint, payload, provider, timeout=None):
        response = self.post_json(endpoint, payload, provider, timeout=timeout)
        return self.raise_for_claude_reasoning_only_response(
            response,
            payload,
            provider=provider,
        )

    def post_openai_chat_adapter_json(self, endpoint, payload, provider, timeout=None):
        return self.post_compatible_chat_adapter_json(endpoint, payload, provider, timeout=timeout)

    def post_gemini_compatible_chat_adapter_json(self, endpoint, payload, provider, timeout=None):
        return self.post_compatible_chat_adapter_json(endpoint, payload, provider, timeout=timeout)

    def post_qwen_chat_adapter_json(self, endpoint, payload, provider, timeout=None):
        return self.post_compatible_chat_adapter_json(endpoint, payload, provider, timeout=timeout)

    def post_glm_chat_adapter_json(self, endpoint, payload, provider, timeout=None):
        return self.post_compatible_chat_adapter_json(endpoint, payload, provider, timeout=timeout)

    def post_deepseek_chat_adapter_json(self, endpoint, payload, provider, timeout=None):
        return self.post_compatible_chat_adapter_json(endpoint, payload, provider, timeout=timeout)

    def post_kimi_chat_adapter_json(self, endpoint, payload, provider, timeout=None):
        return self.post_compatible_chat_adapter_json(endpoint, payload, provider, timeout=timeout)

    def post_doubao_chat_adapter_json(self, endpoint, payload, provider, timeout=None):
        return self.post_compatible_chat_adapter_json(endpoint, payload, provider, timeout=timeout)

    def post_baidu_chat_adapter_json(self, endpoint, payload, provider, timeout=None):
        return self.post_compatible_chat_adapter_json(endpoint, payload, provider, timeout=timeout)

    def post_grok_chat_adapter_json(self, endpoint, payload, provider, timeout=None):
        return self.post_compatible_chat_adapter_json(endpoint, payload, provider, timeout=timeout)

    def post_explicit_compatible_chat_adapter_json(self, endpoint, payload, provider, timeout=None):
        return self.post_compatible_chat_adapter_json(endpoint, payload, provider, timeout=timeout)

    def post_compatible_chat_adapter_stream(self, endpoint, payload, provider, **kwargs):
        response = self.post_chat_stream(endpoint, payload, provider, **kwargs)
        return self.raise_for_claude_reasoning_only_response(
            response,
            payload,
            provider=provider,
        )

    def post_openai_chat_adapter_stream(self, endpoint, payload, provider, **kwargs):
        return self.post_compatible_chat_adapter_stream(endpoint, payload, provider, **kwargs)

    def post_gemini_compatible_chat_adapter_stream(self, endpoint, payload, provider, **kwargs):
        return self.post_compatible_chat_adapter_stream(endpoint, payload, provider, **kwargs)

    def post_qwen_chat_adapter_stream(self, endpoint, payload, provider, **kwargs):
        return self.post_compatible_chat_adapter_stream(endpoint, payload, provider, **kwargs)

    def post_glm_chat_adapter_stream(self, endpoint, payload, provider, **kwargs):
        return self.post_compatible_chat_adapter_stream(endpoint, payload, provider, **kwargs)

    def post_deepseek_chat_adapter_stream(self, endpoint, payload, provider, **kwargs):
        return self.post_compatible_chat_adapter_stream(endpoint, payload, provider, **kwargs)

    def post_kimi_chat_adapter_stream(self, endpoint, payload, provider, **kwargs):
        return self.post_compatible_chat_adapter_stream(endpoint, payload, provider, **kwargs)

    def post_doubao_chat_adapter_stream(self, endpoint, payload, provider, **kwargs):
        return self.post_compatible_chat_adapter_stream(endpoint, payload, provider, **kwargs)

    def post_baidu_chat_adapter_stream(self, endpoint, payload, provider, **kwargs):
        return self.post_compatible_chat_adapter_stream(endpoint, payload, provider, **kwargs)

    def post_grok_chat_adapter_stream(self, endpoint, payload, provider, **kwargs):
        return self.post_compatible_chat_adapter_stream(endpoint, payload, provider, **kwargs)

    def post_explicit_compatible_chat_adapter_stream(self, endpoint, payload, provider, **kwargs):
        return self.post_compatible_chat_adapter_stream(endpoint, payload, provider, **kwargs)

    @staticmethod
    def require_model_transport_protocol(provider, model, provider_key=""):
        """Resolve one declared wire contract or stop before network I/O."""

        protocol = resolve_ai_model_adapter(model, provider)
        if protocol:
            return protocol
        provider_name = str(
            (provider or {}).get("name")
            or (provider or {}).get("label")
            or provider_key
            or "当前 AI 平台"
        ).strip()
        if is_claude_model(model, provider):
            raise ValueError(
                f"{provider_name} 未声明 Anthropic Messages 能力；"
                "Claude 请求已在发送前停止，不会改走 OpenAI 兼容接口。"
            )
        raise ValueError(
            f"{provider_name} 没有为模型 {model or '（未指定）'} 明确声明请求协议；"
            "请求已在发送前停止，不会默认使用 OpenAI 兼容接口。"
        )

    @staticmethod
    def require_model_live_availability(provider, model, provider_key="", *, allow_probe=False):
        """Stop known-bad Claude models before any business request transport."""

        if allow_probe or not model or not is_claude_model(model, provider):
            return
        provider_name = str(
            (provider or {}).get("name")
            or (provider or {}).get("label")
            or provider_key
            or "当前 AI 平台"
        ).strip()
        if is_ai_model_marked_unavailable(provider, model):
            raise ValueError(
                f"{provider_name} 的 Claude 模型 {model} 未通过可用性验证；"
                "请求已在发送前停止，不会发送业务正文，也不会改用其他模型。"
                "请在设置里重新点击“识别模型”或“测试连接”。"
            )

    def chat(self, messages, provider_key=None, **overrides):
        recovery_attempted = bool(overrides.pop("_claude_reasoning_recovery_attempted", False))
        original_overrides = dict(overrides)
        try:
            return self._chat_once(messages, provider_key=provider_key, **overrides)
        except AIReasoningBudgetExhaustedError as error:
            if not self.should_retry_claude_reasoning_budget(
                original_overrides,
                error,
                recovery_attempted=recovery_attempted,
                provider=self.get_provider(provider_key)[1],
            ):
                raise
            recovery = self.build_claude_reasoning_recovery_options(
                messages,
                original_overrides,
                error,
            )
            return self.chat(messages, provider_key=provider_key, **recovery)

    def _chat_once(self, messages, provider_key=None, **overrides):
        allow_model_availability_probe = bool(overrides.pop("_allow_model_availability_probe", False))
        native_video_route_lock = overrides.pop("_native_video_route_lock", None)
        gemini_upload_binding = str(overrides.pop("_gemini_upload_binding", "") or "").strip()
        # Non-streaming responses are checked by the video-copywriting caller's
        # response diagnostics.  Consume the stream-only transport flag here so
        # this private client option can never enter an upstream JSON body.
        overrides.pop("_require_terminal_finish_reason", None)
        key, provider = self.get_provider(provider_key)
        requested_model = self.resolve_request_model(provider, overrides.get("model"))
        if requested_model and not overrides.get("model"):
            overrides["model"] = requested_model
        self.require_model_live_availability(
            provider,
            requested_model,
            key,
            allow_probe=allow_model_availability_probe,
        )
        protocol = self.require_model_transport_protocol(provider, requested_model, key)
        if isinstance(native_video_route_lock, Mapping):
            locked_video_protocol = self._native_video_route_lock_value(
                native_video_route_lock, "protocol"
            )
            if locked_video_protocol:
                protocol = locked_video_protocol
        self.require_native_video_payload_capability(
            messages,
            provider,
            requested_model,
            provider_key=key,
            protocol=protocol,
            route_lock=native_video_route_lock,
        )
        if protocol == AI_PROTOCOL_LITELLM:
            if self.provider_requires_api_key(provider) and not provider.get("api_key"):
                raise ValueError("请先填写 AI API 令牌。")
            if not requested_model:
                raise ValueError("当前平台还没有识别到可用模型，请先在设置里点击“识别模型”或“测试连接”。")
            return self.litellm_chat(messages, provider_key=key, provider=provider, **overrides)
        if self.provider_requires_api_key(provider) and not provider.get("api_key"):
            raise ValueError("请先填写 AI API 令牌。")
        if not requested_model:
            raise ValueError("当前平台还没有识别到可用模型，请先在设置里点击“识别模型”或“测试连接”。")
        if protocol in AI_CHAT_COMPLETIONS_PROTOCOLS and not provider.get("base_url"):
            raise ValueError("当前 AI 平台还没有服务地址，请先到设置里保存 API 令牌。")

        timeout = self.pop_request_timeout_override(overrides)
        gateway_task_kind = self._gateway_task_kind_from_options(overrides)
        if gateway_task_kind:
            overrides["_gateway_task_kind"] = gateway_task_kind
        task_contract = coerce_output_length_contract(
            overrides.get("_output_length_contract")
            or overrides.get("output_length_contract")
        )
        task_semantics = (
            task_contract.task_kind
            if task_contract is not None and task_contract.task_kind
            else gateway_task_kind
        )
        model_managed_reasoning = self.should_apply_claude_model_managed_shared_output_headroom(
            provider,
            requested_model,
            task_semantics,
        )
        payload = self.build_chat_payload(messages, provider_key=key, **overrides)
        if protocol == AI_PROTOCOL_ANTHROPIC_MESSAGES:
            if not self.should_use_claude_native(provider, payload.get("model") or requested_model):
                raise ValueError(
                    "当前平台的 Anthropic Messages 地址或能力声明不完整；"
                    "Claude 请求已在发送前停止。"
            )
            native_model = payload.get("model") or requested_model
            task_scoped_thinking_capability = (
                self.claude_native_task_scoped_thinking_capability(
                    provider,
                    native_model,
                    task_semantics,
                )
            )
            task_scoped_thinking_profile = task_scoped_thinking_capability.get(
                "thinking_profile"
            )
            native_endpoint = self.get_claude_native_messages_endpoint(provider)
            native_request_attempts = []

            def send_native_request(native_payload):
                native_request_attempts.append(deepcopy(native_payload))
                return self.post_claude_native_json(
                    native_endpoint,
                    native_payload,
                    provider,
                    timeout=timeout,
                )

            try:
                native_completed, native_response, _thinking_profile = self.execute_claude_native_request(
                    messages,
                    payload,
                    provider,
                    native_model,
                    send_native_request,
                    thinking_profile=task_scoped_thinking_profile,
                    model_managed_reasoning=model_managed_reasoning,
                    task_scoped_thinking_profile=task_scoped_thinking_profile is not None,
                    task_scoped_thinking_capability=task_scoped_thinking_capability,
                    task_kind=task_semantics,
                )
            except AIReasoningBudgetExhaustedError as error:
                self.learn_claude_native_observed_reasoning_reserve(
                    provider,
                    native_model,
                    task_semantics,
                    native_request_attempts,
                    error,
                )
                raise
            if native_completed:
                response = self.convert_claude_native_response(native_response)
                return self.raise_for_claude_reasoning_only_response(
                    response,
                    payload,
                    provider=provider,
                )
            raise ValueError("Claude 原生 Messages 请求未完成，已停止且不会切换协议。")
        if protocol == AI_PROTOCOL_GEMINI_GENERATE_CONTENT:
            if not self.should_use_gemini_native(provider, payload.get("model") or requested_model):
                raise ValueError("当前平台的 Gemini generateContent 地址或能力声明不完整。")
            native_payload = self.build_gemini_native_payload(payload.get("messages") or messages, payload)
            native_endpoint = self.get_gemini_native_endpoint(provider, payload.get("model") or requested_model, stream=False)
            native_response = self.post_gemini_native_json(
                native_endpoint,
                native_payload,
                provider,
                timeout=timeout,
                upload_binding=gemini_upload_binding,
            )
            return self.convert_gemini_native_response(native_response)
        chat_endpoint = self.get_chat_endpoint(provider)
        if protocol == AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS:
            return self.post_openai_chat_adapter_json(
                chat_endpoint, payload, provider, timeout=timeout
            )
        if protocol == AI_PROTOCOL_GEMINI_COMPATIBLE_CHAT:
            return self.post_gemini_compatible_chat_adapter_json(
                chat_endpoint, payload, provider, timeout=timeout
            )
        if protocol == AI_PROTOCOL_QWEN_CHAT:
            return self.post_qwen_chat_adapter_json(
                chat_endpoint, payload, provider, timeout=timeout
            )
        if protocol == AI_PROTOCOL_GLM_CHAT:
            return self.post_glm_chat_adapter_json(
                chat_endpoint, payload, provider, timeout=timeout
            )
        if protocol == AI_PROTOCOL_DEEPSEEK_CHAT:
            return self.post_deepseek_chat_adapter_json(
                chat_endpoint, payload, provider, timeout=timeout
            )
        if protocol == AI_PROTOCOL_KIMI_CHAT:
            return self.post_kimi_chat_adapter_json(
                chat_endpoint, payload, provider, timeout=timeout
            )
        if protocol == AI_PROTOCOL_DOUBAO_CHAT:
            return self.post_doubao_chat_adapter_json(
                chat_endpoint, payload, provider, timeout=timeout
            )
        if protocol == AI_PROTOCOL_BAIDU_CHAT:
            return self.post_baidu_chat_adapter_json(
                chat_endpoint, payload, provider, timeout=timeout
            )
        if protocol == AI_PROTOCOL_GROK_CHAT:
            return self.post_grok_chat_adapter_json(
                chat_endpoint, payload, provider, timeout=timeout
            )
        if protocol == AI_PROTOCOL_OPENAI_COMPATIBLE:
            try:
                return self.post_explicit_compatible_chat_adapter_json(
                    chat_endpoint, payload, provider, timeout=timeout
                )
            except AIReasoningBudgetExhaustedError as error:
                self.learn_claude_compatible_observed_reasoning_reserve(
                    provider,
                    payload,
                    task_semantics,
                    error,
                )
                raise
        if protocol == AI_PROTOCOL_DASHSCOPE_GENERATION:
            raise ValueError(
                "当前平台声明了 DashScope 原生协议，但本版本尚未接入该入站传输；"
                "已在发送前停止，不会冒充 OpenAI 接口。"
            )
        raise ValueError(f"当前请求协议未接入：{protocol}")

    def chat_stream(self, messages, provider_key=None, on_delta=None, **overrides):
        recovery_attempted = bool(overrides.pop("_claude_reasoning_recovery_attempted", False))
        original_overrides = dict(overrides)
        try:
            return self._chat_stream_once(
                messages,
                provider_key=provider_key,
                on_delta=on_delta,
                **overrides,
            )
        except AIReasoningBudgetExhaustedError as error:
            if not self.should_retry_claude_reasoning_budget(
                original_overrides,
                error,
                recovery_attempted=recovery_attempted,
                provider=self.get_provider(provider_key)[1],
            ):
                raise
            recovery = self.build_claude_reasoning_recovery_options(
                messages,
                original_overrides,
                error,
            )
            return self.chat_stream(
                messages,
                provider_key=provider_key,
                on_delta=on_delta,
                **recovery,
            )

    def _chat_stream_once(self, messages, provider_key=None, on_delta=None, **overrides):
        allow_model_availability_probe = bool(overrides.pop("_allow_model_availability_probe", False))
        native_video_route_lock = overrides.pop("_native_video_route_lock", None)
        gemini_upload_binding = str(overrides.pop("_gemini_upload_binding", "") or "").strip()
        should_stop_stream = overrides.pop("_stream_should_stop", None)
        cancel_event = overrides.pop("_stream_cancel_event", None)
        stream_activity_callback = overrides.pop("_stream_activity_callback", None)
        stream_event_callback = overrides.pop("_stream_event_callback", None)
        require_terminal_finish_reason = bool(
            overrides.pop("_require_terminal_finish_reason", False)
        )
        emit_immediately = bool(overrides.pop("_stream_emit_immediately", False))
        stream_total_timeout = overrides.pop("_stream_total_timeout", None)
        # Consume the retired private option so it is never sent upstream.
        overrides.pop("_claude_first_visible_text_timeout", None)
        try:
            stream_total_timeout = max(0.0, float(stream_total_timeout or 0.0))
        except (TypeError, ValueError):
            stream_total_timeout = 0.0
        if stream_total_timeout > 0:
            stream_started = time.monotonic()
            original_should_stop_stream = should_stop_stream

            def should_stop_stream(full_text):
                if time.monotonic() - stream_started >= stream_total_timeout:
                    return True
                return bool(
                    callable(original_should_stop_stream)
                    and original_should_stop_stream(full_text)
                )
        key, provider = self.get_provider(provider_key)
        requested_model = self.resolve_request_model(provider, overrides.get("model"))
        if requested_model and not overrides.get("model"):
            overrides["model"] = requested_model
        self.require_model_live_availability(
            provider,
            requested_model,
            key,
            allow_probe=allow_model_availability_probe,
        )
        protocol = self.require_model_transport_protocol(provider, requested_model, key)
        if isinstance(native_video_route_lock, Mapping):
            locked_video_protocol = self._native_video_route_lock_value(
                native_video_route_lock, "protocol"
            )
            if locked_video_protocol:
                protocol = locked_video_protocol
        self.require_native_video_payload_capability(
            messages,
            provider,
            requested_model,
            provider_key=key,
            protocol=protocol,
            route_lock=native_video_route_lock,
        )
        if protocol == AI_PROTOCOL_LITELLM:
            if self.provider_requires_api_key(provider) and not provider.get("api_key"):
                raise ValueError("请先填写 AI API 令牌。")
            if not requested_model:
                raise ValueError("当前平台还没有识别到可用模型，请先在设置里点击“识别模型”或“测试连接”。")
            return self.litellm_chat_stream(
                messages,
                provider_key=key,
                provider=provider,
                on_delta=on_delta,
                _stream_should_stop=should_stop_stream,
                _stream_cancel_event=cancel_event,
                _stream_activity_callback=stream_activity_callback,
                _require_terminal_finish_reason=require_terminal_finish_reason,
                _stream_emit_immediately=emit_immediately,
                _stream_total_timeout=stream_total_timeout,
                **overrides,
            )
        if self.provider_requires_api_key(provider) and not provider.get("api_key"):
            raise ValueError("请先填写 AI API 令牌。")
        if not requested_model:
            raise ValueError("当前平台还没有识别到可用模型，请先在设置里点击“识别模型”或“测试连接”。")
        if protocol in AI_CHAT_COMPLETIONS_PROTOCOLS and not provider.get("base_url"):
            raise ValueError("当前 AI 平台还没有服务地址，请先到设置里保存 API 令牌。")

        timeout = self.pop_request_timeout_override(overrides)
        gateway_task_kind = self._gateway_task_kind_from_options(overrides)
        if gateway_task_kind:
            overrides["_gateway_task_kind"] = gateway_task_kind
        task_contract = coerce_output_length_contract(
            overrides.get("_output_length_contract")
            or overrides.get("output_length_contract")
        )
        task_semantics = (
            task_contract.task_kind
            if task_contract is not None and task_contract.task_kind
            else gateway_task_kind
        )
        model_managed_reasoning = self.should_apply_claude_model_managed_shared_output_headroom(
            provider,
            requested_model,
            task_semantics,
        )
        overrides["stream"] = True
        payload = self.build_chat_payload(messages, provider_key=key, **overrides)
        if protocol == AI_PROTOCOL_ANTHROPIC_MESSAGES:
            if not self.should_use_claude_native(provider, payload.get("model") or requested_model):
                raise ValueError(
                    "当前平台的 Anthropic Messages 地址或能力声明不完整；"
                    "Claude 请求已在发送前停止。"
            )
            native_model = payload.get("model") or requested_model
            task_scoped_thinking_capability = (
                self.claude_native_task_scoped_thinking_capability(
                    provider,
                    native_model,
                    task_semantics,
                )
            )
            task_scoped_thinking_profile = task_scoped_thinking_capability.get(
                "thinking_profile"
            )
            native_endpoint = self.get_claude_native_messages_endpoint(provider)
            native_request_attempts = []

            def send_native_request(native_payload):
                native_request_attempts.append(deepcopy(native_payload))
                return self.post_claude_native_stream(
                    native_endpoint,
                    native_payload,
                    provider,
                    timeout=timeout,
                    on_delta=on_delta,
                    should_stop_stream=should_stop_stream,
                    stream_activity_callback=stream_activity_callback,
                    emit_immediately=emit_immediately,
                    cancel_event=cancel_event,
                    first_visible_text_timeout=0.0,
                    require_terminal_finish_reason=require_terminal_finish_reason,
                )

            try:
                native_completed, response, _thinking_profile = self.execute_claude_native_request(
                    messages,
                    payload,
                    provider,
                    native_model,
                    send_native_request,
                    thinking_profile=task_scoped_thinking_profile,
                    model_managed_reasoning=model_managed_reasoning,
                    task_scoped_thinking_profile=task_scoped_thinking_profile is not None,
                    task_scoped_thinking_capability=task_scoped_thinking_capability,
                    task_kind=task_semantics,
                )
            except AIReasoningBudgetExhaustedError as error:
                self.learn_claude_native_observed_reasoning_reserve(
                    provider,
                    native_model,
                    task_semantics,
                    native_request_attempts,
                    error,
                )
                raise
            if native_completed:
                return self.raise_for_claude_reasoning_only_response(
                    response,
                    payload,
                    provider=provider,
                )
            raise ValueError("Claude 原生 Messages 请求未完成，已停止且不会切换协议。")
        if protocol == AI_PROTOCOL_GEMINI_GENERATE_CONTENT:
            if not self.should_use_gemini_native(provider, payload.get("model") or requested_model):
                raise ValueError("当前平台的 Gemini generateContent 地址或能力声明不完整。")
            native_payload = self.build_gemini_native_payload(payload.get("messages") or messages, payload)
            native_endpoint = self.get_gemini_native_endpoint(provider, payload.get("model") or requested_model, stream=True)
            return self.post_gemini_native_stream(
                native_endpoint,
                native_payload,
                provider,
                timeout=timeout,
                on_delta=on_delta,
                should_stop_stream=should_stop_stream,
                stream_activity_callback=stream_activity_callback,
                emit_immediately=emit_immediately,
                cancel_event=cancel_event,
                upload_binding=gemini_upload_binding,
                require_terminal_finish_reason=require_terminal_finish_reason,
            )
        chat_stream_kwargs = {
            "timeout": timeout,
            "on_delta": on_delta,
            "on_stream_event": stream_event_callback,
            "should_stop_stream": should_stop_stream,
            "stream_activity_callback": stream_activity_callback,
            "emit_immediately": emit_immediately,
            "cancel_event": cancel_event,
            "first_visible_text_timeout": 0.0,
            "stream_total_timeout": stream_total_timeout,
            "require_terminal_finish_reason": require_terminal_finish_reason,
        }
        chat_endpoint = self.get_chat_endpoint(provider)
        if protocol == AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS:
            return self.post_openai_chat_adapter_stream(
                chat_endpoint, payload, provider, **chat_stream_kwargs
            )
        if protocol == AI_PROTOCOL_GEMINI_COMPATIBLE_CHAT:
            return self.post_gemini_compatible_chat_adapter_stream(
                chat_endpoint, payload, provider, **chat_stream_kwargs
            )
        if protocol == AI_PROTOCOL_QWEN_CHAT:
            return self.post_qwen_chat_adapter_stream(
                chat_endpoint, payload, provider, **chat_stream_kwargs
            )
        if protocol == AI_PROTOCOL_GLM_CHAT:
            return self.post_glm_chat_adapter_stream(
                chat_endpoint, payload, provider, **chat_stream_kwargs
            )
        if protocol == AI_PROTOCOL_DEEPSEEK_CHAT:
            return self.post_deepseek_chat_adapter_stream(
                chat_endpoint, payload, provider, **chat_stream_kwargs
            )
        if protocol == AI_PROTOCOL_KIMI_CHAT:
            return self.post_kimi_chat_adapter_stream(
                chat_endpoint, payload, provider, **chat_stream_kwargs
            )
        if protocol == AI_PROTOCOL_DOUBAO_CHAT:
            return self.post_doubao_chat_adapter_stream(
                chat_endpoint, payload, provider, **chat_stream_kwargs
            )
        if protocol == AI_PROTOCOL_BAIDU_CHAT:
            return self.post_baidu_chat_adapter_stream(
                chat_endpoint, payload, provider, **chat_stream_kwargs
            )
        if protocol == AI_PROTOCOL_GROK_CHAT:
            return self.post_grok_chat_adapter_stream(
                chat_endpoint, payload, provider, **chat_stream_kwargs
            )
        if protocol == AI_PROTOCOL_OPENAI_COMPATIBLE:
            try:
                return self.post_explicit_compatible_chat_adapter_stream(
                    chat_endpoint, payload, provider, **chat_stream_kwargs
                )
            except AIReasoningBudgetExhaustedError as error:
                self.learn_claude_compatible_observed_reasoning_reserve(
                    provider,
                    payload,
                    task_semantics,
                    error,
                )
                raise
        if protocol == AI_PROTOCOL_DASHSCOPE_GENERATION:
            raise ValueError(
                "当前平台声明了 DashScope 原生协议，但本版本尚未接入该入站传输；"
                "已在发送前停止，不会冒充 OpenAI 接口。"
            )
        raise ValueError(f"当前请求协议未接入：{protocol}")

    def responses(self, input_text, provider_key=None, **overrides):
        recovery_attempted = bool(overrides.pop("_claude_reasoning_recovery_attempted", False))
        original_overrides = dict(overrides)
        try:
            return self._responses_once(input_text, provider_key=provider_key, **overrides)
        except AIReasoningBudgetExhaustedError as error:
            if not self.should_retry_claude_reasoning_budget(
                original_overrides,
                error,
                recovery_attempted=recovery_attempted,
                provider=self.get_provider(provider_key)[1],
            ):
                raise
            recovery = self.build_claude_reasoning_recovery_options(
                input_text,
                original_overrides,
                error,
            )
            return self.responses(input_text, provider_key=provider_key, **recovery)

    def _responses_once(self, input_text, provider_key=None, **overrides):
        allow_model_availability_probe = bool(overrides.pop("_allow_model_availability_probe", False))
        gateway_task_kind = overrides.pop("_gateway_task_kind", None)
        key, provider = self.get_provider(provider_key)
        requested_model = self.resolve_request_model(provider, overrides.get("model"))
        if requested_model and not overrides.get("model"):
            overrides["model"] = requested_model
        self.require_model_live_availability(
            provider,
            requested_model,
            key,
            allow_probe=allow_model_availability_probe,
        )
        explicit_payload_keys = {key for key, value in overrides.items() if value is not None}
        protocol = self.require_model_transport_protocol(provider, requested_model, key)
        family = detect_ai_model_family(requested_model, provider)
        responses_protocol = normalize_ai_protocol(provider.get("responses_protocol"))
        has_explicit_legacy_responses_route = bool(
            provider.get("responses_path")
            and normalize_ai_protocol(provider.get("api_type"))
            in {AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS, AI_PROTOCOL_OPENAI_COMPATIBLE}
        )
        if (
            family not in {"openai", "openai_reasoning"}
            or protocol not in {AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS, AI_PROTOCOL_OPENAI_COMPATIBLE}
            or (
                responses_protocol != AI_PROTOCOL_OPENAI_RESPONSES
                and not has_explicit_legacy_responses_route
            )
        ):
            raise ValueError(
                f"模型 {requested_model} 没有明确声明 OpenAI Responses 能力；"
                "已在发送前停止，不会跨厂家切换协议。"
            )
        if not provider.get("base_url"):
            raise ValueError("当前自定义 API 还没有服务地址，请先到设置里保存 API 令牌。")
        if self.provider_requires_api_key(provider) and not provider.get("api_key"):
            raise ValueError("请先填写 AI API 令牌。")
        if not requested_model:
            raise ValueError("当前平台还没有识别到可用模型，请先在设置里点击“识别模型”或“测试连接”。")

        timeout = self.pop_request_timeout_override(overrides)
        length_contract = None
        for option_key in OUTPUT_LENGTH_CONTRACT_OPTION_KEYS:
            if option_key in overrides and length_contract is None:
                length_contract = coerce_output_length_contract(overrides.pop(option_key), task_kind=gateway_task_kind)
            else:
                overrides.pop(option_key, None)
        if length_contract is None:
            length_contract = infer_output_length_contract_from_messages(
                [{"role": "user", "content": input_text}],
                task_kind=gateway_task_kind,
            )
        strip_ai_task_internal_options(overrides)
        payload = {"model": overrides.pop("model", None) or requested_model, "input": input_text}
        payload.update({key: value for key, value in overrides.items() if value is not None})
        if length_contract:
            payload_length_contract = (
                self.derive_claude_plain_rewrite_delivery_length_contract(
                    length_contract,
                    provider=provider,
                    model=payload.get("model"),
                    task_kind=gateway_task_kind,
                )
            )
            payload = apply_output_length_contract_to_responses_payload(
                payload,
                provider=provider,
                task_kind=gateway_task_kind,
                contract=payload_length_contract,
            )
        payload = self.apply_model_family_responses_optimizations(
            provider,
            payload,
            task_kind=gateway_task_kind,
            explicit_payload_keys=explicit_payload_keys,
        )
        payload = self.enforce_non_claude_provider_output_token_cap(
            provider,
            payload,
            contract=length_contract,
        )
        response = self.post_json(self.get_responses_endpoint(provider), payload, provider, timeout=timeout)
        return self.raise_for_claude_reasoning_only_response(response, payload, provider=provider)

    def models(self, provider_key=None):
        key, provider = self.get_provider(provider_key)
        catalog_protocol = resolve_ai_model_catalog_protocol(provider)
        if catalog_protocol not in {AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS, AI_PROTOCOL_OPENAI_COMPATIBLE}:
            raise ValueError(f"{provider.get('name', key)} 没有声明可用的模型列表协议。")
        if not provider.get("base_url"):
            raise ValueError("当前自定义 API 还没有服务地址，请先到设置里保存 API 令牌。")
        if self.provider_requires_api_key(provider) and not provider.get("api_key"):
            raise ValueError("请先填写 AI API 令牌。")
        return self.get_json(self.get_models_endpoint(provider), provider)

    def generate_image(self, prompt, provider_key=None, **overrides):
        """Generate one or more images through the provider's declared image API.

        This path deliberately does not reuse chat completions.  The caller
        must choose an image model from the live catalogue and the provider
        must explicitly declare ``images_path``; otherwise the request stops
        before network I/O.
        """

        key, provider = self.get_provider(provider_key)
        endpoint = self.get_images_endpoint(provider)
        if not endpoint:
            raise ValueError(f"{provider.get('name', key)} 没有声明图片生成接口。")
        if not provider.get("base_url"):
            raise ValueError("当前 AI 平台还没有服务地址，请先到设置里保存 API 令牌。")
        if self.provider_requires_api_key(provider) and not provider.get("api_key"):
            raise ValueError("请先填写 AI API 令牌。")

        model = str(overrides.pop("model", "") or "").strip()
        text = str(prompt or "").strip()
        if not model:
            raise ValueError("图片生成缺少模型。")
        if not text:
            raise ValueError("图片生成缺少文字描述。")

        try:
            count = int(overrides.pop("n", 1) or 1)
        except (TypeError, ValueError):
            raise ValueError("图片数量必须是整数。")
        if not 1 <= count <= 4:
            raise ValueError("一次最多生成 4 张图片。")

        payload = {"model": model, "prompt": text, "n": count}
        for key_name in (
            "size",
            "quality",
            "background",
            "response_format",
            "output_format",
            "compression",
            "moderation",
            "resolution",
            "aspect_ratio",
        ):
            value = overrides.pop(key_name, None)
            if value is not None and str(value).strip():
                payload[key_name] = value
        timeout = self.pop_request_timeout_override(overrides)
        if overrides:
            unknown = ", ".join(sorted(str(item) for item in overrides))
            raise ValueError(f"图片生成参数未获当前接口声明：{unknown}")
        return self.post_json(endpoint, payload, provider, timeout=timeout)
