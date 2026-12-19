# -*- coding: utf-8 -*-
"""Request-shaped output budgeting for the video-copywriting workspace.

The feature used to carry unrelated ``max_tokens`` literals at individual
call sites.  This module keeps the existing gateway planner authoritative,
but gives every request a live output contract before it reaches that planner.
It deliberately measures the requested response shape and current material;
it never treats a historical token value as a delivery requirement.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
import re
from typing import Any, Iterable

from shuying_app.services.output_length_control import (
    OutputLengthContract,
    build_output_length_contract,
    coerce_output_length_contract,
    estimate_output_token_cap,
    estimate_structured_json_reserve_tokens,
    estimate_visible_text_output_token_budget,
    infer_output_length_contract_from_messages,
    structured_json_envelope_text,
    plan_openai_reasoning_output_token_budget,
)
from shuying_app.features.video_copywriting.story_bucket_capacity import (
    STORY_BUCKET_RECOGNITION_TASK_KIND,
    build_story_bucket_batch_capacity,
)
from shuying_app.features.video_copywriting.generation_targets import (
    VIDEO_COPYWRITING_CHINESE_CHARACTER_COUNT_MODE,
)


_VIDEO_RECOGNITION_SCRIPT_TASK_KIND = "video_recognition_script_generation"


def _positive_int(value: Any) -> int:
    try:
        return max(int(float(value or 0)), 0)
    except (TypeError, ValueError, OverflowError):
        return 0


@dataclass(frozen=True)
class VideoCopywritingOutputBudget:
    """The one request-derived output plan handed to the model transport."""

    max_tokens: int
    output_length_contract: dict[str, Any]
    source: str
    health_probe: bool = False


def _iter_message_text(value: Any) -> Iterable[str]:
    """Yield prompt text without counting binary/multimodal payload bytes."""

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
    # These fields can contain base64 audio, images, or video URLs.  They are
    # input transport data, never an indication that the visible response must
    # be equally large.
    ignored = {
        "data",
        "image_url",
        "video_url",
        "input_audio",
        "audio_url",
        "file",
        "url",
    }
    for key, item in value.items():
        if str(key or "").strip().lower() in ignored:
            continue
        if key in {"text", "content"}:
            yield from _iter_message_text(item)


def _message_text_metrics(messages: Any) -> tuple[int, int, str]:
    parts: list[str] = []
    for message in messages or []:
        if isinstance(message, dict):
            parts.extend(part for part in _iter_message_text(message.get("content")) if part)
        else:
            parts.extend(part for part in _iter_message_text(message) if part)
    total = sum(len(part) for part in parts)
    largest = max((len(part) for part in parts), default=0)
    return total, largest, "\n".join(parts)


def _json_example_chars(text: str) -> int:
    """Measure valid JSON examples embedded in a prompt, when available."""

    source = str(text or "")
    decoder = json.JSONDecoder()
    largest = 0
    for match in re.finditer(r"[\[{]", source):
        try:
            _value, end = decoder.raw_decode(source[match.start() :])
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        largest = max(largest, end)
    return largest


def _is_body_rewrite_task(task_kind: str) -> bool:
    task = str(task_kind or "").strip().lower()
    if "review" in task or "verification" in task or "plan" in task:
        return False
    return any(
        marker in task
        for marker in (
            "generation",
            "increment",
            "supplement",
            "copywriting_ratio",
            "humanization_adjust",
        )
    )


def _response_shape_chars(
    *,
    prompt_text: str,
    response_format: Any = None,
    output_shape: Any = None,
    body_rewrite: bool = False,
    largest_message_chars: int = 0,
) -> int:
    if output_shape is not None:
        if isinstance(output_shape, str):
            return max(len(output_shape), 1)
        try:
            return max(
                len(json.dumps(output_shape, ensure_ascii=False, separators=(",", ":"))),
                1,
            )
        except (TypeError, ValueError):
            return max(len(str(output_shape)), 1)

    if body_rewrite and largest_message_chars > 0:
        # A rewrite's live source body is the only reliable capacity signal
        # when the user has not supplied an explicit length contract.
        return largest_message_chars

    schema_shape = len(structured_json_envelope_text(response_format))
    example_shape = _json_example_chars(prompt_text)
    declared_shape = max(schema_shape, example_shape)
    prompt_chars = len(prompt_text)
    if declared_shape > 0:
        # Compact JSON changes mostly with its schema; current material only
        # adds a small, continuous allowance for IDs/evidence that the schema
        # asks the model to return.  This is not a token floor or model tier.
        return max(declared_shape + math.isqrt(max(prompt_chars, 1)), 1)
    if prompt_chars > 0:
        # No schema/example is still a real request.  Its response capacity is
        # driven by the actual prompt rather than a legacy generic max_tokens.
        return max(math.isqrt(prompt_chars * max(largest_message_chars, 1)), 1)
    return 1


def _with_structured_response_shape(
    contract: OutputLengthContract,
    *,
    response_format: Any,
    model: str,
    provider: dict[str, Any] | None,
) -> OutputLengthContract:
    if not isinstance(response_format, dict):
        return contract
    payload = contract.to_dict()
    payload["structured_json"] = True
    payload["structured_json_reserve_tokens"] = estimate_structured_json_reserve_tokens(
        response_format,
        model=model,
        provider=provider,
    )
    return OutputLengthContract(**payload)


def _with_video_copywriting_character_contract(
    contract: OutputLengthContract,
    *,
    task_kind: str,
) -> OutputLengthContract:
    """Keep provider capacity aligned with the video component's Han counter.

    Token limits are only capacity ceilings; exact length remains model-owned.
    The contract therefore declares the same Unicode counting mode used by the
    delivery counter and explicitly disables local stream truncation.
    """

    effective_task = str(task_kind or contract.task_kind or "").strip().lower()
    if effective_task != _VIDEO_RECOGNITION_SCRIPT_TASK_KIND:
        return contract
    payload = contract.to_dict()
    payload["task_kind"] = _VIDEO_RECOGNITION_SCRIPT_TASK_KIND
    payload["count_mode"] = VIDEO_COPYWRITING_CHINESE_CHARACTER_COUNT_MODE
    payload["hard_stop"] = False
    payload["suppress_length_stop_sentinel"] = True
    return OutputLengthContract(**payload)


def _video_generation_transport_capacity_chars(
    *,
    total_prompt_chars: int,
    largest_message_chars: int,
    prompt_text: str,
    contract: OutputLengthContract,
) -> int:
    """Return a transport-only capacity for one video script request.

    The customer's word target is a writing hint and a post-delivery metric;
    it must not become the provider's absolute completion ceiling.  Use the
    live request material as an additional planning width so a long evidence
    request is not silently clipped just because the requested target is
    small.  The visible contract stays unchanged for reporting and counting.
    """

    material_chars = max(
        _positive_int(total_prompt_chars),
        _positive_int(largest_message_chars),
        len(str(prompt_text or "")),
        _positive_int(contract.max_chars),
        _positive_int(contract.target_chars),
    )
    return max(material_chars, 1)


def plan_video_copywriting_output_budget(
    messages: Any,
    *,
    model: str = "",
    provider: dict[str, Any] | None = None,
    task_kind: str = "",
    output_length_contract: Any = None,
    response_format: Any = None,
    output_shape: Any = None,
    reasoning_effort: Any = None,
    reasoning_selection_explicit: bool = False,
    provider_key: Any = None,
    source: str = "video_copywriting_request_shape",
) -> VideoCopywritingOutputBudget:
    """Build one dynamic output cap from this request's actual live shape.

    ``output_shape`` is for callers that already know their parser's precise
    result envelope (for example one calibration record per submitted audio
    slot).  It is deliberately a current data shape, never a stored token
    setting.
    """

    task = str(task_kind or "").strip()
    normalized = coerce_output_length_contract(output_length_contract, task_kind=task)
    total_chars, largest_chars, prompt_text = _message_text_metrics(messages)
    if normalized is None:
        normalized = infer_output_length_contract_from_messages(messages, task_kind=task)
    if normalized is None:
        response_chars = _response_shape_chars(
            prompt_text=prompt_text,
            response_format=response_format,
            output_shape=output_shape,
            body_rewrite=_is_body_rewrite_task(task),
            largest_message_chars=largest_chars,
        )
        normalized = build_output_length_contract(
            target_chars=response_chars,
            # A response-shape-only contract is exact.  Supplying both ends
            # avoids the generic prose tolerance creating an impossible
            # negative minimum for a tiny JSON/probe-shaped response.
            min_chars=response_chars,
            max_chars=response_chars,
            task_kind=task,
            source=source,
            # This contract sizes the provider output only.  A caller that
            # needs stream stopping supplies its own explicit contract.
            hard_stop=False,
            structured_json=isinstance(response_format, dict),
            structured_json_reserve_tokens=estimate_structured_json_reserve_tokens(
                response_format,
                model=model,
                provider=provider,
            ),
        )
    if normalized is None:
        # ``response_chars`` above is always positive, but preserve a safe
        # no-budget result if a future caller supplies an invalid contract.
        return VideoCopywritingOutputBudget(0, {}, source)
    normalized = _with_structured_response_shape(
        normalized,
        response_format=response_format,
        model=model,
        provider=provider,
    )
    normalized = _with_video_copywriting_character_contract(
        normalized,
        task_kind=task,
    )
    if task == _VIDEO_RECOGNITION_SCRIPT_TASK_KIND:
        # Keep the user's target/min/max solely as transparent metadata.  The
        # provider ceiling is widened from the actual request material so a
        # model response is never truncated by a software-derived word cap.
        planning_chars = _video_generation_transport_capacity_chars(
            total_prompt_chars=total_chars,
            largest_message_chars=largest_chars,
            prompt_text=prompt_text,
            contract=normalized,
        )
        if planning_chars > _positive_int(normalized.structured_json_planning_chars):
            payload = normalized.to_dict()
            payload["structured_json_planning_chars"] = planning_chars
            normalized = OutputLengthContract(**payload)
    visible_tokens = estimate_output_token_cap(normalized, model=model, provider=provider)
    return VideoCopywritingOutputBudget(
        max_tokens=plan_openai_reasoning_output_token_budget(
            visible_tokens,
            contract=normalized,
            model=model,
            provider=provider,
            provider_key=provider_key,
            reasoning_effort=reasoning_effort,
            reasoning_selection_explicit=reasoning_selection_explicit,
        ),
        output_length_contract=normalized.to_dict(),
        source=str(normalized.source or source),
    )


def plan_video_copywriting_health_probe_budget(
    *,
    expected_response: str = "OK",
    model: str = "",
    provider: dict[str, Any] | None = None,
    task_kind: str = "video_copywriting_health_probe",
) -> VideoCopywritingOutputBudget:
    """Plan a tiny protocol probe from its documented response shape.

    This is intentionally separate from generation requests: callers must opt
    in and tests can assert that the small budget is only used for a real
    health/readability probe.
    """

    response_shape = str(expected_response or "").strip()
    max_tokens = estimate_visible_text_output_token_budget(
        max(len(response_shape), 1),
        model=model,
        provider=provider,
        task_kind=task_kind,
        output_shape_only=True,
    )
    return VideoCopywritingOutputBudget(
        max_tokens=max_tokens,
        output_length_contract={},
        source="video_copywriting_health_probe",
        health_probe=True,
    )


def build_video_copywriting_story_bucket_output_shape(batch: Any) -> dict[str, Any]:
    """Return the current parser-shaped envelope for one recognition batch."""

    clips = []
    for item in batch or []:
        current = item if isinstance(item, dict) else {}
        clip = current.get("clip") if isinstance(current.get("clip"), dict) else {}
        try:
            start = float(clip.get("start_time") or 0.0)
            end = float(clip.get("end_time") or start)
        except (TypeError, ValueError):
            start = end = 0.0
        duration = max(end - start, 0.0)
        # The input's time span determines how many independently editable
        # event slots the parser needs; no old completion-token bucket is used.
        event_count = max(int(math.ceil(duration / 7.0)), 1)
        clips.append(
            {
                "clip_index": int(current.get("index") or 0),
                "events": [
                    {
                        "time": f"{start:.1f}s->{end:.1f}s",
                        "plot": "",
                        "visual_anchor": "",
                        "dialogue": "",
                    }
                    for _item in range(event_count)
                ],
            }
        )
    return {"clips": clips}


def build_video_copywriting_story_bucket_output_length_contract(batch: Any) -> OutputLengthContract:
    """Build the aggregate contract promised by the recognition prompt."""

    capacity = build_story_bucket_batch_capacity(batch)
    contract = build_output_length_contract(
        target_chars=capacity.maximum_chars,
        min_chars=capacity.maximum_chars,
        max_chars=capacity.maximum_chars,
        task_kind=STORY_BUCKET_RECOGNITION_TASK_KIND,
        source="video_copywriting_story_bucket_batch",
        hard_stop=False,
    )
    if contract is None:
        raise ValueError("剧情桶批次容量合同无法建立")
    return contract



def build_video_copywriting_audio_calibration_output_shape(group: Any) -> dict[str, Any]:
    """Return one transcript slot for every audio interval actually sent."""

    current = group if isinstance(group, dict) else {}
    items = current.get("items") if isinstance(current.get("items"), list) else []

    def _placeholder_for_item(item: Any) -> str:
        row = item if isinstance(item, dict) else {}
        try:
            duration = max(float(row.get("end", 0.0) or 0.0) - float(row.get("start", 0.0) or 0.0), 0.0)
        except (TypeError, ValueError):
            duration = 0.0
        # Speech in short movie clips can be dense.  This placeholder sizes the
        # output budget from the submitted audio duration, without embedding any
        # source ASR text or assuming a particular test video.
        chars = max(12, min(int(duration * 16) + 12, 140))
        return "逐字对白" * max(1, chars // 4)

    return {
        "language": "auto",
        "segments": [
            {"text": _placeholder_for_item(item), "confidence": "medium"}
            for item in items
        ],
    }
