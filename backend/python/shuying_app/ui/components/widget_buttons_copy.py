# -*- coding: utf-8 -*-
"""Copy buttons."""

from __future__ import annotations

import tkinter as tk

from shuying_app.ui.components.widget_runtime import blend, get_icon, rounded_rect

class MiniCopyButton(tk.Canvas):
    def __init__(self, parent, colors, text, command):
        super().__init__(parent, width=42, height=28, bg=parent["bg"], highlightthickness=0, cursor="hand2")
        self.colors = colors
        self.text = text
        self.command = command
        self.hover = False
        self.bind("<Button-1>", lambda _event: self.command())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.draw()

    def _enter(self, _event=None):
        self.hover = True
        self.draw()

    def _leave(self, _event=None):
        self.hover = False
        self.draw()

    def draw(self):
        self.delete("all")
        fill = "#3e4f69" if self.hover else "#334158"
        rounded_rect(self, 0, 0, 42, 28, 2, fill, None)
        self.create_text(
            21,
            14,
            text=self.text,
            fill="#ffffff",
            font=("Microsoft YaHei UI", 9, "bold"),
        )


class WideCopyButton(tk.Canvas):
    def __init__(self, parent, colors, text, command):
        super().__init__(parent, height=36, bg=parent["bg"], highlightthickness=0, cursor="hand2")
        self.colors = colors
        self.text = text
        self.command = command
        self.hover = False
        self.bind("<Button-1>", lambda _event: self.command())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Configure>", lambda _event: self.draw())
        self.draw()

    def _enter(self, _event=None):
        self.hover = True
        self.draw()

    def _leave(self, _event=None):
        self.hover = False
        self.draw()

    def draw(self):
        self.delete("all")
        width = max(self.winfo_width(), 120)
        fill = "#f09912" if self.hover else "#e88700"
        rounded_rect(self, 0, 0, width - 1, 35, 7, fill, None)
        self.create_text(
            width / 2,
            18,
            text=self.text,
            fill="#ffffff",
            font=("Microsoft YaHei UI", 10, "bold"),
        )
