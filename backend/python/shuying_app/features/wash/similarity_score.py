# -*- coding: utf-8 -*-
"""Wash similarity scoring and warning helpers."""

from __future__ import annotations

import difflib
import html
import math
import re
import unicodedata

WASH_SIMILARITY_LIMIT = 0.50


def configure_wash_similarity_score_dependencies(**deps):
    global WASH_SIMILARITY_LIMIT
    if "WASH_SIMILARITY_LIMIT" in deps:
        WASH_SIMILARITY_LIMIT = deps["WASH_SIMILARITY_LIMIT"]


class WashSimilarityScoreMixin:
    def estimate_wash_increment_ratio_from_text(self, text):
        clean = str(text or "").strip()
        if not clean:
            return None
        total_chars = self.count_wash_text_chars(clean) if hasattr(self, "count_wash_text_chars") else len(re.sub(r"\s+", "", clean))
        if total_chars <= 0:
            return None

        increment_chars = 0
        in_increment_block = False
        semantic_markers = (
            "因为", "所以", "其实", "本质", "说明", "意味着", "关键", "问题是", "真正",
            "不是", "而是", "看似", "实际上", "背后", "动机", "风险", "代价", "选择",
            "处境", "关系", "反差", "潜台词", "伏笔", "导演", "镜头", "象征", "隐喻",
            "逻辑", "核心", "观众", "情绪", "主题", "现实", "换句话", "你会发现",
        )
        blocked_increment_labels = ("增量判断", "增量占比", "增量统计", "增量说明", "增量审查")
        def is_increment_marker_line(line_text):
            stripped = str(line_text or "").strip()
            if not stripped.startswith("[") or "]" not in stripped[:48]:
                return False
            label = stripped[1:stripped.find("]")].strip()
            if not label or any(label.startswith(item) for item in blocked_increment_labels):
                return False
            return "增量" in label

        for raw_line in clean.splitlines():
            line = str(raw_line or "").strip()
            if not line:
                in_increment_block = False
                continue

            is_increment_line = False
            if hasattr(self, "is_increment_label_line") and self.is_increment_label_line(line):
                is_increment_line = True
                in_increment_block = True
            elif is_increment_marker_line(line):
                is_increment_line = True
                in_increment_block = True
            elif in_increment_block and not re.match(r"^\[[^\]]+\]", line):
                is_increment_line = True

            if is_increment_line:
                increment_chars += self.count_wash_text_chars(line) if hasattr(self, "count_wash_text_chars") else len(re.sub(r"\s+", "", line))
                if line.endswith("**") or re.search(r"[。！？!?]$", line):
                    in_increment_block = False
                continue
            if hasattr(self, "is_wash_dialogue_line_for_similarity") and self.is_wash_dialogue_line_for_similarity(line):
                in_increment_block = False
                continue

            clauses = [item.strip() for item in re.split(r"[。！？!?；;]", line) if item.strip()]
            for clause in clauses:
                if len(clause) >= 12 and any(marker in clause for marker in semantic_markers):
                    increment_chars += self.count_wash_text_chars(clause) if hasattr(self, "count_wash_text_chars") else len(re.sub(r"\s+", "", clause))

        return max(0.0, min(100.0, increment_chars / max(total_chars, 1) * 100))

    def resolve_wash_increment_ratio(self, text, increment_ratio=None):
        try:
            value = float(increment_ratio)
            if math.isfinite(value):
                return max(0.0, min(100.0, value))
        except (TypeError, ValueError):
            pass
        return None

    def split_wash_similarity_units(self, text):
        normalized = unicodedata.normalize("NFKC", str(text or ""))
        normalized = html.unescape(normalized)
        normalized = re.sub(r"<[^>]+>", "", normalized)
        sentence_units = [item for item in re.split(r"[。！？!?；;]+", normalized) if item.strip()]
        units = [self.normalize_wash_similarity_text(item) for item in sentence_units]
        units = [item for item in units if item]
        if len(units) > 1:
            return units

        compact = self.normalize_wash_similarity_text(normalized)
        if not compact:
            return []
        window = 48
        step = 48
        if len(compact) <= window:
            return [compact]
        return [compact[index:index + window] for index in range(0, len(compact), step) if compact[index:index + window]]

    def calculate_ngram_similarity(self, source, result, size):
        if len(source) < size or len(result) < size:
            return 0.0
        source_grams = {source[index:index + size] for index in range(len(source) - size + 1)}
        result_grams = {result[index:index + size] for index in range(len(result) - size + 1)}
        if not source_grams or not result_grams:
            return 0.0
        return len(source_grams & result_grams) / len(source_grams | result_grams) * 100

    def calculate_long_match_similarity(self, source, result):
        if not source or not result:
            return 0.0
        matcher = difflib.SequenceMatcher(None, source, result, autojunk=False)
        min_block = 12
        block_total = 0
        longest = 0
        for block in matcher.get_matching_blocks():
            if block.size >= min_block:
                block_total += block.size
                longest = max(longest, block.size)
        coverage = block_total / max(min(len(source), len(result)), 1) * 100
        longest_pressure = min(longest / 80, 1.0) * 100
        return min(max(coverage, longest_pressure), 100.0)

    def calculate_wash_unit_similarity(self, source_units, result_units):
        if not source_units or not result_units:
            return 0.0
        sampled_source = source_units
        sampled_result = result_units
        if len(sampled_source) > 220:
            step = max(len(sampled_source) // 220, 1)
            sampled_source = sampled_source[::step][:220]
        if len(sampled_result) > 220:
            step = max(len(sampled_result) // 220, 1)
            sampled_result = sampled_result[::step][:220]
        scores = []
        for result_unit in sampled_result:
            if len(result_unit) < 6:
                continue
            best = 0.0
            for source_unit in sampled_source:
                if len(source_unit) < 6:
                    continue
                best = max(best, difflib.SequenceMatcher(None, source_unit, result_unit, autojunk=False).ratio() * 100)
                if best >= 98:
                    break
            if best:
                scores.append(best)
        if not scores:
            return 0.0
        scores.sort(reverse=True)
        top_count = max(1, min(len(scores), max(8, len(scores) // 4)))
        return sum(scores[:top_count]) / top_count

    def calculate_wash_structure_similarity(self, source_text, result_text):
        def extract_content_roles(text):
            roles = []
            for role in re.findall(r"\[([^\]\r\n]{1,20})\]", str(text or "")):
                role = str(role or "").strip()
                if not role or role.startswith(("增量", "系统", "备注", "旁白", "解说")):
                    continue
                roles.append(role)
            return roles

        source_roles = extract_content_roles(source_text)
        result_roles = extract_content_roles(result_text)
        role_score = 0.0
        if source_roles and result_roles:
            source_set = set(source_roles)
            result_set = set(result_roles)
            role_score = len(source_set & result_set) / len(source_set | result_set) * 100
            order_len = min(len(source_roles), len(result_roles), 160)
            if order_len:
                order_score = difflib.SequenceMatcher(None, source_roles[:order_len], result_roles[:order_len], autojunk=False).ratio() * 100
                role_score = max(role_score, order_score)
        return role_score * 0.75

    def calculate_wash_similarity(self, source_text, result_text):
        source_compare_text = self.remove_wash_dialogue_for_similarity(source_text)
        result_compare_text = self.remove_wash_dialogue_for_similarity(result_text)
        source = self.normalize_wash_similarity_text(source_compare_text)
        result = self.normalize_wash_similarity_text(result_compare_text)
        if not source or not result:
            return None
        if source == result:
            return 100.0
        if len(source) < 24 or len(result) < 24:
            return difflib.SequenceMatcher(None, source, result, autojunk=False).ratio() * 100

        total_length = len(source) + len(result)
        matcher = difflib.SequenceMatcher(None, source, result, autojunk=False)
        base_similarity = matcher.quick_ratio() * 100 if total_length > 70000 else matcher.ratio() * 100

        ngram_scores = [
            self.calculate_ngram_similarity(source, result, size)
            for size in (4, 6, 8, 12)
        ]
        ngram_similarity = max(ngram_scores) if ngram_scores else 0.0
        long_match_similarity = self.calculate_long_match_similarity(source, result)
        unit_similarity = self.calculate_wash_unit_similarity(
            self.split_wash_similarity_units(source_compare_text),
            self.split_wash_similarity_units(result_compare_text),
        )
        structure_similarity = self.calculate_wash_structure_similarity(source_compare_text, result_compare_text)

        combined = (
            base_similarity * 0.32
            + long_match_similarity * 0.24
            + ngram_similarity * 0.18
            + unit_similarity * 0.18
            + structure_similarity * 0.08
        )
        return max(0.0, min(max(combined, long_match_similarity * 0.82), 100.0))

    def format_wash_similarity_percent(self, similarity):
        try:
            value = float(similarity)
        except (TypeError, ValueError):
            return "未获取"
        value = math.floor(max(0.0, min(value, 100.0)) * 10) / 10
        return f"{value:.1f}%"

    def format_wash_increment_ratio_percent(self, increment_ratio):
        try:
            value = float(increment_ratio)
        except (TypeError, ValueError):
            return "未获取"
        value = math.floor(max(0.0, min(value, 100.0)) * 10) / 10
        return f"{value:.1f}%"

    def format_wash_dialogue_ratio_percent(self, dialogue_ratio):
        try:
            value = float(dialogue_ratio)
        except (TypeError, ValueError):
            return "未获取"
        value = math.floor(max(0.0, min(value, 100.0)) * 10) / 10
        return f"{value:.1f}%"

    def build_wash_completion_summary(
        self,
        text,
        source_text="",
        increment_ratio=None,
        similarity=None,
        dialogue_ratio=None,
        source_dialogue_ratio=None,
        include_dialogue_ratio=False,
    ):
        result = str(text or "")
        result_chars = self.count_wash_text_chars(result) if hasattr(self, "count_wash_text_chars") else len(re.sub(r"\s+", "", result))
        increment_ratio = self.resolve_wash_increment_ratio(result, increment_ratio)
        stats = [f"有效字数 {result_chars}"]
        stats.append(f"旁白相似度 {self.format_wash_similarity_percent(similarity)}" if similarity is not None else "旁白相似度未获取")
        stats.append(f"增量占比 {self.format_wash_increment_ratio_percent(increment_ratio)}")
        if include_dialogue_ratio or dialogue_ratio is not None or source_dialogue_ratio is not None:
            if source_dialogue_ratio is not None:
                stats.append(f"原稿对白占比 {self.format_wash_dialogue_ratio_percent(source_dialogue_ratio)}")
                stats.append(f"成稿对白占比 {self.format_wash_dialogue_ratio_percent(dialogue_ratio)}")
            else:
                stats.append(f"对白占比 {self.format_wash_dialogue_ratio_percent(dialogue_ratio)}")
        return " · ".join(stats)

    def get_wash_similarity_warning(self, source_text, result_text):
        similarity = self.calculate_wash_similarity(source_text, result_text)
        if similarity is None or similarity < WASH_SIMILARITY_LIMIT:
            return ""
        return f"旁白相似度达到 {self.format_wash_similarity_percent(similarity)}，未低于 {WASH_SIMILARITY_LIMIT}% 标准，请重新生成"
