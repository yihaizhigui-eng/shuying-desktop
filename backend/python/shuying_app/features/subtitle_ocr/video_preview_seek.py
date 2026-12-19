# -*- coding: utf-8 -*-
"""Subtitle video preview timeline seek and still-frame helpers."""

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



def configure_subtitle_video_preview_seek_dependencies(**deps):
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



class SubtitleVideoPreviewSeekMixin:
    def timeline_event_to_seconds(self, event):
        if self.video_duration_seconds <= 0:
            return 0.0
        width = max(self.subtitle_timeline.winfo_width(), 20)
        ratio = max(0.0, min((event.x - 8) / max(width - 16, 1), 1.0))
        return self.video_duration_seconds * ratio

    def begin_video_timeline_seek(self, event):
        if self.video_duration_seconds <= 0:
            return "break"
        self.video_timeline_dragging = True
        self.video_resume_after_timeline_drag = bool(self.video_playing or self.video_audio_preparing)
        self.pause_video_playback(update_button=False)
        self.set_video_seek_position(self.timeline_event_to_seconds(event), request_frame=True, immediate_frame=False)
        return "break"

    def drag_video_timeline_seek(self, event):
        if self.video_duration_seconds <= 0:
            return "break"
        self.set_video_seek_position(self.timeline_event_to_seconds(event), request_frame=True, immediate_frame=False)
        return "break"

    def end_video_timeline_seek(self, event):
        if self.video_duration_seconds <= 0:
            return "break"
        should_resume = self.video_resume_after_timeline_drag
        self.video_timeline_dragging = False
        self.video_resume_after_timeline_drag = False
        self.set_video_seek_position(self.timeline_event_to_seconds(event), request_frame=not should_resume, immediate_frame=True)
        if should_resume:
            self.cancel_video_seek_frame()
            self.start_video_playback()
        return "break"

    def seek_video_from_timeline(self, event):
        self.begin_video_timeline_seek(event)
        return "break"

    def set_video_seek_position(self, seconds, request_frame=True, immediate_frame=False):
        duration = max(self.video_duration_seconds, 0.0)
        if duration > 0:
            seconds = max(0.0, min(seconds, duration))
        else:
            seconds = max(0.0, seconds)
        self.video_current_seconds = seconds
        self.video_play_offset = seconds
        self.video_play_started_at = None
        self.refresh_video_time_labels()
        self.draw_subtitle_timeline()
        if hasattr(self, "subtitle_drop_area") and self.subtitle_drop_area.winfo_exists():
            self.draw_subtitle_drop_area()
        if self.seek_vlc_player(seconds):
            request_frame = False
        if request_frame:
            self.request_video_seek_frame(seconds, immediate=immediate_frame)

    def seek_video_to(self, seconds):
        if not self.video_path.get():
            return
        was_playing = self.video_playing or self.video_audio_preparing
        self.pause_video_playback(update_button=False)
        self.set_video_seek_position(seconds, request_frame=not was_playing, immediate_frame=True)
        if was_playing:
            self.start_video_playback()
        else:
            self.draw_video_play_button()

    def skip_video_playback(self, delta):
        if not self.video_path.get():
            return
        self.seek_video_to(self.video_current_seconds + delta)

    def request_video_seek_frame(self, seconds=None, immediate=False):
        if not self.video_path.get():
            return
        if self.video_seek_frame_job:
            self.after_cancel(self.video_seek_frame_job)
            self.video_seek_frame_job = None
        self.video_seek_frame_generation += 1
        generation = self.video_seek_frame_generation
        seconds = self.video_current_seconds if seconds is None else float(seconds)
        delay = 0 if immediate else 110
        self.video_seek_frame_job = self.after(delay, lambda: self.generate_video_seek_frame(generation, seconds))

    def generate_video_seek_frame(self, generation, seconds):
        self.video_seek_frame_job = None
        if generation != self.video_seek_frame_generation:
            return
        source = self.video_path.get().strip()
        if not source or not Path(source).exists():
            return
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg:
            return
        width, height = self.get_subtitle_video_frame_size()

        def worker():
            frame = None
            try:
                vf = f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0x25243e,format=rgb24"
                creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
                for base_command in iter_ffmpeg_video_input_commands(
                    ffmpeg,
                    source,
                    [
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-ss",
                        f"{seconds:.3f}",
                    ],
                ):
                    result = subprocess.run(
                        [
                            *base_command,
                            "-frames:v",
                            "1",
                            "-vf",
                            vf,
                            "-f",
                            "rawvideo",
                            "-pix_fmt",
                            "rgb24",
                            "-",
                        ],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.DEVNULL,
                        creationflags=creationflags,
                        timeout=15,
                    )
                    if result.returncode == 0 and len(result.stdout) >= width * height * 3:
                        frame = result.stdout
                        break
            except Exception:
                frame = None
            try:
                self.after(0, lambda: self.finish_video_seek_frame(generation, source, (width, height), frame))
            except (RuntimeError, tk.TclError):
                pass

        threading.Thread(target=worker, daemon=True).start()

    def finish_video_seek_frame(self, generation, source, size, frame):
        if generation != self.video_seek_frame_generation or source != self.video_path.get() or not frame:
            return
        try:
            image = self.photo_from_rgb_frame(frame, size)
            if image is None:
                return
            self.video_frame_image = image
            self.video_frame_source = source
            self.video_frame_size = size
        except tk.TclError:
            return
        if hasattr(self, "subtitle_drop_area") and self.subtitle_drop_area.winfo_exists():
            self.draw_subtitle_drop_area()
