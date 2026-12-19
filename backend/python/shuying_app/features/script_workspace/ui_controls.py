# -*- coding: utf-8 -*-
"""Script workspace shared controls and event bindings."""

from __future__ import annotations

import tkinter as tk

from shuying_app.ui.components.widgets import IconActionButton, RoundedTextButton, Stamp, StatusPill, StyledDropdown


class ScriptWorkspaceControlsUIMixin:
    def _panel(self, parent):
        return tk.Frame(parent, bg=self.colors["panel"], highlightthickness=1, highlightbackground=self.colors["line"])

    def _entry(self, parent, variable):
        return tk.Entry(
            parent,
            textvariable=variable,
            bg="#08101d",
            fg=self.colors["text"],
            insertbackground=self.colors["cyan"],
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground=self.colors["line"],
            highlightcolor=self.colors["cyan"],
            font=("Microsoft YaHei UI", 10),
        )

    def _make_button(self, parent, text, command, bg, dark_text=False):
        return RoundedTextButton(parent, text, command, bg, dark_text=dark_text)

    def _make_small_button(self, parent, text, command, bg):
        return tk.Button(
            parent,
            text=text,
            command=command,
            bd=0,
            relief=tk.FLAT,
            bg=bg,
            fg="#f4f7fb",
            activebackground=bg,
            activeforeground="#f4f7fb",
            cursor="hand2",
            font=("Microsoft YaHei UI", 9, "bold"),
            padx=8,
            pady=2,
        )

    def _bind_events(self):
        if hasattr(self, "editor") and self.editor.winfo_exists():
            self.editor.bind("<<Modified>>", self.on_editor_modified)
        if not getattr(self, "backend_ui_click_bound", False):
            self.bind_all("<Button-1>", self.record_backend_ui_click, add="+")
            self.backend_ui_click_bound = True
        self.movie_name.trace_add("write", lambda *_: self.refresh_prompt())
        self.presenter_name.trace_add("write", lambda *_: self.refresh_prompt())
        self.reference_link.trace_add("write", lambda *_: self.refresh_prompt())
