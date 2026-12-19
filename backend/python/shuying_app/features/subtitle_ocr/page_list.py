# -*- coding: utf-8 -*-
"""Subtitle OCR list rendering and scrollbar helpers."""

from __future__ import annotations

import math
import os
import re
import time
import tkinter as tk

from shuying_app.ui.components.widgets import OcrPillButton, PillNextButton, get_icon, rounded_rect

_deps = {}


def configure_subtitle_page_list_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle OCR page UI dependency not configured: {name}")
    return value


def get_subocr_dir(*args, **kwargs):
    return _dep("get_subocr_dir")(*args, **kwargs)


class SubtitlePageListMixin:
    def refresh_subtitle_count(self):
        if not hasattr(self, "subtitle_count_label") or not self.subtitle_count_label.winfo_exists():
            return
        count = len(self.get_subtitle_display_items())
        self.subtitle_count_label.configure(text=f"{count} 条")
        self.refresh_style_memory_count()
        self.refresh_subtitle_next_visibility()

    def refresh_style_memory_count(self):
        if not hasattr(self, "subtitle_memory_count_label") or not self.subtitle_memory_count_label.winfo_exists():
            return
        try:
            if hasattr(self, "ensure_style_memory_source_policy_migrated"):
                self.ensure_style_memory_source_policy_migrated()
            profile = self.load_style_memory_profile()
            count = int(profile.get("sample_count") or 0)
        except Exception:
            count = 0
        self.subtitle_memory_count_label.configure(text=f"学习库 {count} 条")

    def refresh_subtitle_next_visibility(self):
        if not hasattr(self, "subtitle_bottom_actions") or not self.subtitle_bottom_actions.winfo_exists():
            return
        if self.pending_subtitle_text.strip() and not self.is_subtitle_worker_running():
            self.subtitle_bottom_actions.grid()
        else:
            self.subtitle_bottom_actions.grid_remove()

    def refresh_subtitle_list(self):
        if not hasattr(self, "subtitle_list") or not self.subtitle_list.winfo_exists():
            return
        self.subtitle_list_refresh_pending = False
        self.subtitle_list.configure(state=tk.NORMAL)
        self.subtitle_list.delete("1.0", tk.END)
        self.write_subtitle_list_text()
        self.subtitle_list.configure(state=tk.DISABLED)
        self.refresh_subtitle_count()
        self.draw_subtitle_drop_area()

    def schedule_subtitle_list_refresh(self, delay_ms=350):
        self.subtitle_list_refresh_pending = True
        if getattr(self, "subtitle_list_refresh_job", None):
            return
        try:
            self.subtitle_list_refresh_job = self.after(delay_ms, self.flush_subtitle_list_refresh)
        except tk.TclError:
            self.subtitle_list_refresh_job = None

    def flush_subtitle_list_refresh(self):
        self.subtitle_list_refresh_job = None
        if getattr(self, "subtitle_list_refresh_pending", False):
            self.refresh_subtitle_list()

    def cancel_subtitle_list_refresh(self):
        job = getattr(self, "subtitle_list_refresh_job", None)
        if job:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        self.subtitle_list_refresh_job = None
        self.subtitle_list_refresh_pending = False

    def write_subtitle_list_text(self):
        self.subtitle_list.tag_configure("time", foreground="#746cff", font=("Consolas", 8))
        self.subtitle_list.tag_configure("subtitle_item", foreground="#f4f1ff", font=("Microsoft YaHei UI", 10, "bold"), spacing3=10)
        self.subtitle_list.tag_configure("empty", justify=tk.CENTER, foreground="#74738a", font=("Microsoft YaHei UI", 10))

        items = self.get_subtitle_display_items()
        if items:
            for item in items:
                self.subtitle_list.insert(tk.END, f"{item['time']}\n", "time")
                self.subtitle_list.insert(tk.END, f"{item['text']}\n\n", "subtitle_item")
            return
        self.subtitle_list.insert("1.0", "\n\n\n暂无字幕", "empty")

    def get_subtitle_display_items(self):
        if self.subtitle_segments:
            items = []
            for item in self.sorted_subtitle_segments(self.subtitle_segments):
                text = " / ".join(self.prune_subtitle_noise_texts(item.get("texts", []))).strip()
                if not text:
                    continue
                items.append(
                    {
                        "time": f"{self.format_us_time(item['start_us'])} → {self.format_us_time(item['end_us'])}",
                        "text": text,
                    }
                )
            return items

        items = []
        for line in self.pending_subtitle_text.splitlines():
            line = line.strip()
            if not line:
                continue
            match = re.match(r"^\[(.+?)\s*-\s*(.+?)\]\s*(.+)$", line)
            if match:
                text = self.clean_subtitle_ocr_text(match.group(3))
                if text:
                    items.append({"time": f"{match.group(1)} → {match.group(2)}", "text": text})
            else:
                text = self.clean_subtitle_ocr_text(line)
                if text:
                    items.append({"time": "", "text": text})
        return items

    def format_us_time(self, us):
        total_ms = max(int(us / 1000), 0)
        seconds_total = total_ms // 1000
        minutes = seconds_total // 60
        seconds = seconds_total % 60
        return f"{minutes:02d}:{seconds:02d}"

    def bind_subtitle_list_scroll(self):
        if not hasattr(self, "subtitle_list") or not self.subtitle_list.winfo_exists():
            return
        widgets = [self.subtitle_list]
        if hasattr(self, "subtitle_list_wrap") and self.subtitle_list_wrap.winfo_exists():
            widgets.append(self.subtitle_list_wrap)
        for widget in widgets:
            widget.bind("<MouseWheel>", self._on_subtitle_list_mousewheel)
            widget.bind("<Button-4>", lambda _event: self._on_subtitle_list_mousewheel_delta(-1))
            widget.bind("<Button-5>", lambda _event: self._on_subtitle_list_mousewheel_delta(1))

    def _on_subtitle_list_mousewheel(self, event):
        direction = -1 if event.delta > 0 else 1
        return self._on_subtitle_list_mousewheel_delta(direction)

    def _on_subtitle_list_mousewheel_delta(self, direction):
        if hasattr(self, "subtitle_list") and self.subtitle_list.winfo_exists():
            self.subtitle_list.yview_scroll(direction * 3, "units")
            self.update_idletasks()
            first, last = self.subtitle_list.yview()
            self.update_subtitle_scrollbar(first, last)
        return "break"

    def update_subtitle_scrollbar(self, first, last):
        self.subtitle_scroll_first = float(first)
        self.subtitle_scroll_last = float(last)
        self.draw_subtitle_scrollbar()

    def get_subtitle_scrollbar_geometry(self):
        if not hasattr(self, "subtitle_scrollbar") or not self.subtitle_scrollbar.winfo_exists():
            return 0, 0, 0
        height = max(self.subtitle_scrollbar.winfo_height(), 1)
        first = max(0.0, min(getattr(self, "subtitle_scroll_first", 0.0), 1.0))
        last = max(first, min(getattr(self, "subtitle_scroll_last", 1.0), 1.0))
        visible = max(last - first, 0.02)
        thumb_h = max(int(height * visible), 34)
        thumb_h = min(thumb_h, height)
        if thumb_h >= height:
            y1 = 0
        else:
            y1 = int(first / max(1.0 - visible, 0.001) * (height - thumb_h))
        y1 = max(0, min(y1, height - thumb_h))
        return y1, y1 + thumb_h, thumb_h

    def draw_subtitle_scrollbar(self):
        if not hasattr(self, "subtitle_scrollbar") or not self.subtitle_scrollbar.winfo_exists():
            return
        canvas = self.subtitle_scrollbar
        canvas.delete("all")
        width = max(canvas.winfo_width(), 8)
        height = max(canvas.winfo_height(), 1)
        first = getattr(self, "subtitle_scroll_first", 0.0)
        last = getattr(self, "subtitle_scroll_last", 1.0)
        if last - first >= 0.999:
            return
        y1, y2, _thumb_h = self.get_subtitle_scrollbar_geometry()
        rounded_rect(canvas, width - 7, y1 + 2, width - 2, y2 - 2, 3, "#c9c7d8", None)

    def on_subtitle_scrollbar_click(self, event):
        y1, _y2, thumb_h = self.get_subtitle_scrollbar_geometry()
        self.subtitle_scroll_drag_offset = max(0, min(event.y - y1, thumb_h))
        self.move_subtitle_scrollbar_thumb(event.y - self.subtitle_scroll_drag_offset)
        return "break"

    def on_subtitle_scrollbar_drag(self, event):
        self.move_subtitle_scrollbar_thumb(event.y - self.subtitle_scroll_drag_offset)
        return "break"

    def move_subtitle_scrollbar_thumb(self, thumb_top):
        if not hasattr(self, "subtitle_list") or not self.subtitle_list.winfo_exists():
            return
        height = max(self.subtitle_scrollbar.winfo_height(), 1)
        first = max(0.0, min(getattr(self, "subtitle_scroll_first", 0.0), 1.0))
        last = max(first, min(getattr(self, "subtitle_scroll_last", 1.0), 1.0))
        visible = max(last - first, 0.02)
        thumb_h = max(int(height * visible), 34)
        thumb_h = min(thumb_h, height)
        travel = max(height - thumb_h, 1)
        fraction = max(0.0, min(thumb_top / travel, 1.0)) * max(1.0 - visible, 0.0)
        self.subtitle_list.yview_moveto(fraction)
