# -*- coding: utf-8 -*-
"""Dialogue check status, result, and scrollbar helpers."""

from __future__ import annotations

import math
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

from shuying_app.ui.components.widgets import RoundedPanel, RoundedTextButton, StepLineBadge, StyledDropdown, get_icon, rounded_gradient_rect, rounded_rect


class DialogueCheckUIResultMixin:
    def set_dialogue_status(self, text, color=None):
        self.dialogue_status_text = str(text or "")
        self.dialogue_status_color = color or self.colors["muted"]
        if hasattr(self, "dialogue_status_label") and self.dialogue_status_label.winfo_exists():
            self.dialogue_status_label.configure(text=self.dialogue_status_text, fg=self.dialogue_status_color)

    def set_dialogue_result(self, text):
        self.dialogue_last_result = text
        if not hasattr(self, "dialogue_result_box") or not self.dialogue_result_box.winfo_exists():
            return
        self.dialogue_result_box.configure(state=tk.NORMAL)
        self.dialogue_result_box.delete("1.0", tk.END)
        self.dialogue_result_box.insert("1.0", text)
        self.dialogue_result_box.configure(state=tk.DISABLED)
        self.after_idle(self.draw_dialogue_result_scrollbar)

    def restore_dialogue_task_ui_state(self):
        self.refresh_dialogue_file_labels()
        status_text = getattr(self, "dialogue_status_text", "") or "等待选择原视频和 TXT 字幕。"
        status_color = getattr(self, "dialogue_status_color", self.colors["muted"])
        if hasattr(self, "dialogue_status_label") and self.dialogue_status_label.winfo_exists():
            self.dialogue_status_label.configure(text=status_text, fg=status_color)
        self.set_dialogue_result(getattr(self, "dialogue_last_result", "") or "等待选择原视频和 TXT 字幕。")
        running = bool(getattr(self, "dialogue_check_running", False))
        if hasattr(self, "dialogue_run_button") and self.dialogue_run_button.winfo_exists():
            self.dialogue_run_button.configure(state=tk.DISABLED if running else tk.NORMAL, text="核对中..." if running else "开始核对")
        if hasattr(self, "dialogue_stop_button") and self.dialogue_stop_button.winfo_exists():
            self.dialogue_stop_button.configure(state=tk.NORMAL if running else tk.DISABLED)
        if hasattr(self, "dialogue_save_button") and self.dialogue_save_button.winfo_exists():
            can_save = bool(getattr(self, "dialogue_product_result", "")) and not running
            self.dialogue_save_button.configure(state=tk.NORMAL if can_save else tk.DISABLED)
        if hasattr(self, "dialogue_progress_stage_label") and self.dialogue_progress_stage_label.winfo_exists():
            self.dialogue_progress_stage_label.configure(text=getattr(self, "dialogue_progress_stage", "等待开始"))
        if hasattr(self, "dialogue_progress_percent_label") and self.dialogue_progress_percent_label.winfo_exists():
            ratio = max(0.0, min(float(getattr(self, "dialogue_progress_ratio", 0.0) or 0.0), 1.0))
            self.dialogue_progress_percent_label.configure(text=f"{int(ratio * 100):d}%")
        self.update_dialogue_eta_label()
        self.draw_dialogue_progress()
        if running or getattr(self, "dialogue_progress_indeterminate", False):
            self.schedule_dialogue_progress_animation()
        else:
            self.cancel_dialogue_progress_animation()

    def set_dialogue_task_step(self, step, title, detail=""):
        detail = str(detail or "").strip()
        text = f"正在处理：第 {step} 步\n{title}"
        if detail:
            text += f"\n{detail}"
        self.set_dialogue_result(text)

    def update_dialogue_result_scrollbar(self, first, last):
        self.dialogue_result_scroll_first = float(first)
        self.dialogue_result_scroll_last = float(last)
        self.draw_dialogue_result_scrollbar()

    def get_dialogue_result_scrollbar_geometry(self):
        if not hasattr(self, "dialogue_result_scrollbar") or not self.dialogue_result_scrollbar.winfo_exists():
            return 0, 0, 0
        height = max(self.dialogue_result_scrollbar.winfo_height(), 1)
        first = max(0.0, min(getattr(self, "dialogue_result_scroll_first", 0.0), 1.0))
        last = max(first, min(getattr(self, "dialogue_result_scroll_last", 1.0), 1.0))
        visible = max(last - first, 0.02)
        thumb_h = max(int(height * visible), 34)
        thumb_h = min(thumb_h, height)
        if thumb_h >= height:
            y1 = 0
        else:
            y1 = int(first / max(1.0 - visible, 0.001) * (height - thumb_h))
        y1 = max(0, min(y1, height - thumb_h))
        return y1, y1 + thumb_h, thumb_h

    def draw_dialogue_result_scrollbar(self):
        if not hasattr(self, "dialogue_result_scrollbar") or not self.dialogue_result_scrollbar.winfo_exists():
            return
        canvas = self.dialogue_result_scrollbar
        canvas.delete("all")
        if hasattr(self, "dialogue_result_box") and self.dialogue_result_box.winfo_exists():
            first, last = self.dialogue_result_box.yview()
            self.dialogue_result_scroll_first = first
            self.dialogue_result_scroll_last = last
        else:
            first = getattr(self, "dialogue_result_scroll_first", 0.0)
            last = getattr(self, "dialogue_result_scroll_last", 1.0)
        if last - first >= 0.999:
            return
        width = max(canvas.winfo_width(), 8)
        y1, y2, _thumb_h = self.get_dialogue_result_scrollbar_geometry()
        rounded_rect(canvas, width - 7, y1 + 2, width - 2, y2 - 2, 3, "#c9c7d8", None)

    def on_dialogue_result_scrollbar_click(self, event):
        y1, _y2, thumb_h = self.get_dialogue_result_scrollbar_geometry()
        self.dialogue_result_scroll_drag_offset = max(0, min(event.y - y1, thumb_h))
        self.move_dialogue_result_scrollbar_thumb(event.y - self.dialogue_result_scroll_drag_offset)
        return "break"

    def on_dialogue_result_scrollbar_drag(self, event):
        self.move_dialogue_result_scrollbar_thumb(event.y - getattr(self, "dialogue_result_scroll_drag_offset", 0))
        return "break"

    def move_dialogue_result_scrollbar_thumb(self, thumb_top):
        if not hasattr(self, "dialogue_result_box") or not self.dialogue_result_box.winfo_exists():
            return
        height = max(self.dialogue_result_scrollbar.winfo_height(), 1)
        first = max(0.0, min(getattr(self, "dialogue_result_scroll_first", 0.0), 1.0))
        last = max(first, min(getattr(self, "dialogue_result_scroll_last", 1.0), 1.0))
        visible = max(last - first, 0.02)
        thumb_h = max(int(height * visible), 34)
        thumb_h = min(thumb_h, height)
        travel = max(height - thumb_h, 1)
        fraction = max(0.0, min(thumb_top / travel, 1.0)) * max(1.0 - visible, 0.0)
        self.dialogue_result_box.yview_moveto(fraction)
        self.draw_dialogue_result_scrollbar()
