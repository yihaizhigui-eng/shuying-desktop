# -*- coding: utf-8 -*-
"""State and output-selection helpers for video transcode UI."""

from __future__ import annotations

import tkinter as tk
from tkinter import filedialog

from shuying_app.config.export_locations import default_export_directory, try_remember_export_path

from .ui_config import (
    VIDEO_TRANSCODE_OUTPUT_CUSTOM_LABEL,
    VIDEO_TRANSCODE_OUTPUT_LABEL_TO_MODE,
    VIDEO_TRANSCODE_OUTPUT_MODE_TO_LABEL,
    VIDEO_TRANSCODE_OUTPUT_SOURCE_LABEL,
)

class VideoTranscodeStateMixin:
    def ensure_video_transcode_state(self):
        if hasattr(self, "video_transcode_items"):
            return
        self.video_transcode_items = []
        self.video_transcode_item_seq = 0
        self.video_transcode_view_var = tk.StringVar(value="converting")
        self.video_transcode_output_mode_var = tk.StringVar(value="custom")
        self.video_transcode_output_choice_var = tk.StringVar(value=VIDEO_TRANSCODE_OUTPUT_CUSTOM_LABEL)
        self._video_transcode_syncing_output_choice = False
        self.video_transcode_output_choice_trace = self.video_transcode_output_choice_var.trace_add(
            "write",
            lambda *_: self.on_video_transcode_output_choice_change(),
        )
        self.video_transcode_output_dir_var = tk.StringVar(value=str(default_export_directory()))
        self.video_transcode_status_var = tk.StringVar(value="待机")
        self.video_transcode_running = False
        self.video_transcode_cancel_requested = False
        self.video_transcode_active_process = None
        self.video_transcode_cards = {}
        self.video_transcode_completed_count = 0
    def set_transcode_view(self, view):
        self.ensure_video_transcode_state()
        self.video_transcode_view_var.set(view)
        self.refresh_video_transcode_list()
    def set_transcode_output_mode(self, mode):
        self.ensure_video_transcode_state()
        self.video_transcode_output_mode_var.set(mode)
        self.sync_video_transcode_output_choice()
        self.refresh_video_transcode_output_controls()
    def sync_video_transcode_output_choice(self):
        if not hasattr(self, "video_transcode_output_choice_var"):
            return
        label = VIDEO_TRANSCODE_OUTPUT_MODE_TO_LABEL.get(self.video_transcode_output_mode_var.get(), VIDEO_TRANSCODE_OUTPUT_SOURCE_LABEL)
        if self.video_transcode_output_choice_var.get() == label:
            return
        self._video_transcode_syncing_output_choice = True
        try:
            self.video_transcode_output_choice_var.set(label)
        finally:
            self._video_transcode_syncing_output_choice = False
    def on_video_transcode_output_choice_change(self):
        if getattr(self, "_video_transcode_syncing_output_choice", False):
            return
        label = self.video_transcode_output_choice_var.get()
        mode = VIDEO_TRANSCODE_OUTPUT_LABEL_TO_MODE.get(label, "source")
        if self.video_transcode_output_mode_var.get() != mode:
            self.video_transcode_output_mode_var.set(mode)
        self.refresh_video_transcode_output_controls()
    def choose_video_transcode_output_dir(self):
        self.ensure_video_transcode_state()
        directory = filedialog.askdirectory(
            title="选择转码输出目录",
            initialdir=str(default_export_directory()),
        )
        if not directory:
            return
        try_remember_export_path(directory, is_directory=True)
        self.video_transcode_output_dir_var.set(directory)
        self.video_transcode_output_mode_var.set("custom")
        self.refresh_video_transcode_output_controls()
