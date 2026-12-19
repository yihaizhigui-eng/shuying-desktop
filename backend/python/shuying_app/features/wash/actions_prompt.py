# -*- coding: utf-8 -*-
"""Wash step state and prompt construction actions."""

from __future__ import annotations

import re

from shuying_app.features.copywriting_increment_contract import build_increment_trigger_contract
from shuying_app.features.script_workspace.movie_ending import build_movie_ending_structure_instruction

from shuying_app.features.video_copywriting.source_identity import (
    ensure_video_copywriting_source_identity,
    format_video_copywriting_source_identity_prompt_block,
)

_deps = {}
VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = ""
WASH_SIMILARITY_LIMIT = 50
WASH_SIMILARITY_REPAIR_TARGET = 40


def configure_actions_prompt_dependencies(**deps):
    global VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER, WASH_SIMILARITY_LIMIT, WASH_SIMILARITY_REPAIR_TARGET
    _deps.update(deps)
    VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = deps.get(
        "VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER",
        VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER,
    )
    WASH_SIMILARITY_LIMIT = deps.get("WASH_SIMILARITY_LIMIT", WASH_SIMILARITY_LIMIT)
    WASH_SIMILARITY_REPAIR_TARGET = deps.get("WASH_SIMILARITY_REPAIR_TARGET", WASH_SIMILARITY_REPAIR_TARGET)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash action dependency not configured: {name}")
    return value


def format_wash_increment_points(*args, **kwargs):
    return _dep("format_wash_increment_points")(*args, **kwargs)

class WashPromptActionsMixin:
    def build_wash_legacy_source_identity_prompt_block(self, script, movie_name=""):
        context = {"movie_name": movie_name or ""}
        try:
            identity = ensure_video_copywriting_source_identity(
                context,
                evidence_text=script or "",
                movie_name=movie_name or "",
            )
            return format_video_copywriting_source_identity_prompt_block(identity), context.get("movie_name") or movie_name
        except Exception as identity_error:
            if hasattr(self, "append_backend_log"):
                self.append_backend_log(f"自动作品定位卡写入分步提示词失败，已按原提示继续：{identity_error}", level="WARN")
        return "", movie_name

    def get_writing_nav_title(self):
        if getattr(self, "active_module", "") == "selected":
            return "精选作品（签约前）"
        return "爆款洗稿（签约后）"

    def refresh_step_state(self):
        nav_title = self.get_writing_nav_title()
        self.active_nav_title = nav_title
        self.current_task_label.configure(text=nav_title)
        active = self.active_step.get()

        for step, button in self.prompt_step_buttons.items():
            if step == active:
                button.configure(bg=self.colors["cyan"], fg="#04101a")
            else:
                button.configure(bg="#1a2638", fg=self.colors["muted"])

        for title, card in self.nav_cards.items():
            card.set_active(title == nav_title)

    def refresh_prompt(self):
        self.refresh_step_state()

        if hasattr(self, "prompt_title") and self.prompt_title.winfo_exists():
            self.prompt_title.configure(text="AI 自动处理")
        if hasattr(self, "prompt_hint") and self.prompt_hint.winfo_exists():
            self.prompt_hint.configure(text="导入 TXT 后点击 AI 生成，后台会自动完成全流程。")

    def build_prompt(self):
        script = self.get_script()
        step = self.active_step.get()
        if step == 1:
            return self.build_step_one_prompt(script)
        if step == 2:
            return self.build_step_two_prompt(script)
        return self.build_step_three_prompt(script)

    def build_step_one_prompt(self, script, movie_name=None, reference_link=None):
        movie_name = movie_name if movie_name is not None else self.get_movie_name()
        reference_link = reference_link if reference_link is not None else self.get_reference_link()
        body = script or "请在这里粘贴需要洗稿改写的 TXT 文案。"
        source_identity_block, movie_name = self.build_wash_legacy_source_identity_prompt_block(body, movie_name)
        return f"""我希望您扮演一个电影解说原创重构专家，我会给你一段文案。请按下面要求完成第一步“事实拆解重构”。

核心要求：
1. 先拆事实再写作：先在内部提取场景、人物、动作、结果、关系变化、因果、对白证据和必要转场，不输出这份清单。
2. 不改剧情信息：先识别原稿讲的是整片主线、支线、人物线、关系线、主线加支线、专题线还是分集；不改变该范围内的剧情走向、关键事实、人物关系、顺序和结果，也不擅自扩成整部电影。
3. 按事件簇重新讲述：禁止逐行对应、逐句换词和同义词替换。可以合并同一动作链，也可以拆开关键冲突；重新安排主语、因果顺序、停顿位置、转场和判断落点。
4. 不用网络俗语：避免使用“你敢信”“简直离谱”“兄弟们”等网络流行语或过度夸张语气，保持自然、耐听。
5. 适配当前风格：先判断这份素材是悬疑、爱情、热血、悲情或其他类型，再让节奏、信息密度和情绪服从当前作品；通用的是判断方法，不是句式模板。
6. 避开平台词和敏感词：文案中不要出现“抖音”等平台词、违禁词或敏感词，必要时改成自然、委婉、可口播的安全表达，不用生硬谐音绕过。
7. 原创风险检查：旁白相似度只在成稿后用于发现普通解说连续复用风险，不是写作目标；原片对白不计入该风险。不要为了追低百分比扩写、绕写或编造新剧情；总字数只作用户篇幅参考和交付后统计。
8. 补足标点：改写后的文案请补上标点符号，方便配音有顿挫；不要在中文句子中间插入空格，遇到太长的语句请用逗号、句号或自然换行处理。
9. 深度要硬：只写当前场景独有的原因、代价、潜台词或关系变化；凡是能套到其他电影上的空泛分析都删除。
10. 可懂性优先：开头先交代当前危机、主要人物和关系；人物首次出现或跨越时间、地点、案件阶段时明确写出人名/身份和当前动作，不用没有唯一指向的“他/她/他们”；每次转场先交代上一拍结果或离开原因；一行只保留一个完整口播意思，信息过密就拆成自然短句。

特殊保留规则：
1. 所有以 [角色名] 或 【角色名】 开头的对白行，必须连同原有括号样式逐条、逐字、逐序原样保留，不改写、不增量、不删减、不合并、不调序，也不新增原稿没有的角色对白；括号里只保留角色名，不要加“台词”两个字。
2. 只输出原创重构后的完整文案，不要解释过程，不要输出标题。

电影名称：{movie_name}
对标链接/备注：{reference_link}

{source_identity_block}

需要改写的 TXT 文案如下：
{body}"""

    def build_step_two_prompt(self, script, movie_name=None, presenter_name=None, reference_link=None, intro_rule=None, presenter_intro=None):
        movie_name = movie_name if movie_name is not None else self.get_movie_name()
        presenter_name = presenter_name if presenter_name is not None else self.get_presenter_name()
        reference_link = reference_link if reference_link is not None else self.get_reference_link()
        body = script or "请在这里粘贴第 1 步改写后的文案。"
        source_identity_block, movie_name = self.build_wash_legacy_source_identity_prompt_block(body, movie_name)
        intro_sentence = self.build_presenter_movie_intro_sentence(movie_name, presenter_name, presenter_intro)
        intro_rule = intro_rule or f"仅在不破坏当前故事和用户开头要求的自然位置使用一次这句话；如果不适合就不要硬插：{intro_sentence}"
        increment_contract = build_increment_trigger_contract(
            "爆款洗稿旧流程",
            target_ratio="25%-30%",
            evidence_label="当前原稿证据和锁定对白",
        )
        return f"""你现在是一位资深影视解说爆款重构撰稿人。旧版固定类别配额、固定增量段落和固定开头位置全部停用；请基于当前原稿证据做开放式增量优化。

接下来，我将为你提供一份解说文案初稿。请你对其进行“增量优化”，具体要求如下：

{increment_contract}

具体要求：
1. 先识别原稿叙事范围：整片主线、支线、人物线、关系线、主线加支线、专题线、直线讲解或分集都可以；保持原稿范围并把范围内起因、变化、转折和结果讲闭环，不擅自补整片。
2. 原稿评论、判断、观看角度和所谓已有增量都不迁移。先把材料还原为剧情事实与锁定对白，再从当前证据独立推导能增加观众理解的内容；空泛评论和无证信息直接删除。
3. 不按类型清单、数量、间隔、句数和段长分配增量。推理方式由当前证据和观看收益决定，可以局部解释，也可以跨场形成证据链，或发展成贯穿性判断。
4. 一个增量可以解读单个细节，也可以跨多个场景形成证据链或贯穿性判断；由证据跨度决定，不强制短碎化。
5. 增量必须基于当前已经出现的事实，不能用未来真相提前剧透；外部事实和个人经历没有可靠来源时不写。
6. 最终语义增量硬区间为 25%-30%，剧情复述和对白不计入；每条有效增量都必须同时具备剧情锚点、推理动作和观看收益。四要素获得感、惊喜感、表达力、感染力同时成立。
7. 连续对白块内部不插旁白或分析；对白块结束后可以直接承接人物反应、关系变化或下一步风险，不再机械隔开固定行数。
8. 成稿正文中的有效理解块必须使用标准类型开头标签（如 [人物心理增量]、[镜头语言增量]）并以 [增量结束] 收束；普通 F 类剧情承接留在标签外，不输出编号、加粗符号或后台审阅标签；不要写“这里可以配画面/镜头”等后台提示。
9. 历史规则、旧的固定类别配额和学习稿只作低权重参考；固定句式、固定开头位置、固定增量形态与本次证据冲突时全部忽略；用户确认的开放增量类型库继续有效，但不能被写成机械清单。
10. 只有原稿所选故事线已经到达范围内结果或明确分集边界时才允许收尾，不能把支线错误补成整片结局。

额外要求：
1. 所有以 [角色名] 或 【角色名】 开头的对白行必须连同原有括号样式逐条、逐字、逐序原样保留，不改写、不删减、不合并、不调序，也不新增原稿没有的角色对白；括号里只保留角色名，不要加“台词”两个字；连续对白块内部不插增量。
2. {intro_rule}
3. 只输出优化后的完整文案，不要解释过程，不要输出标题。

对标链接/备注：{reference_link}

{source_identity_block}

需要增量优化的文案如下：
{body}"""

    def build_step_three_prompt(self, script, presenter_name=None, rating_context=None):
        presenter_name = presenter_name if presenter_name is not None else self.get_presenter_name()
        body = script or "请在这里粘贴最终文案。"
        movie_name = self.get_movie_name()
        source_identity_block, movie_name = self.build_wash_legacy_source_identity_prompt_block(body, movie_name)
        rating_context = rating_context if rating_context is not None else self.get_movie_rating_context(movie_name, body)
        rating_instruction = self.format_movie_rating_context_for_prompt(rating_context)
        rating_block = (
            "【实时平台评分证据】\n"
            f"{rating_instruction}\n"
            "评分确有表达价值时才可引用，并且不能改动来源或数值。"
            if rating_instruction
            else ""
        )
        ending_contract = build_movie_ending_structure_instruction("wash", presenter_name or "述影")
        return f"""根据以下文案写一个电影深度解说文案的结尾。只要新增结尾，不要重写正文。

{ending_contract}

{rating_block}

{source_identity_block}

请先读取文案最后三至五句设计退场衔接，再完成其余结尾功能。只输出可直接配音的结尾，不要解释过程。

文案如下：
{body}"""

    def build_step_four_prompt(self, script):
        return self.build_step_three_prompt(script)
