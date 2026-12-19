# -*- coding: utf-8 -*-
"""Subtitle video preview static thumbnail generation helpers."""

from __future__ import annotations

import hashlib
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

try:
    import winsound
except ImportError:
    winsound = None

_deps = {}
BASE_DIR = Path.cwd()



def configure_subtitle_video_preview_static_dependencies(**deps):
    global BASE_DIR
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle OCR video preview dependency not configured: {name}")
    return value


def build_ffmpeg_video_input_command(*args, **kwargs):
    return _dep("build_ffmpeg_video_input_command")(*args, **kwargs)


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_ffmpeg_worker_threads(*args, **kwargs):
    return _dep("get_ffmpeg_worker_threads")(*args, **kwargs)


def get_ffprobe_path(*args, **kwargs):
    return _dep("get_ffprobe_path")(*args, **kwargs)


def get_subocr_dir(*args, **kwargs):
    return _dep("get_subocr_dir")(*args, **kwargs)


def get_subocr_runner_path(*args, **kwargs):
    return _dep("get_subocr_runner_path")(*args, **kwargs)


def get_vlc_import_error():
    getter = _deps.get("get_vlc_import_error")
    if getter is None:
        return ""
    return getter()


def iter_ffmpeg_video_input_commands(*args, **kwargs):
    return _dep("iter_ffmpeg_video_input_commands")(*args, **kwargs)


def load_vlc_module(*args, **kwargs):
    return _dep("load_vlc_module")(*args, **kwargs)



class SubtitleVideoPreviewStaticMixin:
    def schedule_subtitle_preview(self):
        if not self.video_path.get() or not hasattr(self, "subtitle_drop_area") or not self.subtitle_drop_area.winfo_exists():
            return
        if self.subtitle_preview_job:
            self.after_cancel(self.subtitle_preview_job)
        self.subtitle_preview_job = self.after(180, self.generate_subtitle_preview)

    def generate_subtitle_preview(self):
        self.subtitle_preview_job = None
        if not self.video_path.get() or not hasattr(self, "subtitle_drop_area") or not self.subtitle_drop_area.winfo_exists():
            return
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg:
            self.set_subtitle_ocr_status("未找到 ffmpeg，无法生成视频封面", failed=True)
            return
        canvas = self.subtitle_drop_area
        width = max(canvas.winfo_width() - 4, 160)
        height = max(canvas.winfo_height() - 4, 120)
        source = self.video_path.get()
        size = (width, height)
        if self.subtitle_preview_image is not None and self.subtitle_preview_source == source and self.subtitle_preview_size == size:
            return

        self.subtitle_preview_generation += 1
        generation = self.subtitle_preview_generation
        preview_dir = BASE_DIR / "ocr_previews"
        preview_dir.mkdir(exist_ok=True)
        try:
            mtime = Path(source).stat().st_mtime
        except OSError:
            mtime = time.time()
        digest = hashlib.md5(f"{source}|{mtime}|{width}x{height}".encode("utf-8", errors="ignore")).hexdigest()[:16]
        output_path = preview_dir / f"{digest}.png"
        if output_path.exists():
            self.finish_subtitle_preview(generation, source, size, output_path, True)
            return

        def worker():
            ok = False
            try:
                vf = f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0x25243e"
                creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
                for base_command in iter_ffmpeg_video_input_commands(ffmpeg, source, ["-y", "-ss", "00:00:01"]):
                    result = subprocess.run(
                        [
                            *base_command,
                            "-frames:v",
                            "1",
                            "-vf",
                            vf,
                            str(output_path),
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=creationflags,
                        timeout=30,
                    )
                    ok = result.returncode == 0 and output_path.exists()
                    if ok:
                        break
            except Exception:
                ok = False
            try:
                self.after(0, lambda: self.finish_subtitle_preview(generation, source, size, output_path, ok))
            except (RuntimeError, tk.TclError):
                pass

        threading.Thread(target=worker, daemon=True).start()

    def finish_subtitle_preview(self, generation, source, size, output_path, ok):
        if generation != self.subtitle_preview_generation or source != self.video_path.get():
            return
        if ok:
            try:
                self.subtitle_preview_image = tk.PhotoImage(file=str(output_path))
                self.subtitle_preview_source = source
                self.subtitle_preview_size = size
            except tk.TclError:
                self.subtitle_preview_image = None
                self.subtitle_preview_source = ""
                self.subtitle_preview_size = (0, 0)
        if hasattr(self, "subtitle_drop_area") and self.subtitle_drop_area.winfo_exists():
            self.draw_subtitle_drop_area()
