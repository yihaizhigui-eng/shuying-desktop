# -*- coding: utf-8 -*-
"""Right chat workspace for video copywriting page."""

from __future__ import annotations

import tkinter as tk

from shuying_app.ui.components.widgets import RoundedTextButton, StyledDropdown

from . import ui_page_config


class VideoCopywritingUIRightMixin:
    def get_video_copywriting_original_ratio_dropdown_options(self):
        options = list(ui_page_config.VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS or ())
        current = ""
        try:
            current = self.video_copywriting_original_ratio_var.get().strip()
        except Exception:
            current = ""
        if not options:
            placeholder = ui_page_config.VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER or "请选择原片占比"
            options = [placeholder, "5%原片占比", "10%原片占比", "15%原片占比", "20%原片占比"]
        invalid_current = (
            current in {"自动", "自动选择", "自动选择模型"}
            or not any(char.isalnum() or "\u4e00" <= char <= "\u9fff" for char in current)
            or (current and current not in options)
        )
        if invalid_current:
            try:
                self.video_copywriting_original_ratio_var.set(options[0])
            except Exception:
                pass
        elif current and current not in options:
            options.insert(0, current)
        return options

    def build_video_copywriting_right_panel(self, shell):
        right = tk.Frame(shell, bg="#0d1424", highlightthickness=1, highlightbackground="#22304a")
        self.video_copywriting_right_panel = right
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)
        right.rowconfigure(2, weight=0)

        toolbar = tk.Frame(right, bg="#0d1424", height=52)
        toolbar.grid(row=0, column=0, sticky="ew")
        toolbar.grid_propagate(False)
        toolbar.columnconfigure(0, weight=1)
        toolbar.columnconfigure(1, weight=0)
        toolbar.columnconfigure(2, weight=0)
        toolbar.columnconfigure(3, weight=0)
        title_area = tk.Frame(toolbar, bg="#0d1424")
        title_area.grid(row=0, column=0, sticky="w", padx=18, pady=(6, 5))
        tk.Label(
            title_area,
            text="视频识别文案工作台",
            bg="#0d1424",
            fg=self.colors["text"],
            font=("Microsoft YaHei UI", 12, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        self.video_copywriting_script_word_count_label = tk.Label(
            title_area,
            text="当前文案字数：--",
            bg="#0d1424",
            fg="#8fa4bf",
            font=("Microsoft YaHei UI", 8, "bold"),
            anchor="w",
        )
        self.video_copywriting_script_word_count_label.grid(row=1, column=0, sticky="w", pady=(1, 0))
        self.video_copywriting_ratio_summary_label = tk.Label(
            toolbar,
            text="增量：-- / 原片对白：--",
            bg="#0d1424",
            fg="#8fa4bf",
            font=("Microsoft YaHei UI", 9, "bold"),
            anchor="e",
        )
        self.video_copywriting_ratio_summary_label.grid(row=0, column=1, sticky="e", padx=(0, 12), pady=14)
        self.video_copywriting_supplement_increment_button = RoundedTextButton(
            toolbar,
            "增减增量",
            self.open_video_copywriting_increment_supplement_dialog,
            "#1c6f8d",
            width=92,
            height=34,
        )
        self.video_copywriting_supplement_increment_button.grid(row=0, column=2, sticky="e", padx=(0, 10), pady=9)
        self.video_copywriting_supplement_increment_button.configure(state=tk.DISABLED)
        self.video_copywriting_export_button = RoundedTextButton(
            toolbar,
            "导出文案+证据",
            self.export_video_copywriting_script,
            "#16435f",
            width=126,
            height=34,
        )
        self.video_copywriting_export_button.grid(row=0, column=3, sticky="e", padx=(0, 18), pady=9)
        self.video_copywriting_export_button.configure(state=tk.DISABLED)

        chat_wrap = tk.Frame(right, bg="#08101d")
        chat_wrap.grid(row=1, column=0, sticky="nsew", padx=0, pady=0)
        chat_wrap.columnconfigure(0, weight=1)
        chat_wrap.columnconfigure(1, weight=0)
        chat_wrap.rowconfigure(0, weight=1)
        self.video_copywriting_chat_box = tk.Text(
            chat_wrap,
            wrap=tk.WORD,
            bg="#08101d",
            fg="#dbe8f7",
            insertbackground=self.colors["cyan"],
            selectbackground="#1c6080",
            relief=tk.FLAT,
            font=("Microsoft YaHei UI", 10),
            padx=22,
            pady=18,
            bd=0,
            state=tk.DISABLED,
        )
        self.video_copywriting_chat_box.grid(row=0, column=0, sticky="nsew")
        self.video_copywriting_chat_scrollbar = tk.Canvas(chat_wrap, width=10, bg="#08101d", highlightthickness=0, bd=0, cursor="hand2")
        self.video_copywriting_chat_scrollbar.grid(row=0, column=1, sticky="ns", padx=(6, 4), pady=8)
        self.video_copywriting_chat_scrollbar.bind("<Configure>", lambda _event: self.draw_video_copywriting_chat_scrollbar())
        self.video_copywriting_chat_scrollbar.bind("<Button-1>", self.on_video_copywriting_chat_scrollbar_click)
        self.video_copywriting_chat_scrollbar.bind("<B1-Motion>", self.on_video_copywriting_chat_scrollbar_drag)
        self.video_copywriting_chat_box.configure(yscrollcommand=self.update_video_copywriting_chat_scrollbar)

        input_bar = tk.Frame(right, bg="#0d1424", highlightthickness=1, highlightbackground="#22304a", height=124)
        self.video_copywriting_input_bar = input_bar
        input_bar.grid(row=2, column=0, sticky="ew")
        input_bar.grid_propagate(False)
        input_bar.columnconfigure(0, weight=1)
        input_bar.columnconfigure(1, weight=0)
        input_bar.columnconfigure(2, weight=0)
        input_bar.columnconfigure(3, weight=0)
        input_bar.columnconfigure(4, weight=0)
        controls_row = tk.Frame(input_bar, bg="#0d1424")
        controls_row.grid(row=0, column=0, columnspan=5, sticky="ew", padx=16, pady=(4, 0))
        controls_row.columnconfigure(0, weight=0)
        controls_row.columnconfigure(1, weight=0)
        controls_row.columnconfigure(2, weight=1)
        controls_row.columnconfigure(3, weight=0)
        controls_row.columnconfigure(4, weight=0)
        tk.Label(
            controls_row,
            text="当前模型",
            bg="#0d1424",
            fg="#8fa4bf",
            font=("Microsoft YaHei UI", 9, "bold"),
        ).grid(row=0, column=0, sticky="w", padx=(0, 6))
        self.video_copywriting_chat_model_menu = StyledDropdown(
            controls_row,
            self.video_copywriting_chat_model_var,
            self.get_video_copywriting_chat_model_options(),
            width=190,
            fill="#111b2b",
            active_fill="#182945",
            outline="#24364f",
            active_outline="#43d5ff",
            accent="#43d5ff",
        )
        self.video_copywriting_chat_model_menu.grid(row=0, column=1, sticky="w", padx=(0, 10))
        self.video_copywriting_original_ratio_menu = StyledDropdown(
            controls_row,
            self.video_copywriting_original_ratio_var,
            self.get_video_copywriting_original_ratio_dropdown_options(),
            width=168,
            fill="#111b2b",
            active_fill="#182945",
            outline="#24364f",
            active_outline="#31d08b",
            accent="#31d08b",
        )
        self.video_copywriting_original_ratio_menu.grid(row=0, column=3, sticky="e", padx=(0, 10))
        self.video_copywriting_new_chat_button = RoundedTextButton(
            controls_row,
            "+ 新建对话",
            self.reset_video_copywriting_session,
            "#273149",
            width=112,
            height=34,
        )
        self.video_copywriting_new_chat_button.grid(row=0, column=4, sticky="e")
        self.video_copywriting_input = tk.Text(
            input_bar,
            wrap=tk.WORD,
            bg="#08101d",
            fg="#dbe8f7",
            insertbackground=self.colors["cyan"],
            selectbackground="#1c6080",
            relief=tk.FLAT,
            font=("Microsoft YaHei UI", 10),
            padx=12,
            pady=9,
            height=2,
            bd=0,
        )
        self.video_copywriting_input.grid(row=1, column=0, columnspan=4, sticky="nsew", padx=(16, 10), pady=(10, 14))
        self.video_copywriting_input.bind("<Return>", self.on_video_copywriting_input_return)
        self.video_copywriting_input.bind("<Shift-Return>", self.on_video_copywriting_input_shift_return)
        self.video_copywriting_input.bind("<Control-Return>", self.on_video_copywriting_input_return)
        self.video_copywriting_input.bind("<FocusIn>", self.on_video_copywriting_input_focus_in)
        self.video_copywriting_input.bind("<FocusOut>", self.on_video_copywriting_input_focus_out)
        self.video_copywriting_input.bind("<KeyPress>", self.on_video_copywriting_input_keypress, add="+")
        self.video_copywriting_send_button = RoundedTextButton(
            input_bar,
            "开始",
            self.on_video_copywriting_send_button,
            self.colors["blue"],
            width=78,
            height=48,
        )
        self.video_copywriting_send_button.grid(row=1, column=4, sticky="e", padx=(0, 16), pady=(10, 14))
        self.video_copywriting_send_button.configure(state=tk.DISABLED)

        self.refresh_video_copywriting_video_state()
        self.refresh_video_copywriting_increment_ratio_label()
        self.set_video_copywriting_input_placeholder(force=True)
        self.render_video_copywriting_messages()
