# -*- coding: utf-8 -*-
"""Dialogue check marker normalization and sanitizing."""

from __future__ import annotations

import concurrent.futures
import difflib
import os
import re
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

from shuying_app.features.subtitle_ocr.subtitle_identity_catalog import (
    is_usable_subtitle_identity_label,
)

_deps = {}
AI_SETTINGS_PATH = Path("ai_settings.json")


def configure_dialogue_ai_review_markers_dependencies(**deps):
    global AI_SETTINGS_PATH
    _deps.update(deps)
    AI_SETTINGS_PATH = deps.get("AI_SETTINGS_PATH", AI_SETTINGS_PATH)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"dialogue check AI review dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def AggregateAIAPI(*args, **kwargs):
    return _dep("AggregateAIAPI")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


class DialogueCheckAIReviewMarkersMixin:
    def extract_corrected_txt_from_ai_result(self, text):
        text = str(text or "").strip()
        if not text:
            return ""
        match = re.search(r"```(?:txt|text)?\s*(.*?)```", text, re.S | re.I)
        if match:
            return self.normalize_dialogue_marker_format(match.group(1).strip())
        for marker in ("修正后的完整 TXT：", "修正后的完整TXT：", "修正后的 TXT：", "修正结果："):
            if marker in text:
                return self.normalize_dialogue_marker_format(text.split(marker, 1)[1].strip())
        return self.normalize_dialogue_marker_format(text)

    def normalize_dialogue_marker_format(self, text):
        normalized_lines = []
        for line in str(text or "").splitlines():
            match = re.match(r"^(\s*)\[([^\]\n]{1,40})\]\s*(.*)$", line)
            if not match:
                normalized_lines.append(line)
                continue
            indent, role, content = match.groups()
            role = self.strip_dialogue_marker_word(role)
            content = content.lstrip()
            for word in ("台词", "对白"):
                if content.startswith(word):
                    content = content[len(word) :].lstrip(" \t:：、，,.。—-")
                    break
            if self.is_unknown_dialogue_role(role):
                normalized_lines.append(f"{indent}{content}".rstrip())
                continue
            if role:
                normalized_lines.append(f"{indent}[{role}]{content}")
            else:
                normalized_lines.append(line)
        return "\n".join(line for line in normalized_lines if str(line or "").strip()).strip()

    def split_dialogue_marker_body(self, line):
        line = str(line or "").strip()
        match = re.match(r"^\[([^\]\n]{1,40})\]\s*(.*)$", line)
        if not match:
            return "", self.clean_subtitle_ocr_text(line)
        role, content = match.groups()
        role = self.strip_dialogue_marker_word(role)
        content = content.lstrip()
        for word in ("台词", "对白"):
            if content.startswith(word):
                content = content[len(word) :].lstrip(" \t:：、，,.。—-")
                break
        body = self.clean_subtitle_ocr_text(content)
        if self.is_unknown_dialogue_role(role):
            return "", body
        return role, body

    def join_dialogue_marker_body(self, role, body):
        body = self.clean_subtitle_ocr_text(body)
        role = self.strip_dialogue_marker_word(role)
        if role and body and not self.is_unknown_dialogue_role(role):
            return f"[{role}]{body}"
        return body

    def sanitize_dialogue_ai_correction(self, pair, corrected_text):
        corrected_lines = self.clean_subtitle_lines(self.normalize_dialogue_marker_format(corrected_text))
        original_lines = self.clean_subtitle_lines((pair or {}).get("txt", {}).get("text", ""))
        if not corrected_lines or not original_lines:
            return self.normalize_dialogue_marker_format(corrected_text)
        if len(corrected_lines) == len(original_lines):
            safe_lines = [
                self.sanitize_dialogue_ai_line(original, corrected)
                for original, corrected in zip(original_lines, corrected_lines)
            ]
            return self.normalize_dialogue_marker_format("\n".join(safe_lines))

        safe_lines = []
        used_original_indexes = set()
        original_bodies = [self.split_dialogue_marker_body(line)[1] for line in original_lines]
        for corrected in corrected_lines:
            _corrected_role, corrected_body = self.split_dialogue_marker_body(corrected)
            corrected_norm = self.normalize_subtitle_line(corrected_body)
            best_index = -1
            best_score = 0.0
            for index, original_body in enumerate(original_bodies):
                if index in used_original_indexes:
                    continue
                original_norm = self.normalize_subtitle_line(original_body)
                if not original_norm or not corrected_norm:
                    continue
                score = difflib.SequenceMatcher(None, original_norm, corrected_norm, autojunk=False).ratio()
                if score > best_score:
                    best_score = score
                    best_index = index
            if best_index >= 0 and best_score >= 0.62:
                used_original_indexes.add(best_index)
                safe_lines.append(self.sanitize_dialogue_ai_line(original_lines[best_index], corrected))
            else:
                safe_lines.append(corrected)
        return self.normalize_dialogue_marker_format("\n".join(safe_lines))

    def sanitize_dialogue_ai_line(self, original_line, corrected_line):
        original_role, original_body = self.split_dialogue_marker_body(original_line)
        corrected_role, corrected_body = self.split_dialogue_marker_body(corrected_line)
        if not corrected_body:
            return self.join_dialogue_marker_body(original_role, original_body)
        if self.is_safe_subtitle_ocr_correction(original_body, corrected_body):
            return self.join_dialogue_marker_body(corrected_role, corrected_body)
        return self.join_dialogue_marker_body(corrected_role, original_body)

    def is_unknown_dialogue_role(self, role):
        return not is_usable_subtitle_identity_label(role)

    def normalize_selected_dialogue_format(self, text):
        blocked_roles = {
            "要求",
            "注意",
            "提示",
            "备注",
            "剧情",
            "开头",
            "结尾",
            "标题",
            "主题",
            "文案",
            "片名",
            "作品名",
            "个人IP",
            "个人 IP",
            "增量",
            "格式",
            "规则",
        }
        normalized_lines = []
        for line in self.normalize_dialogue_marker_format(text).splitlines():
            if re.match(r"^\s*\[[^\]]+\]\S", line):
                normalized_lines.append(line)
                continue
            match = re.match(r"^(\s*)([\u4e00-\u9fffA-Za-z0-9·•《》（）()]{1,18})\s*[：:]\s*(\S.*)$", line)
            if not match:
                normalized_lines.append(line)
                continue
            indent, role, content = match.groups()
            role = self.strip_dialogue_marker_word(role)
            if not role or role in blocked_roles:
                normalized_lines.append(line)
                continue
            normalized_lines.append(f"{indent}[{role}]{content.lstrip()}")
        return "\n".join(normalized_lines).strip()

    def normalize_current_selected_script(self):
        if not hasattr(self, "editor") or not self.editor.winfo_exists():
            return
        source = self.get_script()
        if not source:
            messagebox.showinfo("提示", "请先导入或粘贴普通解说 TXT。")
            return
        normalized = self.normalize_selected_dialogue_format(source)
        self.editor.delete("1.0", tk.END)
        self.editor.insert("1.0", normalized)
        self.editor.edit_modified(False)
        self.refresh_all()
        self.set_wash_status("对白格式已规范为：[角色名]台词。", "#66f2a6")

    def strip_dialogue_marker_word(self, role):
        role = str(role or "").strip().rstrip(" :：_—-")
        for word in ("台词", "对白"):
            if role.endswith(word):
                role = role[: -len(word)].strip().rstrip(" :：_—-")
                break
        return role.strip()
