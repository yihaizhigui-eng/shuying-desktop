# -*- coding: utf-8 -*-
"""Video copywriting initialization state."""

from __future__ import annotations

import threading


class AppInitializationVideoCopywritingMixin:
    def initialize_video_copywriting_state(self):
        self.video_copywriting_running = False
        self.video_copywriting_chat_running = False
        self.video_copywriting_chat_cancel_requested = False
        self.video_copywriting_increment_supplement_running = False
        self.video_copywriting_increment_supplement_task_id = 0
        self.video_copywriting_task_id = 0
        self.video_copywriting_force_local_images_task_id = 0
        self.video_copywriting_force_local_images_reason = ""
        self.video_copywriting_force_local_video_parts_task_id = 0
        self.video_copywriting_force_local_video_parts_reason = ""
        self.video_copywriting_video_url_disabled_task_id = 0
        self.video_copywriting_video_url_disabled_reason = ""
        self.video_copywriting_provider_capability_profile = {}
        self.video_copywriting_provider_capability_cache_key = ""
        self.video_copywriting_recognition_model_failures = {}
        self.video_copywriting_logged_model_fallbacks = set()
        self.video_copywriting_ai_remote_image_probe_cache = {}
        self.video_copywriting_ai_remote_video_probe_cache = {}
        self.video_copywriting_ai_bucket_route_cache = {}
        self.video_copywriting_chat_task_id = 0
        self.video_copywriting_last_result = ""
        self.video_copywriting_last_result_video_path = ""
        self.video_copywriting_last_script = ""
        self.video_copywriting_last_final_story_track_timeline_text = ""
        self.video_copywriting_last_writing_event_track_timeline_text = ""
        self.video_copywriting_last_script_increment_ratio = None
        self.video_copywriting_increment_ratio_running = False
        self.video_copywriting_increment_ratio_pending = False
        self.video_copywriting_increment_ratio_estimated = False
        self.video_copywriting_increment_ratio_task_id = 0
        self.video_copywriting_messages = []
        self.video_copywriting_conversation_memory = []
        self.video_copywriting_stream_delta_buffer = []
        self.video_copywriting_stream_delta_job = None
        self.video_copywriting_role_review_cache = {}
        self.video_copywriting_visual_embedding_cache = {}
        self.video_copywriting_visual_embed_total_clips = 0
        self.video_copywriting_visual_embedding_cache_lock = threading.Lock()
        self.video_copywriting_dependency_install_started = False
        self.video_copywriting_dependency_install_done = False
        self.video_copywriting_dependency_install_result = {}
        self.video_copywriting_hardware_profile = {}
        self.video_copywriting_quality_engine_signature = ""
        self.video_copywriting_turns = 0
        self.video_copywriting_style_id = ""
        self.video_copywriting_auto_style_info = {}
        self.video_copywriting_style_photos = {}
        self.video_copywriting_style_card_columns = 0
        self.video_copywriting_preview_image = None
        self.video_copywriting_preview_source = ""
        self.video_copywriting_preview_generation = 0
        self.video_copywriting_progress_ratio = 0.0
        self.video_copywriting_progress_target_ratio = 0.0
        self.video_copywriting_progress_cap_ratio = 0.0
        self.video_copywriting_progress_text = "等待选择视频"
        self.video_copywriting_progress_hint = "选择视频后开始识别"
        self.video_copywriting_progress_started_at = None
        self.video_copywriting_progress_finished_elapsed = None
        self.video_copywriting_progress_stage_started_at = None
        self.video_copywriting_progress_stage_start_ratio = 0.0
        self.video_copywriting_progress_running = False
        self.video_copywriting_progress_pulse = 0
        self.video_copywriting_progress_job = None
        self.video_copywriting_progress_last_animation_at = 0.0
        self.video_copywriting_progress_pending_final = False
        self.video_copywriting_progress_pending_final_text = ""
        self.video_copywriting_progress_pending_final_hint = ""
        self.video_copywriting_progress_pending_final_color = ""
        self.video_copywriting_progress_pending_success_dialog = False
        self.video_copywriting_progress_done = False
        self.video_copywriting_failed_video_path = ""
        self.video_copywriting_failed_reason = ""
        self.video_copywriting_clip_result_dir = ""
        self.video_copywriting_clip_result_task_id = 0
        self.video_copywriting_ai_fallback_lock = threading.Lock()
        self.video_copywriting_ai_fallback_inflight = {}
        self.video_copywriting_current_audio_segments = []
        self.video_copywriting_current_audio_info = {"enabled": False, "status": "未启用音频 ASR"}
        self.video_copywriting_current_subtitles = []
        self.video_copywriting_local_vision_engine = None
        self.video_copywriting_local_vision_engine_lock = threading.Lock()
        self.video_copywriting_speaker_track_engine = None
        self.video_copywriting_speaker_track_meta = {}
