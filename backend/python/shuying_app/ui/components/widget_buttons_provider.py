# -*- coding: utf-8 -*-
"""Provider selection button."""

from __future__ import annotations

import tkinter as tk

from shuying_app.ui.components.widget_runtime import blend, get_icon, rounded_rect

class ProviderChoiceButton(tk.Canvas):
    def __init__(self, parent, text, variable, value, command=None, width=248):
        super().__init__(parent, width=width, height=30, bg=parent["bg"], highlightthickness=0, cursor="hand2")
        self.button_width = width
        self.text = text
        self.variable = variable
        self.value = value
        self.command = command
        self.hover = False
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Configure>", lambda _event: self.draw())
        self.variable.trace_add("write", lambda *_: self.draw_if_alive())
        self.draw()

    def _click(self, _event=None):
        self.variable.set(self.value)
        if self.command:
            self.command()

    def _enter(self, _event=None):
        self.hover = True
        self.draw()

    def _leave(self, _event=None):
        self.hover = False
        self.draw()

    def draw_if_alive(self):
        try:
            if self.winfo_exists():
                self.draw()
        except tk.TclError:
            pass

    def draw(self):
        self.delete("all")
        width = max(self.winfo_width(), self.button_width)
        selected = self.variable.get() == self.value
        fill = "#163a4a" if selected else "#111b2b"
        if self.hover and not selected:
            fill = "#18263b"
        outline = "#43d5ff" if selected else "#22304a"
        rounded_rect(self, 1, 1, width - 2, 28, 7, fill, outline, 1)
        dot_fill = "#43d5ff" if selected else "#475971"
        self.create_oval(14, 11, 22, 19, fill=dot_fill, outline="")
        self.create_text(
            32,
            15,
            text=self.text,
            anchor="w",
            fill="#ffffff" if selected else "#c9d6e7",
            font=("Microsoft YaHei UI", 9, "bold"),
        )
