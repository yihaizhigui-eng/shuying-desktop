# -*- coding: utf-8 -*-
"""Wash voiceover number normalization."""

from __future__ import annotations

import difflib
import html
import math
import re
import unicodedata

WASH_SIMILARITY_LIMIT = 0.50


def configure_wash_similarity_numbers_dependencies(**deps):
    global WASH_SIMILARITY_LIMIT
    if "WASH_SIMILARITY_LIMIT" in deps:
        WASH_SIMILARITY_LIMIT = deps["WASH_SIMILARITY_LIMIT"]


class WashSimilarityNumbersMixin:
    def chinese_digit_char(self, digit):
        return "零一二三四五六七八九"[int(digit)]

    def integer_to_chinese_numeral(self, value):
        digits = re.sub(r"\D", "", str(value or ""))
        if not digits:
            return ""
        number = int(digits)
        if number == 0:
            return "零"

        def four_digit_to_chinese(part):
            units = ("千", "百", "十", "")
            values = (part // 1000, part // 100 % 10, part // 10 % 10, part % 10)
            pieces = []
            pending_zero = False
            for index, digit in enumerate(values):
                unit = units[index]
                if digit:
                    if pending_zero and pieces:
                        pieces.append("零")
                    if not (digit == 1 and unit == "十" and not pieces):
                        pieces.append(self.chinese_digit_char(str(digit)))
                    pieces.append(unit)
                    pending_zero = False
                elif pieces:
                    pending_zero = True
            return "".join(pieces)

        big_units = ("", "万", "亿", "兆")
        groups = []
        while number > 0:
            groups.append(number % 10000)
            number //= 10000
        output = []
        need_zero = False
        for index in range(len(groups) - 1, -1, -1):
            group = groups[index]
            if group == 0:
                if output:
                    need_zero = True
                continue
            if need_zero or (output and group < 1000):
                if output and output[-1] != "零":
                    output.append("零")
            output.append(four_digit_to_chinese(group) + big_units[index])
            need_zero = group < 1000
        return "".join(output).rstrip("零")

    def number_to_chinese_voiceover(self, value, year=False):
        normalized = unicodedata.normalize("NFKC", str(value or "")).replace(",", "")
        if not normalized:
            return ""
        if year and re.fullmatch(r"\d{4}", normalized):
            return "".join(self.chinese_digit_char(char) for char in normalized)
        if "." in normalized:
            integer, decimal = normalized.split(".", 1)
            integer_text = self.integer_to_chinese_numeral(integer or "0")
            decimal_text = "".join(self.chinese_digit_char(char) for char in decimal if char.isdigit())
            return f"{integer_text}点{decimal_text}" if decimal_text else integer_text
        return self.integer_to_chinese_numeral(normalized)

    def normalize_voiceover_numbers_in_line(self, line):
        text = str(line or "").translate(str.maketrans("０１２３４５６７８９％．－", "0123456789%.-"))
        if not text or not re.search(r"\d", text):
            return text

        range_marks = r"[-~～—–至到]"

        def percent_range_repl(match):
            left, right = match.group(1), match.group(2)
            return f"百分之{self.number_to_chinese_voiceover(left)}到百分之{self.number_to_chinese_voiceover(right)}"

        text = re.sub(
            rf"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?)\s*[%％]\s*{range_marks}\s*(\d+(?:\.\d+)?)\s*[%％]",
            percent_range_repl,
            text,
        )

        def percent_repl(match):
            return f"百分之{self.number_to_chinese_voiceover(match.group(1))}"

        text = re.sub(r"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?)\s*[%％]", percent_repl, text)

        def unit_range_repl(match):
            left, right, unit = match.group(1), match.group(2), match.group(3)
            year_context = unit == "年" and len(left.replace(",", "")) == 4 and len(right.replace(",", "")) == 4
            return (
                f"{self.number_to_chinese_voiceover(left, year=year_context)}到"
                f"{self.number_to_chinese_voiceover(right, year=year_context)}"
            )

        text = re.sub(
            rf"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?)\s*{range_marks}\s*(\d+(?:\.\d+)?)(?=\s*(年|岁|集|季|部|分钟|秒|天|个月|公里|米|块|元|分|次|个|万|亿))",
            unit_range_repl,
            text,
        )

        def year_repl(match):
            return self.number_to_chinese_voiceover(match.group(1), year=True)

        text = re.sub(r"(?<![A-Za-z0-9_.])(\d{4})(?=\s*年)", year_repl, text)

        def number_repl(match):
            return self.number_to_chinese_voiceover(match.group(1))

        return re.sub(r"(?<![A-Za-z0-9_.])(\d+(?:\.\d+)?)(?![A-Za-z0-9_.])", number_repl, text)

    def normalize_voiceover_numbers(self, text):
        output = []
        for raw_line in str(text or "").splitlines():
            if self.is_wash_dialogue_line_for_similarity(raw_line):
                output.append(str(raw_line).strip())
            else:
                output.append(self.normalize_voiceover_numbers_in_line(raw_line).strip())
        return "\n".join(output).strip()
