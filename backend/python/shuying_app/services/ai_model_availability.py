# -*- coding: utf-8 -*-
"""Live model availability helpers for provider/model selections."""

from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any, Callable

from shuying_app.services.ai_models import (
    is_claude_model,
    is_deepseek_reasoning_model,
    is_gemini_model,
    is_glm_openai_chat_model,
    is_openai_reasoning_model,
    is_qwen_thinking_model,
    normalize_ai_model_alias,
    normalize_video_copywriting_model_key,
    split_internal_model_options,
)
from shuying_app.services.ai_errors import is_retryable_ai_error
from shuying_app.services.output_length_control import (
    build_output_length_contract,
    estimate_visible_text_output_token_budget,
)


CLAUDE_AVAILABILITY_PROBE_TASK_KIND = "connection_probe_verification"
CLAUDE_AVAILABILITY_PROBE_MESSAGES = (
    {"role": "system", "content": "只回复 OK。"},
    {"role": "user", "content": "测试令牌。"},
)

_TRANSIENT_MODEL_AVAILABILITY_MARKERS = (
    "connection reset",
    "remote end closed",
    "timed out",
    "timeout",
    "temporarily unavailable",
    "winerror 10053",
    "winerror 10054",
    "winerror 10060",
    "winerror 10061",
)


def is_transient_model_availability_error(error: Any) -> bool:
    """Return whether a failed probe describes transport/rate-limit noise."""

    text = str(error or "").strip().lower()
    if not text:
        return False
    if any(marker in text for marker in _TRANSIENT_MODEL_AVAILABILITY_MARKERS):
        return True
    if is_retryable_ai_error(error):
        return True
    return bool(re.search(r"\b(?:429|5\d\d)\b", text))


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _model_keys(model: Any) -> set[str]:
    value = str(normalize_ai_model_alias(model) or "").strip()
    if not value:
        return set()
    lowered = value.lower()
    normalized = normalize_video_copywriting_model_key(value)
    return {value, lowered, normalized}


def _availability_record(provider: dict[str, Any] | None, model: Any) -> dict[str, Any]:
    provider = provider if isinstance(provider, dict) else {}
    records = provider.get("model_availability")
    if not isinstance(records, dict):
        return {}
    keys = _model_keys(model)
    matched: list[tuple[int, str, int, dict[str, Any]]] = []
    for index, (candidate, raw_record) in enumerate(records.items()):
        if not keys.intersection(_model_keys(candidate)):
            continue
        record = raw_record if isinstance(raw_record, dict) else {"available": bool(raw_record)}
        checked_at = str(record.get("checked_at") or record.get("checkedAt") or "").strip()
        exact = 1 if str(candidate or "").strip() == str(normalize_ai_model_alias(model) or "").strip() else 0
        matched.append((1 if checked_at else 0, checked_at, exact * 10000 + index, record))
    if not matched:
        return {}
    matched.sort(key=lambda item: (item[0], item[1], item[2]))
    return matched[-1][3]


def is_ai_model_marked_unavailable(provider: dict[str, Any] | None, model: Any) -> bool:
    """Return whether this exact model has a persisted failed live probe."""

    provider = provider if isinstance(provider, dict) else {}
    model_keys = _model_keys(model)
    if not model_keys:
        return False
    record = _availability_record(provider, model)
    if record and record.get("available") is True:
        return False
    if record and record.get("available") is False:
        failure_kind = str(record.get("failure_kind") or record.get("failureKind") or "").strip().lower()
        if failure_kind == "transient" or is_transient_model_availability_error(record.get("error")):
            return False
    for field in ("unavailable_model_options", "unavailableModelOptions", "unavailable_models"):
        for item in split_internal_model_options(provider.get(field, [])):
            if model_keys.intersection(_model_keys(item)):
                return True
    return bool(record and record.get("available") is False)


def is_ai_model_marked_available(provider: dict[str, Any] | None, model: Any) -> bool:
    """Return whether this exact model has a persisted successful live probe."""

    record = _availability_record(provider, model)
    return bool(record and record.get("available") is True)


def record_ai_model_availability(
    provider: dict[str, Any] | None,
    model: Any,
    *,
    available: bool,
    error: Any = "",
    checked_at: str = "",
) -> None:
    """Persist one live-probe result on the provider dictionary."""

    if not isinstance(provider, dict):
        return
    model_id = str(normalize_ai_model_alias(model) or "").strip()
    if not model_id:
        return
    checked = checked_at or _now_iso()
    records = provider.setdefault("model_availability", {})
    if not isinstance(records, dict):
        records = {}
        provider["model_availability"] = records
    target_keys = _model_keys(model_id)
    for existing_key in list(records.keys()):
        if target_keys.intersection(_model_keys(existing_key)):
            records.pop(existing_key, None)
    record = {"available": bool(available), "checked_at": checked}
    error_text = str(error or "").strip()
    if error_text and not available:
        record["error"] = error_text[:300]
        record["failure_kind"] = (
            "transient" if is_transient_model_availability_error(error_text) else "permanent"
        )
    records[model_id] = record

    unavailable = split_internal_model_options(provider.get("unavailable_model_options", []))
    unavailable = [item for item in unavailable if not _model_keys(item).intersection(_model_keys(model_id))]
    if available:
        provider["unavailable_model_options"] = unavailable
    else:
        unavailable.append(model_id)
        provider["unavailable_model_options"] = unavailable


def filter_unavailable_ai_models(
    provider: dict[str, Any] | None,
    models: Any,
    *,
    claude_only: bool = True,
) -> list[str]:
    """Remove models with known failed probes while preserving list order."""

    provider = provider if isinstance(provider, dict) else {}
    result: list[str] = []
    seen: set[str] = set()
    for model in split_internal_model_options(models):
        key = str(model).strip()
        normalized = normalize_video_copywriting_model_key(key)
        if not key or normalized in seen:
            continue
        seen.add(normalized)
        if (not claude_only or is_claude_model(key, provider)) and is_ai_model_marked_unavailable(provider, key):
            continue
        result.append(key)
    return result


def first_ai_model_not_marked_unavailable(
    provider: dict[str, Any] | None,
    models: Any,
    *,
    preferred: Any = "",
) -> str:
    """Choose a default model without deleting unavailable catalogue entries."""

    provider = provider if isinstance(provider, dict) else {}
    options = split_internal_model_options(models)
    if not options:
        return ""
    preferred_id = str(normalize_ai_model_alias(preferred) or "").strip()
    if preferred_id and any(_model_keys(item).intersection(_model_keys(preferred_id)) for item in options):
        if not is_ai_model_marked_unavailable(provider, preferred_id):
            return preferred_id
    for model in options:
        if not is_ai_model_marked_unavailable(provider, model):
            return str(normalize_ai_model_alias(model) or "").strip()
    return str(normalize_ai_model_alias(options[0]) or "").strip()


SHARED_THINKING_PROBE_RESERVE_TOKENS = 256


def _needs_shared_thinking_probe_reserve(model: Any) -> bool:
    """Return whether a non-Claude model charges internal thoughts to max_tokens.

    Gemini ``generateContent`` (``maxOutputTokens``), OpenAI reasoning
    (``max_completion_tokens``), and GLM/Qwen/DeepSeek thinking models share
    one output ceiling between hidden reasoning tokens and visible ``OK`` text.
    Claude has its own dynamic shared-ceiling planner inside
    ``ai_gateway_payloads``, so this helper covers only non-Claude families.
    """

    model_id = str(normalize_ai_model_alias(model) or "").strip()
    if not model_id:
        return False
    return bool(
        is_gemini_model(model_id)
        or is_openai_reasoning_model(model_id)
        or is_glm_openai_chat_model(model_id)
        or is_qwen_thinking_model(model_id)
        or is_deepseek_reasoning_model(model_id)
    )


def build_model_text_probe_options(
    model: str,
    provider: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return one request-derived text probe budget for the selected model.

    The probe asks for the literal response ``OK``. Its visible allowance is
    derived from that exact response shape and the selected model profile;
    Claude shared thinking/output headroom is added later by the normal
    gateway planner for ``connection_probe_verification``, while Gemini and
    other non-Claude shared-output thinking models receive explicit thought
    headroom here so internal thoughts cannot exhaust a 5-token ceiling before
    ``OK`` is emitted.
    """

    provider = provider if isinstance(provider, dict) else None
    contract = build_output_length_contract(
        target_chars=len("OK"),
        min_chars=len("OK"),
        max_chars=len("OK"),
        task_kind=CLAUDE_AVAILABILITY_PROBE_TASK_KIND,
        source="connection_probe_exact_ok",
        hard_stop=False,
        suppress_length_stop_sentinel=True,
    )
    max_tokens = estimate_visible_text_output_token_budget(
        len("OK"),
        model=model,
        provider=provider,
        task_kind=CLAUDE_AVAILABILITY_PROBE_TASK_KIND,
        output_shape_only=True,
    )
    visible_budget = max(max_tokens, 1)
    if not is_claude_model(model, provider) and _needs_shared_thinking_probe_reserve(model):
        visible_budget += SHARED_THINKING_PROBE_RESERVE_TOKENS
    return {
        "max_tokens": visible_budget,
        "model": model,
        "_gateway_task_kind": CLAUDE_AVAILABILITY_PROBE_TASK_KIND,
        "_allow_model_availability_probe": True,
        "output_length_contract": contract.to_dict() if contract else {},
    }


def probe_claude_model_text_availability(
    api: Any,
    provider: dict[str, Any] | None,
    model: Any,
    *,
    redact_error: Callable[[Any], str] | None = None,
) -> bool:
    """Run a minimal non-business Claude generation probe and record the result."""

    provider = provider if isinstance(provider, dict) else {}
    model_id = str(normalize_ai_model_alias(model) or "").strip()
    if not model_id or not is_claude_model(model_id, provider):
        return True
    return probe_model_text_availability(
        api,
        provider,
        model_id,
        redact_error=redact_error,
    )


def probe_model_text_availability(
    api: Any,
    provider: dict[str, Any] | None,
    model: Any,
    *,
    redact_error: Callable[[Any], str] | None = None,
) -> bool:
    """Run one exact-model generation probe and persist its result.

    A model catalogue is metadata only.  This probe deliberately uses the
    same text-generation route as the later business request, with no retry
    or model substitution, so a successful catalogue lookup cannot be shown
    as a usable token when generation is rejected.
    """

    provider = provider if isinstance(provider, dict) else {}
    model_id = str(normalize_ai_model_alias(model) or "").strip()
    if not model_id:
        return False
        return False
    try:
        response = api.chat(
            list(CLAUDE_AVAILABILITY_PROBE_MESSAGES),
            **build_model_text_probe_options(model_id, provider),
            temperature=0,
            retries=0,
            retry_delays=(),
        )
        extractor = getattr(api, "extract_text", None)
        text = extractor(response) if callable(extractor) else response
        if not str(text or "").strip():
            raise RuntimeError("接口有响应，但没有返回内容。")
    except Exception as error:
        error_text = redact_error(error) if callable(redact_error) else str(error)
        record_ai_model_availability(provider, model_id, available=False, error=error_text)
        return False
    record_ai_model_availability(provider, model_id, available=True)
    return True


def filter_models_with_live_claude_probe(
    api: Any,
    provider: dict[str, Any] | None,
    models: Any,
    *,
    redact_error: Callable[[Any], str] | None = None,
    max_claude_probes: int | None = None,
) -> list[str]:
    """Keep catalogue models while recording Claude and recovery live-probe results.

    Besides probing Claude entries on mixed gateways, any non-Claude model
    still present in the live catalogue that was previously marked unavailable
    is re-probed during connection testing so an upstream recovery or fixed
    probe budget clears the stale ``unavailable_model_options`` lock without
    requiring the user to select a disabled dropdown option.
    """

    provider = provider if isinstance(provider, dict) else {}
    result: list[str] = []
    seen: set[str] = set()
    claude_probes = 0
    for model in split_internal_model_options(models):
        model_id = str(normalize_ai_model_alias(model) or "").strip()
        normalized = normalize_video_copywriting_model_key(model_id)
        if not model_id or normalized in seen:
            continue
        seen.add(normalized)
        result.append(model_id)
        if is_claude_model(model_id, provider):
            if max_claude_probes is not None and claude_probes >= max_claude_probes:
                continue
            claude_probes += 1
            probe_claude_model_text_availability(
                api,
                provider,
                model_id,
                redact_error=redact_error,
            )
            continue
        if is_ai_model_marked_unavailable(provider, model_id):
            probe_model_text_availability(
                api,
                provider,
                model_id,
                redact_error=redact_error,
            )
    return result
