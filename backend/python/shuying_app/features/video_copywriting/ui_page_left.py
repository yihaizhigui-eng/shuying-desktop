# -*- coding: utf-8 -*-
"""Left recognition panel for video copywriting page."""

from __future__ import annotations

import tkinter as tk

from shuying_app.ui.components.widgets import RoundedTextButton, StyledDropdown


class VideoCopywritingUILeftMixin:
    def build_video_copywriting_left_panel(self, shell):
        left = tk.Frame(shell, bg="#0d1424", highlightthickness=1, highlightbackground="#22304a", width=322)
        self.video_copywriting_left_panel = left
        left.grid(row=0, column=0, sticky="nsw", padx=(0, 12))
        left.grid_propagate(False)
        left.columnconfigure(0, weight=1)
        left.rowconfigure(9, weight=1)

        tk.Label(
            left,
            text="视频识别",
            bg="#0d1424",
            fg=self.colors["text"],
            font=("Microsoft YaHei UI", 15, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=18, pady=(18, 4))
        tk.Label(
            left,
            text="上传本地视频，先识别画面和剧情信息，再进入右侧对话写文案。",
            bg="#0d1424",
            fg="#8b9bb2",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify=tk.LEFT,
            wraplength=268,
        ).grid(row=1, column=0, sticky="ew", padx=18, pady=(0, 14))

        preview_wrap = tk.Frame(left, bg="#08101d", highlightthickness=1, highlightbackground="#1f3048")
        preview_wrap.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 16))
        preview_wrap.columnconfigure(0, weight=1)
        self.video_copywriting_preview_canvas = tk.Canvas(preview_wrap, height=184, bg="#08101d", highlightthickness=0, bd=0)
        self.video_copywriting_preview_canvas.grid(row=0, column=0, sticky="ew", padx=1, pady=1)
        self.video_copywriting_preview_canvas.configure(cursor="hand2")
        self.video_copywriting_preview_canvas.bind("<Configure>", lambda _event: self.draw_video_copywriting_preview())
        self.video_copywriting_preview_canvas.bind("<Button-1>", lambda _event: self.on_video_copywriting_preview_click())

        file_row = tk.Frame(left, bg="#0d1424")
        file_row.grid(row=3, column=0, sticky="ew", padx=18, pady=(0, 14))
        file_row.columnconfigure(0, weight=1)
        self.video_copywriting_file_label = tk.Label(
            file_row,
            text="等待选择视频",
            bg="#0d1424",
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        )
        self.video_copywriting_file_label.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        self.video_copywriting_choose_button = RoundedTextButton(
            file_row,
            "选择视频",
            self.choose_video_copywriting_video,
            "#273149",
            width=92,
            height=36,
        )
        self.video_copywriting_choose_button.grid(row=0, column=1, sticky="e")

        model_box = tk.Frame(left, bg="#0d1424")
        model_box.grid(row=4, column=0, sticky="ew", padx=18, pady=(0, 14))
        model_box.columnconfigure(0, weight=1)
        tk.Label(
            model_box,
            text="识别模型",
            bg="#0d1424",
            fg="#c6d2e2",
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self.video_copywriting_model_menu = StyledDropdown(
            model_box,
            self.video_copywriting_model_var,
            self.get_video_copywriting_model_options(),
            width=266,
            fill="#111b2b",
            active_fill="#182945",
            outline="#24364f",
            active_outline="#43d5ff",
            accent="#43d5ff",
        )
        self.video_copywriting_model_menu.grid(row=1, column=0, sticky="ew")

        self.video_copywriting_run_button = RoundedTextButton(
            left,
            "开始识别",
            self.start_video_copywriting_recognition,
            self.colors["green"],
            width=286,
            height=42,
        )
        self.video_copywriting_run_button.grid(row=5, column=0, sticky="ew", padx=18, pady=(2, 12))

        bucket_proxy_row = tk.Frame(left, bg="#0d1424")
        bucket_proxy_row.grid(row=6, column=0, sticky="ew", padx=18, pady=(0, 12))
        bucket_proxy_row.columnconfigure(1, weight=1)
        self.video_copywriting_bucket_proxy_button = RoundedTextButton(
            bucket_proxy_row,
            "桶代理设置",
            self.open_bucket_proxy_settings,
            "#123c54",
            width=116,
            height=32,
        )
        self.video_copywriting_bucket_proxy_button.grid(row=0, column=0, sticky="w")
        tk.Label(
            bucket_proxy_row,
            text="识别太慢时建议设置桶代理，加速长视频识别。",
            bg="#0d1424",
            fg="#ffd863",
            font=("Microsoft YaHei UI", 8),
            anchor="w",
            justify=tk.LEFT,
            wraplength=154,
        ).grid(row=0, column=1, sticky="ew", padx=(10, 0))

        tk.Label(
            left,
            text="识别会抽取关键画面作为上下文。若当前模型不支持图片理解，请换用视觉模型。",
            bg="#0d1424",
            fg="#748399",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify=tk.LEFT,
            wraplength=274,
        ).grid(row=7, column=0, sticky="ew", padx=18, pady=(0, 12))

        progress_card = tk.Frame(left, bg="#0a1220", highlightthickness=1, highlightbackground="#1f3048")
        self.video_copywriting_progress_card = progress_card
        progress_card.grid(row=8, column=0, sticky="ew", padx=18, pady=(0, 14))
        progress_card.columnconfigure(0, weight=1)
        progress_card.columnconfigure(1, weight=0)
        progress_card.columnconfigure(2, weight=0)
        tk.Label(
            progress_card,
            text="识别进度",
            bg="#0a1220",
            fg="#43d5ff",
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(11, 0))
        self.video_copywriting_progress_elapsed_label = tk.Label(
            progress_card,
            text="处理时间 --:--",
            bg="#0a1220",
            fg="#6f8096",
            font=("Microsoft YaHei UI", 8),
            anchor="e",
        )
        self.video_copywriting_progress_elapsed_label.grid(row=0, column=1, sticky="e", padx=(6, 8), pady=(12, 0))
        self.video_copywriting_progress_percent_label = tk.Label(
            progress_card,
            text="0%",
            bg="#0a1220",
            fg="#ffd863",
            font=("Consolas", 10, "bold"),
            anchor="e",
        )
        self.video_copywriting_progress_percent_label.grid(row=0, column=2, sticky="e", padx=(0, 12), pady=(11, 0))
        self.video_copywriting_progress_stage_label = tk.Label(
            progress_card,
            text="等待选择视频",
            bg="#0a1220",
            fg="#c6d2e2",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify=tk.LEFT,
            wraplength=250,
        )
        self.video_copywriting_progress_stage_label.grid(row=1, column=0, columnspan=3, sticky="ew", padx=12, pady=(6, 0))
        self.video_copywriting_progress_bar = tk.Canvas(progress_card, height=16, bg="#0a1220", highlightthickness=0, bd=0)
        self.video_copywriting_progress_bar.grid(row=2, column=0, columnspan=3, sticky="ew", padx=12, pady=(9, 4))
        self.video_copywriting_progress_bar.bind("<Configure>", lambda _event: self.draw_video_copywriting_progress())
        self.video_copywriting_progress_hint_label = tk.Label(
            progress_card,
            text="选择视频后开始识别",
            bg="#0a1220",
            fg="#6f8096",
            font=("Microsoft YaHei UI", 8),
            anchor="w",
            justify=tk.LEFT,
            wraplength=250,
        )
        self.video_copywriting_progress_hint_label.grid(row=3, column=0, columnspan=3, sticky="ew", padx=12, pady=(0, 11))

        left_bottom = tk.Frame(left, bg="#0a1220", highlightthickness=1, highlightbackground="#1f3048")
        left_bottom.grid(row=10, column=0, sticky="ew", padx=18, pady=(0, 18))
        left_bottom.columnconfigure(0, weight=1)
        self.video_copywriting_status_label = tk.Label(
            left_bottom,
            text="等待选择视频",
            bg="#0a1220",
            fg="#8fa4bf",
            font=("Microsoft YaHei UI", 9, "bold"),
            anchor="w",
        )
        self.video_copywriting_status_label.grid(row=0, column=0, sticky="ew", padx=12, pady=(9, 2))
        self.video_copywriting_turn_label = tk.Label(
            left_bottom,
            text="对话轮数：0/20",
            bg="#0a1220",
            fg="#6f8096",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        )
        self.video_copywriting_turn_label.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 9))
