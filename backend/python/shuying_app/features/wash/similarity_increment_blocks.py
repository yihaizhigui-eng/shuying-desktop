# -*- coding: utf-8 -*-
"""Wash increment block formatting and relocation helpers."""

from __future__ import annotations

import difflib
import html
import math
import re
import unicodedata

from shuying_app.features.selected.dialogue_blocks import parse_protected_dialogue_line

WASH_SIMILARITY_LIMIT = 0.50


def configure_wash_similarity_increment_blocks_dependencies(**deps):
    global WASH_SIMILARITY_LIMIT
    if "WASH_SIMILARITY_LIMIT" in deps:
        WASH_SIMILARITY_LIMIT = deps["WASH_SIMILARITY_LIMIT"]


class WashSimilarityIncrementBlocksMixin:
    def match_increment_label_line(self, line):
        return re.match(
            r"^\s*\[(?!(?:增量判断|增量占比|增量统计|增量说明|增量审查)[^\]]*\])"
            r"(?:增量(?:[：:][^\]]*)?|[^\]\n]{0,30}增量[^\]\n]{0,30}|"
            r"逻辑分析|动机分析|镜头语言|导演(?:意图|分析|解读|为什么这么做)?|伏笔解读|"
            r"个人拆解|人物心理|人物内心|剧情以外信息|电影剧情以外信息|电影剧情以外的信息|"
            r"信息补充|信息分析|现实补充|现实分析|主题解读|内核解读|象征解读|隐喻解读|"
            r"情绪解读|影评感悟)\]\s*(.*)$",
            str(line or "").strip(),
        )

    def is_increment_label_line(self, line):
        return bool(self.match_increment_label_line(line))

    def get_increment_label_inline_body(self, line):
        match = self.match_increment_label_line(line)
        if not match:
            return ""
        return self.clean_wash_line_spacing(match.group(1)).lstrip("：:，,、")

    def increment_line_has_unclosed_bold(self, line):
        match = re.match(r"^\s*\[增量(?:[：:][^\]]*)?\]\s*(.*)$", str(line or "").strip())
        if not match:
            return False
        body = match.group(1).strip()
        return body.startswith("**") and not body.endswith("**")

    def line_closes_increment_bold(self, line):
        return str(line or "").strip().endswith("**")

    def increment_inline_body_needs_continuation(self, line):
        body = self.get_increment_label_inline_body(line)
        return bool(body and re.search(r"[，,、：:；;]$", body))

    def format_increment_block_lines(self, block_lines, limit=56):
        body_lines = []
        marker_label = "增量"
        for raw_line in block_lines or []:
            line = self.clean_wash_line_spacing(raw_line)
            if not line:
                continue
            marker_match = re.match(r"^\s*\[([^\]\r\n]{1,40})\]", line)
            if marker_match and marker_match.group(1).endswith("增量"):
                marker_label = marker_match.group(1).strip()
            match = self.match_increment_label_line(line)
            if match:
                line = match.group(1)
            line = self.clean_wash_line_spacing(line).lstrip("：:，,、")
            if not line:
                continue
            body_lines.extend(self.wrap_wash_increment_body_line(line, limit))
        body_lines = [line for line in body_lines if line]
        if not body_lines:
            return [f"[{marker_label}]"]
        if len(body_lines) == 1:
            return [f"[{marker_label}]**{body_lines[0]}**"]
        return [f"[{marker_label}]**{body_lines[0]}", *body_lines[1:-1], f"{body_lines[-1]}**"]

    def strip_increment_labels_for_display(self, text):
        """Hide increment labels from user-facing manuscripts, keeping the prose."""
        raw_lines = str(text or "").splitlines()
        output = []
        in_increment_block = False
        for raw_line in raw_lines:
            line = self.clean_wash_line_spacing(raw_line)
            if self.is_increment_label_line(line):
                body = self.get_increment_label_inline_body(line)
                body = re.sub(r"^\*+", "", body).strip()
                closes_block = body.endswith("**") or str(raw_line or "").strip().endswith("**")
                body = re.sub(r"\*+$", "", body).strip()
                if body:
                    output.append(body)
                in_increment_block = bool(body and not closes_block) or self.increment_line_has_unclosed_bold(raw_line)
                continue
            if in_increment_block:
                if not line:
                    output.append("")
                    in_increment_block = False
                    continue
                if parse_protected_dialogue_line(raw_line) is not None or re.match(r"^\[[^\]]+\]", line):
                    in_increment_block = False
                    output.append(line)
                    continue
                body = re.sub(r"^\*+", "", line).strip()
                closes_block = body.endswith("**")
                body = re.sub(r"\*+$", "", body).strip()
                if body:
                    output.append(body)
                if closes_block:
                    in_increment_block = False
                continue
            output.append(line)
        return "\n".join(output).strip()

    def preserve_increment_labels_for_display(self, text):
        """Keep visible increment labels while removing internal bold markers."""
        raw_lines = str(text or "").splitlines()
        output = []
        in_increment_block = False
        for raw_line in raw_lines:
            line = self.clean_wash_line_spacing(raw_line)
            if self.is_increment_label_line(line):
                body = self.get_increment_label_inline_body(line)
                body = re.sub(r"^\*+", "", body).strip()
                closes_block = body.endswith("**") or str(raw_line or "").strip().endswith("**")
                body = re.sub(r"\*+$", "", body).strip()
                marker_match = re.match(r"^\s*\[(增量|[^\]\r\n]{1,40}增量)\]", line)
                marker_label = marker_match.group(1) if marker_match else "增量"
                output.append(f"[{marker_label}]{body}" if body else f"[{marker_label}]")
                in_increment_block = bool(body and not closes_block) or self.increment_line_has_unclosed_bold(raw_line)
                continue
            if in_increment_block:
                if not line:
                    output.append("")
                    in_increment_block = False
                    continue
                if parse_protected_dialogue_line(raw_line) is not None or re.match(r"^\[[^\]]+\]", line):
                    in_increment_block = False
                    output.append(line)
                    continue
                body = re.sub(r"^\*+", "", line).strip()
                closes_block = body.endswith("**")
                body = re.sub(r"\*+$", "", body).strip()
                if body:
                    output.append(body)
                if closes_block:
                    in_increment_block = False
                continue
            output.append(line)
        return "\n".join(output).strip()

    def is_plain_increment_anchor_line(self, line):
        stripped = self.clean_wash_line_spacing(line)
        if not stripped:
            return False
        if stripped.startswith("【") or stripped.startswith("#"):
            return False
        if self.is_increment_label_line(stripped):
            return False
        return not self.is_wash_dialogue_line_for_similarity(stripped)

    def normalize_increment_blocks_away_from_dialogue(self, text):
        raw_lines = str(text or "").splitlines()
        lines = [self.clean_wash_line_spacing(line) for line in raw_lines]
        if not any(lines):
            return ""

        tokens = []
        index = 0
        while index < len(lines):
            line = lines[index]
            if not line:
                tokens.append({"kind": "line", "line": "", "source_index": len(tokens)})
                index += 1
                continue
            if self.is_increment_label_line(line):
                block = [raw_lines[index]]
                open_bold = self.increment_line_has_unclosed_bold(raw_lines[index])
                continue_after_inline = self.increment_inline_body_needs_continuation(raw_lines[index])
                index += 1
                inline_body = self.get_increment_label_inline_body(line)
                body_line_count = 1 if inline_body else 0
                body_char_count = self.count_wash_text_chars(inline_body)
                while index < len(lines):
                    next_raw_line = raw_lines[index]
                    next_line = lines[index]
                    if not next_line:
                        break
                    if self.is_increment_label_line(next_line):
                        break
                    if (
                        parse_protected_dialogue_line(next_raw_line) is not None
                        or re.match(r"^\[[^\]]+\]", next_line)
                    ):
                        break
                    if inline_body and not open_bold and not continue_after_inline:
                        break
                    if body_line_count >= 4 or body_char_count >= 240:
                        break
                    block.append(next_raw_line)
                    body_line_count += 1
                    body_char_count += self.count_wash_text_chars(next_line)
                    index += 1
                    if open_bold and self.line_closes_increment_bold(next_raw_line):
                        break
                    if continue_after_inline and not open_bold and re.search(r"[。！？!?]$", next_line):
                        break
                    if not inline_body and body_line_count >= 1 and re.search(r"[。！？!?；;]$", next_line):
                        break
                tokens.append({"kind": "increment", "lines": self.format_increment_block_lines(block), "source_index": len(tokens)})
                continue
            tokens.append({"kind": "line", "line": line, "source_index": len(tokens)})
            index += 1

        def nearest_plain_token(token_list, start, step):
            pos = start
            while 0 <= pos < len(token_list):
                token = token_list[pos]
                if token["kind"] == "line" and token.get("line"):
                    return token
                pos += step
            return None

        def increment_block_text(block):
            return "".join(str(line or "").strip() for line in (block.get("lines") or []))

        def is_dialogue_referential_increment(block):
            text = increment_block_text(block)
            return bool(re.search(r"(这几句|这句话|这句台词|这几句台词|这段对白|这番话|刚才这句|刚才这段)", text))

        def is_scene_transition_anchor(line):
            return bool(re.match(r"^(另一边|与此同时|转眼|随后|紧接着|再说|到了|画面一转|镜头一转|这边|另一头)", str(line or "").strip()))

        safe_tokens = []
        unsafe_blocks = []
        for token_index, token in enumerate(tokens):
            if token["kind"] != "increment":
                safe_tokens.append(token)
                continue
            prev_token = nearest_plain_token(tokens, token_index - 1, -1)
            next_token = nearest_plain_token(tokens, token_index + 1, 1)
            near_dialogue = (
                (prev_token is not None and self.is_wash_dialogue_line_for_similarity(prev_token.get("line", "")))
                or (next_token is not None and self.is_wash_dialogue_line_for_similarity(next_token.get("line", "")))
            )
            if near_dialogue:
                if is_dialogue_referential_increment(token):
                    safe_tokens.append(token)
                else:
                    unsafe_blocks.append(token)
            else:
                safe_tokens.append(token)

        if not unsafe_blocks:
            return "\n".join(
                line for token in safe_tokens for line in (token.get("lines") or [token.get("line", "")])
            ).strip()

        insertions = {}

        def next_plain_after(token_list, start):
            for pos in range(start + 1, len(token_list)):
                token = token_list[pos]
                if token["kind"] == "line" and token.get("line"):
                    return token
            return None

        def find_safe_anchor(block_source_index):
            candidates = []
            for pos, token in enumerate(safe_tokens):
                if token["kind"] != "line":
                    continue
                line = token.get("line", "")
                if not self.is_plain_increment_anchor_line(line):
                    continue
                if is_scene_transition_anchor(line):
                    continue
                next_token = next_plain_after(safe_tokens, pos)
                if next_token is not None and self.is_wash_dialogue_line_for_similarity(next_token.get("line", "")):
                    continue
                distance = abs(int(token.get("source_index", 0)) - int(block_source_index))
                direction_penalty = 0 if int(token.get("source_index", 0)) >= int(block_source_index) else 1000
                candidates.append((direction_penalty + distance, pos))
            if not candidates:
                return None
            return min(candidates, key=lambda item: item[0])[1]

        for block in unsafe_blocks:
            anchor = find_safe_anchor(block.get("source_index", 0))
            if anchor is None:
                continue
            insertions.setdefault(anchor, []).append(block)

        output = []
        for pos, token in enumerate(safe_tokens):
            if token["kind"] == "increment":
                output.extend(token.get("lines", []))
            else:
                output.append(token.get("line", ""))
            for block in insertions.get(pos, []):
                output.extend(block.get("lines", []))
        return "\n".join(output).strip()

    def remove_wash_dialogue_for_similarity(self, text):
        raw_lines = str(text or "").splitlines()
        lines = [self.clean_wash_line_spacing(line) for line in raw_lines]

        dialogue_flags = [self.is_wash_dialogue_line_for_similarity(line) for line in lines]

        def next_dialogue_is_near(start):
            checked = 0
            for pos in range(start + 1, len(lines)):
                line = lines[pos]
                if not line:
                    return False
                if dialogue_flags[pos]:
                    return True
                if not self.is_wash_unlabeled_dialogue_line_for_similarity(line):
                    return False
                checked += 1
                if checked >= 4:
                    return False
            return False

        output = []
        in_dialogue_run = False
        for index, raw_line in enumerate(raw_lines):
            line = lines[index]
            if dialogue_flags[index]:
                in_dialogue_run = True
                continue
            if not line:
                output.append(raw_line)
                in_dialogue_run = False
                continue
            if (
                (in_dialogue_run or next_dialogue_is_near(index))
                and self.is_wash_unlabeled_dialogue_line_for_similarity(line)
            ):
                in_dialogue_run = True
                continue
            output.append(raw_line)
            in_dialogue_run = False
        return "\n".join(output)
