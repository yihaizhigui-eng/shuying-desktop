# -*- coding: utf-8 -*-
"""Wash, selected-work, feedback, and preview runtime state."""

from __future__ import annotations

import tkinter as tk

from .app_initialization_config import DATA_FEEDBACK_DEFAULT_ACCOUNT, load_data_feedback_accounts


class AppInitializationFeedbackMixin:
    def initialize_feedback_state(self):
        self.wash_running = False
        self.wash_cancel_requested = False
        self.wash_task_id = 0
        self.wash_last_result = ""
        self.wash_result_ready = False
        self.wash_source_text = ""
        self.wash_current_stage_status = ""
        self.wash_completion_status_text = ""
        self.wash_completion_status_color = "#66f2a6"
        self.wash_progress_running = False
        self.wash_progress_pulse = 0
        self.wash_progress_job = None
        self.selected_running = False
        self.selected_cancel_requested = False
        self.selected_task_id = 0
        self.selected_last_result = ""
        self.selected_source_text = ""
        self.data_feedback_accounts = load_data_feedback_accounts()
        self.data_feedback_account_var = tk.StringVar(value=self.data_feedback_accounts.get("active_account") or DATA_FEEDBACK_DEFAULT_ACCOUNT)
        self.data_feedback_source_var = tk.StringVar(value="视频识别文案")
        self.data_feedback_age_var = tk.StringVar(value="两天数据")
        self.data_feedback_custom_age_var = tk.StringVar()
        self.data_feedback_platform_var = tk.StringVar()
        self.data_feedback_follower_count_var = tk.StringVar()
        self.data_feedback_views_var = tk.StringVar()
        self.data_feedback_completion_var = tk.StringVar(value="%")
        self.data_feedback_five_second_completion_var = tk.StringVar(value="%")
        self.data_feedback_two_second_completion_var = tk.StringVar(value="%")
        self.data_feedback_avg_watch_var = tk.StringVar()
        self.data_feedback_likes_var = tk.StringVar()
        self.data_feedback_comments_var = tk.StringVar()
        self.data_feedback_shares_var = tk.StringVar()
        self.data_feedback_favorites_var = tk.StringVar()
        self.data_feedback_follows_var = tk.StringVar()
        self.data_feedback_note_var = tk.StringVar()
        self.data_feedback_status_text = "等待录入发布后的数据反馈"
        self.data_feedback_status_color = self.colors["muted"]
        self.data_feedback_parsing = False
        self.data_feedback_account_menu = None
        self.data_feedback_account_manage_btn = None
        self.data_feedback_history_dialog = None
        self.data_feedback_editing_entry_id = ""
        self.data_feedback_editing_account = ""
        self.data_feedback_agent_task_id = 0
        self.data_feedback_hidden_script = ""
        self.data_feedback_hidden_source = ""
        self.data_feedback_script_placeholder_visible = False
        self.data_feedback_account_syncing = False
        self.data_feedback_account_trace = None
        self.data_feedback_age_trace = None
        self.data_feedback_custom_age_row = None
        self.movie_rating_lookup_cache = {}
        self.vlc_module = None
        self.vlc_instance = None
        self.vlc_player = None
        self.vlc_media = None
        self.vlc_video_source = ""
        self.vlc_ready = False
        self.vlc_last_error = ""
        self.tkdnd_loaded = False
