# -*- coding: utf-8 -*-
"""Hard quality contract for pre-signing selected works."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

from shuying_app.features.copywriting_increment_taxonomy import (
    MINIMUM_INCREMENT_TYPE_COUNT,
    validate_increment_coverage_evidence,
    validate_increment_type_coverage,
)
from shuying_app.features.script_workspace.retention_rhythm import evaluate_retention_metrics
from shuying_app.features.selected.dialogue_blocks import (
    extract_protected_dialogue_lines,
    parse_protected_dialogue_line,
)


SELECTED_INCREMENT_MIN = 35.0
SELECTED_INCREMENT_MAX = 40.0
SELECTED_DEEP_INCREMENT_MIN = 26.0
SELECTED_DEPTH_SCORE_MIN = 78.0
SELECTED_DISTRIBUTION_SCORE_MIN = 72.0
SELECTED_ANCHOR_COVERAGE_MIN = 60.0
SELECTED_GENERIC_COMMENTARY_MAX = 6.0
SELECTED_AUDIT_CONFIDENCE_MIN = 70.0
SELECTED_KNOWLEDGE_GAIN_SCORE_MIN = 75.0
SELECTED_SURPRISE_SCORE_MIN = 68.0
SELECTED_EXPRESSION_SCORE_MIN = 75.0
SELECTED_EMOTIONAL_RESONANCE_SCORE_MIN = 70.0
SELECTED_EVIDENCE_GROUNDING_SCORE_MIN = 75.0
SELECTED_ORIGINALITY_RECONSTRUCTION_SCORE_MIN = 72.0
SELECTED_PLOT_FIDELITY_SCORE_MIN = 88.0
SELECTED_TIMELINE_CONTINUITY_SCORE_MIN = 88.0
SELECTED_TRANSITION_COHERENCE_SCORE_MIN = 85.0
SELECTED_MOVIE_COMMENTARY_CLARITY_SCORE_MIN = 85.0
SELECTED_VOICEOVER_FLOW_SCORE_MIN = 82.0
SELECTED_INTEGRATION_NATURALNESS_SCORE_MIN = 75.0

SELECTED_MOVIE_COMMENTARY_CLARITY_ISSUE_CODES = (
    "opening_context_missing",
    "character_reference_ambiguous",
    "time_space_transition_missing",
    "causal_transition_missing",
    "sentence_too_long_or_dense",
)
SELECTED_MOVIE_COMMENTARY_CLARITY_ISSUE_LABELS = {
    "opening_context_missing": "开场上下文不足",
    "character_reference_ambiguous": "人物指代不清",
    "time_space_transition_missing": "时空跳转缺少锚点",
    "causal_transition_missing": "因果承接不清",
    "sentence_too_long_or_dense": "口播句过长或信息过密",
}

SELECTED_EVIDENCE_MODE_VERIFIED_EXTERNAL = "verified_external"
SELECTED_EVIDENCE_MODE_SOURCE_LOCKED = "source_locked"
SELECTED_EVIDENCE_MODE_RECOVERY = "evidence_recovery"


_ARABIC_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?%?")
_EPISODE_TOKEN_RE = re.compile(r"第\s*(?:\d{1,3}|[零〇一二两三四五六七八九十百]{1,5})\s*[集回]")
_WORK_TITLE_RE = re.compile(r"《([^》\r\n]{1,80})》")


def _allowed_text_values(value: Any) -> list[str]:
    """Normalize user-owned metadata that may legitimately contain numbers."""

    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    if isinstance(value, (list, tuple, set)):
        return [str(item or "").strip() for item in value if str(item or "").strip()]
    return []


def selected_source_boundary_sufficient(source_text: str) -> bool:
    """Return whether there is user material to use as a closed fact boundary.

    External research is enrichment, never a delivery dependency.  The task
    entrypoints already reject an empty draft, so every non-empty draft must be
    allowed to continue in source-locked mode when lookup fails.  Length and
    structure remain quality signals; they must not turn a valid user draft
    into a fatal research error.
    """

    return bool(re.sub(r"\s+", "", str(source_text or "")))


def resolve_selected_evidence_mode(*, research_available: bool, source_text: str) -> str:
    """Choose one explicit evidence route without weakening writing quality gates."""

    if research_available:
        return SELECTED_EVIDENCE_MODE_VERIFIED_EXTERNAL
    if selected_source_boundary_sufficient(source_text):
        return SELECTED_EVIDENCE_MODE_SOURCE_LOCKED
    return SELECTED_EVIDENCE_MODE_RECOVERY


def build_selected_source_locked_evidence(source_text: str) -> str:
    """Build a compact closed-world contract for source-only selected writing.

    The complete source remains present in the generation prompt.  This card
    records the deterministic boundary so neither generation nor audit treats
    a failed web lookup as permission to use model memory.
    """

    lines = [line.strip() for line in str(source_text or "").splitlines() if line.strip()]
    parsed_dialogue = [
        parsed
        for line in lines
        if (parsed := parse_protected_dialogue_line(line)) is not None
    ]
    dialogue_lines = [item.line for item in parsed_dialogue]
    narration_lines = [line for line in lines if parse_protected_dialogue_line(line) is None]
    speakers = list(dict.fromkeys(item.role for item in parsed_dialogue))
    numbers = list(dict.fromkeys(_ARABIC_NUMBER_RE.findall(str(source_text or ""))))
    final_event = narration_lines[-1] if narration_lines else (lines[-1] if lines else "")
    return "\n".join(
        [
            "【原稿事实锁定卡｜最高优先级】",
            "证据模式：外部剧情资料本次未取得；下方用户原稿是唯一事实账本。",
            "允许：重组原稿事实链，并围绕原稿已有动作解释动机、风险、潜台词、关系变化和选择代价。",
            "禁止：使用模型记忆新增人物、地点、时间、数字、集数、身份、关系、动作、对白、死亡、反转、结局或原稿终点后的剧情。",
            f"事实账本规模：{len(lines)} 行，其中受保护对白 {len(dialogue_lines)} 行、旁白 {len(narration_lines)} 行。",
            f"受保护对白角色：{'、'.join(speakers) if speakers else '无括号角色对白'}。",
            f"阿拉伯数字白名单：{'、'.join(numbers) if numbers else '无'}。",
            f"正文硬截止点：{final_event[:220] or '原稿最后一个明确事件'}。",
            "输出前逐句回指用户原稿；无法回指的具体事实必须删除，不能用常识或模型记忆补齐目标字数。",
        ]
    ).strip()


def audit_selected_source_locked_facts(
    source_text: str,
    result_text: str,
    *,
    allowed_work_titles: Any = None,
    allowed_presenter_names: Any = None,
    allowed_additional_dialogue_text: str = "",
) -> dict[str, Any]:
    """Deterministically catch high-risk facts added in source-locked mode.

    This intentionally checks only facts that can be compared without a model:
    numbers, episode labels, quoted work titles, and protected dialogue.  The
    semantic audit remains responsible for narrative entities and causality.
    """

    source = str(source_text or "")
    result = str(result_text or "")
    issues: list[str] = []

    allowed_title_values = _allowed_text_values(allowed_work_titles)
    allowed_presenter_values = _allowed_text_values(allowed_presenter_names)
    source_numbers = set(_ARABIC_NUMBER_RE.findall(source))
    for allowed_text in (*allowed_title_values, *allowed_presenter_values):
        source_numbers.update(_ARABIC_NUMBER_RE.findall(allowed_text))
    new_numbers = sorted(set(_ARABIC_NUMBER_RE.findall(result)) - source_numbers)
    if new_numbers:
        issues.append("原稿事实锁定模式出现原稿没有的数字：" + "、".join(new_numbers[:8]))

    source_episodes = set(_EPISODE_TOKEN_RE.findall(source))
    new_episodes = sorted(set(_EPISODE_TOKEN_RE.findall(result)) - source_episodes)
    if new_episodes:
        issues.append("原稿事实锁定模式出现原稿没有的集数：" + "、".join(new_episodes[:6]))

    source_titles = set(_WORK_TITLE_RE.findall(source))
    source_titles.update(item.strip("《》") for item in allowed_title_values)
    source_titles.discard("")
    new_titles = sorted(set(_WORK_TITLE_RE.findall(result)) - source_titles)
    if new_titles:
        issues.append("原稿事实锁定模式出现原稿没有的作品名：" + "、".join(new_titles[:6]))

    source_dialogue_items = extract_protected_dialogue_lines(source)
    result_dialogue_items = extract_protected_dialogue_lines(result)
    source_dialogue = [item.line for item in source_dialogue_items]
    result_dialogue = [item.line for item in result_dialogue_items]
    additional_dialogue = [
        item.line
        for item in extract_protected_dialogue_lines(allowed_additional_dialogue_text)
    ]
    if additional_dialogue:
        allowed_counts = Counter(source_dialogue)
        for line, count in Counter(additional_dialogue).items():
            if line not in allowed_counts:
                allowed_counts[line] = count
        actual_counts = Counter(result_dialogue)
        dialogue_matches = all(
            count <= allowed_counts.get(line, 0)
            for line, count in actual_counts.items()
        )
        cursor = 0
        for line in result_dialogue:
            if cursor < len(source_dialogue) and line == source_dialogue[cursor]:
                cursor += 1
        dialogue_matches = dialogue_matches and cursor == len(source_dialogue)
    else:
        dialogue_matches = result_dialogue == source_dialogue
    if not dialogue_matches:
        issues.append("原稿事实锁定模式的受保护对白总数、顺序或文字发生变化")

    source_speakers = {item.role for item in source_dialogue_items}
    source_speakers.update(
        item.role
        for item in extract_protected_dialogue_lines(allowed_additional_dialogue_text)
    )
    result_speakers = {item.role for item in result_dialogue_items}
    new_speakers = sorted(result_speakers - source_speakers)
    if new_speakers:
        issues.append("原稿事实锁定模式出现原稿没有的对白角色：" + "、".join(new_speakers[:6]))

    return {
        "passed": not issues,
        "issues": issues,
        "new_numbers": new_numbers,
        "new_episode_labels": new_episodes,
        "new_work_titles": new_titles,
        "new_dialogue_speakers": new_speakers,
    }


def _number(metrics: dict[str, Any], key: str) -> float | None:
    try:
        value = float(metrics.get(key))
    except (TypeError, ValueError):
        return None
    return max(0.0, min(100.0, value))


def selected_semantic_narration_line_ids(text: str) -> tuple[str, ...]:
    """Return the ordinary narration line ids used by the semantic auditor."""

    line_ids: list[str] = []
    for line in str(text or "").splitlines():
        cleaned = line.strip()
        if not cleaned or parse_protected_dialogue_line(line) is not None:
            continue
        line_ids.append(f"L{len(line_ids) + 1}")
    return tuple(line_ids)


def evaluate_selected_semantic_metrics(
    metrics: dict[str, Any] | None,
    *,
    available_line_ids: Any = None,
    enforce_increment_ratio: bool = True,
) -> tuple[bool, list[str]]:
    """Validate both semantic increment volume and whether that increment is useful."""

    values = metrics if isinstance(metrics, dict) else {}
    issues: list[str] = []

    if enforce_increment_ratio:
        increment_ratio = _number(values, "increment_ratio")
        if increment_ratio is None:
            issues.append("独立语义审计未返回增量占比")
        elif not SELECTED_INCREMENT_MIN <= increment_ratio <= SELECTED_INCREMENT_MAX:
            issues.append(
                f"语义增量 {increment_ratio:.1f}% 未进入 "
                f"{SELECTED_INCREMENT_MIN:.0f}%-{SELECTED_INCREMENT_MAX:.0f}% 硬区间"
            )

    coverage_evidence = validate_increment_coverage_evidence(
        values.get("increment_type_coverage"),
        available_line_ids=available_line_ids,
    )
    issues.extend(coverage_evidence.coverage_report.issues)
    issues.extend(coverage_evidence.issues)

    naturalness = _number(values, "integration_naturalness_score")
    if naturalness is None:
        issues.append("独立语义审计未返回增量自然融入分")
    elif naturalness < SELECTED_INTEGRATION_NATURALNESS_SCORE_MIN:
        issues.append(
            f"增量自然融入分 {naturalness:.1f} 低于硬下限 "
            f"{SELECTED_INTEGRATION_NATURALNESS_SCORE_MIN:.0f}"
        )

    checks = (
        (
            "deep_increment_ratio",
            SELECTED_DEEP_INCREMENT_MIN,
            None,
            "深层增量占比",
        ),
        (
            "increment_depth_score",
            SELECTED_DEPTH_SCORE_MIN,
            None,
            "增量深度分",
        ),
        (
            "increment_distribution_score",
            SELECTED_DISTRIBUTION_SCORE_MIN,
            None,
            "增量分布分",
        ),
        (
            "anchor_coverage_ratio",
            SELECTED_ANCHOR_COVERAGE_MIN,
            None,
            "关键剧情锚点覆盖",
        ),
        (
            "generic_commentary_ratio",
            None,
            SELECTED_GENERIC_COMMENTARY_MAX,
            "空泛评论占比",
        ),
        (
            "semantic_audit_confidence",
            SELECTED_AUDIT_CONFIDENCE_MIN,
            None,
            "独立审计置信度",
        ),
        ("knowledge_gain_score", SELECTED_KNOWLEDGE_GAIN_SCORE_MIN, None, "获得感"),
        ("surprise_score", SELECTED_SURPRISE_SCORE_MIN, None, "惊喜感"),
        ("expression_score", SELECTED_EXPRESSION_SCORE_MIN, None, "表达力"),
        ("emotional_resonance_score", SELECTED_EMOTIONAL_RESONANCE_SCORE_MIN, None, "感染力"),
        ("evidence_grounding_score", SELECTED_EVIDENCE_GROUNDING_SCORE_MIN, None, "剧情证据扎根度"),
        (
            "originality_reconstruction_score",
            SELECTED_ORIGINALITY_RECONSTRUCTION_SCORE_MIN,
            None,
            "原创观看角度重构度",
        ),
        ("plot_fidelity_score", SELECTED_PLOT_FIDELITY_SCORE_MIN, None, "剧情事实一致度"),
        ("timeline_continuity_score", SELECTED_TIMELINE_CONTINUITY_SCORE_MIN, None, "时间线连续度"),
        ("transition_coherence_score", SELECTED_TRANSITION_COHERENCE_SCORE_MIN, None, "转场承接度"),
    )
    for key, minimum, maximum, label in checks:
        value = _number(values, key)
        if value is None:
            issues.append(f"独立语义审计未返回{label}")
        elif minimum is not None and value < minimum:
            issues.append(f"{label} {value:.1f} 低于硬下限 {minimum:.0f}")
        elif maximum is not None and value > maximum:
            issues.append(f"{label} {value:.1f}% 超过硬上限 {maximum:.0f}%")

    optional_score_checks = (
        (
            "movie_commentary_clarity_score",
            SELECTED_MOVIE_COMMENTARY_CLARITY_SCORE_MIN,
            "电影解说可懂性",
        ),
        (
            "voiceover_flow_score",
            SELECTED_VOICEOVER_FLOW_SCORE_MIN,
            "配音流畅度",
        ),
    )
    for key, minimum, label in optional_score_checks:
        value = _number(values, key)
        if value is not None and value < minimum:
            issues.append(f"{label} {value:.1f} 低于硬下限 {minimum:.0f}")

    _retention_passed, retention_issues = evaluate_retention_metrics(
        values,
        "selected",
        require_all=True,
    )
    issues.extend(retention_issues)

    issues = list(dict.fromkeys(str(item) for item in issues if str(item).strip()))
    return not issues, issues
