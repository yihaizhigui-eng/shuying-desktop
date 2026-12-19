# -*- coding: utf-8 -*-
"""Core Tk variables and extraction state."""

from __future__ import annotations

import tkinter as tk

from .app_initialization_config import (
    DEFAULT_DIALOGUE_MODEL,
    VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER,
    VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER,
)


class AppInitializationCoreMixin:
    def initialize_core_state(self):
        self.colors = {
            "app": "#050912",
            "sidebar": "#0f1722",
            "sidebar_line": "#1d2735",
            "panel": "#0d1424",
            "panel_soft": "#111b2b",
            "panel_deep": "#07101d",
            "line": "#213049",
            "text": "#f4f7fb",
            "muted": "#8391a6",
            "cyan": "#21d7f3",
            "blue": "#2b8cff",
            "green": "#17b86a",
            "gold": "#f1bc24",
            "purple": "#9c6cff",
            "red": "#f05270",
        }

        self.video_path = tk.StringVar()
        self.extract_url_var = tk.StringVar()
        self.extract_quality_var = tk.StringVar(value="1080p")
        self.extract_output_dir_var = tk.StringVar(value="")
        self.extract_status_var = tk.StringVar(value="等待用户粘贴链接")
        self.extract_batch_urls = []
        self.extract_batch_file_path = ""
        self.extract_download_running = False
        self.extract_download_generation = 0
        self.extract_last_downloaded_path = ""
        self.extract_last_downloaded_paths = []
        self.subtitle_path = tk.StringVar()
        self.ocr_app_path = tk.StringVar()
        self.dialogue_video_path = tk.StringVar()
        self.dialogue_txt_path = tk.StringVar()
        self.dialogue_model_var = tk.StringVar(value=DEFAULT_DIALOGUE_MODEL)
        self.video_copywriting_video_path = tk.StringVar()
        self.video_copywriting_model_var = tk.StringVar(value=DEFAULT_DIALOGUE_MODEL)
        self.video_copywriting_chat_model_var = tk.StringVar(value=VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER)
        self.video_copywriting_original_ratio_var = tk.StringVar(value=VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER)
        self.video_copywriting_original_ratio_var.trace_add("write", lambda *_: self.on_video_copywriting_original_ratio_changed())
        self.movie_name = tk.StringVar()
        self.presenter_name = tk.StringVar()
        self.wash_opening_style_var = tk.StringVar(value="自动选择")
        self.selected_opening_style_var = tk.StringVar(value="自动选择")
        self.wash_movie_opening_var = tk.BooleanVar(value=False)
        self.wash_supplement_opening_var = tk.BooleanVar(value=False)
        self.wash_supplement_ending_var = tk.BooleanVar(value=False)
        self.wash_tv_ending_var = tk.BooleanVar(value=False)
        self.selected_movie_opening_var = tk.BooleanVar(value=False)
        self.selected_supplement_opening_var = tk.BooleanVar(value=False)
        self.selected_supplement_ending_var = tk.BooleanVar(value=False)
        self.selected_tv_ending_var = tk.BooleanVar(value=False)
        self.wash_length_target_mode = "custom"
        self.wash_custom_target_chars = None
        self.selected_length_target_mode = "custom"
        self.selected_custom_target_chars = None
        self.wash_generated_body_text = ""
        self.wash_tv_ending_text = ""
        self.selected_generated_body_text = ""
        self.selected_tv_ending_text = ""
        self.role_name = tk.StringVar()
        self.reference_link = tk.StringVar()
        self.active_step = tk.IntVar(value=1)
        self.subtitle_auto_anchor_var = tk.BooleanVar(value=False)
        self.subtitle_fps_var = tk.StringVar(value="12")
        self.subtitle_min_ms_var = tk.StringVar(value="250")
        self.subtitle_ocr_model_var = tk.StringVar(value="PaddleOCR (默认)")
        self.subtitle_fast_mode_var = tk.BooleanVar(value=False)
        self.subtitle_turbo_mode_var = tk.BooleanVar(value=False)
        self.subtitle_export_format_var = tk.StringVar(value="SRT")
