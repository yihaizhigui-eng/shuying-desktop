# -*- coding: utf-8 -*-
"""Canonical taxonomy and coverage rules for ShuYing copywriting increments.

This module deliberately contains no prompt assembly or model calls.  It gives
every writing component the same named directions and the same minimum coverage
rule before generation and audit layers are wired to it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


MINIMUM_INCREMENT_TYPE_COUNT = 4
AUTHOR_PERSONAL_INSIGHT = "author_personal_insight"


@dataclass(frozen=True)
class IncrementType:
    """One user-approved direction for a naturally integrated increment."""

    key: str
    label: str
    group: str
    evidence_mode: str
    viewer_question: str
    integration_boundary: str


@dataclass(frozen=True)
class IncrementTypeCoverageReport:
    """Deterministic validation result for an internal increment plan or audit."""

    requested_types: tuple[str, ...]
    recognized_types: tuple[str, ...]
    unknown_types: tuple[str, ...]
    distinct_type_count: int
    author_insight_count: int
    passed: bool
    issues: tuple[str, ...]


@dataclass(frozen=True)
class IncrementCoverageEvidenceReport:
    """Validation result for the audit evidence behind claimed increment types.

    Type names alone are not enough: a model must be able to point to the
    narration line where the increment appears, the preceding story anchor,
    and the evidence that supports its interpretation.  Keeping this check in
    the taxonomy prevents individual components from quietly accepting a
    four-type list that cannot be traced back to the delivered copy.
    """

    coverage_report: IncrementTypeCoverageReport
    valid_records: tuple[dict[str, object], ...]
    issues: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return self.coverage_report.passed and not self.issues


INCREMENT_TYPES: tuple[IncrementType, ...] = (
    IncrementType(
        "behind_the_scenes",
        "幕后花絮与拍摄轶事",
        "创作与作品背景",
        "verified_external",
        "这场戏为什么会这样被设计或完成？",
        "只能使用可靠幕后资料；解释必须服务当前戏，不能插成花絮卡。",
    ),
    IncrementType(
        "director_creative_intent",
        "导演意图与创作动机",
        "创作与作品背景",
        "verified_external",
        "主创为何选择这种叙事或表达？",
        "必须有主创采访、创作资料或可靠来源；不能把解说作者理解冒充导演原意。",
    ),
    IncrementType(
        "adaptation_or_real_event_comparison",
        "原著/真实事件对比",
        "创作与作品背景",
        "verified_external",
        "改编或真实原型如何帮助理解眼前情节？",
        "只讲与当前冲突直接相关的差异，不展开无关资料。",
    ),
    IncrementType(
        "production_craft_and_technology",
        "制作工艺与技术突破",
        "创作与作品背景",
        "verified_external",
        "制作手段怎样强化了眼前的体验？",
        "需要可靠来源，并回到它怎样影响当前画面或情绪。",
    ),
    IncrementType(
        "metaphor_and_symbolism",
        "隐喻与象征解读",
        "文本与表达",
        "on_screen",
        "反复出现的物件、动作或画面还在表达什么？",
        "必须有片内反复或对应关系，不得把单一偶然细节夸成确定隐喻。",
    ),
    IncrementType(
        "easter_eggs_and_intertext",
        "彩蛋与互文引用",
        "文本与表达",
        "verified_external",
        "这个细节为何让熟悉作品的观众多看一层？",
        "引用关系需要可靠依据，且只在当前细节出现后短促说明。",
    ),
    IncrementType(
        "narrative_structure_analysis",
        "叙事结构分析",
        "文本与表达",
        "on_screen",
        "信息为何在此刻揭露、误导或回收？",
        "只能分析观众当前已经获得的信息，不能借结构名义提前剧透。",
    ),
    IncrementType(
        "character_psychology_analysis",
        "角色心理分析",
        "人物理解",
        "on_screen",
        "人物此刻的心理压力、矛盾或防御从何而来？",
        "需由台词、动作、关系和后果支持，不能编造内心独白。",
    ),
    IncrementType(
        "historical_and_temporal_context",
        "历史背景与时代语境",
        "社会与文化",
        "verified_external",
        "当时的时代条件为何会让眼前选择更难或更特殊？",
        "背景只解释当前冲突，不能脱离故事展开百科介绍。",
    ),
    IncrementType(
        "prototypes_and_real_events",
        "原型人物与真实事件",
        "创作与作品背景",
        "verified_external",
        "现实原型怎样照亮当前人物或事件？",
        "原型关系必须有可靠资料；不得把相似性写成确定事实。",
    ),
    IncrementType(
        "culture_and_regional_context",
        "文化符号与地域特色",
        "社会与文化",
        "verified_external",
        "文化或地域语境怎样解释眼前的行为和关系？",
        "只保留当前戏需要的背景，不刻板化群体或地域。",
    ),
    IncrementType(
        "cross_cultural_or_remake_comparison",
        "跨文化比较与翻拍对比",
        "创作与作品背景",
        "verified_external",
        "另一版本的处理为何凸显了眼前版本的选择？",
        "比较必须来源可靠且直接服务当前差异。",
    ),
    IncrementType(
        "audiovisual_language_analysis",
        "视听语言分析",
        "影视表达",
        "on_screen",
        "镜头、构图、剪辑或节奏怎样让观众感到当前压力？",
        "只能分析可见/可听证据，讲完立即回到人物和事件。",
    ),
    IncrementType(
        "score_and_sound_design_analysis",
        "配乐与音效解析",
        "影视表达",
        "on_screen",
        "声音为什么在此刻改变了情绪和信息感受？",
        "必须对应当前声音或节奏变化，不能空说配乐高级。",
    ),
    IncrementType(
        "performance_detail_analysis",
        "表演细节解读",
        "影视表达",
        "on_screen",
        "表情、停顿、姿态或反应如何暴露了人物状态？",
        "只能依据可见表演和剧情后果，不能代替剧情复述。",
    ),
    IncrementType(
        "social_issue_and_real_mapping",
        "社会议题与现实映射",
        "社会与文化",
        "authorial_interpretation",
        "当前冲突映照了怎样的现实关系或机制？",
        "映射必须从本片具体冲突长出，不能喊口号或攻击现实群体。",
    ),
    IncrementType(
        "controversy_and_reappraisal",
        "争议与重新评价",
        "作品接受史",
        "verified_external",
        "观众争议为何能帮助重新理解当前段落？",
        "需要可信公开来源，不能杜撰口碑、热评或评分。",
    ),
    IncrementType(
        "influence_and_industry_significance",
        "影响力与行业意义",
        "作品接受史",
        "verified_external",
        "作品的影响如何让当前表达更值得注意？",
        "只使用可靠资料，不用绝对化或夸张的行业结论。",
    ),
    IncrementType(
        "character_inner_life",
        "角色内心",
        "人物理解",
        "on_screen",
        "人物未说出口的压力、愿望或犹豫怎样从行为中露出？",
        "只能作有锚点的解读，不能伪造未说出口的具体独白。",
    ),
    IncrementType(
        "role_responsibility",
        "工作职能/角色职责",
        "人物理解",
        "on_screen",
        "人物的职责、专业位置或责任为何会改变当前决定？",
        "职业和职责必须由片内或可靠资料明确支持，不能新增身份。",
    ),
    IncrementType(
        AUTHOR_PERSONAL_INSIGHT,
        "作者视角/作者个人感悟",
        "作者理解",
        "authorial_interpretation",
        "解说作者从这场戏真正理解到了什么？",
        "必须回指具体细节、冲突、选择或代价；不得套用万能感悟或冒充主创观点。",
    ),
    IncrementType(
        "dialogue_analysis",
        "台词分析",
        "人物理解",
        "on_screen",
        "这句真实台词背后推动了什么意图、权力或后果？",
        "只能跟在相关对白块结束后，不能改写、伪造或插入对白块内部。",
    ),
    IncrementType(
        "character_personality_analysis",
        "人物性格分析",
        "人物理解",
        "on_screen",
        "重复选择和反应揭示了人物怎样稳定的性格机制？",
        "要写行为证据和当前后果，不能只给人物贴性格标签。",
    ),
    IncrementType(
        "real_world_mapping_analysis",
        "现实映射分析",
        "作者理解",
        "authorial_interpretation",
        "当前的具体矛盾在现实中让人看见了什么？",
        "必须由当前冲突自然触发，并在一两句内回到故事，不写成脱节影评。",
    ),
)

INCREMENT_TYPE_BY_KEY = {item.key: item for item in INCREMENT_TYPES}

# These are the only visible markers that may appear in a delivered script.
# The audit still uses the stable English keys above; the marker text is for
# readers and must never be used as a second, competing taxonomy.
INCREMENT_MARKER_LABEL_BY_KEY = {
    "behind_the_scenes": "幕后花絮增量",
    "director_creative_intent": "导演意图增量",
    "adaptation_or_real_event_comparison": "原著对比增量",
    "production_craft_and_technology": "制作工艺增量",
    "metaphor_and_symbolism": "隐喻象征增量",
    "easter_eggs_and_intertext": "彩蛋互文增量",
    "narrative_structure_analysis": "叙事结构增量",
    "character_psychology_analysis": "人物心理增量",
    "historical_and_temporal_context": "历史语境增量",
    "prototypes_and_real_events": "原型事件增量",
    "culture_and_regional_context": "文化地域增量",
    "cross_cultural_or_remake_comparison": "翻拍对比增量",
    "audiovisual_language_analysis": "镜头语言增量",
    "score_and_sound_design_analysis": "配乐音效增量",
    "performance_detail_analysis": "表演细节增量",
    "social_issue_and_real_mapping": "社会现实增量",
    "controversy_and_reappraisal": "争议重评增量",
    "influence_and_industry_significance": "行业影响增量",
    "character_inner_life": "角色内心增量",
    "role_responsibility": "角色职责增量",
    "author_personal_insight": "作者感悟增量",
    "dialogue_analysis": "台词分析增量",
    "character_personality_analysis": "人物性格增量",
    "real_world_mapping_analysis": "现实映射增量",
}

INCREMENT_MARKER_LABEL_TO_KEY = {
    label: key for key, label in INCREMENT_MARKER_LABEL_BY_KEY.items()
}


def build_increment_marker_legend() -> str:
    """Return the visible marker forms allowed in generated copy."""

    return "；".join(
        f"[{INCREMENT_MARKER_LABEL_BY_KEY[item.key]}]（{item.label}）"
        for item in INCREMENT_TYPES
    )


def build_increment_type_key_legend() -> str:
    """Return the exact keys an audit model may emit, with readable labels."""

    return "；".join(f"{item.key}（{item.label}）" for item in INCREMENT_TYPES)


def _normalized_type_keys(type_keys: Iterable[object] | None) -> tuple[str, ...]:
    normalized: list[str] = []
    for item in type_keys or ():
        if isinstance(item, IncrementType):
            key = item.key
        elif isinstance(item, dict):
            key = item.get("key") or item.get("type") or item.get("increment_type") or ""
        else:
            key = item
        value = str(key or "").strip()
        if value:
            normalized.append(value)
    return tuple(normalized)


def validate_increment_type_coverage(
    type_keys: Iterable[object] | None,
    *,
    minimum_type_count: int = MINIMUM_INCREMENT_TYPE_COUNT,
    require_author_personal_insight: bool = True,
) -> IncrementTypeCoverageReport:
    """Validate the non-negotiable V2 coverage rules without judging prose."""

    requested = _normalized_type_keys(type_keys)
    recognized = tuple(key for key in requested if key in INCREMENT_TYPE_BY_KEY)
    unknown = tuple(key for key in requested if key not in INCREMENT_TYPE_BY_KEY)
    distinct = tuple(dict.fromkeys(recognized))
    author_count = sum(1 for key in recognized if key == AUTHOR_PERSONAL_INSIGHT)
    minimum = max(1, int(minimum_type_count or MINIMUM_INCREMENT_TYPE_COUNT))
    issues: list[str] = []

    if unknown:
        issues.append("存在未知增量类型：" + "、".join(dict.fromkeys(unknown)))
    if len(distinct) < minimum:
        issues.append(f"完整文案增量至少覆盖 {minimum} 种不同类型，当前仅 {len(distinct)} 种")
    if require_author_personal_insight and author_count < 1:
        issues.append("完整文案至少需要一处作者个人感悟增量")

    return IncrementTypeCoverageReport(
        requested_types=requested,
        recognized_types=recognized,
        unknown_types=unknown,
        distinct_type_count=len(distinct),
        author_insight_count=author_count,
        passed=not issues,
        issues=tuple(issues),
    )


def validate_increment_coverage_evidence(
    coverage: object,
    *,
    available_line_ids: Iterable[object] | None = None,
    minimum_type_count: int = MINIMUM_INCREMENT_TYPE_COUNT,
    require_author_personal_insight: bool = True,
) -> IncrementCoverageEvidenceReport:
    """Validate audit records before their types can satisfy the V2 minimum.

    ``available_line_ids`` is optional for callers that only have audit JSON.
    When supplied, it makes the evidence trace deterministic: every claimed
    line must refer to a normal narration line in the actual delivered copy.
    """

    if not isinstance(coverage, (list, tuple)):
        empty = validate_increment_type_coverage(
            (),
            minimum_type_count=minimum_type_count,
            require_author_personal_insight=require_author_personal_insight,
        )
        return IncrementCoverageEvidenceReport(
            coverage_report=empty,
            valid_records=(),
            issues=("独立语义审计未返回结构化增量类型覆盖",),
        )

    allowed_line_ids = {
        str(item or "").strip()
        for item in (available_line_ids or ())
        if str(item or "").strip()
    }
    issues: list[str] = []
    valid_records: list[dict[str, object]] = []
    all_type_keys: list[str] = []
    for index, item in enumerate(coverage, start=1):
        if not isinstance(item, dict):
            issues.append(f"第 {index} 条增量类型覆盖不是对象")
            continue
        key = str(item.get("type") or item.get("key") or item.get("increment_type") or "").strip()
        if key:
            all_type_keys.append(key)
        else:
            issues.append(f"第 {index} 条增量类型覆盖缺少 type")
            continue

        raw_line_ids = item.get("line_ids")
        if not isinstance(raw_line_ids, (list, tuple)):
            issues.append(f"增量类型 {key} 缺少 line_ids")
            continue
        line_ids = tuple(
            str(line_id or "").strip()
            for line_id in raw_line_ids
            if str(line_id or "").strip()
        )
        if not line_ids:
            issues.append(f"增量类型 {key} 没有可追溯的正文行号")
            continue
        if allowed_line_ids:
            unknown_line_ids = [line_id for line_id in line_ids if line_id not in allowed_line_ids]
            if unknown_line_ids:
                issues.append(
                    f"增量类型 {key} 引用了不存在的正文行号：" + "、".join(unknown_line_ids[:6])
                )
                continue

        anchor = str(item.get("anchor") or "").strip()
        evidence = str(item.get("evidence") or "").strip()
        if not anchor:
            issues.append(f"增量类型 {key} 缺少剧情锚点 anchor")
            continue
        if not evidence:
            issues.append(f"增量类型 {key} 缺少证据依据 evidence")
            continue
        valid_records.append(
            {
                "type": key,
                "line_ids": line_ids,
                "anchor": anchor,
                "evidence": evidence,
            }
        )

    # A malformed record must not count toward the four-type minimum.  Unknown
    # type keys are nevertheless preserved in the coverage report so the
    # caller gets a concrete reason instead of a silent count shortfall.
    coverage_report = validate_increment_type_coverage(
        [item["type"] for item in valid_records] or all_type_keys,
        minimum_type_count=minimum_type_count,
        require_author_personal_insight=require_author_personal_insight,
    )
    return IncrementCoverageEvidenceReport(
        coverage_report=coverage_report,
        valid_records=tuple(valid_records),
        issues=tuple(dict.fromkeys(issues)),
    )


__all__ = [
    "AUTHOR_PERSONAL_INSIGHT",
    "INCREMENT_TYPES",
    "INCREMENT_TYPE_BY_KEY",
    "INCREMENT_MARKER_LABEL_BY_KEY",
    "INCREMENT_MARKER_LABEL_TO_KEY",
    "MINIMUM_INCREMENT_TYPE_COUNT",
    "IncrementType",
    "IncrementTypeCoverageReport",
    "IncrementCoverageEvidenceReport",
    "build_increment_type_key_legend",
    "build_increment_marker_legend",
    "validate_increment_coverage_evidence",
    "validate_increment_type_coverage",
]
