# -*- coding: utf-8 -*-
"""Video copywriting selected video state helpers."""

from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

from shuying_app.ui.components.drawing import rounded_gradient_rect, rounded_rect
from shuying_app.ui.components.widgets import RoundedTextButton, StyledDropdown

_deps = {}
VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = 20
VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER = ""
VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS = ()
VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = ""



def configure_video_copywriting_ui_video_state_dependencies(**deps):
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


class VideoCopywritingUIVideoStateMixin:
    def choose_video_copywriting_video(self):
        if getattr(self, "video_copywriting_running", False):
            self.set_video_copywriting_status("正在识别视频，完成后才可以更换视频。", "#ffd863")
            return
        path = filedialog.askopenfilename(
            title="选择要识别的视频",
            filetypes=(("视频文件", "*.mp4 *.mov *.mkv *.avi *.wmv *.flv *.webm *.m4v"), ("所有文件", "*.*")),
        )
        if not path:
            return
        self.video_copywriting_video_path.set(path)
        self.append_backend_log(f"全感知已选择视频：{path}")
        self.clear_video_copywriting_previous_video_cache()
        self.video_copywriting_chat_task_id += 1
        self.video_copywriting_chat_running = False
        self.video_copywriting_last_result = ""
        self.video_copywriting_last_result_video_path = ""
        self.video_copywriting_last_script = ""
        self.video_copywriting_last_script_evidence_alignment = {}
        self.video_copywriting_last_script_evidence_alignment_path = ""
        self.video_copywriting_last_script_evidence_alignment_text_path = ""
        self.video_copywriting_last_writing_event_track_timeline_text = ""
        self.video_copywriting_last_final_story_track_timeline_text = ""
        self.video_copywriting_last_script_increment_ratio = None
        self.video_copywriting_increment_ratio_task_id += 1
        self.video_copywriting_increment_ratio_running = False
        self.video_copywriting_increment_ratio_pending = False
        self.video_copywriting_increment_ratio_estimated = False
        self.video_copywriting_messages = []
        self.video_copywriting_conversation_memory = []
        self.video_copywriting_turns = 0
        self.video_copywriting_current_subtitles = []
        self.video_copywriting_failed_video_path = ""
        self.video_copywriting_failed_reason = ""
        self.video_copywriting_progress_done = False
        self.set_video_copywriting_progress(
            0.0,
            "等待开始",
            hint="点击“开始识别”后显示实时进度",
            running=False,
            immediate=True,
        )
        if hasattr(self, "video_copywriting_input") and self.video_copywriting_input.winfo_exists():
            self.video_copywriting_input.delete("1.0", tk.END)
        self.render_video_copywriting_messages()
        self.refresh_video_copywriting_increment_ratio_label()
        self.update_video_copywriting_export_button_state()
        self.refresh_video_copywriting_video_state()
        self.generate_video_copywriting_preview(path)

    def clear_video_copywriting_previous_video_cache(self):
        self.video_copywriting_last_result = ""
        self.video_copywriting_last_result_video_path = ""
        self.video_copywriting_last_script = ""
        self.video_copywriting_last_script_evidence_alignment = {}
        self.video_copywriting_last_script_evidence_alignment_path = ""
        self.video_copywriting_last_script_evidence_alignment_text_path = ""
        self.video_copywriting_last_writing_event_track_timeline_text = ""
        self.video_copywriting_last_final_story_track_timeline_text = ""
        self.video_copywriting_last_script_increment_ratio = None
        self.video_copywriting_increment_ratio_task_id += 1
        self.video_copywriting_increment_ratio_running = False
        self.video_copywriting_increment_ratio_pending = False
        self.video_copywriting_increment_ratio_estimated = False
        self.video_copywriting_messages = []
        self.video_copywriting_conversation_memory = []
        self.video_copywriting_turns = 0
        self.video_copywriting_current_subtitles = []
        self.video_copywriting_current_audio_segments = []
        self.video_copywriting_current_audio_info = {"enabled": False, "status": "未启用音频 ASR"}
        self.video_copywriting_media_info = {}
        self.video_copywriting_acceleration_label = ""
        self.video_copywriting_failed_video_path = ""
        self.video_copywriting_failed_reason = ""
        self.video_copywriting_clip_result_dir = ""
        self.video_copywriting_clip_result_task_id = 0
        self.video_copywriting_project_evidence_path = ""
        self.video_copywriting_progress_done = False
        self.video_copywriting_backend_progress_cache = {}
        self.video_copywriting_original_ratio_var.set(VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER)
        self.video_copywriting_chat_model_var.set(VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER)

    def has_video_copywriting_valid_recognition_state(self):
        recognized_text = str(getattr(self, "video_copywriting_last_result", "") or "").strip()
        if not recognized_text:
            return False
        selected_path = str(self.video_copywriting_video_path.get() or "").strip()
        recognized_path = str(getattr(self, "video_copywriting_last_result_video_path", "") or "").strip()
        if selected_path and not recognized_path:
            return False
        if recognized_path and selected_path and os.path.normcase(os.path.abspath(recognized_path)) != os.path.normcase(os.path.abspath(selected_path)):
            return False
        evidence_path = str(getattr(self, "video_copywriting_project_evidence_path", "") or "").strip()
        if evidence_path:
            evidence_file = Path(evidence_path)
            if not evidence_file.exists() or not evidence_file.is_file():
                return False
        return True

    def reset_stale_video_copywriting_recognition_state(self):
        if getattr(self, "video_copywriting_running", False):
            return
        if getattr(self, "video_copywriting_chat_running", False):
            return
        if self.has_video_copywriting_valid_recognition_state():
            return
        selected_path = str(self.video_copywriting_video_path.get() or "").strip()
        failed_path = str(getattr(self, "video_copywriting_failed_video_path", "") or "").strip()
        failed_reason = str(getattr(self, "video_copywriting_failed_reason", "") or "").strip()
        is_failed_current_video = bool(
            failed_reason
            and selected_path
            and failed_path
            and os.path.normcase(os.path.abspath(failed_path)) == os.path.normcase(os.path.abspath(selected_path))
        )
        if is_failed_current_video:
            return
        stale_finished = (
            bool(str(getattr(self, "video_copywriting_last_result", "") or "").strip())
            or str(getattr(self, "video_copywriting_progress_text", "") or "").strip() in {"识别完成", "识别缓存命中"}
            or float(getattr(self, "video_copywriting_progress_ratio", 0.0) or 0.0) >= 0.999
            or bool(getattr(self, "video_copywriting_progress_done", False))
        )
        if not stale_finished:
            return
        self.video_copywriting_last_result = ""
        self.video_copywriting_last_result_video_path = ""
        self.video_copywriting_last_script = ""
        self.video_copywriting_last_script_evidence_alignment = {}
        self.video_copywriting_last_script_evidence_alignment_path = ""
        self.video_copywriting_last_script_evidence_alignment_text_path = ""
        self.video_copywriting_last_script_increment_ratio = None
        self.video_copywriting_project_evidence_path = ""
        self.video_copywriting_progress_done = False
        self.video_copywriting_progress_pending_final = False
        self.video_copywriting_progress_pending_final_text = ""
        self.video_copywriting_progress_pending_final_hint = ""
        self.video_copywriting_progress_pending_final_color = ""
        self.video_copywriting_progress_finished_elapsed = None
        self.video_copywriting_progress_started_at = None

    def is_video_copywriting_recognition_ready(self):
        return bool(
            self.has_video_copywriting_valid_recognition_state()
            and not getattr(self, "video_copywriting_running", False)
            and not getattr(self, "video_copywriting_progress_running", False)
            and not getattr(self, "video_copywriting_progress_pending_final", False)
        )

    def refresh_video_copywriting_video_state(self):
        path = self.video_copywriting_video_path.get().strip()
        self.reset_stale_video_copywriting_recognition_state()
        recognition_ready = self.has_video_copywriting_valid_recognition_state()
        if hasattr(self, "video_copywriting_file_label") and self.video_copywriting_file_label.winfo_exists():
            self.video_copywriting_file_label.configure(
                text=Path(path).name if path else "等待选择视频",
                fg="#a8d8ff" if path else self.colors["muted"],
            )
        if hasattr(self, "video_copywriting_status_label") and self.video_copywriting_status_label.winfo_exists():
            status = "已选择视频，等待识别" if path else "等待选择视频"
            if self.video_copywriting_running:
                status = "正在识别视频"
                self.video_copywriting_status_label.configure(text=status, fg="#ffd863")
            elif getattr(self, "video_copywriting_chat_running", False):
                self.video_copywriting_status_label.configure(
                    text="正在生成文案，等待模型返回",
                    fg="#ffd863",
                )
            elif getattr(self, "video_copywriting_increment_supplement_running", False):
                self.video_copywriting_status_label.configure(
                    text="正在调整文案增量",
                    fg="#ffd863",
                )
            elif recognition_ready:
                self.video_copywriting_status_label.configure(
                    text="识别完成，可以开始对话写文案",
                    fg="#66f2a6",
                )
            elif not self.get_saved_ai_vision_model_options():
                self.video_copywriting_status_label.configure(
                    text="未识别到视觉模型，视频识别暂不可用；其他文案功能正常",
                    fg="#ffd863",
                )
            elif not self.video_copywriting_last_result.strip() and not self.video_copywriting_messages:
                self.video_copywriting_status_label.configure(text=status, fg="#8fa4bf")
        if hasattr(self, "video_copywriting_turn_label") and self.video_copywriting_turn_label.winfo_exists():
            turn_count = self.get_video_copywriting_memory_turn_count()
            self.video_copywriting_turns = turn_count
            self.video_copywriting_turn_label.configure(text=f"对话轮数：{turn_count}/{VIDEO_COPYWRITING_CHAT_MEMORY_TURNS}")
        if hasattr(self, "video_copywriting_choose_button") and self.video_copywriting_choose_button.winfo_exists():
            self.video_copywriting_choose_button.configure(
                state=tk.DISABLED if self.video_copywriting_running else tk.NORMAL,
                text="识别中..." if self.video_copywriting_running else "选择视频",
            )
        if hasattr(self, "video_copywriting_send_button") and self.video_copywriting_send_button.winfo_exists():
            if self.video_copywriting_chat_running or self.video_copywriting_increment_supplement_running:
                self.video_copywriting_send_button.configure(state=tk.NORMAL, text="终止", bg=self.colors["red"])
            else:
                enabled = (
                    self.is_video_copywriting_recognition_ready()
                    and self.get_video_copywriting_memory_turn_count() < VIDEO_COPYWRITING_CHAT_MEMORY_TURNS
                )
                self.video_copywriting_send_button.configure(
                    state=tk.NORMAL if enabled else tk.DISABLED,
                    text="开始",
                    bg=self.colors["blue"],
                )
        if hasattr(self, "video_copywriting_run_button") and self.video_copywriting_run_button.winfo_exists():
            missing_vision_model = not bool(self.get_saved_ai_vision_model_options())
            button_disabled = self.video_copywriting_running or missing_vision_model
            button_text = (
                "识别中..."
                if self.video_copywriting_running
                else "缺少视觉模型"
                if missing_vision_model
                else "开始识别"
            )
            self.video_copywriting_run_button.configure(
                state=tk.DISABLED if button_disabled else tk.NORMAL,
                text=button_text,
            )
        if hasattr(self, "video_copywriting_progress_stage_label") and self.video_copywriting_progress_stage_label.winfo_exists():
            if recognition_ready and not self.video_copywriting_running:
                if not getattr(self, "video_copywriting_progress_running", False):
                    self.video_copywriting_progress_done = True
                    self.set_video_copywriting_progress(
                        1.0,
                        "识别完成",
                        hint="可以在右侧对话写文案",
                        color="#66f2a6",
                        running=False,
                    )
            elif not self.video_copywriting_running and not recognition_ready:
                text = "等待开始" if path else "等待选择视频"
                hint = "点击“开始识别”后显示实时进度" if path else "选择视频后开始识别"
                self.video_copywriting_progress_done = False
                self.set_video_copywriting_progress(0.0, text, hint=hint, running=False, immediate=True)
        if hasattr(self, "set_video_copywriting_input_placeholder"):
            self.set_video_copywriting_input_placeholder()
        if not getattr(self, "video_copywriting_running", False):
            self.draw_video_copywriting_preview()
