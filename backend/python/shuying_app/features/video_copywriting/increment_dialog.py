# -*- coding: utf-8 -*-
"""Video copywriting increment supplement dialog UI."""

from __future__ import annotations

import re
import threading
import tkinter as tk
import unicodedata
from tkinter import messagebox

from shuying_app.ui.components.widgets import RoundedTextButton

_deps = {}
AITransientError = RuntimeError
VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES = 1
VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT = 2.0
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS = 1800
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES = 68
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS = 5200
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS = 14000
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS = 2200



def configure_video_copywriting_increment_dialog_dependencies(**deps):
    global AITransientError, VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES, VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS
    _deps.update(deps)
    AITransientError = deps.get("AITransientError", AITransientError)
    VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES = deps.get("VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES", VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES)
    VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT = deps.get("VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT", VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting increment supplement dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def is_model_placeholder(*args, **kwargs):
    return _dep("is_model_placeholder")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoCopywritingIncrementDialogMixin:
    def open_video_copywriting_increment_supplement_dialog(self):
        if getattr(self, "video_copywriting_increment_supplement_running", False):
            return
        script = self.get_video_copywriting_exportable_script()
        if not script:
            messagebox.showinfo("提示", "请先生成一篇文案，再调整增量。")
            return

        dialog = tk.Toplevel(self)
        dialog.title("增减增量")
        dialog.configure(bg="#08101d")
        dialog.transient(self)
        dialog.grab_set()
        dialog.resizable(False, False)
        self.center_dialog(dialog, 420, 280)
        self.install_window_manager_app_close(dialog, dialog.destroy)
        dialog.bind("<Escape>", lambda _event: dialog.destroy())

        shell = tk.Frame(dialog, bg="#08101d", highlightthickness=1, highlightbackground="#22304a")
        shell.pack(fill=tk.BOTH, expand=True, padx=14, pady=14)
        tk.Label(
            shell,
            text="增减增量",
            bg="#08101d",
            fg=self.colors["text"],
            font=("Microsoft YaHei UI", 13, "bold"),
            anchor="w",
        ).grid(row=0, column=0, columnspan=2, sticky="ew", padx=18, pady=(16, 4))
        current = getattr(self, "video_copywriting_last_script_increment_ratio", None)
        current_text = self.format_wash_increment_ratio_percent(current) if current is not None else "未统计"
        tk.Label(
            shell,
            text=f"当前增量占比：{current_text}。请输入最终目标占比，例如 18、23、25% 或 调到20%。低于当前会减少增量，高于当前会增加增量。",
            bg="#08101d",
            fg="#8fa4bf",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify=tk.LEFT,
            wraplength=350,
        ).grid(row=1, column=0, columnspan=2, sticky="ew", padx=18, pady=(0, 14))
        default_target = "23"
        if current is not None:
            default_target = str(max(5, min(45, round(float(current), 1))))
        value_var = tk.StringVar(value=default_target)
        entry = tk.Entry(
            shell,
            textvariable=value_var,
            bg="#0d1728",
            fg="#f4f7fb",
            insertbackground=self.colors["cyan"],
            relief=tk.FLAT,
            font=("Microsoft YaHei UI", 12, "bold"),
        )
        entry.grid(row=2, column=0, columnspan=2, sticky="ew", padx=18, ipady=8)
        status = tk.Label(shell, text="", bg="#08101d", fg=self.colors["red"], font=("Microsoft YaHei UI", 9), anchor="w")
        status.grid(row=3, column=0, columnspan=2, sticky="ew", padx=18, pady=(8, 0))
        shell.columnconfigure(0, weight=1)

        def confirm():
            target, error = self.parse_video_copywriting_increment_supplement_target(
                value_var.get(),
                current_ratio=getattr(self, "video_copywriting_last_script_increment_ratio", None),
            )
            if error:
                status.configure(text=error)
                return
            dialog.destroy()
            self.start_video_copywriting_increment_supplement(target)

        actions = tk.Frame(shell, bg="#08101d")
        actions.grid(row=4, column=0, columnspan=2, sticky="e", padx=18, pady=(18, 16))
        RoundedTextButton(actions, "取消", dialog.destroy, "#273149", width=78, height=34).pack(side=tk.LEFT, padx=(0, 10))
        RoundedTextButton(actions, "确定调整", confirm, self.colors["green"], width=104, height=34).pack(side=tk.LEFT)
        entry.focus_set()
        entry.select_range(0, tk.END)
        entry.bind("<Return>", lambda _event: confirm())
