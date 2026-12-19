# -*- coding: utf-8 -*-
"""Script workspace prompt panel builder."""

from __future__ import annotations

import tkinter as tk

from shuying_app.ui.components.widgets import IconActionButton, RoundedTextButton, Stamp, StatusPill, StyledDropdown


class ScriptWorkspacePromptUIMixin:
    def _build_prompt_panel(self, parent):
        panel = self._panel(parent)
        self.wash_prompt_panel = panel
        panel.grid(row=0, column=1, sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(4, weight=1)

        head = tk.Frame(panel, bg=self.colors["panel"])
        head.grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 12))
        head.columnconfigure(0, weight=1)
        tk.Label(head, text="AI 处理流程", bg=self.colors["panel"], fg=self.colors["text"], font=("Microsoft YaHei UI", 14, "bold")).grid(
            row=0, column=0, sticky="w"
        )

        self.prompt_title = tk.Label(
            panel,
            text="AI 自动处理",
            bg=self.colors["panel"],
            fg=self.colors["cyan"],
            font=("Microsoft YaHei UI", 13, "bold"),
            anchor="w",
        )
        self.prompt_title.grid(row=1, column=0, sticky="ew", padx=18)
        self.prompt_hint = tk.Label(
            panel,
            text="",
            bg=self.colors["panel"],
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify=tk.LEFT,
            wraplength=360,
        )
        self.prompt_hint.grid(row=2, column=0, sticky="ew", padx=18, pady=(4, 10))

        process = tk.Frame(panel, bg="#08101d", highlightthickness=1, highlightbackground=self.colors["line"])
        process.grid(row=3, column=0, sticky="nsew", padx=18)
        process.columnconfigure(0, weight=1)
        tk.Label(
            process,
            text="后台 AI 已内置完整文案处理流程。导入 TXT 后点击生成即可，过程不需要手动选择。",
            bg="#08101d",
            fg="#a6b5ca",
            font=("Microsoft YaHei UI", 10),
            anchor="w",
            justify=tk.LEFT,
            wraplength=430,
        ).grid(row=0, column=0, sticky="ew", padx=14, pady=14)

        self.wash_status_label = tk.Label(
            panel,
            text="底层指令已内置，AI 会自动完成全流程。",
            bg=self.colors["panel"],
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 9, "bold"),
            anchor="w",
        )
        self.wash_status_label.grid(row=4, column=0, sticky="ew", padx=18, pady=(10, 0))
        self.wash_progress_bar = tk.Canvas(panel, height=8, bg=self.colors["panel"], highlightthickness=0, bd=0)
        self.wash_progress_bar.grid(row=5, column=0, sticky="ew", padx=18, pady=(8, 0))
        self.wash_progress_bar.grid_remove()
        self.wash_progress_bar.bind("<Configure>", lambda _event: self.draw_wash_progress_bar())

        actions = tk.Frame(panel, bg=self.colors["panel"])
        actions.grid(row=6, column=0, sticky="ew", padx=18, pady=(10, 16))
        for col in range(4):
            actions.columnconfigure(col, weight=1)

        model_wrap = tk.Frame(actions, bg=self.colors["panel"])
        model_wrap.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 8))
        model_wrap.columnconfigure(1, weight=1)
        tk.Label(
            model_wrap,
            text="模型",
            bg=self.colors["panel"],
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 9, "bold"),
        ).grid(row=0, column=0, sticky="w", padx=(0, 8))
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
        self.wash_model_menu.grid(row=0, column=1, sticky="w")

        self.wash_run_button = self._make_button(actions, "AI 生成", self.start_wash_generation, self.colors["green"])
        self.wash_run_button.grid(row=1, column=0, sticky="ew", padx=(0, 8))
        self.wash_stop_button = RoundedTextButton(actions, "停止", self.stop_wash_generation, self.colors["red"], width=74)
        self.wash_stop_button.grid(row=1, column=1, sticky="ew", padx=(0, 8))
        self.wash_stop_button.configure(state=tk.DISABLED)
        self._make_button(actions, "复制结果", self.copy_wash_result, "#273149").grid(row=1, column=2, sticky="ew")
