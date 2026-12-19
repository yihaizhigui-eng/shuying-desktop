# -*- coding: utf-8 -*-
"""Subtitle OCR page construction helpers."""

from __future__ import annotations

import math
import re
import time
import tkinter as tk

from shuying_app.ui.components.widgets import OcrPillButton, PillNextButton, StyledDropdown, get_icon, rounded_rect
from shuying_app.features.subtitle_ocr import page_build_config as _config
from shuying_app.features.subtitle_ocr.page_build_config import (
    configure_subtitle_page_build_dependencies,
    get_subocr_dir,
)
from shuying_app.features.subtitle_ocr.page_canvas import SubtitlePageCanvasMixin


def _dep(name):
    return _config.dep(name)


class SubtitlePageBuildMixin(SubtitlePageCanvasMixin):
    def _build_subtitle_page(self, parent):
        shell = tk.Frame(parent, bg="#11101c", highlightthickness=1, highlightbackground="#24233c")
        self.subtitle_ocr_panel = shell
        shell.grid(row=0, column=0, sticky="nsew", padx=(8, 8), pady=(16, 12))
        parent.rowconfigure(0, weight=1)
        shell.columnconfigure(0, weight=1)
        shell.columnconfigure(1, weight=0, minsize=3)
        shell.columnconfigure(2, weight=0, minsize=310)
        shell.rowconfigure(1, weight=1)

        toolbar = tk.Frame(shell, bg="#242338", height=62)
        toolbar.grid(row=0, column=0, columnspan=3, sticky="ew")
        toolbar.grid_propagate(False)
        toolbar.columnconfigure(3, weight=1)
        self._make_toolbar_button(toolbar, "folder", "打开文件", self.choose_video_for_ocr).grid(row=0, column=0, padx=(20, 18), pady=16)
        self._make_toolbar_button(toolbar, "grid", "批量提取", self.show_batch_extract_dialog).grid(row=0, column=1, padx=(0, 18), pady=16)
        self._make_toolbar_button(toolbar, "arrow", "历史记录", self.show_ocr_history_dialog).grid(row=0, column=2, padx=(0, 18), pady=16)
        model_wrap = tk.Frame(toolbar, bg="#242338")
        model_wrap.grid(row=0, column=4, sticky="e", padx=(0, 16), pady=12)
        tk.Label(
            model_wrap,
            text="模型",
            bg="#242338",
            fg="#9a99b0",
            font=("Microsoft YaHei UI", 9, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 7))
        self.subtitle_model_menu = StyledDropdown(
            model_wrap,
            self.dialogue_model_var,
            self.get_dialogue_model_options(),
            width=154,
            fill="#1d1c2f",
            active_fill="#262541",
            outline="#373650",
            active_outline="#43d5ff",
            accent="#43d5ff",
        )
        self.subtitle_model_menu.pack(side=tk.LEFT)
        tk.Label(
            toolbar,
            text="v1.2.9",
            bg="#242338",
            fg="#74738a",
            font=("Microsoft YaHei UI", 10),
        ).grid(row=0, column=5, sticky="e", padx=(0, 22))

        left = tk.Frame(shell, bg="#11111e")
        left.grid(row=1, column=0, sticky="nsew")
        left.columnconfigure(0, weight=1)
        left.rowconfigure(0, weight=1)

        drop = tk.Canvas(left, bg="#25243e", highlightthickness=1, highlightbackground="#4d4aa3", cursor="hand2")
        self.subtitle_drop_area = drop
        drop.configure(height=380)
        drop.grid(row=0, column=0, sticky="nsew", padx=24, pady=(24, 16))
        drop.bind("<Configure>", self.draw_subtitle_drop_area)
        drop.bind("<Button-1>", lambda _event: self.choose_video_for_ocr())
        self.after_idle(self.enable_subtitle_drop_support)

        controls = tk.Frame(left, bg="#1d1c2b", highlightthickness=1, highlightbackground="#323149")
        controls.grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 16))
        controls.columnconfigure(1, weight=1)
        self.video_current_label = tk.Label(controls, text="00:00", bg="#1d1c2b", fg="#c5c3d5", font=("Consolas", 10))
        self.video_current_label.grid(row=0, column=0, padx=(16, 10), pady=(14, 8))
        self.subtitle_timeline = tk.Canvas(controls, height=18, bg="#1d1c2b", highlightthickness=0)
        self.subtitle_timeline.grid(row=0, column=1, sticky="ew", pady=(14, 8))
        self.subtitle_timeline.bind("<Configure>", self.draw_subtitle_timeline)
        self.subtitle_timeline.bind("<Button-1>", self.begin_video_timeline_seek)
        self.subtitle_timeline.bind("<B1-Motion>", self.drag_video_timeline_seek)
        self.subtitle_timeline.bind("<ButtonRelease-1>", self.end_video_timeline_seek)
        self.video_duration_label = tk.Label(controls, text="00:00", bg="#1d1c2b", fg="#c5c3d5", font=("Consolas", 10))
        self.video_duration_label.grid(row=0, column=2, padx=(10, 16), pady=(14, 8))
        transport = tk.Frame(controls, bg="#1d1c2b")
        transport.grid(row=1, column=0, columnspan=3, pady=(0, 14))
        self.video_rewind_button = tk.Label(
            transport,
            text="◀◀",
            bg="#1d1c2b",
            fg="#b7b5c8",
            font=("Microsoft YaHei UI", 12, "bold"),
            cursor="hand2",
        )
        self.video_rewind_button.pack(side=tk.LEFT, padx=(0, 18))
        self.video_rewind_button.bind("<Button-1>", lambda _event: self.skip_video_playback(-5))
        self.video_play_button = tk.Canvas(transport, width=44, height=44, bg="#1d1c2b", highlightthickness=0, cursor="hand2")
        self.video_play_button.pack(side=tk.LEFT)
        self.video_play_button.bind("<Button-1>", lambda _event: self.toggle_video_playback())
        self.video_play_button.bind("<Configure>", lambda _event: self.draw_video_play_button())
        self.draw_video_play_button()
        self.video_forward_button = tk.Label(
            transport,
            text="▶▶",
            bg="#1d1c2b",
            fg="#b7b5c8",
            font=("Microsoft YaHei UI", 12, "bold"),
            cursor="hand2",
        )
        self.video_forward_button.pack(side=tk.LEFT, padx=(18, 0))
        self.video_forward_button.bind("<Button-1>", lambda _event: self.skip_video_playback(5))

        status_bar = tk.Frame(controls, bg="#1d1c2b")
        status_bar.grid(row=2, column=0, columnspan=3, sticky="ew", padx=16, pady=(0, 12))
        status_bar.columnconfigure(0, weight=1)
        self.subtitle_run_status = tk.Label(
            status_bar,
            text=self.get_subocr_ready_text(),
            bg="#1d1c2b",
            fg="#8d8aa3",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        )
        self.subtitle_run_status.grid(row=0, column=0, sticky="ew")
        self.subtitle_progress_text = tk.Label(
            status_bar,
            text="0%",
            bg="#1d1c2b",
            fg="#746cff",
            font=("Consolas", 10, "bold"),
        )
        self.subtitle_progress_text.grid(row=0, column=1, sticky="e", padx=(12, 0))

        actions = tk.Frame(left, bg="#11111e")
        actions.grid(row=2, column=0, sticky="ew", padx=24, pady=(0, 10))
        actions_inner = tk.Frame(actions, bg="#11111e")
        actions_inner.pack(anchor="center")
        OcrPillButton(actions_inner, "开始提取", self.start_subocr_direct, "#746cff", "#8278ff", width=92).pack(side=tk.LEFT, padx=(0, 24))
        OcrPillButton(actions_inner, "添加锚点", self.copy_video_path_for_ocr, "#222231", "#2c2b3c", width=92).pack(side=tk.LEFT, padx=(0, 24))
        OcrPillButton(actions_inner, "分析锚点", self.start_subocr_anchor_analysis, "#222231", "#2c2b3c", width=92).pack(side=tk.LEFT, padx=(0, 24))
        OcrPillButton(actions_inner, "显示设置", self.show_subtitle_settings_dialog, "#222231", "#2c2b3c", width=92).pack(side=tk.LEFT, padx=(0, 24))
        OcrPillButton(actions_inner, "识别+标注", self.start_subocr_with_dialogue_marking, "#f13c3c", "#ff5050", width=108).pack(side=tk.LEFT)

        progress_card = tk.Frame(left, bg="#11111e", highlightthickness=0)
        self.subtitle_batch_progress_card = progress_card
        progress_card.configure(height=112)
        progress_card.grid(row=3, column=0, sticky="ew", padx=58, pady=(0, 16))
        progress_card.grid_propagate(False)
        progress_card.columnconfigure(0, weight=1)
        progress_card.columnconfigure(1, weight=0, minsize=230)
        self.batch_progress_title = tk.Label(
            progress_card,
            text="字幕提取",
            bg="#11111e",
            fg="#8d8aa3",
            font=("Microsoft YaHei UI", 9),
        )
        self.batch_progress_title.grid(row=0, column=0, sticky="w")
        self.batch_progress_status = tk.Label(
            progress_card,
            text="等待提取",
            bg="#11111e",
            fg="#ffd863",
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="e",
        )
        self.batch_progress_status.grid(row=0, column=1, sticky="ew")

        self.batch_progress_bar = tk.Canvas(progress_card, height=10, bg="#11111e", highlightthickness=0)
        self.batch_progress_bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self.batch_progress_bar.bind("<Configure>", lambda _event: self.draw_batch_progress_bar())

        stop_row = tk.Frame(progress_card, bg="#11111e")
        self.batch_stop_row = stop_row
        stop_row.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        stop_row.columnconfigure(0, weight=1)
        OcrPillButton(stop_row, "■  终止", self.stop_subocr_task, "#f13c3c", "#ff5050", width=92).grid(row=0, column=0)
        export_row = tk.Frame(progress_card, bg="#11111e")
        self.batch_export_row = export_row
        export_row.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        export_row.columnconfigure(0, weight=1)
        export_inner = tk.Frame(export_row, bg="#11111e")
        export_inner.grid(row=0, column=0)
        OcrPillButton(export_inner, "导出 SRT", lambda: self.export_subtitle_result("srt"), "#13af7a", "#18c98c", width=92).pack(side=tk.LEFT, padx=(0, 10))
        OcrPillButton(export_inner, "导出 ASS", lambda: self.export_subtitle_result("ass"), "#162838", "#1c3548", width=92).pack(side=tk.LEFT, padx=(0, 10))
        OcrPillButton(export_inner, "导出 TXT", lambda: self.export_subtitle_result("txt"), "#162838", "#1c3548", width=92).pack(side=tk.LEFT, padx=(0, 10))
        self.subtitle_dialogue_export_button = OcrPillButton(
            export_inner,
            "导出对白 TXT",
            self.export_subtitle_dialogue_txt,
            "#6d4cff",
            "#7c5cff",
            width=118,
        )
        self.subtitle_dialogue_export_button.pack(side=tk.LEFT)
        stop_row.grid_remove()
        export_row.grid_remove()
        self.draw_batch_progress_bar()

        divider = tk.Frame(shell, bg="#6d63ff", width=3)
        divider.grid(row=1, column=1, sticky="ns")

        right = tk.Frame(shell, bg="#1a192d", highlightthickness=0, width=310)
        right.grid(row=1, column=2, sticky="nsew")
        right.grid_propagate(False)
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)
        header = tk.Frame(right, bg="#1a192d", height=54)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_propagate(False)
        header.columnconfigure(2, weight=1)
        tk.Label(header, image=get_icon("subtitle", "gold", 20), bg="#1a192d").grid(row=0, column=0, sticky="w", padx=(20, 6), pady=15)
        tk.Label(header, text="字幕列表", bg="#1a192d", fg="#746cff", font=("Microsoft YaHei UI", 11, "bold")).grid(
            row=0, column=1, sticky="w", pady=15
        )
        self.subtitle_count_label = tk.Label(header, text="0 条", bg="#1a192d", fg="#74738a", font=("Microsoft YaHei UI", 10))
        self.subtitle_count_label.grid(row=0, column=3, sticky="e", padx=(0, 20))
        self.subtitle_memory_count_label = tk.Label(
            header,
            text="学习库 0 条",
            bg="#1a192d",
            fg="#8d8aa3",
            font=("Microsoft YaHei UI", 9),
        )
        self.subtitle_memory_count_label.grid(row=0, column=4, sticky="e", padx=(0, 18))

        list_wrap = tk.Frame(right, bg="#1a192d")
        self.subtitle_list_wrap = list_wrap
        list_wrap.grid(row=1, column=0, sticky="nsew")
        list_wrap.columnconfigure(0, weight=1)
        list_wrap.rowconfigure(0, weight=1)
        self.subtitle_list = tk.Text(
            list_wrap,
            wrap=tk.WORD,
            bg="#1a192d",
            fg="#c9c7d8",
            insertbackground="#746cff",
            relief=tk.FLAT,
            font=("Microsoft YaHei UI", 9),
            width=32,
            padx=18,
            pady=18,
        )
        self.subtitle_list.grid(row=0, column=0, sticky="nsew")
        self.subtitle_scrollbar = tk.Canvas(list_wrap, width=10, bg="#1a192d", highlightthickness=0, cursor="hand2")
        self.subtitle_scrollbar.grid(row=0, column=1, sticky="ns", padx=(0, 3))
        self.subtitle_scrollbar.bind("<Configure>", lambda _event: self.draw_subtitle_scrollbar())
        self.subtitle_scrollbar.bind("<Button-1>", self.on_subtitle_scrollbar_click)
        self.subtitle_scrollbar.bind("<B1-Motion>", self.on_subtitle_scrollbar_drag)
        self.subtitle_scroll_first = 0.0
        self.subtitle_scroll_last = 1.0
        self.subtitle_scroll_drag_offset = 0
        self.subtitle_list.configure(yscrollcommand=self.update_subtitle_scrollbar)
        self.write_subtitle_list_text()
        self.subtitle_list.configure(state=tk.DISABLED)
        self.refresh_subtitle_count()

        bottom = tk.Frame(left, bg="#11111e")
        self.subtitle_bottom_actions = bottom
        bottom.grid(row=4, column=0, sticky="ew", padx=24, pady=(0, 18))
        bottom_inner = tk.Frame(bottom, bg="#11111e")
        bottom_inner.pack(anchor="center")
        OcrPillButton(bottom_inner, "导入结果", self.import_ocr_result, "#1fa66d", "#26bd7e", width=92).pack(side=tk.LEFT, padx=(0, 12))
        self.subtitle_next_button = PillNextButton(bottom_inner, self.colors, "字幕已导入，下一步", self.show_dialogue_page)
        self.subtitle_next_button.pack(side=tk.LEFT)
        self.refresh_subtitle_next_visibility()

        self.restore_subtitle_task_ui_state()
        self._bind_body_mousewheel_tree(parent)
        self.bind_subtitle_list_scroll()
        self.schedule_responsive_layout()
