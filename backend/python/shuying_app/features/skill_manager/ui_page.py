# -*- coding: utf-8 -*-
"""Skill manager page construction."""

from __future__ import annotations

import tkinter as tk

from shuying_app.ui.components.widgets import OcrPillButton, RoundedPanel, get_icon, rounded_rect


class SkillManagerPageBuildMixin:
    def _build_skill_manager_page(self, parent):
        self.ensure_skill_manager_state()
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(0, weight=0)
        parent.rowconfigure(1, weight=1)

        header = tk.Frame(parent, bg=self.colors["app"], height=150)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_propagate(False)
        header.columnconfigure(0, weight=1)
        tk.Label(
            header,
            text="审查 Skill",
            bg=self.colors["app"],
            fg=self.colors["text"],
            font=("Microsoft YaHei UI", 30, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w", padx=(24, 0), pady=(30, 4))
        tk.Label(
            header,
            text="这里可以查看客户端已经安装的写作、审查等 Skill。用户选择文件夹里的 SKILL.md 时，会连同 references/scripts/assets 一起导入，后续创作和审查流程统一由调度 Agent 判断是否调用。",
            bg=self.colors["app"],
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 11),
            anchor="w",
            justify=tk.LEFT,
            wraplength=900,
        ).grid(row=1, column=0, sticky="w", padx=(24, 24))

        panel = RoundedPanel(parent, self.colors, "#0b1020", "#21d7f3", radius=18, height=560)
        panel.grid(row=1, column=0, sticky="nsew", padx=(24, 24), pady=(4, 18))
        self.skill_manager_panel = panel
        main = panel.content
        main.columnconfigure(0, weight=1)
        main.rowconfigure(2, weight=1)

        toolbar = tk.Frame(main, bg="#0b1020")
        toolbar.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 12))
        toolbar.columnconfigure(1, weight=1)
        badge = tk.Canvas(toolbar, width=50, height=50, bg="#0b1020", highlightthickness=0)
        badge.grid(row=0, column=0, padx=(0, 12))
        rounded_rect(badge, 4, 4, 46, 46, 14, "#0f2b3a", None)
        badge.create_image(25, 25, image=get_icon("grid", "white", 24))
        title_col = tk.Frame(toolbar, bg="#0b1020")
        title_col.grid(row=0, column=1, sticky="w")
        tk.Label(title_col, text="客户端 Skill 管理", bg="#0b1020", fg="#ffffff", font=("Microsoft YaHei UI", 17, "bold")).pack(anchor="w")
        tk.Label(title_col, text="查看、刷新、导入用户自己的 Skill 包，并记录自动调用理由", bg="#0b1020", fg="#7dd3fc", font=("Microsoft YaHei UI", 10, "bold")).pack(anchor="w")

        button_row = tk.Frame(toolbar, bg="#0b1020")
        button_row.grid(row=0, column=2, sticky="e")
        OcrPillButton(button_row, "刷新", self.refresh_skill_manager_page, "#0f2b3a", "#0891b2", width=88).grid(row=0, column=0, padx=(0, 8))
        OcrPillButton(button_row, "导入 Skill", self.import_client_skill_folder, "#123326", "#16a34a", width=118).grid(row=0, column=1, padx=(0, 8))
        OcrPillButton(button_row, "用户目录", lambda: self.open_client_skill_dir("user"), "#1f2937", "#334155", width=104).grid(row=0, column=2)

        summary = tk.Frame(main, bg="#101827", highlightthickness=1, highlightbackground="#273247")
        summary.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 12))
        for col in range(4):
            summary.columnconfigure(col, weight=1)
        self.skill_manager_total_label = self._skill_metric(summary, "全部 Skill", "0", "#21d7f3", 0)
        self.skill_manager_builtin_label = self._skill_metric(summary, "内置", "0", "#f1bc24", 1)
        self.skill_manager_user_label = self._skill_metric(summary, "用户导入", "0", "#17b86a", 2)
        self.skill_manager_status_label = self._skill_metric(summary, "状态", self.skill_manager_status_text, "#94a3b8", 3, wide=True)

        self._build_skill_manager_list_area(main)
        self.refresh_skill_manager_page()
        self._bind_body_mousewheel_tree(parent)
        self.schedule_responsive_layout()

    def _skill_metric(self, parent, label, value, color, column, wide=False):
        box = tk.Frame(parent, bg="#101827")
        box.grid(row=0, column=column, sticky="ew", padx=(16 if column == 0 else 8, 16 if column == 3 else 8), pady=12)
        tk.Label(box, text=label, bg="#101827", fg="#64748b", font=("Microsoft YaHei UI", 8, "bold")).pack(anchor="w")
        value_label = tk.Label(
            box,
            text=value,
            bg="#101827",
            fg=color,
            font=("Microsoft YaHei UI", 13 if not wide else 10, "bold"),
            anchor="w",
        )
        value_label.pack(anchor="w", pady=(3, 0))
        return value_label
