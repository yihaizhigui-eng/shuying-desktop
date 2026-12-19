# -*- coding: utf-8 -*-
"""Subtitle OCR file choose and load helpers."""

from __future__ import annotations

import os
import re
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from shuying_app.ui.components.widgets import OcrPillButton, StyledDropdown

_deps = {}


def configure_subtitle_input_files_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle OCR input/settings dependency not configured: {name}")
    return value


def get_tkinterdnd_module(*args, **kwargs):
    return _dep("get_tkinterdnd_module")(*args, **kwargs)


class SubtitleInputFilesMixin:
        def on_editor_modified(self, _event=None):
            if self.editor.edit_modified():
                self.editor.edit_modified(False)
                self.refresh_all()

        def choose_video(self):
            path = filedialog.askopenfilename(
                title="选择原片",
                filetypes=(("视频文件", "*.mp4 *.mov *.mkv *.avi"), ("所有文件", "*.*")),
            )
            if not path:
                return None
            self.video_path.set(path)
            if hasattr(self, "video_label") and self.video_label.winfo_exists():
                self.video_label.configure(text=f"原片：{os.path.basename(path)}", fg="#a8d8ff")
            self.refresh_prompt()
            return path

        def choose_subtitle(self):
            path = filedialog.askopenfilename(
                title="导入 TXT 文案",
                filetypes=(("文案文本", "*.txt"), ("TXT 文档", "*.txt"), ("所有文件", "*.*")),
            )
            if not path:
                return

            text = self._read_text_file(path)
            if text is None:
                return

            writing_module = getattr(self, "active_module", "")
            if writing_module not in ("wash", "selected"):
                writing_module = "wash"
            self.load_subtitle_text(path, text, for_writing=True, writing_module=writing_module)
            learner = getattr(self, "learn_style_memory_from_user_upload", None)
            if callable(learner):
                try:
                    learner(
                        "用户上传文案",
                        text,
                        context={"movie_name": Path(path).stem, "mode": writing_module},
                    )
                except Exception as error:
                    if hasattr(self, "append_backend_log"):
                        self.append_backend_log(f"用户上传文案学习失败：{error}", level="WARN")

        def load_subtitle_text(
            self,
            path,
            text,
            for_writing=False,
            writing_module="",
            preserve_audio_text=False,
        ):
            if preserve_audio_text and hasattr(self, "clean_subtitle_audio_fusion_text"):
                text = "\n".join(
                    line
                    for line in (
                        self.clean_subtitle_audio_fusion_text(raw_line)
                        for raw_line in str(text or "").splitlines()
                    )
                    if line
                )
            else:
                text = self.normalize_imported_script_text(text)
            self.subtitle_audio_fusion_result_active = bool(preserve_audio_text)
            self.subtitle_path.set(path)
            self.pending_subtitle_text = text
            self.pending_subtitle_text_for_writing = bool(for_writing)
            self.pending_subtitle_text_writing_module = str(writing_module or getattr(self, "active_module", "") or "").strip() if for_writing else ""
            if not for_writing:
                return
            self.wash_source_text = ""
            self.clear_wash_completion_status()
            if hasattr(self, "video_label") and self.video_label.winfo_exists():
                count = len([line for line in text.splitlines() if line.strip()])
                prefix = "原文" if getattr(self, "active_module", "") == "selected" else "修改前"
                self.video_label.configure(text=f"{prefix}：{os.path.basename(path)} · {count} 行", fg="#a8d8ff")
            if hasattr(self, "subtitle_label") and self.subtitle_label.winfo_exists():
                label = "精选成稿：等待生成" if getattr(self, "active_module", "") == "selected" else "修改后：等待生成"
                self.set_wash_result_label(label, "#a8d8ff")
            if hasattr(self, "editor") and self.editor.winfo_exists():
                self.editor.delete("1.0", tk.END)
                self.editor.insert("1.0", text)
            if hasattr(self, "result_editor") and self.result_editor.winfo_exists():
                label = "精选成稿：等待生成" if getattr(self, "active_module", "") == "selected" else "修改后：等待生成"
                self.clear_wash_output(label)
            self.refresh_all()

        def load_video_for_ocr(self, path, auto_anchor=False):
            path = str(path).strip().strip("{}")
            if not path:
                return
            video_file = Path(path)
            if not video_file.exists():
                messagebox.showerror("视频不存在", "拖入的视频文件找不到了，请重新选择。")
                return
            if video_file.suffix.lower() not in {".mp4", ".mov", ".mkv", ".avi", ".wmv", ".flv", ".webm", ".m4v"}:
                messagebox.showinfo("提示", "请拖入 MP4、MKV、AVI 等视频文件。")
                return

            old_path = self.video_path.get()
            self.video_path.set(str(video_file))
            if hasattr(self, "video_label") and self.video_label.winfo_exists():
                self.video_label.configure(text=f"原片：{video_file.name}", fg="#a8d8ff")
            self.refresh_prompt()
            self.reset_video_player_state(clear_duration=True, clear_frame=True)
            self.clear_subtitle_anchor_boxes()
            if old_path != str(video_file):
                self.subtitle_audio_fusion_result_active = False
                self.pending_subtitle_text = ""
                self.subtitle_ocr_lines = []
                self.subtitle_segments = []
                self.current_ocr_output_path = ""
                if hasattr(self, "subtitle_list") and self.subtitle_list.winfo_exists():
                    self.refresh_subtitle_list()
            self.subtitle_preview_image = None
            self.subtitle_preview_source = ""
            self.subtitle_preview_size = (0, 0)
            self.refresh_subtitle_status()
            self.schedule_video_duration_probe()
            self.schedule_subtitle_preview()
            self.cancel_auto_anchor_job()
            if auto_anchor:
                self.schedule_auto_subtitle_anchor_analysis()

        def schedule_dropped_video_subtitle_extract(self, video_path):
            if self.dropped_video_extract_job:
                self.after_cancel(self.dropped_video_extract_job)
            self.dropped_video_extract_job = self.after(160, lambda path=video_path: self.start_dropped_video_subtitle_extract(path))

        def start_dropped_video_subtitle_extract(self, video_path):
            self.dropped_video_extract_job = None
            if self.video_path.get().strip() != video_path:
                return
            if self.subtitle_ocr_process and self.subtitle_ocr_process.poll() is None:
                self.set_subtitle_ocr_status("OCR 正在运行，当前拖入视频已载入", failed=False)
                return
            self.start_subocr_direct(video_path=video_path)

        def choose_video_for_ocr(self):
            path = filedialog.askopenfilename(
                title="选择要提取字幕的视频",
                filetypes=(("视频文件", "*.mp4 *.mov *.mkv *.avi *.wmv *.flv *.webm *.m4v"), ("所有文件", "*.*")),
            )
            if path:
                self.load_video_for_ocr(path)

        def refresh_subtitle_status(self):
            if hasattr(self, "subtitle_video_status") and self.subtitle_video_status.winfo_exists():
                self.subtitle_video_status.configure(
                    text=self.video_path.get() or "未选择",
                    fg="#ffd863" if self.video_path.get() else self.colors["muted"],
                )
            if hasattr(self, "subtitle_ocr_status") and self.subtitle_ocr_status.winfo_exists():
                self.subtitle_ocr_status.configure(
                    text=self.ocr_app_path.get() or "未选择",
                    fg="#ffd863" if self.ocr_app_path.get() else self.colors["muted"],
                )
            if hasattr(self, "subtitle_drop_area") and self.subtitle_drop_area.winfo_exists():
                self.draw_subtitle_drop_area()

        def copy_video_path_for_ocr(self):
            if not self.video_path.get():
                messagebox.showinfo("提示", "请先选择要识别字幕的视频文件。")
                return
            self.copy_to_clipboard(self.video_path.get(), "视频路径")

        def choose_ocr_app(self):
            path = filedialog.askopenfilename(
                title="选择望言OCR程序",
                filetypes=(("可执行程序", "*.exe"), ("所有文件", "*.*")),
            )
            if not path:
                return
            self.ocr_app_path.set(path)
            self.refresh_subtitle_status()

        def prepare_subtitle_batch_video_display(self, video_path):
            video_path = str(video_path or "").strip()
            if not video_path:
                return
            if self.video_path.get() == video_path:
                self.refresh_subtitle_status()
                self.schedule_video_duration_probe()
                self.request_video_seek_frame(0.0, immediate=True)
                return
            self.reset_video_player_state(clear_duration=True, clear_frame=True)
            self.video_path.set(video_path)
            self.subtitle_preview_image = None
            self.subtitle_preview_source = ""
            self.subtitle_preview_size = (0, 0)
            self.refresh_subtitle_status()
            self.schedule_video_duration_probe()
            self.schedule_subtitle_preview()
