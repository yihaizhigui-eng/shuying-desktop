# -*- coding: utf-8 -*-
"""Pre-generation output length control for writing tasks."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass
import json
import math
import re
from typing import Any, Callable

from shuying_app.services.ai_models import (
    AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS,
    detect_ai_model_family,
    is_gemini_model,
    is_glm_openai_chat_model,
    is_gpt_model,
    is_openai_reasoning_model,
    normalize_video_copywriting_model_key,
)
from shuying_app.services.reasoning_model_capabilities import (
    REQUEST_OPENAI_REASONING_EFFORT,
    resolve_reasoning_model_capability,
)


OUTPUT_LENGTH_CONTRACT_OPTION_KEYS = (
    "output_length_contract",
    "_output_length_contract",
    "length_contract",
    "_length_contract",
)

SHUYING_LENGTH_STOP_SENTINEL = "<SHUYING_END>"
_SENTENCE_END_RE = re.compile(r"[。！？!?；;\n]$")
_HIDDEN_METRICS_START = "<<<SHUYING_METRICS_JSON>>>"
_HIDDEN_METRICS_END = "<<<END_SHUYING_METRICS_JSON>>>"
_JSON_TASK_MARKERS = (
    "review",
    "ratio",
    "metrics",
    "audit",
    "dispatch",
    "marker",
    "correction",
    "fusion",
    "rating",
    "plan",
    "verification",
    "verify",
    "calibration",
)
_RANGE_SEP = r"(?:-|~|—|到|至)"
_NUMBER_PATTERN = r"\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千万]+"
AUTONOMOUS_OUTPUT_LENGTH_TOLERANCE_CHARS = 300
VIDEO_RECOGNITION_SCRIPT_SINGLE_TARGET_TOLERANCE_CHARS = 100
VIDEO_RECOGNITION_SCRIPT_APPROX_TARGET_TOLERANCE_RATIO = 0.04
VIDEO_RECOGNITION_SCRIPT_LONG_TARGET_TRIGGER_CHARS = 4500
VIDEO_RECOGNITION_SCRIPT_LONG_TARGET_TOLERANCE_RATIO = 0.04
VIDEO_RECOGNITION_SCRIPT_TASK_KIND = "video_recognition_script_generation"

WASH_COMPLETE_DOCUMENT_TASK_KINDS = frozenset({
    "wash_full_generation",
    "wash_full",
    "wash_rewrite",
    "hot_rewrite",
})
SELECTED_COMPLETE_DOCUMENT_TASK_KINDS = frozenset({
    "selected_full_generation",
    "selected_full",
    "selected_generation",
    "selected_work",
})
TWO_IN_ONE_COMPLETE_DOCUMENT_TASK_KINDS = frozenset({
    "two_in_one_generation",
    "two_in_one",
})
COMPLETE_DOCUMENT_ONE_SHOT_TASK_KINDS = frozenset().union(
    WASH_COMPLETE_DOCUMENT_TASK_KINDS,
    SELECTED_COMPLETE_DOCUMENT_TASK_KINDS,
    TWO_IN_ONE_COMPLETE_DOCUMENT_TASK_KINDS,
    {
        "video_copywriting_full_generation",
    },
)
ONE_SHOT_REWRITE_TASK_KINDS = COMPLETE_DOCUMENT_ONE_SHOT_TASK_KINDS.union({
    "video_recognition_script_generation",
    "wash_rewrite_dialog_modify",
    "wash_rewrite_dialog_modify_repair",
    "selected_dialog_modify",
    "wash_rewrite_similarity_repair",
    "hot_rewrite_length_closeout",
    "selected_length_repair",
})
SINGLE_TARGET_FIXED_FLOAT_TASK_KINDS = set(ONE_SHOT_REWRITE_TASK_KINDS)


@dataclass(frozen=True)
class OutputLengthContract:
    target_chars: int = 0
    min_chars: int = 0
    max_chars: int = 0
    paragraph_count: int = 0
    paragraph_min_chars: int = 0
    paragraph_max_chars: int = 0
    hard_stop: bool = True
    end_sentinel: str = SHUYING_LENGTH_STOP_SENTINEL
    # Only a confirmed provider/model route may opt out of the legacy stop
    # marker.  The default deliberately preserves every existing vendor's
    # transport behavior.
    suppress_length_stop_sentinel: bool = False
    task_kind: str = ""
    source: str = ""
    count_mode: str = "visible_text"
    structured_json: bool = False
    # Optional total token reserve for this response's structured envelope.
    # Callers derive it from the live schema so ids, delimiters, and container
    # syntax are included without turning a historical token allowance into a
    # floor for unrelated requests.
    structured_json_reserve_tokens: int = 0
    # Optional request-only planning width for structured ledgers.  It enlarges
    # the API ceiling without changing the user's visible length contract or
    # any stream hard-stop threshold.
    structured_json_planning_chars: int = 0
    # Streaming providers can deliver more than one visible line in a single
    # delta.  Keep the user-facing maximum for prompting/acceptance, while
    # allowing callers to start stopping at a safer natural-line boundary and
    # reserve a small absolute overshoot guard below the acceptance ceiling.
    hard_stop_trigger_chars: int = 0
    hard_max_chars_override: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def enabled(self) -> bool:
        return self.target_chars > 0 and self.max_chars > 0

    @property
    def hard_max_chars(self) -> int:
        override = _int_or_zero(self.hard_max_chars_override)
        if override > 0:
            return max(override, _int_or_zero(self.hard_stop_trigger_chars), 1)
        if self.max_chars <= 0:
            return 0
        if str(self.task_kind or "").strip().lower() == VIDEO_RECOGNITION_SCRIPT_TASK_KIND:
            return self.max_chars + max(
                VIDEO_RECOGNITION_SCRIPT_SINGLE_TARGET_TOLERANCE_CHARS,
                int(max(self.target_chars, self.max_chars) * 0.05),
            )
        if _is_fixed_float_single_target_contract(self):
            return self.max_chars + max(
                AUTONOMOUS_OUTPUT_LENGTH_TOLERANCE_CHARS,
                int(max(self.target_chars, self.max_chars) * 0.20),
            )
        return self.max_chars + max(160, int(self.max_chars * 0.10))

    @property
    def hard_stop_start_chars(self) -> int:
        explicit_trigger = _int_or_zero(self.hard_stop_trigger_chars)
        if explicit_trigger:
            return explicit_trigger
        if _is_fixed_float_single_target_contract(self):
            return self.hard_max_chars
        return _int_or_zero(self.max_chars)


def _int_or_zero(value: Any) -> int:
    try:
        return max(int(float(value or 0)), 0)
    except (TypeError, ValueError):
        return 0


def _truthy_length_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    return text in {"1", "true", "yes", "y", "on", "range", "user_range"}


def _target_info_is_explicit_range(info: dict[str, Any]) -> bool:
    if not isinstance(info, dict):
        return False
    if any(
        _truthy_length_flag(info.get(key))
        for key in (
            "is_range",
            "user_word_range",
            "user_range",
            "range",
            "duration_target",
            "default_target_adapted",
        )
    ):
        return True
    bound = str(
        info.get("bound")
        or info.get("word_bound")
        or info.get("wordBound")
        or ""
    ).strip().lower()
    return bound in {"min", "max", "minimum", "maximum"}


def _should_use_fixed_single_target_float(
    info: dict[str, Any],
    *,
    task_kind: str = "",
    source: str = "",
    target: int = 0,
) -> bool:
    if target <= 0 or not isinstance(info, dict) or _target_info_is_explicit_range(info):
        return False
    task_text = str(task_kind or "").strip().lower()
    source_text = str(source or info.get("source") or "").strip().lower()
    if task_text in SINGLE_TARGET_FIXED_FLOAT_TASK_KINDS:
        return True
    return source_text in {
        "pc_hot_rewrite",
        "pc_copywriting",
        "video_copywriting",
        "video_copywriting_long_form_global",
        "stale_context",
    }


def single_target_length_tolerance_chars(
    task_kind: str = "",
    source: str = "",
    target_chars: int = 0,
    approximate: bool = False,
) -> int:
    task_text = str(task_kind or "").strip().lower()
    if task_text == VIDEO_RECOGNITION_SCRIPT_TASK_KIND:
        target = _int_or_zero(target_chars)
        if approximate:
            return max(
                VIDEO_RECOGNITION_SCRIPT_SINGLE_TARGET_TOLERANCE_CHARS,
                int(math.ceil(target * VIDEO_RECOGNITION_SCRIPT_APPROX_TARGET_TOLERANCE_RATIO - 1e-9)),
            )
        if target >= VIDEO_RECOGNITION_SCRIPT_LONG_TARGET_TRIGGER_CHARS:
            return max(
                VIDEO_RECOGNITION_SCRIPT_SINGLE_TARGET_TOLERANCE_CHARS,
                int(math.ceil(target * VIDEO_RECOGNITION_SCRIPT_LONG_TARGET_TOLERANCE_RATIO)),
            )
        return VIDEO_RECOGNITION_SCRIPT_SINGLE_TARGET_TOLERANCE_CHARS
    return AUTONOMOUS_OUTPUT_LENGTH_TOLERANCE_CHARS


def _is_fixed_float_single_target_contract(contract: Any) -> bool:
    if not isinstance(contract, OutputLengthContract):
        return False
    if bool(contract.structured_json):
        return False
    task_text = str(contract.task_kind or "").strip().lower()
    return task_text in SINGLE_TARGET_FIXED_FLOAT_TASK_KINDS and int(contract.target_chars or 0) > 0


def _normalize_range(target: int = 0, minimum: int = 0, maximum: int = 0) -> tuple[int, int, int]:
    target = _int_or_zero(target)
    minimum = _int_or_zero(minimum)
    maximum = _int_or_zero(maximum)
    if target <= 0 and minimum and maximum:
        target = int(round((minimum + maximum) / 2))
    if target > 0 and (minimum <= 0 or maximum <= 0):
        tolerance = AUTONOMOUS_OUTPUT_LENGTH_TOLERANCE_CHARS
        minimum = max(1, target - tolerance) if minimum <= 0 else minimum
        maximum = target + tolerance if maximum <= 0 else maximum
    if maximum and minimum > maximum:
        minimum, maximum = maximum, minimum
    if target <= 0:
        target = maximum or minimum
    if maximum:
        target = min(max(target, minimum or 1), maximum)
    return target, minimum, maximum


def _parse_count_number(value: Any) -> float:
    text = str(value or "").strip().replace(",", "").replace("，", "")
    if not text:
        return 0
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return float(text)
    digit_map = {
        "零": 0,
        "〇": 0,
        "一": 1,
        "二": 2,
        "两": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
    }
    if text in digit_map:
        return digit_map[text]
    total = 0
    section = 0
    number = 0
    for char in text:
        if char in digit_map:
            number = digit_map[char]
        elif char == "十":
            section += (number or 1) * 10
            number = 0
        elif char == "百":
            section += (number or 1) * 100
            number = 0
        elif char == "千":
            section += (number or 1) * 1000
            number = 0
        elif char == "万":
            total += (section + number or 1) * 10000
            section = 0
            number = 0
    return int(total + section + number)


def _apply_count_unit(value: int, unit: str = "", inherited_unit: str = "") -> int:
    unit = str(unit or inherited_unit or "").strip()
    try:
        value = float(value or 0)
    except (TypeError, ValueError):
        value = 0
    if unit == "万" and value < 10000:
        return int(round(value * 10000))
    if unit == "千" and value < 1000:
        return int(round(value * 1000))
    return int(round(value))


def parse_output_length_range_from_text(text: str) -> tuple[int, int, int]:
    current = str(text or "")
    count_suffix = r"(?:个\s*)?(?:汉字|中文字|中文字符|字符|字)"
    range_pattern = re.compile(
        rf"(?P<left>{_NUMBER_PATTERN})\s*(?P<left_unit>万|千)?\s*{_RANGE_SEP}\s*"
        rf"(?P<right>{_NUMBER_PATTERN})\s*(?P<right_unit>万|千)?\s*{count_suffix}"
    )
    ranges = []
    for match in range_pattern.finditer(current):
        inherited_unit = match.group("right_unit") or match.group("left_unit")
        left = _apply_count_unit(_parse_count_number(match.group("left")), match.group("left_unit"), inherited_unit)
        right = _apply_count_unit(_parse_count_number(match.group("right")), match.group("right_unit"), inherited_unit)
        if left >= 100 and right >= 100:
            ranges.append(tuple(sorted((left, right))))
    if ranges:
        minimum, maximum = max(ranges, key=lambda item: item[1])
        return _normalize_range(int(round((minimum + maximum) / 2)), minimum, maximum)

    single_pattern = re.compile(
        rf"(?:写|生成|输出|全文|字数|篇幅|控制在|达到|大概|约|左右)?[^\n。！？!?]{{0,18}}?"
        rf"(?P<num>{_NUMBER_PATTERN})\s*(?P<unit>万|千)?\s*{count_suffix}"
    )
    singles = []
    for match in single_pattern.finditer(current):
        value = _apply_count_unit(_parse_count_number(match.group("num")), match.group("unit"))
        if 100 <= value <= 50000:
            singles.append(value)
    if singles:
        target = max(singles)
        return _normalize_range(target)
    return 0, 0, 0


def infer_output_length_contract_from_messages(
    messages: list[dict[str, Any]] | None,
    *,
    task_kind: str = "",
    source: str = "message_inference",
) -> OutputLengthContract | None:
    # PC AI chat is a raw single-generation surface.  Keep user length wording
    # in the prompt, but do not turn it into an internal writing-workflow stop
    # protocol that can leak into the model's visible stream.
    if str(task_kind or "").strip().lower() == "model_official_chat":
        return None
    parts = []
    for message in messages or []:
        if not isinstance(message, dict):
            continue
        role = str(message.get("role") or "").strip().lower()
        if role != "user":
            continue
        content = message.get("content")
        if isinstance(content, list):
            text = " ".join(str(item.get("text") or item.get("content") or "") for item in content if isinstance(item, dict))
        else:
            text = str(content or "")
        if text:
            parts.append(text)
    if not parts:
        return None
    target, minimum, maximum = parse_output_length_range_from_text("\n".join(parts))
    if target <= 0 or maximum <= 0:
        return None
    return build_output_length_contract(
        target_chars=target,
        min_chars=minimum,
        max_chars=maximum,
        task_kind=task_kind,
        source=source,
    )


def _paragraph_count_for_target(target: int) -> int:
    if target <= 0:
        return 0
    if target <= 900:
        return 3
    if target <= 1400:
        return 5
    return max(4, min(32, int(round(target / 250.0))))


def build_output_length_contract(
    *,
    target_chars: int = 0,
    min_chars: int = 0,
    max_chars: int = 0,
    target_info: dict[str, Any] | None = None,
    paragraph_count: int = 0,
    task_kind: str = "",
    source: str = "",
    hard_stop: bool = True,
    suppress_length_stop_sentinel: bool = False,
    structured_json: bool = False,
    structured_json_reserve_tokens: int = 0,
    structured_json_planning_chars: int = 0,
) -> OutputLengthContract | None:
    info = target_info if isinstance(target_info, dict) else {}
    target = target_chars or _int_or_zero(info.get("target"))
    minimum = min_chars or _int_or_zero(info.get("min"))
    maximum = max_chars or _int_or_zero(info.get("max"))
    if _should_use_fixed_single_target_float(
        info,
        task_kind=task_kind,
        source=source,
        target=target,
    ):
        tolerance = single_target_length_tolerance_chars(
            task_kind=task_kind,
            source=source,
            target_chars=target,
            approximate=bool(info.get("approximate") or info.get("approx") or info.get("around")),
        )
        minimum = max(1, target - tolerance)
        maximum = target + tolerance
    target, minimum, maximum = _normalize_range(target, minimum, maximum)
    if target <= 0 or maximum <= 0:
        return None
    paragraphs = paragraph_count or _paragraph_count_for_target(target)
    if paragraphs:
        paragraph_min = max(1, int(math.floor((minimum or target) / paragraphs)))
        paragraph_max = max(paragraph_min, int(math.ceil(maximum / paragraphs)))
    else:
        paragraph_min = paragraph_max = 0
    return OutputLengthContract(
        target_chars=target,
        min_chars=minimum,
        max_chars=maximum,
        paragraph_count=paragraphs,
        paragraph_min_chars=paragraph_min,
        paragraph_max_chars=paragraph_max,
        hard_stop=bool(hard_stop),
        suppress_length_stop_sentinel=bool(suppress_length_stop_sentinel),
        task_kind=str(task_kind or ""),
        source=str(source or ""),
        structured_json=bool(structured_json),
        structured_json_reserve_tokens=_int_or_zero(structured_json_reserve_tokens),
        structured_json_planning_chars=_int_or_zero(structured_json_planning_chars),
    )


def coerce_output_length_contract(value: Any, *, task_kind: str = "") -> OutputLengthContract | None:
    if isinstance(value, OutputLengthContract):
        contract = value
    elif isinstance(value, dict):
        try:
            contract = OutputLengthContract(**{k: v for k, v in value.items() if k in OutputLengthContract.__dataclass_fields__})
        except TypeError:
            return None
    else:
        return None
    if task_kind and not contract.task_kind:
        contract = OutputLengthContract(**{**contract.to_dict(), "task_kind": task_kind})
    return contract if contract.enabled else None


def strip_output_length_control_sentinel(text: str) -> str:
    current = str(text or "")
    for marker in (SHUYING_LENGTH_STOP_SENTINEL, "</SHUYING_END>", "<<<SHUYING_END>>>"):
        if marker in current:
            current = current.split(marker, 1)[0]
    return current.rstrip()


def count_visible_output_chars(text: str) -> int:
    current = strip_output_length_control_sentinel(text)
    current = re.sub(r"<[^>\n]{1,40}>", "", current)
    return len(re.sub(r"\s+", "", current))


def should_hard_stop_stream(text: str, contract: OutputLengthContract | None) -> bool:
    contract = coerce_output_length_contract(contract) if not isinstance(contract, OutputLengthContract) else contract
    if not contract or not _uses_length_stop_sentinel(contract):
        return False
    raw_text = str(text or "")
    ended_on_spoken_line = raw_text.rstrip(" \t").endswith(("\n", "\r"))
    current = strip_output_length_control_sentinel(raw_text)
    if contract.end_sentinel and contract.end_sentinel in raw_text:
        return True
    # Hidden audit JSON is not user-visible正文.  Measure only the body before
    # that marker.  Preserve a complete metrics block when the body remains
    # inside the absolute guard; if the body itself has crossed the guard,
    # stop and let the caller run a read-only audit instead of accepting an
    # overlong正文 merely to keep model self-reported statistics.
    hidden_metrics_started = _HIDDEN_METRICS_START in current
    visible_body = current.split(_HIDDEN_METRICS_START, 1)[0] if hidden_metrics_started else current
    chars = count_visible_output_chars(visible_body)
    if hidden_metrics_started and chars <= contract.hard_max_chars:
        return False
    if chars < contract.hard_stop_start_chars:
        return False
    if chars >= contract.hard_max_chars:
        return True
    if ended_on_spoken_line:
        return True
    tail = current.rstrip()[-3:]
    return bool(_SENTENCE_END_RE.search(tail))


def make_length_guarded_on_delta(
    on_delta: Callable[[str, str], Any] | None,
    contract: OutputLengthContract | None,
) -> Callable[[str, str], Any] | None:
    contract = coerce_output_length_contract(contract) if not isinstance(contract, OutputLengthContract) else contract
    if not contract or not _uses_length_stop_sentinel(contract):
        return on_delta

    def guarded(piece: str, full_text: str):
        clean_full = strip_output_length_control_sentinel(full_text)
        keep_running = True
        if on_delta:
            keep_running = on_delta(piece, clean_full) is not False
        if should_hard_stop_stream(full_text, contract):
            return False
        return keep_running

    return guarded


def _provider_family(model: str, provider: dict[str, Any] | None = None) -> str:
    return detect_ai_model_family(model, provider)


def _is_model_managed_compact_json_task(task_kind: str) -> bool:
    """Whether ``max_chars`` already is the active compact JSON contract.

    These tasks build ``max_chars`` by serializing the fields, array slots,
    delimiters, and the currently available evidence that the parser can
    retain.  A blanket token floor or an unrelated reasoning reserve would
    therefore make a small current contract send the same output allowance as
    a much larger one.
    """

    return str(task_kind or "").strip().lower() in {
        "rewrite_title_inference",
        "video_recognition_source_identity",
        "movie_rating",
        "movie_rating_lookup",
    }


def _model_aware_visible_text_token_factor(chars: int, family: str) -> float:
    """Return a smooth visible-character-to-token rate for this request.

    These are conversion-rate anchors, not token allocations.  Interpolating
    them makes the budget grow with the current response shape at every range
    boundary, instead of allowing a larger requested body to receive a smaller
    limit when it crosses a historical bucket.
    """

    current_chars = max(_int_or_zero(chars), 1)
    anchors = (
        (1, 2.20),
        (1200, 2.20),
        (4500, 2.05),
        (10000, 1.82),
        (18000, 1.62),
        (36000, 1.42),
    )
    factor = anchors[-1][1]
    for (lower_chars, lower_factor), (upper_chars, upper_factor) in zip(anchors, anchors[1:]):
        if current_chars <= upper_chars:
            span = upper_chars - lower_chars
            progress = (current_chars - lower_chars) / span if span > 0 else 0.0
            factor = lower_factor + (upper_factor - lower_factor) * progress
            break
    if family in {"openai", "openai_reasoning", "claude", "generic", "generic_reasoning"}:
        return factor + 0.05
    if family == "glm":
        return factor - 0.10
    return factor


def estimate_visible_text_output_token_budget(
    max_chars: int,
    model: str = "",
    provider: dict[str, Any] | None = None,
    *,
    task_kind: str = "",
    extra_reserve: int = 0,
    structured_json: bool = False,
    output_shape_only: bool = False,
    min_tokens: int | None = None,
    max_tokens: int | None = None,
) -> int:
    """Plan one output ceiling from the current visible response shape.

    ``max_tokens`` is retained as a compatibility input for an explicit
    capability ceiling.  ``min_tokens`` intentionally does not manufacture a
    request floor: callers derive any delivery minimum from ``min_chars`` in
    the active contract, while protocol adapters only need a positive integer.
    """

    chars = _int_or_zero(max_chars)
    if chars <= 0:
        return 0
    family = _provider_family(model, provider)
    factor = _model_aware_visible_text_token_factor(chars, family)
    reserve = 0
    if not _is_model_managed_compact_json_task(task_kind) and (structured_json or output_shape_only):
        # A schema/complete response shape may contribute only its concrete
        # per-request envelope.  Plain text and compact JSON have no detached
        # reserve or client-side thinking addition.
        reserve = _int_or_zero(extra_reserve)
    planned = max(1, math.ceil(chars * factor) + reserve)
    explicit_cap = _int_or_zero(max_tokens)
    return min(planned, explicit_cap) if explicit_cap > 0 else planned


def _response_format_json_schema(response_format: Any) -> dict[str, Any]:
    """Extract the actual response schema without treating metadata as output."""

    if not isinstance(response_format, dict):
        return {}
    json_schema = response_format.get("json_schema")
    if isinstance(json_schema, dict) and isinstance(json_schema.get("schema"), dict):
        return json_schema["schema"]
    return response_format if isinstance(response_format.get("properties"), dict) else {}


def _json_schema_envelope_value(schema: Any) -> Any:
    """Build the largest concrete JSON envelope allowed by a response schema.

    Writable string content is intentionally empty: its capacity is accounted
    for by the output-length contract.  This helper only measures JSON keys,
    fixed values, array slots, quotes, commas, and other syntax that the model
    must return in addition to that visible body.
    """

    if not isinstance(schema, dict):
        return None
    if "const" in schema:
        return deepcopy(schema.get("const"))
    enum = schema.get("enum")
    if isinstance(enum, list) and enum:
        return max(
            (deepcopy(item) for item in enum),
            key=lambda item: len(json.dumps(item, ensure_ascii=False, separators=(",", ":"))),
        )
    for union_key in ("oneOf", "anyOf"):
        variants = schema.get(union_key)
        if isinstance(variants, list) and variants:
            return max(
                (_json_schema_envelope_value(item) for item in variants),
                key=lambda item: len(json.dumps(item, ensure_ascii=False, separators=(",", ":"))),
            )
    schema_type = schema.get("type")
    if isinstance(schema_type, list):
        schema_type = next((item for item in schema_type if item != "null"), schema_type[0] if schema_type else "")
    schema_type = str(schema_type or "").strip().lower()
    if not schema_type:
        schema_type = "object" if isinstance(schema.get("properties"), dict) else "array" if "items" in schema else "string"
    if schema_type == "object":
        properties = schema.get("properties")
        if not isinstance(properties, dict):
            return {}
        return {
            str(key): _json_schema_envelope_value(value)
            for key, value in properties.items()
            if isinstance(value, dict)
        }
    if schema_type == "array":
        try:
            count = max(int(schema.get("maxItems") or schema.get("minItems") or 0), 0)
        except (TypeError, ValueError):
            count = 0
        item = _json_schema_envelope_value(schema.get("items"))
        return [item for _ in range(count)]
    if schema_type == "string":
        try:
            fixed_chars = max(int(schema.get("minLength") or 0), 0)
        except (TypeError, ValueError):
            fixed_chars = 0
        return "x" * fixed_chars
    if schema_type in {"integer", "number"}:
        candidates = [schema.get("minimum"), schema.get("maximum"), 0]
        return max(
            (item for item in candidates if isinstance(item, (int, float)) and not isinstance(item, bool)),
            key=lambda item: len(json.dumps(item, ensure_ascii=False, separators=(",", ":"))),
            default=0,
        )
    if schema_type == "boolean":
        return False
    return None


def structured_json_envelope_text(response_format: Any) -> str:
    """Serialize the request's schema-shaped JSON syntax for token planning."""

    schema = _response_format_json_schema(response_format)
    if not schema:
        return ""
    try:
        return json.dumps(
            _json_schema_envelope_value(schema),
            ensure_ascii=False,
            separators=(",", ":"),
        )
    except (TypeError, ValueError):
        return ""


def estimate_structured_json_reserve_tokens(
    response_format: Any,
    *,
    model: str = "",
    provider: dict[str, Any] | None = None,
    additional_slot_count: int = 0,
) -> int:
    """Plan JSON envelope tokens from this request's concrete schema shape.

    ``additional_slot_count`` is used by structured dialogue responses whose
    writable string values can be substantially larger than the compact schema
    envelope.  The visible-text budget covers prose characters; this dynamic
    per-slot reserve covers the JSON string boundaries/escaping and leaves room
    to close every required key.  It is opt-in so unrelated structured tasks
    retain their existing budget contract.
    """

    envelope = structured_json_envelope_text(response_format)
    if not envelope:
        return 0
    chars = len(envelope)
    factor = _model_aware_visible_text_token_factor(
        chars,
        _provider_family(model, provider),
    )
    reserve = math.ceil(chars * factor)
    try:
        slot_count = max(int(additional_slot_count or 0), 0)
    except (TypeError, ValueError):
        slot_count = 0
    if slot_count:
        # Each required writable slot contributes at least a quoted value,
        # separators, and an escaping margin.  Scale it with the same live
        # model conversion rate instead of introducing a model-name bucket.
        reserve += math.ceil(slot_count * 32 * factor)
    return reserve


def _structured_json_token_reserve(contract: OutputLengthContract) -> int:
    if not contract.structured_json:
        return 0
    return _int_or_zero(contract.structured_json_reserve_tokens)


def estimate_output_token_cap(contract: OutputLengthContract, model: str = "", provider: dict[str, Any] | None = None) -> int:
    # ``hard_max_chars`` is a stream-stop guard, not part of the requested
    # response shape.  The API ceiling follows the live delivery contract.
    max_chars = max(
        contract.max_chars,
        contract.target_chars,
        _int_or_zero(getattr(contract, "structured_json_planning_chars", 0)),
    )
    reserve = _structured_json_token_reserve(contract)
    return estimate_visible_text_output_token_budget(
        max_chars,
        model,
        provider,
        task_kind=contract.task_kind,
        extra_reserve=reserve,
        structured_json=contract.structured_json,
    )


class OpenAIReasoningOutputBudgetError(ValueError):
    """The declared provider ceiling cannot satisfy a reasoning request."""


def _declared_provider_output_token_limit(provider: dict[str, Any] | None) -> int:
    current = provider if isinstance(provider, dict) else {}
    for key in (
        "model_max_output_tokens",
        "max_output_tokens",
        "output_token_limit",
    ):
        value = current.get(key)
        if isinstance(value, bool):
            continue
        limit = _int_or_zero(value)
        if limit > 0:
            return limit
    return 0


def _openai_reasoning_effort_position(capability: Any, reasoning_effort: Any) -> float | None:
    """Return the selected effort's relative position in the live capability."""

    if (
        not getattr(capability, "supported", False)
        or getattr(capability, "protocol", "") != AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS
        or getattr(capability, "request_mapping", "") != REQUEST_OPENAI_REASONING_EFFORT
    ):
        return None
    selected = str(reasoning_effort or "").strip().lower()
    if not selected:
        return None
    options = [
        str(getattr(option, "value", "") or "").strip().lower()
        for option in getattr(capability, "options", ())
    ]
    options = [value for value in options if value]
    if selected not in options:
        return None
    if selected == "none":
        return 0.0
    enabled = [value for value in options if value != "none"]
    if selected not in enabled or not enabled:
        return None
    return (enabled.index(selected) + 1) / len(enabled)


def plan_openai_reasoning_output_token_budget(
    visible_tokens: Any,
    *,
    contract: OutputLengthContract | dict[str, Any] | None,
    model: str = "",
    provider: dict[str, Any] | None = None,
    provider_key: Any = None,
    reasoning_effort: Any = None,
    reasoning_selection_explicit: bool = False,
    provider_output_limit: Any = None,
) -> int:
    """Add hidden-token headroom only for an explicit OpenAI reasoning choice.

    OpenAI counts reasoning and visible text against one completion ceiling.
    The visible allowance remains derived from the active length contract; the
    hidden allowance scales continuously with that visible allowance and with
    the selected option's position in the model capability declared for this
    exact provider/protocol/model route.  No model-name list or token bucket is
    used here.
    """

    visible = _int_or_zero(visible_tokens)
    normalized_contract = coerce_output_length_contract(contract)
    if visible <= 0 or normalized_contract is None or not reasoning_selection_explicit:
        return visible
    capability = resolve_reasoning_model_capability(
        provider,
        model,
        provider_key=provider_key,
        protocol=AI_PROTOCOL_OPENAI_CHAT_COMPLETIONS,
    )
    effort_position = _openai_reasoning_effort_position(capability, reasoning_effort)
    if effort_position is None or effort_position <= 0:
        return visible

    # The contract-derived ceiling is the visible-text requirement even when
    # an older caller supplied a smaller value.  Effort position is normalized
    # from the live capability, so future models and option counts work without
    # adding model-specific constants.
    contract_visible = estimate_output_token_cap(
        normalized_contract,
        model=model,
        provider=provider,
    )
    reasoning_ratio = 0.5 + (1.5 * effort_position)
    planned = contract_visible + math.ceil(contract_visible * reasoning_ratio)

    declared_limit = (
        _declared_provider_output_token_limit(provider)
        if provider_output_limit is None
        else _int_or_zero(provider_output_limit)
    )
    if declared_limit > 0 and planned > declared_limit:
        raise OpenAIReasoningOutputBudgetError(
            "The configured model output limit cannot satisfy the visible-text contract "
            "and the explicitly selected OpenAI reasoning effort."
        )
    # This planner can run at the feature boundary and again after the gateway
    # has renamed the protocol token field.  Keeping an already sufficient
    # total makes the operation idempotent instead of reserving reasoning twice.
    return max(visible, planned)


def apply_openai_reasoning_output_budget_to_payload(
    payload: dict[str, Any],
    *,
    contract: OutputLengthContract | dict[str, Any] | None,
    provider: dict[str, Any] | None = None,
    provider_key: Any = None,
    reasoning_selection_explicit: bool = False,
) -> dict[str, Any]:
    """Apply the shared OpenAI ceiling after protocol field normalization."""

    result = dict(payload or {})
    token_key = next(
        (
            key
            for key in ("max_completion_tokens", "max_output_tokens", "max_tokens")
            if _int_or_zero(result.get(key)) > 0
        ),
        "",
    )
    if not token_key:
        return result
    planned = plan_openai_reasoning_output_token_budget(
        result.get(token_key),
        contract=contract,
        model=str(result.get("model") or ""),
        provider=provider,
        provider_key=provider_key,
        reasoning_effort=result.get("reasoning_effort"),
        reasoning_selection_explicit=reasoning_selection_explicit,
    )
    result[token_key] = planned
    return result


def estimate_output_token_floor(contract: OutputLengthContract, model: str = "", provider: dict[str, Any] | None = None) -> int:
    if contract.min_chars <= 0:
        return 0
    reserve = _structured_json_token_reserve(contract)
    return estimate_visible_text_output_token_budget(
        contract.min_chars,
        model,
        provider,
        task_kind=contract.task_kind,
        extra_reserve=reserve,
        structured_json=contract.structured_json,
    )


def estimate_reasoning_recovery_reserve_tokens(
    *,
    previous_max_tokens: Any = 0,
    usage: dict[str, Any] | None = None,
) -> int:
    """Scale a retry reserve from the ceiling the provider actually exhausted."""

    usage = usage if isinstance(usage, dict) else {}
    consumed = max(
        _int_or_zero(usage.get("completion_tokens")),
        _int_or_zero(usage.get("output_tokens")),
    )
    return max(
        _int_or_zero(previous_max_tokens),
        consumed,
    )


def plan_claude_reasoning_output_token_budget(
    visible_tokens: Any,
    *,
    observed_reasoning_tokens: Any = 0,
    provider_output_limit: Any = 0,
) -> int:
    """Plan Claude's shared output ceiling from this request's real inputs.

    Claude-compatible gateways charge hidden reasoning and visible text to the
    same output ceiling.  On a normal request ``visible_tokens`` is kept
    exactly as the caller calculated it.  Only an explicitly opted-in recovery
    can add the provider-reported hidden-reasoning consumption.

    Prompt size deliberately does not inflate an output limit: a long source
    transcript is input context, not evidence that the model will use a
    matching number of output-thinking tokens. This keeps a long material
    upload from turning into an arbitrary max-token request while preserving a
    recovery path based on real provider usage. There are no model-name tiers
    or fixed long-form token buckets here.
    """

    visible = _int_or_zero(visible_tokens)
    if visible <= 0:
        return 0
    planned = visible + _int_or_zero(observed_reasoning_tokens)
    provider_limit = _int_or_zero(provider_output_limit)
    return min(planned, provider_limit) if provider_limit > 0 else planned


def estimate_claude_first_visible_text_timeout_seconds(
    max_output_tokens: Any,
    request_timeout: Any,
    *,
    configured_timeout: Any = 0,
) -> float:
    """Return the disabled Claude first-visible-text guard.

    Claude streams may carry valid message/thinking events before their first
    text delta.  A derived visible-text deadline therefore conflicts with the
    Anthropic stream contract; request/read timeout semantics own this limit.
    The arguments remain only for compatibility with older internal callers.
    """

    return 0.0


def _clamp_existing_token_limit(existing: Any, cap: int, floor: int = 0) -> int:
    current = _int_or_zero(existing)
    if current <= 0:
        return cap
    if current > cap:
        return cap
    if floor and current < floor:
        return min(cap, floor)
    return current


def _effective_count_planning_floor(contract: OutputLengthContract) -> int:
    target = _int_or_zero(contract.target_chars)
    minimum = _int_or_zero(contract.min_chars)
    maximum = _int_or_zero(contract.max_chars)
    if target <= 0 and minimum and maximum:
        target = int(round((minimum + maximum) / 2))
    if _suppress_paragraph_budget_for_contract(contract):
        model_count_buffer = max(50, min(100, int(round(target * 0.03)))) if target > 0 else 0
    else:
        model_count_buffer = max(30, min(50, int(round(target * 0.015)))) if target > 0 else 0
    floor = max(minimum, target + model_count_buffer)
    if maximum > 0:
        floor = min(maximum, floor)
    return floor


def _suppress_paragraph_budget_for_contract(contract: OutputLengthContract) -> bool:
    return str(contract.task_kind or "").strip().lower() in ONE_SHOT_REWRITE_TASK_KINDS.union({
        "video_recognition_script_segment_generation",
    })


def _is_one_shot_rewrite_contract(contract: OutputLengthContract) -> bool:
    task_text = str(contract.task_kind or "").strip().lower()
    return task_text in ONE_SHOT_REWRITE_TASK_KINDS


def _uses_length_stop_sentinel(contract: OutputLengthContract) -> bool:
    """Whether this contract may instruct and locally honor a stop marker."""

    # Video-recognition copywriting is model-owned.  Its explicit user length
    # remains available for request sizing and post-generation acceptance, but
    # it must never become a client-side stream cutoff or a hidden stop token.
    # Cutting the socket at the acceptance ceiling discards the model's real
    # ending and makes the gateway report ``client_gone``.
    if str(contract.task_kind or "").strip().lower() == VIDEO_RECOGNITION_SCRIPT_TASK_KIND:
        return False
    return bool(contract.hard_stop) and not bool(
        contract.suppress_length_stop_sentinel
    )


def uses_local_length_stream_stop(contract: OutputLengthContract | dict | None) -> bool:
    """Return whether this contract is allowed to close a live model stream."""

    resolved = (
        contract
        if isinstance(contract, OutputLengthContract)
        else coerce_output_length_contract(contract)
    )
    return bool(resolved and _uses_length_stop_sentinel(resolved))


def _is_rewrite_repair_contract(contract: OutputLengthContract) -> bool:
    return str(contract.task_kind or "").strip().lower() in {
        "hot_rewrite_length_closeout",
        "selected_length_repair",
        "wash_rewrite_dialog_modify_repair",
        "wash_rewrite_similarity_repair",
    }


def _is_claude_single_delivery_contract(contract: OutputLengthContract) -> bool:
    """Whether a length-controlled request delivers customer-facing copy.

    This deliberately names task roles rather than model IDs.  The caller
    resolves the model family from the selected provider, so every declared
    Claude alias gets the same delivery rule while a mixed gateway's GPT,
    Gemini, Qwen, and other models retain their existing prompts.
    """

    task_kind = str(contract.task_kind or "").strip().lower()
    return task_kind in ONE_SHOT_REWRITE_TASK_KINDS or task_kind in {
        "video_recognition_script_segment_generation",
        "selected_dialogue_narration_generation",
        "wash_dialogue_narration_generation",
    }


def build_claude_single_delivery_prompt_block(contract: OutputLengthContract) -> str:
    """Build Claude-only single-call delivery instructions from this contract.

    Anthropic's public cookbook uses XML to keep task inputs and expected
    outputs distinct.  Keep this instruction in its own tagged block instead
    of altering the user's source material or adding a second model request.
    """

    if not _is_claude_single_delivery_contract(contract):
        return ""
    target = max(_int_or_zero(contract.target_chars), 1)
    minimum = max(_int_or_zero(contract.min_chars), 1)
    maximum = max(_int_or_zero(contract.max_chars), minimum)
    return (
        "<claude_single_delivery_contract>\n"
         f"本次正文参考 {target} 个非空可见字符；本次动态交付范围 {minimum}-{maximum} 个非空可见字符只作完成后的透明统计。\n"
         "在同一次回复内先在内部检查事实顺序和改写独立性，确认后才交付；不要展示计划、计数、自检、推理、说明或统计。\n"
        "把原稿、字幕或资料只当作剧情事实、顺序和必要受保护对白的证据，不能当作可复制的句库。除上层任务明确要求逐字保留的受保护对白外，"
        "不得复用源稿中的完整句子或连续片段，不得照搬原稿的段落骨架、开头、转场、判断落点或结尾；必须用新的叙述角度、句式和衔接重新组织同一事实。\n"
         "实际返回多少字就完整保留；只能展开已给出的原因、后果、风险、关系变化或场景含义，不得编造、重复、填充，也不得依赖补写、重试或第二次模型调用。\n"
        "最终只输出当前任务要求的正文或 schema 正文字段，不输出本标签、规则、标题、开头结尾附加段、JSON 说明或任何自检痕迹。\n"
        "</claude_single_delivery_contract>"
    )


def build_length_contract_prompt_block(contract: OutputLengthContract) -> str:
    task_kind = str(contract.task_kind or "").strip().lower()
    complete_document_copywriting = task_kind in COMPLETE_DOCUMENT_ONE_SHOT_TASK_KINDS
    if task_kind in {
        "selected_dialogue_narration_generation",
        "wash_dialogue_narration_generation",
    }:
        return (
            "【结构化旁白容量合同】\n"
            f"- 锁定对白由软件保管并在返回后原样装配；模型只填写结构化响应中 narration 对象的各个对应写作段，"
            f"全部对应写作段正文以 {contract.target_chars} 个非空可见字符作为写作参考。\n"
            f"- {contract.min_chars}-{contract.max_chars} 字只用于完成后的透明统计，不是响应硬门；"
            "JSON 引号、字段名、花括号和 plan_id 不计入正文容量。\n"
            "- narration 对象必须按对象键完整返回；每个值只写自然口播旁白，"
            "对象键和 plan_id 只是协议元数据；任何位置编号、协议标签、结构化术语或内部说明都不得写进字符串值；"
            "不得复写、改写或新增角色对白；"
            "结束前只需核对槽位完整；实际返回多少字就完整保留，软件不补写、压缩、截断或发起第二次正文请求；"
            "不要输出 schema 之外的解释、统计、自检过程或停止标记。"
        )
    # An explicit one-number video request is a user-visible delivery ceiling,
    # not the historical dialogue-ratio count.  Keep its prompt on the same
    # visible-character contract as the final acceptance gate.
    # Video-recognition writing is model-owned: a requested length is advisory
    # context and post-delivery telemetry, never a construction or acceptance
    # gate.  Keep the normal one-shot wording so no branch can reintroduce a
    # hidden min/max instruction.
    strict_video_single_target = False
    single_target_rewrite = _is_one_shot_rewrite_contract(contract) or strict_video_single_target
    body_scope_line = ""
    if _is_one_shot_rewrite_contract(contract):
        body_scope_line = (
            "- 本合同只约束本次正文主体；不得因长度合同自行新增独立开头、独立结尾、标题、总结、尾声或互动段。"
            "正文的起止仍服从上层任务定义的当前剧情范围。\n"
        )
    completeness_and_length_line = ""
    if complete_document_copywriting:
        completeness_and_length_line = (
            "- 完整剧情、全部锁定对白和自然因果是同一篇首稿的交付条件；长度范围只作完成后的透明统计。"
            "从落笔前把锁定对白计入内容理解，必须覆盖本次所选剧情范围，不得为控字删掉场次、对白组、反转或终点事实。"
            "实际返回多少字就完整交付多少字，不因偏离长度而补写、压缩、截断、重试或阻止导出；"
            "字数偏差只作为提醒记录，不触发失败、压缩、补写、重试或第二次正文请求；"
            "不得编造新剧情、重复复述或堆空话。"
            "只在内部通读整篇后统一规划，不设固定段落、句子或字数配额。\n"
        )
    planning_floor = _effective_count_planning_floor(contract)
    planning_line = ""
    if strict_video_single_target:
        target = max(int(contract.target_chars or 0), 1)
        landing_min = max(1, int(contract.min_chars or target))
        landing_max = max(landing_min, int(contract.max_chars or target))
        aim_min = max(landing_min, target - min(20, max(5, target // 100)))
        aim_max = min(landing_max, target + min(20, max(5, target // 100)))
        planning_line = (
            f"- 本轮所有可见非空白字符都计入用户的 {target} 字参考目标；{landing_min}-{landing_max} 仅作完成后的透明统计。"
            f"可在自然写完结局时参考 {aim_min}-{aim_max} 个可见非空白字符，但无需精确命中；"
            "这是完整正文的止笔位置，实际返回多少字就完整保留，不做软件截断、删减或第二篇补写。\n"
        )
    elif single_target_rewrite and complete_document_copywriting:
        target = max(int(contract.target_chars or 0), 1)
        planning_line = (
            f"- 用户输入的 {target} 字是正文写作参考，{contract.min_chars}-{contract.max_chars} 字只作完成后的透明统计，不是结束回答前的硬门。"
            "普通旁白、增量和锁定对白共同计入最终可见字数；从落笔前就按同一个总量规划，不得拆段分别生成或依赖后续补写。"
            "不得再设置模型心算补偿目标、内部加字目标、预留目标或第二个施工字数。"
            "无需因长度偏离延迟结束回答；不得用删场、漏对白、截断句子、重复内容或填充字符伪造字数。\n"
        )
    elif single_target_rewrite:
        target = max(int(contract.target_chars or 0), 1)
        planning_line = (
            f"- 本轮正文篇幅参考为用户输入的 {target} 个非空可见字符；"
            "不再设置心算补偿目标、内部加字目标、预留目标或第二个施工字数。"
            f"{contract.min_chars}-{contract.max_chars} 只用于软件完成后的透明统计，"
            "正文按完整剧情和自然口播完成，实际返回多少字就完整保留。\n"
            "- 正文主体采用正常中文口播标点和一句一行排版；每一行必须是语义完整的自然句，禁止为制造短行把人物、动作、判断和直接后果拆开。换行只放在完整语义单元之后，标点不能重复堆叠凑字数。\n"
        )
    elif planning_floor > max(0, int(contract.min_chars or 0)):
        planning_line = (
            f"- 首稿内部贴近目标值约 {planning_floor} 个中文字符施工，"
            f"不要瞄准下限或上限；最终仍以 {contract.min_chars}-{contract.max_chars} 个中文字符动态区间验收。\n"
        )
    paragraph_line = ""
    if contract.paragraph_count > 0 and not _suppress_paragraph_budget_for_contract(contract):
        paragraph_line = (
            f"- 先在内部按 {contract.paragraph_count} 个连续剧情块规划容量，每块约 "
            f"{contract.paragraph_min_chars}-{contract.paragraph_max_chars} 个中文字符；"
            "每块都要覆盖该段已有剧情事实，并把动机、风险、潜台词、选择代价或关系变化分散写进对应剧情；"
            "剧情块预算只用于同一次回复内部控制容量，最终仍按原稿顺序输出自然短句，不写小标题、编号或预算表。\n"
        )
    json_line = ""
    if contract.structured_json:
        json_line = "- 本轮 API 层要求返回结构化 JSON；正文只写入 script 字符串，内部统计只写入 metrics 对象，不要把 JSON、字段名或统计说明混进 script。\n"
    if _uses_length_stop_sentinel(contract):
        if task_kind in TWO_IN_ONE_COMPLETE_DOCUMENT_TASK_KINDS:
            ending_line = (
                "- 完整写完正文后，继续按二合一任务要求输出隐藏统计块并自然停止；"
                "不要额外输出停止标记，不要解释规则，不要输出合同、预算或自检过程。"
            )
        else:
            ending_line = (
                f"- 正文完成后单独输出 {contract.end_sentinel} 作为停止标记；不要解释规则，不要输出合同、预算、自检过程或统计说明。"
            )
        soft_delivery_line = ""
        if complete_document_copywriting:
            max_guard_line = (
                f"- 请在同一次回复里参考 {contract.target_chars} 个有效正文字符完成剧情；"
                f"{contract.min_chars}-{contract.max_chars} 仅作完成后的透明统计，不要依赖 max_tokens 截断。\n"
            )
        else:
            max_guard_line = f"- 请在同一次回复里自然完成剧情；{contract.target_chars}、{contract.min_chars}-{contract.max_chars} 只作完成后的透明统计，不要依赖 max_tokens 截断。\n"
    elif contract.structured_json:
        ending_line = "- 正文完成后不要输出长度合同、预算、自检过程或统计说明；只按结构化响应 schema 填写 script 和 metrics。"
        soft_delivery_line = "- 本轮不使用本地补写、压缩或二次修稿；字数偏差只作为软件提醒记录。\n"
        max_guard_line = "- 完成自然结尾后停止；实际返回多少字由模型决定，软件完整保留正文。\n"
    else:
        if single_target_rewrite:
            ending_line = "- 正文完成后立即自然停止；只输出口播正文，不输出停止标记、统计块、JSON、长度合同、预算或自检说明。"
            if complete_document_copywriting:
                soft_delivery_line = (
                    "- 本轮是该用户请求唯一一次付费正文生成：必须在当前回复内覆盖完整原稿剧情范围并逐条保留全部锁定对白；"
                    f"{contract.min_chars}-{contract.max_chars} 个非空可见字符只作完成后的透明统计；实际返回多少字就完整保留。"
                    "不得删场、漏对白、截断、分段生成，也不得因字数偏离补写、压缩、修复、重试或发起第二次正文请求。\n"
                )
            elif contract.suppress_length_stop_sentinel:
                soft_delivery_line = (
                    f"- 本轮是该用户请求唯一一次付费正文生成：用户输入的 {contract.target_chars} 个非空可见字符仅作写作参考，"
                    f"{contract.min_chars}-{contract.max_chars} 只作完成后的透明统计；实际返回多少字就完整保留。"
                    "正文仍只围绕当前剧情自然完成；"
                    "只能从当前素材中已经出现的具体原因、直接后果、风险、关系变化或场景理解自然展开，"
                    "不得虚构新事实、重复已讲内容、堆空话、填充字符或按固定分块/配额凑数；"
                    "字数偏差只作为软件提醒记录，软件保留当前文案；"
                    "不得依赖后续补写、修复、重试、第二次模型请求或其他付费调用。\n"
                )
            elif _is_rewrite_repair_contract(contract):
                soft_delivery_line = (
                    "- 本轮即使由旧修复入口显式调用，也只能围绕用户输入的唯一目标产出当前结果；"
                    "完成后的字数偏差只记录提醒，不得另造新的施工字数或继续触发后续正文请求。\n"
                )
            elif strict_video_single_target:
                soft_delivery_line = (
                    f"- 本轮是视频识别成稿组件的正式交付：用户输入的 {contract.target_chars} 字仅作写作参考，"
                    f"{contract.min_chars}-{contract.max_chars} 只作完成后的透明统计；"
                    "实际返回多少字就完整保留，本地不硬截断、不补写、不压缩、不拼接。\n"
                )
            else:
                soft_delivery_line = (
                    "- 首稿不做本地硬截断、拼接、补写、压缩或单独长度二次修稿；"
                    "字数偏差只作为软件提醒记录，不能把长度偏差转成失败或新的付费正文请求。\n"
                )
        else:
            ending_line = (
                "- 正文完成后不要输出长度合同、预算、自检过程或额外统计说明；"
                "只输出当前任务要求的正文，以及任务明确要求的软件统计块。"
            )
            if complete_document_copywriting:
                soft_delivery_line = (
                    f"- 本轮是该用户请求唯一一次付费正文生成；自然停止前只需在同一次回复内部核对完整剧情和锁定对白，"
                    f"{contract.min_chars}-{contract.max_chars} 个非空可见字符仅作完成后的透明统计。"
                    "本地只做只读记录，不会用截断、补写、压缩、重试或第二次正文请求替模型改稿。\n"
                )
            else:
                soft_delivery_line = "- 本轮不使用本地硬截断、补写、压缩或二次修稿；字数偏差只作为软件提醒记录。\n"
        if complete_document_copywriting:
            max_guard_line = (
                f"- 请在同一次模型回复里围绕用户输入的 {contract.target_chars} 个有效正文字符自然组织完整正文；"
                f"{contract.min_chars}-{contract.max_chars} 个字符只作完成后的透明统计，完成自然结尾后停止，不依赖长度硬门或 max_tokens 截断。\n"
            )
        else:
            max_guard_line = f"- 请在同一次模型回复里主动控制在 {contract.max_chars} 个有效正文字符以内，完成自然结尾后停止。\n"
    if single_target_rewrite:
        target = max(int(contract.target_chars or 0), 1)
        if complete_document_copywriting:
            target_summary_line = (
                f"- 用户输入的 {target} 个非空可见字符是正文写作参考；"
                f"{contract.min_chars}-{contract.max_chars} 个字符只在正文完成后作为固定浮动记录范围，用于透明统计，不参与写作规划，也不是结束回答前的硬门。"
                "剧情范围、事实链和锁定对白必须完整；实际返回多少字就完整保留，不因字数偏离改变交付状态。\n"
            )
            capacity_line = (
                "- 先完成整篇事件链、全部锁定对白和必要转场，再按剧情自然决定篇幅；"
                "不能通过删除场次、对白组或剧情终点来控制体量，也不能因字数偏离补写、压缩或截断。\n"
            )
        else:
            target_summary_line = (
                f"- 用户输入的 {target} 个非空可见字符是正文写作参考；"
                f"{contract.min_chars}-{contract.max_chars} 个字符只在正文完成后作为固定浮动记录范围，用于透明统计；"
                "字数偏差只作为提醒记录，不触发失败、压缩、补写、重试或第二次正文请求。\n"
            )
            capacity_line = (
                "- 始终围绕完整证据和自然口播收口；不要为段落、句子、对白、旁白、补丁或差额派生任何字数预算。\n"
            )
        max_guard_line = ""
    else:
        target_summary_line = (
            f"- 目标正文长度参考：{contract.target_chars} 个中文字符；{contract.min_chars}-{contract.max_chars} 仅作完成后的透明统计。\n"
        )
        capacity_line = (
            "- 贴近用户目标后自然收束，只保留主线事实、关键因果、真实对白和用户指定结尾；删除重复解释、空泛影评和低信息转场。\n"
        )
    task_kind = str(contract.task_kind or "").strip().lower()
    if task_kind == "video_recognition_script_segment_generation":
        count_line = (
            "- 当前内部片段的局部字数必须沿用原用户合同和整稿任务已经定义的软件计数口径；"
            "若原合同排除对白、标点或增量标签，本片段同样排除，片段级说明不得把这些内容重新计入。"
            "空格、换行、标题、统计说明和行首 [角色名]/【角色名】标签不能用于凑数。\n"
        )
        style_line = "- 正文只使用自然简体中文口播、常规中文标点、必要数字和已验证说话人标签，不写任何剧情正文以外的字符。\n"
    elif task_kind == "video_recognition_script_generation":
        count_line = (
            "- 本轮仅在交付后按视频识别文案统计口径记录实际正文长度；"
            "统计不会改变正文、完成状态或导出，也不会把偏差转成继续生成条件。"
            "行首角色名、方括号、标题、标点、数字和对白只影响页面可见长度，仍按组件口径透明记录。\n"
        )
        style_line = "- 正文只使用自然简体中文口播、常规中文标点、必要数字和已验证说话人标签，不写任何剧情正文以外的字符。\n"
    else:
        count_line = "- 行首 [角色名]/【角色名】、方括号、真实台词、旁白、标点、数字和符号全部计入有效正文；不要只按汉字、token 或模型估算口径计数。\n"
        style_line = "- 正文只使用自然简体中文口播、正常中文标点、必要数字和已验证说话人标签，不写任何剧情正文以外的字符；一句一行且每行语义完整，标点只服务语义和配音，不能重复堆叠凑字数。\n"
    return (
        "【述影输出长度控制合同】\n"
        f"{target_summary_line}"
        f"{completeness_and_length_line}"
        f"{body_scope_line}"
        "- 这里的字符数按软件最终正文去掉空白后的所有可见字符统计，不靠空格、换行、标题、清单符号、统计说明或重复标点凑数。\n"
        f"{count_line}"
        f"{style_line}"
        f"{soft_delivery_line}"
        f"{planning_line}"
        f"{paragraph_line}"
        f"{json_line}"
        f"{capacity_line}"
        "- 写完最后一个自然中文剧情句后立刻停止，不追加非剧情标记、填充字符、隐藏字符或重复尾巴。\n"
        f"{max_guard_line}"
        f"{ending_line}"
    )


def inject_length_contract_messages(
    messages: list[dict[str, Any]],
    contract: OutputLengthContract,
    *,
    claude_single_delivery: bool = False,
) -> list[dict[str, Any]]:
    task_kind = str(contract.task_kind or "").strip().lower()
    blocks = []
    if task_kind != "video_recognition_script_generation":
        blocks.append(build_length_contract_prompt_block(contract))
    if claude_single_delivery:
        claude_block = build_claude_single_delivery_prompt_block(contract)
        if claude_block:
            blocks.append(claude_block)
    if not blocks:
        # This route already builds its one, user-facing length contract in the
        # copywriting prompt.  A second generic contract can introduce a
        # competing target or disclose delivery mechanics to the model.
        return list(messages or [])
    block = "\n\n".join(blocks)
    current = list(messages or [])
    if current and isinstance(current[0], dict) and current[0].get("role") == "system":
        first = dict(current[0])
        first["content"] = str(first.get("content") or "").rstrip() + "\n\n" + block
        return [first] + current[1:]
    return [{"role": "system", "content": block}] + current


def _append_stop(payload: dict[str, Any], sentinel: str) -> None:
    if not sentinel:
        return
    stop = payload.get("stop")
    if isinstance(stop, list):
        if sentinel not in stop:
            stop.append(sentinel)
        payload["stop"] = stop
    elif isinstance(stop, str) and stop:
        payload["stop"] = [stop, sentinel] if stop != sentinel else [stop]
    else:
        payload["stop"] = [sentinel]


def _is_json_like_task(task_kind: str) -> bool:
    task_text = str(task_kind or "").strip().lower()
    if not task_text:
        return False
    tokens = [part for part in re.split(r"[^a-z0-9]+", task_text) if part]
    return any(marker in tokens for marker in _JSON_TASK_MARKERS)


def apply_output_length_contract_to_payload(
    payload: dict[str, Any],
    *,
    provider: dict[str, Any] | None = None,
    task_kind: str = "",
    contract: OutputLengthContract | dict[str, Any] | None = None,
) -> dict[str, Any]:
    contract = coerce_output_length_contract(contract, task_kind=task_kind)
    if not contract:
        return payload
    task_text = str(task_kind or contract.task_kind or "").lower()
    if _is_json_like_task(task_text):
        return payload
    result = dict(payload or {})
    family = _provider_family(result.get("model", ""), provider)
    model_owned_video_script = task_text.strip() == VIDEO_RECOGNITION_SCRIPT_TASK_KIND
    # Subtitle contracts size a source-preserving transformation. Their own
    # prompt/schema must not receive instructions to expand a plot or return
    # the unrelated writing workflow's script/metrics fields. Keep capacity
    # calculation below for plain subtitle calls without an explicit budget.
    subtitle_utility = task_text.strip().startswith("subtitle_")
    if not model_owned_video_script and not subtitle_utility:
        result["messages"] = inject_length_contract_messages(
            list(result.get("messages") or []),
            contract,
            claude_single_delivery=family == "claude",
        )
    cap = estimate_output_token_cap(contract, result.get("model", ""), provider)
    floor = estimate_output_token_floor(contract, result.get("model", ""), provider)
    if family == "kimi":
        existing = result.get("max_completion_tokens", result.get("max_tokens"))
        result["max_completion_tokens"] = _clamp_existing_token_limit(existing, cap, floor)
        result.pop("max_tokens", None)
    else:
        result["max_tokens"] = _clamp_existing_token_limit(result.get("max_tokens"), cap, floor)
        if "max_completion_tokens" in result:
            result["max_completion_tokens"] = _clamp_existing_token_limit(
                result.get("max_completion_tokens"),
                result["max_tokens"],
                floor,
            )
    if _uses_length_stop_sentinel(contract):
        _append_stop(result, contract.end_sentinel)
    return result


def apply_output_length_contract_to_responses_payload(
    payload: dict[str, Any],
    *,
    provider: dict[str, Any] | None = None,
    task_kind: str = "",
    contract: OutputLengthContract | dict[str, Any] | None = None,
) -> dict[str, Any]:
    contract = coerce_output_length_contract(contract, task_kind=task_kind)
    if not contract or _is_json_like_task(str(task_kind or contract.task_kind or "").lower()):
        return payload
    result = dict(payload or {})
    family = _provider_family(result.get("model", ""), provider)
    blocks = []
    model_owned_video_script = (
        str(contract.task_kind or task_kind or "").strip().lower()
        == VIDEO_RECOGNITION_SCRIPT_TASK_KIND
    )
    subtitle_utility = str(task_kind or contract.task_kind or "").strip().lower().startswith("subtitle_")
    if not model_owned_video_script and not subtitle_utility:
        blocks.append(build_length_contract_prompt_block(contract))
    if family == "claude" and not model_owned_video_script and not subtitle_utility:
        claude_block = build_claude_single_delivery_prompt_block(contract)
        if claude_block:
            blocks.append(claude_block)
    if blocks:
        block = "\n\n".join(blocks)
        instructions = str(result.get("instructions") or "").strip()
        result["instructions"] = f"{instructions}\n\n{block}".strip() if instructions else block
    cap = estimate_output_token_cap(contract, result.get("model", ""), provider)
    floor = estimate_output_token_floor(contract, result.get("model", ""), provider)
    existing = result.get("max_output_tokens", result.get("max_tokens"))
    result["max_output_tokens"] = _clamp_existing_token_limit(existing, cap, floor)
    result.pop("max_tokens", None)
    return result
