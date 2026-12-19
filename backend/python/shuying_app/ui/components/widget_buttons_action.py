# -*- coding: utf-8 -*-
"""Large action buttons."""

from __future__ import annotations

import tkinter as tk

from shuying_app.ui.components.widget_runtime import blend, get_icon, rounded_rect

class IconActionButton(tk.Canvas):
    def __init__(self, parent, colors, text, icon, color, command, dark_text=False):
        super().__init__(parent, height=52, bg=parent["bg"], highlightthickness=0, cursor="hand2")
        self.colors = colors
        self.text = text
        self.icon = icon
        self.color = color
        self.command = command
        self.dark_text = dark_text
        self.hover = False
        self.disabled = False
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Configure>", lambda _event: self.draw())
        self.draw()

    def _click(self, _event=None):
        if not self.disabled and self.command:
            self.command()

    def _enter(self, _event=None):
        if self.disabled:
            return
        self.hover = True
        self.draw()

    def _leave(self, _event=None):
        self.hover = False
        self.draw()

    def configure(self, cnf=None, **kwargs):
        if cnf:
            kwargs.update(cnf)
        if "text" in kwargs:
            self.text = kwargs.pop("text")
        if "state" in kwargs:
            self.disabled = kwargs.pop("state") == tk.DISABLED
            if self.disabled:
                self.hover = False
            super().configure(cursor="arrow" if self.disabled else "hand2")
        if "bg" in kwargs:
            self.color = kwargs.pop("bg")
        kwargs.pop("fg", None)
        kwargs.pop("foreground", None)
        result = super().configure(**kwargs) if kwargs else None
        self.draw()
        return result

    config = configure

    def draw(self):
        self.delete("all")
        width = max(self.winfo_width(), 160)
        if self.disabled:
            fg = "#6f7e94"
            bg = "#1c2636"
            icon_color = "muted"
            icon_size = 20
        else:
            fg = "#06111d" if self.dark_text else "#f5f8ff"
            bg = blend(self.color, "#ffffff", 0.08) if self.hover else self.color
            icon_color = "dark" if self.dark_text else "white"
            icon_size = 18
        rounded_rect(self, 0, 0, width - 1, 52, 12, bg, None)
        rounded_rect(self, 24, 14, 50, 40, 8, blend(bg, "#000000", 0.12), "")
        self.create_image(37, 27, image=get_icon(self.icon, icon_color, icon_size))
        text_x = 67 if self.hover else 64
        self.create_text(text_x, 26, text=self.text, anchor="w", fill=fg, font=("Microsoft YaHei UI", 11, "bold"))
        self.create_image(width - 32, 26, image=get_icon("arrow", icon_color, 18))


class InstallButton(tk.Canvas):
    def __init__(self, parent, colors, text, icon, color, command):
        super().__init__(parent, height=48, bg=parent["bg"], highlightthickness=0, cursor="hand2")
        self.colors = colors
        self.text = text
        self.icon = icon
        self.color = color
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
        width = max(self.winfo_width(), 180)
        bg = blend(self.color, "#ffffff", 0.06) if self.hover else self.color
        rounded_rect(self, 0, 0, width - 1, 48, 9, bg, None)
        group_width = 156 if "Chrome" in self.text else 132
        start_x = max((width - group_width) / 2, 28)
        self.create_image(start_x, 24, image=get_icon(self.icon, "white", 20))
        self.create_text(
            start_x + 18,
            24,
            text=self.text,
            anchor="w",
            fill="#ffffff",
            font=("Microsoft YaHei UI", 11, "bold"),
        )
