# -*- coding: utf-8 -*-
"""Subtitle dialogue marker local classification and normalization rules."""

from __future__ import annotations

import concurrent.futures
import difflib
import json
import math
import re
import threading
import tkinter as tk
import urllib.parse
import urllib.request
from pathlib import Path
from tkinter import filedialog, messagebox

from .narration_detection import is_likely_narration_or_commentary_text

BASE_DIR = Path(".")
AI_SETTINGS_PATH = None
_deps = {}



def configure_subtitle_dialogue_marker_rules_dependencies(**deps):
    global BASE_DIR, AI_SETTINGS_PATH
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    AI_SETTINGS_PATH = deps.get("AI_SETTINGS_PATH", AI_SETTINGS_PATH)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle dialogue export dependency not configured: {name}")
    return value


def AggregateAIAPI(*args, **kwargs):
    return _dep("AggregateAIAPI")(*args, **kwargs)


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class SubtitleDialogueMarkerRulesMixin:
    def subtitle_audio_evidence_enabled(self, audio_evidence=None):
        if not isinstance(audio_evidence, dict):
            return False
        text = str(audio_evidence.get("plain_text") or audio_evidence.get("text") or "").strip()
        return bool(audio_evidence.get("enabled") and text)

    def subtitle_audio_supports_line(self, line, audio_evidence=None):
        if not self.subtitle_audio_evidence_enabled(audio_evidence):
            return True
        line_norm = self.normalize_subtitle_line(line)
        audio_norm = self.normalize_subtitle_line(audio_evidence.get("plain_text") or audio_evidence.get("text") or "")
        if not line_norm or not audio_norm:
            return False
        if line_norm in audio_norm:
            return True
        if len(line_norm) <= 4:
            return line_norm in audio_norm

        matcher = difflib.SequenceMatcher(None, line_norm, audio_norm)
        longest = matcher.find_longest_match(0, len(line_norm), 0, len(audio_norm)).size
        if longest >= max(4, int(len(line_norm) * 0.55)):
            return True

        window = min(len(audio_norm), max(len(line_norm) + 8, 14))
        step = max(1, window // 3)
        best = 0.0
        for start in range(0, max(len(audio_norm) - window + 1, 1), step):
            piece = audio_norm[start : start + window]
            best = max(best, difflib.SequenceMatcher(None, line_norm, piece).ratio())
            if best >= 0.68:
                return True
        return False

    def is_likely_narration_summary_line(self, line):
        text = self.clean_subtitle_ocr_text(line)
        if not text:
            return False
        text = re.sub(r"^\[[^\]\n]{1,40}\]\s*", "", text).strip()
        compact = re.sub(r"\s+", "", text)
        if len(compact) < 6:
            return False
        if is_likely_narration_or_commentary_text(compact):
            return True
        if re.search(r"[?？！!]$", compact):
            return False
        if re.match(r"^(你|我|咱|俺|我们|你们|喂|哎|诶|别|不要|快|走|站住|等等|闭嘴|放手|救命|干什么|为什么|怎么|谁)", compact):
            return False
        narrative_starters = (
            "自从",
            "后来",
            "随后",
            "于是",
            "这时",
            "此时",
            "紧接着",
            "与此同时",
            "没想到",
            "原来",
            "为了",
            "因为",
            "由于",
            "当",
            "在",
            "经过",
            "得知",
            "发现",
            "面对",
            "看着",
            "听到",
            "来到",
            "回到",
            "另一边",
            "故事",
            "电影",
        )
        if compact.startswith(narrative_starters):
            return True
        return bool(re.search(r"(之后|以后|过后|同时|最终|终于)$", compact))

    def has_unknown_dialogue_marker(self, line):
        match = re.match(r"^\[([^\]\n]{1,40})\]\s*(.*)$", str(line or "").strip())
        if not match:
            return False
        role, content = match.groups()
        role = self.strip_dialogue_marker_word(role)
        content = content.lstrip()
        for word in ("台词", "对白"):
            if content.startswith(word):
                content = content[len(word) :].lstrip(" \t:：、，,.。—-")
                break
        return bool(content and self.is_unknown_dialogue_role(role))

    def match_role_candidate_in_subtitle_line(self, line, role_candidates):
        compact = re.sub(r"\s+", "", str(line or ""))
        for role in role_candidates or []:
            role = self.strip_dialogue_marker_word(role)
            if not role or self.is_unknown_dialogue_role(role):
                continue
            if role in compact:
                return role
        return ""

    def is_likely_original_dialogue_line(self, line, aggressive=False):
        text = self.clean_subtitle_ocr_text(line)
        if not text:
            return False
        if re.match(r"^\[[^\]\n]{1,40}\]", text):
            return False
        compact = re.sub(r"\s+", "", text)
        if not compact or len(compact) > 28:
            return False
        if is_likely_narration_or_commentary_text(compact):
            return False
        if re.search(r"[?？]$", compact):
            return True
        if re.search(r"(吗|呢|吧|嘛|啦|啊|呀|么)$", compact):
            return True
        if re.match(r"^(喂|哎|诶|别|不要|快|走|站住|等等|闭嘴|放手|救命|干什么|为什么|怎么|谁|你|我|咱|俺|我们|你们)", compact):
            return True
        if aggressive and re.search(r"(你|我|咱|俺|我们|你们|告诉|知道|说|听|看|要不要|是不是|有没有)", compact):
            return True
        return False

    def normalize_subtitle_dialogue_marker_line(self, line):
        line = str(line or "").strip()
        match = re.match(r"^\[([^\]\n]{1,40})\]\s*(.*)$", line)
        if not match:
            return line
        role, content = match.groups()
        role = self.strip_dialogue_marker_word(role)
        content = content.lstrip()
        for word in ("台词", "对白"):
            if content.startswith(word):
                content = content[len(word) :].lstrip(" \t:：、，,.。—-")
                break
        if self.is_unknown_dialogue_role(role):
            return content
        return f"[{role}]{content}"
