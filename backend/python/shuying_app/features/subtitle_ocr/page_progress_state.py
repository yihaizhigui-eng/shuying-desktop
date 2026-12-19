# -*- coding: utf-8 -*-
"""Subtitle OCR task state and preview progress helpers."""

from __future__ import annotations

import time


class SubtitlePageProgressStateMixin:
    def update_subtitle_progress_from_lines(self, running=True):
        count = self.get_subtitle_line_progress_count()
        self.subtitle_line_progress_count = count
        if count <= 0:
            ratio = 0.0
        else:
            estimate = self.estimate_subtitle_total_lines(count)
            self.subtitle_line_progress_estimated_total = estimate
            ratio = count / max(estimate, 1)
        if running:
            ratio = min(ratio, 0.80)
        if running:
            ratio = max(getattr(self, "subtitle_progress_ratio", 0.0), ratio)
        else:
            ratio = max(0.0, min(ratio, 1.0))
        if running:
            self.subtitle_batch_status_text = f"已识别 {count} 条"
            self.subtitle_batch_status_color = "#ffd863"
        self.subtitle_progress_ratio = max(0.0, min(ratio, 1.0))
        self.subtitle_progress_target_ratio = self.subtitle_progress_ratio
        self.subtitle_progress_cap_ratio = self.subtitle_progress_ratio
        self.subtitle_progress_running = bool(running)
        self.update_subtitle_progress_percent_label()
        self.draw_subtitle_timeline()
        self.update_batch_progress_card(running=running)
        self.draw_batch_progress_bar()

    def set_subtitle_stage_progress(self, text, ratio, status_text=None, color="#ffd863", display_text=None):
        if getattr(self, "subtitle_cancel_requested", False):
            return
        ratio = max(0.0, min(float(ratio or 0.0), 0.99))
        self.subtitle_progress_running = True
        self.subtitle_progress_target_ratio = max(getattr(self, "subtitle_progress_target_ratio", 0.0), ratio)
        self.subtitle_progress_cap_ratio = max(getattr(self, "subtitle_progress_cap_ratio", 0.0), self.subtitle_progress_target_ratio)
        self.subtitle_progress_ratio = max(getattr(self, "subtitle_progress_ratio", 0.0), min(ratio, self.subtitle_progress_target_ratio))
        self.subtitle_progress_display_text = str(display_text or "").strip()
        self.subtitle_batch_status_text = status_text or text
        self.subtitle_batch_status_color = color
        self.set_subtitle_ocr_status(text)
        self.update_subtitle_progress_percent_label()
        self.draw_subtitle_timeline()
        self.update_batch_progress_card(running=True, status_text=status_text)
        self.draw_batch_progress_bar()
        self.schedule_subtitle_progress_animation()

    def has_subtitle_export_result(self):
        if str(getattr(self, "pending_subtitle_text", "") or "").strip():
            return True
        return any(item.get("texts") for item in getattr(self, "subtitle_segments", []) or [] if isinstance(item, dict))

    def is_subtitle_task_running(self, include_progress=True):
        process_running = bool(
            getattr(self, "subtitle_ocr_process", None)
            and self.subtitle_ocr_process.poll() is None
        )
        aux_running = bool(
            getattr(self, "subtitle_aux_process", None)
            and self.subtitle_aux_process.poll() is None
        )
        return bool(
            process_running
            or aux_running
            or getattr(self, "subtitle_auto_correction_running", False)
            or getattr(self, "subtitle_dialogue_export_running", False)
            or getattr(self, "current_ocr_auto_dialogue", False)
            or getattr(self, "current_ocr_dialogue_marking_requested", False)
            or (include_progress and getattr(self, "subtitle_progress_running", False))
        )

    def is_subtitle_worker_running(self):
        return self.is_subtitle_task_running(include_progress=False)

    def set_subtitle_ocr_status(self, text, percent=None, failed=False):
        status_text = str(text or "").strip() or "处理中"
        status_color = self.colors["red"] if failed else "#8d8aa3"
        self.append_backend_status_log("subtitle_status", f"视频提取：{status_text}", "ERROR" if failed else "INFO")
        self.subtitle_run_status_text = status_text
        self.subtitle_run_status_color = status_color
        if hasattr(self, "subtitle_run_status") and self.subtitle_run_status.winfo_exists():
            self.subtitle_run_status.configure(text=status_text, fg=status_color)
        self.subtitle_progress_last_status = status_text
        if failed:
            self.subtitle_progress_running = False
        if percent is not None:
            try:
                percent = float(percent)
            except (TypeError, ValueError):
                percent = 0.0
            percent = max(0.0, min(percent, 1.0))
            card_visible = (
                hasattr(self, "subtitle_batch_progress_card")
                and self.subtitle_batch_progress_card.winfo_exists()
                and self.subtitle_batch_progress_card.winfo_ismapped()
            )
            task_running = self.is_subtitle_task_running(include_progress=False)
            if not failed and task_running and percent >= 1.0:
                percent = 0.99
            running = not failed and percent < 1.0 and (task_running or card_visible)
            if not running and percent >= 1.0:
                self.subtitle_progress_display_text = ""
            self.subtitle_progress_running = running
            self.subtitle_progress_target_ratio = max(percent, getattr(self, "subtitle_progress_target_ratio", 0.0)) if running else percent
            self.subtitle_progress_cap_ratio = self.subtitle_progress_target_ratio if running else percent
            self.subtitle_progress_ratio = max(self.subtitle_progress_ratio, percent) if running else percent
            self.update_subtitle_progress_percent_label()
            self.draw_subtitle_timeline()
            self.update_batch_progress_card(running=running)
            if running:
                self.schedule_subtitle_progress_animation()
            else:
                self.cancel_subtitle_progress_animation()
            self.refresh_subtitle_next_visibility()
        elif not failed and getattr(self, "subtitle_progress_running", False):
            self.update_batch_progress_card(running=True)
        if failed:
            self.cancel_subtitle_progress_animation()
            self.refresh_subtitle_next_visibility()

    def sync_subocr_preview_from_progress(self, payload):
        if not hasattr(self, "subtitle_drop_area") or not self.subtitle_drop_area.winfo_exists():
            return
        if not self.video_path.get().strip():
            return
        try:
            current_us = int(payload.get("current_us") or 0)
        except (TypeError, ValueError):
            current_us = 0
        if current_us <= 0:
            return
        seconds = max(current_us / 1000000.0, 0.0)
        duration = max(float(getattr(self, "video_duration_seconds", 0.0) or 0.0), 0.0)
        if duration > 0:
            seconds = min(seconds, duration)
        now = time.monotonic()
        last_at = float(getattr(self, "subtitle_ocr_preview_last_at", 0.0) or 0.0)
        last_seconds = float(getattr(self, "subtitle_ocr_preview_last_seconds", -1.0) or -1.0)
        ocr_running = bool(getattr(self, "subtitle_ocr_process", None) and self.subtitle_ocr_process.poll() is None)
        min_interval = 4.0 if ocr_running else 0.75
        min_second_delta = 6.0 if ocr_running else 0.6
        if now - last_at < min_interval or abs(seconds - last_seconds) < min_second_delta:
            self.video_current_seconds = seconds
            self.refresh_video_time_labels()
            self.draw_subtitle_timeline()
            return
        self.subtitle_ocr_preview_last_at = now
        self.subtitle_ocr_preview_last_seconds = seconds
        self.set_video_seek_position(seconds, request_frame=True, immediate_frame=False)
