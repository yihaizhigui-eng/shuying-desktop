# -*- coding: utf-8 -*-
"""Video copywriting style and compliance prompt rules."""

from __future__ import annotations

from shuying_app.features.copywriting_increment_contract import build_increment_trigger_contract

VIDEO_COPYWRITING_DEFAULT_AUTO_STYLE_ID = "cjbkkt2_mod"

def configure_generation_prompt_styles_dependencies(**deps):
    _ = deps

class VideoCopywritingGenerationPromptStylesMixin:
    def resolve_explicit_video_copywriting_style(self):
        style_id = str(getattr(self, "video_copywriting_style_id", "") or "").strip()
        if not style_id:
            return None
        getter = getattr(self, "get_video_copywriting_style", None)
        style = getter(style_id) if callable(getter) else None
        if not isinstance(style, dict) or str(style.get("id") or "").strip() != style_id:
            self.video_copywriting_style_id = ""
            return None
        return style

    def resolve_auto_video_copywriting_style(self, user_text="", chat_context=None):
        chooser = getattr(self, "choose_video_copywriting_auto_style", None)
        auto_style_info = {}
        if callable(chooser):
            try:
                auto_style_info = chooser(user_text, chat_context)
            except Exception:
                auto_style_info = {}
        auto_style_info = auto_style_info if isinstance(auto_style_info, dict) else {}
        style_id = str(auto_style_info.get("style_id") or "").strip()
        if not style_id:
            style_id = VIDEO_COPYWRITING_DEFAULT_AUTO_STYLE_ID
            auto_style_info = {
                **auto_style_info,
                "style_id": style_id,
                "style_title": auto_style_info.get("style_title") or "超级爆款2(推荐影视剧类)",
                "reason": auto_style_info.get("reason") or "未命中更具体题材风格，使用默认款2",
            }
            if isinstance(chat_context, dict):
                chat_context["video_copywriting_auto_style"] = dict(auto_style_info)
        getter = getattr(self, "get_video_copywriting_style", None)
        style = getter(style_id) if callable(getter) and style_id else None
        if not isinstance(style, dict) and style_id != VIDEO_COPYWRITING_DEFAULT_AUTO_STYLE_ID:
            style_id = VIDEO_COPYWRITING_DEFAULT_AUTO_STYLE_ID
            style = getter(style_id) if callable(getter) else None
            auto_style_info = {
                **auto_style_info,
                "style_id": style_id,
                "style_title": auto_style_info.get("style_title") or "超级爆款2(推荐影视剧类)",
                "reason": "自动风格无效，回落到默认款2",
            }
            if isinstance(chat_context, dict):
                chat_context["video_copywriting_auto_style"] = dict(auto_style_info)
        if not isinstance(style, dict):
            return None, {}
        return style, auto_style_info

    @staticmethod
    def format_explicit_video_copywriting_style_instruction(style):
        if not isinstance(style, dict):
            return ""
        title = str(style.get("title") or "").strip()
        prompt = str(style.get("prompt") or "").strip()
        if not prompt:
            return ""
        # Return the selected preset itself.  The request composer owns the
        # surrounding section label so the preset is submitted once, without
        # a second local wrapper being mistaken for another style instruction.
        parts = []
        if title:
            parts.append(f"名称：{title}")
        parts.append(prompt)
        return "\n".join(parts)

    def get_video_copywriting_style_prompt_text(
        self,
        style=None,
        user_text="",
        chat_context=None,
        auto_style_info=None,
    ):
        auto_style_info = auto_style_info if isinstance(auto_style_info, dict) else None
        if str(getattr(self, "video_copywriting_style_id", "") or "").strip():
            self.video_copywriting_style_id = ""
        selected, auto_style_info = self.resolve_auto_video_copywriting_style(user_text, chat_context)
        source_label = "系统自动选择"
        if not selected:
            return ""
        if isinstance(style, dict):
            selected_id = str(selected.get("id") or "").strip()
            supplied_id = str(style.get("id") or "").strip()
            if supplied_id != selected_id:
                return ""
        instruction = self.format_explicit_video_copywriting_style_instruction(selected)
        if not instruction:
            return ""
        prefix = [f"来源：{source_label}。"]
        if source_label == "系统自动选择":
            reason = str((auto_style_info or {}).get("reason") or "").strip()
            if reason:
                prefix.append(f"选择原因：{reason}")
        return "\n".join(prefix + [instruction]).strip()

    def build_jiying_commentary_style_instruction(self, user_text="", chat_context=None):
        return self.get_video_copywriting_style_prompt_text(user_text=user_text, chat_context=chat_context)

    def get_ai_script_compliance_rule(self):
        return (
            "平台合规表达：除必须原样保留的 [角色名] 原声对白外，AI 新写的解说、开头和结尾都要主动避开违禁词、敏感词、平台高风险直白词和过露骨表达；"
            "不改变剧情事实，遇到风险词就改成同义词、口语化替代、网络热词、谐音或更委婉说法，保证口播自然、能过审、不生硬。"
        )

    def get_video_copywriting_natural_speech_rule(self):
        return (
            "真人口播表达：禁止把识别到的画面动作写成清单式顿号堆词，"
            "例如“夜店，开灯、关音乐、查身份证”“她每天烂醉、胡来、情绪反复”这类写法不能出现在成稿里。"
            "必须改成有主语、有动作、有因果的自然句，例如“警方冲进夜店后，先让人开灯停音乐，再挨个核对身份。”"
            "多个动作必须串成动作链和结果，不要像拉片记录、剪辑提纲或关键词列表。"
        )

    def get_video_copywriting_scene_reconstruction_rule(self):
        return (
            "电影解说画面感：把完整写作证据当成连续场景证据，不要只提炼成“谁做了什么”的剧情摘要。"
            "哪些场景需要环境、人物状态、道具、动作链、对白影响或后果，由它们是否帮助观众看懂当前故事决定；"
            "有的场景靠动作展开，有的靠对白与沉默，有的要跨场回看证据，不能给每个剧情节点机械配置相同数量的画面元素。"
            "所选故事线的进入、关系或风险变化、关键转折和范围内结果要有足够可配画面的证据，但不强制固定场景清单。"
            "证据里出现衣着、位置、表情、站位等普通视觉标签时，只把它们当剪辑画面锚点，不要原样写进正文；"
            "只有道具、地点、电话、车辆、房间陈设、人物状态会推动剧情、帮助观众理解因果或方便配画面时，才自然吸收到正文；"
            "不要把“角色在某个空间里连续做了几步动作”压成一句概括。"
            "写法上要先让观众看见场面，再推进因果：在哪里、谁处在什么状态、他/她做了什么、这一步让局面怎么变。"
        )

    def get_video_copywriting_story_weight_rule(self):
        return (
            "剧情精略分配：先看当前叙事范围内哪些事实决定了起因、选择、变化、转折和结果，再决定哪里展开。"
            "能改变人物目标、关系、风险、信息判断或最终结果的剧情要讲清；"
            "赶路、换地点、重复打斗、无新增信息的动作和寒暄可以合并。"
            "不要按固定幕数、场景数或段落比例分配篇幅，也不要把每个证据点都改写一遍。"
            "删掉低信息画面后，要把篇幅还给当前故事线真正需要的因果、人物选择、关系变化和直接后果，不能把闭环故事压成梗概。"
        )

    def get_video_copywriting_creative_freedom_rule(self):
        return (
            "创作自由边界：完整识别证据是事实素材库，不是逐条转写提纲、桶目录或固定剧情模板。"
            "模型可以在用户本次提示词和当前生效的风格内自由选择入戏方式、叙述口吻、段落、追问、转场、个人反应和收尾口感。"
            "证据只限制事实、人物关系、时间线边界、范围内结果和可引用对白真实性。"
            "不编造事实、不改写范围内结果、不编台词；用户字数只作篇幅参考，比例与安全边界按当前质量合同执行，其余表达由模型自行完成。"
        )

    def get_video_copywriting_narrative_scope_rule(self):
        return (
            "【视频识别组件叙事范围合同】"
            "写作前先判断用户这次究竟要讲什么范围，不能把电影解说自动等同于整部电影主线。"
            "允许的讲法包括整片主线、某条支线、人物线、关系线、主线加支线、围绕一个事件的专题线，以及按时间顺序直线讲解；"
            "这些只是可能性，不是封闭分类，素材出现更合适的范围时可以自行识别。"
            "用户明确指定范围时严格服从；用户未指定且证据覆盖整片时，默认选择能承载核心冲突的完整主线，"
            "证据只覆盖片段时则以当前片段中能够成立的故事线为边界，禁止用模型记忆补全片外剧情。"
            "完整性只对本次选中的叙事范围负责：必须交代这条线怎样发生、人物为什么进入、经过哪些关键变化、冲突怎样升级、最后落到什么结果。"
            "单讲支线不必把无关主线全部补进来，但主线与支线发生因果交叉的节点不能省；主线加支线时，两条线都要交代各自结果以及交汇带来的影响。"
            "直线讲解只是叙事顺序，不代表可以从第一幕机械讲到片尾，也不代表可以中途截断；仍须先确定讲的是哪条线，再把这条线讲闭环。"
            "只有用户明确要求分集、上中下集、片段截止或集尾悬念时，才允许停在指定边界；此时也要收住本集已经发生的直接后果，不能半句断在动作中间。"
        )

    def get_video_copywriting_open_increment_reasoning_rule(self):
        return build_increment_trigger_contract(
            "视频识别组件",
            target_ratio="用户本轮要求的比例；用户没给比例时不设默认值",
            evidence_label="当前视频证据、对白证据、剧情骨架和用户本轮要求",
        )

    def get_video_copywriting_legacy_rule_priority(self):
        return (
            "【本组件规则优先级】当前用户要求、当前视频证据和本组件新版叙事范围/开放增量合同优先。"
            "系统自动选择的当前风格预设作为创作参考；本地不把风格预设当固定剧情模板。"
            "旧版 Skill、历史学习稿和旧提示词中的五幕分配、固定节点、固定增量处数、固定间隔、固定句长、固定开头结尾只作低权重参考；"
            "凡是与当前范围、证据或新版合同冲突，一律忽略。事实安全、对白/增量指标、平台合规和输出格式仍是硬约束；用户字数只作参考和统计。"
        )

    def get_video_copywriting_feedback_learning_rule(self):
        return (
            "用户反馈学习：如果历史对话或数据反馈里出现“太粗、太啰嗦、不像电影解说、缺细节、对白太散、开头不对、"
            "一笔带过、不好剪辑”等评价，本轮要把它当成写作反馈使用。"
            "这些反馈只作为模型理解用户偏好的参考，不转换成固定开头、固定分行、固定比例或固定段落模板；"
            "不要在正文里解释“根据反馈”。"
        )

    def get_video_copywriting_opening_entry_rule(self):
        return (
            "开篇入戏规则：开头完全服从用户本轮提示词；用户没有明确要求钩子、冷开场、对白开头、第一场戏或其他固定开篇时，"
            "本地不规定第一句怎么写。模型可基于当前证据自行选择最自然的开头，但不能编造事实或台词，不能提前说破后文才揭开的答案。"
        )

    def get_video_copywriting_dialogue_chronology_rule(self):
        return (
            "对白时间线：用户明确要求爆款对白、高光台词、原声钩子、原片开头或台词开头时，可以把全片最有亮点的一组真实对白提前做开头钩子。"
            "用户没有要求对白钩子时，不要为了凑比例把后面剧情的台词提前拿到开头。"
            "即使用户要求高光对白钩子，也不能默认把凶手、真实身份、幕后操盘、死亡反转、最终结局或终局动机提前说破；客户明确要求剧透/先说结局时才允许。"
            "每句 [角色名]台词 必须贴在它真实发生的剧情节点附近，前后解说要先交代说话场景和人物状态，不能用未来对白打乱时间线。"
            "开头对白必须来自当前电影真实证据；可以是第一场对白，也可以是用户要求的全片高光对白。"
        )

    def get_video_copywriting_spoiler_guard_rule(self):
        return (
            "反剧透顺序：默认像学习稿一样按影片真实剧情顺序讲，少剧透、慢揭示。"
            "当前时间点之前只能讲观众此刻能知道的事实、角色此刻的判断、误会、风险和悬念；"
            "后文才揭示的凶手、真实身份、幕后操盘、替身、死亡反转、结局命运、终局动机和最终答案，必须等到影片实际揭示处再写。"
            "前半段可以埋问题，例如“这句话后面会反咬回来”“这里藏着一个麻烦”，但不能直接把答案说出来，也不能用“幕后黑手已经出现、幕后操盘手就在暗处、真正的幕后已经露面、真正凶手就在身边、这一切都是某人操盘”这种未来答案式旁白。"
            "用户明确说要剧透、提前揭晓、先说结局、开头说真相时，才允许突破这条规则。"
        )

    def get_video_copywriting_dialogue_drama_rule(self):
        return (
            "对白使用规则：用户没有明确要求对白、原声、原片占比或台词格式时，本地不强制插入 [角色名]台词，也不禁止模型自然使用。"
            "如果一场戏主要靠质问、威胁、谈判、求饶、命令、交易交锋或摊牌推进，模型可以用少量可靠同场原片台词承载冲突；"
            "不设固定对白数量、固定比例或固定行数，没有把握逐字命中证据时就转成旁白含义。"
            "同一场对白要按原片实际交锋自然成组，不要按固定行数裁切，也不要为了凑原片占比把多场不同时间线对白集中堆到正文开头。"
            "对白格式固定为[角色名]台词，方括号后直接接台词，不加冒号、不加空格、不写“台词/对白”。"
            "对白行只能放原片人物说出口的话，不能在角色名后添加(哽咽)、（哭腔）、低声说、怒吼、动作或情绪标注；这些状态只能写在普通解说里。"
        )

    def build_video_copywriting_long_style_rules(self, chat_context):
        context = chat_context if isinstance(chat_context, dict) else {}
        style_instruction = context.get("style_instruction") or self.build_jiying_commentary_style_instruction()
        dialogue_role_rule = getattr(self, "get_video_copywriting_dialogue_role_name_rule", lambda: "")()
        dialogue_forward_rule = getattr(self, "get_video_copywriting_dialogue_forward_rule", lambda: "")()
        hard_rules = [
            "只输出可直接口播的影视解说正文，不要标题、目录、分析说明、创作过程或寒暄。",
            self.get_video_copywriting_narrative_scope_rule(),
            self.get_video_copywriting_creative_freedom_rule(),
            "事实、人物关系、剧情顺序、范围内结果和原片对白只能来自当前证据；不得用模型记忆补写证据范围外剧情。",
            "用户明确给出字数时，按去掉换行和空白后的正文字符执行；字数与细节冲突时保住因果、选择、转折和范围内结果，删低信息重复，不扩写无关剧情。",
            self.get_ai_script_compliance_rule(),
            self.get_video_copywriting_natural_speech_rule(),
            self.get_video_copywriting_scene_reconstruction_rule(),
            self.get_video_copywriting_story_weight_rule(),
            self.get_video_copywriting_opening_entry_rule(),
            self.get_video_copywriting_dialogue_chronology_rule(),
            self.get_video_copywriting_dialogue_drama_rule(),
            dialogue_role_rule,
            dialogue_forward_rule,
            self.get_video_copywriting_spoiler_guard_rule(),
            self.get_video_copywriting_open_increment_reasoning_rule(),
            self.get_video_copywriting_feedback_learning_rule(),
            self.get_video_copywriting_legacy_rule_priority(),
        ]
        parts = [
            "写作硬规则：\n" + "\n".join(
                f"{index}. {rule}" for index, rule in enumerate(hard_rules, 1) if str(rule or "").strip()
            ),
            style_instruction,
        ]
        optional_blocks = (
            ("format_movie_rating_context_for_prompt", (context.get("rating_context"),), {}),
            ("format_video_copywriting_prewrite_review_for_prompt", (context.get("role_review_context"),), {}),
            ("build_video_copywriting_style_memory_instruction", (), {}),
            ("build_data_feedback_instruction", (), {"mode": "video_copywriting"}),
        )
        for method_name, arguments, keywords in optional_blocks:
            method = getattr(self, method_name, None)
            if not callable(method):
                continue
            block = method(*arguments, **keywords)
            if str(block or "").strip():
                parts.append(block)
        public_learning = getattr(self, "build_public_learning_generation_guidance", None)
        if callable(public_learning):
            try:
                block = public_learning(
                    "video_copywriting",
                    source_text=str(
                        context.get("writing_evidence_reference")
                        or context.get("video_content_reference")
                        or context.get("recognized_text")
                        or ""
                    ),
                    payload=context,
                    max_chars=1000,
                )
            except Exception as error:
                block = ""
                logger = getattr(self, "append_backend_log", None)
                if callable(logger):
                    logger(f"公共学习生成指导加载失败：{error}", level="WARN")
            if str(block or "").strip():
                parts.append(block)
        return "\n\n".join(str(part).strip() for part in parts if str(part or "").strip())
