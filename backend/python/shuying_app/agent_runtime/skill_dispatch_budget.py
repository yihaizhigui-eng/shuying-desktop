# -*- coding: utf-8 -*-
"""Request-shaped output planning for the optional Skill-dispatch model call.

The dispatcher returns a compact JSON object whose size is determined by the
current candidate catalogue, the current selection limit, and the current
request.  Keep that shape at the feature boundary instead of carrying a
historical completion-token value into every provider.

Protocol basis: Anthropic's official Messages parameter type defines
``max_tokens`` as the request's output ceiling, rather than a client-wide
default.  See the official SDK source:
https://github.com/anthropics/anthropic-sdk-python/blob/main/src/anthropic/types/message_create_params.py
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
from typing import Any, Iterable

from shuying_app.services.output_length_control import (
    build_output_length_contract,
    estimate_visible_text_output_token_budget,
)


@dataclass(frozen=True)
class SkillDispatchOutputBudget:
    """One live compact-JSON plan handed to the shared AI gateway."""

    max_tokens: int
    output_length_contract: dict[str, Any]
    source: str


def _iter_message_text(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        if value:
            yield value
        return
    if isinstance(value, list):
        for item in value:
            yield from _iter_message_text(item)
        return
    if not isinstance(value, dict):
        return
    for key in ("text", "content"):
        if key in value:
            yield from _iter_message_text(value.get(key))


def _iter_user_payloads(messages: Any) -> Iterable[dict[str, Any]]:
    """Yield the live JSON payloads already supplied to the dispatcher."""

    decoder = json.JSONDecoder()
    for message in messages or ():
        if not isinstance(message, dict):
            continue
        if str(message.get("role") or "").strip().lower() != "user":
            continue
        for text in _iter_message_text(message.get("content")):
            source = str(text or "").strip()
            if not source:
                continue
            try:
                value = json.loads(source)
            except (TypeError, ValueError, json.JSONDecodeError):
                value = None
                for index, char in enumerate(source):
                    if char != "{":
                        continue
                    try:
                        candidate, _end = decoder.raw_decode(source[index:])
                    except (TypeError, ValueError, json.JSONDecodeError):
                        continue
                    if isinstance(candidate, dict):
                        value = candidate
                        break
            if isinstance(value, dict):
                yield value


def _positive_int(value: Any) -> int:
    try:
        return max(int(value or 0), 0)
    except (TypeError, ValueError):
        return 0


def _candidate_response_shape(candidate: Any, user_request: str) -> dict[str, str]:
    """Return the largest current candidate-shaped output entry.

    The model receives names plus the candidate evidence below.  A concise
    reason needs to grow with that live evidence, but must not inherit a
    fixed token or thinking allowance.  The square-root relationship keeps a
    one-sentence classification reason compact while still expanding for a
    larger user request or candidate record.
    """

    item = candidate if isinstance(candidate, dict) else {}
    name = str(item.get("name") or item.get("display_name") or "").strip()
    evidence = "\n".join(
        str(item.get(key) or "")
        for key in (
            "display_name",
            "description",
            "triggers",
            "modes",
            "matched_triggers",
            "body_excerpt",
        )
    )
    evidence_chars = len(f"{user_request}\n{name}\n{evidence}".strip())
    reason_chars = max(len(name), math.isqrt(max(evidence_chars, 1)))
    return {"name": name, "reason": "x" * max(reason_chars, 1)}


def skill_dispatch_response_shape_chars(messages: Any) -> int:
    """Measure the exact compact JSON envelope implied by this request."""

    payloads = list(_iter_user_payloads(messages))
    if payloads:
        # The dispatcher constructs one request payload.  If an integration
        # appends a second user payload, retaining all of them is conservative
        # and still entirely request-shaped.
        candidates: list[Any] = []
        selection_limit = 0
        request_parts: list[str] = []
        for payload in payloads:
            values = payload.get("candidates")
            if isinstance(values, list):
                candidates.extend(values)
            selection_limit = max(selection_limit, _positive_int(payload.get("max_select")))
            request_parts.append(str(payload.get("user_request") or ""))
        if candidates:
            count = min(selection_limit or len(candidates), len(candidates))
            request_text = "\n".join(request_parts)
            entries = [_candidate_response_shape(candidate, request_text) for candidate in candidates]
            # Any candidate may be selected.  Reserve the actual largest
            # candidate-shaped entries rather than depending on their input
            # order or a fixed per-entry output budget.
            entries.sort(
                key=lambda entry: len(json.dumps(entry, ensure_ascii=False, separators=(",", ":"))),
                reverse=True,
            )
            shape = {"selected": entries[:count]}
        else:
            shape = {"selected": []}
    else:
        # Direct callers may use the completion helper without the router's
        # JSON payload.  Its own current message text is the only truthful
        # size signal; do not fall back to a historical token default.
        input_chars = sum(
            len(text)
            for message in messages or ()
            if isinstance(message, dict)
            for text in _iter_message_text(message.get("content"))
        )
        shape = {
            "selected": [
                {
                    "name": "",
                    "reason": "x" * max(math.isqrt(max(input_chars, 1)), 1),
                }
            ]
        }
    return max(len(json.dumps(shape, ensure_ascii=False, separators=(",", ":"))), 1)


def plan_skill_dispatch_output_budget(
    messages: Any,
    *,
    model: str = "",
    provider: dict[str, Any] | None = None,
) -> SkillDispatchOutputBudget:
    """Create the dispatch call's live output contract and model-aware cap."""

    response_chars = skill_dispatch_response_shape_chars(messages)
    contract = build_output_length_contract(
        target_chars=response_chars,
        min_chars=response_chars,
        max_chars=response_chars,
        task_kind="skill_dispatch",
        source="skill_dispatch_json_shape",
        hard_stop=False,
        suppress_length_stop_sentinel=True,
        # The counted shape already includes braces, keys, quotes, and every
        # selected array slot.  It is a JSON delivery contract even though
        # this optional call deliberately avoids forcing provider-native
        # structured-output fields.
        structured_json=True,
    )
    output_length_contract = contract.to_dict() if contract else {}
    max_tokens = estimate_visible_text_output_token_budget(
        response_chars,
        model=str(model or ""),
        provider=provider if isinstance(provider, dict) else None,
        task_kind="skill_dispatch",
        output_shape_only=True,
    )
    return SkillDispatchOutputBudget(
        max_tokens=max(max_tokens, 1),
        output_length_contract=output_length_contract,
        source="skill_dispatch_json_shape",
    )
