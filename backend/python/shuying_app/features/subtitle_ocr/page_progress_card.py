# -*- coding: utf-8 -*-
"""Subtitle OCR batch progress card drawing and labels."""

from __future__ import annotations

import math

from shuying_app.ui.components.widgets import rounded_rect


class SubtitlePageProgressCardMixin:
    def restore_subtitle_task_ui_state(self):
        running = self.is_subtitle_task_running()
        stored_status_text = getattr(self, "subtitle_run_status_text", "")
        status_text = stored_status_text or self.get_subocr_ready_text()
        status_color = getattr(self, "subtitle_run_status_color", "#8d8aa3")
        if getattr(self, "subtitle_auto_correction_running", False) and not stored_status_text:
            status_text = "大模型正在听原声定稿"
        elif getattr(self, "subtitle_dialogue_export_running", False) and not stored_status_text:
            status_text = "AI 正在标记对白行，解说行保持不变..."
        if hasattr(self, "subtitle_run_status") and self.subtitle_run_status.winfo_exists():
            self.subtitle_run_status.configure(text=status_text, fg=status_color)
        self.update_subtitle_progress_percent_label()
        self.draw_subtitle_timeline()
        if hasattr(self, "batch_stop_row") and self.batch_stop_row.winfo_exists():
            if running:
                self.batch_stop_row.grid()
            else:
                self.batch_stop_row.grid_remove()
        if hasattr(self, "batch_export_row") and self.batch_export_row.winfo_exists():
            if running:
                self.batch_export_row.grid_remove()
            elif self.has_subtitle_export_result():
                self.batch_export_row.grid()
            else:
                self.batch_export_row.grid_remove()
        if getattr(self, "subtitle_auto_correction_running", False):
            self.update_batch_progress_card(running=True, status_text="原声定稿中")
        elif getattr(self, "subtitle_dialogue_export_running", False):
            self.update_batch_progress_card(running=True, status_text="标记中")
        else:
            self.update_batch_progress_card(running=running)
        self.draw_batch_progress_bar()
        if running:
            self.schedule_subtitle_progress_animation()
        else:
            self.cancel_subtitle_progress_animation()
        self.refresh_subtitle_list()
        self.set_subtitle_dialogue_export_button_state(getattr(self, "subtitle_dialogue_export_running", False))
        self.refresh_subtitle_next_visibility()

    def draw_batch_progress_bar(self):
        if not hasattr(self, "batch_progress_bar") or not self.batch_progress_bar.winfo_exists():
            return
        canvas = self.batch_progress_bar
        canvas.delete("all")
        width = max(canvas.winfo_width(), 20)
        height = max(canvas.winfo_height(), 8)
        x1, y1 = 0, max((height - 5) // 2, 1)
        x2, y2 = width, y1 + 5
        radius = max(int((y2 - y1) / 2), 3)
        ratio = max(0.0, min(getattr(self, "subtitle_progress_ratio", 0.0), 1.0))
        rounded_rect(canvas, x1, y1, x2, y2, radius, "#2f2d3d", None)
        fill_width = max(int((x2 - x1) * ratio), 0)
        if fill_width > 1:
            rounded_rect(canvas, x1, y1, x1 + fill_width, y2, radius, "#746cff", None)

    def show_batch_progress_card(self, running=True):
        if not hasattr(self, "subtitle_batch_progress_card") or not self.subtitle_batch_progress_card.winfo_exists():
            return
        effective_running = bool(running) or self.is_subtitle_worker_running()
        self.subtitle_progress_running = effective_running
        if effective_running:
            base = max(getattr(self, "subtitle_progress_ratio", 0.0), getattr(self, "subtitle_progress_target_ratio", 0.0))
            self.subtitle_progress_target_ratio = base
            self.subtitle_progress_cap_ratio = base
            self.schedule_subtitle_progress_animation()
        else:
            self.cancel_subtitle_progress_animation()
        if hasattr(self, "batch_stop_row") and self.batch_stop_row.winfo_exists():
            if effective_running:
                self.batch_stop_row.grid()
            else:
                self.batch_stop_row.grid_remove()
        if hasattr(self, "batch_export_row") and self.batch_export_row.winfo_exists():
            if effective_running:
                self.batch_export_row.grid_remove()
            elif self.has_subtitle_export_result():
                self.batch_export_row.grid()
            else:
                self.batch_export_row.grid_remove()
        self.update_batch_progress_card(running=effective_running)
        self.refresh_subtitle_next_visibility()

    def update_batch_progress_card(self, running=None, status_text=None):
        if not hasattr(self, "subtitle_batch_progress_card") or not self.subtitle_batch_progress_card.winfo_exists():
            return
        if hasattr(self, "batch_progress_title"):
            self.batch_progress_title.configure(text="字幕提取")
        if hasattr(self, "batch_progress_status"):
            if status_text is None:
                is_running = bool(running) or self.is_subtitle_task_running()
                if is_running:
                    status_text = getattr(self, "subtitle_batch_status_text", "提取中")
                    color = getattr(self, "subtitle_batch_status_color", "#746cff")
                elif running is False and not self.is_subtitle_task_running() and self.has_subtitle_export_result():
                    status_text = "已完成"
                    color = "#18c98c"
                else:
                    status_text = "等待提取"
                    color = "#746cff"
            else:
                color = self.get_subtitle_batch_status_color(status_text, "#746cff")
            self.subtitle_batch_status_text = status_text
            self.subtitle_batch_status_color = color
            status_font = ("Microsoft YaHei UI", 9 if len(str(status_text or "")) >= 10 else 10, "bold")
            self.batch_progress_status.configure(text=status_text, fg=color, font=status_font)
        self.draw_batch_progress_bar()

    def get_subtitle_batch_status_color(self, status_text, default="#746cff"):
        text = str(status_text or "")
        if any(word in text for word in ("终止", "停止", "失败", "中断")):
            return "#f13c3c"
        if any(word in text for word in ("已完成", "已标注")):
            return "#18c98c"
        if any(word in text for word in ("识别", "条", "标注", "标记", "校正", "定稿")):
            return "#ffd863"
        return default

    def update_subtitle_progress_percent_label(self):
        if hasattr(self, "subtitle_progress_text") and self.subtitle_progress_text.winfo_exists():
            display_text = str(getattr(self, "subtitle_progress_display_text", "") or "").strip()
            if display_text and self.is_subtitle_task_running():
                self.subtitle_progress_text.configure(text=display_text)
                return
            ratio = max(0.0, min(float(getattr(self, "subtitle_progress_ratio", 0.0) or 0.0), 1.0))
            if self.is_subtitle_task_running() and ratio < 1.0:
                percent = min(99, int(math.floor(ratio * 100)))
            else:
                percent = int(round(ratio * 100))
            self.subtitle_progress_text.configure(text=f"{percent:d}%")
