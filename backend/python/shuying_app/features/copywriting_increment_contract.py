# -*- coding: utf-8 -*-
"""Shared semantic-increment wording for copywriting components."""

from __future__ import annotations

from shuying_app.features.copywriting_increment_taxonomy import (
    AUTHOR_PERSONAL_INSIGHT,
    INCREMENT_TYPES,
    MINIMUM_INCREMENT_TYPE_COUNT,
    build_increment_type_key_legend,
    build_increment_marker_legend,
)


def _ratio_text(target_ratio: str = "") -> str:
    value = str(target_ratio or "").strip()
    return value if value else "当前组件或用户要求的比例"


def build_increment_type_coverage_contract(*, require_minimum_types: bool = True) -> str:
    """Return the shared, invisible type-coverage rule for generated copy."""

    labels = "、".join(item.label for item in INCREMENT_TYPES)
    marker_legend = build_increment_marker_legend()
    coverage_rule = (
        f"全文增量至少覆盖 {MINIMUM_INCREMENT_TYPE_COUNT} 种不同主类型，且必须有至少一处“作者个人感悟”；"
        "同一类型换说法反复出现只能算一种，不能凑数。"
        if require_minimum_types
        else (
            "用户已明确指定增量比例，类型数量与作者个人感悟都必须服从这个总量；"
            "不设最低类型数，不得为了覆盖类型扩大增量。"
        )
    )
    return f"""【增量类型覆盖】
- 本次完整文案先在内部从以下开放类型库中选择与证据和剧情真正匹配的方向：{labels}。
- {coverage_rule}
- 生成前必须先做一次“类型排布”：从可用证据中挑出至少四个不同主类型，给每个类型绑定一个不同的剧情锚点、观众问题和回接点；作者个人感悟必须绑定已经累积的具体事件或代价。排布只在内部完成，不把计划、类型清单或审计字段写进正文。
- 正文推进时按剧情需要切换类型：连续两个增量块不得在没有新证据的情况下重复同一主类型；如果当前场景只支持人物理解，就先写普通剧情承接，等出现镜头、台词、声音、关系变化或外部资料锚点后再使用相应类型。禁止为了凑四类凭空补背景。
- “至少四类”必须体现在实际正文的不同解释块中，不能只在审计 JSON 里填四个 type；审计记录的 line_ids 必须能在正文中找到对应的有效解释。
- 类型覆盖是最低质量线，不是平均配额、固定处数、固定间隔、固定句长或每场戏必加一条。选择哪四类、何时切换，应由当前剧情、观众问题和证据决定。
- 每类先绑定已经出现的剧情锚点和可核验证据，再解释观众此刻需要理解的一层，随即回到下一项剧情事实；类型名称只允许作为该块开头的标准可见标签，不能在普通旁白中另行输出。
- 成稿中需要标注增量时，只能使用以下标准开头标签：{marker_legend}；标签后必须写完整理解块，并以 [增量结束] 收束。普通 F 类剧情事实、动作、过程、场景、承接和直接后果必须留在标签之外，不能整段套入增量标签。
- 幕后、主创意图、原著/原型、历史、行业、争议等片外事实必须有可靠资料；作者个人感悟是对当前作品的作者理解，必须回指具体细节、冲突、选择或代价，不得冒充主创事实或套用万能鸡汤。"""


def build_increment_trigger_contract(
    component_label: str = "文案组件",
    *,
    target_ratio: str = "",
    evidence_label: str = "当前事实证据",
    require_minimum_types: bool = True,
) -> str:
    ratio = _ratio_text(target_ratio)
    return f"""【{component_label}开放增量合同】
- {build_increment_type_coverage_contract(require_minimum_types=require_minimum_types)}
- 写作前先从{evidence_label}里找理解缺口：人物为什么会做出反常选择，风险怎样升级，谁误判了局面，关系或权力位置是否换位，表面行为和真实目的是否不一致，前文失败、创伤、伏笔或物件是否在后文被回收，结局是否重新定义前面的动作。
- 推理动作保持开放：可以使用跨稿对照、矛盾校正、反事实、语义反转、视角切换、责任归因、前后呼应或开放式新推理，但必须先有当前剧情证据触发，不能拿类型名反推内容。
- 每条有效增量必须同时具备“三件套”：剧情锚点、推理动作、观看收益。剧情锚点是具体人物、场景、动作、对白、物件、命令、关系变化或直接后果；推理动作是解释原因、潜台词、风险、代价、误判、对照或因果链；观看收益是让观众真正多理解一层，而不是听到一句漂亮废话。
- 可以局部解开一个细节，也可以跨场串联多个已发生场景形成证据链，或随着故事推进逐步建立贯穿性判断；证据跨度决定增量形态，不设置类型配额，也不要求每个剧情节点都加一条。
- 增量必须长在当前已经讲到的剧情锚点之后：可以解释刚出现的动作、对白、物件、误判和风险，但不能把后文才揭开的真相、结局归因或最终反转提前搬到前文。
- 剧情与对白的顺承不能倒置：除非原稿/原片本来就是对白冷开场或用户明确要求对白开头，否则必须先交代同一剧情节点的场面、动作、过程或风险变化，再放同场对白、对白后的反应和结果解释；禁止把后一段对白、结果或潜台词提前到对应剧情出现之前。
- 增量只能改变解释和观看角度，不能改变人物、地点、原片/原稿呈现顺序、因果、存亡、伤势、持有物、关系状态、反转和范围内结果；不能提前使用后文才揭开的真相，也不能用模型记忆补资料没有支持的剧情。
- 连续对白块内部不插分析；对白块结束后可以直接解释潜台词、人物反应、关系变化或下一步风险，但只保留能改变观众理解的一层，解释成立后立刻回到下一项剧情事实。
- 镜头、配乐、环境音和光线变化（如灯亮、灯灭）只能在它们已经出现在当前场面时作为视听证据：必须说清它怎样改变人物处境、信息判断、风险或情绪，随后立刻接回人物动作或事件后果；孤立点评画面、为了凑增量反复写光影氛围、或把后续场面的镜头细节提前拿来解释，均不合格。
- 换一部作品也成立的万能人性金句、空泛影评、背景科普、现实启发、重复心理解释、同义复述、固定转场和固定结尾都不能计入有效增量；没有可靠来源的外部事实、评分、热评、票房、幕后信息和个人经历不写。
- {ratio} 是全文真实语义构成，不是净增字数、标签占比、类型数量或段落数量；增量必须进入正文总字数预算，偏低时补解释缺口，偏高时压缩重复解释和软评论，不能牺牲剧情闭环来调比例。"""


def build_increment_counting_contract(
    *,
    target_ratio: str = "",
    allow_labels: bool = False,
) -> str:
    ratio = _ratio_text(target_ratio)
    label_rule = (
        "用户要求保留增量标签时，只能在完整理解块前使用标准类型标签（如 [人物心理增量]、[镜头语言增量]），并以 [增量结束] 收束；标签数量只用于后期定位，不能替代真实语义深度或统计字段。普通 F 类剧情承接必须留在标签外；"
        if allow_labels
        else "成稿里不要输出增量标签、增量类型、加粗符号或任何后台审阅标签；"
    )
    return (
        f"增量统计按语义，不按标签：{ratio} 只统计剧情复述之外、同时具备剧情锚点、推理动作和观看收益的有效理解。"
        "角色动作、事件顺序、对白、对白含义复述、同义改写、必要承接、固定结尾和单纯转场不算增量。"
        "原因解释、潜台词、关系变化、风险升级、选择代价、误判纠正、前后呼应或跨场证据链只有能指回当前剧情证据时才算。"
        f"完整文案的有效增量还必须覆盖至少 {MINIMUM_INCREMENT_TYPE_COUNT} 种不同主类型，并有一处作者个人感悟；"
        "同一类型不得重复计数，类型名不进入成稿。"
        f"{label_rule}"
        "不能把“这不是……而是……”“真正……”“到这一步……”拆成多条短词行来伪装节奏；一个判断必须压成同一条完整口播行，带具体人物、动作/对白和直接后果。"
    )


def build_increment_audit_contract(
    component_label: str = "文案组件",
    *,
    target_ratio: str = "",
) -> str:
    ratio = _ratio_text(target_ratio)
    return f"""【{component_label}增量审计口径】
- increment_ratio 只统计全文中同时具备剧情锚点、推理动作和观看收益的有效理解，{ratio} 不是模型自报比例、净增字数、标签数量或类型覆盖率。
- 审计时还要返回每个有效主类型对应的行号、剧情锚点和证据依据；完整文案至少有 {MINIMUM_INCREMENT_TYPE_COUNT} 种不同主类型，且 {AUTHOR_PERSONAL_INSIGHT} 至少出现一次。重复类型、无证片外事实、脱离剧情的知识卡和万能作者感悟都不能通过。
- `increment_type_coverage[].type` 只能从以下标准 key 原样选择，不能临时自造英文分类、中文同义标签或复合名称：{build_increment_type_key_legend()}。
- deep_increment_ratio / hard_increment_ratio 只统计真正解释动机、因果、潜台词、关系变化、风险升级、误判纠正、前后呼应或选择代价的内容；剧情复述、对白、同义改写、固定转场、固定结尾和空泛影评不计入。
- increment_depth_score 看每条判断是否能回答一个真实理解缺口；只写“他很聪明、她很坚强、真正的危险是人心”但没有同句剧情锚点和直接后果的，必须判低。
- increment_distribution_score 看增量是否长在关键转折、风险升级、关系换位和结果回收处；只堆在开头、结尾或每段平均撒一句都不合格。
- anchor_coverage_ratio 看本次所选故事范围中的关键事件簇，有多少得到了贴剧情的因果解释或观看角度；不是每个低信息动作都要解释。
- generic_commentary_ratio 统计换一部作品仍成立的万能句、无证冷知识、背景科普、现实启发和重复升华；这些不能拿来凑增量。
- weak_spots 必须点名具体行或具体剧情缺口，例如“某角色为什么选择留下未解释”“路线误判没有写出风险后果”“最后反杀没有回收前文失败”；不要只写“增量不足、深度不够”。"""


def build_increment_repair_contract(
    component_label: str = "文案组件",
    *,
    target_ratio: str = "",
    direction: str = "increase",
) -> str:
    ratio = _ratio_text(target_ratio)
    if str(direction or "").strip().lower() == "reduce":
        first = "本轮不是机械删“增量类型”，而是压缩无证、重复、空泛、抢戏和收益不足的解释。"
    else:
        first = "本轮不是泛泛“补增量”，而是在具体剧情节点补解释缺口。"
    return f"""【{component_label}增量修复合同】
- {first}
- 目标是让全文真实语义增量回到 {ratio}；修复时按“剧情锚点—推理动作—观看收益”三件套处理，不按类型、处数、句数、段长或段落配额施工。
- 修复后的全文仍必须真实覆盖至少 {MINIMUM_INCREMENT_TYPE_COUNT} 种不同主类型，并保留一处基于具体剧情细节、选择或代价的作者个人感悟；这是一条交付门槛，不是要求按类型平均增句。缺失的类型只能补在已有剧情锚点后，解释完立即接回下一项剧情事实。
- 优先处理关键缺口：人物为什么做出这个选择，风险怎样改变，谁误判了局面，关系是否换位，表面行为和真实目的是否不一致，前文失败/创伤/伏笔/物件是否在后文被回收，结果怎样重新定义前文。
- 只能围绕已出现且可核验的事实修复；不新增无证人物、地点、数字、对白、结局、幕后信息或片外事件，不提前泄露后文真相。
- 修复后必须和前后剧情顺畅连读，不能把判断硬插成知识卡、影评段、总结段或连续短词行；不能移动原片/原稿锚点顺序来凑增量或降相似度；也不能把对应剧情节点的对白、结果或潜台词挪到场面、动作和过程之前；对白块内部仍不插分析。"""


__all__ = [
    "build_increment_type_coverage_contract",
    "build_increment_audit_contract",
    "build_increment_counting_contract",
    "build_increment_repair_contract",
    "build_increment_trigger_contract",
]
