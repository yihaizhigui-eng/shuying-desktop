# -*- coding: utf-8 -*-
"""Compile one authoritative task contract for all writing agents."""

from __future__ import annotations

from typing import Any

from shuying_app.features.copywriting_increment_contract import build_increment_counting_contract

from .contracts import AgentComponent, AgentRequirements
from .creative_contract_registry import get_component_creative_contract_registration
from .requirements import format_agent_requirements


_COMPONENT_LABELS = {
    AgentComponent.VIDEO_COPYWRITING: "视频识别文案 Agent",
    AgentComponent.SELECTED: "精选作品 Agent",
    AgentComponent.MERGE: "二合一主控 Agent",
    AgentComponent.WASH: "爆款洗稿 Agent",
}


def requirements_from_context(context: dict[str, Any] | None) -> AgentRequirements:
    source = context if isinstance(context, dict) else {}
    raw = source.get("agent_requirements")
    if isinstance(raw, AgentRequirements):
        return raw
    if isinstance(raw, dict):
        try:
            return AgentRequirements.model_validate(raw)
        except Exception:
            pass
    return AgentRequirements()


def _ratio_line(label: str, low: float | None, high: float | None) -> str:
    if low is None and high is None:
        return ""
    low_value = low if low is not None else high
    high_value = high if high is not None else low
    if low_value == high_value:
        return f"- {label}：{float(low_value):g}%（模型按语义自检并在首稿正文内达成）"
    return f"- {label}：{float(low_value):g}%-{float(high_value):g}%（模型按语义自检并在首稿正文内达成）"


def _increment_ratio_line(low: float | None, high: float | None) -> str:
    """Describe increment as one full-delivery semantic target.

    Unlike source-dialogue ratios, semantic increment cannot be allocated to
    the body, a dedicated narrative block, or any other local writing region.
    """

    if low is None and high is None:
        return ""
    low_value = low if low is not None else high
    high_value = high if high is not None else low
    ratio = (
        f"{float(low_value):g}%"
        if low_value == high_value
        else f"{float(low_value):g}%-{float(high_value):g}%"
    )
    return (
        f"- 全文总语义增量占比：{ratio}（模型按语义自检，在最终完整交付全文中达成；"
        "不按正文、对应写作区或其他区域分配比例）"
    )


def _merge_delivery_requirements_summary(requirements: AgentRequirements) -> str:
    """Keep delivery controls visible without promoting legacy merge ratios."""

    parts: list[str] = []
    if requirements.word_exact is not None:
        parts.append(f"字数 {requirements.word_exact} 字")
    elif requirements.word_min is not None or requirements.word_max is not None:
        parts.append(f"字数 {requirements.word_min or 0}-{requirements.word_max or '不限'} 字")
    if requirements.increment_ratio_min is not None:
        if requirements.increment_ratio_min == requirements.increment_ratio_max:
            parts.append(f"全文语义增量质检 {requirements.increment_ratio_min:g}%")
        else:
            parts.append(
                f"全文语义增量质检 {requirements.increment_ratio_min:g}%-{requirements.increment_ratio_max:g}%"
            )
    if requirements.similarity_limit is not None:
        parts.append(f"相似度不超过 {requirements.similarity_limit:g}%")
    if requirements.output_format:
        parts.append(f"输出 {requirements.output_format}")
    if requirements.supplement_ending:
        parts.append("保留二合一现有结尾验收")
    return "、".join(parts) or "沿用当前字数、相似度、对白保护、安全、质检和输出设置"


def build_agent_task_contract_block(
    context: dict[str, Any] | None,
    component: AgentComponent | str,
    *,
    user_instruction: str = "",
) -> str:
    component_enum = component if isinstance(component, AgentComponent) else AgentComponent(str(component))
    creative_registration = get_component_creative_contract_registration(component_enum)
    requirements = requirements_from_context(context)
    requirements_summary = (
        _merge_delivery_requirements_summary(requirements)
        if component_enum == AgentComponent.MERGE
        else format_agent_requirements(requirements)
    )
    lines = [
        "【总 Agent 本轮权威任务单】",
        f"- 执行组件：{_COMPONENT_LABELS.get(component_enum, component_enum.value)}",
        f"- 硬性要求摘要：{requirements_summary}",
    ]
    if requirements.word_exact is not None:
        lines.append(
            f"- 有效正文字数参考：{requirements.word_exact} 字仅用于模型组织篇幅和交付后统计；"
            "偏离不触发补写、压缩、重试、报错或阻止交付。"
        )
    elif requirements.word_min is not None or requirements.word_max is not None:
        lines.append(
            f"- 有效正文字数参考：{requirements.word_min or 0}-{requirements.word_max or '不限'} 字仅用于篇幅提示和交付后统计；"
            "偏离只记录实际结果，不触发补写、压缩、重试、报错或阻止交付。"
        )
    if component_enum == AgentComponent.VIDEO_COPYWRITING:
        lines.append("- 原片对白计数口径：正文总字数按所有可见非空白字符统计，行首 [角色名]/【角色名】 标签也计入用户目标；对白占比只按标签后的真实台词正文统计。")
    if component_enum == AgentComponent.MERGE:
        from shuying_app.features.merge.writing_contract import build_merge_creative_contract

        lines.extend(
            [
                f"- 独立创作合同归属：{creative_registration.creative_contract_owner}；只共用事实、质检和导出基础设施，不借用洗稿、精选或视频识别组件的创作正文。",
                "- 二合一主控：A 稿确定事实主轴和候选叙事范围，B 稿按本次策略承担交叉核实、互补信息、矛盾校正或观看角度价值；不得平均混合。",
                "- 既有主稿/辅稿/前段/尾段比例继续用于原质检与兼容统计，不得换算成固定场景、参考点、增量类型、句数、间隔或段长。",
                build_merge_creative_contract(),
                "- 交付必须是原创重组后的中文口播正文，不输出标题、Markdown、规则解释或创作过程。",
            ]
        )
    context_source = context if isinstance(context, dict) else {}
    original_line = _ratio_line("原片/真实对白占比", requirements.original_ratio_min, requirements.original_ratio_max)
    increment_line = _increment_ratio_line(requirements.increment_ratio_min, requirements.increment_ratio_max)
    if original_line:
        lines.append(original_line)
    if increment_line:
        lines.append(increment_line)
        allow_increment_labels = bool(
            context_source.get("increment_labels_required")
            or context_source.get("video_copywriting_increment_labels_required")
            or (
                isinstance(context_source.get("profile"), dict)
                and context_source["profile"].get("increment_labels_required")
            )
            or (
                isinstance(context_source.get("prompt_profile"), dict)
                and context_source["prompt_profile"].get("increment_labels_required")
            )
        )
        low_value = (
            requirements.increment_ratio_min
            if requirements.increment_ratio_min is not None
            else requirements.increment_ratio_max
        )
        high_value = (
            requirements.increment_ratio_max
            if requirements.increment_ratio_max is not None
            else requirements.increment_ratio_min
        )
        ratio_text = (
            f"{float(low_value):g}%"
            if low_value == high_value
            else f"{float(low_value):g}%-{float(high_value):g}%"
        )
        lines.append(
            "- "
            + build_increment_counting_contract(
                target_ratio=ratio_text,
                allow_labels=allow_increment_labels,
            )
        )
    shared_context = context_source.get("agent_shared_context") if isinstance(context_source.get("agent_shared_context"), dict) else {}
    public_learning = shared_context.get("public_learning") if isinstance(shared_context, dict) else {}
    if isinstance(public_learning, dict):
        public_learning_instruction = str(public_learning.get("instruction") or "").strip()
        if public_learning_instruction:
            lines.append(public_learning_instruction)
    if requirements.similarity_limit is not None:
        lines.append(f"- 相似度：不得超过 {requirements.similarity_limit:g}%，优先改普通解说，不改真实原片对白。")
    if requirements.supplement_opening is not None:
        if requirements.supplement_opening:
            opening_label = "电影补开头" if requirements.opening_type == "movie" else "电视剧补开头"
            lines.append(f"- {opening_label}：允许补写，并按当前{opening_label}风格执行。")
            if requirements.opening_type == "movie":
                lines.append(
                    "- 电影开头范围：面向一口气讲完整部电影，参考样本和当前剧情自由选择陈述、动作、对白后果、冲突、关系、反差、"
                    "物件、规则、结果铺垫、情绪或可选疑问作为入口，没有必选形式；不得泄露最终结局，怎样进入正文由当前内容自然决定。"
                )
            else:
                lines.append(
                    "- 电视剧开头范围：完整正文生成后再单独反推开头；参考可信样本和当前剧情，自由选择陈述、动作、对白后果、冲突、关系、"
                    "反差、物件、规则、结果铺垫、情绪、疑问或其他真实成立的方式作为入口，入口形式不固定。整段按实际缺口自然补足零前情观众听懂所需的最低人物关系、"
                    "处境、背景或现场因果；疑问句可以使用，也可以完全不用，不设问号、疑问词或未决问题门禁，具体入口由七篇真人参考和完整正文决定。"
                    "不得借用后续剧集、下一集事件或全剧结局，不得照搬正文首句，"
                    "也不得把完整剧情压缩成摘要；禁止‘这一集真正讲的是’‘回头看这一集’等 AI 报题口吻。"
                )
        else:
            lines.append("- 电影/电视剧补开头：禁止新增、抽取、前置或风格化，只从原稿/影片原起点继续。")
    if requirements.opening_style:
        opening_label = "电影开头" if requirements.opening_type == "movie" else "电视剧开头"
        lines.append(f"- {opening_label}风格：{requirements.opening_style}。")
    if requirements.ending_type:
        ending_label = "电视剧专用结尾" if requirements.ending_type == "tv" else "电影专用结尾"
        lines.append(
            f"- 结尾字数参考：{ending_label}目标约 {requirements.ending_word_target or '按组件规定'} 字，"
            f"参考范围 {requirements.ending_word_min or 0}-{requirements.ending_word_max or '不限'} 字；"
            "只统计结尾区域，偏离不拒绝、不截断、不重写、不补写、不重试，也不阻止正文完成或导出。"
        )
        if requirements.ending_type == "tv":
            lines.append(
                "- 电视剧结尾内容合同：必须完整阅读已生成全文，直接接住最后的具体人物动作或决定，写清人物边界；"
                "再从当前人物的核心矛盾与已确认代价中给出作者判断并自然升华。确有未完成行动时，最后才留正文已经指向的具体钩子；"
                "禁止元叙事报题、万能气氛句和正文没有的环境画面。"
            )
            if component == AgentComponent.SELECTED:
                lines.append(
                    "- 精选模式下本轮仍只生成正文主体；正文完成后，软件再把完整正文交给独立电视剧结尾子任务，"
                    "结尾子任务只单次生成，验收失败直接停止，不重试、不修复、不兜底。正文阶段不得提前写结尾或代替结尾收束。"
                )
            else:
                lines.append("- 正文阶段不要提前添加电影式固定结尾；正文完成后由电视剧结尾子任务独立生成并验收。")
        else:
            lines.append(
                "- 结尾内容合同：必须完整阅读已生成全文，在内部提炼开局处境、核心矛盾、关键选择和最后代价；"
                "新增结尾先总结全文主线，再做情感升华，并自然承接正文最后一句，不得只续写最后一段、只评价局部剧情或另起一段空泛影评。"
            )
    elif requirements.supplement_ending is not None:
        lines.append("- 结尾：允许按用户结构补写。" if requirements.supplement_ending else "- 结尾：禁止新增固定收尾、评分、祝福或互动，只保留原有结尾功能。")
    if requirements.output_format:
        lines.append(f"- 输出格式：{requirements.output_format}。真实对白必须是一行完整台词，不能拆断，不能写成冒号格式。")
    if user_instruction.strip():
        lines.append(
            "- 用户本次原始指令只落实不冲突的风格、口吻、剧情偏好；"
            "凡是用户原话里的字数、行数、相似度阈值、增量比例、对白格式或输出格式与本任务单冲突，"
            "一律以本任务单和当前软件组件设置为准。"
        )
    delivery_principle = (
        "- 交付原则：首稿必须在模型内部一次性完成规划、自检和修正；首稿即最终正文。"
        "成稿后软件只记录质检提醒和只读语义评估结果；为此另发起一次独立只读统计审计，"
        "由独立只读评估模型判断增量、相似度、对白及其他质量指标；"
        "审计只返回指标，不能补写、局部重写或替换正文，审计缺失或失败也必须原样保留首稿。"
        "软件不本地估算语义增量或其他语义指标、不创作正文；锁定原片对白仍由各组件既有结构化装配原样保留。"
    )
    lines.extend(
        [
            "- 通用优先级：当前事实证据、用户本次合法要求和当前组件独立创作合同优先；用户字数、对白保护、平台安全、现有质检和输出格式继续按当前组件执行。旧 Skill、历史学习稿、风格记忆和旧提示词只作低权重参考，不能改人物、剧情顺序、对白原句、所选叙事范围和范围内结果。",
            "- 首稿要求：先在模型内部完成完整故事规划、硬指标核对和去 AI 味处理，再连续输出可直接交付的正文；不要把任务单、预算、自检、统计或质检过程写给用户。",
            delivery_principle,
        ]
    )
    return "\n".join(lines)


def build_agent_quality_protocol_block() -> str:
    return """【统一首稿自检协议（只在模型内部执行）】
逐项核对：问题类型、严重程度、具体位置、目标值、当前值、修复方式。
发现问题时先在当前回答内部修正，再输出最终正文；不要输出质检表。
模型负责在写作时自检语义增量与原片/对白占比；最终回答只遵守当前组件的输出合同。正文写作任务不得自行追加统计块，独立只读审计任务只返回它指定的 JSON。
软件本地不用关键词、增量标签数量或角色行数冒充语义增量；有效增量必须同时具备剧情锚点、推理动作和观看收益。模型必须在一次首稿内自行完成检查和修正。
所有文案组件都在首稿完成后另发起一次独立只读统计审计，由独立只读评估模型判断增量、相似度、对白及其他质量指标；审计不得修补或重写正文，缺字段或失败也不得阻止首稿交付。"""
