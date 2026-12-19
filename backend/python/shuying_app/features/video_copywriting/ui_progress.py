# -*- coding: utf-8 -*-
"""Video copywriting progress card and animation helpers."""

from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from shuying_app.ui.components.drawing import rounded_gradient_rect, rounded_rect
from shuying_app.ui.components.widgets import RoundedTextButton, StyledDropdown
from shuying_app.workers.asr_chunking import map_video_recognition_progress_ratio

_deps = {}
VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = 20
VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER = ""
VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS = ()
VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = ""



def configure_video_copywriting_ui_progress_dependencies(**deps):
    global VIDEO_COPYWRITING_CHAT_MEMORY_TURNS, VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER, VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS, VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER
    _deps.update(deps)
    VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = deps.get("VIDEO_COPYWRITING_CHAT_MEMORY_TURNS", VIDEO_COPYWRITING_CHAT_MEMORY_TURNS)
    VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER = deps.get("VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER", VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER)
    VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS = deps.get("VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS", VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS)
    VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = deps.get("VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER", VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting UI dependency not configured: {name}")
    return value


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_icon(*args, **kwargs):
    return _dep("get_icon")(*args, **kwargs)


def iter_ffmpeg_video_input_commands(*args, **kwargs):
    return _dep("iter_ffmpeg_video_input_commands")(*args, **kwargs)


class VideoCopywritingUIProgressMixin:
    def format_video_copywriting_elapsed_time(self, elapsed):
        try:
            elapsed = max(0, int(elapsed or 0))
        except (TypeError, ValueError):
            elapsed = 0
        hours, remainder = divmod(elapsed, 3600)
        minutes, seconds = divmod(remainder, 60)
        if hours:
            return f"{hours:d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"

    def update_video_copywriting_elapsed_label(self):
        if not hasattr(self, "video_copywriting_progress_elapsed_label") or not self.video_copywriting_progress_elapsed_label.winfo_exists():
            return
        started_at = getattr(self, "video_copywriting_progress_started_at", None)
        finished_elapsed = getattr(self, "video_copywriting_progress_finished_elapsed", None)
        if finished_elapsed is not None:
            elapsed = finished_elapsed
        elif started_at:
            elapsed = time.monotonic() - started_at
        else:
            self.video_copywriting_progress_elapsed_label.configure(text="处理时间 --:--", fg="#6f8096")
            return
        color = "#8fa4bf" if getattr(self, "video_copywriting_progress_running", False) else "#6f8096"
        self.video_copywriting_progress_elapsed_label.configure(
            text=f"处理时间 {self.format_video_copywriting_elapsed_time(elapsed)}",
            fg=color,
        )

    def set_video_copywriting_status(self, text, color=None):
        text = self.clean_video_copywriting_user_progress_text(text)
        self.append_backend_status_log("video_copywriting_status", f"视频识别文案：{text}")
        if hasattr(self, "video_copywriting_status_label") and self.video_copywriting_status_label.winfo_exists():
            self.video_copywriting_status_label.configure(text=text, fg=color or "#8fa4bf")

    def clean_video_copywriting_user_progress_text(self, text):
        text = str(text or "").strip()
        replacements = {
            "正在启动述影识别链路": "正在准备识别素材",
            "述影识别链路": "识别素材准备",
            "对白文字校对由 ASR 接管": "正在校对对白文字",
            "视频/音频证据准备完成": "画面和对白整理完成",
        }
        return replacements.get(text, text)

    def clean_video_copywriting_user_progress_hint(self, stage_text, hint):
        hint = str(hint or "").strip()
        if not hint:
            return ""
        stage_text = str(stage_text or "").strip()
        if stage_text in {"正在准备识别素材", "识别素材准备"}:
            return "正在读取视频信息，并准备画面、对白和时间线"
        if stage_text == "正在听取音频对白":
            return "正在识别音频对白，稍后会和画面信息对齐"
        if stage_text == "正在校对对白文字":
            return "正在整理对白线索，并和画面信息对齐"
        if stage_text == "画面和对白整理完成":
            return "已完成基础素材整理，准备进入剧情分析"
        if "剧情桶" in stage_text:
            return "正在按剧情段落整理视频片段"
        if "视频桶" in stage_text:
            return "正在整理可用于剧情分析的视频片段"
        if "断点续跑" in stage_text or "复用" in stage_text:
            return "已恢复上次识别进度，继续处理未完成片段"
        if "AI" in stage_text or "模型" in stage_text:
            return "正在分段分析剧情，未完成会保留进度"
        technical_markers = ("modelApi", "ASR", "OCR", "videoBucket", "scene-cut", "txt", "缓存", "bucket", "Whisper", "whisper")
        if any(marker in hint for marker in technical_markers):
            return "正在整理识别素材，详细步骤可在后台日志查看"
        return hint

    def set_video_copywriting_progress(self, ratio, text=None, hint=None, color=None, cap=None, running=None, immediate=False):
        try:
            ratio = float(ratio)
        except (TypeError, ValueError):
            ratio = 0.0
        ratio = max(0.0, min(ratio, 1.0))
        now = time.monotonic()
        current_ratio = max(0.0, min(float(getattr(self, "video_copywriting_progress_ratio", 0.0) or 0.0), 1.0))
        current_target = max(0.0, min(float(getattr(self, "video_copywriting_progress_target_ratio", current_ratio) or 0.0), 1.0))
        current_cap = max(0.0, min(float(getattr(self, "video_copywriting_progress_cap_ratio", current_target) or 0.0), 0.995))
        incoming_text = self.clean_video_copywriting_user_progress_text(text) if text is not None else ""
        finish_success = incoming_text == "识别完成" or (ratio >= 1.0 and incoming_text != "识别失败")
        reset_state = incoming_text in {"等待开始", "等待选择视频"}
        failure_state = incoming_text == "识别失败"
        stage_changed = text is not None and incoming_text != getattr(self, "video_copywriting_progress_text", "")
        incoming_running = self.video_copywriting_progress_running
        if finish_success and current_ratio < 0.999:
            incoming_running = True
        elif running is not None:
            incoming_running = bool(running)
        elif 0.0 < ratio < 1.0 and not getattr(self, "video_copywriting_progress_done", False):
            incoming_running = True
        started_at = getattr(self, "video_copywriting_progress_started_at", None)
        if reset_state:
            self.video_copywriting_progress_started_at = None
            self.video_copywriting_progress_finished_elapsed = None
            self.video_copywriting_progress_pending_final = False
            self.video_copywriting_progress_pending_final_text = ""
            self.video_copywriting_progress_pending_final_hint = ""
            self.video_copywriting_progress_pending_final_color = ""
            self.video_copywriting_progress_running = False
            started_at = None
            incoming_running = False
        if incoming_running and not started_at:
            self.video_copywriting_progress_started_at = now
            self.video_copywriting_progress_finished_elapsed = None
        elif not incoming_running and started_at and getattr(self, "video_copywriting_progress_finished_elapsed", None) is None:
            self.video_copywriting_progress_finished_elapsed = max(0.0, now - started_at)
        final_state = finish_success or failure_state or reset_state
        allow_display_update = (
            text is not None
            and (
                final_state
                or not incoming_running
                or ratio + 0.004 >= current_target
                or ratio + 0.004 >= current_ratio
                or not getattr(self, "video_copywriting_progress_text", "")
            )
        )
        if allow_display_update and (stage_changed or self.video_copywriting_progress_stage_started_at is None):
            self.video_copywriting_progress_stage_started_at = now
            self.video_copywriting_progress_stage_start_ratio = max(current_ratio, ratio)
        if failure_state:
            ratio = max(current_ratio, ratio)
        if finish_success and current_ratio < 0.999:
            self.video_copywriting_progress_pending_final = True
            self.video_copywriting_progress_pending_final_text = incoming_text or "识别完成"
            self.video_copywriting_progress_pending_final_hint = str(hint or "")
            self.video_copywriting_progress_pending_final_color = color or "#66f2a6"
            incoming_text = "正在完成最后整理"
            hint = "正在整理识别结果，请稍候"
            color = "#ffd863"
        elif finish_success:
            self.video_copywriting_progress_pending_final = False
            self.video_copywriting_progress_pending_final_text = ""
            self.video_copywriting_progress_pending_final_hint = ""
            self.video_copywriting_progress_pending_final_color = ""
        self.video_copywriting_progress_running = incoming_running
        if self.video_copywriting_progress_running:
            self.video_copywriting_progress_target_ratio = max(ratio, current_target, current_ratio)
        else:
            self.video_copywriting_progress_target_ratio = ratio
        if cap is None:
            cap = ratio
        try:
            cap_limit = 1.0 if finish_success else 0.995
            cap_value = max(ratio, min(float(cap or ratio), cap_limit))
        except (TypeError, ValueError):
            cap_value = ratio
        if self.video_copywriting_progress_running:
            self.video_copywriting_progress_cap_ratio = max(current_cap, cap_value, ratio)
            if immediate:
                self.video_copywriting_progress_ratio = min(
                    max(current_ratio, ratio),
                    self.video_copywriting_progress_target_ratio,
                    self.video_copywriting_progress_cap_ratio,
                )
            else:
                self.video_copywriting_progress_ratio = current_ratio
        else:
            self.video_copywriting_progress_cap_ratio = cap_value
            self.video_copywriting_progress_ratio = ratio
        if allow_display_update:
            self.video_copywriting_progress_text = incoming_text or "处理中"
            self.append_backend_status_log("video_copywriting_progress", f"视频识别进度：{self.video_copywriting_progress_text}")
        if hint is not None and (allow_display_update or not getattr(self, "video_copywriting_progress_hint", "")):
            self.video_copywriting_progress_hint = self.clean_video_copywriting_user_progress_hint(
                self.video_copywriting_progress_text,
                hint,
            )
        last_ui_at = float(getattr(self, "video_copywriting_progress_last_ui_update_at", 0.0) or 0.0)
        current_display_ratio = float(getattr(self, "video_copywriting_progress_last_ui_ratio", -1.0) or -1.0)
        throttle_ui = (
            self.video_copywriting_progress_running
            and not final_state
            and not stage_changed
            and now - last_ui_at < 0.22
            and abs(self.video_copywriting_progress_ratio - current_display_ratio) < 0.01
        )
        if throttle_ui:
            if self.video_copywriting_progress_running:
                self.schedule_video_copywriting_progress_animation()
            return
        self.video_copywriting_progress_last_ui_update_at = now
        self.video_copywriting_progress_last_ui_ratio = self.video_copywriting_progress_ratio
        if hasattr(self, "video_copywriting_progress_stage_label") and self.video_copywriting_progress_stage_label.winfo_exists():
            self.video_copywriting_progress_stage_label.configure(
                text=self.video_copywriting_progress_text,
                fg=(color if allow_display_update else None) or "#c6d2e2",
            )
        if hasattr(self, "video_copywriting_progress_percent_label") and self.video_copywriting_progress_percent_label.winfo_exists():
            percent = int(round(map_video_recognition_progress_ratio(self.video_copywriting_progress_ratio) * 100))
            percent_color = "#66f2a6" if percent >= 100 else "#ffd863" if percent > 0 else "#6f8096"
            self.video_copywriting_progress_percent_label.configure(text=f"{percent}%", fg=percent_color)
        self.update_video_copywriting_elapsed_label()
        self.update_video_copywriting_progress_hint()
        self.draw_video_copywriting_progress()
        if self.video_copywriting_progress_running:
            self.schedule_video_copywriting_progress_animation()
        else:
            self.cancel_video_copywriting_progress_animation()

    def update_video_copywriting_progress_hint(self):
        if not hasattr(self, "video_copywriting_progress_hint_label") or not self.video_copywriting_progress_hint_label.winfo_exists():
            return
        hint = getattr(self, "video_copywriting_progress_hint", "")
        self.video_copywriting_progress_hint_label.configure(text=hint)

    def schedule_video_copywriting_progress_animation(self):
        if getattr(self, "video_copywriting_progress_job", None):
            return
        self.video_copywriting_progress_job = self.after(180, self.animate_video_copywriting_progress)

    def cancel_video_copywriting_progress_animation(self):
        job = getattr(self, "video_copywriting_progress_job", None)
        if job:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        self.video_copywriting_progress_job = None

    def animate_video_copywriting_progress(self):
        self.video_copywriting_progress_job = None
        if not getattr(self, "video_copywriting_progress_running", False):
            self.draw_video_copywriting_progress()
            return
        now = time.monotonic()
        self.video_copywriting_progress_pulse = (getattr(self, "video_copywriting_progress_pulse", 0) + 1) % 120
        current = max(0.0, min(getattr(self, "video_copywriting_progress_ratio", 0.0), 1.0))
        target = max(current, min(getattr(self, "video_copywriting_progress_target_ratio", current), getattr(self, "video_copywriting_progress_cap_ratio", current)))
        last_at = float(getattr(self, "video_copywriting_progress_last_animation_at", 0.0) or 0.0)
        elapsed = max(0.08, min(now - last_at, 0.45)) if last_at > 0 else 0.18
        self.video_copywriting_progress_last_animation_at = now
        if current < target:
            max_rate = 0.12 if getattr(self, "video_copywriting_progress_pending_final", False) else 0.018
            step_cap = max(0.001, max_rate * elapsed)
            current = min(target, current + min(max((target - current) * 0.12, 0.0008), step_cap))
        self.video_copywriting_progress_ratio = current
        if current >= 0.999 and getattr(self, "video_copywriting_progress_pending_final", False):
            self.video_copywriting_progress_ratio = 1.0
            current = 1.0
            self.video_copywriting_progress_running = False
            self.video_copywriting_progress_pending_final = False
            self.video_copywriting_progress_text = getattr(self, "video_copywriting_progress_pending_final_text", "") or "识别完成"
            self.video_copywriting_progress_hint = getattr(self, "video_copywriting_progress_pending_final_hint", "") or "可以在右侧对话写文案"
            self.video_copywriting_progress_finished_elapsed = (
                max(0.0, now - self.video_copywriting_progress_started_at)
                if getattr(self, "video_copywriting_progress_started_at", None)
                else getattr(self, "video_copywriting_progress_finished_elapsed", None)
            )
            if hasattr(self, "video_copywriting_progress_stage_label") and self.video_copywriting_progress_stage_label.winfo_exists():
                self.video_copywriting_progress_stage_label.configure(
                    text=self.video_copywriting_progress_text,
                    fg=getattr(self, "video_copywriting_progress_pending_final_color", "") or "#66f2a6",
                )
            if hasattr(self, "render_video_copywriting_messages"):
                self.render_video_copywriting_messages()
            try:
                self.refresh_video_copywriting_video_state()
            except tk.TclError:
                pass
            if getattr(self, "video_copywriting_progress_pending_success_dialog", False):
                self.video_copywriting_progress_pending_success_dialog = False
                try:
                    messagebox.showinfo("识别成功", "视频识别已完成，可以开始在右侧对话写文案。")
                except tk.TclError:
                    pass
        if hasattr(self, "video_copywriting_progress_percent_label") and self.video_copywriting_progress_percent_label.winfo_exists():
            percent = int(round(map_video_recognition_progress_ratio(current) * 100))
            self.video_copywriting_progress_percent_label.configure(
                text=f"{percent:d}%",
                fg="#66f2a6" if percent >= 100 else "#ffd863",
            )
        self.update_video_copywriting_elapsed_label()
        self.update_video_copywriting_progress_hint()
        self.draw_video_copywriting_progress()
        if current < target or getattr(self, "video_copywriting_progress_running", False):
            self.schedule_video_copywriting_progress_animation()

    def draw_video_copywriting_progress(self):
        if not hasattr(self, "video_copywriting_progress_bar") or not self.video_copywriting_progress_bar.winfo_exists():
            return
        canvas = self.video_copywriting_progress_bar
        canvas.delete("all")
        width = max(canvas.winfo_width(), 80)
        height = max(canvas.winfo_height(), 14)
        x1, y1 = 2, 4
        x2, y2 = width - 2, height - 4
        radius = max(int((y2 - y1) / 2), 4)
        rounded_rect(canvas, x1, y1, x2, y2, radius, "#111b2b", "#23344e", 1)
        ratio = map_video_recognition_progress_ratio(
            max(0.0, min(getattr(self, "video_copywriting_progress_ratio", 0.0), 1.0))
        )
        fill_width = max(int((x2 - x1) * ratio), 0)
        if fill_width > 2:
            rounded_gradient_rect(canvas, x1, y1, x1 + fill_width, y2, radius, "#1bd18b", "#23d7f3", None, 1)
        if ratio >= 1:
            rounded_rect(canvas, x2 - 18, y1 - 2, x2 + 1, y2 + 2, radius + 2, "#17b86a", None)
            canvas.create_text(x2 - 8, (y1 + y2) / 2, text="✓", fill="#04101a", font=("Microsoft YaHei UI", 9, "bold"))
