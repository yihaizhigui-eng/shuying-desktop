# -*- coding: utf-8 -*-
"""Wash script workspace page builders."""

from __future__ import annotations

import tkinter as tk

from shuying_app.features.script_workspace.ui_wash_footer import ScriptWorkspaceWashFooterMixin
from shuying_app.ui.components.widgets import IconActionButton, Stamp, StatusPill


class ScriptWorkspaceWashUIMixin(ScriptWorkspaceWashFooterMixin):
    def _build_hero(self, parent):
        hero = tk.Frame(
            parent,
            bg="#0c1a2b",
            highlightthickness=1,
            highlightbackground="#193456",
        )
        hero.grid(row=0, column=0, sticky="ew")
        hero.columnconfigure(0, weight=1)

        copy = tk.Frame(hero, bg="#0c1a2b")
        copy.grid(row=0, column=0, sticky="nsew", padx=26, pady=(10, 10))

        StatusPill(copy, self.colors, "#0c1a2b").pack(anchor="w")
        title_row = tk.Frame(copy, bg="#0c1a2b")
        title_row.pack(anchor="w", pady=(8, 4))
        tk.Label(
            title_row,
            text="注意：此功能必须是签约后才可使用",
            bg="#0c1a2b",
            fg=self.colors["cyan"],
            font=("Microsoft YaHei UI", 25, "bold"),
        ).pack(side=tk.LEFT)
        tk.Label(
            copy,
            text="上传 TXT 文案后，AI 会在后台自动处理并产出成稿",
            bg="#0c1a2b",
            fg="#a6b5ca",
            font=("Microsoft YaHei UI", 12),
        ).pack(anchor="w")

        Stamp(hero, self.colors, self.get_user_stamp_text()).grid(row=0, column=1, sticky="e", padx=(10, 28), pady=(4, 4))

    def _build_material_card(self, parent):
        card = tk.Frame(
            parent,
            bg="#0d1424",
            highlightthickness=1,
            highlightbackground="#22304a",
        )
        self.wash_material_card = card
        card.grid(row=1, column=0, sticky="ew", pady=(16, 16), padx=(0, 0))
        card.columnconfigure(0, weight=1)

        tk.Label(
            card,
            text="01. 上传 TXT 文案",
            bg="#0d1424",
            fg=self.colors["text"],
            font=("Microsoft YaHei UI", 14, "bold"),
        ).grid(row=0, column=0, sticky="w", padx=24, pady=(20, 14))

        actions = tk.Frame(card, bg="#0d1424")
        actions.grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 20))
        actions.columnconfigure(0, weight=1)
        actions.columnconfigure(1, weight=1)
        actions.columnconfigure(2, weight=1)

        IconActionButton(actions, self.colors, "导入 TXT 文案", "subtitle", self.colors["green"], self.choose_subtitle).grid(
            row=0, column=0, sticky="ew", padx=(0, 10)
        )
        IconActionButton(actions, self.colors, "开始 AI 生成", "edit", self.colors["blue"], self.start_wash_generation).grid(
            row=0, column=1, sticky="ew", padx=(0, 10)
        )
        self.wash_top_export_button = IconActionButton(actions, self.colors, "导出成品 TXT", "download", "#273149", self.export_script)
        self.wash_top_export_button.grid(row=0, column=2, sticky="ew")

    def _build_work_area(self, parent):
        work = tk.Frame(parent, bg=self.colors["app"])
        self.wash_work_area = work
        work.grid(row=1, column=0, rowspan=2, sticky="nsew", pady=(16, 16), padx=(0, 0))
        work.columnconfigure(0, weight=1)
        work.rowconfigure(0, weight=1)
        work.rowconfigure(1, weight=0)

        self._build_editor_panel(work)
        self._build_wash_footer(work)

    def _build_editor_panel(self, parent):
        panel = self._panel(parent)
        self.wash_editor_panel = panel
        panel.grid(row=0, column=0, sticky="nsew", padx=0)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(5, weight=1)

        upload = tk.Frame(panel, bg=self.colors["panel"])
        upload.grid(row=0, column=0, sticky="ew", padx=24, pady=(16, 12))
        upload.columnconfigure(0, weight=1)
        tk.Label(
            upload,
            text="01. 上传 TXT 文案",
            bg=self.colors["panel"],
            fg=self.colors["text"],
            font=("Microsoft YaHei UI", 14, "bold"),
        ).grid(row=0, column=0, sticky="w", pady=(0, 10))

        actions = tk.Frame(upload, bg=self.colors["panel"])
        actions.grid(row=1, column=0, sticky="ew")
        actions.columnconfigure(0, weight=1)
        actions.columnconfigure(1, weight=1)
        actions.columnconfigure(2, weight=1)
        IconActionButton(actions, self.colors, "导入 TXT 文案", "subtitle", self.colors["green"], self.choose_subtitle).grid(
            row=0, column=0, sticky="ew", padx=(0, 10)
        )
        IconActionButton(actions, self.colors, "开始 AI 生成", "edit", self.colors["blue"], self.start_wash_generation).grid(
            row=0, column=1, sticky="ew", padx=(0, 10)
        )
        self.wash_header_export_button = IconActionButton(actions, self.colors, "导出成品 TXT", "download", "#273149", self.export_script)
        self.wash_header_export_button.grid(row=0, column=2, sticky="ew")

        tk.Frame(panel, bg=self.colors["line"], height=1).grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 12))

        head = tk.Frame(panel, bg=self.colors["panel"])
        head.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 8))
        head.columnconfigure(0, weight=1)
        tk.Label(head, text="TXT 文案编辑区", bg=self.colors["panel"], fg=self.colors["text"], font=("Microsoft YaHei UI", 14, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        self._make_button(head, "清空", self.reset_all, "#243047").grid(row=0, column=1, sticky="e")

        fields = tk.Frame(panel, bg=self.colors["panel"])
        fields.grid(row=3, column=0, sticky="ew", padx=18, pady=(0, 8))
        fields.columnconfigure(1, weight=1)
        fields.columnconfigure(3, weight=1)
        tk.Label(fields, text="电影名", bg=self.colors["panel"], fg=self.colors["muted"]).grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.movie_entry = self._entry(fields, self.movie_name)
        self.movie_entry.grid(row=0, column=1, sticky="ew", padx=(0, 14))
        tk.Label(fields, text="署名", bg=self.colors["panel"], fg=self.colors["muted"]).grid(row=0, column=2, sticky="w", padx=(0, 8))
        self.presenter_entry = self._entry(fields, self.presenter_name)
        self.presenter_entry.grid(row=0, column=3, sticky="ew")

        file_meta = tk.Frame(panel, bg=self.colors["panel_soft"], highlightthickness=1, highlightbackground=self.colors["line"])
        file_meta.grid(row=4, column=0, sticky="ew", padx=18, pady=(0, 8))
        file_meta.columnconfigure(0, weight=1)
        file_meta.columnconfigure(1, weight=1)
        self.video_label = tk.Label(
            file_meta,
            text="修改前：未导入",
            bg=self.colors["panel_soft"],
            fg=self.colors["muted"],
            anchor="w",
            font=("Microsoft YaHei UI", 9),
        )
        self.video_label.grid(row=0, column=0, sticky="ew", padx=12, pady=9)
        self.subtitle_label = tk.Label(
            file_meta,
            text="修改后：等待生成",
            bg=self.colors["panel_soft"],
            fg=self.colors["muted"],
            anchor="w",
            font=("Microsoft YaHei UI", 9),
        )
        self.subtitle_label.grid(row=0, column=1, sticky="ew", padx=12, pady=9)

        text_wrap = tk.Frame(panel, bg=self.colors["panel"])
        text_wrap.grid(row=5, column=0, sticky="nsew", padx=18)
        text_wrap.columnconfigure(0, weight=1, uniform="wash_editor_columns")
        text_wrap.columnconfigure(1, weight=1, uniform="wash_editor_columns")
        text_wrap.rowconfigure(0, weight=1)

        source_wrap = tk.Frame(text_wrap, bg=self.colors["panel"])
        source_wrap.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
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
        result_wrap.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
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
