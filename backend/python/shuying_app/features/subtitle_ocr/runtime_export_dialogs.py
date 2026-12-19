# -*- coding: utf-8 -*-
"""Subtitle OCR completion, file export, and dialog helpers."""

from __future__ import annotations

import concurrent.futures
import json
import math
import os
import queue
import re
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

from shuying_app.config.export_locations import default_export_directory

_deps = {}
BASE_DIR = Path.cwd()
WHISPER_CHINESE_PROMPT = ""



def configure_subtitle_runtime_export_dialogs_dependencies(**deps):
    global BASE_DIR, WHISPER_CHINESE_PROMPT
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    WHISPER_CHINESE_PROMPT = deps.get("WHISPER_CHINESE_PROMPT", WHISPER_CHINESE_PROMPT)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle OCR runtime dependency not configured: {name}")
    return value


def append_subocr_acceleration_args(*args, **kwargs):
    return _dep("append_subocr_acceleration_args")(*args, **kwargs)


def build_subocr_runner_command(*args, **kwargs):
    return _dep("build_subocr_runner_command")(*args, **kwargs)


def format_subocr_acceleration_diagnostic(*args, **kwargs):
    return _dep("format_subocr_acceleration_diagnostic")(*args, **kwargs)


def get_asr_model_identity(*args, **kwargs):
    return _dep("get_asr_model_identity")(*args, **kwargs)


def get_asr_model_label(*args, **kwargs):
    return _dep("get_asr_model_label")(*args, **kwargs)


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_ffmpeg_worker_threads(*args, **kwargs):
    return _dep("get_ffmpeg_worker_threads")(*args, **kwargs)


def get_subocr_dir(*args, **kwargs):
    return _dep("get_subocr_dir")(*args, **kwargs)


def get_subocr_runner_path(*args, **kwargs):
    return _dep("get_subocr_runner_path")(*args, **kwargs)


def get_whisper_cpp_executable(*args, **kwargs):
    return _dep("get_whisper_cpp_executable")(*args, **kwargs)


def get_whisper_model_path(*args, **kwargs):
    return _dep("get_whisper_model_path")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)



class SubtitleRuntimeExportDialogsMixin:
    def notify_subtitle_extract_complete(self):
        if self.current_ocr_mode != "pipeline" or self.batch_queue or self.subtitle_completion_notified:
            return
        self.subtitle_completion_notified = True
        total = len(self.get_subtitle_display_items())
        messagebox.showinfo("提取完成", f"字幕提取已完成，共 {total} 条。")

    def save_generated_subtitle_text(self, text, preserve_audio_text=False):
        output_dir = BASE_DIR / "ocr_results"
        output_dir.mkdir(exist_ok=True)
        source_path = str(self.current_ocr_video or self.video_path.get() or "").strip()
        video_stem = Path(source_path).stem or "视频"
        safe_name = re.sub(r'[\\/:*?"<>|]', "", video_stem).strip() or "视频"
        timestamp = time.strftime("%Y%m%d-%H%M%S")
        output_path = output_dir / f"{safe_name}-字幕-{timestamp}.txt"
        suffix = 2
        while output_path.exists():
            output_path = output_dir / f"{safe_name}-字幕-{timestamp}-{suffix}.txt"
            suffix += 1
        if preserve_audio_text and hasattr(self, "clean_subtitle_audio_fusion_text"):
            output_text = "\n".join(
                line
                for line in (
                    self.clean_subtitle_audio_fusion_text(raw_line)
                    for raw_line in str(text or "").splitlines()
                )
                if line
            )
        else:
            output_text = self.build_plain_subtitle_text(self.subtitle_segments, text)
        with open(output_path, "w", encoding="utf-8") as file:
            file.write(output_text)
        return output_path

    def write_auto_export_file(self, file_type, source_name, text):
        output_dir = default_export_directory()
        output_dir.mkdir(parents=True, exist_ok=True)
        ext = file_type.lower()
        safe_name = re.sub(r'[\\/:*?"<>|]', "", source_name).strip() or "字幕"
        timestamp = time.strftime("%Y%m%d-%H%M%S")
        output_path = output_dir / f"{safe_name}-字幕-{timestamp}.{ext}"
        suffix = 2
        while output_path.exists():
            output_path = output_dir / f"{safe_name}-字幕-{timestamp}-{suffix}.{ext}"
            suffix += 1
        with open(output_path, "w", encoding="utf-8-sig" if ext == "ass" else "utf-8") as file:
            file.write(text)
        return output_path

    def center_dialog(self, dialog, width, height):
        self.update_idletasks()
        screen_w = max(self.winfo_screenwidth(), 900)
        screen_h = max(self.winfo_screenheight(), 560)
        width = min(int(width), max(screen_w - 32, 320))
        height = min(int(height), max(screen_h - 72, 280))
        x = self.winfo_rootx() + max((self.winfo_width() - width) // 2, 0)
        y = self.winfo_rooty() + max((self.winfo_height() - height) // 2, 0)
        x = max(0, min(x, max(screen_w - width - 8, 0)))
        y = max(0, min(y, max(screen_h - height - 36, 0)))
        dialog.geometry(f"{width}x{height}+{x}+{y}")

    def make_ocr_dialog(self, title, width=900, height=310):
        dialog = tk.Toplevel(self)
        dialog.title(title)
        dialog.configure(bg="#28273a")
        dialog.transient(self)
        dialog.grab_set()
        dialog.resizable(False, False)
        self.center_dialog(dialog, width, height)
        self.install_window_manager_app_close(dialog)
        return dialog
