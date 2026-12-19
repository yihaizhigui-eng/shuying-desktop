# -*- coding: utf-8 -*-
"""Video copywriting chat input event helpers."""

from __future__ import annotations

import re
import threading
import tkinter as tk
from tkinter import messagebox

_deps = {}
VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = 20
AITransientError = RuntimeError


def configure_video_copywriting_chat_session_input_dependencies(**deps):
    global AITransientError, VIDEO_COPYWRITING_CHAT_MEMORY_TURNS
    _deps.update(deps)
    AITransientError = deps.get("AITransientError", AITransientError)
    VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = deps.get("VIDEO_COPYWRITING_CHAT_MEMORY_TURNS", VIDEO_COPYWRITING_CHAT_MEMORY_TURNS)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting chat workflow dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def is_model_placeholder(*args, **kwargs):
    return _dep("is_model_placeholder")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoCopywritingChatSessionInputMixin:
        def get_video_copywriting_input_placeholder_text(self):
            if getattr(self, "video_copywriting_chat_running", False) or getattr(self, "video_copywriting_increment_supplement_running", False):
                return "当前正在生成，可以先写下一条修改要求；完成后点开始发送"
            if not getattr(self, "video_copywriting_last_result", "").strip():
                return "视频识别完成后，在这里输入文案要求"
            return "输入下一条文案要求，Enter 发送，Shift+Enter 换行"

        def is_video_copywriting_input_placeholder(self, text=None):
            content = self.video_copywriting_input.get("1.0", tk.END).strip() if text is None and hasattr(self, "video_copywriting_input") else str(text or "").strip()
            placeholders = {
                "当前正在生成，可以先写下一条修改要求；完成后点开始发送",
                "视频识别完成后，在这里输入文案要求",
                "输入下一条文案要求，Enter 发送，Shift+Enter 换行",
            }
            return bool(getattr(self, "video_copywriting_input_has_placeholder", False)) or content in placeholders

        def set_video_copywriting_input_placeholder(self, force=False):
            if not hasattr(self, "video_copywriting_input") or not self.video_copywriting_input.winfo_exists():
                return
            current = self.video_copywriting_input.get("1.0", tk.END).strip()
            if current and not self.is_video_copywriting_input_placeholder(current) and not force:
                return
            self.video_copywriting_input.delete("1.0", tk.END)
            self.video_copywriting_input.insert("1.0", self.get_video_copywriting_input_placeholder_text())
            self.video_copywriting_input_has_placeholder = True
            self.video_copywriting_input.configure(fg="#6f819a", insertbackground=self.colors["cyan"])

        def clear_video_copywriting_input_placeholder(self):
            if not hasattr(self, "video_copywriting_input") or not self.video_copywriting_input.winfo_exists():
                return
            if not self.is_video_copywriting_input_placeholder():
                return
            self.video_copywriting_input.delete("1.0", tk.END)
            self.video_copywriting_input_has_placeholder = False
            self.video_copywriting_input.configure(fg="#dbe8f7", insertbackground=self.colors["cyan"])

        def on_video_copywriting_input_focus_in(self, _event=None):
            self.clear_video_copywriting_input_placeholder()

        def on_video_copywriting_input_focus_out(self, _event=None):
            if not self.get_video_copywriting_input_text():
                self.set_video_copywriting_input_placeholder(force=True)

        def on_video_copywriting_input_keypress(self, event=None):
            if not self.is_video_copywriting_input_placeholder():
                return None
            keysym = getattr(event, "keysym", "") if event is not None else ""
            ignored = {"Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Escape", "Tab", "Left", "Right", "Up", "Down", "Home", "End", "Prior", "Next"}
            if keysym in ignored:
                return None
            self.clear_video_copywriting_input_placeholder()
            return None

        def get_video_copywriting_input_text(self):
            if not hasattr(self, "video_copywriting_input") or not self.video_copywriting_input.winfo_exists():
                return ""
            text = self.video_copywriting_input.get("1.0", tk.END).strip()
            if self.is_video_copywriting_input_placeholder(text):
                return ""
            return text

        def on_video_copywriting_send_button(self):
            if getattr(self, "video_copywriting_chat_running", False):
                self.stop_video_copywriting_chat_generation()
                return
            if getattr(self, "video_copywriting_increment_supplement_running", False):
                self.stop_video_copywriting_increment_supplement()
                return
            self.send_video_copywriting_message()

        def on_video_copywriting_input_return(self, _event=None):
            if getattr(self, "video_copywriting_chat_running", False) or getattr(self, "video_copywriting_increment_supplement_running", False):
                return "break"
            self.send_video_copywriting_message()
            return "break"

        def on_video_copywriting_input_shift_return(self, _event=None):
            if hasattr(self, "video_copywriting_input") and self.video_copywriting_input.winfo_exists():
                self.clear_video_copywriting_input_placeholder()
                self.video_copywriting_input.insert(tk.INSERT, "\n")
            return "break"
