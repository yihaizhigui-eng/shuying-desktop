# -*- coding: utf-8 -*-
"""Subtitle dialogue and OCR correction segment apply helpers."""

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

BASE_DIR = Path(".")
AI_SETTINGS_PATH = None
_deps = {}



def configure_subtitle_dialogue_segment_apply_dependencies(**deps):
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


class SubtitleDialogueSegmentApplyMixin:
    def apply_corrected_lines_to_subtitle_segments(self, segments, corrected_lines):
        corrected_lines = [self.clean_subtitle_ocr_text(line) for line in (corrected_lines or [])]
        corrected_lines = [line for line in corrected_lines if line]
        normalized = self.apply_local_subtitle_segment_repairs(segments)
        if not normalized or not corrected_lines:
            return normalized
        slot_count = sum(len(item.get("texts", [])) for item in normalized)
        if len(corrected_lines) == len(normalized):
            for item, line in zip(normalized, corrected_lines):
                item["texts"] = [line]
            return normalized
        if len(corrected_lines) == slot_count:
            cursor = 0
            for item in normalized:
                count = len(item.get("texts", []))
                item["texts"] = corrected_lines[cursor : cursor + count]
                cursor += count
            return normalized
        return normalized

    def apply_dialogue_marked_text_to_subtitle_segments(self, segments, marked_text, preserve_audio_text=False):
        cleaner = self.clean_subtitle_ocr_text
        if preserve_audio_text and hasattr(self, "clean_subtitle_audio_fusion_text"):
            cleaner = self.clean_subtitle_audio_fusion_text
        marked_lines = []
        for raw_line in str(marked_text or "").splitlines():
            line = cleaner(raw_line)
            if line:
                marked_lines.append(line)
        normalized = []
        for item in self.sorted_subtitle_segments(segments or []):
            if not isinstance(item, dict):
                continue
            if preserve_audio_text:
                texts = [cleaner(text) for text in item.get("texts", [])]
                texts = [text for text in texts if text]
            else:
                texts = self.prune_subtitle_noise_texts(item.get("texts", []))
            if not texts:
                continue
            normalized.append(
                {
                    "start_us": int(item.get("start_us", 0) or 0),
                    "end_us": int(item.get("end_us", 0) or 0),
                    "texts": texts,
                }
            )
        if not normalized or not marked_lines:
            return []
        slot_count = sum(len(item.get("texts", [])) for item in normalized)
        if len(marked_lines) == len(normalized):
            for item, line in zip(normalized, marked_lines):
                item["texts"] = [line]
            return normalized
        if len(marked_lines) == slot_count:
            cursor = 0
            for item in normalized:
                count = len(item.get("texts", []))
                item["texts"] = marked_lines[cursor : cursor + count]
                cursor += count
            return normalized
        return []
