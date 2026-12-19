# -*- coding: utf-8 -*-
"""Wash project reset actions."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox

_deps = {}
VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = ""
WASH_SIMILARITY_LIMIT = 50
WASH_SIMILARITY_REPAIR_TARGET = 40


def configure_actions_reset_dependencies(**deps):
    global VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER, WASH_SIMILARITY_LIMIT, WASH_SIMILARITY_REPAIR_TARGET
    _deps.update(deps)
    VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = deps.get(
        "VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER",
        VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER,
    )
    WASH_SIMILARITY_LIMIT = deps.get("WASH_SIMILARITY_LIMIT", WASH_SIMILARITY_LIMIT)
    WASH_SIMILARITY_REPAIR_TARGET = deps.get("WASH_SIMILARITY_REPAIR_TARGET", WASH_SIMILARITY_REPAIR_TARGET)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash action dependency not configured: {name}")
    return value


def format_wash_increment_points(*args, **kwargs):
    return _dep("format_wash_increment_points")(*args, **kwargs)

class WashResetActionsMixin:
    def reset_all(self):
        if not messagebox.askyesno("确认清空", "确定清空当前项目内容吗？"):
            return

        self.video_path.set("")
        self.subtitle_path.set("")
        self.pending_subtitle_text = ""
        self.pending_subtitle_text_for_writing = False
        self.pending_subtitle_text_writing_module = ""
        self.subtitle_segments = []
        self.subtitle_ocr_lines = []
        self.subtitle_ocr_line_set = set()
        self.subtitle_segment_keys = set()
        self.subtitle_segment_text_count = 0
        self.subtitle_cancel_requested = True
        self.subtitle_auto_correction_generation += 1
        self.subtitle_dialogue_export_generation += 1
        self.subtitle_auto_correction_running = False
        self.subtitle_dialogue_export_running = False
        self.current_ocr_auto_dialogue = False
        self.current_ocr_dialogue_marking_requested = False
        self.subtitle_dialogue_marked_text = ""
        self.subtitle_dialogue_marked_path = ""
        self.subtitle_dialogue_marked_source = ""
        self.batch_queue = []
        self.batch_dialogue_export_enabled = False
        self.batch_waiting_for_ocr_exit = False
        self.cancel_batch_ocr_exit_watch()
        for process in (self.subtitle_ocr_process, self.subtitle_aux_process):
            self.terminate_dialogue_process(process)
        self.subtitle_ocr_process = None
        self.subtitle_aux_process = None
        self.subtitle_progress_ratio = 0.0
        self.subtitle_progress_target_ratio = 0.0
        self.subtitle_progress_cap_ratio = 0.0
        self.subtitle_progress_running = False
        self.subtitle_progress_pulse = 0
        self.reset_subtitle_line_progress()
        self.cancel_subtitle_progress_animation()
        self.cancel_subtitle_list_refresh()
        self.update_subtitle_progress_percent_label()
        if hasattr(self, "subtitle_batch_progress_card") and self.subtitle_batch_progress_card.winfo_exists():
            self.show_batch_progress_card(running=False)
            self.update_batch_progress_card(running=False)
        self.reset_video_player_state(clear_duration=True, clear_frame=True)
        self.clear_subtitle_anchor_boxes()
        self.subtitle_preview_image = None
        self.subtitle_preview_source = ""
        self.subtitle_preview_size = (0, 0)
        self.movie_name.set("")
        self.presenter_name.set("")
        for supplement_var_name in (
            "wash_movie_opening_var",
            "wash_supplement_opening_var",
            "wash_supplement_ending_var",
            "wash_tv_ending_var",
            "selected_movie_opening_var",
            "selected_supplement_opening_var",
            "selected_supplement_ending_var",
            "selected_tv_ending_var",
        ):
            supplement_var = getattr(self, supplement_var_name, None)
            if supplement_var is not None:
                supplement_var.set(False)
        self.wash_length_target_mode = "custom"
        self.wash_custom_target_chars = None
        self.selected_length_target_mode = "custom"
        self.selected_custom_target_chars = None
        self.role_name.set("")
        self.reference_link.set("")
        self.active_step.set(1)
        self.wash_last_result = ""
        self.wash_generated_body_text = ""
        self.wash_tv_ending_text = ""
        self.wash_result_ready = False
        self.wash_source_text = ""
        self.wash_current_stage_status = ""
        self.clear_wash_completion_status()
        self.wash_cancel_requested = True
        self.wash_task_id += 1
        self.wash_running = False
        self.set_wash_activity_progress(False)
        self.selected_last_result = ""
        self.selected_generated_body_text = ""
        self.selected_tv_ending_text = ""
        self.selected_source_text = ""
        self.selected_cancel_requested = True
        self.selected_task_id += 1
        self.selected_running = False
        self.video_copywriting_video_path.set("")
        self.video_copywriting_running = False
        self.video_copywriting_chat_running = False
        self.video_copywriting_task_id += 1
        self.video_copywriting_chat_task_id += 1
        self.video_copywriting_last_result = ""
        self.video_copywriting_messages = []
        self.video_copywriting_conversation_memory = []
        self.video_copywriting_turns = 0
        self.video_copywriting_preview_image = None
        self.video_copywriting_preview_source = ""
        self.video_copywriting_progress_ratio = 0.0
        self.video_copywriting_progress_target_ratio = 0.0
        self.video_copywriting_progress_cap_ratio = 0.0
        self.video_copywriting_progress_text = "等待选择视频"
        self.video_copywriting_progress_hint = "选择视频后开始识别"
        self.video_copywriting_progress_running = False
        self.cancel_video_copywriting_progress_animation()
        self.video_copywriting_progress_done = False
        self.video_copywriting_failed_video_path = ""
        self.video_copywriting_failed_reason = ""
        self.video_copywriting_original_ratio_var.set(VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER)
        if hasattr(self, "wash_run_button") and self.wash_run_button.winfo_exists():
            self.set_wash_running_state(False)
        if (
            (hasattr(self, "selected_run_button") and self.selected_run_button.winfo_exists())
            or (hasattr(self, "selected_opening_style_menu") and self.selected_opening_style_menu.winfo_exists())
        ):
            self.set_selected_running_state(False)
        if hasattr(self, "video_copywriting_input") and self.video_copywriting_input.winfo_exists():
            self.video_copywriting_input.delete("1.0", tk.END)
        if hasattr(self, "video_copywriting_chat_box") and self.video_copywriting_chat_box.winfo_exists():
            self.render_video_copywriting_messages()
        if hasattr(self, "video_copywriting_status_label") and self.video_copywriting_status_label.winfo_exists():
            self.set_video_copywriting_status("已清空当前项目。")
        if hasattr(self, "video_copywriting_progress_stage_label") and self.video_copywriting_progress_stage_label.winfo_exists():
            self.set_video_copywriting_progress(0.0, "等待选择视频", hint="选择视频后开始识别", running=False)
        if hasattr(self, "video_copywriting_file_label") and self.video_copywriting_file_label.winfo_exists():
            self.refresh_video_copywriting_video_state()
        if hasattr(self, "wash_status_label") and self.wash_status_label.winfo_exists():
            self.set_wash_status("已清空当前项目。")
        if hasattr(self, "video_label") and self.video_label.winfo_exists():
            label = "原文：未导入" if getattr(self, "active_module", "") == "selected" else "修改前：未导入"
            self.video_label.configure(text=label, fg=self.colors["muted"])
        if hasattr(self, "subtitle_label") and self.subtitle_label.winfo_exists():
            label = "精选成稿：等待生成" if getattr(self, "active_module", "") == "selected" else "修改后：等待生成"
            self.set_wash_result_label(label, self.colors["muted"])
        if hasattr(self, "editor") and self.editor.winfo_exists():
            self.editor.delete("1.0", tk.END)
        if hasattr(self, "result_editor") and self.result_editor.winfo_exists():
            label = "精选成稿：等待生成" if getattr(self, "active_module", "") == "selected" else "修改后：等待生成"
            self.clear_wash_output(label)
        self.refresh_all()
