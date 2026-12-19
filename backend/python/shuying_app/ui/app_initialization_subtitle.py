# -*- coding: utf-8 -*-
"""Subtitle OCR, preview, and dialogue-check initialization state."""

from __future__ import annotations

import queue
import threading


class AppInitializationSubtitleMixin:
    def initialize_subtitle_state(self):
        self.active_module = "target"
        self.pending_subtitle_text = ""
        self.pending_subtitle_text_for_writing = False
        self.pending_subtitle_text_writing_module = ""
        self.subtitle_progress_ratio = 0.0
        self.subtitle_progress_target_ratio = 0.0
        self.subtitle_progress_cap_ratio = 0.0
        self.subtitle_progress_running = False
        self.subtitle_progress_display_text = ""
        self.subtitle_progress_pulse = 0
        self.subtitle_progress_job = None
        self.subtitle_line_progress_count = 0
        self.subtitle_line_progress_estimated_total = 0
        self.subtitle_line_progress_video_ratio = 0.0
        self.subtitle_progress_last_status = "等待开始"
        self.subtitle_run_status_text = ""
        self.subtitle_run_status_color = "#8d8aa3"
        self.subtitle_batch_status_text = "等待提取"
        self.subtitle_batch_status_color = "#746cff"
        self.subtitle_dialogue_export_running = False
        self.subtitle_dialogue_export_generation = 0
        self.subtitle_role_lookup_cache = {}
        self.current_ocr_auto_dialogue = False
        self.current_ocr_dialogue_marking_requested = False
        self.subtitle_dialogue_marked_text = ""
        self.subtitle_dialogue_marked_path = ""
        self.subtitle_dialogue_marked_source = ""
        self.subtitle_auto_correction_generation = 0
        self.subtitle_auto_correction_running = False
        self.subtitle_audio_fusion_result_active = False
        self.subtitle_cancel_requested = False
        self.subtitle_aux_process = None
        self.subtitle_aux_processes = set()
        self.subtitle_aux_process_lock = threading.Lock()
        self.subtitle_audio_transcript_cache = {}
        self.subtitle_list_refresh_job = None
        self.subtitle_list_refresh_pending = False
        self.subtitle_segment_keys = set()
        self.subtitle_segment_text_count = 0
        self.subtitle_ocr_process = None
        self.subtitle_ocr_active_pid = 0
        self.subtitle_ocr_queue = queue.Queue()
        self.subtitle_ocr_lines = []
        self.subtitle_ocr_line_set = set()
        self.subtitle_ocr_failed = False
        self.subtitle_ocr_backend = "auto"
        self.subtitle_ocr_retry_count = 0
        self.subtitle_ocr_retry_pending = False
        self.subtitle_ocr_last_error_payload = {}
        self.subtitle_ocr_launch_context = {}
        self.subtitle_segments = []
        self.subtitle_anchor_boxes = []
        self.subtitle_anchor_source = ""
        self.auto_anchor_job = None
        self.current_ocr_auto_anchor = False
        self.ocr_history = []
        if hasattr(self, "load_ocr_history"):
            self.load_ocr_history()
        self.batch_video_paths = []
        self.batch_task_status = {}
        self.batch_queue = []
        self.batch_total = 0
        self.batch_index = 0
        self.batch_dialogue_export_enabled = False
        self.batch_waiting_for_ocr_exit = False
        self.batch_ocr_exit_watch_job = None
        self.current_ocr_video = ""
        self.current_ocr_mode = "pipeline"
        self.current_ocr_started_at = None
        self.current_ocr_output_path = ""
        self.current_ocr_from_batch = False
        self.subtitle_completion_notified = False
        self.subtitle_preview_image = None
        self.subtitle_preview_source = ""
        self.subtitle_preview_size = (0, 0)
        self.subtitle_preview_job = None
        self.subtitle_preview_generation = 0
        self.dropped_video_extract_job = None
        self.video_duration_seconds = 0.0
        self.video_source_width = 0
        self.video_source_height = 0
        self.video_current_seconds = 0.0
        self.video_playing = False
        self.video_play_started_at = None
        self.video_play_offset = 0.0
        self.video_backend = ""
        self.video_player_process = None
        self.video_frame_queue = queue.Queue(maxsize=3)
        self.video_frame_image = None
        self.video_frame_source = ""
        self.video_frame_size = (0, 0)
        self.video_decode_generation = 0
        self.video_duration_generation = 0
        self.video_clock_job = None
        self.video_seek_frame_job = None
        self.video_seek_frame_generation = 0
        self.video_timeline_dragging = False
        self.video_resume_after_timeline_drag = False
        self.subtitle_ocr_preview_last_at = 0.0
        self.subtitle_ocr_preview_last_seconds = -1.0
        self.video_audio_generation = 0
        self.video_audio_process = None
        self.video_audio_file = None
        self.video_audio_files = []
        self.video_audio_preparing = False
        self.dialogue_txt_text = ""
        self.dialogue_check_running = False
        self.dialogue_cancel_requested = False
        self.dialogue_task_id = 0
        self.dialogue_ocr_process = None
        self.dialogue_aux_process = None
        self.dialogue_audio_asr_abort_ids = set()
        self.managed_child_processes = {}
        self.managed_child_process_lock = threading.Lock()
        self.app_closing = False
        self.app_close_cleanup_started = False
        self.dialogue_last_result = ""
        self.dialogue_product_result = ""
        self.dialogue_status_text = "等待选择原视频和 TXT 字幕。"
        self.dialogue_status_color = self.colors["muted"]
        self.dialogue_progress_ratio = 0.0
        self.dialogue_progress_target_ratio = 0.0
        self.dialogue_progress_stage = "等待开始"
        self.dialogue_progress_started_at = None
        self.dialogue_progress_stage_started_at = None
        self.dialogue_progress_last_tick_at = None
        self.dialogue_progress_eta_text = "实时已用 0秒"
        self.dialogue_progress_eta_seconds = None
        self.dialogue_progress_running = False
        self.dialogue_progress_indeterminate = False
        self.dialogue_progress_pulse = 0
        self.dialogue_progress_job = None
