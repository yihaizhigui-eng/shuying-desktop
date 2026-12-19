# -*- coding: utf-8 -*-
"""Hidden AI metrics blocks for generated scripts."""

from __future__ import annotations

import json
import math
import re

from shuying_app.features.four_elements_audit import (
    AUDIT_PERCENT_KEYS,
    AUDIT_SCORE_KEYS,
    normalize_audit_metrics,
)

METRICS_START = "<<<SHUYING_METRICS_JSON>>>"
METRICS_END = "<<<END_SHUYING_METRICS_JSON>>>"


def parse_percent_value(value):
    if value is None:
        return None
    explicit_percent = False
    if isinstance(value, str):
        value = value.strip()
        explicit_percent = value.endswith(("%", "％"))
        value = value.rstrip("%％")
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    if not explicit_percent and 0.0 < number <= 1.0:
        number *= 100.0
    return max(0.0, min(100.0, number))


def parse_unbounded_percent_value(value, max_value=300.0):
    if value is None:
        return None
    explicit_percent = False
    if isinstance(value, str):
        value = value.strip()
        explicit_percent = value.endswith(("%", "％"))
        value = value.rstrip("%％")
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    if not explicit_percent and 0.0 < number <= 1.0:
        number *= 100.0
    return max(0.0, min(float(max_value), number))


def normalize_script_metrics(metrics):
    if not isinstance(metrics, dict):
        return {}
    normalized = {}
    aliases = {
        "source_dialogue_ratio": (
            "source_dialogue_ratio",
            "source_dialogue_ratio_percent",
            "sourceDialogueRatio",
            "original_dialogue_ratio",
            "originalDialogueRatio",
            "原稿对白占比",
            "原文案对白占比",
            "原片对白占比",
            "原声对白原占比",
        ),
        "increment_ratio": (
            "increment_ratio",
            "increment_ratio_percent",
            "increment_percent",
            "incrementRatio",
            "增量占比",
            "增量比例",
            "语义增量占比",
        ),
        "dialogue_ratio": (
            "dialogue_ratio",
            "dialogue_ratio_percent",
            "dialogue_percent",
            "dialogueRatio",
            "对白占比",
            "对白比例",
            "原声对白占比",
        ),
    }
    for target_key, keys in aliases.items():
        for key in keys:
            if key in metrics:
                value = parse_percent_value(metrics.get(key))
                if value is not None:
                    normalized[target_key] = value
                    break
    percent_aliases = {
        "similarity_percent": (
            "similarity_percent",
            "similarity",
            "similarityRatio",
            "similarity_ratio",
            "similarity_risk_percent",
            "narration_similarity",
            "narration_similarity_percent",
            "旁白相似度",
            "相似度",
            "相似度占比",
        ),
        "word_volume_ratio": (
            "word_volume_ratio",
            "word_ratio",
            "length_ratio",
            "字量占比",
            "字数达成率",
        ),
    }
    for target_key, keys in percent_aliases.items():
        for key in keys:
            if key in metrics:
                value = (
                    parse_unbounded_percent_value(metrics.get(key))
                    if target_key == "word_volume_ratio"
                    else parse_percent_value(metrics.get(key))
                )
                if value is not None:
                    normalized[target_key] = value
                    break

    semantic_score_aliases = {
        "dialogue_retention_score": ("dialogue_retention_score", "dialogueRetentionScore"),
        "conflict_strength": ("conflict_strength", "conflictStrength"),
        "rhythm_density": ("rhythm_density", "rhythmDensity"),
        "integration_naturalness_score": (
            "integration_naturalness_score",
            "integrationNaturalnessScore",
        ),
    }
    for target_key, keys in semantic_score_aliases.items():
        for key in keys:
            if key not in metrics:
                continue
            value = parse_percent_value(metrics.get(key))
            if value is not None:
                normalized[target_key] = value
                break

    scalar_aliases = {
        "quality_level": ("quality_level", "level", "status", "质检等级"),
        "word_count_status": ("word_count_status", "length_status", "字数状态"),
        "dialogue_status": ("dialogue_status", "对白状态"),
        "increment_status": ("increment_status", "增量状态"),
        "similarity_status": ("similarity_status", "similarity_risk", "相似度风险"),
        "summary": ("summary", "reason", "质检摘要"),
    }
    for target_key, keys in scalar_aliases.items():
        for key in keys:
            if key in metrics and metrics.get(key) not in (None, ""):
                normalized[target_key] = str(metrics.get(key)).strip()[:300]
                break
    dedupe_risk = str(metrics.get("dedupe_risk") or metrics.get("dedupeRisk") or "").strip()
    if dedupe_risk in {"低", "中", "高"}:
        normalized["dedupe_risk"] = dedupe_risk

    increment_type_coverage = metrics.get("increment_type_coverage")
    if increment_type_coverage is None:
        increment_type_coverage = metrics.get("incrementTypeCoverage")
    if isinstance(increment_type_coverage, (list, tuple)):
        normalized["increment_type_coverage"] = list(increment_type_coverage)
    coverage_passed = metrics.get("increment_type_coverage_passed")
    if coverage_passed is None:
        coverage_passed = metrics.get("incrementTypeCoveragePassed")
    if isinstance(coverage_passed, bool):
        normalized["increment_type_coverage_passed"] = coverage_passed

    bool_aliases = {
        "ending_completed": ("ending_completed", "endingComplete", "结局是否写完"),
        "has_fake_dialogue": ("has_fake_dialogue", "fake_dialogue", "存在假对白"),
        "has_fact_error": ("has_fact_error", "fact_error", "存在事实错误"),
        "meets_user_instruction": ("meets_user_instruction", "user_requirement_fit", "符合用户提示词"),
    }
    for target_key, keys in bool_aliases.items():
        for key in keys:
            if key not in metrics:
                continue
            value = metrics.get(key)
            if isinstance(value, bool):
                normalized[target_key] = value
            else:
                text = str(value or "").strip().lower()
                if text in {"true", "yes", "1", "pass", "ok", "是", "通过"}:
                    normalized[target_key] = True
                elif text in {"false", "no", "0", "fail", "failed", "否", "不通过"}:
                    normalized[target_key] = False
            if target_key in normalized:
                break

    int_aliases = {
        "word_count": ("word_count", "effective_word_count", "字数", "有效字数"),
        "effective_word_count": ("effective_word_count", "effectiveWordCount"),
        "body_word_count": ("body_word_count", "bodyWordCount"),
        "opening_word_count": ("opening_word_count", "openingWordCount"),
        "ending_word_count": ("ending_word_count", "endingWordCount"),
        "total_word_count": ("total_word_count", "totalWordCount"),
        "issue_count": ("issue_count", "问题数量"),
    }
    for target_key, keys in int_aliases.items():
        for key in keys:
            if key not in metrics:
                continue
            try:
                normalized[target_key] = int(round(float(metrics.get(key))))
                break
            except (TypeError, ValueError):
                continue

    list_aliases = {
        "blocking_issues": ("blocking_issues", "fatal_issues", "严重问题"),
        "warnings": ("warnings", "quality_issues", "提醒"),
    }
    for target_key, keys in list_aliases.items():
        for key in keys:
            value = metrics.get(key)
            if not value:
                continue
            if isinstance(value, list):
                items = [str(item).strip()[:180] for item in value if str(item).strip()]
            else:
                items = [str(value).strip()[:180]]
            if items:
                normalized[target_key] = items[:8]
                break

    audit_metrics = normalize_audit_metrics(metrics)
    for key in (*AUDIT_PERCENT_KEYS, *AUDIT_SCORE_KEYS):
        # Core script ratios above understand fractional values (for example
        # 0.05 means 5%).  The generic audit normalizer treats all numbers as
        # already-percent values, so it must not overwrite a more specific
        # normalized result with the raw fraction.
        if key not in normalized and audit_metrics.get(key) is not None:
            normalized[key] = audit_metrics[key]
    for key in ("score_scale_normalized", "score_scale_source"):
        if audit_metrics.get(key) is not None:
            normalized[key] = audit_metrics[key]
    return normalized


def iter_script_metric_sources(source):
    if not isinstance(source, dict):
        return
    yield source
    for key in (
        "metrics",
        "ai_metrics",
        "quality_metrics",
        "agent_ai_metrics",
        "agent_quality_payload",
        "quality_review",
        "agent_quality_report",
        "review",
        "raw",
    ):
        nested = source.get(key)
        if isinstance(nested, dict):
            yield from iter_script_metric_sources(nested)


def parse_int_metric_value(value):
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if math.isfinite(float(value)):
            return int(round(float(value)))
        return None
    match = re.search(r"\d+(?:\.\d+)?", str(value or ""))
    if not match:
        return None
    try:
        return int(round(float(match.group(0))))
    except (TypeError, ValueError):
        return None


def merge_script_metrics(*sources):
    merged = {}
    word_aliases = {
        "word_count": ("word_count", "wordCount"),
        "effective_word_count": ("effective_word_count", "effectiveWordCount"),
        "body_word_count": ("body_word_count", "bodyWordCount"),
        "script_chars": ("script_chars", "scriptChars", "script_chars_count"),
    }
    for source in sources:
        for item in iter_script_metric_sources(source):
            normalized = normalize_script_metrics(item)
            for key, value in normalized.items():
                if value is not None:
                    merged[key] = value
            for target_key, aliases in word_aliases.items():
                for alias in aliases:
                    value = parse_int_metric_value(item.get(alias))
                    if value is not None:
                        merged[target_key] = value
                        break
    return merged


def split_script_metrics_block(text):
    raw = str(text or "")
    start = raw.rfind(METRICS_START)
    if start < 0:
        return raw.strip(), {}
    end = raw.find(METRICS_END, start + len(METRICS_START))
    if end < 0:
        return raw[:start].rstrip(), {}
    before = raw[:start].rstrip()
    after = raw[end + len(METRICS_END):].lstrip()
    json_text = raw[start + len(METRICS_START):end].strip()
    metrics = {}
    try:
        parsed = json.loads(json_text)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", json_text)
        if match:
            try:
                parsed = json.loads(match.group(0))
            except json.JSONDecodeError:
                parsed = {}
        else:
            parsed = {}
    metrics = normalize_script_metrics(parsed)
    body_parts = [part for part in (before, after) if part.strip()]
    return "\n".join(body_parts).strip(), metrics


def strip_incomplete_script_metrics_block(text):
    raw = str(text or "")
    partial_matches = list(re.finditer(r"<<+\s*SHUYING_METRICS_JSON", raw, flags=re.IGNORECASE))
    if partial_matches:
        return raw[:partial_matches[-1].start()].rstrip()
    start = raw.rfind(METRICS_START)
    if start < 0:
        return raw.strip()
    return raw[:start].rstrip()
