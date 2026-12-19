# -*- coding: utf-8 -*-
"""Wash text spacing and similarity normalization."""

from __future__ import annotations

import difflib
import html
import math
import re
import unicodedata

WASH_SIMILARITY_LIMIT = 0.50


def configure_wash_similarity_normalize_dependencies(**deps):
    global WASH_SIMILARITY_LIMIT
    if "WASH_SIMILARITY_LIMIT" in deps:
        WASH_SIMILARITY_LIMIT = deps["WASH_SIMILARITY_LIMIT"]


class WashSimilarityNormalizeMixin:
    def clean_wash_line_spacing(self, line):
        line = str(line or "").replace("\u3000", " ").strip()
        line = line.replace("**", "")
        line = re.sub(r"(?<=[\u4e00-\u9fff]) +(?=[\u4e00-\u9fff])", "", line)
        line = re.sub(r" +([，。！？；：、,.!?;])", r"\1", line)
        line = re.sub(r"([（【《「『]) +", r"\1", line)
        line = re.sub(r" +([）】》」』])", r"\1", line)
        return line

    def normalize_wash_text_spacing(self, text):
        lines = [self.clean_wash_line_spacing(line) for line in str(text or "").splitlines()]
        return "\n".join(lines).strip()

    def remove_blank_wash_lines(self, text):
        return "\n".join(line for line in self.normalize_wash_text_spacing(text).splitlines() if line.strip()).strip()

    def normalize_wash_paragraph_breaks(self, text, limit=68):
        output = []
        for raw_line in str(text or "").splitlines():
            line = self.clean_wash_line_spacing(raw_line)
            if not line:
                if output and output[-1] != "":
                    output.append("")
                continue
            if line.startswith("["):
                output.append(line)
                continue
            output.extend(self.split_wash_line_by_pause(line, limit))
        return "\n".join(output).strip()

    def normalize_wash_step_one_lines(self, source_text, result_text):
        expected = len([line for line in str(source_text or "").splitlines() if line.strip()])
        result_lines = [self.clean_wash_line_spacing(line) for line in str(result_text or "").splitlines() if line.strip()]
        if not expected or len(result_lines) == expected:
            return "\n".join(result_lines)
        return None

    def normalize_wash_similarity_text(self, text):
        text = unicodedata.normalize("NFKC", str(text or ""))
        text = html.unescape(text)
        text = re.sub(r"<[^>]+>", "", text)
        text = re.sub(r"```(?:txt|text|markdown)?|```", "", text, flags=re.IGNORECASE)
        text = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", text)
        text = re.sub(r"\[[^\]]+\]\([^)]+\)", "", text)
        text = re.sub(r"^[\s>*#\-+•·●○■□]+", "", text, flags=re.MULTILINE)
        text = re.sub(r"[*_`~|\\]+", "", text)
        text = re.sub(r"[ \t\r\n\u00a0\u1680\u180e\u2000-\u200f\u2028\u2029\u202f\u205f\u2060\ufeff\u3000]+", "", text)
        text = re.sub(r"[^\w\u4e00-\u9fff]+", "", text)
        return text.replace("_", "").lower()

    def is_wash_dialogue_line_for_similarity(self, line):
        stripped = str(line or "").strip()
        match = re.match(r"^(?:\[([^\]\r\n]+)\]|【([^】\r\n]+)】)\s*(\S.*)$", stripped)
        if not match:
            return False
        label = str(match.group(1) or match.group(2) or "").strip()
        body = str(match.group(3) or "").strip()
        if not label or not body or len(label) > 24:
            return False
        return not label.startswith(("增量", "系统", "备注", "旁白", "解说"))

    def is_wash_unlabeled_dialogue_line_for_similarity(self, line):
        """Return True for short original-dialogue fragments inside a dialogue block."""
        text = self.clean_wash_line_spacing(line)
        if not text or text.startswith("[") or text.startswith(("【", "#", "（", "(")):
            return False
        if re.search(r"[：:]", text):
            return False

        text = re.sub(r"^[\"'“”‘’「『《]+|[\"'“”‘’」』》]+$", "", text).strip()
        compact = self.normalize_wash_similarity_text(text)
        if len(compact) < 2 or len(compact) > 18:
            return False
        if re.search(r"[。；;]$", text):
            return False
        if len(re.findall(r"[，,、]", text)) > 1:
            return False

        narration_markers = (
            "镜头", "画面", "这时", "此时", "随后", "接着", "紧接着", "与此同时",
            "另一边", "另一头", "转眼", "到了", "结果", "原来", "谁知", "没想到",
            "问题来了", "好家伙", "这一下", "这波", "这事儿", "局面", "场面",
            "事情", "行动", "计划", "会议", "驻地", "房间", "门口", "墙角",
            "高层", "卫队", "人物", "角色", "故事", "剧情", "电影",
        )
        if any(marker in text for marker in narration_markers):
            return False

        narration_actor_action = (
            r"(他|她|他们|两人|众人|士兵|卫队|部下|大家|"
            r"男人|女人).{0,8}"
            r"(回到|来到|走进|走到|看见|发现|开始|准备|打算|立刻|马上|转身|冲进|拿出|"
            r"叫来|安排|交代|站在|坐在|盯着|意识到|决定|想要|以为|没有|已经|突然|"
            r"偷偷|悄悄|压低|逼到|拉开|推到|变成|变得)"
        )
        if re.search(narration_actor_action, text):
            return False
        return True
