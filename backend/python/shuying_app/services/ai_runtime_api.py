# -*- coding: utf-8 -*-
"""Aggregate AI API manager classes."""

from __future__ import annotations

import time
from collections.abc import Mapping

from shuying_app.app.app_config import AI_SETTINGS_PATH, DEFAULT_AGGREGATOR_MODELS_PATH
from shuying_app.app.runtime_state import get_litellm_module
from shuying_app.services.ai_errors import AINoVisibleTextError
from shuying_app.services import ai_gateway as modular_ai_gateway

from .ai_runtime_error_helpers import (
    extract_ai_error_message,
    is_retryable_ai_error,
    redact_ai_secret,
)
from .ai_runtime_presets import AI_PROVIDER_PRESETS
from .ai_runtime_settings import default_ai_api_settings, normalize_ai_api_settings
from .ai_gateway_task_profiles import (
    apply_ai_task_profile,
    get_ai_task_request_timeout,
    has_timeout_override,
)
from .ai_models import is_claude_model
from .reasoning_model_capabilities import (
    reasoning_selection_overrides,
    resolve_reasoning_model_capability,
)
from .output_length_control import (
    coerce_output_length_contract,
    make_length_guarded_on_delta,
    should_hard_stop_stream,
    uses_local_length_stream_stop,
)


def _resolve_ai_manager_request_identity(api, options):
    """Resolve the selected provider and effective model without changing a request.

    ``AIManager`` sits above the gateway payload builder, so a request may omit
    ``model`` and rely on the active provider's configured default.  Resolve
    through the gateway's own provider/model helpers when available; this also
    preserves provider-declared model-family aliases such as ``fable-*``.
    """

    options = options if isinstance(options, Mapping) else {}
    provider = None
    get_provider = getattr(api, "get_provider", None)
    if callable(get_provider):
        try:
            resolved_provider = get_provider(options.get("provider_key"))
        except Exception:
            # An auxiliary API facade may not expose a gateway provider.  In
            # that case an explicit Claude-looking model can still be handled
            # safely below, but an undeclared alias cannot be guessed.
            resolved_provider = None
        if isinstance(resolved_provider, (tuple, list)) and len(resolved_provider) >= 2:
            resolved_provider = resolved_provider[1]
        if isinstance(resolved_provider, Mapping):
            provider = resolved_provider

    if provider is None:
        direct_provider = getattr(api, "provider", None)
        if isinstance(direct_provider, Mapping):
            provider = direct_provider

    requested_model = options.get("model")
    model = requested_model
    resolver = getattr(api, "resolve_request_model", None)
    if isinstance(provider, Mapping) and callable(resolver):
        try:
            resolved_model = resolver(provider, requested_model)
        except Exception:
            resolved_model = None
        if resolved_model:
            model = resolved_model
    if not model and isinstance(provider, Mapping):
        model = provider.get("model")
    return provider, str(model or "").strip()


def _is_claude_ai_manager_request(api, options) -> bool:
    """Whether this request is certainly a Claude-family request.

    The shared family resolver deliberately treats an alias as Claude only
    when its selected provider explicitly declares that mapping.  This keeps a
    mixed OpenAI-compatible gateway's GPT, Gemini, and Qwen models on their
    existing retry behavior.
    """

    provider, model = _resolve_ai_manager_request_identity(api, options)
    return bool(model and is_claude_model(model, provider))


_INTERNAL_LOW_REASONING_TASK_KINDS = frozenset({"copywriting_quality_audit"})
_REASONING_CONTROL_KEYS = frozenset(
    {
        "reasoning_effort",
        "gemini_thinking_level",
        "claude_native_adaptive_effort",
        "thinking",
        "enable_thinking",
    }
)


def _apply_internal_quality_audit_reasoning(api, task_kind, options):
    """Use low reasoning only for hidden, read-only structured audits.

    Customer-visible generation keeps the selected model's normal reasoning
    behavior.  This optimization is capability-gated against the exact
    provider/protocol/model tuple and never substitutes another model.
    """

    if task_kind not in _INTERNAL_LOW_REASONING_TASK_KINDS:
        return options
    if any(key in options for key in _REASONING_CONTROL_KEYS):
        return options
    get_provider = getattr(api, "get_provider", None)
    if not callable(get_provider):
        return options
    try:
        provider_key, provider = get_provider(options.get("provider_key"))
    except Exception:
        return options
    _resolved_provider, model = _resolve_ai_manager_request_identity(api, options)
    capability = resolve_reasoning_model_capability(
        provider,
        model,
        provider_key=provider_key,
    )
    if "low" not in {str(item.value or "").strip().lower() for item in capability.options}:
        return options
    overrides = reasoning_selection_overrides(capability, "low")
    if not overrides:
        return options
    return {
        **options,
        **overrides,
        "_user_reasoning_selection": True,
    }

class AIManager:
    def __init__(self, api=None):
        self.api = api or AggregateAIAPI()

    def chat(self, messages, retries=None, retry_delays=None, **kwargs):
        explicit_timeout = has_timeout_override(kwargs)
        task_kind, retries, retry_delays, kwargs = apply_ai_task_profile(
            kwargs,
            retries=retries,
            retry_delays=retry_delays,
            default_retries=2,
            default_retry_delays=(1.0, 2.5),
        )
        kwargs = _apply_internal_quality_audit_reasoning(
            self.api,
            task_kind,
            kwargs,
        )
        if task_kind:
            kwargs["_gateway_task_kind"] = task_kind
        length_contract = coerce_output_length_contract(
            kwargs.get("output_length_contract") or kwargs.get("_output_length_contract"),
            task_kind=task_kind,
        )
        if length_contract:
            kwargs["_output_length_contract"] = length_contract.to_dict()
        if not explicit_timeout:
            kwargs["request_timeout"] = get_ai_task_request_timeout(
                task_kind,
                prompt_chars=sum(
                    len(str(item.get("content") or ""))
                    for item in (messages or [])
                    if isinstance(item, Mapping)
                ),
                max_tokens=kwargs.get("max_tokens")
                or kwargs.get("max_output_tokens")
                or kwargs.get("max_completion_tokens"),
            )
        if _is_claude_ai_manager_request(self.api, kwargs):
            # A retry here sends a second paid generation request.  The
            # gateway retains the separate, explicit
            # ``_allow_claude_reasoning_recovery`` path for callers that
            # deliberately opt into one Claude reasoning recovery.
            retries = 0
            retry_delays = ()
        last_error = None
        attempts = retries + 1
        started = time.time()
        for attempt in range(attempts):
            try:
                response = self.api.chat(messages, **kwargs)
                self.record_task_metric(task_kind, kwargs, True, time.time() - started, stream=False)
                return response
            except Exception as error:
                last_error = error
                if isinstance(error, AINoVisibleTextError):
                    self.record_task_metric(task_kind, kwargs, False, time.time() - started, stream=False, error=error)
                    raise
                if attempt >= attempts - 1 or not is_retryable_ai_error(error):
                    self.record_task_metric(task_kind, kwargs, False, time.time() - started, stream=False, error=error)
                    raise
                delay = retry_delays[min(attempt, len(retry_delays) - 1)] if retry_delays else 0
                if delay > 0:
                    time.sleep(delay)
        raise last_error

    def chat_stream(self, messages, retries=None, retry_delays=None, on_delta=None, **kwargs):
        explicit_timeout = has_timeout_override(kwargs)
        task_kind, retries, retry_delays, kwargs = apply_ai_task_profile(
            kwargs,
            retries=retries,
            retry_delays=retry_delays,
            default_retries=0,
            default_retry_delays=(1.0, 2.5),
        )
        if task_kind:
            kwargs["_gateway_task_kind"] = task_kind
        length_contract = coerce_output_length_contract(
            kwargs.get("output_length_contract") or kwargs.get("_output_length_contract"),
            task_kind=task_kind,
        )
        if length_contract:
            kwargs["_output_length_contract"] = length_contract.to_dict()
            on_delta = make_length_guarded_on_delta(on_delta, length_contract)
            if uses_local_length_stream_stop(length_contract):
                kwargs["_stream_should_stop"] = lambda full_text, _contract=length_contract: should_hard_stop_stream(
                    full_text,
                    _contract,
                )
            else:
                kwargs.pop("_stream_should_stop", None)
        if not explicit_timeout:
            kwargs["request_timeout"] = get_ai_task_request_timeout(
                task_kind,
                prompt_chars=sum(len(str(item.get("content") or "")) for item in (messages or []) if isinstance(item, Mapping)),
                max_tokens=kwargs.get("max_tokens") or kwargs.get("max_output_tokens") or kwargs.get("max_completion_tokens"),
            )
        if _is_claude_ai_manager_request(self.api, kwargs):
            # See ``chat`` above: do not turn one customer Claude request into
            # multiple billable requests.  Explicit reasoning recovery remains
            # owned by the gateway API rather than this generic loop.
            retries = 0
            retry_delays = ()
        last_error = None
        attempts = retries + 1
        started = time.time()
        for attempt in range(attempts):
            try:
                response = self.api.chat_stream(messages, on_delta=on_delta, **kwargs)
                self.record_task_metric(task_kind, kwargs, True, time.time() - started, stream=True)
                return response
            except Exception as error:
                last_error = error
                if isinstance(error, AINoVisibleTextError):
                    self.record_task_metric(task_kind, kwargs, False, time.time() - started, stream=True, error=error)
                    raise
                if attempt >= attempts - 1 or not is_retryable_ai_error(error):
                    self.record_task_metric(task_kind, kwargs, False, time.time() - started, stream=True, error=error)
                    raise
                delay = retry_delays[min(attempt, len(retry_delays) - 1)] if retry_delays else 0
                if delay > 0:
                    time.sleep(delay)
        raise last_error

    def record_task_metric(self, task_kind, options, success, elapsed, stream=False, error=None):
        if not task_kind or not hasattr(self.api, "record_ai_task_metric"):
            return
        try:
            self.api.record_ai_task_metric(
                task_kind=task_kind,
                provider_key=options.get("provider_key"),
                model=options.get("model"),
                elapsed=elapsed,
                success=success,
                stream=stream,
                error=error,
            )
        except Exception:
            pass


class AggregateAIAPI(modular_ai_gateway.AggregateAIAPI):
    def __init__(self, settings_path=AI_SETTINGS_PATH):
        super().__init__(
            settings_path=settings_path,
            default_settings_factory=default_ai_api_settings,
            normalize_settings=normalize_ai_api_settings,
            provider_presets=AI_PROVIDER_PRESETS,
            default_models_path=DEFAULT_AGGREGATOR_MODELS_PATH,
            litellm_loader=get_litellm_module,
            retry_checker=is_retryable_ai_error,
            redactor=redact_ai_secret,
            error_message_extractor=extract_ai_error_message,
        )
