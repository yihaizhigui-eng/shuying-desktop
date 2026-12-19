# -*- coding: utf-8 -*-
"""Structured response contract for video-recognition script generation."""

from __future__ import annotations

import json
import re
from numbers import Integral

from shuying_app.features.ai_metrics import normalize_script_metrics


def video_copywriting_script_only_length_plan(
    *,
    target_chinese_chars: int,
    min_chinese_chars: int,
    max_chinese_chars: int,
) -> dict:
    """Return compatibility metadata without deriving a writing budget.

    Length values are retained for post-delivery telemetry only.  No movement,
    floor, ceiling, landing band, or draft aim is derived from them.
    """
    del target_chinese_chars, min_chinese_chars, max_chinese_chars
    return {
        "movement_count": 0,
        "movement_min_han_chars": 0,
        "movement_max_han_chars": 0,
        "visible_script_min_chars": 0,
        "visible_script_max_chars": 0,
        "visible_script_landing_min_chars": 0,
        "visible_script_landing_max_chars": 0,
        "draft_aim_han_chars": 0,
        "fact_source_max_items": 0,
    }


def video_copywriting_script_only_response_format(
    *,
    target_chinese_chars=None,
    min_chinese_chars=None,
    max_chinese_chars=None,
    require_fact_sources=False,
):
    """Build a script-only schema; any explicit character range is advisory metadata."""

    if (
        isinstance(min_chinese_chars, bool)
        or isinstance(max_chinese_chars, bool)
        or not isinstance(min_chinese_chars, Integral)
        or not isinstance(max_chinese_chars, Integral)
        or min_chinese_chars <= 0
        or max_chinese_chars < min_chinese_chars
    ):
        return None

    min_chars = int(min_chinese_chars)
    max_chars = int(max_chinese_chars)
    if target_chinese_chars is None:
        target_chars = int((min_chars + max_chars) / 2)
    elif (
        isinstance(target_chinese_chars, bool)
        or not isinstance(target_chinese_chars, Integral)
        or target_chinese_chars < min_chars
        or target_chinese_chars > max_chars
    ):
        return None
    else:
        target_chars = int(target_chinese_chars)
    # Length is a model hint and a post-delivery statistic. It must not become
    # a provider/schema rejection or an instruction to rewrite the story.
    script_schema = {"type": "string"}
    visible_length_description = (
        f"The user-supplied Han-character reference range {min_chars}-{max_chars} "
        f"and the user's declared target of {target_chars} are advisory only; they are not a schema bound, "
        "completion gate, or second writing target. "
        "Organize the complete evidence-backed story naturally into clear scene beats rather than placing several scenes inside one summary line; "
        "The model may finish naturally "
        "when the evidence-backed story is complete; software records the actual local "
        "Han-character count after delivery. Do not pad, truncate, rewrite, or delay a "
        "complete story to satisfy those numbers. Punctuation, whitespace, Latin letters, "
        "digits, and speaker labels are excluded from that local statistic. "
    )
    script_schema["description"] = (
        (
            "The complete final user-facing script in one JSON string field. Follow the user's prompt and "
            "selected style preset; do not infer a hook, fixed paragraphing, dialogue quota, "
            "or local writing template when the user did not request one. Preserve the full "
            "story scope established from the evidence plan and do not expose that plan. When "
            "the user requests a complete story or beginning-to-end coverage, retain the actual "
            "initiating event and its causal setup somewhere in the narrative; this content "
            "coverage requirement does not prescribe the first sentence or chronological narration. "
            "Use natural sentence punctuation and paragraph breaks as the writing itself needs; "
            "one JSON field does not mean one sentence, one paragraph, or text without pauses. "
            "Unless the user explicitly asks for single-paragraph output, keep adjacent complete "
            "oral sentences or small scene beats on separate lines so the result can be read aloud "
            "and edited against video. This is not a fixed line-count template: it only prevents a "
            "few giant paragraphs from carrying many unrelated scenes. If one line contains several "
            "sentence endings or more than one scene transition, split it at natural breath points "
            "instead of merging it into a written synopsis block. "
            "As a practical oral-delivery rule, most narration lines should be one complete breath "
            "with one action, exchange, reaction, or direct consequence; very long narration lines "
            "should be rare and must not carry several scenes or several rounds of action-reaction. "
            "For Chinese film-commentary delivery, write in oral scene beats rather than a few "
            "large recap paragraphs: each beat should let the audience hear the current action, "
            "exchange, reaction, direct consequence, or next pressure before moving on. This is "
            "not a fixed line-count rule and not a dialogue quota; it prevents the model from "
            "hiding several scenes inside one broad plot-summary paragraph. "
            "This strict script-only structured route is used only when the user did not request a "
            "fixed original-dialogue output format, so do not force a dialogue quota, ratio, opening "
            "dialogue, or line-count template. When a key exchange, reversal, pressure beat, or "
            "character decision depends on dialogue, narrate the meaning and immediate consequence "
            "in commentary, or naturally include a small number of standalone [speaker] dialogue "
            "lines only when they can be copied verbatim from supplied dialogue evidence. Every "
            "standalone dialogue line must pass local quote matching; if exact evidence is uncertain, "
            "write the dialogue meaning as narration instead. "
             "The user's declared length request is guidance for this single response, not a hard "
             "completion condition. Counted Han characters are recorded locally after "
             "delivery; do not substitute token estimates, and do not continue, compress, or stop "
             "the story solely because the count differs. "
             + visible_length_description
             + "Before drafting, privately understand the complete evidence-backed story and let each "
             "scene carry the action, pressure, reaction, and consequence it naturally needs. "
             "Do not expose a private plan as JSON fields, headings, numbered sections, labels, or a "
             "compressed evidence layer. "
            "Do not spend the final several hundred characters restating the same achieved status, "
            "identity, city, table, rule, or future consequence in different words. Once the last "
            "evidence-backed action, choice, or direct consequence has been written clearly, end "
            "with one concise close instead of looping through abstract closing summaries. After "
            "the terminal evidence-backed event, use at most one compact closing sentence; do not "
            "add a second closing paragraph about identity, power, destiny, the city, the table, "
            "or the future, and never append stray multilingual text or words equivalent to "
            "the end before continuing. "
            "Do not draft the terminal evidence-backed event early merely to end. If the story needs "
            "more substance for clarity, expand underwritten middle "
            "scenes before the terminal event: setup, immediate action, reaction, reversal, and "
            "direct consequence. After the final evidence-backed action or result is written, stop "
            "after one short evidence-tied closing sentence. Never continue by circling through the "
            "same place, relationship state, identity change, conclusion, or future stakes. "
             "Do not use a private count gate before the terminal action. Punctuation and paragraphing "
             "may make visible length differ from the local Han-character statistic; that difference is "
             "reported transparently after delivery and does not make an otherwise complete script invalid. "
            "Do not add a post-story thematic coda, imagined scenery, future trailer language, "
            "abstract maxims, or repeated endings merely to satisfy a number. Expand only inside "
            "evidence-backed scenes when needed for story clarity, then close naturally. "
            "When the terminal story evidence contains a conflict chain such as intervention, "
            "pressure, refusal, returned object, cleanup, or follow-up talk, do not reduce it "
            "to a broad mood summary; use evidence-backed names or action-bound stable role "
            "labels so the reader can understand who pressured whom, who refused what, what "
            "was returned, and what cleanup or next conversation follows. Do not use generic "
            "phrases equivalent to someone, somebody, he, thing, or this matter for terminal "
            "pressure actors, refusers, threatened targets, or returned objects. "
             "Finish with a natural complete Chinese sentence when the evidence-backed story is complete. "
            "Never copy the user's instruction text, format rules, prohibitions, schema wording, "
            "or backstage prompt language into script as filler, notes, or ending text. "
            "Never append delivery notes such as please voice over, please dub, ready for narration, "
            "script complete, or equivalent Chinese service phrases inside script. "
             "Do not stop in the middle of a clause or cut the last sentence to fit a numeric reference. Never put "
            "counting notes, reasoning, generation "
            "commentary, or alternative drafts inside script. The JSON schema only wraps the final "
            "script for reliable parsing; it must not constrain the script's punctuation, paragraphs, "
            "wording, or creative form."
        )
    )
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "video_copywriting_continuous_script",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["script"],
                "properties": {
                    "script": script_schema,
                },
            },
        },
    }


def _number_or_none(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _read_requirement_field(requirements, key):
    if isinstance(requirements, dict):
        return requirements.get(key)
    return getattr(requirements, key, None)


def _ratio_bounds_with_exact_upper_tolerance(low, high, tolerance=2.0):
    low_value = _number_or_none(low)
    high_value = _number_or_none(high)
    if low_value is None and high_value is None:
        return None, None
    if low_value is None:
        low_value = high_value
    if high_value is None:
        high_value = low_value
    if low_value is None or high_value is None:
        return None, None
    low_value, high_value = min(low_value, high_value), max(low_value, high_value)
    if abs(low_value - high_value) <= 0.0001:
        high_value += max(0.0, float(tolerance or 0.0))
    return max(0.0, low_value), min(100.0, high_value)


def build_video_copywriting_generation_ratio_contract(requirements=None):
    requirements = requirements or {}
    increment_low, increment_high = _ratio_bounds_with_exact_upper_tolerance(
        _read_requirement_field(requirements, "increment_ratio_min"),
        _read_requirement_field(requirements, "increment_ratio_max"),
    )
    dialogue_low, dialogue_high = _ratio_bounds_with_exact_upper_tolerance(
        _read_requirement_field(requirements, "original_ratio_min"),
        _read_requirement_field(requirements, "original_ratio_max"),
    )
    contract = {}
    if increment_low is not None or increment_high is not None:
        contract["increment_ratio"] = {
            "minimum": increment_low,
            "maximum": increment_high,
        }
    if dialogue_low is not None or dialogue_high is not None:
        contract["dialogue_ratio"] = {
            "minimum": dialogue_low,
            "maximum": dialogue_high,
        }
    similarity_limit = _number_or_none(_read_requirement_field(requirements, "similarity_limit"))
    if similarity_limit is not None:
        contract["similarity_percent"] = {
            "minimum": 0.0,
            "maximum": min(100.0, max(0.0, similarity_limit)),
        }
    return contract


def _percent_field(description, ratio_contract=None, key=None):
    ratio_contract = ratio_contract if isinstance(ratio_contract, dict) else {}
    bounds = ratio_contract.get(key) if key else None
    field = {
        "type": "integer",
        "minimum": 0,
        "maximum": 100,
        "description": description,
    }
    if isinstance(bounds, dict):
        low = _number_or_none(bounds.get("minimum"))
        high = _number_or_none(bounds.get("maximum"))
        if low is not None:
            field["minimum"] = max(0.0, low)
        if high is not None:
            field["maximum"] = min(100.0, high)
        if low is not None or high is not None:
            bounds = []
            if low is not None:
                bounds.append(f">= {low:g}%")
            if high is not None:
                bounds.append(f"<= {high:g}%")
            field["description"] = (
                description
                + " Accepted range: "
                + " and ".join(bounds)
                + ". This is a hard generation contract: it must be the actual value of the final script. "
                "Return a whole-number percentage only. If the draft exceeds this range, revise the script before returning JSON; never report the target value or under-report an over-budget draft."
            )
    return field


def _effective_word_count_field(length_contract=None):
    contract = length_contract if isinstance(length_contract, dict) else {}
    try:
        min_chars = int(contract.get("min_chars", 0) or contract.get("min", 0) or 0)
        max_chars = int(contract.get("max_chars", 0) or contract.get("max", 0) or 0)
        target_chars = int(contract.get("target_chars", 0) or contract.get("target", 0) or 0)
    except Exception:
        min_chars = max_chars = target_chars = 0
    if target_chars <= 0 and min_chars and max_chars:
        target_chars = int((min_chars + max_chars) / 2)
    if min_chars <= 0 or max_chars <= 0:
        return None
    return {
        "type": "integer",
        "description": (
            "Transparent post-delivery statistic for the completed script. Report the local count of "
            "Simplified Chinese Han characters in the exact script string; this field is informational "
            f"and the reference target/range ({target_chars or int((min_chars + max_chars) / 2)}, {min_chars}-{max_chars}) "
            "does not reject, truncate, rewrite, retry, or delay the script. Punctuation, whitespace, "
            "line breaks, Latin letters, digits, titles, metrics text, and speaker labels do not count."
        ),
    }


def _script_length_schema_constraints(length_contract=None):
    contract = length_contract if isinstance(length_contract, dict) else {}
    try:
        min_chars = int(contract.get("min_chars", 0) or contract.get("min", 0) or 0)
        max_chars = int(contract.get("max_chars", 0) or contract.get("max", 0) or 0)
        target_chars = int(contract.get("target_chars", 0) or contract.get("target", 0) or 0)
    except Exception:
        min_chars = max_chars = target_chars = 0
    if target_chars <= 0 and min_chars and max_chars:
        target_chars = int((min_chars + max_chars) / 2)
    notes = []
    if min_chars > 0 and max_chars > 0:
        notes.append(f"reference Simplified Chinese Han character range {min_chars}-{max_chars} for transparent statistics")
        notes.append(
            "this is advisory only; finish the evidence-backed story naturally and let software record the actual count after delivery"
        )
    if target_chars > 0:
        notes.append(f"single target Han character count {target_chars}")
        notes.append(
            "count only Unified Chinese Han characters in the final script; punctuation, whitespace, titles, metrics text, Latin letters, digits, and speaker labels do not count"
        )
        notes.append(
            "use the target only as a writing hint; do not pad, truncate, compress, retry, or otherwise alter a complete story to match it"
        )
    notes.append(
        "script must contain only natural Simplified Chinese voiceover text, normal Chinese punctuation, Arabic numerals when needed, and verified speaker labels; Latin alphabet strings are not valid script content"
    )
    notes.append(
        "stop the script immediately after the final natural Chinese story sentence; do not add any non-story marker, padding, hidden character, or repeated tail"
    )
    return {}, "; ".join(notes)


def video_copywriting_generation_response_schema(ratio_contract=None, length_contract=None):
    script_constraints, length_note = _script_length_schema_constraints(length_contract)
    metrics_properties = {
        "source_dialogue_ratio": _percent_field(
            "Actual source/evidence dialogue percentage. This records the source material and is not the target for generated dialogue.",
            ratio_contract,
            "source_dialogue_ratio",
        ),
        "increment_ratio": _percent_field(
            "Actual semantic increment percentage in script: analysis, interpretation, motivation, outside-context explanation, or non-repetitive added meaning.",
            ratio_contract,
            "increment_ratio",
        ),
        "dialogue_ratio": _percent_field(
            "Actual final-script true dialogue percentage, counting only protected [speaker] dialogue body text and excluding speaker labels.",
            ratio_contract,
            "dialogue_ratio",
        ),
        "similarity_percent": _percent_field(
            "Actual semantic similarity risk between final script and source/style samples.",
            ratio_contract,
            "similarity_percent",
        ),
    }
    effective_count_field = _effective_word_count_field(length_contract)
    if effective_count_field:
        metrics_properties["effective_word_count"] = effective_count_field
    return {
        "type": "object",
        "description": "Return the final script first, then hidden metrics. Do not put metrics text inside script.",
        "additionalProperties": False,
        "required": ["script", "metrics"],
        "properties": {
            "script": {
                "type": "string",
                "description": (
                    "Final user-facing script only. This must be the first property generated so streaming can show the draft before hidden metrics."
                    " Write natural Simplified Chinese voiceover only, using normal Chinese punctuation, Arabic numerals when needed, and verified speaker labels."
                    " Stop script at the final natural Chinese story sentence; do not add any non-story marker, padding, hidden character, or repeated tail after it."
                     + (
                         f" Length reference: {length_note}. The metric is reported after the one-pass draft and "
                         "does not require the model to revise, truncate, supplement, retry, or substitute the script."
                         if length_note
                         else ""
                     )
                ),
                **script_constraints,
            },
            "metrics": {
                "type": "object",
                "description": "Transparent semantic metrics for the already written script. Report observed values; they do not change the script or its delivery status.",
                "additionalProperties": False,
                "required": list(metrics_properties.keys()),
                "properties": metrics_properties,
            },
        },
    }


def video_copywriting_generation_response_format(ratio_contract=None, length_contract=None):
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "video_recognition_script_generation",
            "strict": True,
            "schema": video_copywriting_generation_response_schema(
                ratio_contract,
                length_contract=length_contract,
            ),
        },
    }


def _strip_json_code_fence(text):
    current = str(text or "").strip()
    current = re.sub(r"^```(?:json)?\s*", "", current, flags=re.IGNORECASE).strip()
    current = re.sub(r"\s*```$", "", current).strip()
    return current


def normalize_video_copywriting_script_text(text):
    current = str(text or "")
    if not current:
        return ""
    if "\\" in current:
        current = (
            current.replace("\\r\\n", "\n")
            .replace("\\n", "\n")
            .replace("\\r", "\n")
        )
    current = current.replace("\r\n", "\n").replace("\r", "\n")
    current = "\n".join(line.strip() for line in current.split("\n"))
    return current.strip()


def extract_partial_script_from_generation_json(text):
    current = str(text or "")
    key_match = re.search(r'"script"\s*:', current)
    if not key_match:
        return ""
    index = key_match.end()
    while index < len(current) and current[index].isspace():
        index += 1
    if index >= len(current) or current[index] != '"':
        return ""
    index += 1
    chars = []
    while index < len(current):
        char = current[index]
        if char == '"':
            return normalize_video_copywriting_script_text("".join(chars))
        if char != "\\":
            chars.append(char)
            index += 1
            continue
        index += 1
        if index >= len(current):
            break
        escaped = current[index]
        if escaped == "n":
            chars.append("\n")
        elif escaped == "r":
            chars.append("\r")
        elif escaped == "t":
            chars.append("\t")
        elif escaped == "u":
            hex_value = current[index + 1:index + 5]
            if len(hex_value) < 4 or not re.fullmatch(r"[0-9a-fA-F]{4}", hex_value):
                break
            chars.append(chr(int(hex_value, 16)))
            index += 4
        else:
            chars.append(escaped)
        index += 1
    return normalize_video_copywriting_script_text("".join(chars))


def parse_video_copywriting_generation_payload_with_fact_sources(text):
    current = _strip_json_code_fence(text)
    if not current:
        return "", {}, []
    parsed = None
    try:
        parsed = json.loads(current)
    except json.JSONDecodeError:
        parsed = None
    if not isinstance(parsed, dict):
        return "", {}, []
    script = parsed.get("script")
    if not isinstance(script, str):
        return "", {}, []
    metrics_source = parsed.get("metrics")
    if not isinstance(metrics_source, dict):
        metrics_source = parsed
    fact_sources = parsed.get("fact_sources")
    if not isinstance(fact_sources, list):
        fact_sources = []
    return (
        normalize_video_copywriting_script_text(script),
        normalize_script_metrics(metrics_source),
        fact_sources,
    )


def parse_video_copywriting_generation_payload(text):
    script, metrics, _fact_sources = parse_video_copywriting_generation_payload_with_fact_sources(text)
    return script, metrics
