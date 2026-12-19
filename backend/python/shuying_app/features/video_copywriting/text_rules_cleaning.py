# -*- coding: utf-8 -*-
"""Video copywriting text cleanup helpers."""

from __future__ import annotations

import re

from shuying_app.features.video_copywriting.generation_targets import (
    split_video_copywriting_dialogue_role_line,
)

def configure_text_rules_cleaning_dependencies(**deps):
    _ = deps


class VideoCopywritingTextRulesCleaningMixin:
    def normalize_video_copywriting_dialogue_line_markup(self, text):
        current = str(text or "").strip()
        if not current:
            return ""
        performance_words = (
            "哽咽", "哽住", "哭腔", "带哭腔", "抽泣", "哭泣", "啜泣", "含泪", "流泪",
            "低声", "小声", "轻声", "压低声音", "低沉", "柔声", "喃喃", "颤声", "颤抖", "喘息", "低声喘",
            "冷笑", "苦笑", "笑", "怒吼", "吼", "喊", "大喊", "尖叫",
            "沉默", "停顿", "叹气", "叹息", "迟疑", "犹豫", "激动",
            "愤怒", "生气", "害怕", "恐惧", "慌张", "崩溃", "无奈",
            "画外", "继续", "反问", "逼问", "质疑", "辩解", "语气讥讽", "语气转冷",
        )
        performance_pattern = "|".join(re.escape(word) for word in performance_words)
        bracket_note = rf"[（(]\s*(?:{performance_pattern})\s*[）)]"
        speech_verb = r"(?:地)?(?:说|问|喊|吼|叫|回答|回应|开口|哭|笑)?"

        def clean_line(raw_line):
            line = str(raw_line or "").strip()
            wrapped_with_backticks = line.startswith("`") and line.endswith("`") and len(line) > 2
            if wrapped_with_backticks:
                line = line[1:-1].strip()
            if not line or not self.is_video_copywriting_dialogue_line(line):
                return f"`{line}`" if wrapped_with_backticks and line else line
            line = re.sub(
                rf"^\[([^\]\n（）()：:，,。；;!?！？]{{1,30}})\s*{bracket_note}\]\s*[:：]?\s*",
                r"[\1]",
                line,
            )
            line = re.sub(
                rf"^(\[[^\]\n]{{1,40}}\])\s*(?:{bracket_note}\s*)+[:：]?\s*",
                r"\1",
                line,
            )
            line = re.sub(
                rf"^(\[[^\]\n]{{1,40}}\])\s*(?:{performance_pattern}){speech_verb}\s*[:：]\s*",
                r"\1",
                line,
            )
            line = re.sub(
                rf"^(\[[^\]\n]{{1,40}}\])\s*[（(]\s*(?:{performance_pattern})\s*[）)]\s*[:：]\s*",
                r"\1",
                line,
            )
            line = re.sub(r"^(\[[^\]\n]{1,40}\])\s*(?:台词|对白)\s*[:：]\s*", r"\1", line)
            line = re.sub(r"^(\[[^\]\n]{1,40}\])\s*[:：]\s*", r"\1", line)
            return f"`{line}`" if wrapped_with_backticks and line else line

        return "\n".join(clean_line(line) for line in current.splitlines()).strip()

    def is_video_copywriting_internal_bracket_label_name(self, label):
        compact = re.sub(r"\s+", "", str(label or ""))
        if not compact:
            return False
        internal_tokens = (
            "增量",
            "逻辑",
            "动机",
            "镜头",
            "导演",
            "伏笔",
            "分析",
            "解说",
            "旁白",
            "情绪",
            "节奏",
            "结构",
            "标题",
            "潜台词",
            "立场",
            "关系变化",
            "因果",
            "人物动机",
            "人物心理",
            "动作后果",
            "选择代价",
            "局势",
            "利害关系",
            "风险",
            "后台",
            "证据",
            "素材",
            "写作",
            "剧情骨架",
            "细节轨",
            "内部",
        )
        if any(token in compact for token in internal_tokens):
            return True
        return bool(re.search(r"[/／、|].*(?:变化|风险|动机|后果|代价|反差|解释|压力)", compact))

    def is_video_copywriting_customer_increment_label_name(self, label):
        compact = re.sub(r"\s+", "", str(label or ""))
        if not compact:
            return False
        if re.search(r"增量(?:判断|占比|统计|说明|审查)", compact):
            return False
        if "增量" in compact:
            return True
        return bool(
            re.search(
                r"^(?:逻辑分析|动机分析|镜头语言|导演(?:意图|分析|解读|为什么这么做)?|伏笔解读|"
                r"个人拆解|人物心理|人物内心|剧情以外信息|电影剧情以外信息|"
                r"电影剧情以外的信息|信息补充|信息分析|现实补充|现实分析|"
                r"主题解读|内核解读|象征解读|隐喻解读|情绪解读|影评感悟)$",
                compact,
            )
        )

    def should_preserve_video_copywriting_increment_labels(self, user_text=""):
        compact = re.sub(r"\s+", "", str(user_text or ""))
        if not compact:
            return False
        if re.search(
            r"(?:不要|不用|禁止|不能|去掉|删除|清理|清除).{0,18}"
            r"(?:增量标签|增量标记|\[[^\]]*增量[^\]]*\]|\[增量类型\])|"
            r"(?:增量标签|增量标记|\[[^\]]*增量[^\]]*\]|\[增量类型\]).{0,18}"
            r"(?:不要|不用|禁止|不能|去掉|删除|清理|清除)",
            compact,
        ):
            return False
        if "[增量类型]" in compact or re.search(r"增量.{0,24}(?:标记位置|标记|标签|输出|保留)", compact):
            return True
        explicit_preserve_increment = bool(
            re.search(
                r"(?:最终输出|最终成稿|成稿|口播稿|导出|交付).{0,24}"
                r"(?:必须|需要|要|保留|带上|显示|输出).{0,24}"
                r"(?:增量标签|增量标记|\[[^\]]*增量[^\]]*\]|\[增量类型\])|"
                r"(?:不要|不能|禁止).{0,12}(?:删除|去掉|清理|清除).{0,12}(?:增量标签|增量标记|\[[^\]]*增量[^\]]*\])|"
                r"(?:输出时|最终|成稿|口播稿|导出|交付|必须|需要|要).{0,24}(?:\[[^\]]*增量[^\]]*\]|\[增量类型\]|增量标签|增量标记|标记位置)|"
                r"(?:\[[^\]]*增量[^\]]*\]|\[增量类型\]).{0,24}(?:标记|输出|保留|显示)|"
                r"(?:逻辑分析增量|动机分析增量|电影剧情以外的信息增量|电影剧情以外信息增量|"
                r"镜头语言增量|导演为什么这么做增量|伏笔解读增量|个人拆解分析人物心里增量|"
                r"个人拆解分析人物心理增量).{0,40}(?:标记|标签|输出时必须用|\[增量类型\])",
                compact,
            )
        )
        if explicit_preserve_increment:
            return True
        explicit_remove_increment = bool(
            re.search(
                r"(?:不要|不用|禁止|不能|去掉|删除|清理|清除).{0,18}"
                r"(?:增量标签|增量标记|\[[^\]]*增量[^\]]*\]|\[增量类型\])|"
                r"(?:增量标签|增量标记|\[[^\]]*增量[^\]]*\]|\[增量类型\]).{0,18}"
                r"(?:不要|不用|禁止|不能|去掉|删除|清理|清除)",
                compact,
            )
        )
        if explicit_remove_increment:
            return False
        if re.search(
            r"(清理标记|清除标题|清除.*?标记|只保留对白|"
            r"(?:最终输出|最终成稿|成稿|口播稿|导出|交付).{0,18}(?:清理|清除|去掉|删除).{0,18}(?:标记|标签))",
            compact,
        ):
            return False
        return False

    def match_video_copywriting_internal_bracket_label_line(self, line):
        match = re.match(r"^\s*\[([^\]\n]{1,40})\]\s*(.*?)\s*$", str(line or "").strip())
        if not match:
            return None
        if not self.is_video_copywriting_internal_bracket_label_name(match.group(1)):
            return None
        return match

    def is_video_copywriting_dialogue_line(self, line):
        line = str(line or "").strip()
        split = split_video_copywriting_dialogue_role_line(line)
        if not split:
            return False
        role, body = split
        if not body:
            return False
        return not self.is_video_copywriting_internal_bracket_label_name(role)


    def clean_video_copywriting_forbidden_screen_phrases(self, text):
        text = str(text or "").strip()
        if not text:
            return ""
        credit_roll_patterns = (
            r"(?:黑色背景|字幕|画面).{0,24}(?:字幕|名单|版权|声明).{0,24}(?:滚动|展示|列出|呈现)",
            r"(?:字幕|名单).{0,24}(?:工作人员|主创|后期|技术支持|发行|出品|版权|法律|品牌支持|合作机构)",
            r"(?:工作人员|主创人员|后期人员|发行方|出品公司|版权声明|法律条文|品牌支持|合作机构).{0,24}(?:名单|字幕|滚动|展示)",
            r"(?:字幕不断滚动|字幕持续滚动|字幕排版整齐|片尾字幕|职员表)",
        )
        output_lines = []
        removed_credit_lines = 0
        for raw_line in text.splitlines():
            line = str(raw_line or "").strip()
            if not line:
                continue
            compact = re.sub(r"\s+", "", line)
            if (
                not self.is_video_copywriting_dialogue_line(line)
                and any(re.search(pattern, compact) for pattern in credit_roll_patterns)
            ):
                removed_credit_lines += 1
                continue
            output_lines.append(line)
        if removed_credit_lines:
            text = "\n".join(output_lines).strip()
            try:
                self.append_backend_log(f"已清理 {removed_credit_lines} 行滚动字幕/名单类画面噪声，避免进入文案。", level="WARN")
            except Exception:
                pass
            if not text:
                return ""
        replacements = [
            (r"(?:紧接着|随后|接着)?\s*(?:画面|屏幕|字幕|镜头)\s*(?:上)?\s*(?:打出|显示|出现|给出|弹出|写着|标出)\s*(?:了|出)?\s*(\d{4})\s*(?:年)?", r"故事发生在\1年"),
            (r"(?:紧接着|随后|接着)?\s*(?:画面|屏幕|字幕|镜头)\s*(?:上)?\s*(?:打出|显示|出现|给出|弹出|写着|标出)\s*(?:了|出)?\s*([一二三四五六七八九零〇]{4})\s*(?:年)?", r"故事发生在\1年"),
            (r"(?:紧接着|随后|接着)?\s*(?:画面|屏幕|字幕|镜头)\s*(?:上)?\s*(?:打出|显示|出现|给出|弹出|写着|标出)\s*(?:了|出)?\s*“([^”]{1,18})”", r"\1"),
            (r"(?:紧接着|随后|接着)?\s*(?:画面|屏幕|字幕|镜头)\s*(?:上)?\s*(?:打出|显示|出现|给出|弹出|写着|标出)\s*(?:了|出)?\s*《([^》]{1,18})》", r"\1"),
            (r"(?:紧接着|随后|接着)?\s*(?:画面|屏幕|字幕|镜头)\s*(?:上)?\s*(?:打出|显示|出现|给出|弹出|写着|标出)\s*(?:了|出)?\s*([^。！？!?，,；;\n]{1,18})", r"\1"),
            (r"(?:画面|屏幕|字幕|镜头)\s*(?:切到|给到|扫到|停在)\s*(?:一行)?\s*(?:文字|字幕|年份|日期|片名)", "故事继续推进"),
            (r"(?:紧接着|随后|接着)?\s*(?:画面|屏幕|字幕|镜头)\s*(?:中|里|上)?\s*(?:出现|浮现|显示)\s*(?:了|出)?\s*(?:一行)?\s*(?:字|文字|字幕|年份|日期|片名)", "故事继续推进"),
        ]
        for pattern, replacement in replacements:
            text = re.sub(pattern, replacement, text)
        text = re.sub(r"故事发生在(\d{4})年", lambda m: f"故事发生在{self.number_to_chinese_voiceover(m.group(1), year=True)}年", text)
        text = re.sub(r"\s+", " ", text) if "\n" not in text else "\n".join(line.strip() for line in text.splitlines())
        return text.strip()




    def count_video_copywriting_original_dialogue_chars(self, text):
        total = 0
        for raw_line in str(text or "").splitlines():
            line = str(raw_line or "").strip()
            if not self.is_video_copywriting_dialogue_line(line):
                continue
            split = split_video_copywriting_dialogue_role_line(line)
            body = split[1] if split else line
            total += self.count_video_copywriting_script_chars(body)
        return total

    def calculate_video_copywriting_original_dialogue_ratio(self, text):
        total_chars = max(self.count_video_copywriting_script_chars(text), 1)
        dialogue_chars = self.count_video_copywriting_original_dialogue_chars(text)
        return dialogue_chars / total_chars * 100.0
