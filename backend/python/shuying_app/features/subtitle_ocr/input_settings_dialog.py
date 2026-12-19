# -*- coding: utf-8 -*-
"""Subtitle OCR settings dialog helpers."""

from __future__ import annotations

import os
import re
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from shuying_app.ui.components.widgets import OcrPillButton, StyledDropdown

_deps = {}


def configure_subtitle_input_settings_dialog_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle OCR input/settings dependency not configured: {name}")
    return value


def get_tkinterdnd_module(*args, **kwargs):
    return _dep("get_tkinterdnd_module")(*args, **kwargs)


class SubtitleInputSettingsDialogMixin:
        def coerce_positive_int_setting(self, variable, default, minimum, maximum):
            try:
                value = int(str(variable.get()).strip())
            except (tk.TclError, TypeError, ValueError):
                value = default
            value = max(minimum, min(value, maximum))
            variable.set(str(value))
            return value

        def get_subtitle_ocr_fps(self):
            if self.subtitle_turbo_mode_var.get():
                self.subtitle_fps_var.set("5")
                return 5
            if self.subtitle_fast_mode_var.get():
                self.subtitle_fps_var.set("8")
                return 8
            return self.coerce_positive_int_setting(self.subtitle_fps_var, 12, 1, 60)

        def get_subtitle_min_ms(self):
            return self.coerce_positive_int_setting(self.subtitle_min_ms_var, 250, 100, 10000)

        def get_subtitle_export_format(self):
            value = str(self.subtitle_export_format_var.get()).strip().upper()
            if value not in {"SRT", "ASS", "TXT"}:
                value = "SRT"
                self.subtitle_export_format_var.set(value)
            return value.lower()

        def set_subtitle_speed_mode(self, mode):
            if mode == "fast":
                if self.subtitle_fast_mode_var.get():
                    self.subtitle_turbo_mode_var.set(False)
                    self.subtitle_fps_var.set("8")
                elif not self.subtitle_turbo_mode_var.get():
                    self.subtitle_fps_var.set("12")
            elif mode == "turbo":
                if self.subtitle_turbo_mode_var.get():
                    self.subtitle_fast_mode_var.set(False)
                    self.subtitle_fps_var.set("5")
                elif not self.subtitle_fast_mode_var.get():
                    self.subtitle_fps_var.set("12")

        def normalize_subtitle_settings(self):
            fps = self.get_subtitle_ocr_fps()
            min_ms = self.get_subtitle_min_ms()
            export_format = self.get_subtitle_export_format().upper()
            if fps == 8:
                self.subtitle_fast_mode_var.set(True)
                self.subtitle_turbo_mode_var.set(False)
            elif fps == 5:
                self.subtitle_fast_mode_var.set(False)
                self.subtitle_turbo_mode_var.set(True)
            elif not self.subtitle_fast_mode_var.get() and not self.subtitle_turbo_mode_var.get():
                self.subtitle_fps_var.set(str(fps))
            return fps, min_ms, export_format

        def save_subtitle_settings_from_dialog(self, status_label=None, close_after=False):
            fps, min_ms, export_format = self.normalize_subtitle_settings()
            if status_label and status_label.winfo_exists():
                status_label.configure(text=f"已保存：{fps} FPS / {min_ms} 毫秒 / {export_format}", fg="#66f2a6")
            self.set_subtitle_ocr_status(f"提取设置已保存：{fps} FPS，最短 {min_ms}ms，批量导出 {export_format}")
            if close_after and self.subtitle_settings_dialog and self.subtitle_settings_dialog.winfo_exists():
                self.subtitle_settings_dialog.destroy()
                self.subtitle_settings_dialog = None

        def show_subtitle_settings_dialog(self):
            if self.subtitle_settings_dialog and self.subtitle_settings_dialog.winfo_exists():
                self.subtitle_settings_dialog.lift()
                self.subtitle_settings_dialog.focus_force()
                return

            dialog = self.make_ocr_dialog("提取设置", 760, 540)
            self.subtitle_settings_dialog = dialog
            dialog.columnconfigure(0, weight=1)

            def close_dialog():
                self.subtitle_settings_dialog = None
                dialog.destroy()

            self.install_window_manager_app_close(dialog, close_dialog)

            head = tk.Frame(dialog, bg="#28273a")
            head.grid(row=0, column=0, sticky="ew", padx=24, pady=(18, 12))
            head.columnconfigure(0, weight=1)
            tk.Label(head, text="提取设置", bg="#28273a", fg="#a493ff", font=("Microsoft YaHei UI", 16, "bold")).grid(row=0, column=0, sticky="w")
            OcrPillButton(head, "关闭", close_dialog, "#3a394b", "#464459", width=74).grid(row=0, column=1, sticky="e")
            tk.Frame(dialog, bg="#3b394d", height=1).grid(row=1, column=0, sticky="ew")

            card = tk.Frame(dialog, bg="#1a1929", highlightthickness=1, highlightbackground="#3b394d")
            card.grid(row=2, column=0, sticky="ew", padx=24, pady=(18, 18))
            card.columnconfigure(1, weight=1)

            check_style = {
                "bg": "#1a1929",
                "fg": "#f4f1ff",
                "activebackground": "#1a1929",
                "activeforeground": "#ffffff",
                "selectcolor": "#1a1929",
                "font": ("Microsoft YaHei UI", 10, "bold"),
            }

            tk.Checkbutton(
                card,
                text="拖入视频时，自动分析字幕锚点",
                variable=self.subtitle_auto_anchor_var,
                **check_style,
            ).grid(row=0, column=0, columnspan=2, sticky="w", padx=18, pady=(18, 14))

            def setting_label(row, text):
                tk.Label(card, text=text, bg="#1a1929", fg="#f4f1ff", font=("Microsoft YaHei UI", 10, "bold")).grid(
                    row=row, column=0, sticky="w", padx=(18, 12), pady=8
                )

            def setting_entry(row, variable, width=10):
                entry = tk.Entry(
                    card,
                    textvariable=variable,
                    width=width,
                    bd=0,
                    bg="#1f1d2f",
                    fg="#ffffff",
                    insertbackground="#746cff",
                    font=("Consolas", 11, "bold"),
                )
                entry.grid(row=row, column=1, sticky="w", pady=8, ipady=6)
                return entry

            setting_label(1, "字幕检测频率(FPS):")
            setting_entry(1, self.subtitle_fps_var)
            setting_label(2, "字幕最短时间(毫秒):")
            setting_entry(2, self.subtitle_min_ms_var)

            setting_label(3, "OCR识别模型:")
            StyledDropdown(card, self.subtitle_ocr_model_var, ["PaddleOCR (默认)"], width=190).grid(row=3, column=1, sticky="w", pady=8)

            tk.Checkbutton(
                card,
                text="加速模式 (8 FPS，提速约25%)",
                variable=self.subtitle_fast_mode_var,
                command=lambda: self.set_subtitle_speed_mode("fast"),
                **check_style,
            ).grid(row=4, column=0, columnspan=2, sticky="w", padx=18, pady=(12, 8))
            tk.Checkbutton(
                card,
                text="⚡ 极速模式 (5 FPS，提速约50%)",
                variable=self.subtitle_turbo_mode_var,
                command=lambda: self.set_subtitle_speed_mode("turbo"),
                **check_style,
            ).grid(row=5, column=0, columnspan=2, sticky="w", padx=18, pady=8)

            setting_label(6, "批量导出格式:")
            StyledDropdown(card, self.subtitle_export_format_var, ["SRT", "ASS", "TXT"], width=104).grid(row=6, column=1, sticky="w", pady=(8, 24))

            bottom = tk.Frame(dialog, bg="#28273a")
            bottom.grid(row=3, column=0, sticky="ew", padx=24, pady=(2, 30))
            bottom.columnconfigure(0, weight=1)
            status = tk.Label(bottom, text="", bg="#28273a", fg="#aaa7bb", font=("Microsoft YaHei UI", 9), anchor="w")
            status.grid(row=0, column=0, sticky="ew")
            OcrPillButton(bottom, "保存", lambda: self.save_subtitle_settings_from_dialog(status, False), "#13af7a", "#18c98c", width=92).grid(
                row=0, column=1, padx=(12, 10)
            )
            OcrPillButton(bottom, "保存并关闭", lambda: self.save_subtitle_settings_from_dialog(status, True), "#746cff", "#8278ff", width=116).grid(
                row=0, column=2
            )
