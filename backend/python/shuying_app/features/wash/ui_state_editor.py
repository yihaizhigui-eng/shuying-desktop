# -*- coding: utf-8 -*-
"""Wash editor line selection and dialogue mark state helpers."""

from __future__ import annotations

import re
import tkinter as tk
from tkinter import messagebox

_deps = {}


def configure_wash_ui_state_editor_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash UI state dependency not configured: {name}")
    return value


def rounded_gradient_rect(*args, **kwargs):
    return _dep("rounded_gradient_rect")(*args, **kwargs)


def rounded_rect(*args, **kwargs):
    return _dep("rounded_rect")(*args, **kwargs)

class WashUIStateEditorMixin:
    def selected_line_indexes(self):
        try:
            start = self.editor.index("sel.first linestart")
            end = self.editor.index("sel.last lineend")
        except tk.TclError:
            cursor = self.editor.index("insert")
            start = self.editor.index(f"{cursor} linestart")
            end = self.editor.index(f"{cursor} lineend")
        return start, end

    def replace_selected_lines(self, transform):
        start, end = self.selected_line_indexes()
        selected = self.editor.get(start, end)
        if not selected.strip():
            messagebox.showinfo("提示", "请先选中要处理的字幕行。")
            return

        next_text = "\n".join(transform(line) if line.strip() else line for line in selected.split("\n"))
        self.editor.delete(start, end)
        self.editor.insert(start, next_text)
        self.editor.tag_remove(tk.SEL, "1.0", tk.END)
        self.editor.tag_add(tk.SEL, start, f"{start}+{len(next_text)}c")
        self.editor.mark_set(tk.INSERT, f"{start}+{len(next_text)}c")
        self.editor.focus_set()
        self.refresh_all()

    def mark_dialogue(self):
        role = self.role_name.get().strip()
        if not role:
            messagebox.showinfo("提示", "先填写角色名。")
            return

        def transform(line):
            clean = re.sub(r"^\[[^\]]+\]\s*", "", self.normalize_dialogue_marker_format(line))
            return f"[{role}]{clean.lstrip()}"

        self.replace_selected_lines(transform)

    def remove_dialogue_mark(self):
        self.replace_selected_lines(lambda line: re.sub(r"^\[[^\]]+\]\s*", "", self.normalize_dialogue_marker_format(line)))

    def set_step(self, step):
        self.active_step.set(step)
        self.refresh_prompt()
