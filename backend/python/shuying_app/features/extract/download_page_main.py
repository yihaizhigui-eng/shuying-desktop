# -*- coding: utf-8 -*-
"""Video extract current downloader page construction."""

from __future__ import annotations

import os
import re
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox

from shuying_app.config.paths import user_desktop_dir
from shuying_app.ui.components.widgets import (
    IconActionButton,
    InstallButton,
    MiniCopyButton,
    OcrPillButton,
    PillNextButton,
    RoundedPanel,
    Stamp,
    StatusPill,
    StepLineBadge,
    WideCopyButton,
    rounded_rect,
)

_deps = {}
EXTENSION_STORE_URL = ""
VIDEO_EXTRACT_DOWNLOAD_DIR = user_desktop_dir()


def configure_extract_download_main_page_dependencies(**deps):
    global EXTENSION_STORE_URL, VIDEO_EXTRACT_DOWNLOAD_DIR
    _deps.update(deps)
    EXTENSION_STORE_URL = deps.get("EXTENSION_STORE_URL", EXTENSION_STORE_URL)
    VIDEO_EXTRACT_DOWNLOAD_DIR = deps.get("VIDEO_EXTRACT_DOWNLOAD_DIR", VIDEO_EXTRACT_DOWNLOAD_DIR)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"extract workflow dependency not configured: {name}")
    return value


def get_extension_dir(*args, **kwargs):
    return _dep("get_extension_dir")(*args, **kwargs)


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


class ExtractDownloadMainPageMixin:
        def _build_video_extract_downloader_page(self, parent):
            parent.columnconfigure(0, weight=1)
            for row in range(4):
                parent.rowconfigure(row, weight=0)

            intro = tk.Frame(parent, bg=self.colors["app"], height=190)
            self.extract_intro = intro
            intro.grid(row=0, column=0, sticky="ew")
            intro.grid_propagate(False)
            intro.columnconfigure(0, weight=1)

            copy = tk.Frame(intro, bg=self.colors["app"])
            self.extract_intro_copy = copy
            copy.grid(row=0, column=0, sticky="nw", pady=(34, 0))
            StepLineBadge(copy, self.colors, "STEP 2 / 4").pack(anchor="w", pady=(0, 6))
            tk.Label(
                copy,
                text="视频提取",
                bg=self.colors["app"],
                fg=self.colors["text"],
                font=("Microsoft YaHei UI", 30, "bold"),
            ).pack(anchor="w")
            tk.Label(
                copy,
                text="粘贴抖音公开视频，批量下载请上传 TXT，选择清晰度后下载无水印视频",
                bg=self.colors["app"],
                fg=self.colors["muted"],
                font=("Microsoft YaHei UI", 12),
            ).pack(anchor="w", pady=(4, 0))

            main_panel = RoundedPanel(parent, self.colors, "#0d1f30", "#09a8d5", radius=18, height=428)
            self.extract_download_panel = main_panel
            main_panel.grid(row=1, column=0, sticky="ew", padx=(24, 24), pady=(28, 20))
            main = main_panel.content
            main.columnconfigure(0, weight=1)

            head = tk.Frame(main, bg="#0d1f30")
            head.grid(row=0, column=0, sticky="ew", pady=(18, 0))
            head.columnconfigure(0, weight=1)
            icon = tk.Canvas(head, width=82, height=82, bg="#0d1f30", highlightthickness=0)
            icon.grid(row=0, column=0, pady=(0, 4))
            rounded_rect(icon, 6, 6, 76, 76, 35, "#07382e", "#19d99b", 1)
            icon.create_line(41, 22, 41, 52, fill="#8dffd1", width=5, capstyle=tk.ROUND)
            icon.create_line(27, 40, 41, 54, 55, 40, fill="#8dffd1", width=5, capstyle=tk.ROUND, joinstyle=tk.ROUND)
            tk.Label(
                head,
                text="粘贴抖音链接，下载无水印视频",
                bg="#0d1f30",
                fg=self.colors["text"],
                font=("Microsoft YaHei UI", 24, "bold"),
            ).grid(row=1, column=0, pady=(0, 4))
            tk.Label(
                head,
                text="单个链接直接粘贴；批量下载请上传 TXT 文件",
                bg="#0d1f30",
                fg="#91a9bf",
                font=("Microsoft YaHei UI", 10),
            ).grid(row=2, column=0)

            input_shell = tk.Frame(main, bg="#061321", highlightthickness=1, highlightbackground="#2b5c80")
            input_shell.grid(row=1, column=0, sticky="", pady=(30, 0))
            input_shell.configure(width=760, height=62)
            input_shell.grid_propagate(False)
            input_shell.columnconfigure(0, weight=1)
            self.extract_url_entry = tk.Entry(
                input_shell,
                textvariable=self.extract_url_var,
                bg="#061321",
                fg="#d9e8f5",
                insertbackground="#21d7f3",
                relief=tk.FLAT,
                font=("Microsoft YaHei UI", 12),
            )
            self.extract_url_entry.grid(row=0, column=0, sticky="ew", padx=28, pady=18)
            self.extract_url_placeholder = "粘贴一个视频链接，自动下载无水印视频"
            self.prepare_extract_url_placeholder()
            self.extract_url_entry.bind("<FocusIn>", self.clear_extract_url_placeholder)
            self.extract_url_entry.bind("<FocusOut>", self.handle_extract_url_focus_out)
            self.extract_url_entry.bind("<<Paste>>", self.schedule_extract_url_normalize)
            self.extract_url_entry.bind("<Control-v>", self.schedule_extract_url_normalize)
            self.extract_url_entry.bind("<KeyRelease>", self.schedule_extract_url_normalize)

            option_row = tk.Frame(main, bg="#0d1f30")
            option_row.grid(row=2, column=0, sticky="", pady=(30, 0))
            tk.Label(
                option_row,
                text="清晰度",
                bg="#0d1f30",
                fg=self.colors["text"],
                font=("Microsoft YaHei UI", 10, "bold"),
            ).grid(row=0, column=0, sticky="w", padx=(0, 28))
            self.extract_quality_buttons = {}
            for col, (label, value, width) in enumerate((
                ("1080P", "1080p", 120),
                ("720P", "720p", 120),
                ("480P", "480p", 120),
                ("原始清晰度", "best", 150),
            ), start=1):
                button = OcrPillButton(
                    option_row,
                    label,
                    lambda value=value: self.set_extract_quality(value),
                    "#102238",
                    "#17314e",
                    width=width,
                )
                button.grid(row=0, column=col, padx=(0, 14))
                self.extract_quality_buttons[value] = button
            self.refresh_extract_quality_buttons()

            action_row = tk.Frame(main, bg="#0d1f30")
            action_row.grid(row=3, column=0, sticky="", pady=(26, 0))
            self.extract_start_button = OcrPillButton(action_row, "开始下载", self.start_extract_video_download, "#13af7a", "#18c98c", width=220)
            self.extract_clipboard_button = OcrPillButton(action_row, "读取剪贴板", self.read_clipboard_to_extract_url, "#102238", "#17314e", width=220)
            self.extract_batch_button = OcrPillButton(action_row, "上传 TXT", self.choose_extract_batch_txt, "#102238", "#17314e", width=220)
            self.extract_output_button = OcrPillButton(action_row, "保存位置", self.choose_extract_output_dir, "#102238", "#17314e", width=230)
            for col, button in enumerate((
                self.extract_start_button,
                self.extract_clipboard_button,
                self.extract_batch_button,
                self.extract_output_button,
            )):
                button.grid(row=0, column=col, padx=(0, 20 if col < 3 else 0))
            self.extract_action_buttons = [
                self.extract_start_button,
                self.extract_clipboard_button,
                self.extract_batch_button,
                self.extract_output_button,
            ]

            hints_panel = RoundedPanel(parent, self.colors, "#07111e", "#243d58", radius=13, height=80)
            self.extract_hints_panel = hints_panel
            hints_panel.grid(row=2, column=0, sticky="ew", padx=(24, 24), pady=(0, 20))
            hints = hints_panel.content
            for col in range(4):
                hints.columnconfigure(col, weight=1)
            for col, (text, color) in enumerate((
                ("✓ 默认无水印下载", self.colors["green"]),
                ("✓ 上传 TXT 批量下载", "#9fb3c9"),
                ("✓ 新引擎下载", "#9fb3c9"),
            )):
                tk.Label(hints, text=text, bg="#07111e", fg=color, font=("Microsoft YaHei UI", 10, "bold" if col == 0 else "normal")).grid(
                    row=0, column=col, sticky="w", padx=(26 if col == 0 else 0, 0), pady=(14, 2)
                )
            tk.Label(
                hints,
                text="粘贴链接后交给内嵌下载引擎处理；直链流媒体会自动切到专用下载器。",
                bg="#07111e",
                fg="#91a9bf",
                font=("Microsoft YaHei UI", 10),
            ).grid(row=1, column=0, columnspan=3, sticky="w", padx=(26, 0), pady=(0, 8))
            self.extract_next_button = OcrPillButton(
                hints,
                "进入提取字幕 →",
                self.go_to_subtitle_after_extract,
                "#0b1625",
                "#111b2b",
                width=250,
            )
            self.extract_next_button.grid(row=0, column=3, rowspan=2, sticky="e", padx=(0, 26), pady=(16, 0))

            status_panel = RoundedPanel(parent, self.colors, "#081525", "#24415e", radius=13, height=58)
            self.extract_status_panel = status_panel
            status_panel.grid(row=3, column=0, sticky="ew", padx=(24, 24), pady=(0, 14))
            status = status_panel.content
            status.columnconfigure(1, weight=1)
            tk.Label(status, text="当前任务", bg="#081525", fg=self.colors["text"], font=("Microsoft YaHei UI", 10, "bold")).grid(
                row=0, column=0, sticky="w", padx=(26, 28), pady=(15, 0)
            )
            self.extract_status_label = tk.Label(status, textvariable=self.extract_status_var, bg="#081525", fg="#9fb3c9", font=("Microsoft YaHei UI", 10))
            self.extract_status_label.grid(row=0, column=1, sticky="w", pady=(15, 0))
            self.extract_progress_canvas = tk.Canvas(status, width=180, height=12, bg="#081525", highlightthickness=0)
            self.extract_progress_canvas.grid(row=0, column=2, sticky="e", padx=(12, 16), pady=(17, 0))
            self.extract_output_label = tk.Label(
                status,
                text=f"下载目录：{self.get_extract_output_display_name(self.extract_output_dir_var.get())}",
                bg="#0d1f34",
                fg="#d9e8f5",
                font=("Microsoft YaHei UI", 9, "bold"),
                padx=20,
                pady=5,
            )
            self.extract_output_label.grid(row=0, column=3, sticky="e", padx=(0, 26), pady=(10, 0))
            self.set_extract_progress(0)
            self.refresh_extract_next_button()
            self._bind_body_mousewheel_tree(parent)
            self.schedule_responsive_layout()
