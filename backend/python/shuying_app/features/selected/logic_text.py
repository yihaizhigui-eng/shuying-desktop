# -*- coding: utf-8 -*-
"""Selected-script source splitting and final text assembly."""

from __future__ import annotations

import re
import threading
import tkinter as tk
from tkinter import messagebox

from shuying_app.features.opening_strategy_memory import (
    build_anonymous_opening_trace,
    build_opening_strategy_instruction,
    classify_opening_strategy,
    format_anonymous_opening_trace,
    infer_opening_strategy_candidates,
)
from shuying_app.features.script_workspace.ending_contract import count_ending_chars, get_ending_contract
from shuying_app.features.script_workspace.movie_ending import (
    extract_movie_ending_tail,
    validate_movie_ending_text,
)
from shuying_app.features.script_workspace.opening_contract import resolve_opening_length_plan
from shuying_app.features.selected.dialogue_blocks import parse_protected_dialogue_line

_deps = {}


def configure_selected_logic_text_dependencies(**deps):
    _deps.update(deps)
    globals().update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"selected logic dependency not configured: {name}")
    return value


class SelectedLogicTextMixin:
    def is_selected_dialogue_opening_line(self, line):
        return parse_protected_dialogue_line(line) is not None

    def is_selected_opening_label_line(self, line):
        text = str(line or "").strip()
        return bool(re.match(r"^【?(?:原声|对白|台词|电影原声|原片台词|开头原声).{0,8}】?$", text))

    def get_selected_original_opening_spoken_text(self, text):
        pieces = []
        for raw_line in str(text or "").splitlines():
            line = raw_line.strip()
            if not line or self.is_selected_opening_label_line(line):
                continue
            line = re.sub(
                r"^(?:\[[^\]\r\n]{1,32}\]|【[^】\r\n]{1,32}】)\s*",
                "",
                line,
            )
            line = re.sub(r"[^\w\u4e00-\u9fff]", "", line)
            if line:
                pieces.append(line)
        return "".join(pieces)

    def estimate_selected_original_opening_seconds(self, text):
        spoken = self.get_selected_original_opening_spoken_text(text)
        if not spoken:
            return 0.0
        return len(spoken) / 4.5

    def build_selected_opening_length_instruction(self, source_text="", original_opening="", opening_type="tv"):
        opening_type = "movie" if str(opening_type or "").strip().lower() == "movie" else "tv"
        contract = resolve_opening_length_plan(
            source_text,
            "selected",
            context={"opening_type": opening_type},
        )
        transition_rule = (
            "完整正文生成后，再参考可信样本和当前剧情自由选择陈述、动作、对白后果、冲突、关系、反差、物件、规则、"
            "结果铺垫、情绪、疑问或其他真实成立的进入方式，没有必选形式；无论从前段还是后段切入，整段按实际缺口补足"
            "零前情观众听懂所需的最低人物关系、背景、处境或现场因果；自然进入正文，不规定首句、末句、问句、疑问词、"
            "段落数或承接桥，不照搬正文首句，也不把后续剧情或结局提前压缩成摘要。"
            if opening_type == "movie"
            else "完整正文生成后，再参考可信样本和当前剧情自由选择陈述、动作、对白后果、冲突、关系、反差、物件、规则、"
            "结果铺垫、情绪、疑问或其他真实成立的进入方式，没有必选形式；无论从前段还是后段切入，整段按实际缺口补足"
            "零前情观众听懂所需的最低人物关系、背景、处境或现场因果；字数只作参考，疑问句可用可不用，不设问号、疑问词"
            "或未决问题门禁，具体入口由七篇真人参考与完整正文共同决定。自然进入正文，不照搬正文首句，不把后续剧情或结局"
            "提前压缩成摘要，也不使用‘这一集真正讲的是’‘回头看这一集’等 AI 报题口吻。"
        )
        if str(original_opening or "").strip():
            seconds = self.estimate_selected_original_opening_seconds(original_opening)
            return (
                "[开头字数 / 原片开头时长硬规则]\n"
                f"软件已识别真实原片对白开头，预计约 {seconds:.1f} 秒；原片开头只允许 10-30 秒，不能低于 10 秒，也不能超过 30 秒。\n"
                "原片对白必须原样放在最前面，不改写、不扩写、不重复。\n"
                f"原片对白后紧接一段精选解说承接开头，可把 {contract.target_chars} 字左右作为篇幅参考，具体长短服从当前剧情与参考写法；"
                f"{transition_rule}"
            )
        return (
            "[开头动态长度与结构规则]\n"
            f"没有真实原片对白开头时，可把 {contract.target_chars} 字左右作为篇幅参考，不设固定字数、句数或行长。\n"
            f"{transition_rule}"
        )

    def is_selected_story_bridge_sentence(self, text):
        compact = re.sub(r"\s+", "", str(text or "").strip())
        if not compact or len(compact) < 4 or len(compact) > 130:
            return False
        if compact.startswith("[") or compact.startswith("【"):
            return False
        if re.search(r"(故事到这里就结束了|好了今天就聊到这里|期待下一部电影)", compact):
            return False
        if re.search(r"^(?:《[^》]{1,40}》|这部电影|这部片|这场)[^。！？]{0,50}(?:得从|还得从|要从|说起|讲起)", compact):
            return False
        if re.search(r"(天地对决|生死对决|正邪较量|命运齿轮|真正的故事)", compact):
            return False
        bridge_pattern = (
            r"(故事|事情|这事|这一切|这场.*?事|这场.*?局|这场.*?麻烦|这场.*?风波).{0,8}"
            r"(要从|得从|还得从|要先从|还要从|先从|开始于|起于|说起|讲起)"
            r"|(?:要说|想讲清楚|想弄明白|想看懂).{0,12}(先看|先说|得先看|得先说|还得从|要从)"
            r"|(?:时间|镜头|画面|故事线).{0,8}(回到|倒回|拉回|拨回|来到|转到|切到)"
            r"|(?:咱们|我们).{0,8}(先看|先说|把时间|把镜头|回到|从.*?说起)"
            r"|(?:先把|先将).{0,8}(时间|镜头|故事线).{0,8}(拉回|拨回|回到|放到)"
            r"|(?:正片|故事一开始|事情一开始).{0,12}(开始|发生|来到|落在)"
            r"|(?:话说回来|说回正片|回到故事|回到电影|回到剧情)"
        )
        return bool(re.search(bridge_pattern, compact))

    def extract_selected_story_bridge_sentence(self, source_text, char_limit=900):
        front_lines = []
        total_chars = 0
        for raw_line in str(source_text or "").splitlines():
            line = raw_line.strip()
            if not line:
                if front_lines:
                    front_lines.append("")
                continue
            if self.is_selected_opening_label_line(line):
                continue
            if self.is_selected_dialogue_opening_line(line):
                continue
            if line.startswith("[增量") or line.startswith("【"):
                continue
            front_lines.append(line)
            total_chars += len(re.sub(r"\s+", "", line))
            if total_chars >= char_limit or len([item for item in front_lines if item.strip()]) >= 14:
                break

        front = "\n".join(front_lines).strip()
        if not front:
            return ""

        candidates = []
        for line in front.splitlines():
            line = line.strip()
            if not line:
                continue
            sentence_parts = [match.group(0).strip() for match in re.finditer(r"[^。！？!?；;\n]{4,130}[。！？!?；;]?", line)]
            candidates.extend(sentence_parts)
            if not sentence_parts:
                candidates.append(line)

        seen = set()
        for sentence in candidates:
            sentence = sentence.strip()
            if not sentence:
                continue
            key = re.sub(r"\s+", "", sentence)
            if key in seen:
                continue
            seen.add(key)
            if self.is_selected_story_bridge_sentence(sentence):
                return sentence
        return ""

    def build_selected_story_bridge_instruction(self, source_text):
        """Compatibility hook: a supplement opening no longer requires a bridge."""

        del source_text
        return ""

    def split_selected_text_for_ending_repair(self, text):
        clean = str(text or "").strip()
        if not clean:
            return "", ""

        fixed_start = clean.rfind("故事到这里就结束了")
        if fixed_start >= 0:
            return clean[:fixed_start].rstrip(), clean[fixed_start:].strip()

        blank_matches = list(re.finditer(r"\n\s*\n", clean))
        if blank_matches:
            last_break = blank_matches[-1]
            tail = clean[last_break.end():].strip()
            tail_chars = self.count_wash_text_chars(tail) if hasattr(self, "count_wash_text_chars") else len(re.sub(r"\s+", "", tail))
            if 60 <= tail_chars <= 620:
                return clean[:last_break.start()].rstrip(), tail

        sentence_ends = [match.end() for match in re.finditer(r"[。！？!?][”’』」》]*", clean)]
        if len(sentence_ends) >= 2:
            start = 0
            for pos in reversed([0] + sentence_ends[:-1]):
                tail = clean[pos:].strip()
                tail_chars = self.count_wash_text_chars(tail) if hasattr(self, "count_wash_text_chars") else len(re.sub(r"\s+", "", tail))
                start = pos
                if tail_chars >= 300:
                    break
                if tail_chars > 620:
                    break
            return clean[:start].rstrip(), clean[start:].strip()

        tail_length = min(len(clean), 360)
        return clean[:-tail_length].rstrip(), clean[-tail_length:].strip()

    def get_selected_final_sentence(self, text):
        clean = str(text or "").strip()
        if not clean:
            return ""
        parts = [item.strip() for item in re.split(r"(?<=[。！？!?])\s*", clean) if item.strip()]
        return parts[-1] if parts else clean.splitlines()[-1].strip()

    def normalize_selected_title_key(self, text):
        value = re.sub(r"\s+", "", str(text or ""))
        digit_map = str.maketrans({
            "０": "0", "１": "1", "２": "2", "３": "3", "４": "4",
            "５": "5", "６": "6", "７": "7", "８": "8", "９": "9",
            "零": "0", "〇": "0", "一": "1", "二": "2", "两": "2",
            "三": "3", "四": "4", "五": "5", "六": "6", "七": "7",
            "八": "8", "九": "9",
        })
        return value.translate(digit_map).strip("《》")

    def validate_selected_pre_contract_ending(self, text, context):
        clean = str(text or "").strip()
        if not clean:
            return False, "成稿为空，无法检查结尾。"
        body, _legacy_tail = self.split_selected_text_for_ending_repair(clean)
        ending = extract_movie_ending_tail(clean, "selected")
        validation_context = dict(context or {})
        validation_context.setdefault("body_text", body)
        try:
            validate_movie_ending_text(ending, "selected", validation_context)
        except RuntimeError as error:
            return False, str(error)
        return True, ""

    def extract_selected_opening_excerpt(self, text, char_limit=260):
        lines = []
        char_count = 0
        for raw_line in str(text or "").splitlines():
            line = raw_line.strip()
            if not line:
                if lines:
                    break
                continue
            if re.fullmatch(r"\d{1,5}", line):
                continue
            if line.startswith("[增量") or line.startswith("【"):
                continue
            lines.append(line)
            char_count += len(re.sub(r"\s+", "", line))
            if char_count >= char_limit:
                break
            if len(lines) >= 5 and not self.is_selected_dialogue_opening_line(line):
                break
        return "\n".join(lines).strip()

    def classify_selected_opening_hook_style(self, opening):
        return classify_opening_strategy(opening)

    def infer_selected_opening_style_candidates(self, source_text, original_opening=""):
        return infer_opening_strategy_candidates(source_text, original_opening)

    def collect_selected_learning_opening_references(self, source_text, original_opening="", limit=4):
        del source_text, original_opening
        rows = []
        if hasattr(self, "load_style_memory_index"):
            try:
                index = self.load_style_memory_index()
                entries = index.get("entries") if isinstance(index, dict) else []
                for entry in entries[:24]:
                    trace = entry.get("trace") if isinstance(entry, dict) and isinstance(entry.get("trace"), dict) else {}
                    if trace:
                        rows.append({"trace": trace})
            except Exception:
                pass
        return rows[:limit]

    def build_selected_opening_hook_instruction(
        self,
        source_text,
        original_opening="",
        preferred_style="",
        opening_type="tv",
    ):
        opening_type = "movie" if str(opening_type or "").strip().lower() == "movie" else "tv"
        references = self.collect_selected_learning_opening_references(source_text, original_opening, limit=4)
        reference_lines = []
        for item in references:
            trace = item.get("trace") if isinstance(item, dict) else {}
            if trace:
                reference_lines.append(format_anonymous_opening_trace(trace))
                continue
            opening = str(item.get("opening") or "").strip()
            if opening:
                reference_lines.append(format_anonymous_opening_trace(build_anonymous_opening_trace(opening)))
        return build_opening_strategy_instruction(
            source_text,
            original_opening,
            mode="selected_movie" if opening_type == "movie" else "selected",
            length_instruction=self.build_selected_opening_length_instruction(
                source_text,
                original_opening,
                opening_type,
            ),
            reference_lines=reference_lines,
            preferred_style=preferred_style,
        )

    def split_selected_original_opening(self, source_text):
        lines = str(source_text or "").splitlines()
        nonempty_count = sum(1 for line in lines if line.strip())
        if nonempty_count < 8:
            return "", str(source_text or "").strip()

        first_nonempty = next((index for index, line in enumerate(lines) if line.strip()), None)
        if first_nonempty is None:
            return "", str(source_text or "").strip()

        label_indexes = set()
        start_index = first_nonempty
        if self.is_selected_opening_label_line(lines[start_index]):
            label_indexes.add(start_index)
            start_index = next((index for index in range(start_index + 1, len(lines)) if lines[index].strip()), None)
            if start_index is None:
                return "", str(source_text or "").strip()

        if not self.is_selected_dialogue_opening_line(lines[start_index]):
            return "", str(source_text or "").strip()

        opening = []
        opening_indexes = set(label_indexes)
        dialogue_count = 0
        for index in range(start_index, len(lines)):
            line = lines[index]
            if not line.strip():
                if opening:
                    opening.append(line)
                    opening_indexes.add(index)
                continue
            if not self.is_selected_dialogue_opening_line(line):
                break
            candidate = opening + [line]
            candidate_seconds = self.estimate_selected_original_opening_seconds("\n".join(candidate))
            current_seconds = self.estimate_selected_original_opening_seconds("\n".join(opening))
            if opening and current_seconds >= 10 and candidate_seconds > 30:
                break
            if not opening and candidate_seconds > 30:
                return "", str(source_text or "").strip()
            opening.append(line)
            opening_indexes.add(index)
            dialogue_count += 1
            if self.estimate_selected_original_opening_seconds("\n".join(opening)) >= 30:
                break

        opening_seconds = self.estimate_selected_original_opening_seconds("\n".join(opening))
        if dialogue_count <= 0 or opening_seconds < 10 or opening_seconds > 30:
            return "", str(source_text or "").strip()

        rest = [line for index, line in enumerate(lines) if index not in opening_indexes]
        opening_text = "\n".join(opening).strip()
        rest_text = "\n".join(rest).strip()
        if not rest_text:
            return "", str(source_text or "").strip()
        return opening_text, rest_text

    def format_selected_live_output(self, original_opening="", body="", ending="", opening=""):
        parts = []
        if original_opening:
            parts.append("【原声开头（保留）】\n" + original_opening.strip())
        if opening:
            parts.append("【深度开头】\n" + opening.strip())
        if body:
            parts.append("【剧情分析】\n" + body.strip())
        if ending:
            parts.append("【结尾升华】\n" + ending.strip())
        return "\n\n".join(parts).strip()
