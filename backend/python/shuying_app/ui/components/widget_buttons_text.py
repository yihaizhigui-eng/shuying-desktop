# -*- coding: utf-8 -*-
"""Text and pill command buttons."""

from __future__ import annotations

import tkinter as tk

from shuying_app.ui.components.widget_runtime import blend, get_icon, rounded_rect

class RoundedTextButton(tk.Canvas):
    def __init__(self, parent, text, command, bg, dark_text=False, width=96, height=44):
        super().__init__(parent, width=width, height=height, bg=parent["bg"], highlightthickness=0, cursor="hand2")
        self.text = text
        self.command = command
        self.fill = bg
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
            super().configure(cursor="arrow" if self.disabled else "hand2")
        if "bg" in kwargs:
            self.fill = kwargs.pop("bg")
        kwargs.pop("fg", None)
        kwargs.pop("foreground", None)
        result = super().configure(**kwargs) if kwargs else None
        self.draw()
        return result

    config = configure

    def draw(self):
        self.delete("all")
        width = max(self.winfo_width(), 72)
        height = max(self.winfo_height(), 34)
        if self.disabled:
            fill = "#1c2636"
            fg = "#6f7e94"
        else:
            fill = blend(self.fill, "#ffffff", 0.08) if self.hover else self.fill
            fg = "#04101a" if self.dark_text else "#f4f7fb"
        rounded_rect(self, 0, 0, width - 1, height - 1, 8, fill, None)
        self.create_text(
            width / 2,
            height / 2,
            text=self.text,
            fill=fg,
            font=("Microsoft YaHei UI", 10, "bold"),
        )


class PillNextButton(tk.Canvas):
    def __init__(self, parent, colors, text, command):
        super().__init__(parent, width=244, height=38, bg=parent["bg"], highlightthickness=0, cursor="hand2")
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
        width = max(self.winfo_width(), 220)
        bg = "#111b2b" if self.hover else "#0a101d"
        outline = "#2d3d56" if self.hover else "#1e2a3e"
        rounded_rect(self, 0, 0, width - 1, 37, 18, bg, outline, 1)
        self.create_text(
            width / 2 - 10,
            19,
            text=self.text,
            anchor="center",
            fill="#9facc0" if not self.hover else "#dbe6f3",
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        self.create_image(width - 28, 19, image=get_icon("arrow", "muted" if not self.hover else "white", 18))


class OcrPillButton(tk.Canvas):
    def __init__(self, parent, text, command, fill="#242434", active_fill="#2e2d42", width=92, icon=None):
        super().__init__(parent, width=width, height=42, bg=parent["bg"], highlightthickness=0, cursor="hand2")
        self.button_width = width
        self.text = text
        self.command = command
        self.fill = fill
        self.active_fill = active_fill
        self.icon = icon
        self.hover = False
        self.disabled = False
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Configure>", lambda _event: self.draw())
        self.draw()

    def _click(self, _event=None):
        if not self.disabled:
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
        result = super().configure(**kwargs) if kwargs else None
        self.draw()
        return result

    config = configure

    def draw(self):
        self.delete("all")
        width = max(self.winfo_width(), self.button_width, 72)
        fill = "#1c2636" if self.disabled else self.active_fill if self.hover else self.fill
        text_color = "#6f7e94" if self.disabled else "#ffffff"
        icon_color = "muted" if self.disabled else "white"
        outline = "#3a394d" if self.fill != "#746cff" else "#746cff"
        rounded_rect(self, 1, 3, width - 2, 39, 18, fill, outline, 1)
        if self.icon:
            self.create_image(width / 2 - 18, 21, image=get_icon(self.icon, icon_color, 18))
            self.create_text(
                width / 2 - 4,
                21,
                text=self.text,
                anchor="w",
                fill=text_color,
                font=("Microsoft YaHei UI", 9, "bold"),
            )
        else:
            self.create_text(
                width / 2,
                21,
                text=self.text,
                fill=text_color,
                font=("Microsoft YaHei UI", 9, "bold"),
            )
