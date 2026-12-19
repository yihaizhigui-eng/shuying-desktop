# -*- coding: utf-8 -*-
"""Slim scrollbar used by data feedback text/list panels."""

from __future__ import annotations

import tkinter as tk

from shuying_app.ui.components.drawing import rounded_rect


class DataFeedbackSlimScrollbar(tk.Canvas):
    def __init__(self, master, scrollable, bg="#08101d", thumb="#c9d3e1", width=10, min_thumb=34):
        super().__init__(
            master,
            width=width,
            bg=bg,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.scrollable = scrollable
        self.thumb_color = thumb
        self.min_thumb = min_thumb
        self.first = 0.0
        self.last = 1.0
        self.drag_offset = 0
        self.bind("<Configure>", lambda _event: self.draw_thumb())
        self.bind("<Button-1>", self.on_click)
        self.bind("<B1-Motion>", self.on_drag)

    def set(self, first, last):
        self.first = float(first)
        self.last = float(last)
        self.draw_thumb()

    def get_thumb_geometry(self):
        height = max(self.winfo_height(), 1)
        first = max(0.0, min(self.first, 1.0))
        last = max(first, min(self.last, 1.0))
        visible = max(last - first, 0.02)
        thumb_h = max(int(height * visible), self.min_thumb)
        thumb_h = min(thumb_h, height)
        if thumb_h >= height:
            y1 = 0
        else:
            y1 = int(first / max(1.0 - visible, 0.001) * (height - thumb_h))
        y1 = max(0, min(y1, height - thumb_h))
        return y1, y1 + thumb_h, thumb_h

    def draw_thumb(self):
        self.delete("all")
        if self.last - self.first >= 0.999:
            return
        width = max(self.winfo_width(), 8)
        y1, y2, _thumb_h = self.get_thumb_geometry()
        rounded_rect(self, width - 7, y1 + 2, width - 2, y2 - 2, 3, self.thumb_color, None)

    def on_click(self, event):
        y1, _y2, thumb_h = self.get_thumb_geometry()
        self.drag_offset = max(0, min(event.y - y1, thumb_h))
        self.move_thumb(event.y - self.drag_offset)
        return "break"

    def on_drag(self, event):
        self.move_thumb(event.y - self.drag_offset)
        return "break"

    def move_thumb(self, thumb_top):
        if not self.scrollable or not self.scrollable.winfo_exists():
            return
        height = max(self.winfo_height(), 1)
        visible = max(self.last - self.first, 0.02)
        thumb_h = max(int(height * visible), self.min_thumb)
        thumb_h = min(thumb_h, height)
        travel = max(height - thumb_h, 1)
        fraction = max(0.0, min(thumb_top / travel, 1.0)) * max(1.0 - visible, 0.0)
        self.scrollable.yview_moveto(fraction)
        self.draw_thumb()
