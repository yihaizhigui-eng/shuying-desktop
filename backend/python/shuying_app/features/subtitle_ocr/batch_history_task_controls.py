# -*- coding: utf-8 -*-
"""Subtitle OCR stop and export controls."""

from __future__ import annotations

import json
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from shuying_app.ui.components.widgets import OcrPillButton


class SubtitleTaskControlsMixin:
        def stop_subocr_task(self):
            self.batch_queue = []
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
            self.subtitle_audio_fusion_result_active = False
            self.batch_dialogue_export_enabled = False
            self.batch_waiting_for_ocr_exit = False
            self.cancel_batch_ocr_exit_watch()
            self.cancel_subtitle_list_refresh()
            if self.subtitle_ocr_process and self.subtitle_ocr_process.poll() is None:
                self.terminate_dialogue_process(self.subtitle_ocr_process)
            aux_lock = getattr(self, "subtitle_aux_process_lock", None)
            if aux_lock is not None:
                with aux_lock:
                    aux_processes = set(getattr(self, "subtitle_aux_processes", set()) or set())
            else:
                aux_processes = set(getattr(self, "subtitle_aux_processes", set()) or set())
            if self.subtitle_aux_process:
                aux_processes.add(self.subtitle_aux_process)
            for process in aux_processes:
                if process and process.poll() is None:
                    self.terminate_dialogue_process(process)
            self.subtitle_ocr_process = None
            self.subtitle_aux_process = None
            if aux_lock is not None:
                with aux_lock:
                    self.subtitle_aux_processes = set()
            else:
                self.subtitle_aux_processes = set()
            self.set_subtitle_dialogue_export_button_state(False)
            if self.current_ocr_video:
                self.batch_task_status[self.current_ocr_video] = "已终止"
            self.subtitle_progress_running = False
            self.subtitle_progress_display_text = ""
            self.set_subtitle_ocr_status("字幕任务已终止")
            self.show_batch_progress_card(running=False)
            self.update_batch_progress_card(running=False, status_text="已终止")
            self.render_batch_table()

        def export_subtitle_result(self, file_type):
            text = self.build_export_text(file_type, self.subtitle_segments, self.pending_subtitle_text)
            if not text.strip():
                messagebox.showinfo("提示", "当前没有可导出的字幕。")
                return
            source_name = Path(self.current_ocr_video or self.video_path.get() or "字幕").stem or "字幕"
            self.write_export_file(file_type, source_name, text)
