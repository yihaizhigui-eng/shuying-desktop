# -*- coding: utf-8 -*-
"""Video copywriting original-ratio and style prompt helpers."""

from __future__ import annotations

import re

JIYING_DEFAULT_COMMENTARY_REQUIREMENT = ""
VIDEO_COPYWRITING_ORIGINAL_RATIO_OPTIONS = ()
VIDEO_COPYWRITING_ORIGINAL_RATIO_TOLERANCE = 1.5
VIDEO_COPYWRITING_ORIGINAL_RATIO_STRICT_TOLERANCE = 0.5


def configure_video_copywriting_original_ratio_prompts_dependencies(**deps):
    global JIYING_DEFAULT_COMMENTARY_REQUIREMENT, VIDEO_COPYWRITING_ORIGINAL_RATIO_OPTIONS, VIDEO_COPYWRITING_ORIGINAL_RATIO_TOLERANCE
    JIYING_DEFAULT_COMMENTARY_REQUIREMENT = deps.get("JIYING_DEFAULT_COMMENTARY_REQUIREMENT", JIYING_DEFAULT_COMMENTARY_REQUIREMENT)
    VIDEO_COPYWRITING_ORIGINAL_RATIO_OPTIONS = deps.get("VIDEO_COPYWRITING_ORIGINAL_RATIO_OPTIONS", VIDEO_COPYWRITING_ORIGINAL_RATIO_OPTIONS)
    VIDEO_COPYWRITING_ORIGINAL_RATIO_TOLERANCE = deps.get("VIDEO_COPYWRITING_ORIGINAL_RATIO_TOLERANCE", VIDEO_COPYWRITING_ORIGINAL_RATIO_TOLERANCE)

class VideoCopywritingOriginalRatioPromptsMixin:
    def build_video_copywriting_original_ratio_requirement(
        self,
        *,
        source,
        target,
        lower=None,
        upper=None,
        label="",
        raw="",
        strict=True,
    ):
        try:
            target_value = float(target)
        except (TypeError, ValueError):
            return {}
        tolerance = VIDEO_COPYWRITING_ORIGINAL_RATIO_STRICT_TOLERANCE
        if lower is None:
            lower = target_value - tolerance
        if upper is None:
            upper = target_value + tolerance
        try:
            lower_value = float(lower)
            upper_value = float(upper)
        except (TypeError, ValueError):
            return {}
        lower_value, upper_value = sorted((lower_value, upper_value))
        lower_value = max(0.0, lower_value)
        upper_value = min(30.0, upper_value)
        target_value = max(lower_value, min(float(target_value), upper_value))
        label = str(label or "").strip() or f"{target_value:g}%"
        return {
            "source": source,
            "target": target_value,
            "lower": lower_value,
            "upper": upper_value,
            "label": label,
            "raw": str(raw or ""),
            "strict": bool(strict),
            "tolerance": tolerance,
        }


    def parse_video_copywriting_original_ratio_requirement(self, text):
        text = str(text or "").strip()
        if not text:
            return {}
        number = r"\d+(?:\.\d+)?|[零一二两三四五六七八九十百千万]+"
        keywords = r"(?:原片(?:对白)?|原声(?:对白)?|电影原声|对白|台词|角色名台词)"
        ratio_words = r"(?:占比|比例|百分比|控制|目标|上限|下限|范围|不超过|最多|至少|约|左右)"

        def parse_local_chinese_number(raw):
            raw = str(raw or "").strip()
            if not raw:
                return None
            digit_map = {
                "零": 0,
                "〇": 0,
                "一": 1,
                "二": 2,
                "两": 2,
                "三": 3,
                "四": 4,
                "五": 5,
                "六": 6,
                "七": 7,
                "八": 8,
                "九": 9,
            }
            if raw in digit_map:
                return float(digit_map[raw])
            if re.fullmatch(r"[一二两三四五六七八九]?十[一二两三四五六七八九]?", raw):
                left, _, right = raw.partition("十")
                value = (digit_map.get(left, 1) if left else 1) * 10
                if right:
                    value += digit_map.get(right, 0)
                return float(value)
            return None

        def parse_number(raw):
            raw = str(raw or "").strip()
            if not raw:
                return None
            try:
                if hasattr(self, "parse_video_copywriting_count_number"):
                    return float(self.parse_video_copywriting_count_number(raw))
            except Exception:
                pass
            try:
                return float(raw)
            except Exception:
                return parse_local_chinese_number(raw)

        def clamp(value):
            if value is None:
                return None
            return max(0.0, min(float(value), 20.0))

        def relaxed_lower_bound(value):
            value = clamp(value)
            if value is None or value <= 0:
                return 0.0
            # "宁缺毋滥" forbids fake/filler dialogue; it does not relax the
            # user's requested dialogue-ratio floor.
            return value

        compact_text = re.sub(r"\s+", "", text[:1600])
        fast_patterns = (
            rf"(?:原片(?:对白)?|原声(?:对白)?|电影原声|对白|台词|角色名台词)"
            rf"[^。\n\r；;!?！？]{{0,18}}?"
            rf"(?:占比|比例|百分比|控制|控制在|目标|约|左右|尽量)?"
            rf"[^。\n\r；;!?！？]{{0,10}}?"
            rf"(?:百分之\s*)?(?P<num>{number})\s*(?P<mark>%|％)?",
            rf"(?:百分之\s*)?(?P<num>{number})\s*(?P<mark>%|％)"
            rf"[^。\n\r；;!?！？]{{0,18}}?"
            rf"(?:原片(?:对白)?|原声(?:对白)?|电影原声|对白|台词|角色名台词)",
        )
        for pattern in fast_patterns:
            match = re.search(pattern, compact_text)
            if not match:
                continue
            value = clamp(parse_number(match.group("num")))
            if value is None:
                continue
            return self.build_video_copywriting_original_ratio_requirement(
                source="prompt",
                target=value,
                lower=max(0.0, value - 0.5),
                upper=min(20.0, value + 0.5),
                label=f"{value:g}%",
                raw=match.group(0),
                strict=True,
            )

        def is_structural_percent_clause(sentence):
            sentence = str(sentence or "")
            if not re.search(r"(第一幕|第二幕|第三幕|第四幕|第五幕|五幕|幕分配|建置|蓄力|升级|高潮|收束)", sentence):
                return False
            return not re.search(
                r"(原声|原片|对白|台词).{0,8}(占比|比例|百分比)|(?:占比|比例|百分比).{0,8}(原声|原片|对白|台词)",
                sentence,
            )

        clauses = []
        for sentence in re.split(r"[\r\n。！？!?；;]", text):
            sentence = str(sentence or "").strip()
            if not sentence or not re.search(keywords, sentence):
                continue
            if is_structural_percent_clause(sentence):
                continue
            if not re.search(ratio_words + r"|%|％|百分之", sentence):
                continue
            if re.search(r"(字数|字符|分钟|秒|句|行)", sentence) and not re.search(r"(占比|比例|百分比|%|％|百分之)", sentence):
                continue
            clauses.append(sentence[:180])

        range_pattern = re.compile(
            rf"(?:百分之\s*)?(?P<left>{number})\s*(?P<left_mark>%|％)?\s*"
            rf"(?:-|~|—|到|至)\s*"
            rf"(?:百分之\s*)?(?P<right>{number})\s*(?P<right_mark>%|％)?"
        )
        single_pattern = re.compile(rf"(?:百分之\s*)?(?P<num>{number})\s*(?P<mark>%|％)?")

        for clause in clauses:
            for match in range_pattern.finditer(clause):
                tail = clause[match.end() : match.end() + 4]
                has_percent = bool(
                    match.group("left_mark")
                    or match.group("right_mark")
                    or "百分之" in match.group(0)
                    or re.search(r"[%％]", tail)
                    or re.search(r"(占比|比例|百分比)", clause)
                )
                if not has_percent or re.search(r"(字|字符|分钟|秒|句|行)", tail):
                    continue
                left = clamp(parse_number(match.group("left")))
                right = clamp(parse_number(match.group("right")))
                if left is None or right is None:
                    continue
                lower, upper = sorted((left, right))
                return self.build_video_copywriting_original_ratio_requirement(
                    source="prompt",
                    target=(lower + upper) / 2.0,
                    lower=lower,
                    upper=upper,
                    label=f"{lower:g}%-{upper:g}%",
                    raw=match.group(0),
                    strict=True,
                )
            for match in single_pattern.finditer(clause):
                tail = clause[match.end() : match.end() + 4]
                has_percent = bool(
                    match.group("mark")
                    or "百分之" in match.group(0)
                    or re.search(r"(占比|比例|百分比)", clause)
                )
                if not has_percent or re.search(r"(字|字符|分钟|秒|句|行)", tail):
                    continue
                value = clamp(parse_number(match.group("num")))
                if value is None:
                    continue
                nearby_tail = clause[match.end() : match.end() + 56]
                extended_match = re.search(
                    rf"(?:[（(，,、\s]|[^。\n\r]{{0,8}})*"
                    rf"(?:对峙|冲突|密集|最多|最高|上限|可达|可以到|不超过|不高于|以内)"
                    rf"[^。\n\r]{{0,18}}?"
                    rf"(?:百分之\s*)?(?P<num>{number})\s*(?P<mark>%|％)?",
                    nearby_tail,
                )
                if extended_match and (
                    extended_match.group("mark")
                    or "百分之" in extended_match.group(0)
                    or re.search(r"(占比|比例|百分比|%|％|百分之)", clause)
                ):
                    extended = clamp(parse_number(extended_match.group("num")))
                    if extended is not None and extended > value:
                        cautious = bool(re.search(r"(宁缺毋滥|宁可少|宁愿少|不硬塞|不强塞)", clause))
                        lower = relaxed_lower_bound(value) if cautious else max(0.0, value - 0.5)
                        return self.build_video_copywriting_original_ratio_requirement(
                            source="prompt",
                            target=value,
                            lower=lower,
                            upper=extended,
                            label=f"{value:g}%-{extended:g}%",
                            raw=clause,
                            strict=not bool(re.search(r"(宁缺毋滥|宁可少|宁愿少|不硬塞|不强塞)", clause)),
                        )
                if re.search(r"(不超过|最多|上限|以内|以下)", clause):
                    lower, upper = 0.0, value
                    target = value
                    strict = False
                elif re.search(r"(宁缺毋滥|宁可少|宁愿少|不硬塞|不强塞)", clause):
                    lower, upper = relaxed_lower_bound(value), value
                    target = value
                    strict = False
                elif re.search(r"(至少|不低于|下限|以上)", clause):
                    lower, upper = value, 20.0
                    target = value
                    strict = False
                else:
                    lower, upper = None, None
                    target = value
                    strict = True
                return self.build_video_copywriting_original_ratio_requirement(
                    source="prompt",
                    target=target,
                    lower=lower,
                    upper=upper,
                    label=f"{value:g}%",
                    raw=match.group(0),
                    strict=strict,
                )
        return {}

    def get_video_copywriting_effective_original_ratio_requirement(self, user_text="", chat_context=None):
        prompt_requirement = self.parse_video_copywriting_original_ratio_requirement(user_text)
        if prompt_requirement:
            requirement = prompt_requirement
        elif isinstance(chat_context, dict) and isinstance(chat_context.get("original_ratio_requirement"), dict):
            inherited_requirement = dict(chat_context.get("original_ratio_requirement") or {})
            if inherited_requirement.get("target") is not None:
                requirement = inherited_requirement
            else:
                requirement = {}
        else:
            percent = self.get_video_copywriting_original_ratio_percent()
            if percent is None:
                return {}
            percent = float(percent)
            requirement = self.build_video_copywriting_original_ratio_requirement(
                source="button",
                target=percent,
                label=f"{percent:g}%",
                raw="",
                strict=True,
            )
        if isinstance(chat_context, dict):
            chat_context["original_ratio_requirement"] = dict(requirement)
        return requirement


    def get_video_copywriting_original_ratio_percent(self):
        ratio_var = getattr(self, "video_copywriting_original_ratio_var", None)
        if ratio_var is None or not hasattr(ratio_var, "get"):
            return None
        label = str(ratio_var.get() or "").strip()
        match = re.search(r"(\d+)", label)
        if not match:
            return None
        value = int(match.group(1))
        allowed = []
        for option in VIDEO_COPYWRITING_ORIGINAL_RATIO_OPTIONS:
            option_match = re.search(r"(\d+)", str(option or ""))
            if option_match:
                allowed.append(int(option_match.group(1)))
        if allowed and value not in allowed:
            return None
        if not allowed and (value < 10 or value > 30 or value % 5 != 0):
            return None
        return max(10, min(value, 30))


    def get_video_copywriting_original_ratio_prompt_text(self, user_text="", chat_context=None):
        requirement = self.get_video_copywriting_effective_original_ratio_requirement(user_text, chat_context)
        if not requirement:
            self.video_copywriting_current_original_ratio_requirement = {}
            if isinstance(chat_context, dict):
                chat_context["original_ratio_requirement"] = {}
            return (
                "用户没有明确要求原片/原声/对白占比，也没有选择界面原片占比时，本地不默认任何对白比例。"
                "可靠对白只作为证据候选，模型必须按用户本次提示词自然决定是否使用。"
                "如需插入原片角色原声对白，只能使用已识别并校验的真实角色台词，格式为 [角色名]台词；"
                "统计字数和占比时，角色名标签只是格式，台词正文才算原片对白内容；"
                "普通剧情复述、画面解说、解说旁白和分析文字都不算原片对白，也不能改写成 [角色名]台词。"
                f"{self.get_video_copywriting_dialogue_role_name_rule()}"
                "证据不足时必须旁白转述，不能为了比例、开头或节奏编造台词、错位拼接台词、把ASR噪声写成台词。"
            )
        percent = float(requirement.get("target", 0) or 0)
        source = str(requirement.get("source") or "")
        if source == "prompt":
            source_text = "用户提示词"
        elif source == "previous_user_message":
            source_text = "同一对话上一轮用户提示词"
        elif source == "current_user_message":
            source_text = "当前用户提示词"
        else:
            source_text = "软件按钮"
        label = requirement.get("label") or f"{percent:g}%"
        lower = float(requirement.get("lower", max(0.0, percent - VIDEO_COPYWRITING_ORIGINAL_RATIO_STRICT_TOLERANCE)) or 0)
        upper = float(requirement.get("upper", min(30.0, percent + VIDEO_COPYWRITING_ORIGINAL_RATIO_STRICT_TOLERANCE)) or 30)
        if abs(lower - upper) <= 0.01:
            bounds_label = f"{lower:g}%"
        else:
            bounds_label = f"{lower:g}%-{upper:g}%"
        ratio_rule = (
            f"原片对白占比来自{source_text}，当前写作意图为 {label}，可按 {bounds_label} 附近理解。"
            "这里的原片对白指正文里的 [角色名]台词 这类真实角色台词，普通剧情复述、画面解说和旁白分析不算原片对白。"
            "统计正文总字数时 [角色名]/【角色名】 标签也计入同一个用户目标；统计原片/对白占比时只按标签后面的真实台词正文计算。"
            "如果用户提示词写了原片/原声/对白占比，以用户提示词为准；否则使用界面按钮选择。"
            "用户写“宁缺毋滥/不硬塞”时，优先保证证据可靠、剧情位置正确、同场连续成段；不要为了比例编造、错位拼接、单句碎插或把画面动作写成台词。"
        )
        low_dialogue_rule = ""
        if upper <= 10.0:
            low_dialogue_rule = (
                "当前属于低对白密度任务：像学习库稿子一样用旁白连续讲清剧情，只在关键对峙、证据反转、人物自白、情绪爆点穿插一组真实对白；"
                "每组只放同一场戏连续二到五句，高光对峙最多一组可以稍长；"
                "对白组之间必须隔着足够的剧情解说或一个完整小场景，不能对白和解说一两句一切，不能用单句[角色名]台词插针，也不能用原声对白替代剧情讲解。"
            )
        return (
            ratio_rule +
            f"当前生效原片占比是 {label}；选择越高，优先保留更多可靠原片对白段，选择越低，只保留最关键对白段。"
            "不要把比例规则原样写给用户，也不要在正文里标注“原片占比”。"
            "原片里的角色原声对白只能用 [角色名]台词 的格式插入正文，例如：[阿伟]你知道这五年我怎么过的吗。"
            "方括号里只能写角色名或明确身份，方括号后面直接接台词，不要写冒号，不要写“台词/对白”两个字。"
            f"{self.get_video_copywriting_dialogue_role_name_rule()}"
            "原片对白要服务于前后解说的情绪和剧情推进，像正式口播文案里自然插入的原声句，不要把对白整理成清单。"
            "插入原片对白时必须处理好衔接：对白前先交代人物处境、动作、冲突或悬念，让观众知道这句话为什么出现；"
            "对白后必须马上接回解说，用原因、反应、后果、转折或下一步行动把剧情继续推下去。"
            f"{low_dialogue_rule}"
            "可以像影视解说常见写法一样，用原声台词做开头钩子，再用“到底是什么原因”“这件事还得从……说起”“没过多久”“就在这时”等口播转场接回剧情，"
            "但不要机械套用这些句子，也不要让原片台词和解说断开。"
            "无论当前选择高低，都写成自然口播文案，不要把对白整理成清单。"
            "避免写“画面打出某某年份/屏幕显示某某/字幕打出某某/镜头给到文字”这类剪辑口吻；如果画面里出现年份或文字，可以直接改成剧情信息，例如“故事发生在二零零四年”。"
        )

    def get_video_copywriting_style_prompt_text(self, style=None, user_text="", chat_context=None, auto_style_info=None):
        auto_style_info = auto_style_info if isinstance(auto_style_info, dict) else None
        if style is None:
            if auto_style_info is None and hasattr(self, "choose_video_copywriting_auto_style"):
                auto_style_info = self.choose_video_copywriting_auto_style(user_text, chat_context)
            style_id = str((auto_style_info or {}).get("style_id") or "").strip()
            style = self.get_video_copywriting_style(style_id) if style_id else self.get_video_copywriting_style()
        parts = [
            "用户本次提示词和通用提示词共同组成最终写作任务；影片识别证据负责事实、人物和时间线。"
            "后台自动风格、本地风格记忆和数据反馈只补充用户没有说明的写法；如果用户要求唯美、严肃、白话、幽默、影评或其他口吻，必须以用户口吻为准。",
            JIYING_DEFAULT_COMMENTARY_REQUIREMENT.strip(),
            self.get_video_copywriting_original_ratio_prompt_text(user_text, chat_context),
        ]
        if auto_style_info and auto_style_info.get("style_id"):
            parts.append(
                f"后台自动解说风格：{auto_style_info.get('style_title') or '通用电影解说'}。"
                f"选择原因：{auto_style_info.get('reason') or '保持商业口播稳定'}。"
            )
            parts.append(
                "自动风格只影响口播节奏、入戏方式、转场衔接、画面感和情绪推进；"
                "不是本地创作模板，不规定固定开头、段落数量、对白比例或剧情结构；"
                "开头、正文推进、转场和结尾口感由模型按用户原话自行决定；"
                "完整识别资料只是事实边界，不是固定写作范围；"
                "不得改变剧情事实、人物关系、真实对白、字数、增量、原片占比、格式和结尾要求。"
            )
            if auto_style_info.get("explicit_mouthfeel"):
                parts.append(
                    "用户明确要求 IP 口吻、口癖、人设或固定口头禅时，才按用户给出的词和语气使用；"
                    "不要额外扩展新口癖，不要让口癖影响事实稳定。"
                )
            else:
                parts.append(
                    "用户没有明确要求 IP 口吻、口癖、人设或固定口头禅时，禁止启用固定口癖库，"
                    "禁止强塞“贼拉、懵圈、好家伙、完犊子、这小子”等词；只做去 AI 味、真人口播和商业解说自然化。"
                )
        if style:
            parts.append(f"当前后台口播模式：{style['title']}。")
            if style.get("description", "").strip():
                parts.append(f"风格说明：{style['description'].strip()}")
            if style.get("prompt", "").strip():
                parts.append(style["prompt"].strip())
        else:
            parts.append(
                "用户没有明确选择风格预设，本地不随机套用爆款、钩子、台前幕后或固定口播模板；"
                "不要替用户追加默认风格、钩子、口癖、结构或排版要求；"
                "按用户提示词、识别证据和模型理解自然生成可直接使用的成稿。"
            )
        return "\n".join(parts).strip()

    def build_jiying_commentary_style_instruction(self, user_text="", chat_context=None):
        auto_style_info = None
        if hasattr(self, "choose_video_copywriting_auto_style"):
            auto_style_info = self.choose_video_copywriting_auto_style(user_text, chat_context)
        style_id = str((auto_style_info or {}).get("style_id") or "").strip()
        style = self.get_video_copywriting_style(style_id) if style_id else None
        return (
            "[文案风格指令]\n"
            f"{self.get_video_copywriting_style_prompt_text(style, user_text, chat_context, auto_style_info=auto_style_info)}\n"
            "以上风格要求只作为生成辅助，不要把这段说明原样输出给用户；如果自动风格、风格记忆或数据反馈与用户本轮提示词冲突，按用户本轮提示词写。"
        )

    def build_video_copywriting_original_ratio_user_prompt_block(self, user_text="", chat_context=None):
        """Return a visible user-prompt supplement for the original-footage ratio selector."""
        prompt_requirement = self.parse_video_copywriting_original_ratio_requirement(user_text)
        if prompt_requirement:
            if isinstance(chat_context, dict):
                chat_context["original_ratio_requirement"] = dict(prompt_requirement)
            self.video_copywriting_current_original_ratio_requirement = dict(prompt_requirement)
            label = prompt_requirement.get("label") or f"{float(prompt_requirement.get('target', 0) or 0):g}%"
            lower = float(prompt_requirement.get("lower", 0) or 0)
            upper = float(prompt_requirement.get("upper", 0) or 0)
            bounds_label = label if not upper or abs(lower - upper) <= 0.01 else f"{lower:g}%-{upper:g}%"
            return (
                "【用户原片对白占比】\n"
                f"用户本次提示词已明确要求原片对白占比为 {label}，可靠对白证据足够时按 {bounds_label} 执行。"
                "这里的原片对白只统计真实角色台词，格式必须是 [角色名]台词；剧情复述、解说旁白、画面动作、作者分析都不算对白。"
                "统计时行首 [角色名]/【角色名】 只是格式标签，不算进字数；标签后的台词正文才算。"
                "只能从已识别并校验的影片对白证据中选择同场连续对白；如果可靠证据少于比例预算，优先用足可靠对白并用旁白转述不足部分，不能编造台词，不能把解说口播或剧情总结写成角色台词。"
            )
        percent = self.get_video_copywriting_original_ratio_percent()
        if percent is None:
            self.video_copywriting_current_original_ratio_requirement = {}
            return ""
        percent = float(percent)
        requirement = self.build_video_copywriting_original_ratio_requirement(
            source="button",
            target=percent,
            label=f"{percent:g}%",
            raw="",
            strict=True,
        )
        if isinstance(chat_context, dict):
            chat_context["original_ratio_requirement"] = dict(requirement)
        self.video_copywriting_current_original_ratio_requirement = dict(requirement)
        return (
            "【默认原片占比】\n"
            f"软件选择的原片占比是 {percent:g}%。如果用户本次提示词另有原片占比要求，以用户本次提示词为准。"
            "统计时行首 [角色名]/【角色名】 只是格式标签，不算进字数；标签后的台词正文才算原片对白内容。"
        )
