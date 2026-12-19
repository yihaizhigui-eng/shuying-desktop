# -*- coding: utf-8 -*-
"""Video transcode page layout."""

from __future__ import annotations

import tkinter as tk

from shuying_app.ui.components.widgets import OcrPillButton, RoundedPanel, StyledDropdown, get_icon, rounded_rect

from .ui_config import VIDEO_TRANSCODE_OUTPUT_CHOICES
from .ui_widgets import TranscodeModeButton

class VideoTranscodePageMixin:
    def _build_video_transcode_page(self, parent):
        self.ensure_video_transcode_state()
        parent.columnconfigure(0, weight=1)
        for row in range(4):
            parent.rowconfigure(row, weight=0)
        parent.rowconfigure(2, weight=1)

        header = tk.Frame(parent, bg=self.colors["app"], height=142)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_propagate(False)
        header.columnconfigure(0, weight=1)

        title_block = tk.Frame(header, bg=self.colors["app"])
        title_block.grid(row=0, column=0, sticky="nw", padx=(24, 0), pady=(30, 0))
        tk.Label(
            title_block,
            text="视频转码工具",
            bg=self.colors["app"],
            fg="#f8fafc",
            font=("Microsoft YaHei UI", 28, "bold"),
        ).pack(anchor="w")
        tk.Label(
            title_block,
            text="MKV 无损转 MP4，批量转换，默认保留原画质和原音频",
            bg=self.colors["app"],
            fg="#a78bfa",
            font=("Microsoft YaHei UI", 12, "bold"),
        ).pack(anchor="w", pady=(6, 0))

        panel = RoundedPanel(parent, self.colors, "#0b1020", "#7c3aed", radius=18, height=560)
        self.video_transcode_panel = panel
        panel.grid(row=1, column=0, sticky="ew", padx=(24, 24), pady=(6, 16))
        main = panel.content
        main.columnconfigure(0, weight=1)
        main.rowconfigure(2, weight=1)

        toolbar = tk.Frame(main, bg="#0b1020")
        toolbar.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 12))
        toolbar.columnconfigure(1, weight=1)
        title_row = tk.Frame(toolbar, bg="#0b1020")
        title_row.grid(row=0, column=0, sticky="w")
        badge = tk.Canvas(title_row, width=50, height=50, bg="#0b1020", highlightthickness=0)
        badge.grid(row=0, column=0, padx=(0, 12))
        rounded_rect(badge, 4, 4, 46, 46, 14, "#3b1a65", None)
        badge.create_image(25, 25, image=get_icon("film", "white", 24))
        text_col = tk.Frame(title_row, bg="#0b1020")
        text_col.grid(row=0, column=1, sticky="w")
        tk.Label(text_col, text="视频转码工具", bg="#0b1020", fg="#ffffff", font=("Microsoft YaHei UI", 17, "bold")).pack(anchor="w")
        tk.Label(text_col, text="MKV 无损转 MP4", bg="#0b1020", fg="#c4b5fd", font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w")

        mode_row = tk.Frame(toolbar, bg="#111a27")
        mode_row.grid(row=0, column=2, sticky="e", padx=(12, 0))
        self.video_transcode_mode_buttons = {
            "converting": TranscodeModeButton(mode_row, "正在转换", "converting", self, "#7c3aed"),
            "completed": TranscodeModeButton(mode_row, f"转换完成 ({self.get_transcode_done_count()})", "completed", self, "#16a34a"),
        }
        self.video_transcode_mode_buttons["converting"].grid(row=0, column=0, padx=(4, 0), pady=4)
        self.video_transcode_mode_buttons["completed"].grid(row=0, column=1, padx=(4, 4), pady=4)

        output_row = tk.Frame(main, bg="#101827", highlightthickness=1, highlightbackground="#273247")
        output_row.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 12))
        output_row.columnconfigure(2, weight=1)
        tk.Label(output_row, text="输出文件夹:", bg="#101827", fg="#cbd5e1", font=("Microsoft YaHei UI", 10, "bold")).grid(
            row=0, column=0, padx=(16, 12), pady=13
        )
        self.video_transcode_output_dropdown = StyledDropdown(
            output_row,
            self.video_transcode_output_choice_var,
            VIDEO_TRANSCODE_OUTPUT_CHOICES,
            width=152,
            fill="#172133",
            active_fill="#222b3d",
            outline="#4c3b74",
            active_outline="#8b5cf6",
            accent="#8b5cf6",
        )
        self.video_transcode_output_dropdown.grid(row=0, column=1, padx=(0, 12), pady=8)
        self.video_transcode_output_label = tk.Label(
            output_row,
            text="点击选择输出目录...",
            bg="#101827",
            fg="#64748b",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        )
        self.video_transcode_output_label.grid(row=0, column=2, sticky="ew", padx=(0, 10))
        self.video_transcode_choose_btn = OcrPillButton(output_row, "选择", self.choose_video_transcode_output_dir, "#312e81", "#7c3aed", width=84)
        self.video_transcode_choose_btn.grid(row=0, column=3, padx=(0, 14), pady=8)

        list_shell = tk.Frame(main, bg="#0b1020")
        list_shell.grid(row=2, column=0, sticky="nsew", padx=10, pady=(0, 12))
        list_shell.columnconfigure(0, weight=1)
        list_shell.rowconfigure(0, weight=1)

        self.video_transcode_list_canvas = tk.Canvas(list_shell, height=310, bg="#0b1020", highlightthickness=0)
        self.video_transcode_list_canvas.grid(row=0, column=0, sticky="nsew")
        self.video_transcode_list_scroll = tk.Scrollbar(list_shell, orient="vertical", command=self.video_transcode_list_canvas.yview)
        self.video_transcode_list_scroll.grid(row=0, column=1, sticky="ns")
        self.video_transcode_list_canvas.configure(yscrollcommand=self.video_transcode_list_scroll.set)
        self.video_transcode_list_frame = tk.Frame(self.video_transcode_list_canvas, bg="#0b1020")
        self.video_transcode_list_window = self.video_transcode_list_canvas.create_window(0, 0, anchor="nw", window=self.video_transcode_list_frame)
        self.video_transcode_list_frame.bind("<Configure>", self._sync_transcode_list_scrollregion)
        self.video_transcode_list_canvas.bind("<Configure>", self._sync_transcode_list_width)
        self.video_transcode_list_canvas.bind("<MouseWheel>", self._on_video_transcode_list_mousewheel)
        self.video_transcode_list_frame.columnconfigure(0, weight=1)

        bottom = tk.Frame(main, bg="#0b1020")
        bottom.grid(row=3, column=0, sticky="ew", padx=10, pady=(0, 10))
        bottom.columnconfigure(1, weight=1)
        self.video_transcode_add_btn = OcrPillButton(bottom, "添加文件", self.choose_video_transcode_files, "#be185d", "#e11d48", width=132)
        self.video_transcode_start_btn = OcrPillButton(bottom, "开始转换", self.start_video_transcode_batch, "#7c3aed", "#8b5cf6", width=132)
        self.video_transcode_stop_btn = OcrPillButton(bottom, "停止", self.stop_video_transcode, "#1f2937", "#334155", width=84)
        self.video_transcode_add_btn.grid(row=0, column=0, padx=(0, 10))
        self.video_transcode_start_btn.grid(row=0, column=1, sticky="w", padx=(0, 10))
        self.video_transcode_stop_btn.grid(row=0, column=2, padx=(0, 10))
        self.video_transcode_footer_label = tk.Label(
            bottom,
            textvariable=self.video_transcode_status_var,
            bg="#0b1020",
            fg="#94a3b8",
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="e",
        )
        self.video_transcode_footer_label.grid(row=0, column=3, sticky="e")

        self.refresh_video_transcode_output_controls()
        self.refresh_video_transcode_list()
        self._bind_body_mousewheel_tree(parent)
        self.schedule_responsive_layout()
