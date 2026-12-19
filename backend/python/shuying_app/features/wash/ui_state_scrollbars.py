# -*- coding: utf-8 -*-
"""Wash editor and result custom scrollbar helpers."""

from __future__ import annotations

import tkinter as tk

_deps = {}


def configure_wash_ui_state_scrollbars_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash UI state dependency not configured: {name}")
    return value


def rounded_gradient_rect(*args, **kwargs):
    return _dep("rounded_gradient_rect")(*args, **kwargs)


def rounded_rect(*args, **kwargs):
    return _dep("rounded_rect")(*args, **kwargs)

class WashUIStateScrollbarsMixin:
    def update_wash_editor_scrollbar(self, first, last):
        self.wash_editor_scroll_first = float(first)
        self.wash_editor_scroll_last = float(last)
        self.draw_wash_editor_scrollbar()

    def get_wash_editor_scrollbar_geometry(self):
        if not hasattr(self, "wash_editor_scrollbar") or not self.wash_editor_scrollbar.winfo_exists():
            return 0, 0, 0
        height = max(self.wash_editor_scrollbar.winfo_height(), 1)
        first = max(0.0, min(getattr(self, "wash_editor_scroll_first", 0.0), 1.0))
        last = max(first, min(getattr(self, "wash_editor_scroll_last", 1.0), 1.0))
        visible = max(last - first, 0.02)
        thumb_h = max(int(height * visible), 34)
        thumb_h = min(thumb_h, height)
        if thumb_h >= height:
            y1 = 0
        else:
            y1 = int(first / max(1.0 - visible, 0.001) * (height - thumb_h))
        y1 = max(0, min(y1, height - thumb_h))
        return y1, y1 + thumb_h, thumb_h

    def draw_wash_editor_scrollbar(self):
        if not hasattr(self, "wash_editor_scrollbar") or not self.wash_editor_scrollbar.winfo_exists():
            return
        canvas = self.wash_editor_scrollbar
        canvas.delete("all")
        if hasattr(self, "editor") and self.editor.winfo_exists():
            first, last = self.editor.yview()
            self.wash_editor_scroll_first = first
            self.wash_editor_scroll_last = last
        else:
            first = getattr(self, "wash_editor_scroll_first", 0.0)
            last = getattr(self, "wash_editor_scroll_last", 1.0)
        if last - first >= 0.999:
            return
        width = max(canvas.winfo_width(), 8)
        y1, y2, _thumb_h = self.get_wash_editor_scrollbar_geometry()
        rounded_rect(canvas, width - 7, y1 + 2, width - 2, y2 - 2, 3, "#c9d3e1", None)

    def on_wash_editor_scrollbar_click(self, event):
        y1, _y2, thumb_h = self.get_wash_editor_scrollbar_geometry()
        self.wash_editor_scroll_drag_offset = max(0, min(event.y - y1, thumb_h))
        self.move_wash_editor_scrollbar_thumb(event.y - self.wash_editor_scroll_drag_offset)
        return "break"

    def on_wash_editor_scrollbar_drag(self, event):
        self.move_wash_editor_scrollbar_thumb(event.y - getattr(self, "wash_editor_scroll_drag_offset", 0))
        return "break"

    def move_wash_editor_scrollbar_thumb(self, thumb_top):
        if not hasattr(self, "editor") or not self.editor.winfo_exists():
            return
        height = max(self.wash_editor_scrollbar.winfo_height(), 1)
        first = max(0.0, min(getattr(self, "wash_editor_scroll_first", 0.0), 1.0))
        last = max(first, min(getattr(self, "wash_editor_scroll_last", 1.0), 1.0))
        visible = max(last - first, 0.02)
        thumb_h = max(int(height * visible), 34)
        thumb_h = min(thumb_h, height)
        travel = max(height - thumb_h, 1)
        fraction = max(0.0, min(thumb_top / travel, 1.0)) * max(1.0 - visible, 0.0)
        self.editor.yview_moveto(fraction)
        self.draw_wash_editor_scrollbar()

    def update_wash_result_scrollbar(self, first, last):
        self.wash_result_scroll_first = float(first)
        self.wash_result_scroll_last = float(last)
        self.draw_wash_result_scrollbar()

    def get_wash_result_scrollbar_geometry(self):
        if not hasattr(self, "wash_result_scrollbar") or not self.wash_result_scrollbar.winfo_exists():
            return 0, 0, 0
        height = max(self.wash_result_scrollbar.winfo_height(), 1)
        first = max(0.0, min(getattr(self, "wash_result_scroll_first", 0.0), 1.0))
        last = max(first, min(getattr(self, "wash_result_scroll_last", 1.0), 1.0))
        visible = max(last - first, 0.02)
        thumb_h = max(int(height * visible), 34)
        thumb_h = min(thumb_h, height)
        if thumb_h >= height:
            y1 = 0
        else:
            y1 = int(first / max(1.0 - visible, 0.001) * (height - thumb_h))
        y1 = max(0, min(y1, height - thumb_h))
        return y1, y1 + thumb_h, thumb_h

    def draw_wash_result_scrollbar(self):
        if not hasattr(self, "wash_result_scrollbar") or not self.wash_result_scrollbar.winfo_exists():
            return
        canvas = self.wash_result_scrollbar
        canvas.delete("all")
        if hasattr(self, "result_editor") and self.result_editor.winfo_exists():
            first, last = self.result_editor.yview()
            self.wash_result_scroll_first = first
            self.wash_result_scroll_last = last
        else:
            first = getattr(self, "wash_result_scroll_first", 0.0)
            last = getattr(self, "wash_result_scroll_last", 1.0)
        if last - first >= 0.999:
            return
        width = max(canvas.winfo_width(), 8)
        y1, y2, _thumb_h = self.get_wash_result_scrollbar_geometry()
        rounded_rect(canvas, width - 7, y1 + 2, width - 2, y2 - 2, 3, "#c9d3e1", None)

    def on_wash_result_scrollbar_click(self, event):
        y1, _y2, thumb_h = self.get_wash_result_scrollbar_geometry()
        self.wash_result_scroll_drag_offset = max(0, min(event.y - y1, thumb_h))
        self.move_wash_result_scrollbar_thumb(event.y - self.wash_result_scroll_drag_offset)
        return "break"

    def on_wash_result_scrollbar_drag(self, event):
        self.move_wash_result_scrollbar_thumb(event.y - getattr(self, "wash_result_scroll_drag_offset", 0))
        return "break"

    def move_wash_result_scrollbar_thumb(self, thumb_top):
        if not hasattr(self, "result_editor") or not self.result_editor.winfo_exists():
            return
        height = max(self.wash_result_scrollbar.winfo_height(), 1)
        first = max(0.0, min(getattr(self, "wash_result_scroll_first", 0.0), 1.0))
        last = max(first, min(getattr(self, "wash_result_scroll_last", 1.0), 1.0))
        visible = max(last - first, 0.02)
        thumb_h = max(int(height * visible), 34)
        thumb_h = min(thumb_h, height)
        travel = max(height - thumb_h, 1)
        fraction = max(0.0, min(thumb_top / travel, 1.0)) * max(1.0 - visible, 0.0)
        self.result_editor.yview_moveto(fraction)
        self.draw_wash_result_scrollbar()
