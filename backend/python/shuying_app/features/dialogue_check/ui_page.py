# -*- coding: utf-8 -*-
"""Dialogue check page construction."""

from __future__ import annotations

import math
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

from shuying_app.ui.components.widgets import RoundedPanel, RoundedTextButton, StepLineBadge, StyledDropdown, get_icon, rounded_gradient_rect, rounded_rect


class DialogueCheckUIPageMixin:
    def _build_dialogue_page(self, parent):
        intro = tk.Frame(parent, bg=self.colors["app"], height=190)
        self.dialogue_intro = intro
        intro.grid(row=0, column=0, sticky="ew")
        intro.grid_propagate(False)
        intro.columnconfigure(0, weight=1)

        copy = tk.Frame(intro, bg=self.colors["app"])
        copy.grid(row=0, column=0, sticky="nw", pady=(34, 0))
        StepLineBadge(copy, self.colors, "STEP 4 / 4").pack(anchor="w", pady=(0, 6))
        tk.Label(
            copy,
            text="字幕核对",
            bg=self.colors["app"],
            fg=self.colors["text"],
            font=("Microsoft YaHei UI", 30, "bold"),
        ).pack(anchor="w")
        self.dialogue_intro_desc = tk.Label(
            copy,
            text="上传原视频和 TXT 字幕，AI 会核对、修正错别字，并给原声对白加角色名标记。",
            bg=self.colors["app"],
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 12),
            justify=tk.LEFT,
            wraplength=820,
        )
        self.dialogue_intro_desc.pack(anchor="w", pady=(4, 0))

        shell = RoundedPanel(parent, self.colors, "#0d1424", "#22304a", radius=16, height=490)
        self.dialogue_shell = shell
        shell.grid(row=1, column=0, sticky="ew", padx=(96, 96), pady=(0, 16))
        panel = shell.content
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(5, weight=1)

        dialogue_title_row = tk.Frame(panel, bg="#0d1424")
        dialogue_title_row.grid(row=0, column=0, sticky="ew", padx=24, pady=(24, 8))
        tk.Label(
            dialogue_title_row,
            text="04. 原视频 / TXT 字幕核对",
            bg="#0d1424",
            fg=self.colors["text"],
            font=("Microsoft YaHei UI", 15, "bold"),
        ).pack(side=tk.LEFT)
        tk.Label(
            dialogue_title_row,
            text="注意花字台词是识别不了的需要进行手动添加",
            bg="#0d1424",
            fg="#ffd863",
            font=("Microsoft YaHei UI", 10, "bold"),
        ).pack(side=tk.LEFT, padx=(18, 0))
        tk.Label(
            panel,
            text="用于核对 TXT 字幕和视频字幕，并自动修错字、补缺漏，把原声对白标记为 [角色名]后直接接对白内容。",
            bg="#0d1424",
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 11),
        ).grid(row=1, column=0, sticky="w", padx=24, pady=(0, 18))

        files = tk.Frame(panel, bg="#0d1424")
        files.grid(row=2, column=0, sticky="ew", padx=24, pady=(0, 14))
        files.columnconfigure(0, weight=1)
        files.columnconfigure(1, weight=1)

        video_panel = RoundedPanel(files, self.colors, "#111b2b", self.colors["line"], radius=10, height=84, canvas_bg="#0d1424")
        video_panel.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        video_card = video_panel.content
        video_card.columnconfigure(1, weight=1)
        tk.Label(video_card, image=get_icon("video", "white", 20), bg="#111b2b").grid(row=0, column=0, rowspan=2, padx=(10, 12), pady=12)
        tk.Label(video_card, text="原视频", bg="#111b2b", fg=self.colors["text"], font=("Microsoft YaHei UI", 11, "bold")).grid(
            row=0, column=1, sticky="w", pady=(10, 2)
        )
        self.dialogue_video_label = tk.Label(
            video_card,
            text="未选择",
            bg="#111b2b",
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        )
        self.dialogue_video_label.grid(row=1, column=1, sticky="ew", pady=(0, 10))
        self._make_button(video_card, "选择视频", self.choose_dialogue_video, self.colors["blue"]).grid(
            row=0, column=2, rowspan=2, sticky="e", padx=(12, 10), pady=12
        )

        txt_panel = RoundedPanel(files, self.colors, "#111b2b", self.colors["line"], radius=10, height=84, canvas_bg="#0d1424")
        txt_panel.grid(row=0, column=1, sticky="ew", padx=(10, 0))
        txt_card = txt_panel.content
        txt_card.columnconfigure(1, weight=1)
        tk.Label(txt_card, image=get_icon("subtitle", "white", 20), bg="#111b2b").grid(row=0, column=0, rowspan=2, padx=(10, 12), pady=12)
        tk.Label(txt_card, text="TXT 字幕", bg="#111b2b", fg=self.colors["text"], font=("Microsoft YaHei UI", 11, "bold")).grid(
            row=0, column=1, sticky="w", pady=(10, 2)
        )
        self.dialogue_txt_label = tk.Label(
            txt_card,
            text="未导入",
            bg="#111b2b",
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        )
        self.dialogue_txt_label.grid(row=1, column=1, sticky="ew", pady=(0, 10))
        self._make_button(txt_card, "导入 TXT", self.choose_dialogue_txt, self.colors["green"]).grid(
            row=0, column=2, rowspan=2, sticky="e", padx=(12, 10), pady=12
        )

        actions = tk.Frame(panel, bg="#0d1424")
        actions.grid(row=3, column=0, sticky="ew", padx=24, pady=(0, 14))
        actions.columnconfigure(0, weight=1)
        self.dialogue_status_label = tk.Label(
            actions,
            text="等待选择原视频和 TXT 字幕。",
            bg="#0d1424",
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
        )
        self.dialogue_status_label.grid(row=0, column=0, sticky="ew", padx=(0, 12))
        model_wrap = tk.Frame(actions, bg="#0d1424")
        model_wrap.grid(row=0, column=1, sticky="e", padx=(0, 10))
        tk.Label(
            model_wrap,
            text="模型",
            bg="#0d1424",
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 9, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 6))
        self.dialogue_model_menu = StyledDropdown(
            model_wrap,
            self.dialogue_model_var,
            self.get_dialogue_model_options(),
            width=138,
            fill="#111b2b",
            active_fill="#182945",
            outline="#24364f",
            active_outline="#43d5ff",
            accent="#43d5ff",
        )
        self.dialogue_model_menu.pack(side=tk.LEFT)
        self.dialogue_run_button = self._make_button(actions, "开始核对", self.start_dialogue_check, self.colors["green"])
        self.dialogue_run_button.grid(row=0, column=2, padx=(0, 10))
        self.dialogue_stop_button = RoundedTextButton(actions, "终止", self.stop_dialogue_check, self.colors["red"], width=74)
        self.dialogue_stop_button.grid(row=0, column=3, padx=(0, 10))
        self.dialogue_stop_button.configure(state=tk.DISABLED)
        self.dialogue_save_button = self._make_button(actions, "保存成品", self.save_dialogue_product, "#273149")
        self.dialogue_save_button.grid(row=0, column=4)
        self.dialogue_save_button.configure(state=tk.DISABLED)

        progress_panel = RoundedPanel(panel, self.colors, "#0a1220", "#213049", radius=10, height=58, canvas_bg="#0d1424")
        self.dialogue_progress_panel = progress_panel
        progress_panel.grid(row=4, column=0, sticky="ew", padx=24, pady=(0, 14))
        progress = progress_panel.content
        progress.columnconfigure(1, weight=1)
        self.dialogue_progress_title = tk.Label(
            progress,
            text="处理进度",
            bg="#0a1220",
            fg="#9db0c8",
            font=("Microsoft YaHei UI", 9, "bold"),
            anchor="w",
        )
        self.dialogue_progress_title.grid(row=0, column=0, sticky="w", padx=(12, 12), pady=(8, 0))
        self.dialogue_progress_stage_label = tk.Label(
            progress,
            text="等待开始",
            bg="#0a1220",
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        )
        self.dialogue_progress_stage_label.grid(row=0, column=1, sticky="ew", pady=(8, 0))
        self.dialogue_progress_eta_label = tk.Label(
            progress,
            text="实时已用 0秒",
            bg="#0a1220",
            fg="#8fa4bf",
            font=("Microsoft YaHei UI", 9, "bold"),
            anchor="e",
            width=18,
        )
        self.dialogue_progress_eta_label.grid(row=0, column=2, sticky="e", padx=(12, 4), pady=(8, 0))
        self.dialogue_progress_percent_label = tk.Label(
            progress,
            text="0%",
            bg="#0a1220",
            fg=self.colors["cyan"],
            font=("Consolas", 10, "bold"),
            anchor="e",
            width=4,
        )
        self.dialogue_progress_percent_label.grid(row=0, column=3, sticky="e", padx=(8, 12), pady=(8, 0))
        self.dialogue_progress_bar = tk.Canvas(progress, height=16, bg="#0a1220", highlightthickness=0, bd=0)
        self.dialogue_progress_bar.grid(row=1, column=0, columnspan=4, sticky="ew", padx=12, pady=(6, 9))
        self.dialogue_progress_bar.bind("<Configure>", lambda _event: self.draw_dialogue_progress())
        self.draw_dialogue_progress()

        result_panel = RoundedPanel(panel, self.colors, "#08101d", self.colors["line"], radius=10, height=160, canvas_bg="#0d1424")
        result_panel.grid(row=5, column=0, sticky="nsew", padx=24, pady=(0, 24))
        result_wrap = result_panel.content
        result_wrap.columnconfigure(0, weight=1)
        result_wrap.rowconfigure(0, weight=1)
        self.dialogue_result_box = tk.Text(
            result_wrap,
            wrap=tk.WORD,
            bg="#08101d",
            fg="#dbe8f7",
            insertbackground=self.colors["cyan"],
            selectbackground="#1c6080",
            relief=tk.FLAT,
            font=("Microsoft YaHei UI", 10),
            padx=14,
            pady=12,
            height=8,
        )
        self.dialogue_result_box.grid(row=0, column=0, sticky="nsew")
        self.dialogue_result_scrollbar = tk.Canvas(result_wrap, width=10, bg="#08101d", highlightthickness=0, bd=0, cursor="hand2")
        self.dialogue_result_scrollbar.grid(row=0, column=1, sticky="ns", padx=(6, 0))
        self.dialogue_result_scrollbar.bind("<Configure>", lambda _event: self.draw_dialogue_result_scrollbar())
        self.dialogue_result_scrollbar.bind("<Button-1>", self.on_dialogue_result_scrollbar_click)
        self.dialogue_result_scrollbar.bind("<B1-Motion>", self.on_dialogue_result_scrollbar_drag)
        self.dialogue_result_box.configure(yscrollcommand=self.update_dialogue_result_scrollbar)
        self.set_dialogue_result(getattr(self, "dialogue_last_result", "") or "等待选择原视频和 TXT 字幕。")
        self.refresh_dialogue_file_labels()
        self.restore_dialogue_task_ui_state()

        self._bind_body_mousewheel_tree(parent)
        self.schedule_responsive_layout()
