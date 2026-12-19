# -*- coding: utf-8 -*-
"""Subtitle OCR workbench bridge helpers."""

from __future__ import annotations

import html
import os
import re
import subprocess
import threading
import tkinter as tk
import unicodedata
from pathlib import Path
from tkinter import filedialog, messagebox

BASE_DIR = Path(".")


def configure_subtitle_text_processing_bridge_dependencies(**deps):
    global BASE_DIR
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)


class SubtitleTextProcessingBridgeMixin:
        def get_script(self):
            return self.editor.get("1.0", tk.END).strip()

        def get_movie_name(self):
            return self.movie_name.get().strip() or "[电影名字]"

        def get_presenter_name(self):
            profile = self.get_presenter_profile()
            return self.extract_presenter_signature(profile) or profile or ""

        def get_presenter_profile(self):
            if not hasattr(self, "presenter_name"):
                return ""
            return self.normalize_presenter_profile_text(self.presenter_name.get())

        def normalize_presenter_profile_text(self, text):
            text = re.sub(r"\s+", " ", str(text or "")).strip()
            return text.strip(" ，,。.!！?？；;：:")

        def ensure_presenter_sentence(self, text):
            text = self.normalize_presenter_profile_text(text)
            if not text:
                return ""
            if re.search(r"[。.!！?？]$", text):
                return text
            return f"{text}。"

        def extract_presenter_signature(self, text):
            text = self.normalize_presenter_profile_text(text)
            if not text:
                return ""
            patterns = (
                r"(?:大家好|各位好|哈喽|hello|hi|嗨)?[，,。\s!！]*我是\s*([^，,。.!！?？；;\s]{1,16})",
                r"(?:这里是|我是你们的)\s*([^，,。.!！?？；;\s]{1,16})",
            )
            for pattern in patterns:
                match = re.search(pattern, text, flags=re.IGNORECASE)
                if match:
                    return self.normalize_presenter_profile_text(match.group(1))

            first_clause = re.split(r"[，,。.!！?？；;：:\s]", text, maxsplit=1)[0].strip()
            if 1 <= len(first_clause) <= 12:
                return first_clause
            return text[:16].strip()

        def format_presenter_intro_line(self, text):
            profile = self.normalize_presenter_profile_text(text)
            if not profile:
                return ""
            if re.match(r"^(?:大家好|各位好|哈喽|hello|hi|嗨)[，,。\s!！]*(?:我是|这里是)", profile, flags=re.IGNORECASE):
                return self.ensure_presenter_sentence(profile)
            if re.match(r"^(?:我是|这里是)", profile):
                return self.ensure_presenter_sentence(f"大家好，{profile}")
            return self.ensure_presenter_sentence(f"大家好，我是{profile}")

        def build_presenter_movie_intro_sentence(self, movie_name="", presenter_name=None, presenter_intro=None):
            intro_source = presenter_intro if presenter_intro is not None else presenter_name
            intro = self.format_presenter_intro_line(intro_source or self.get_presenter_profile() or self.get_presenter_name())
            movie_name = str(movie_name or "").strip()
            if not intro or not movie_name:
                return intro
            body = intro.rstrip("。.!！?？")
            if re.search(rf"(?:讲|聊|解说|分析)《?{re.escape(movie_name)}》?", body):
                return self.ensure_presenter_sentence(body)
            return self.ensure_presenter_sentence(f"{body}，今天我们讲《{movie_name}》")

        def get_presenter_context(self):
            profile = self.get_presenter_profile()
            name = self.extract_presenter_signature(profile) or profile or ""
            return {
                "presenter_name": name,
                "presenter_profile": profile or name,
                "presenter_intro": self.format_presenter_intro_line(profile or name),
            }

        def get_reference_link(self):
            return self.reference_link.get().strip() or "未填写"

        def refresh_all(self):
            if hasattr(self, "stats_label") and self.stats_label.winfo_exists():
                self.update_stats()
            if self.prompt_step_buttons or (hasattr(self, "prompt_title") and self.prompt_title.winfo_exists()):
                self.refresh_prompt()
            self.update_wash_output_actions()

        def apply_pending_subtitle_text(self):
            if not self.pending_subtitle_text:
                return
            if not getattr(self, "pending_subtitle_text_for_writing", False):
                return
            writing_module = str(getattr(self, "pending_subtitle_text_writing_module", "") or "").strip()
            if writing_module and writing_module != getattr(self, "active_module", ""):
                return
            if not hasattr(self, "editor") or not self.editor.winfo_exists():
                return
            current = self.editor.get("1.0", tk.END).strip()
            if current:
                return
            self.editor.delete("1.0", tk.END)
            self.editor.insert("1.0", self.pending_subtitle_text)
            if self.subtitle_path.get() and hasattr(self, "video_label") and self.video_label.winfo_exists():
                count = len([line for line in self.pending_subtitle_text.splitlines() if line.strip()])
                prefix = "原文" if getattr(self, "active_module", "") == "selected" else "修改前"
                self.video_label.configure(text=f"{prefix}：{os.path.basename(self.subtitle_path.get())} · {count} 行", fg="#a8d8ff")
            if self.subtitle_path.get() and hasattr(self, "subtitle_label") and self.subtitle_label.winfo_exists():
                label = "精选成稿：等待生成" if getattr(self, "active_module", "") == "selected" else "修改后：等待生成"
                self.set_wash_result_label(label, "#a8d8ff")
            if hasattr(self, "result_editor") and self.result_editor.winfo_exists():
                label = "精选成稿：等待生成" if getattr(self, "active_module", "") == "selected" else "修改后：等待生成"
                self.clear_wash_output(label)

        def update_stats(self):
            if not hasattr(self, "stats_label") or not self.stats_label.winfo_exists():
                return
            self.stats_label.configure(text=self.format_wash_text_stats(self.get_script()))
