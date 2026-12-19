# -*- coding: utf-8 -*-
"""Independent creative reasoning contracts for the two-in-one writer."""

from __future__ import annotations

from shuying_app.features.copywriting_increment_contract import build_increment_trigger_contract
from shuying_app.features.script_workspace.retention_rhythm import (
    build_retention_rhythm_contract,
    retention_metric_thresholds,
)


def build_merge_narrative_scope_contract() -> str:
    return """【二合一组件叙事范围合同】
- A 稿负责给出事实主轴、原有观看入口和候选故事范围，但不等于必须照着 A 稿段落走，也不等于默认讲完整部电影主线。先结合用户要求、A/B 两稿和时间线，判断本次真正要完成的是整片主线、某段主线、某条支线、人物线、关系线、主线加支线、单一事件专题、顺时间直讲，还是创作者划定的分集；这些只是开放可能，不是分类模板。
- 用户明确指定范围时严格服从。用户未指定时，优先保留 A 稿已经建立且证据能够支撑的聚焦；只有 A 稿确实覆盖整片、核心冲突也需要整片才能成立时，才选择整片主线。B 稿只能帮助核实、补足或重新理解这个范围，不能擅自把故事扩到另一条无关主线。
- 大多数电影解说无论讲主线、支线、人物线还是组合线，都必须完成所选范围内的故事闭环。整片主线要落到主要冲突结果；支线要交代起因、发展和支线结果；人物线要落到欲望、选择、代价和人物去向；关系线要写清关系怎样建立、改变并落到什么状态；专题直讲要完成问题、证据和结论。范围不同，完整性的形态也不同，不能套同一个结尾。
- 单讲支线不必补齐无关主线，但凡主线事件改变了支线走向就必须保留交叉点；主线加支线要讲清彼此怎样推动，并交代各自落点及交汇影响。顺时间直讲只是组织顺序，不等于从第一幕机械讲到片尾，也不能把范围内的关键结果截掉。
- A/B 稿合并时必须保留原片/原稿给观众的顺承关系：同一剧情节点里先讲场面、动作、过程和直接风险，再接同场对白、对白后的反应或结果解释；除独立冷开场外，不得为了爆款入口、增量、去重或降相似度，把下一段对白、结果或潜台词提前到对应剧情出现之前。
- 只有用户明确要求分集、片段截止、上中下集、开放式收束，或原始证据本身尚未给出后续时，才允许停在指定边界；即使如此，也要收住当前单元已经发生的直接后果和未解问题，不能半句断在动作中间，更不能用模型记忆补片外剧情。"""


def build_merge_open_increment_reasoning_contract() -> str:
    base = build_increment_trigger_contract(
        "二合一组件",
        target_ratio="独家前/精选 35%-40%；独家后/爆款 25%-30%；或用户本轮指定比例",
        evidence_label="A/B 两稿、字幕时间线和当前事实证据",
    )
    return f"""{base}
【二合一跨稿增量边界】
- 二合一的增量不是“从 B 稿搬进多少内容”，而是两稿和时间线交叉后给观众增加了什么新理解。写作前先在内部区分：两稿共同确认的事实、只有一稿出现且可被证据支持的互补信息、两稿冲突且需要校正的说法、能够改变观看角度的细节，以及只是换说法却没有观看收益的重复内容。
- B 稿与 A 稿一致时，用它提高事实置信度，不必重复写两遍；B 稿补到关键缺口时，吸收事实或角度后重新组织表达；两稿冲突时服从字幕时间线、完整上下文和更强证据，不能平均折中；B 稿只有漂亮说法却没有新增理解时，不算增量，也不应搬运。
- 有效跨稿判断必须把 A/B 稿或剧情简介能够核验的人物、动作、对白、命令或直接后果写进同一条完整口播行；换一部作品仍成立的句子必须删除或事实化，不能拿来凑精选 35%-40% 或爆款 25%-30%。每个增量块必须用标准类型标签（如 [人物心理增量]、[镜头语言增量]）开始，并以 [增量结束] 收束；F 类普通剧情承接留在标签外。块内必须形成三步证据链：首句点明当前剧情中的具体人物、动作、对白、命令或可见证据；中段解释由此推出的一层原因、误判、风险、关系变化或选择代价；末句回到当前场面的直接后果、下一拍压力或具体观看收益。缺一步就不能算有效增量，必须在本次首稿内重写。
- 禁止以“这类戏”“这种安排”“观众容易”“最狠的地方”“真正的关键”“到这一步”等无事实锚点的泛化句起块，也禁止用删掉片名后对任何作品都成立的感慨凑比例。
- 连续对白块内部保护原片交锋，不插旁白和分析；对白块结束后可以直接解释人物反应、潜台词、关系变化或下一步风险，但不机械隔开固定行数。"""


def build_merge_story_alignment_contract() -> str:
    """Keep A/B selection tied to the episode story map, not source positions."""

    return """【二合一剧情资料驱动取材合同】
- 开始写作前，先使用软件已扫描到的本集剧情资料，静默列出剧情节点及其先后顺序；剧情资料是主辅稿取材和排布的导航图，不是可以直接照抄进正文的素材。
- 默认以 A 稿约 70%、B 稿约 30% 组织成稿。这个比例统计的是最终成稿实际采用的剧情素材，不是把两篇稿按字数硬切，更不是平均拼接。
- 每个剧情节点先检查 A 稿是否覆盖。A 稿覆盖清楚时优先取 A 稿；A 稿没有该节点、遗漏直接后果或无法让前后因果接上时，必须从 B 稿中寻找同一剧情节点补齐，不能跳过该剧情。
- B 稿只能取与当前剧情节点匹配的内容，可分散从多个匹配节点取材；禁止为了凑 30% 随机截取、跨场搬运、把后续结果提前、或把 B 稿整篇混入。
- 剧情完整和时间顺序高于 70/30 比例。A 稿存在明确剧情缺口时，允许 B 稿超过 30% 补齐该缺口；没有缺口时不得借此扩大 B 稿占比。
- 主辅素材按剧情资料顺序整合完成后，必须对整篇进行一次原创重写：保留已核验的人物、事件、因果和对白位置，但重做叙述视角、句式、转场和口播节奏，不能停在抽取或拼接稿。"""


def build_merge_legacy_priority_contract() -> str:
    return """【二合一组件规则优先级】
当前用户要求、当前 A/B 稿事实、字幕时间线和本组件叙事范围/开放增量合同优先。旧版 Skill、历史学习稿、风格记忆和旧二合一提示词中的固定五幕、固定主控角度、固定参考点数量、固定增量类型/处数/间隔/句数/段长、固定前后段施工比例及统一结尾模板全部降为低权重参考；与当前证据或本合同冲突时直接忽略。
既有主稿占比、辅稿占比、前段保留度、尾段重写度和增量比例字段继续供原有质检、警告、兼容统计与导出链路使用，不得反推成固定场景数、增量种类、参考点数量或段落模板。用户字数、对白保护、相似度、事实安全、平台安全、现有质检和输出格式仍按原组件合同执行。"""


def build_merge_retention_contract(
    *,
    selected_stage: bool = False,
    detached_opening: bool = False,
) -> str:
    """Return the shared retention contract with merge-stage thresholds."""

    thresholds = retention_metric_thresholds(
        "merge",
        selected_stage=selected_stage,
    )
    target_lines: list[str] = []
    for key, (minimum, maximum, label) in thresholds.items():
        if minimum is not None:
            target_lines.append(f"- {key}（{label}）目标不低于 {minimum:.0f}。")
        elif maximum is not None:
            target_lines.append(f"- {key}（{label}）目标不高于 {maximum:.0f}%。")
    stage_label = "独家前/精选" if selected_stage else "独家后/爆款"
    merge_rules = """【二合一跨稿去重与节奏重排】
- A、B 两稿重复证明同一种人物心理、处境或关系状态时，只保留证据更强、后果更清楚的一组，不得把两稿各讲一遍。
- 两稿各自提供不同且可核验的反转证据时，服从真实时间线保留事实，但必须重新安排详略；B 稿的价值是补具体剧情缺口，让判断同时具备剧情锚点、推理动作和观看收益，不是复述 A 稿。
- 写作前在内部比较两稿中的强入口；没有独立开头组件时，正文前两句使用最强真实矛盾。存在独立开头组件时，正文提供强冲突证据但不偷写第二个导语。
- 关键身份暴露、关系换位、不可逆选择和最终反制必须形成“预期—揭晓—局势余震”，普通经过要压缩，不能让所有剧情节点使用同一种叙述密度。"""
    return "\n\n".join(
        (
            build_retention_rhythm_contract(
                "merge",
                detached_opening=detached_opening,
            ),
            merge_rules,
            f"【{stage_label}留存指标目标】\n" + "\n".join(target_lines),
        )
    )


def build_merge_creative_contract(
    *,
    selected_stage: bool = False,
    detached_opening: bool = False,
) -> str:
    """Return merge-owned reasoning text; no other component imports its wording."""

    return "\n\n".join(
        (
            build_merge_narrative_scope_contract(),
            build_merge_story_alignment_contract(),
            build_merge_open_increment_reasoning_contract(),
            build_merge_retention_contract(
                selected_stage=selected_stage,
                detached_opening=detached_opening,
            ),
            build_merge_legacy_priority_contract(),
        )
    )


__all__ = [
    "build_merge_creative_contract",
    "build_merge_legacy_priority_contract",
    "build_merge_narrative_scope_contract",
    "build_merge_open_increment_reasoning_contract",
    "build_merge_story_alignment_contract",
    "build_merge_retention_contract",
]
