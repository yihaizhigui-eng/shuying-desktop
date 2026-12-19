# -*- coding: utf-8 -*-
"""Subtitle video preview status, duration, and task scheduling helpers."""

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



def configure_subtitle_video_preview_status_dependencies(**deps):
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



class SubtitleVideoPreviewStatusMixin:
    def get_video_playback_ratio(self):
        duration = max(float(getattr(self, "video_duration_seconds", 0.0) or 0.0), 0.0)
        if duration <= 0:
            return 0.0
        return max(0.0, min(self.video_current_seconds / duration, 1.0))

    def refresh_video_time_labels(self):
        if hasattr(self, "video_current_label") and self.video_current_label.winfo_exists():
            self.video_current_label.configure(text=self.format_video_time(self.video_current_seconds))
        if hasattr(self, "video_duration_label") and self.video_duration_label.winfo_exists():
            self.video_duration_label.configure(text=self.format_video_time(self.video_duration_seconds))

    def draw_video_play_button(self):
        if not hasattr(self, "video_play_button") or not self.video_play_button.winfo_exists():
            return
        canvas = self.video_play_button
        canvas.delete("all")
        width = max(canvas.winfo_width(), 44)
        height = max(canvas.winfo_height(), 44)
        cx = width / 2
        cy = height / 2
        if self.video_playing or self.video_audio_preparing:
            bar_w = 5
            bar_h = 17
            gap = 4
            canvas.create_rectangle(cx - gap - bar_w, cy - bar_h / 2, cx - gap, cy + bar_h / 2, fill="#ffffff", outline="")
            canvas.create_rectangle(cx + gap, cy - bar_h / 2, cx + gap + bar_w, cy + bar_h / 2, fill="#ffffff", outline="")
        else:
            points = [cx - 5, cy - 10, cx - 5, cy + 10, cx + 11, cy]
            canvas.create_polygon(points, fill="#ffffff", outline="")

    def clear_video_frame_queue(self):
        while True:
            try:
                self.video_frame_queue.get_nowait()
            except queue.Empty:
                break

    def reset_video_player_state(self, clear_duration=True, clear_frame=True):
        self.pause_video_playback(update_button=False)
        if clear_frame:
            self.stop_vlc_player(release_media=True)
        self.cancel_video_seek_frame()
        self.video_current_seconds = 0.0
        self.video_play_offset = 0.0
        self.video_play_started_at = None
        if clear_duration:
            self.video_duration_seconds = 0.0
            self.video_source_width = 0
            self.video_source_height = 0
        if clear_frame:
            self.video_frame_image = None
            self.video_frame_source = ""
            self.video_frame_size = (0, 0)
        self.refresh_video_time_labels()
        self.draw_video_play_button()
        self.draw_subtitle_timeline()

    def cancel_video_seek_frame(self):
        if self.video_seek_frame_job:
            self.after_cancel(self.video_seek_frame_job)
            self.video_seek_frame_job = None
        self.video_seek_frame_generation += 1

    def cancel_auto_anchor_job(self):
        if self.auto_anchor_job:
            self.after_cancel(self.auto_anchor_job)
            self.auto_anchor_job = None

    def schedule_auto_subtitle_anchor_analysis(self):
        self.cancel_auto_anchor_job()
        self.auto_anchor_job = self.after(650, self.start_auto_subtitle_anchor_analysis)

    def start_auto_subtitle_anchor_analysis(self):
        self.auto_anchor_job = None
        video_path = self.video_path.get().strip()
        if not video_path or not Path(video_path).exists():
            return
        if self.subtitle_ocr_process and self.subtitle_ocr_process.poll() is None:
            return
        if not get_subocr_dir() or not get_subocr_runner_path():
            return
        self.start_subocr_direct(anchors_only=True, auto_anchor=True)

    def schedule_video_duration_probe(self):
        source = self.video_path.get().strip()
        self.video_duration_generation += 1
        generation = self.video_duration_generation
        self.video_duration_seconds = 0.0
        self.video_source_width = 0
        self.video_source_height = 0
        self.video_current_seconds = 0.0
        self.refresh_video_time_labels()
        self.draw_subtitle_timeline()
        if not source or not Path(source).exists():
            return
        ffprobe = get_ffprobe_path()
        if not ffprobe:
            return

        def worker():
            duration = 0.0
            source_width = 0
            source_height = 0
            try:
                creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
                result = subprocess.run(
                    [
                        str(ffprobe),
                        "-v",
                        "error",
                        "-select_streams",
                        "v:0",
                        "-show_entries",
                        "format=duration:stream=width,height",
                        "-of",
                        "json",
                        source,
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=creationflags,
                    timeout=12,
                )
                if result.returncode == 0:
                    info = json.loads(result.stdout or "{}")
                    duration = float(info.get("format", {}).get("duration") or 0)
                    streams = info.get("streams", [])
                    if streams:
                        source_width = int(streams[0].get("width") or 0)
                        source_height = int(streams[0].get("height") or 0)
            except Exception:
                duration = 0.0
                source_width = 0
                source_height = 0
            try:
                self.after(0, lambda: self.finish_video_duration_probe(generation, source, duration, source_width, source_height))
            except (RuntimeError, tk.TclError):
                pass

        threading.Thread(target=worker, daemon=True).start()

    def finish_video_duration_probe(self, generation, source, duration, source_width=0, source_height=0):
        if generation != self.video_duration_generation or source != self.video_path.get():
            return
        self.video_duration_seconds = max(float(duration or 0.0), 0.0)
        self.video_source_width = max(int(source_width or 0), 0)
        self.video_source_height = max(int(source_height or 0), 0)
        if self.video_duration_seconds > 0 and self.video_current_seconds > self.video_duration_seconds:
            self.video_current_seconds = self.video_duration_seconds
        self.refresh_video_time_labels()
        self.draw_subtitle_timeline()
        if hasattr(self, "subtitle_drop_area") and self.subtitle_drop_area.winfo_exists():
            self.draw_subtitle_drop_area()

    def sync_video_playhead(self):
        if not self.video_playing or self.video_play_started_at is None:
            return
        if self.video_backend == "vlc" and self.vlc_player is not None:
            try:
                milliseconds = int(self.vlc_player.get_time() or 0)
            except Exception:
                milliseconds = 0
            if milliseconds >= 0:
                self.video_current_seconds = max(milliseconds / 1000.0, 0.0)
            self.refresh_vlc_duration_from_player()
            return
        current = self.video_play_offset + (time.time() - self.video_play_started_at)
        if self.video_duration_seconds > 0:
            current = min(current, self.video_duration_seconds)
        self.video_current_seconds = max(current, 0.0)

    def schedule_video_clock(self):
        if self.video_clock_job:
            self.after_cancel(self.video_clock_job)
        self.video_clock_job = self.after(120, self.update_video_clock)

    def update_video_clock(self):
        self.video_clock_job = None
        if not self.video_playing:
            return
        self.sync_video_playhead()
        self.refresh_video_time_labels()
        self.draw_subtitle_timeline()
        if self.is_vlc_ended() or (self.video_duration_seconds > 0 and self.video_current_seconds >= self.video_duration_seconds):
            self.finish_video_playback_at_end()
            return
        self.schedule_video_clock()
