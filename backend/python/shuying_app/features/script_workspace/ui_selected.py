# -*- coding: utf-8 -*-
"""Selected script workspace page builders."""

from __future__ import annotations

import tkinter as tk

from shuying_app.features.script_workspace.ui_selected_footer import ScriptWorkspaceSelectedFooterMixin
from shuying_app.ui.components.widgets import IconActionButton, Stamp, StatusPill, StyledDropdown


class ScriptWorkspaceSelectedUIMixin(ScriptWorkspaceSelectedFooterMixin):
    def _build_selected_hero(self, parent):
        hero = tk.Frame(
            parent,
            bg="#0c1a2b",
            highlightthickness=1,
            highlightbackground="#193456",
        )
        hero.grid(row=0, column=0, sticky="ew")
        hero.columnconfigure(0, weight=1)

        copy = tk.Frame(hero, bg="#0c1a2b")
        copy.grid(row=0, column=0, sticky="nsew", padx=26, pady=(10, 12))

        StatusPill(copy, self.colors, "#0c1a2b", text="系统就绪").pack(anchor="w")
        tk.Label(
            copy,
            text="精选作品（签约前）",
            bg="#0c1a2b",
            fg=self.colors["cyan"],
            font=("Microsoft YaHei UI", 25, "bold"),
        ).pack(anchor="w", pady=(10, 4))
        tk.Label(
            copy,
            text="导入普通解说 TXT，统一选择一个 AI 模型，一键生成低相似度、高增量的精选文案",
            bg="#0c1a2b",
            fg="#a6b5ca",
            font=("Microsoft YaHei UI", 12),
        ).pack(anchor="w")

        Stamp(hero, self.colors, self.get_user_stamp_text()).grid(row=0, column=1, sticky="e", padx=(10, 28), pady=(4, 4))

    def _build_selected_work_area(self, parent):
        work = tk.Frame(parent, bg=self.colors["app"])
        self.selected_work_area = work
        work.grid(row=1, column=0, rowspan=2, sticky="nsew", pady=(16, 16), padx=(0, 0))
        work.columnconfigure(0, weight=1)
        work.rowconfigure(0, weight=1)
        work.rowconfigure(1, weight=0)

        self._build_selected_editor_panel(work)
        self._build_selected_footer(work)

    def _build_selected_editor_panel(self, parent):
        panel = self._panel(parent)
        self.selected_editor_panel = panel
        panel.grid(row=0, column=0, sticky="nsew", padx=0)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(5, weight=1)

        upload = tk.Frame(panel, bg=self.colors["panel"])
        upload.grid(row=0, column=0, sticky="ew", padx=24, pady=(16, 12))
        upload.columnconfigure(0, weight=1)
        upload.columnconfigure(1, weight=0)
        tk.Label(
            upload,
            text="01. 导入普通解说 TXT",
            bg=self.colors["panel"],
            fg=self.colors["text"],
            font=("Microsoft YaHei UI", 14, "bold"),
        ).grid(row=0, column=0, sticky="w", pady=(0, 10))

        model_wrap = tk.Frame(upload, bg=self.colors["panel"])
        model_wrap.grid(row=0, column=1, sticky="e", pady=(0, 10))
        tk.Label(
            model_wrap,
            text="模型",
            bg=self.colors["panel"],
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 9, "bold"),
        ).pack(side=tk.LEFT, padx=(0, 8))
        self.selected_model_menu = StyledDropdown(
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
        self.selected_model_menu.pack(side=tk.LEFT)

        actions = tk.Frame(upload, bg=self.colors["panel"])
        actions.grid(row=1, column=0, columnspan=2, sticky="ew")
        actions.columnconfigure(0, weight=1)
        actions.columnconfigure(1, weight=1)
        IconActionButton(actions, self.colors, "导入 TXT", "subtitle", self.colors["green"], self.choose_subtitle).grid(
            row=0, column=0, sticky="ew", padx=(0, 10)
        )
        IconActionButton(actions, self.colors, "一键生成精选文案", "edit", self.colors["green"], self.start_selected_generation).grid(
            row=0, column=1, sticky="ew"
        )

        hint_row = tk.Frame(panel, bg=self.colors["panel"])
        hint_row.grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 12))
        tk.Label(
            hint_row,
            text="对白格式：[角色名]台词",
            bg="#10233e",
            fg="#78bfff",
            font=("Microsoft YaHei UI", 10, "bold"),
            padx=12,
            pady=5,
        ).pack(side=tk.LEFT)

        head = tk.Frame(panel, bg=self.colors["panel"])
        head.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 8))
        head.columnconfigure(0, weight=1)
        tk.Label(head, text="精选文案工作区", bg=self.colors["panel"], fg=self.colors["text"], font=("Microsoft YaHei UI", 14, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        self._make_button(head, "清空", self.reset_all, "#243047").grid(row=0, column=1, sticky="e")

        fields = tk.Frame(panel, bg=self.colors["panel"])
        fields.grid(row=3, column=0, sticky="ew", padx=18, pady=(0, 8))
        fields.columnconfigure(1, weight=1)
        fields.columnconfigure(3, weight=1)
        tk.Label(fields, text="片名", bg=self.colors["panel"], fg=self.colors["muted"]).grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.movie_entry = self._entry(fields, self.movie_name)
        self.movie_entry.grid(row=0, column=1, sticky="ew", padx=(0, 14))
        tk.Label(fields, text="个人 IP", bg=self.colors["panel"], fg=self.colors["muted"]).grid(row=0, column=2, sticky="w", padx=(0, 8))
        self.presenter_entry = self._entry(fields, self.presenter_name)
        self.presenter_entry.grid(row=0, column=3, sticky="ew")

        file_meta = tk.Frame(panel, bg=self.colors["panel_soft"], highlightthickness=1, highlightbackground=self.colors["line"])
        file_meta.grid(row=4, column=0, sticky="ew", padx=18, pady=(0, 8))
        file_meta.columnconfigure(0, weight=1)
        file_meta.columnconfigure(1, weight=1)
        self.video_label = tk.Label(
            file_meta,
            text="原文：未导入",
            bg=self.colors["panel_soft"],
            fg=self.colors["muted"],
            anchor="w",
            font=("Microsoft YaHei UI", 9),
        )
        self.video_label.grid(row=0, column=0, sticky="ew", padx=12, pady=9)
        self.subtitle_label = tk.Label(
            file_meta,
            text="精选成稿：等待生成",
            bg=self.colors["panel_soft"],
            fg=self.colors["muted"],
            anchor="w",
            font=("Microsoft YaHei UI", 9),
        )
        self.subtitle_label.grid(row=0, column=1, sticky="ew", padx=12, pady=9)

        text_wrap = tk.Frame(panel, bg=self.colors["panel"])
        text_wrap.grid(row=5, column=0, sticky="nsew", padx=18)
        text_wrap.columnconfigure(0, weight=1, uniform="selected_editor_columns")
        text_wrap.columnconfigure(1, weight=1, uniform="selected_editor_columns")
        text_wrap.rowconfigure(1, weight=1)

        tk.Label(
            text_wrap,
            text="原始文案 / 对白校对",
            bg=self.colors["panel"],
            fg=self.colors["text"],
            font=("Microsoft YaHei UI", 11, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=(0, 8), pady=(0, 6))
        tk.Label(
            text_wrap,
            text="实时生成文案",
            bg=self.colors["panel"],
            fg=self.colors["text"],
            font=("Microsoft YaHei UI", 11, "bold"),
            anchor="w",
        ).grid(row=0, column=1, sticky="ew", padx=(8, 0), pady=(0, 6))

        source_wrap = tk.Frame(text_wrap, bg=self.colors["panel"])
        source_wrap.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
        source_wrap.columnconfigure(0, weight=1)
        source_wrap.rowconfigure(0, weight=1)
        self.editor = tk.Text(
            source_wrap,
            wrap=tk.WORD,
            undo=True,
            font=("Microsoft YaHei UI", 11),
            bg="#08101d",
            fg=self.colors["text"],
            insertbackground=self.colors["cyan"],
            selectbackground="#1c6080",
            selectforeground="#ffffff",
            relief=tk.FLAT,
            height=1,
            padx=14,
            pady=14,
            spacing1=2,
            spacing3=5,
        )
        self.editor.grid(row=0, column=0, sticky="nsew")
        self.wash_editor_scrollbar = tk.Canvas(source_wrap, width=10, bg="#08101d", highlightthickness=0, bd=0, cursor="hand2")
        self.wash_editor_scrollbar.grid(row=0, column=1, sticky="ns", padx=(6, 0))
        self.wash_editor_scrollbar.bind("<Configure>", lambda _event: self.draw_wash_editor_scrollbar())
        self.wash_editor_scrollbar.bind("<Button-1>", self.on_wash_editor_scrollbar_click)
        self.wash_editor_scrollbar.bind("<B1-Motion>", self.on_wash_editor_scrollbar_drag)
        self.editor.configure(yscrollcommand=self.update_wash_editor_scrollbar)
        self.editor.bind("<<Modified>>", self.on_editor_modified)

        result_wrap = tk.Frame(text_wrap, bg=self.colors["panel"])
        result_wrap.grid(row=1, column=1, sticky="nsew", padx=(8, 0))
        result_wrap.columnconfigure(0, weight=1)
        result_wrap.rowconfigure(0, weight=1)
        self.result_editor = tk.Text(
            result_wrap,
            wrap=tk.WORD,
            undo=False,
            font=("Microsoft YaHei UI", 11),
            bg="#08101d",
            fg=self.colors["text"],
            insertbackground=self.colors["cyan"],
            selectbackground="#1c6080",
            selectforeground="#ffffff",
            relief=tk.FLAT,
            height=1,
            padx=14,
            pady=14,
            spacing1=2,
            spacing3=5,
        )
        self.result_editor.grid(row=0, column=0, sticky="nsew")
        self.result_editor.configure(state=tk.DISABLED, yscrollcommand=self.update_wash_result_scrollbar)
        self.wash_result_scrollbar = tk.Canvas(result_wrap, width=10, bg="#08101d", highlightthickness=0, bd=0, cursor="hand2")
        self.wash_result_scrollbar.grid(row=0, column=1, sticky="ns", padx=(6, 0))
        self.wash_result_scrollbar.bind("<Configure>", lambda _event: self.draw_wash_result_scrollbar())
        self.wash_result_scrollbar.bind("<Button-1>", self.on_wash_result_scrollbar_click)
        self.wash_result_scrollbar.bind("<B1-Motion>", self.on_wash_result_scrollbar_drag)
