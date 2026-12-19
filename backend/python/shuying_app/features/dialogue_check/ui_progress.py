# -*- coding: utf-8 -*-
"""Dialogue check progress and elapsed-time helpers."""

from __future__ import annotations

import math
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

from shuying_app.ui.components.widgets import RoundedPanel, RoundedTextButton, StepLineBadge, StyledDropdown, get_icon, rounded_gradient_rect, rounded_rect


class DialogueCheckUIProgressMixin:
    def format_dialogue_duration(self, seconds):
        seconds = max(0, int(math.ceil(float(seconds or 0))))
        if seconds < 60:
            return f"{seconds}秒"
        minutes, seconds = divmod(seconds, 60)
        if minutes < 60:
            return f"{minutes}分{seconds:02d}秒"
        hours, minutes = divmod(minutes, 60)
        return f"{hours}小时{minutes:02d}分"

    def get_dialogue_eta_text(self):
        ratio = max(0.0, min(float(self.dialogue_progress_ratio or 0.0), 1.0))
        elapsed = 0.0
        if self.dialogue_progress_started_at:
            elapsed = max(time.monotonic() - self.dialogue_progress_started_at, 0.0)
        elapsed_text = self.format_dialogue_duration(elapsed)
        if ratio >= 0.999:
            self.dialogue_progress_eta_seconds = elapsed
            return f"已完成 · 用时 {elapsed_text}"
        if not (self.dialogue_progress_running or self.dialogue_progress_indeterminate):
            self.dialogue_progress_eta_seconds = None
            if "终止" in self.dialogue_progress_stage or "停止" in self.dialogue_progress_stage:
                return f"已停止 · 已用 {elapsed_text}"
            if self.dialogue_progress_stage == "等待开始":
                return "实时已用 0秒"
            return f"已用 {elapsed_text}"
        if not self.dialogue_progress_started_at:
            return "实时已用 0秒"
        self.dialogue_progress_eta_seconds = elapsed
        return f"实时已用 {elapsed_text}"

    def update_dialogue_eta_label(self):
        self.dialogue_progress_eta_text = self.get_dialogue_eta_text()
        if hasattr(self, "dialogue_progress_eta_label") and self.dialogue_progress_eta_label.winfo_exists():
            color = "#66f2a6" if self.dialogue_progress_eta_text.startswith("已完成") else "#f1bc24" if self.dialogue_progress_running or self.dialogue_progress_indeterminate else "#8fa4bf"
            self.dialogue_progress_eta_label.configure(text=self.dialogue_progress_eta_text, fg=color)

    def set_dialogue_progress(self, ratio, stage=None, indeterminate=False, running=True):
        target_ratio = max(0.0, min(float(ratio or 0.0), 1.0))
        now = time.monotonic()
        if stage is not None:
            if stage != self.dialogue_progress_stage:
                self.dialogue_progress_stage_started_at = now
            self.dialogue_progress_stage = stage
        elif self.dialogue_progress_stage_started_at is None:
            self.dialogue_progress_stage_started_at = now
        self.dialogue_progress_indeterminate = bool(indeterminate)
        self.dialogue_progress_running = bool(running)
        if self.dialogue_progress_running and not self.dialogue_progress_started_at:
            self.dialogue_progress_started_at = now
            self.dialogue_progress_eta_seconds = None
        if self.dialogue_progress_running or self.dialogue_progress_indeterminate:
            self.dialogue_progress_target_ratio = max(target_ratio, self.dialogue_progress_target_ratio)
        else:
            self.dialogue_progress_target_ratio = target_ratio
            self.dialogue_progress_ratio = target_ratio
            self.dialogue_progress_last_tick_at = None
            self.dialogue_progress_eta_seconds = 0 if target_ratio >= 0.999 else None
        if hasattr(self, "dialogue_progress_stage_label") and self.dialogue_progress_stage_label.winfo_exists():
            self.dialogue_progress_stage_label.configure(text=self.dialogue_progress_stage)
        if hasattr(self, "dialogue_progress_percent_label") and self.dialogue_progress_percent_label.winfo_exists():
            self.dialogue_progress_percent_label.configure(text=f"{int(self.dialogue_progress_ratio * 100):d}%")
        self.update_dialogue_eta_label()
        self.draw_dialogue_progress()
        if self.dialogue_progress_running or self.dialogue_progress_indeterminate:
            self.schedule_dialogue_progress_animation()
        else:
            self.cancel_dialogue_progress_animation()

    def get_dialogue_indeterminate_cap(self):
        stage = str(self.dialogue_progress_stage or "")
        if "音频" in stage:
            return 0.72
        if "AI" in stage:
            return 0.96
        if "OCR" in stage or "读取字幕" in stage:
            return 0.62
        return 0.94

    def schedule_dialogue_progress_animation(self):
        if self.dialogue_progress_job:
            return
        self.dialogue_progress_job = self.after(70, self.animate_dialogue_progress)

    def cancel_dialogue_progress_animation(self):
        if self.dialogue_progress_job:
            try:
                self.after_cancel(self.dialogue_progress_job)
            except tk.TclError:
                pass
            self.dialogue_progress_job = None

    def animate_dialogue_progress(self):
        self.dialogue_progress_job = None
        if not (self.dialogue_progress_running or self.dialogue_progress_indeterminate):
            self.draw_dialogue_progress()
            return
        now = time.monotonic()
        last_tick = self.dialogue_progress_last_tick_at or now
        delta_seconds = max(0.04, min(now - last_tick, 0.25))
        self.dialogue_progress_last_tick_at = now
        self.dialogue_progress_pulse = (self.dialogue_progress_pulse + 1) % 120
        if self.dialogue_progress_indeterminate:
            cap = self.get_dialogue_indeterminate_cap()
            drift_per_second = 0.0035 if cap >= 0.9 else 0.0045
            if self.dialogue_progress_target_ratio < cap:
                self.dialogue_progress_target_ratio = min(cap, self.dialogue_progress_target_ratio + drift_per_second * delta_seconds)
        target_ratio = max(self.dialogue_progress_ratio, min(self.dialogue_progress_target_ratio, 0.995))
        gap = target_ratio - self.dialogue_progress_ratio
        if gap > 0.0001:
            eased_step = gap * min(0.32, max(delta_seconds * 3.2, 0.08))
            max_step = 0.10 * delta_seconds
            min_step = 0.002 * delta_seconds
            step = min(max(eased_step, min_step), max_step, gap)
            self.dialogue_progress_ratio = min(target_ratio, self.dialogue_progress_ratio + step)
        if hasattr(self, "dialogue_progress_percent_label") and self.dialogue_progress_percent_label.winfo_exists():
            self.dialogue_progress_percent_label.configure(text=f"{int(self.dialogue_progress_ratio * 100):d}%")
        self.update_dialogue_eta_label()
        self.draw_dialogue_progress()
        self.schedule_dialogue_progress_animation()

    def draw_dialogue_progress(self):
        if not hasattr(self, "dialogue_progress_bar") or not self.dialogue_progress_bar.winfo_exists():
            return
        canvas = self.dialogue_progress_bar
        canvas.delete("all")
        width = max(canvas.winfo_width(), 80)
        height = max(canvas.winfo_height(), 14)
        x1, y1 = 2, 4
        x2, y2 = width - 2, height - 4
        radius = max(int((y2 - y1) / 2), 4)
        rounded_rect(canvas, x1, y1, x2, y2, radius, "#111b2b", "#23344e", 1)
        ratio = max(0.0, min(self.dialogue_progress_ratio, 1.0))
        fill_width = max(int((x2 - x1) * ratio), 0)
        if fill_width > 2:
            fx2 = x1 + fill_width
            rounded_gradient_rect(canvas, x1, y1, fx2, y2, radius, "#1bd18b", "#23d7f3", None, 1)
            shine_x = x1 + ((self.dialogue_progress_pulse * 9) % max(int(x2 - x1 + 80), 1)) - 80
            if self.dialogue_progress_running or self.dialogue_progress_indeterminate:
                canvas.create_line(shine_x, y1 + 1, shine_x + 34, y2 - 1, fill="#e9ffff", width=2)
                canvas.create_line(shine_x + 16, y1 + 1, shine_x + 50, y2 - 1, fill="#9afcff", width=1)
        if ratio >= 1:
            rounded_rect(canvas, x2 - 18, y1 - 2, x2 + 1, y2 + 2, radius + 2, "#17b86a", None)
            canvas.create_text(x2 - 8, (y1 + y2) / 2, text="✓", fill="#04101a", font=("Microsoft YaHei UI", 9, "bold"))
