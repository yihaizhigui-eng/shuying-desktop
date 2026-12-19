# -*- coding: utf-8 -*-
"""Footer controls for the wash script workspace page."""

from __future__ import annotations

import tkinter as tk

from shuying_app.features.data_feedback.ui_scrollbar import DataFeedbackSlimScrollbar
from shuying_app.features.opening_strategy_memory import STRATEGY_NAMES
from shuying_app.features.script_workspace.length_target import open_script_length_target_dialog
from shuying_app.ui.components.widgets import RoundedTextButton, StyledDropdown


class ScriptWorkspaceWashFooterMixin:
    def _make_wash_supplement_check(self, parent, text, variable, command=None):
        return tk.Checkbutton(
            parent,
            text=text,
            variable=variable,
            command=command,
            bg=self.colors["panel_soft"],
            fg=self.colors["text"],
            activebackground=self.colors["panel_soft"],
            activeforeground=self.colors["text"],
            selectcolor="#08101d",
            highlightthickness=0,
            bd=0,
            font=("Microsoft YaHei UI", 9, "bold"),
            cursor="hand2",
        )

    def update_wash_supplement_controls(self):
        running = bool(getattr(self, "wash_running", False))
        state = tk.DISABLED if running else tk.NORMAL
        for name in (
            "wash_movie_opening_check",
            "wash_supplement_opening_check",
            "wash_supplement_ending_check",
            "wash_tv_ending_check",
            "wash_length_target_button",
        ):
            widget = getattr(self, name, None)
            if widget is not None and widget.winfo_exists():
                widget.configure(state=state)
        menu = getattr(self, "wash_opening_style_menu", None)
        if menu is not None and menu.winfo_exists():
            tv_opening_var = getattr(self, "wash_supplement_opening_var", None)
            movie_opening_var = getattr(self, "wash_movie_opening_var", None)
            tv_opening_enabled = bool(tv_opening_var.get()) if tv_opening_var is not None else False
            movie_opening_enabled = bool(movie_opening_var.get()) if movie_opening_var is not None else False
            enabled = movie_opening_enabled or tv_opening_enabled
            menu.configure(state=tk.NORMAL if enabled and not running else tk.DISABLED)
            label = getattr(self, "wash_opening_style_label", None)
            if label is not None and label.winfo_exists():
                label.configure(
                    text="电影开头风格"
                    if movie_opening_enabled
                    else ("电视剧开头风格" if tv_opening_enabled else "开头风格")
                )

    def on_wash_movie_opening_changed(self):
        if bool(self.wash_movie_opening_var.get()):
            self.wash_supplement_opening_var.set(False)
            self.wash_tv_ending_var.set(False)
        self.update_wash_supplement_controls()

    def on_wash_supplement_opening_changed(self):
        if bool(self.wash_supplement_opening_var.get()):
            self.wash_movie_opening_var.set(False)
            self.wash_supplement_ending_var.set(False)
        self.update_wash_supplement_controls()

    def on_wash_supplement_ending_changed(self):
        if bool(self.wash_supplement_ending_var.get()):
            self.wash_tv_ending_var.set(False)
            self.wash_supplement_opening_var.set(False)
        self.update_wash_supplement_controls()

    def on_wash_tv_ending_changed(self):
        if bool(self.wash_tv_ending_var.get()):
            self.wash_movie_opening_var.set(False)
            self.wash_supplement_ending_var.set(False)
        self.update_wash_supplement_controls()

    def open_wash_length_target_dialog(self):
        open_script_length_target_dialog(self, "wash")

    def layout_wash_ending_controls(self, event=None):
        wrap = getattr(self, "wash_footer_style_wrap", None)
        opening_group = getattr(self, "wash_footer_opening_group", None)
        ending_group = getattr(self, "wash_footer_ending_group", None)
        if not all(widget is not None and widget.winfo_exists() for widget in (wrap, opening_group, ending_group)):
            return
        available = int(getattr(event, "width", 0) or wrap.winfo_width() or 0)
        required = opening_group.winfo_reqwidth() + ending_group.winfo_reqwidth() + 12
        ending_group.grid_forget()
        if available >= required:
            ending_group.grid(row=0, column=1, sticky="w", padx=(12, 0))
        else:
            ending_group.grid(row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))

    def _build_wash_footer(self, parent):
        footer = tk.Frame(parent, bg=self.colors["app"])
        self.wash_fixed_footer = footer
        footer.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        footer.columnconfigure(0, weight=1)

        controls = tk.Frame(footer, bg=self.colors["panel_soft"], highlightthickness=1, highlightbackground=self.colors["line"])
        self.wash_bottom_bar = controls
        self.wash_controls_bar = controls
        controls.grid(row=0, column=0, sticky="ew")
        controls.columnconfigure(0, weight=1)
        controls.columnconfigure(1, weight=0)

        left = tk.Frame(controls, bg=self.colors["panel_soft"])
        self.wash_footer_left = left
        left.grid(row=0, column=0, rowspan=2, sticky="nsew", padx=12, pady=10)
        left.columnconfigure(0, weight=1)
        left.rowconfigure(1, weight=0)
        self.stats_label = tk.Label(
            left,
            text="0 行 / 0 字 / 0 对白",
            bg=self.colors["panel_soft"],
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
        )
        self.stats_label.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        status_wrap = tk.Frame(left, bg=self.colors["panel_soft"])
        status_wrap.configure(height=38)
        status_wrap.grid(row=1, column=0, sticky="ew")
        status_wrap.grid_propagate(False)
        status_wrap.columnconfigure(0, weight=1)
        status_wrap.rowconfigure(0, weight=1)
        self.wash_status_label = tk.Text(
            status_wrap,
            bg=self.colors["panel_soft"],
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 9, "bold"),
            wrap=tk.WORD,
            height=2,
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
            padx=0,
            pady=0,
            cursor="arrow",
            takefocus=0,
            selectbackground=self.colors["panel_soft"],
            selectforeground=self.colors["muted"],
        )
        self.wash_status_label.insert("1.0", "导入 TXT 后，AI 自动完成处理。")
        self.wash_status_label.configure(state=tk.DISABLED)
        self.wash_status_label.grid(row=0, column=0, sticky="nsew")
        self.wash_status_scrollbar = DataFeedbackSlimScrollbar(
            status_wrap,
            self.wash_status_label,
            bg=self.colors["panel_soft"],
            thumb="#6f7f96",
            width=8,
            min_thumb=22,
        )
        self.wash_status_scrollbar.grid(row=0, column=1, sticky="ns", padx=(4, 0))
        self.wash_status_label.configure(yscrollcommand=self.wash_status_scrollbar.set)
        self.wash_status_label.bind(
            "<MouseWheel>",
            lambda event, widget=self.wash_status_label: (widget.yview_scroll(-1 if event.delta > 0 else 1, "units"), "break")[1],
        )
        self.wash_progress_bar = tk.Canvas(left, height=8, bg=self.colors["panel_soft"], highlightthickness=0, bd=0)
        self.wash_progress_bar.grid(row=2, column=0, sticky="ew", pady=(7, 0))
        self.wash_progress_bar.grid_remove()
        self.wash_progress_bar.bind("<Configure>", lambda _event: self.draw_wash_progress_bar())
        left.bind("<Configure>", self.update_wash_status_wrap)

        model_wrap = tk.Frame(controls, bg=self.colors["panel_soft"])
        model_wrap.grid(row=0, column=1, sticky="e", padx=12, pady=(10, 6))
        self.wash_generated_stats_label = tk.Label(
            model_wrap,
            text="已生成 0 行 / 0 字",
            bg=self.colors["panel_soft"],
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 9, "bold"),
            anchor="e",
            width=20,
        )
        self.wash_generated_stats_label.pack(side=tk.LEFT, padx=(0, 16))
        tk.Label(
            model_wrap,
            text="模型",
            bg=self.colors["panel_soft"],
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 9, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 8))
        self.wash_model_menu = StyledDropdown(
            model_wrap,
            self.dialogue_model_var,
            self.get_dialogue_model_options(),
            width=150,
            fill="#111b2b",
            active_fill="#182945",
            outline="#24364f",
            active_outline="#43d5ff",
            accent="#43d5ff",
        )
        self.wash_model_menu.pack(side=tk.LEFT)

        style_wrap = tk.Frame(left, bg=self.colors["panel_soft"])
        self.wash_footer_style_wrap = style_wrap
        style_wrap.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        opening_group = tk.Frame(style_wrap, bg=self.colors["panel_soft"])
        self.wash_footer_opening_group = opening_group
        opening_group.grid(row=0, column=0, sticky="w")
        self.wash_movie_opening_check = self._make_wash_supplement_check(
            opening_group,
            "电影补开头",
            self.wash_movie_opening_var,
            self.on_wash_movie_opening_changed,
        )
        self.wash_movie_opening_check.pack(side=tk.LEFT, padx=(0, 12))
        self.wash_supplement_opening_check = self._make_wash_supplement_check(
            opening_group,
            "电视剧补开头",
            self.wash_supplement_opening_var,
            self.on_wash_supplement_opening_changed,
        )
        self.wash_supplement_opening_check.pack(side=tk.LEFT, padx=(0, 12))
        self.wash_opening_style_label = tk.Label(
            opening_group,
            text="开头风格",
            bg=self.colors["panel_soft"],
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 9, "bold"),
        )
        self.wash_opening_style_label.pack(side=tk.LEFT, padx=(0, 8))
        self.wash_opening_style_menu = StyledDropdown(
            opening_group,
            self.wash_opening_style_var,
            ["自动选择", *STRATEGY_NAMES],
            width=190,
            fill="#111b2b",
            active_fill="#182945",
            outline="#24364f",
            active_outline="#43d5ff",
            accent="#43d5ff",
        )
        self.wash_opening_style_menu.pack(side=tk.LEFT)
        ending_group = tk.Frame(style_wrap, bg=self.colors["panel_soft"])
        self.wash_footer_ending_group = ending_group
        self.wash_supplement_ending_check = self._make_wash_supplement_check(
            ending_group,
            "电影专用补结尾",
            self.wash_supplement_ending_var,
            self.on_wash_supplement_ending_changed,
        )
        self.wash_supplement_ending_check.pack(side=tk.LEFT, padx=(12, 0))
        self.wash_tv_ending_check = self._make_wash_supplement_check(
            ending_group,
            "电视剧专用结尾",
            self.wash_tv_ending_var,
            self.on_wash_tv_ending_changed,
        )
        self.wash_tv_ending_check.pack(side=tk.LEFT, padx=(12, 0))
        style_wrap.bind("<Configure>", self.layout_wash_ending_controls)
        self.after_idle(self.layout_wash_ending_controls)
        self.update_wash_supplement_controls()

        action_row = tk.Frame(controls, bg=self.colors["panel_soft"])
        action_row.grid(row=1, column=1, sticky="e", padx=12, pady=(0, 10))
        self.wash_export_button = RoundedTextButton(action_row, "导出 TXT", self.export_script, self.colors["green"], width=86, height=38)
        self.wash_export_button.pack(side=tk.LEFT, padx=(0, 8))
        self.wash_ai_rewrite_button = RoundedTextButton(
            action_row,
            "对话修改",
            lambda: self.open_ai_rewrite_dialog("wash"),
            self.colors["blue"],
            width=104,
            height=38,
        )
        self.wash_ai_rewrite_button.pack(side=tk.LEFT, padx=(0, 8))
        self.wash_length_target_button = RoundedTextButton(
            action_row,
            "点击设置字数",
            self.open_wash_length_target_dialog,
            self.colors["blue"],
            width=118,
            height=38,
        )
        self.wash_length_target_button.pack(side=tk.LEFT, padx=(0, 8))
        self.wash_run_button = RoundedTextButton(action_row, "AI 生成", self.start_wash_generation, self.colors["green"], width=86, height=38)
        self.wash_run_button.pack(side=tk.LEFT, padx=(0, 8))
        self.wash_stop_button = RoundedTextButton(action_row, "停止", self.stop_wash_generation, self.colors["red"], width=68, height=38)
        self.wash_stop_button.pack(side=tk.LEFT)
        self.wash_stop_button.configure(state=tk.DISABLED)
        self.update_wash_output_actions()
