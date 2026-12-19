# -*- coding: utf-8 -*-
"""Shared retention and pacing contracts for commentary writing products.

The helpers in this module deliberately stay component-neutral.  Selected,
wash and merge own their generation and repair pipelines, while this module
keeps the platform-facing quality language and thresholds consistent.
"""

from __future__ import annotations

from typing import Any


RETENTION_SCORE_KEYS = (
    "opening_retention_score",
    "setup_efficiency_score",
    "turning_point_tension_score",
    "creator_voice_score",
    "freshness_value_score",
)
RETENTION_RATIO_KEYS = ("repetitive_setup_ratio",)
RETENTION_METRIC_KEYS = (*RETENTION_SCORE_KEYS, *RETENTION_RATIO_KEYS)

# Selected, wash and merge may spend at most two model rewrites on one body.
# Keep this shared so a caller cannot silently reopen an unbounded repair loop.
MAX_SCRIPT_CONTENT_REPAIR_ATTEMPTS = 2


_METRIC_LABELS = {
    "opening_retention_score": "开头留存力",
    "setup_efficiency_score": "铺垫信息效率",
    "turning_point_tension_score": "关键转折张力",
    "creator_voice_score": "创作者个人辨识度",
    "freshness_value_score": "内容新鲜价值",
    "repetitive_setup_ratio": "重复铺垫占比",
}


def _uses_selected_thresholds(component: str, selected_stage: bool | None = None) -> bool:
    value = str(component or "").strip().lower()
    if value == "selected":
        return True
    if value == "merge":
        return bool(selected_stage)
    return False


def retention_metric_thresholds(
    component: str,
    *,
    selected_stage: bool | None = None,
) -> dict[str, tuple[float | None, float | None, str]]:
    """Return min/max/label thresholds without making failures blocking."""

    if _uses_selected_thresholds(component, selected_stage):
        values = {
            "opening_retention_score": (80.0, None),
            "setup_efficiency_score": (78.0, None),
            "turning_point_tension_score": (78.0, None),
            "creator_voice_score": (75.0, None),
            "freshness_value_score": (70.0, None),
            "repetitive_setup_ratio": (None, 8.0),
        }
    else:
        values = {
            "opening_retention_score": (75.0, None),
            "setup_efficiency_score": (75.0, None),
            "turning_point_tension_score": (72.0, None),
            "creator_voice_score": (65.0, None),
            "freshness_value_score": (60.0, None),
            "repetitive_setup_ratio": (None, 10.0),
        }
    return {
        key: (minimum, maximum, _METRIC_LABELS[key])
        for key, (minimum, maximum) in values.items()
    }


def build_retention_rhythm_contract(
    component: str,
    *,
    detached_opening: bool = False,
) -> str:
    """Build concise generation guidance shared by all three products."""

    component_value = str(component or "").strip().lower()
    component_label = {
        "selected": "精选作品",
        "wash": "爆款重构",
        "merge": "二合一",
    }.get(component_value, "影视解说")
    opening_rule = (
        "完整正文写完后会单独生成开头；正文不要偷写第二个导语，但要提供足够清楚的高价值冲突、误判、关系反差或后果证据，供独立开头从全篇选择最强入口。"
        if detached_opening
        else "没有独立开头组件时，正文最前两句必须直接承担进入故事和抓住注意力的作用；从当前范围内最强的真实冲突、人物误判、关系反差、高压处境或可确认后果进入，不从片名介绍、低信息日常或百科背景开始。"
    )
    return f"""【{component_label}平台留存与节奏合同】
- {opening_rule}
- 写作前只在内部把剧情证据分为压缩、正常、放大三类，不输出分类：重复证明同一种心理、状态、走位或关系的信息要合并；建立因果所必需的动作正常讲；身份暴露、关系换位、不可逆选择、关键反转和范围内最终结果要放大。
- 放大关键转折不是堆更多解释。反转前先立住人物或观众原有预期，揭晓处用更短、更清楚的口播句，揭晓后交代它怎样改变人物处境、关系、风险或代价，再进入下一项事实，给情绪留下消化空间。
- 同一组事实只保留一层最有观看收益的解释。连续换说法证明同一个心理或结论，属于重复铺垫；删掉重复后用事实动作和直接后果修好承接，不能把故事剪断。
- 个人判断必须分散长在具体剧情节点上，优先解释动机、潜台词、关系变化、风险和选择代价；联系日常生活时只用一两句贴住当前人物行为的观察，不在结尾突然写通用人生道理。
- 新鲜价值既可以来自有证据的反直觉理解，也可以来自可靠资料支持的上映讨论、创作背景、演员作品联系或彩蛋。没有可靠来源时宁可只写剧情内的新理解，禁止编造冷知识、评分、票房、热评、主创意图或个人经历。
- 最终正文仍然是一篇连续可配音口播稿，不输出节奏标签、分类、评分、审计过程或剪辑说明。"""


def build_retention_audit_contract(
    component: str,
    *,
    selected_stage: bool | None = None,
    full_delivery: bool = True,
) -> str:
    """Describe the six semantic metrics for an independent model audit."""

    thresholds = retention_metric_thresholds(
        component,
        selected_stage=selected_stage,
    )
    threshold_lines = []
    for key in RETENTION_METRIC_KEYS:
        minimum, maximum, label = thresholds[key]
        if minimum is not None:
            threshold_lines.append(f"- {key}（{label}）要求不低于 {minimum:.0f}。")
        else:
            threshold_lines.append(f"- {key}（{label}）要求不高于 {maximum:.0f}%。")
    scope_rule = (
        "按已经拼接完成的开头、正文和结尾全文判断；开头如果是独立组件，也必须计入留存体验。"
        if full_delivery
        else "本次只看正文主体；若独立开头尚未生成，不因缺少独立开头扣分，但仍检查正文内部铺垫效率、转折张力、个人判断和新鲜价值。"
    )
    return "\n".join(
        (
            "【平台留存与节奏审计】",
            f"- {scope_rule}",
            "- opening_retention_score：陌生观众是否能在最前面的有效内容里迅速遇到具体冲突、误判、反差、压力或后果；片名介绍、背景课和万能金句不得高分。",
            "- setup_efficiency_score：前中段是否只保留理解故事需要的铺垫，是否合并了反复证明同一种心理、处境或关系的低信息内容。",
            "- turning_point_tension_score：关键反转是否有预期、短句揭晓和局势余震，是否避免把身份暴露、关系翻转或最终反制一口气带过。",
            "- creator_voice_score：是否分散出现贴住人物行动的个人判断与自然生活联想，让观众听得出创作者视角；结尾临时上价值不得高分。",
            "- freshness_value_score：是否提供有证据的新观看角度或可靠背景信息。没有外部资料时，剧情内有证据的反直觉理解也可以得高分；无证冷知识必须低分。",
            "- repetitive_setup_ratio：重复表达同一种心理、状态、背景或已成立结论的有效字符占全文比例。",
            *threshold_lines,
        )
    )


def evaluate_retention_metrics(
    metrics: dict[str, Any] | None,
    component: str,
    *,
    selected_stage: bool | None = None,
    require_all: bool = True,
) -> tuple[bool, list[str]]:
    """Evaluate quality as warnings; callers decide how to present them."""

    values = metrics if isinstance(metrics, dict) else {}
    thresholds = retention_metric_thresholds(
        component,
        selected_stage=selected_stage,
    )
    issues: list[str] = []
    for key in RETENTION_METRIC_KEYS:
        minimum, maximum, label = thresholds[key]
        try:
            value = float(values.get(key))
        except (TypeError, ValueError):
            if require_all:
                issues.append(f"独立审计未返回{label}")
            continue
        value = max(0.0, min(100.0, value))
        if minimum is not None and value < minimum:
            issues.append(f"{label} {value:.1f} 低于建议线 {minimum:.0f}")
        elif maximum is not None and value > maximum:
            issues.append(f"{label} {value:.1f}% 高于建议上限 {maximum:.0f}%")
    return not issues, issues


__all__ = [
    "MAX_SCRIPT_CONTENT_REPAIR_ATTEMPTS",
    "RETENTION_METRIC_KEYS",
    "RETENTION_RATIO_KEYS",
    "RETENTION_SCORE_KEYS",
    "build_retention_audit_contract",
    "build_retention_rhythm_contract",
    "evaluate_retention_metrics",
    "retention_metric_thresholds",
]
