# -*- coding: utf-8 -*-
"""Subtitle OCR batch extraction task actions."""

from __future__ import annotations

import json
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from shuying_app.ui.components.widgets import OcrPillButton


class SubtitleBatchActionsMixin:
        def add_batch_videos(self):
            parent = getattr(self, "batch_dialog", None)
            if parent is None or not parent.winfo_exists():
                parent = self
            raw_paths = filedialog.askopenfilenames(
                parent=parent,
                title="添加视频文件",
                filetypes=(("视频文件", "*.mp4 *.mov *.mkv *.avi *.wmv *.flv *.webm *.m4v"), ("所有文件", "*.*")),
            )
            paths = self.normalize_dialog_file_paths(raw_paths)
            if paths:
                self.append_backend_log(f"批量提取选择视频：解析到 {len(paths)} 个文件")
            added = []
            for path in paths:
                if path not in self.batch_video_paths:
                    self.batch_video_paths.append(path)
                    self.batch_task_status[path] = "等待中"
                    added.append(path)
            if added and self.is_batch_extract_active():
                for path in added:
                    if path != getattr(self, "current_ocr_video", "") and path not in self.batch_queue:
                        self.batch_queue.append(path)
                self.batch_total = max(int(getattr(self, "batch_total", 0) or 0), len(self.batch_video_paths))
                self.append_backend_log(f"批量提取运行中追加 {len(added)} 个视频，已加入待处理队列")
                self.start_next_batch_extract_if_ready()
            self.render_batch_table()

        def is_batch_extract_active(self):
            worker_running = bool(
                self.subtitle_ocr_process is not None
                or getattr(self, "subtitle_auto_correction_running", False)
                or getattr(self, "subtitle_dialogue_export_running", False)
                or getattr(self, "current_ocr_auto_dialogue", False)
                or getattr(self, "current_ocr_dialogue_marking_requested", False)
            )
            return bool(
                (getattr(self, "current_ocr_from_batch", False) and worker_running)
                or (getattr(self, "batch_total", 0) and getattr(self, "batch_queue", None))
            )

        def clear_batch_videos(self):
            self.batch_video_paths = []
            self.batch_task_status = {}
            self.render_batch_table()

        def remove_batch_video(self, path):
            self.batch_video_paths = [item for item in self.batch_video_paths if item != path]
            self.batch_task_status.pop(path, None)
            self.render_batch_table()

        def start_batch_extract(self):
            if not self.batch_video_paths:
                messagebox.showinfo("提示", "请先添加视频文件。")
                return
            if self.subtitle_ocr_process and self.subtitle_ocr_process.poll() is None:
                messagebox.showinfo("提示", "OCR 正在运行，请等当前任务完成。")
                return
            for path in self.batch_video_paths:
                self.batch_task_status[path] = "等待中"
            first = self.batch_video_paths[0]
            self.batch_task_status[first] = "处理中"
            self.batch_total = len(self.batch_video_paths)
            self.batch_index = 1
            self.batch_queue = list(self.batch_video_paths[1:])
            self.batch_dialogue_export_enabled = False
            self.render_batch_table()
            self.prepare_subtitle_batch_video_display(first)
            try:
                started = self.start_subocr_direct(video_path=first, from_batch=True)
            except Exception as error:
                self.batch_task_status[first] = "启动失败"
                self.batch_queue = []
                self.batch_dialogue_export_enabled = False
                self.current_ocr_from_batch = False
                self.append_backend_log(f"批量提取启动失败：{error}", level="ERROR")
                self.render_batch_table()
                self.show_batch_progress_card(running=False)
                messagebox.showerror("启动失败", f"字幕提取没有启动成功：\n{error}")
                return
            if not started:
                self.batch_task_status[first] = "启动失败"
                self.batch_queue = []
                self.batch_dialogue_export_enabled = False
                self.current_ocr_from_batch = False
                self.render_batch_table()
                self.show_batch_progress_card(running=False)
                return
            if hasattr(self, "batch_dialog") and self.batch_dialog.winfo_exists():
                self.batch_dialog.destroy()

        def start_batch_dialogue_export(self):
            if not self.batch_video_paths:
                messagebox.showinfo("提示", "请先添加视频文件。")
                return
            selected_model, message = self.validate_subtitle_dialogue_export_ai_config()
            if message:
                messagebox.showinfo("提示", message)
                return
            if self.subtitle_ocr_process and self.subtitle_ocr_process.poll() is None:
                messagebox.showinfo("提示", "OCR 正在运行，请等当前任务完成。")
                return
            for path in self.batch_video_paths:
                self.batch_task_status[path] = "等待中"
            first = self.batch_video_paths[0]
            self.batch_task_status[first] = "处理中"
            self.batch_total = len(self.batch_video_paths)
            self.batch_index = 1
            self.batch_queue = list(self.batch_video_paths[1:])
            self.batch_dialogue_export_enabled = True
            self.render_batch_table()
            self.prepare_subtitle_batch_video_display(first)
            try:
                started = self.start_subocr_direct(video_path=first, from_batch=True, auto_dialogue=True)
            except Exception as error:
                self.batch_task_status[first] = "启动失败"
                self.batch_queue = []
                self.batch_dialogue_export_enabled = False
                self.current_ocr_from_batch = False
                self.append_backend_log(f"批量对白导出启动失败：{error}", level="ERROR")
                self.render_batch_table()
                self.show_batch_progress_card(running=False)
                messagebox.showerror("启动失败", f"批量对白导出没有启动成功：\n{error}")
                return
            if not started:
                self.batch_task_status[first] = "启动失败"
                self.batch_queue = []
                self.batch_dialogue_export_enabled = False
                self.current_ocr_from_batch = False
                self.render_batch_table()
                self.show_batch_progress_card(running=False)
                return
            if hasattr(self, "batch_dialog") and self.batch_dialog.winfo_exists():
                self.batch_dialog.destroy()
