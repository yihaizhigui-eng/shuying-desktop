# -*- coding: utf-8 -*-
"""Selected-script prompt builders."""

from __future__ import annotations

import re

from shuying_app.features.copywriting_increment_contract import (
    build_increment_counting_contract,
    build_increment_trigger_contract,
)
from shuying_app.features.script_workspace.movie_ending import build_movie_ending_structure_instruction
from shuying_app.features.script_workspace.length_target import get_context_length_range
from shuying_app.features.script_workspace.retention_rhythm import build_retention_rhythm_contract
from shuying_app.features.selected.dialogue_blocks import extract_protected_dialogue_lines
from shuying_app.features.video_copywriting.source_identity import (
    ensure_video_copywriting_source_identity,
    format_video_copywriting_source_identity_prompt_block,
)

_deps = {}


def configure_selected_logic_prompts_dependencies(**deps):
    _deps.update(deps)
    globals().update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"selected logic dependency not configured: {name}")
    return value


class SelectedLogicPromptsMixin:
    def get_selected_increment_target_contract_text(self, context=None):
        context = context if isinstance(context, dict) else {}
        return str(
            context.get("selected_increment_target_text")
            or getattr(self, "selected_increment_target_contract", "")
            or "35%-40%"
        ).strip()

    def get_selected_pre_contract_ending_steps_text(self, presenter_name="述影"):
        return build_movie_ending_structure_instruction("selected", presenter_name or "述影")

    def get_selected_increment_strategy_text(self, context):
        increment_target = self.get_selected_increment_target_contract_text(context)
        if str((context or {}).get("selected_evidence_mode") or "") == "source_locked":
            return f"""本轮处于原稿事实锁定模式。用户原稿只提供本次剧情事实、人物关系、真实时序、关键反转与结果和锁定对白；除此之外，原稿其余写法和判断全部不可继承。只能从原稿明确动作、对白和结果重新推导 {increment_target} 的有效语义增量，其中硬增量必须占主导，并分散长在关键剧情节点上。"""
        return f"""用户原稿只提供本次剧情事实、人物关系、真实时序、关键反转与结果和锁定对白，自动剧情资料只用于当前范围内的核验与补全理解；除此之外，两类证据都不提供任何可继承的写法或判断。请重新建立 {increment_target} 的有效语义增量，其中硬增量必须占主导，并分散长在关键剧情节点上。"""

    def build_selected_narrative_scope_contract(self):
        return """【精选组件叙事范围合同】
- 精选电影解说不自动等同于整部电影主线。用户和对标稿可能选择整片主线、某条支线、人物线、关系线、主线加支线、事件专题、顺时间直讲或创作者自行拆分的分集；先识别本次范围，再原创重建。
- 用户明确指定范围时严格服从。用户未指定时，只根据原稿实际覆盖的剧情事实和独立研究判断范围：原稿覆盖整片且核心冲突完整时默认整片主线；原稿明显只覆盖支线、人物或关系时保留该剧情范围，不用无关主线稀释它；明确分集时以本集边界为准。
- 完整性只对本次所选范围负责，但大多数主线、支线、人物线和组合线都必须闭环：讲清怎样进入、关键选择、关系或风险变化、主要转折以及范围内最终结果。不能前半段细讲，后半段用一句概括替代结果。
- 单独支线可以舍弃无关主线，但改变支线走向的主线交叉点必须保留；主线加支线必须说明两条线怎样互相推动，并交代各自落点及交汇影响。
- 顺时间直讲只是叙事顺序，不是固定五幕，也不代表必须覆盖整片；仍要先确定讲哪条线并完成这条线。只有用户明确要求分集、片段截止或集尾悬念时，才允许停在指定边界，并收住已经发生的直接后果。
- 悬疑、法庭、反转类电影要优先锁定原稿或原片呈现给观众的“揭露顺序”，不能误改成幕后真实发生顺序。原稿若用后文高潮做冷开场，可以保留这个钩子；钩子之后必须按原稿/原片锚点顺序推进证据、误判、反转和回收。
- 新观看角度只能改变解释和表达，不能改变范围内人物、地点、时间、因果、关系状态、反转和结果，也不能用模型记忆补独立资料没有支持的剧情。"""

    def build_selected_movie_commentary_readability_contract(self):
        return """【精选电影解说可懂性合同】
- 成稿首先必须像一篇能直接配音的电影解说，不是法庭证据分析、影评摘要、审计报告或金句串。陌生观众要能边听边知道：谁出事、谁在帮谁、谁在追查、当前证据把局面推到哪一步。
- 写作前先在内部建立一条“电影解说主线骨架”：案件/危机进入、主要人物关系、第一轮证据、第一次反转、追查升级、终极反转、人物选择和结局落点。输出时不展示骨架，但正文必须沿着这条线自然推进。
- 开头可以使用原稿已有锁定对白作为冷开场；但如果原稿以连续锁定对白开头，第一段可写旁白不能空着，必须先给陌生观众补足最低上下文：这是谁在问谁、这场对峙处在什么案件里、这段话会撬动哪个矛盾。若两到四句仍不足以把人名、场景、冲突和触发点说清，就继续补到能一次听懂为止；可懂性优先于位置容量，必要时后续位置再调剂。不能直接让观众听完一串名字后才知道故事在讲什么。
- 若对白资料模式中第一个可写位置位于首个对白组之前，即使原稿该处没有旁白，也应补一段极短的剧情入口；这不是另造独立开头，而是电影解说正文的可懂性承接。首个可写位置不能因为名义容量太小而被压成一句空泛引子，补入口只允许使用原稿或研究卡已给出的事实，不得提前讲穿最终反转。
- 每个可写旁白槽必须先完成“承接前一拍、交代下一拍”的剧情功能，再考虑是否加入增量解释。不能只围绕对白写“这说明、这意味着、真正的关键是”而不推动事件。
- 人物首次出现，或者镜头跨越了时间、地点、案件阶段后，第一句必须重新点明人名或身份与当前时空/行动锚点；不得用裸“他/她/他们/这时”开场。代词在同句或前一句必须只有一个可能指向。
- 时空跳转必须先交代“什么时候/哪里/谁正在做什么”的最低锚点；因果承接必须把触发动作和直接结果说全，不能只用“所以/接着/这一下”让观众自己补因果。
- 增量解释只能跟在当前证据或当前场面后面，不能在关键证人出庭前讲透背后交易，不能在神秘证据出现前讲透证据真伪，也不能在终极线索和最终场景前提前收束幕后全局。
- 连续解释最多两到三句就要回到新的事实动作、证据变化、人物选择或直接后果。全文不能连续五句以上停留在证据链判断、心理推导或主题判断里。
- 句子要适合配音：一行一个完整自然语义单元，主语、动作、结果尽量同句说清。一句不得同时塞入多次时空跳转、多组证据和多层因果；信息过密就拆成可一次听懂的短句。不要让一行只剩抽象判断，也不要把案件信息压成只有创作者自己看得懂的内行分析。"""

    def build_selected_open_increment_reasoning_contract(self):
        increment_target = self.get_selected_increment_target_contract_text()
        base = build_increment_trigger_contract(
            "精选组件",
            target_ratio=increment_target,
            evidence_label="独立剧情资料、SRT 或原稿事实资料",
        )
        return (
            f"{base}\n"
            "【精选额外增量边界】\n"
            "- 用户原稿的评论和判断不能直接继承；只能把原稿当作剧情事实、人物关系、真实时序、关键反转与锁定对白边界，再从当前证据重新推导有效理解。\n"
            "- 每个标准类型标签块（如 [人物心理增量]、[镜头语言增量]）必须形成可回指的三步证据链：首句写出当前剧情中的具体人物、动作、对白、命令或可见证据；中段写出由此推出的一层原因、误判、风险、关系变化或选择代价；末句写回当前场面的直接后果、下一拍压力或观众因此得到的具体观看收益。缺一步就不能算有效增量，必须在本次首稿内重写。\n"
            "- 禁止以‘这类戏’、‘这种安排’、‘观众容易’、‘最狠的地方’、‘真正的关键’、‘到这一步’等无事实锚点的泛化句起块，也禁止用删掉片名后对任何作品都成立的感慨凑增量比例。"
        )

    def build_selected_legacy_priority_contract(self):
        increment_target = self.get_selected_increment_target_contract_text()
        return f"""【精选新版规则优先级】
当前用户要求、后台指定的事实证据模式、本组件叙事范围合同和开放增量推理合同优先。旧版 Skill、历史学习稿及旧提示词中的固定节点、动态格子、固定增量处数/间隔/句长、单一主控角度、固定开头结尾全部降为低权重参考；发生冲突时直接忽略。用户确认的开放增量类型库继续有效，但不得被反推成固定配额。用户目标字数只作为本次写作参考和完成后的统计字段，不是硬约束；{increment_target}语义增量、四要素、相似度风险、事实/时间线/对白、平台安全和输出格式仍是硬约束。"""

    def build_selected_increment_budget_text(self, text, context=None, current_ratio=None, mode="generation"):
        increment_target = self.get_selected_increment_target_contract_text(context)
        total_chars = self.count_wash_text_chars(text) if hasattr(self, "count_wash_text_chars") else len(re.sub(r"\s+", "", str(text or "")))
        total_chars = max(int(total_chars or 0), 1)
        ratio = current_ratio
        if ratio is None and isinstance(context, dict):
            ratio = context.get("source_increment_ratio")
        try:
            ratio = float(ratio)
        except (TypeError, ValueError):
            ratio = None

        _source_chars, target_low, _target_high = self.get_selected_length_target_range(context, text)
        try:
            user_target_chars = int((context or {}).get("target_chars") or 0)
        except (TypeError, ValueError, AttributeError):
            user_target_chars = 0
        if mode == "generation" and user_target_chars <= 0:
            raise ValueError("生成精选正文前必须输入有效的目标字数。")
        expected_chars = max(user_target_chars, 1) if mode == "generation" else total_chars
        source_ratio_note = (
            f"后台旧读数显示原稿评论密度约 {ratio:.1f}%，该读数只供识别原稿材料结构，不能作为成稿增量预算或迁移依据；"
            if ratio is not None
            else "原稿评论密度没有可靠读数，这不影响本次独立重构；"
        )
        return (
            f"本轮正文唯一施工目标是用户输入的 {expected_chars} 字；{source_ratio_note}"
            "原稿只界定剧情事实与锁定对白，原稿评论、判断、观看角度和增量表达一律不进入成稿。"
            f"请结合可用剧情资料或 SRT，从事实证据重新推导 {increment_target} 有效语义增量。"
            "除可懂性合同明确要求的开场上下文外，不设置理解单元数量、插入间隔、句数、段长和类型配额；由证据决定使用局部解码、跨场证据链或贯穿性判断。"
        )

    def build_selected_full_coverage_contract(self, source_text, original_opening, context):
        """Compatibility coverage helper for the body-only selected workflow."""

        del original_opening
        context = context if isinstance(context, dict) else {}
        _source_chars, target_low, target_high = self.get_selected_length_target_range(
            context,
            source_text,
        )
        try:
            target_chars = int(context.get("target_chars") or 0)
        except (TypeError, ValueError):
            target_chars = 0
        if target_chars <= 0:
            raise ValueError("生成精选正文前必须输入有效的目标字数。")
        increment_target = self.get_selected_increment_target_contract_text(context)
        evidence = str(
            context.get("selected_generation_reference_text")
            or context.get("selected_research_text")
            or ""
        ).strip()
        return f"""【精选剧情正文范围合同】
- 用户原稿只作为本次剧情事实、人物关系、真实时序、关键反转与结果和锁定对白的证据；除此之外，原稿其余写法和判断都不能继承。除锁定对白外，普通旁白全部原创重构，禁止整句沿用、逐句换词和一行对一行映射。
- 正文唯一施工目标是用户输入的 {target_chars} 字；{target_low}-{target_high} 字只在正文完成后验收，不是第二施工目标。
- 本轮只输出剧情正文主体，不生成开头、结尾、统计块、JSON、停止标记或后台字段。
- 软件在正文完成后才单独生成开头，再单独生成结尾，最后拼接；完整交付指标只在拼接完成后只读统计。
- 正文必须完成本次所选主线、支线、人物线、关系线、组合线、事件专题或分集范围，讲清进入原因、关键选择、主要转折、关系或风险变化及范围内结果。
- 正文必须守住原稿/原片呈现顺序。冷开场钩子之后，按源稿剧情锚点继续往后讲；不得为了原创重构、降相似度或补增量，把后面才揭开的反转提前解释。
- 正文语义增量统一为 {increment_target}。模型必须在本次首稿的内部规划、检查和改写中完成，不等待软件复核或二次修补。

【当前允许的辅助剧情证据】
{evidence or "外部剧情资料未取得；按用户原稿事实锁定模式生成，禁止凭模型记忆补剧情。"}"""

    def build_selected_metrics_instruction(self):
        return """【最终交付独立统计审计合同】
- 正文模型只输出剧情正文主体，不输出统计块、JSON、自检说明、停止标记或后台字段。
- 软件必须先完成正文，再单独生成开头、再单独生成结尾，最后按开头—正文—结尾拼接。
- 完整交付拼接后，软件另发起一次独立只读统计审计，获取增量、相似度、对白、四要素、冲突、节奏、去重、增量类型覆盖与自然融入等指标。
- 审计只返回结构化指标，不得补写、修补、局部重写或替换正文；审计缺字段或失败仍原样交付首稿，并把统计标记为未获取。"""

    def get_selected_text_chars(self, text):
        if hasattr(self, "count_wash_text_chars"):
            return self.count_wash_text_chars(text)
        return len(re.sub(r"\s+", "", str(text or "")))

    def get_selected_length_target_range(self, context=None, fallback_text=""):
        try:
            source_chars = int((context or {}).get("selected_full_source_chars") or 0)
        except (TypeError, ValueError):
            source_chars = 0
        if source_chars <= 0:
            source_chars = self.get_selected_text_chars(fallback_text)
        if source_chars <= 0:
            return 0, 0, 0
        target_low, target_high = get_context_length_range(source_chars, context)
        return source_chars, target_low, target_high

    def get_selected_execution_budget_factor(self, context=None):
        return 1.0

    def build_selected_model_grid_contract(self, context=None):
        """Compatibility shim for the retired node/grid writing strategy.

        Length targets remain valid, but creative decisions may no longer be
        allocated by node count, sentence count, paragraph size, or a model
        specific grid.
        """
        _source_chars, target_low, target_high = self.get_selected_length_target_range(context)
        target_text = f"{target_low}-{target_high}" if target_low and target_high else "用户指定区间"
        return (
            "【精选长度统计兼容说明】\n"
            f"- {target_text} 只作为用户期望值和完成后的本地统计参考，不要求模型精确命中。\n"
            "- 不生成模型硬栅格、动态节点预算或逐节点增量配额；不因字数偏离而压缩、补写、重跑、报错或阻止导出。"
        )

    def build_selected_dynamic_node_budget_pack(self, source_text, context=None):
        del source_text, context
        return ""

    def build_selected_semantic_increment_contract(self):
        return self.build_selected_open_increment_reasoning_contract()

    def build_selected_four_elements_contract(self):
        return """【精选四要素硬合同】
- 获得感：全文要让观众通过当前证据得到新的观看角度、因果解释或人物理解；不要求每个事件簇机械配置一个理解点。
- 惊喜感：优先纠正常见误判，揭示隐藏代价、关系反差或反直觉真相；必须能指回当前剧情证据，故作惊讶和无证冷知识不算。
- 表达力：剧情必须讲得通俗、清楚、顺滑，不能默认观众已经懂人物关系；金句要长在当前这场戏上，换一部作品就不能成立。
- 感染力：情绪从人物选择、承受的代价和实际后果中逐层累积；专用结尾另行生成时，正文只累积到最后事实与直接后果，不提前总结或升华；没有专用结尾时，才从范围内人物结果自然长出情绪落点。禁止突然喊口号或万能上价值。
- 四要素不是四个独立段落、四种固定句式或逐节点配额，应从本次故事和表达整体自然成立；任一要素明显缺失，都不能作为精选达标成稿。"""

    def build_selected_source_reconstruction_contract(self):
        return """【精选与爆款共用的正文重构底座】
- 原稿只负责界定本次剧情范围、人物关系、事实链、真实时序、关键反转与结果和锁定对白；它不是待润色正文，除此之外不提供任何可继承的写法或判断。
- 原稿中明确写成 [角色名] 或 【角色名】 的锁定对白，必须逐条、逐字、逐序保留，原有重复次数也不能变化；除此之外不得把普通旁白误当成对白锁定。
- 除锁定对白外，原稿普通旁白的原句、段落骨架、开头切法、转场、观察角度、判断落点、情绪表达和结尾说法一律不继承；不得整句沿用、逐句换词，也不得保持一行对一行映射。
- 先在内部把允许范围拆成不带原句措辞的事实卡，再从事实卡重新组织因果单元、观看角度、信息承接和作者判断；事实锚点和观众揭露顺序不能乱，原创重构只能重建表达骨架，不能重排悬疑/反转的先后。
- 这是一套正文取材边界，不是成稿模板。正文叙事视角、段落数量、判断位置和句式由参考样本、当前作品的冲突强度与证据关系自然生成；独立电影/电视剧补开头由后续专用组件按各自合同处理，本轮正文不要替它选型。"""

    def build_selected_increment_entrypoint_contract(self):
        return self.build_selected_open_increment_reasoning_contract()

    def build_selected_storybeat_contract(self):
        return """【精选剧情证据组织规则】
- 不按原文行数一行对一行，也不按固定拍点、幕数、场景数或句数施工；先确认本次所选故事范围，再组织范围内必要证据。
- 根据人物选择、直接后果、关系变化、风险升级和关键交叉点决定详略。允许一场戏承载多个相互支持的理解，也允许多个场景共同建立一个判断。
- 一句一行只服务口播与配音，不决定剧情节点大小。不得为了压缩漏掉所选故事线的进入原因、主要转折和范围内结果。
- 旁白相似度是成稿后的风险信号，不得反过来驱动新增剧情、空泛扩写或破坏范围闭环。"""

    def build_selected_one_shot_viral_contract(self):
        increment_target = self.get_selected_increment_target_contract_text()
        return f"""【首稿精选重构合同】
- 首稿必须把主体写作和全部硬指标完整做完，不能把剧情重构、人味、增量或降重留给后台处理。
- 正文生成后不会再有内容修补、局部重写或第二次正文 writer。模型必须在这一次回答内部完成检查与定稿；软件拼接完全部组件后会另发一次独立只读统计审计，审计只返回指标，成功或失败都不替换首稿。首稿必须原样保留供查看和导出；字数只作为本地参考统计，偏离用户目标不触发截断、改写、重跑、阻止导出或任务报错。
- 不要把任务理解成“润色/改写/换词”。生成前先把原稿去表达化，只拆出剧情范围、人物关系、事实链、真实时序、关键反转、结果和锁定对白。
- 再根据当前事实证据独立决定使用一个中心判断、多个互相支撑的理解视角，或随故事自然换位；角度必须服务所选故事线，不能继承原稿角度，也不能成为固定主控模板。
- 用户原稿只提供剧情事实、人物关系、真实时序、关键反转与结果和锁定对白；除此之外，原稿其余写法和判断全部不可继承。软件取得的可核验电影剧情简介或电视剧对应逐集简介只用于当前范围内核验与补全理解。外部资料未取得但后台明确启用原稿事实锁定模式时，只能使用原稿封闭事实边界；原稿也不足时任务会在生成前进入证据补全，任何模式都不存在模型记忆补剧情。
- 输出前站在挑剔观众角度内部挑刺：哪里还像 AI、哪里只是换词、哪里不够抓人；只允许在本次回答内部改完，最终不要输出挑刺过程。
- 内容硬指标必须首稿一次达标：精选作品语义增量严格 {increment_target}，普通旁白相似度必须低于 {self.get_selected_similarity_limit():.0f}%，四要素全部达标；原稿明确标注的 [角色名] 与 【角色名】 锁定对白必须逐条、逐字、逐序保留。字数只作参考统计，不是软件阻断条件。"""

    def _build_selected_framework_legacy_prompt(self, source_text, original_opening, context):
        """Retired entry point kept only for callers from older installations."""
        return self.build_selected_full_prompt(source_text, original_opening, context)

    def build_selected_full_prompt(self, source_text, original_opening, context):
        """Build the independent selected-work originality prompt.

        Selected and hot-rebuild share the creative method, not implementation
        code. This prompt deliberately does not call the legacy framework-first
        builder above.
        """

        del original_opening
        context = context if isinstance(context, dict) else {}
        increment_target = self.get_selected_increment_target_contract_text(context)
        retention_rhythm_contract = build_retention_rhythm_contract(
            "selected",
            detached_opening=bool(
                context.get("selected_requested_supplement_opening")
                or context.get("selected_requested_movie_opening")
                or context.get("selected_requested_tv_opening")
            ),
        )
        research_text = str(
            context.get("selected_generation_reference_text")
            or context.get("selected_research_text")
            or ""
        ).strip()
        evidence_mode = str(context.get("selected_evidence_mode") or "verified_external").strip()
        source_locked = evidence_mode == "source_locked"
        movie_name = str(context.get("movie_name") or "").strip()
        presenter = str(context.get("presenter_profile") or context.get("presenter_name") or "").strip()
        _source_chars, target_low, target_high = self.get_selected_length_target_range(context, source_text)
        try:
            target_chars = int(context.get("target_chars") or 0)
        except (TypeError, ValueError):
            target_chars = 0
        if target_chars <= 0:
            raise ValueError("生成精选正文前必须输入有效的目标字数。")
        protected_dialogue_lines = [
            item.line for item in extract_protected_dialogue_lines(source_text)
        ]
        protected_dialogue_count = len(protected_dialogue_lines)
        protected_dialogue_chars = sum(
            self.get_selected_text_chars(line) for line in protected_dialogue_lines
        )
        protected_dialogue_inventory = (
            "【锁定对白逐行核对清单｜编号仅供内部检查，不得写入正文】\n"
            f"原稿共有 {protected_dialogue_count} 条锁定对白。完整正文必须让下列每一行各出现一次，"
            "并保持原顺序；原稿本来重复的行也必须按清单重复，不得合并：\n"
            + "\n".join(
                f"D{index:03d} {line}"
                for index, line in enumerate(protected_dialogue_lines, start=1)
            )
            if protected_dialogue_lines and not context.get("dialogue_narration_contract")
            else ""
        )
        narration_contract = str(
            context.get("dialogue_narration_contract") or ""
        ).strip()
        narration_layout = str(
            context.get("dialogue_narration_layout") or ""
        ).strip()
        source_evidence_text = (
            narration_layout
            if narration_contract and narration_layout
            else str(source_text or "")
        )
        source_evidence_label = (
            "用户原稿 / 对白剧情资料"
            if narration_contract and narration_layout
            else "用户原稿"
        )
        placeholder_contract = str(context.get("dialogue_placeholder_contract") or "").strip()
        if narration_contract:
            protected_dialogue_count = int(context.get("dialogue_placeholder_count") or 0)
            narration_target = int(
                context.get("dialogue_narration_target_chars") or 0
            )
            protected_sequence_contract = (
                f"- 原稿这 {protected_dialogue_count} 行锁定对白已进入软件只读对白资料；"
                "必须理解对白的人物、语义、潜台词和前后因果，但不得在模型输出中复写或改写对白。"
                f"模型只填写结构化响应规定的 narration 对象，对象键必须且只能是本次对应写作位置，"
                f"所有对应写作位置正文合计贴近 {narration_target} 字；"
                "软件随后在固定剧情位置逐条装回原始对白，并按用户最终总目标验收。"
            )
        elif placeholder_contract:
            protected_dialogue_count = int(context.get("dialogue_placeholder_count") or 0)
            protected_sequence_contract = (
                f"- {placeholder_contract} 全部锁定对白和占位行直接计入用户输入的正文总目标，"
                "不另设对白子预算，也不计入 I 类增量。"
            )
        else:
            protected_sequence_contract = (
                f"- 输出里的 [角色名] 或 【角色名】 对白序列必须与原稿这 {protected_dialogue_count} 行完全相等："
                "总行数、先后顺序、每个字以及原稿本来重复的次数都不能变化。"
                "禁止因为研究资料或前后场景再次出现同一句，就把原稿对白额外复制一遍；"
                f"也禁止把后段对白、动作或结果提前、复制或挪到别的场景。输出前必须内部逐行对齐，数量不是 {protected_dialogue_count} 行时不得交付。"
            )
        if protected_dialogue_lines and not narration_contract and not placeholder_contract:
            remaining_target_chars = max(target_chars - protected_dialogue_chars, 0)
            remaining_low = max(target_low - protected_dialogue_chars, 0)
            remaining_high = max(target_high - protected_dialogue_chars, 0)
            fixed_dialogue_length_contract = (
                f"- 原稿 {protected_dialogue_count} 条不可变对白按同一口径合计占 {protected_dialogue_chars} 个非空可见字符；"
                f"从 {target_chars} 字总目标扣除后，全部普通旁白、增量正文与增量边界标签可参考约 {remaining_target_chars} 字；"
                f"{remaining_low}-{remaining_high} 字仅在完成后由软件透明统计，偏离不阻断交付。"
                "这只是把不可修改内容从同一个总预算中扣除，不是新增施工目标，也不是停止或扩写条件。"
            )
        else:
            fixed_dialogue_length_contract = "- 本轮没有需要从总目标预先扣除的直接输出对白。"
        feedback_instruction = self.build_data_feedback_instruction(mode="selected")
        public_learning_instruction = ""
        if hasattr(self, "build_public_learning_generation_guidance"):
            try:
                public_learning_instruction = self.build_public_learning_generation_guidance(
                    "selected",
                    source_text=source_text,
                    payload=context,
                    max_chars=1000,
                )
            except Exception:
                public_learning_instruction = ""
        source_identity_block = ""
        try:
            source_identity = ensure_video_copywriting_source_identity(
                context,
                evidence_text=f"{source_text}\n{research_text}",
                movie_name=movie_name,
            )
            source_identity_block = format_video_copywriting_source_identity_prompt_block(source_identity)
            movie_name = str(context.get("movie_name") or source_identity.get("title") or movie_name).strip()
        except Exception:
            source_identity_block = ""
        movie_name = movie_name or "未确认，需从原稿自动识别"
        rating_instruction = self.format_movie_rating_context_for_prompt(context.get("rating_context"))
        requested_opening = bool(context.get("selected_requested_supplement_opening"))
        requested_movie_opening = bool(context.get("selected_requested_movie_opening"))
        requested_tv_opening = bool(context.get("selected_requested_tv_opening"))
        requested_opening_type = str(context.get("selected_requested_opening_type") or "").strip().lower()
        if requested_opening_type not in {"movie", "tv"}:
            requested_opening_type = "movie" if requested_movie_opening else "tv"
        requested_opening_label = "电影补开头" if requested_opening_type == "movie" else "电视剧补开头"
        requested_ending = bool(context.get("selected_requested_supplement_ending"))
        requested_tv_ending = bool(context.get("selected_requested_tv_ending"))
        segment_research_enabled = bool(
            context.get("segment_research_enabled")
            or context.get("segmentResearchEnabled")
        )
        if segment_research_enabled:
            requested_ending = False
            requested_tv_ending = False
        supplements = []
        if requested_opening:
            supplements.append(f"软件会在正文后另启{requested_opening_label}任务，本轮不要偷写{requested_opening_label}")
        if requested_tv_ending:
            supplements.append(
                "软件会在正文后另启电视剧结尾任务，本轮只写到最后新发生的剧情事实与直接后果；"
                "先用事实、动作、因果和场景承接把正文写到剧情自然终点，再停在最后事实；"
                "正文最后八句禁止回顾全文、概括人物一生、升华主题或写‘从……到……、不是……而是……、这一刻他终于、退路已经、命运、代价、余味’式总结；"
                "不搬运原稿已有的总结、升华、预告或互动尾巴"
            )
        elif requested_ending:
            supplements.append(
                "软件会在正文后另启电影结尾任务，本轮只写到最后新发生的剧情事实与直接后果；"
                "先用事实、动作、因果和场景承接把正文写到剧情自然终点，再停在最后事实；"
                "正文最后八句禁止回顾全文、概括人物一生、升华主题或写‘从……到……、不是……而是……、这一刻他终于、退路已经、命运、代价、余味’式总结；"
                "不搬运原稿已有的总结、升华、观后感、祝福或互动尾巴"
            )
        supplement_rule = "；".join(supplements) or "用户没有要求电影/电视剧补开头或专用结尾，不要添加固定模板段"
        ending_ownership_rule = ""
        if requested_tv_ending or requested_ending:
            from shuying_app.features.script_workspace.ending_ownership import build_ending_ownership_instruction

            ending_ownership_rule = build_ending_ownership_instruction(
                source_text,
                "电视剧专用结尾" if requested_tv_ending else "电影专用结尾",
            )
            body_emotional_rule = (
                "感染力：情绪只能随当前人物的动作、选择和直接后果累积到正文终点；"
                "专用结尾尚未生成，本轮正文不得提前总结、留下余味或完成升华。"
            )
        else:
            body_emotional_rule = (
                "感染力：情绪从当前人物的动作、选择和实际后果中自然累积，"
                "只从范围内已经形成的结果长出情绪落点，不喊口号或套万能价值。"
            )
        if source_locked:
            research_block = research_text or "原稿事实锁定模式：用户原稿是唯一事实资料。"
            evidence_mode_contract = (
                "本轮为原稿事实锁定模式：F 类内容只能来自用户原稿；I 类只能解释原稿已有动作、对白和结果。"
                "不得使用模型记忆新增任何具体剧情，必须停在原稿最后一个明确事件。"
            )
        else:
            research_block = research_text or "自动剧情资料未返回有效正文；只能按当前证据模式执行，禁止凭模型记忆补写。"
            evidence_mode_contract = (
                "本轮允许使用自动剧情资料，但 F 类内容仍只能来自原稿与研究卡共同允许的剧情范围，不能借完整资料续写范围外事件。"
            )
        increment_counting_contract = build_increment_counting_contract(
            target_ratio=increment_target,
            allow_labels=True,
        )
        construction_budget_contract = f"""【首稿语义占比与事实约束｜内部分类、成稿保留增量标注】
- 用户输入的 {target_chars} 字是正文写作参考；锁定对白、剧情事实、必要承接、有效理解和边界标签都按真实剧情自然写入，不为凑数字删改事实。
- {target_low}-{target_high} 字仅用于软件完成后的透明统计；超过或不足都可以自然结束回答，软件不得因此截断、压缩、补写、重跑、报错或阻止导出。
{fixed_dialogue_length_contract}
- {increment_target} 是这 {target_chars} 字最终正文内部的语义构成比例，绝不表示在原稿字数上再增加 {increment_target}，也不得据此把正文扩写到用户目标之外。
- 输出前可以按剧情连贯性自检，但不要把本地字数区间当作停止条件；正文由模型一次完成，软件只读记录实际字数，不做第二次长度施工。
- 输出前把每句内部标成 F、I 或 G：F 是剧情事实/对白/必要承接，I 是有当前剧情锚点的有效理解增量，G 是可套到别的作品上的空泛判断。最终删除全部 G 标签句后再输出正文。
- I 类按全文真实语义统一控制在 {increment_target}，不能换算成第二个字符目标，也不能按类型、节点、句数或段长分配；F 类和锁定对白不计入 I 类。
- 每个有效 I 类增量块必须单独用一个标准类型标签（如 [人物心理增量]、[镜头语言增量]）开始，并单独用 [增量结束] 结束；增量块数量和篇幅只服从全文增量比例与真实剧情缺口，不设固定处数。两个边界之间必须是稍长一点的完整解读块，不是一句短评、碎片口号或单独观点。
- F 类普通流水旁白必须保留在增量标签之外，负责连接场景、动作、过程、对白和直接后果；只有 I 类有效理解增量允许放进类型标签... [增量结束]。不得把整槽、整段或全文普通旁白都套进增量标签，不能为了达到增量目标给每个对白间隙逐一加标签。
- 每个类型标签到 [增量结束] 的块必须同时具备剧情锚点、推理动作和观看收益，并自然接回前后剧情；边界标签本身不计入 I 类比例，不能用标签数量冒充深度。
- 增量边界只是审核标记，不是叙事断点。隐藏类型标签与 [增量结束] 后，标签前的普通旁白、块内解读和标签后的普通旁白必须连读成同一条因果链：上文用当前动作、对白或物件自然引出观众此刻会产生的疑问，增量顺势回答，下文承接这个回答带来的判断、动作或直接后果继续推进。如果隐藏标签后仍像突然插入的知识卡，或解释结束后回不到下一拍，必须在本次首稿里连同相邻普通旁白一起重写到无缝；不得使用固定桥句。
- 类型标签与 [增量结束] 必须一一配对、数量相等、不得嵌套；历史成稿中的 [增量] 仅作兼容识别，新稿必须使用带类型的开头标签；禁止用 Markdown 加粗符号 ** 代替 [增量结束]。边界之外不要输出 I/G/F 分类名、编号、加粗符号或任何统计字段。
{increment_counting_contract}
{protected_sequence_contract}
- G 类施工目标为零；“真正难的是、这就是、不是……而是……、时代的选择、代价、退路、体面、他终于明白”等句式若没有同一句里的具体人物动作或直接后果，一律按 G 删除。
- 每一条 I 类口播行必须在同一行写出当前剧情里的具体锚点，例如当前人物、具体场景、关键物件、锁定对白的含义、已经发生的动作、命令、关系变化或直接后果；只写“他、他们、这一步、这件事、真正、所以、其实、以后”再接抽象判断的行一律算 G，必须合并回带锚点的完整自然句或删除。
- 禁止把一个判断拆成三到六个短词行来伪装节奏，例如“以后真动到硬处 / 他们才不是一时冲动 / 这一步不是突然翻脸 / 是最后的选择”；这类碎片会被逐行判为空泛。一个判断必须压成一条带人物和动作证据的自然口播行。
- 使用“不是……而是……”时，前后两部分必须和人物名、具体动作/对白及直接后果留在同一行；如果一行写不清，就改成一条直接陈述事实与因果的自然句，不得拆行。
- 同一对白块后的解释只保留能改变观众理解的一层，不得连续换说法解释同一个意思；解释已经成立后立刻回到下一项已发生事实。
- 删除 G 类空话后，空出的空间是否补充只由剧情完整性和可懂性决定；禁止用新背景、模型记忆或范围外剧情补字，也不得为了字数硬凑内容。
- 正文自然服务用户输入的 {target_chars} 字参考值；软件容差区间只作完成后的统计，不能据此切成固定段数、平均分配事件字数或改变真实叙事节奏。
- 必须先通读完整原稿，在同一次回答内部建立全篇事件链、人物状态和转场关系，再一次性输出连续成稿；不得把原稿按对白间隙或小段分别改写，也不得按原小段一一对应输出。
- {evidence_mode_contract}
- 降相似度只能通过事实卡重编、因果单元重组、观察角度和承接顺序改变完成；不能靠增加 I 或 G 类句子把原稿稀释掉。"""
        one_shot_contract = self.build_selected_one_shot_viral_contract()
        source_reconstruction_contract = self.build_selected_source_reconstruction_contract()
        narrative_scope_contract = self.build_selected_narrative_scope_contract()
        movie_commentary_readability_contract = self.build_selected_movie_commentary_readability_contract()
        open_increment_contract = self.build_selected_open_increment_reasoning_contract()
        legacy_priority_contract = self.build_selected_legacy_priority_contract()
        increment_budget = self.build_selected_increment_budget_text(source_text, context=context, mode="generation")
        compliance = self.get_ai_script_compliance_rule()
        segment_contract = ""
        if segment_research_enabled:
            segment_failure_rule = (
                "- 自动分集范围本次未能联网定位，但原稿事实边界充分；以原稿第一项主体事件为起点、最后一个已发生事件为终点，只能在该封闭范围内重构。"
                if source_locked
                else "- 分集范围必须以自动剧情研究给出的起止事件为准，不得自行扩大。"
            )
            segment_contract = f"""【电影分集写作硬合同｜最高优先级】
- 这是创作者自行拆分的一集，不是整部电影解说，也不需要猜它是公开平台上的“第几集”。
- 软件自动剧情研究中的“本集正文主体起点”到“本集正文主体终点”是不可突破的硬范围；“本集允许剧情拍点”是本次可写事件白名单。
- 开头钩子可以提前展示后段画面，前情回顾可以提到更早事件，集尾预告可以提到后续事件；三者都只作为结构标签，绝不能扩大正文主体范围。
- 联网资料只用于识别片名、定位起止事件并核实本集范围内的事实，不得借机补全整部电影剧情、最终反转、人物归宿或电影结局。
- 成稿必须停在本集正文主体终点及其直接后果，禁止写入任何终点之后的具体事件；若研究卡列出“主体终点之后的禁写剧情”，任何情况下都不得出现。
{segment_failure_rule}
- 本模式不生成电影专用结尾或电视剧专用结尾，只在本集结束点自然收束；不得用总结、升华、预告或互动尾巴替代后续剧情。"""
        if narration_contract:
            output_payload_rule = (
                "- API 层要求返回严格结构化 JSON；只填写 plan_id 和 narration。narration 必须是对象，"
                "对象键必须且只能是本次对应写作位置；每个位置值是一段普通旁白正文，"
                "内部仍须一句一个完整自然语义单元，不得包含对白、标题、统计、解释或内部标签；"
                "对象键和 plan_id 仅属于协议元数据，任何位置编号、协议标签、结构化术语或内部说明都不得复制进字符串值。"
            )
            final_format_rule = (
                "只按严格结构化响应返回 plan_id 与 narration 对象；不得输出结构化响应之外的内容。"
                "软件会按对象键对应位置，在旁白块之间装入只读对白资料中的原始对白，再形成最终剧情正文。"
            )
        else:
            output_payload_rule = (
                "- 只输出剧情正文主体，不生成开头或结尾；不追加统计块、JSON、自检说明或后台字段，也不输出停止标记。"
                "这一次首稿就是最终正文；模型在输出前自行完成检查。软件完成全部组件拼接后会另发一次独立只读统计审计，"
                "但审计只返回指标，不会修补、重写或替换正文。"
            )
            final_format_rule = (
                "只输出剧情正文主体，到最后一个范围内剧情事实及直接后果后结束；"
                "不要生成开头或结尾，不要追加任何统计内容。"
            )
        return f"""你正在生成述影“精选作品（独家签约前）”的剧情正文主体。

【目标】
- 用户输入的 {target_chars} 字是正文写作参考；{target_low}-{target_high} 字只在完成后由软件透明统计，不是结束回答前的硬门。软件显示实际字数，不按原稿长度或比例推算，本地代码不创作、删改正文，也不因偏离字数阻止导出或报错。
- 正文目标只计算这一轮连续生成的剧情正文；软件后续单独生成的电影/电视剧补开头或专用结尾不占用、也不能抵扣这 {target_chars} 字。
- 真正语义增量必须占正文 {increment_target}，并以有证据的硬增量为主；如何出现、跨几场、写多长由证据与观看收益决定，不设位置配额。
- 同时满足四要素：获得感、惊喜感、表达力、感染力。
- 普通旁白相似度应低于 {self.get_selected_similarity_limit():.0f}%，但不得为了降相似度牺牲剧情完整度。

{retention_rhythm_contract}

{movie_commentary_readability_contract}

{construction_budget_contract}

【原创重构方法】
一、先把原稿去表达化，不立即改句子：只留下剧情范围、人物关系、事实链、真实时序、关键反转、结果和锁定对白。
二、先搭好电影解说主线骨架，确保陌生观众能顺着人物、案子、证据和反转听懂；再确认本次讲述的是整片主线、支线、人物线、关系线、主线加支线、事件专题、顺时间直讲还是分集边界。
三、在已经连贯的主线里寻找值得重新解释的理解缺口。观看角度按当前事实与核验证据自然生成：可以有一个中心判断，也可以让多个视角互相支撑或随剧情换位；不能继承原稿角度，也不能为套角度牺牲事实、范围和故事闭环。
四、输出前在同一次回答内部自我挑刺：哪里不像电影解说、哪里观众听不懂、哪里像 AI，哪里只是同义替换，哪里继承了原稿讲法，哪里硬增量太软；先改完再输出，不展示过程。

{source_reconstruction_contract}

【事实与资料】
- 用户原稿只作为本次剧情事实、人物关系、真实时序、原片/原稿呈现顺序、关键反转与结果和锁定对白的证据；除此之外，原稿其余写法和判断全部不可继承，它也不是待逐句换词的正文。不得重排真实时间线，也不得把悬疑片后文才揭开的真相提前搬到前文。
- 软件自动剧情资料只用于补全理解和核实当前允许范围内的事实，不能覆盖原稿已经明确的剧情事实或锁定对白，也不能把原稿其余旁白当成可继承写法。资料与原稿冲突且无法可靠互证时，删去存疑细节，不得擅自改写原稿锁定对白或凭模型记忆选边。资料没有写到的具体台词、评分、票房、幕后传闻和冷知识不得编造。
- 事实证据模式由后台明确指定：外部核验模式使用原稿与研究卡共同范围；原稿事实锁定模式只使用原稿。两种模式都禁止模型记忆补剧情。
- 原稿中明确标注的 [角色名] 或 【角色名】 锁定对白必须逐条、逐字、逐序原样保留，原有重复次数不能变化；不新增没有可靠来源的角色对白。对白、剧情复述和同义改写都不计入语义增量。

【剧情正确与连续性硬合同】
- 写作前在内部建立剧情连续表：逐拍核对“谁、在什么地点、什么时候、做了什么、直接结果是什么、为什么进入下一拍”，只做内部自检，不输出表格。
- 输出前按 D001 到 D{protected_dialogue_count:03d} 在内部逐条核对锁定对白；正文必须恰好保留 {protected_dialogue_count} 条原稿对白，任何一条缺失、改字、换序或擅自重复都不能结束回答。
- 新观看角度只能改变解释和表达，不能改变人物行为、地点、时间、因果、存亡、伤势、持有物、关系状态、反转或结局。
- 人物状态必须承接上一拍。上一拍人物还在开车并发生撞击，下一拍不能无交代地直接写他已经在家；资料明确存在时间或地点跳转时，也必须用自然过桥句交代离开原因、时间变化或行动结果。
- 每次切换地点、时间、人物或因果阶段，先收住上一拍的直接后果，再进入下一拍；禁止瞬移、死者无解释复活、结果先于原因、同一人物同时出现在两个地点。
- 悬疑/法庭/反转片的“真实时间线”不等于成稿讲述顺序；成稿必须保留观众获得信息的顺序，先误判、再证据变化、再反转回收。增量不能替观众提前跳到结论。
- 原稿与自动剧情资料冲突时，只采用能由更可靠来源互相印证的事实；无法确认的细节直接不写，不能用模型常识补齐。

【硬增量与四要素】
- 获得感：让观众从当前剧情里真正多理解一层，给出新的观看角度或因果解释。
- 惊喜感：讲出有剧情锚点的反直觉真相、误判纠正或隐藏代价，拒绝故作惊讶和无证冷知识。
- 表达力：剧情讲得通俗、顺、清楚，承接不断，金句只能长在当前戏上，换一部作品就不能成立。
- {body_emotional_rule}
- 增量必须由可指认的剧情或视听证据触发，再完成真正的推理动作并给观众新的理解；允许解开单点细节、跨多个场景形成证据链，或随全文逐步建立贯穿性判断。
- “为什么、意味着什么、会失去什么”只是可能的推理结果，不是固定三问。反事实、语义反转、误判纠正、视角切换、矛盾整合、压力反应、关系权力更新、责任归因及当前证据自然产生的新方法都可使用，但不设类型菜单和覆盖数量。
- 万能人性金句、剧情复述、无证冷知识和空泛感慨不算增量；连续对白块内部不插分析，对白块结束后可以直接解读潜台词、反应和关系变化。
- 增量必须进入用户目标字数预算，不得把正文无限写长，也不得集中堆在开头或结尾。

{narrative_scope_contract}

{open_increment_contract}

{legacy_priority_contract}

{increment_budget}

{segment_contract}

【输出】
- {supplement_rule}。
{ending_ownership_rule}
- 像真人影视解说博主口播，使用正常中文口播标点，一句一个完整自然语义单元，少书面腔，不能把一句话拆成短词组；换行只能放在完整语义单元之后，标点不能重复堆叠凑字数。
- 不输出标题、分区名、创作说明、分析过程、Markdown 或质检报告；但每个有效增量块必须保留独立的标准类型标签（如 [人物心理增量]、[镜头语言增量]）与 [增量结束] 边界，不输出编号、加粗符号或统计字段。
- 不出现“洗稿、润色、改写、自检、增量占比、相似度、证据不足”等后台词。
{output_payload_rule}

{one_shot_contract}

{compliance}

片名 / 作品名：{movie_name}
个人 IP / 口吻参考：{presenter}

{source_identity_block}

{rating_instruction}

{feedback_instruction}

{public_learning_instruction}

【当前事实证据模式与边界】
{research_block}

{protected_dialogue_inventory}

【{source_evidence_label}】
{source_evidence_text}

【最终格式】
{final_format_rule}"""
