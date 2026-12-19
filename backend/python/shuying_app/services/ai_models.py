# -*- coding: utf-8 -*-
"""AI model option parsing and filtering."""

from __future__ import annotations

import fnmatch
import re


def split_internal_model_options(value):
    if isinstance(value, list):
        parts = value
    else:
        parts = re.split(r"[,;，；锛岋紱\n]+", str(value or ""))
    return [str(part).strip() for part in parts if str(part).strip()]


def is_model_placeholder(value, placeholders):
    return str(value or "").strip() in set(placeholders)


def normalize_video_copywriting_model_key(model):
    return re.sub(r"[^a-z0-9]+", "-", str(model or "").lower()).strip("-")


def normalize_ai_model_alias(model):
    value = str(model or "").strip()
    normalized = value.lower().replace("_", "-").replace(" ", "")
    if normalized in {
        "gemin3.1pro",
        "gemini3.1pro",
        "gemini-3.1-pro",
        "gemini-3.1pro",
        "gemini3.1-pro",
    }:
        return "gemini-3.1-pro-preview"
    return value


AI_MODEL_FAMILY_RULES = (
    {
        "family": "gemini",
        "prefixes": ("gemin", "models-gemin"),
        "contains": ("gemini", "generativelanguage.googleapis.com"),
    },
    {
        "family": "glm",
        "prefixes": ("glm",),
        "contains": ("-glm", "bigmodel", "zhipu"),
    },
    {"family": "deepseek", "contains": ("deepseek",)},
    {
        "family": "qwen",
        "prefixes": ("qwen",),
        "contains": ("-qwen", "qwq", "qvq", "dashscope", "aliyun", "bailian"),
    },
    {"family": "claude", "contains": ("claude", "anthropic")},
    {"family": "kimi", "contains": ("kimi", "moonshot")},
    {"family": "doubao", "contains": ("doubao", "volces", "volcengine")},
    {"family": "baidu", "contains": ("ernie", "qianfan", "baidu")},
    {"family": "grok", "prefixes": ("xai",), "contains": ("grok", "x.ai")},
    {"family": "openai_reasoning", "prefixes": ("o1", "o3", "o4", "gpt-5"), "tokens": ("reasoning",)},
    {"family": "openai", "prefixes": ("gpt", "openai"), "contains": ("-gpt-", "openai")},
    {
        "family": "generic_reasoning",
        "tokens": ("reasoner", "reasoning", "thinking", "r1"),
        "contains": ("-reasoner", "-thinking"),
    },
)


AI_PROTOCOL_ANTHROPIC_MESSAGES = "anthropic-messages"
AI_PROTOCOL_GEMINI_GENERATE_CONTENT = "gemini-generate-content"
AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS = "openai-chat-completions"
AI_PROTOCOL_OPENAI_COMPATIBLE = "openai-compatible"
AI_PROTOCOL_OPENAI_RESPONSES = "openai-responses"
AI_PROTOCOL_DASHSCOPE_GENERATION = "dashscope-generation"
AI_PROTOCOL_LITELLM = "litellm"

# Vendor adapters are deliberately named independently even when the selected
# provider exposes several of them through one Chat-Completions-shaped ingress.
# A compatible HTTP envelope is a transport detail; it must not collapse Qwen,
# DeepSeek, GLM, Kimi, Doubao, Qianfan, Grok, or Gemini into OpenAI's model
# family, request policy, or future response handling.
AI_PROTOCOL_GEMINI_COMPATIBLE_CHAT = "gemini-compatible-chat"
AI_PROTOCOL_CLAUDE_COMPATIBLE_CHAT = "claude-compatible-chat"
AI_PROTOCOL_QWEN_CHAT = "qwen-chat"
AI_PROTOCOL_GLM_CHAT = "glm-chat"
AI_PROTOCOL_DEEPSEEK_CHAT = "deepseek-chat"
AI_PROTOCOL_KIMI_CHAT = "kimi-chat"
AI_PROTOCOL_DOUBAO_CHAT = "doubao-chat"
AI_PROTOCOL_BAIDU_CHAT = "baidu-chat"
AI_PROTOCOL_GROK_CHAT = "grok-chat"

AI_VENDOR_CHAT_PROTOCOL_BY_FAMILY = {
    "gemini": AI_PROTOCOL_GEMINI_COMPATIBLE_CHAT,
    "qwen": AI_PROTOCOL_QWEN_CHAT,
    "glm": AI_PROTOCOL_GLM_CHAT,
    "deepseek": AI_PROTOCOL_DEEPSEEK_CHAT,
    "kimi": AI_PROTOCOL_KIMI_CHAT,
    "doubao": AI_PROTOCOL_DOUBAO_CHAT,
    "baidu": AI_PROTOCOL_BAIDU_CHAT,
    "grok": AI_PROTOCOL_GROK_CHAT,
}

AI_VENDOR_CHAT_PROTOCOLS = frozenset(AI_VENDOR_CHAT_PROTOCOL_BY_FAMILY.values())
AI_CHAT_COMPLETIONS_PROTOCOLS = frozenset(
    {
        AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS,
        AI_PROTOCOL_OPENAI_COMPATIBLE,
        *AI_VENDOR_CHAT_PROTOCOLS,
    }
)

AI_PROTOCOL_FAMILIES = {
    AI_PROTOCOL_ANTHROPIC_MESSAGES: {"claude"},
    # ``claude-compatible-chat`` is an explicitly declared adapter for a
    # gateway that accepts Claude model IDs through the OpenAI-shaped Chat
    # Completions wire format.  It is intentionally distinct from a generic
    # ``openai-compatible`` declaration: a Claude model must not cross this
    # boundary unless its provider says so by name.
    AI_PROTOCOL_CLAUDE_COMPATIBLE_CHAT: {"claude"},
    AI_PROTOCOL_GEMINI_GENERATE_CONTENT: {"gemini"},
    AI_PROTOCOL_GEMINI_COMPATIBLE_CHAT: {"gemini"},
    AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS: {"openai", "openai_reasoning"},
    AI_PROTOCOL_DASHSCOPE_GENERATION: {"qwen"},
    AI_PROTOCOL_QWEN_CHAT: {"qwen"},
    AI_PROTOCOL_GLM_CHAT: {"glm"},
    AI_PROTOCOL_DEEPSEEK_CHAT: {"deepseek"},
    AI_PROTOCOL_KIMI_CHAT: {"kimi"},
    AI_PROTOCOL_DOUBAO_CHAT: {"doubao"},
    AI_PROTOCOL_BAIDU_CHAT: {"baidu"},
    AI_PROTOCOL_GROK_CHAT: {"grok"},
}


def normalize_ai_protocol(value):
    """Normalize an explicitly declared provider ingress protocol.

    These names describe wire contracts, not model brands.  In particular,
    ``openai-compatible`` remains a valid opt-in for a custom/aggregate
    endpoint, but is never used as the default for missing metadata.
    """

    normalized = str(value or "").strip().lower().replace("_", "-")
    aliases = {
        "anthropic": AI_PROTOCOL_ANTHROPIC_MESSAGES,
        "anthropic-messages": AI_PROTOCOL_ANTHROPIC_MESSAGES,
        "claude-messages": AI_PROTOCOL_ANTHROPIC_MESSAGES,
        "messages": AI_PROTOCOL_ANTHROPIC_MESSAGES,
        "gemini": AI_PROTOCOL_GEMINI_GENERATE_CONTENT,
        "google-gemini": AI_PROTOCOL_GEMINI_GENERATE_CONTENT,
        "gemini-native": AI_PROTOCOL_GEMINI_GENERATE_CONTENT,
        "gemini-generate-content": AI_PROTOCOL_GEMINI_GENERATE_CONTENT,
        "openai": AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS,
        "openai-chat": AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS,
        "openai-chat-completions": AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS,
        "openai-compatible": AI_PROTOCOL_OPENAI_COMPATIBLE,
        "openai-compat": AI_PROTOCOL_OPENAI_COMPATIBLE,
        "claude-compatible-chat": AI_PROTOCOL_CLAUDE_COMPATIBLE_CHAT,
        "claude-compatible": AI_PROTOCOL_CLAUDE_COMPATIBLE_CHAT,
        "openai-responses": AI_PROTOCOL_OPENAI_RESPONSES,
        "dashscope": AI_PROTOCOL_DASHSCOPE_GENERATION,
        "dashscope-generation": AI_PROTOCOL_DASHSCOPE_GENERATION,
        "qwen-dashscope": AI_PROTOCOL_DASHSCOPE_GENERATION,
        "gemini-compatible-chat": AI_PROTOCOL_GEMINI_COMPATIBLE_CHAT,
        "qwen-chat": AI_PROTOCOL_QWEN_CHAT,
        "qwen-compatible-chat": AI_PROTOCOL_QWEN_CHAT,
        "glm-chat": AI_PROTOCOL_GLM_CHAT,
        "zhipu-chat": AI_PROTOCOL_GLM_CHAT,
        "deepseek-chat": AI_PROTOCOL_DEEPSEEK_CHAT,
        "kimi-chat": AI_PROTOCOL_KIMI_CHAT,
        "moonshot-chat": AI_PROTOCOL_KIMI_CHAT,
        "doubao-chat": AI_PROTOCOL_DOUBAO_CHAT,
        "volcengine-chat": AI_PROTOCOL_DOUBAO_CHAT,
        "baidu-chat": AI_PROTOCOL_BAIDU_CHAT,
        "qianfan-chat": AI_PROTOCOL_BAIDU_CHAT,
        "grok-chat": AI_PROTOCOL_GROK_CHAT,
        "xai-chat": AI_PROTOCOL_GROK_CHAT,
        "litellm": AI_PROTOCOL_LITELLM,
    }
    return aliases.get(normalized, normalized)


def _provider_model_family_overrides(provider):
    provider = provider if isinstance(provider, dict) else {}
    for key in ("model_family_overrides", "model_families", "model_profiles"):
        value = provider.get(key)
        if isinstance(value, dict):
            return value
    return {}


def _family_from_override_entry(entry):
    if isinstance(entry, dict):
        return str(entry.get("family") or entry.get("model_family") or "").strip().lower()
    return str(entry or "").strip().lower()


def resolve_model_family_override(model, provider=None):
    overrides = _provider_model_family_overrides(provider)
    if not overrides:
        return ""
    value = str(model or "").strip()
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(value))
    for candidate in (value, value.lower(), normalized):
        if candidate in overrides:
            return _family_from_override_entry(overrides.get(candidate))
    for pattern, entry in overrides.items():
        pattern_text = str(pattern or "").strip()
        if not pattern_text:
            continue
        normalized_pattern = normalize_video_copywriting_model_key(pattern_text)
        if fnmatch.fnmatch(value.lower(), pattern_text.lower()) or fnmatch.fnmatch(normalized, normalized_pattern):
            return _family_from_override_entry(entry)
    return ""


def _rule_matches(rule, normalized, haystack):
    if any(item in normalized for item in rule.get("exclude_contains", ())):
        return False
    if any(normalized.startswith(prefix) for prefix in rule.get("prefixes", ())):
        return True
    if any(item in haystack for item in rule.get("contains", ())):
        return True
    tokens = {part for part in str(normalized or "").split("-") if part}
    return bool(tokens.intersection(set(rule.get("tokens", ()))))


def detect_ai_model_family_from_rules(model, provider=None):
    provider = provider if isinstance(provider, dict) else {}
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(model))
    base_url = str(provider.get("base_url") or "").strip().lower()
    name = str(provider.get("name") or provider.get("label") or provider.get("category") or "").strip().lower()
    # A concrete model ID wins over a provider label/URL.  One compatible
    # gateway can expose GPT, Gemini, Qwen and Claude together; classifying a
    # ``gpt-*`` model as Claude merely because the provider name mentions
    # Anthropic would change its request protocol and token fields.
    for rule in AI_MODEL_FAMILY_RULES:
        if _rule_matches(rule, normalized, normalized):
            return str(rule.get("family") or "generic").strip().lower()
    provider_haystack = " ".join([base_url, name])
    for rule in AI_MODEL_FAMILY_RULES:
        if _rule_matches(rule, normalized, provider_haystack):
            return str(rule.get("family") or "generic").strip().lower()
    return "generic"


def is_gemini_model(model):
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(model))
    return normalized.startswith("gemin") or "-gemin" in normalized or normalized.startswith("models-gemin")


def is_gemini_pro_model(model):
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(model))
    return is_gemini_model(normalized) and _model_key_has_token(normalized, "pro")


def is_gemini_4_model(model):
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(model))
    if not is_gemini_model(normalized):
        return False
    return (
        normalized.startswith("gemini-4")
        or normalized.startswith("models-gemini-4")
        or _model_key_has_token(normalized, "4")
    )


def is_gemini_3_model(model):
    """Return whether a Gemini model uses the 3+/4+ ``thinkingLevel`` contract."""

    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(model))
    if not is_gemini_model(normalized):
        return False
    return (
        is_gemini_4_model(normalized)
        or normalized.startswith("gemini-3")
        or normalized.startswith("models-gemini-3")
        or _model_key_has_token(normalized, "3")
        or _model_key_has_token(normalized, "3.1")
    )


def is_gemini_25_model(model):
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(model))
    if not is_gemini_model(normalized):
        return False
    return (
        "2-5" in normalized
        or "2.5" in normalized
        or _model_key_has_token(normalized, "25")
    )


def is_gpt_model(model):
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(model))
    return (
        normalized.startswith("gpt")
        or normalized.startswith("openai")
        or "-gpt-" in f"-{normalized}-"
        or normalized.startswith(("o1", "o3", "o4"))
    )


def is_openai_reasoning_model(model):
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(model))
    return normalized.startswith(("o1", "o3", "o4", "gpt-5")) or _model_key_has_token(normalized, "reasoning")


def is_glm_openai_chat_model(model):
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(model))
    if not normalized:
        return False
    padded = f"-{normalized}-"
    non_chat_markers = (
        "-glm-5v-",
        "-glm-4v-",
        "-glm-v-",
        "-glm-ocr-",
        "-glm-image-",
    )
    if any(marker in padded for marker in non_chat_markers):
        return False
    return normalized.startswith("glm-5") or "-glm-5" in padded


def is_deepseek_model(model):
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(model))
    return "deepseek" in normalized


def is_deepseek_reasoning_model(model):
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(model))
    return is_deepseek_model(normalized) and (
        _model_key_has_token(normalized, "reasoner")
        or _model_key_has_token(normalized, "reasoning")
        or _model_key_has_token(normalized, "r1")
    )


def is_qwen_model(model):
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(model))
    return (
        normalized.startswith("qwen")
        or "-qwen" in f"-{normalized}"
        or "qwq" in normalized
        or "qvq" in normalized
    )


def is_qwen_thinking_model(model):
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(model))
    return is_qwen_model(normalized) and (
        normalized.startswith("qwen3")
        or "-qwen3" in f"-{normalized}"
        or "qwq" in normalized
        or "qvq" in normalized
    )


def is_claude_model(model, provider=None):
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(model))
    if "claude" in normalized or "anthropic" in normalized:
        return True
    # Native Messages is a protocol switch, so do not infer it solely from a
    # shared gateway's URL/name.  An alias without a Claude-looking model ID
    # must be deliberately declared in this provider's model-family overrides.
    return resolve_model_family_override(model, provider) == "claude"


def is_kimi_model(model):
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(model))
    return "kimi" in normalized or "moonshot" in normalized


def is_doubao_model(model):
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(model))
    return "doubao" in normalized or "volc" in normalized or "ark" in normalized


def is_baidu_model(model):
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(model))
    return "ernie" in normalized or "qianfan" in normalized or "baidu" in normalized


def is_grok_model(model):
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(model))
    return "grok" in normalized or normalized.startswith("xai")


def detect_ai_model_family(model, provider=None):
    override = resolve_model_family_override(model, provider)
    return override or detect_ai_model_family_from_rules(model, provider)


def _protocol_capability_enabled(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, dict):
        for key in ("enabled", "native", "supported"):
            if key in value:
                return _protocol_capability_enabled(value.get(key))
        return bool(value)
    return str(value or "").strip().lower() in {"1", "true", "yes", "on", "enabled"}


def _model_protocol_override(model, family, provider):
    provider = provider if isinstance(provider, dict) else {}
    value = str(model or "").strip()
    normalized = normalize_video_copywriting_model_key(normalize_ai_model_alias(value))
    overrides = provider.get("model_protocol_overrides")
    if isinstance(overrides, dict):
        for pattern, configured in overrides.items():
            pattern_text = str(pattern or "").strip()
            normalized_pattern = normalize_video_copywriting_model_key(pattern_text)
            if not pattern_text:
                continue
            if (
                fnmatch.fnmatch(value.lower(), pattern_text.lower())
                or fnmatch.fnmatch(normalized, normalized_pattern)
            ):
                return normalize_ai_protocol(configured)
    for field in ("family_adapters", "family_protocols"):
        family_adapters = provider.get(field)
        if isinstance(family_adapters, dict):
            return normalize_ai_protocol(family_adapters.get(family))
    return ""


def _declares_claude_native_messages(provider, model):
    provider = provider if isinstance(provider, dict) else {}
    target = str(normalize_ai_model_alias(model) or "").strip().lower()
    declared = provider.get("claude_native_messages_models")
    if isinstance(declared, dict):
        for candidate, capability in declared.items():
            candidate_key = str(normalize_ai_model_alias(candidate) or "").strip().lower()
            if candidate_key != target:
                continue
            if isinstance(capability, dict):
                for key in ("native_messages", "claude_native_messages", "enabled"):
                    if key in capability:
                        return _protocol_capability_enabled(capability.get(key))
            return _protocol_capability_enabled(capability)
    if isinstance(declared, str):
        declared = re.split(r"[,;，；\n]+", declared)
    if isinstance(declared, (list, tuple, set)):
        if any(
            str(normalize_ai_model_alias(candidate) or "").strip().lower() == target
            for candidate in declared
        ):
            return True
    return _protocol_capability_enabled(provider.get("claude_native_messages"))


def _protocol_matches_model_family(protocol, family):
    if family == "claude":
        # Claude may use native Messages, or an explicitly named compatible
        # chat adapter.  A bare ``openai-compatible`` declaration remains
        # insufficient: it would make a model-name guess cross a vendor
        # protocol boundary.
        return protocol in {
            AI_PROTOCOL_ANTHROPIC_MESSAGES,
            AI_PROTOCOL_CLAUDE_COMPATIBLE_CHAT,
        }
    allowed_families = AI_PROTOCOL_FAMILIES.get(protocol)
    return not allowed_families or family in allowed_families


def _vendor_chat_protocol_for_family(family):
    """Return a named vendor adapter for a compatible chat ingress.

    Several official vendor APIs and mature gateways deliberately accept a
    Chat-Completions-shaped envelope.  Keeping the adapter name vendor-specific
    prevents that shared envelope from becoming a cross-vendor behavior
    fallback.
    """

    if family in {"openai", "openai_reasoning"}:
        return AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS
    return AI_VENDOR_CHAT_PROTOCOL_BY_FAMILY.get(family, "")


def _transport_protocol_for_adapter(protocol):
    """Map a named adapter to the existing compatible wire implementation.

    The runtime's generic compatible adapter owns the authenticated
    ``/chat/completions`` transport.  Keeping the Claude-specific adapter
    separate until this final conversion lets provider routing stay explicit
    without duplicating a transport implementation or making the model look
    like an OpenAI model to the rest of the planner.
    """

    if protocol == AI_PROTOCOL_CLAUDE_COMPATIBLE_CHAT:
        return AI_PROTOCOL_OPENAI_COMPATIBLE
    return protocol


def resolve_ai_model_adapter(model, provider=None):
    """Resolve one request's vendor adapter without a cross-vendor fallback.

    Resolution is model-specific.  A provider can expose several ingress
    contracts through ``family_adapters`` (or the legacy
    ``family_protocols`` spelling) and exact/wildcard
    ``model_protocol_overrides``.  Missing metadata returns an empty string so
    the gateway stops before network I/O; it never silently assumes OpenAI.

    Claude is intentionally stricter than generic compatibility endpoints:
    a Claude family (including a declared alias) needs either an exact
    Anthropic Messages capability or the explicitly named
    ``claude-compatible-chat`` adapter; it cannot fall through to a generic
    Chat Completions declaration.  Gemini keeps Google's native adapter when
    the provider explicitly exposes it (or uses Google's official host). Qwen
    may use DashScope only when declared; an explicitly configured
    OpenAI-compatible endpoint remains an honest compatibility ingress, not a
    claim that Qwen is an OpenAI model.
    """

    provider = provider if isinstance(provider, dict) else {}
    family = detect_ai_model_family(model, provider)
    api_type = normalize_ai_protocol(provider.get("api_type"))
    # LiteLLM is an explicitly selected independent router/adapter, not an
    # inferred OpenAI-compatible fallback.  Preserve that opt-in before any
    # direct-provider family contract.
    if api_type == AI_PROTOCOL_LITELLM:
        return api_type

    # A native Messages route remains available only when this exact model is
    # declared capable.  It must outrank the official gateway's default
    # compatible-chat adapter so a future, verified per-model declaration is
    # effective without changing the family default for every Claude model.
    if family == "claude" and (
        api_type == AI_PROTOCOL_ANTHROPIC_MESSAGES
        or _declares_claude_native_messages(provider, model)
    ):
        return AI_PROTOCOL_ANTHROPIC_MESSAGES

    configured = _model_protocol_override(model, family, provider)
    if configured:
        if configured == AI_PROTOCOL_OPENAI_COMPATIBLE:
            configured = _vendor_chat_protocol_for_family(family) or configured
        if not _protocol_matches_model_family(configured, family):
            return ""
        return _transport_protocol_for_adapter(configured)

    # A strict mixed-provider matrix is exhaustive by design.  If a newly
    # discovered/unknown family has no entry, stop here instead of consulting
    # a provider-wide compatibility ingress.
    has_strict_family_matrix = any(
        isinstance(provider.get(field), dict)
        for field in ("family_adapters", "family_protocols")
    )
    if provider.get("strict_protocol_routing") is True and has_strict_family_matrix:
        return ""

    if family == "claude":
        if api_type == AI_PROTOCOL_CLAUDE_COMPATIBLE_CHAT:
            return _transport_protocol_for_adapter(api_type)
        return ""

    if family == "gemini":
        if api_type == AI_PROTOCOL_GEMINI_GENERATE_CONTENT:
            return api_type
        if _protocol_capability_enabled(provider.get("gemini_native_generate_content")):
            return AI_PROTOCOL_GEMINI_GENERATE_CONTENT
        base_url = str(provider.get("base_url") or "").strip().lower()
        if (
            api_type == AI_PROTOCOL_OPENAI_COMPATIBLE
            and "generativelanguage.googleapis.com" in base_url
        ):
            return AI_PROTOCOL_GEMINI_GENERATE_CONTENT
        if api_type == AI_PROTOCOL_OPENAI_COMPATIBLE:
            return AI_PROTOCOL_GEMINI_COMPATIBLE_CHAT
        return ""

    if api_type in AI_PROTOCOL_FAMILIES:
        return api_type if _protocol_matches_model_family(api_type, family) else ""
    if api_type == AI_PROTOCOL_OPENAI_COMPATIBLE:
        return _vendor_chat_protocol_for_family(family) or api_type
    return ""


def resolve_ai_model_protocol(model, provider=None):
    """Backward-compatible name for the vendor-adapter resolver.

    Older callers used "protocol" for both the model-vendor adapter and its
    wire envelope.  Keep the public function while routing all behavior through
    the now-explicit adapter layer.
    """

    return resolve_ai_model_adapter(model, provider)


def resolve_ai_model_catalog_protocol(provider=None):
    """Return the explicitly declared model-list wire contract."""

    provider = provider if isinstance(provider, dict) else {}
    configured = normalize_ai_protocol(provider.get("models_protocol"))
    if configured:
        return configured
    api_type = normalize_ai_protocol(provider.get("api_type"))
    if api_type in {AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS, AI_PROTOCOL_OPENAI_COMPATIBLE}:
        return api_type
    return ""


def model_family_supports_openai_reasoning_effort(family):
    return str(family or "").strip().lower() in {"openai_reasoning"}


def is_internal_ai_model_option(model):
    normalized = normalize_video_copywriting_model_key(model)
    return _model_key_has_token(normalized, "codex")


def _model_key_has_token(normalized, token):
    return str(token or "").strip() in [part for part in str(normalized or "").split("-") if part]


def is_video_copywriting_excluded_model(model, excluded_markers):
    if is_internal_ai_model_option(model):
        return True
    normalized = normalize_video_copywriting_model_key(model)
    return any(marker in normalized for marker in excluded_markers)


def is_ai_non_chat_model(model, non_chat_markers):
    normalized = normalize_video_copywriting_model_key(model)
    return any(marker in normalized for marker in non_chat_markers)


def is_ai_image_generation_model(model, image_markers):
    normalized = normalize_video_copywriting_model_key(model)
    return any(marker in normalized for marker in image_markers)


def is_video_copywriting_auto_fast_model(model, auto_fast_model):
    return str(model or "").strip() in {"", auto_fast_model}


def is_video_copywriting_model_picker_item(model, auto_fast_model, vision_placeholder):
    return str(model or "").strip() in {auto_fast_model, vision_placeholder}


def is_real_ai_model_option(model, placeholders, auto_fast_model, vision_placeholder, non_chat_markers):
    value = str(model or "").strip()
    return (
        bool(value)
        and not is_model_placeholder(value, placeholders)
        and not is_video_copywriting_model_picker_item(value, auto_fast_model, vision_placeholder)
        and not is_ai_non_chat_model(value, non_chat_markers)
    )


def score_video_copywriting_vision_model_speed(model):
    normalized = normalize_video_copywriting_model_key(model)
    score = 1000
    speed_bonus = {
        "flash": 420,
        "turbo": 380,
        "fast": 360,
        "mini": 340,
        "lite": 320,
        "haiku": 260,
        "instant": 240,
        "speed": 220,
        "express": 180,
    }
    slow_penalty = {
        "thinking": 420,
        "reasoning": 360,
        "qvq": 340,
        "max": 280,
        "pro": 220,
        "opus": 220,
        "preview": 80,
    }
    provider_bonus = {
        "gemini": 30,
        "qwen": 20,
        "doubao": 20,
        "gpt-4o-mini": 60,
    }
    for marker, bonus in speed_bonus.items():
        if _model_key_has_token(normalized, marker):
            score -= bonus
    for marker, penalty in slow_penalty.items():
        if _model_key_has_token(normalized, marker):
            score += penalty
    for marker, bonus in provider_bonus.items():
        if marker in normalized:
            score -= bonus
    if is_gemini_4_model(normalized):
        score -= 480
    return score


def choose_fastest_video_copywriting_vision_model(models, is_real_option, is_excluded):
    options = [item for item in split_internal_model_options(models or []) if is_real_option(item)]
    options = [item for item in options if not is_excluded(item)]
    if not options:
        return ""
    return min(
        options,
        key=lambda item: (
            score_video_copywriting_vision_model_speed(item),
            len(str(item or "")),
            str(item or "").lower(),
        ),
    )


def is_video_copywriting_vision_model(model, is_placeholder, is_excluded):
    value = str(model or "").strip()
    if is_placeholder(value):
        return False
    normalized = normalize_video_copywriting_model_key(value)
    if is_excluded(value):
        return False
    text_only_markers = (
        "codex",
        "embedding",
        "embeddings",
        "rerank",
        "moderation",
        "whisper",
        "tts",
        "speech",
    )
    if any(marker in normalized for marker in text_only_markers):
        return False
    explicit_markers = (
        "vision",
        "visual",
        "image",
        "multimodal",
        "multi-modal",
        "omni",
        "qwen-vl",
        "qwen2-vl",
        "qwen2-5-vl",
        "qwen3-vl",
        "qvq",
        "glm-4v",
        "glm-v",
        "ernie-vl",
        "ernie-4-5-turbo-vl",
        "hunyuan-vision",
        "doubao-vision",
        "pixtral",
        "llava",
        "cogvlm",
        "minicpm-v",
        "internvl",
    )
    if any(marker in normalized for marker in explicit_markers):
        return True
    prefix_markers = (
        "gpt-5",
        "gpt-4o",
        "gpt-4-1",
        "gpt-4-5",
        "o3",
        "o4",
        "gemin",
        "gemini",
        "claude-3",
        "claude-sonnet",
        "claude-opus",
        "claude-haiku",
        "anthropic-claude",
        "grok-4",
    )
    return any(normalized.startswith(marker) or f"-{marker}" in normalized for marker in prefix_markers)


def filter_video_copywriting_vision_models(models, is_vision_model):
    options = []
    for model in split_internal_model_options(models or []):
        if is_vision_model(model) and model not in options:
            options.append(model)
    return options


def extract_model_ids_from_response(payload):
    models = []

    def add(value):
        value = str(value or "").strip()
        if value and value not in models:
            models.append(value)

    def walk(value):
        if isinstance(value, dict):
            for key in ("id", "model", "name"):
                if key in value and isinstance(value[key], (str, int, float)):
                    add(value[key])
                    return
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, (str, int, float)):
                    add(item)
                else:
                    walk(item)

    if isinstance(payload, dict):
        for key in ("data", "models", "model_list", "list"):
            if key in payload:
                walk(payload[key])
        if not models:
            walk(payload)
    else:
        walk(payload)
    return models


def extract_vision_model_ids_from_response(payload, is_excluded, is_vision_model):
    models = []
    vision_markers = ("vision", "visual", "image", "images", "multimodal", "multi-modal", "video")
    capability_keys = (
        "modalities",
        "input_modalities",
        "input",
        "inputs",
        "capabilities",
        "features",
        "abilities",
        "supported_inputs",
        "supported_modalities",
    )

    def add(value):
        value = str(value or "").strip()
        if value and value not in models:
            models.append(value)

    def model_id(value):
        if not isinstance(value, dict):
            return ""
        for key in ("id", "model", "name"):
            item = value.get(key)
            if isinstance(item, (str, int, float)):
                return str(item or "").strip()
        return ""

    def has_vision_marker(value):
        if isinstance(value, str):
            text = value.lower()
            return any(marker in text for marker in vision_markers)
        if isinstance(value, (list, tuple, set)):
            return any(has_vision_marker(item) for item in value)
        if isinstance(value, dict):
            for key, item in value.items():
                key_text = str(key or "").lower()
                if any(marker in key_text for marker in vision_markers):
                    if item is not False and str(item).lower() not in {"false", "0", "none", "null"}:
                        return True
                if has_vision_marker(item):
                    return True
        return False

    def record_has_vision(value):
        if not isinstance(value, dict):
            return False
        for key in capability_keys:
            if key in value and has_vision_marker(value.get(key)):
                return True
        return False

    def walk(value, allow_primitive_models=False):
        if isinstance(value, dict):
            current_model_id = model_id(value)
            if current_model_id and not is_excluded(current_model_id) and (
                record_has_vision(value) or is_vision_model(current_model_id)
            ):
                add(current_model_id)
            for child in value.values():
                walk(child, False)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    walk(item, False)
                elif allow_primitive_models and is_vision_model(item):
                    add(item)

    if isinstance(payload, dict):
        for key in ("data", "models", "model_list", "list"):
            if key in payload:
                walk(payload[key], True)
        if not models:
            walk(payload, False)
    else:
        walk(payload, True)
    return models
