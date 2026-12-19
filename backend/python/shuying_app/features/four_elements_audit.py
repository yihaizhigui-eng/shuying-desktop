# -*- coding: utf-8 -*-
"""Parsing and normalization helpers for the four-element quality audit."""

from __future__ import annotations

import json
import math
import re
from typing import Any, Iterable


FOUR_ELEMENT_SCORE_KEYS = (
    "knowledge_gain_score",
    "surprise_score",
    "expression_score",
    "emotional_resonance_score",
)

AUDIT_SCORE_KEYS = (
    *FOUR_ELEMENT_SCORE_KEYS,
    "increment_depth_score",
    "increment_distribution_score",
    "evidence_grounding_score",
    "originality_reconstruction_score",
    "plot_fidelity_score",
    "timeline_continuity_score",
    "transition_coherence_score",
)

AUDIT_PERCENT_KEYS = (
    "source_increment_ratio",
    "source_dialogue_ratio",
    "increment_ratio",
    "hard_increment_ratio",
    "deep_increment_ratio",
    "anchor_coverage_ratio",
    "generic_commentary_ratio",
    "dialogue_ratio",
    "similarity_percent",
    "semantic_audit_confidence",
)

_FIELD_ALIASES = {
    "knowledge_gain_score": ("knowledgeGainScore", "获得感", "获得感评分"),
    "surprise_score": ("surpriseScore", "惊喜感", "惊喜感评分"),
    "expression_score": ("expressionScore", "表达力", "表现力", "表达力评分", "表现力评分"),
    "emotional_resonance_score": ("emotionalResonanceScore", "感染力", "感染力评分"),
    "increment_depth_score": ("incrementDepthScore",),
    "increment_distribution_score": ("incrementDistributionScore",),
    "evidence_grounding_score": ("evidenceGroundingScore",),
    "originality_reconstruction_score": ("originalityReconstructionScore",),
    "plot_fidelity_score": ("plotFidelityScore",),
    "timeline_continuity_score": ("timelineContinuityScore",),
    "transition_coherence_score": ("transitionCoherenceScore",),
    "source_increment_ratio": ("sourceIncrementRatio",),
    "source_dialogue_ratio": ("sourceDialogueRatio",),
    "increment_ratio": ("incrementRatio",),
    "hard_increment_ratio": ("hardIncrementRatio",),
    "deep_increment_ratio": ("deepIncrementRatio",),
    "anchor_coverage_ratio": ("anchorCoverageRatio",),
    "generic_commentary_ratio": ("genericCommentaryRatio",),
    "dialogue_ratio": ("dialogueRatio",),
    "similarity_percent": ("similarityPercent", "similarity"),
    "semantic_audit_confidence": ("semanticAuditConfidence",),
}


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value in (None, ""):
        return None
    if isinstance(value, str):
        match = re.search(r"-?\d+(?:\.\d+)?", value.replace("，", ","))
        if not match:
            return None
        value = match.group(0)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return max(0.0, min(100.0, number))


def _json_objects(text: str) -> Iterable[dict[str, Any]]:
    current = str(text or "").strip().lstrip("\ufeff")
    if not current:
        return
    candidates = [current]
    candidates.extend(
        match.group(1).strip()
        for match in re.finditer(r"```(?:json)?\s*([\s\S]*?)```", current, flags=re.IGNORECASE)
    )
    decoder = json.JSONDecoder()
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except (TypeError, ValueError, json.JSONDecodeError):
            parsed = None
        if isinstance(parsed, dict):
            yield parsed
        for match in re.finditer(r"\{", candidate):
            try:
                parsed, _end = decoder.raw_decode(candidate[match.start() :])
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
            if isinstance(parsed, dict):
                yield parsed


def _flatten_audit_payload(payload: dict[str, Any]) -> dict[str, Any]:
    flattened = dict(payload)
    for key in ("metrics", "scores", "audit", "quality", "data", "result"):
        nested = payload.get(key)
        if isinstance(nested, dict):
            for nested_key, value in nested.items():
                flattened.setdefault(nested_key, value)
    return flattened


def _extract_loose_numbers(text: str) -> dict[str, Any]:
    extracted: dict[str, Any] = {}
    for canonical, aliases in _FIELD_ALIASES.items():
        for alias in (canonical, *aliases):
            pattern = rf"(?<![\w])['\"]?{re.escape(alias)}['\"]?\s*[:：=]\s*['\"]?(-?\d+(?:\.\d+)?)\s*%?"
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if match:
                extracted[canonical] = match.group(1)
                break
    return extracted


def normalize_audit_metrics(payload: dict[str, Any] | None) -> dict[str, Any]:
    """Canonicalize audit fields and repair common 10-point-scale responses."""

    if not isinstance(payload, dict):
        return {}
    normalized = _flatten_audit_payload(payload)
    for canonical, aliases in _FIELD_ALIASES.items():
        for key in (canonical, *aliases):
            value = _number(normalized.get(key))
            if value is not None:
                normalized[canonical] = value
                break

    available_scores = [
        normalized[key]
        for key in AUDIT_SCORE_KEYS
        if isinstance(normalized.get(key), (int, float))
    ]
    # Some models ignore the requested 0-100 scale and return every quality
    # dimension on a 0-10 scale while confidence and ratios remain percentages.
    ten_point_scale = len(available_scores) >= len(FOUR_ELEMENT_SCORE_KEYS) and max(available_scores, default=100) <= 10
    if ten_point_scale:
        for key in AUDIT_SCORE_KEYS:
            value = normalized.get(key)
            if isinstance(value, (int, float)):
                normalized[key] = max(0.0, min(100.0, float(value) * 10.0))
        normalized["score_scale_normalized"] = True
        normalized["score_scale_source"] = "0-10"

    return normalized


def parse_audit_metrics(raw: Any) -> dict[str, Any]:
    """Parse plain, fenced, nested, or lightly malformed model audit output."""

    if isinstance(raw, dict):
        return normalize_audit_metrics(raw)
    text = str(raw or "").strip()
    best: dict[str, Any] = {}
    best_count = -1
    for candidate in _json_objects(text):
        normalized = normalize_audit_metrics(candidate)
        score_count = sum(normalized.get(key) is not None for key in FOUR_ELEMENT_SCORE_KEYS)
        if score_count > best_count:
            best = normalized
            best_count = score_count
        if score_count == len(FOUR_ELEMENT_SCORE_KEYS):
            return normalized
    loose = normalize_audit_metrics(_extract_loose_numbers(text))
    loose_count = sum(loose.get(key) is not None for key in FOUR_ELEMENT_SCORE_KEYS)
    return loose if loose_count > best_count else best


def has_complete_four_element_scores(payload: dict[str, Any] | None) -> bool:
    normalized = normalize_audit_metrics(payload)
    return all(normalized.get(key) is not None for key in FOUR_ELEMENT_SCORE_KEYS)
