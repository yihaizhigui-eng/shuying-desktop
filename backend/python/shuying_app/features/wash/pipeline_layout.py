# -*- coding: utf-8 -*-
"""Wash pipeline output layout normalization and repair helpers."""

from __future__ import annotations

import concurrent.futures
import json
import re
import threading
import tkinter as tk
from tkinter import messagebox

from shuying_app.features.selected.dialogue_blocks import parse_protected_dialogue_line

_deps = {}
AI_SETTINGS_PATH = None
WASH_SIMILARITY_LIMIT = 0.50
WASH_SIMILARITY_REPAIR_TARGET = 0.40
AITransientError = RuntimeError



def configure_wash_pipeline_layout_dependencies(**deps):
    global AI_SETTINGS_PATH, WASH_SIMILARITY_LIMIT, WASH_SIMILARITY_REPAIR_TARGET, AITransientError
    _deps.update(deps)
    AI_SETTINGS_PATH = deps.get("AI_SETTINGS_PATH", AI_SETTINGS_PATH)
    WASH_SIMILARITY_LIMIT = deps.get("WASH_SIMILARITY_LIMIT", WASH_SIMILARITY_LIMIT)
    WASH_SIMILARITY_REPAIR_TARGET = deps.get("WASH_SIMILARITY_REPAIR_TARGET", WASH_SIMILARITY_REPAIR_TARGET)
    AITransientError = deps.get("AITransientError", AITransientError)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash pipeline dependency not configured: {name}")
    return value


def AggregateAIAPI(*args, **kwargs):
    return _dep("AggregateAIAPI")(*args, **kwargs)


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class WashPipelineLayoutMixin:
    def compact_wash_intro_match_text(self, text):
        return re.sub(r"[\s，,。.!！?？；;：:、\"'“”‘’《》]+", "", str(text or ""))

    def get_context_wash_intro_sentence(self, context):
        return self.build_presenter_movie_intro_sentence(
            (context or {}).get("movie_name") or "",
            (context or {}).get("presenter_name"),
            (context or {}).get("presenter_intro"),
        )

    def is_wash_intro_line(self, line, context):
        compact = self.compact_wash_intro_match_text(line)
        intro = self.compact_wash_intro_match_text(self.get_context_wash_intro_sentence(context))
        if intro and intro[: min(len(intro), 24)] in compact:
            return True
        presenter = self.compact_wash_intro_match_text((context or {}).get("presenter_name") or "")
        movie_name = self.compact_wash_intro_match_text((context or {}).get("movie_name") or "")
        if presenter and f"大家好我是{presenter}" in compact:
            return True
        if movie_name and f"今天我们讲{movie_name}" in compact:
            return True
        return bool(re.search(r"大家好我是.{0,24}今天我们讲", compact))

    def split_wash_line_by_pause(self, text, limit=56):
        body = self.clean_wash_line_spacing(text)
        if not body:
            return []
        tokens = re.split(r"([，。！？；、,.!?;])", body)
        pieces = []
        current = ""
        for index in range(0, len(tokens), 2):
            sentence = tokens[index]
            punct = tokens[index + 1] if index + 1 < len(tokens) else ""
            part = f"{sentence}{punct}".strip()
            if not part:
                continue
            if self.count_wash_text_chars(current + part) <= limit:
                current += part
                continue
            if current:
                pieces.append(current)
                current = ""
            while self.count_wash_text_chars(part) > limit:
                pieces.append(part[:limit])
                part = part[limit:]
            current = part
        if current:
            pieces.append(current)
        return pieces or [body]

    def wrap_wash_increment_body_line(self, line, limit=56):
        stripped = self.clean_wash_line_spacing(line)
        return self.split_wash_line_by_pause(stripped, limit)

    def normalize_wash_increment_line_breaks(self, text):
        raw_lines = str(text or "").splitlines()
        lines = [self.clean_wash_line_spacing(line) for line in raw_lines]
        output = []
        index = 0
        while index < len(lines):
            line = lines[index]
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
                output.extend(self.format_increment_block_lines(block))
                continue
            output.append(line)
            index += 1
        return "\n".join(output).strip()
