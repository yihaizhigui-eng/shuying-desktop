# -*- coding: utf-8 -*-
"""Subtitle video preview ffmpeg frame playback helpers."""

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



def configure_subtitle_video_preview_frames_dependencies(**deps):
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



class SubtitleVideoPreviewFramesMixin:
    def start_video_frame_playback(self, source, ffmpeg):
        self.clear_video_frame_queue()
        width, height = self.get_subtitle_video_frame_size()
        self.video_decode_generation += 1
        generation = self.video_decode_generation
        self.video_backend = "ffmpeg"
        self.video_playing = True
        self.video_play_started_at = time.time()
        self.video_play_offset = self.video_current_seconds
        self.video_frame_source = source
        self.video_frame_size = (width, height)
        self.draw_video_play_button()
        self.refresh_video_time_labels()
        self.draw_subtitle_timeline()

        vf = f"fps=12,scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0x25243e,format=rgb24"
        command = [
            *build_ffmpeg_video_input_command(
                ffmpeg,
                source,
                [
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-ss",
                    f"{self.video_current_seconds:.3f}",
                    "-re",
                ],
            ),
            "-an",
            "-vf",
            vf,
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ]
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        try:
            self.video_player_process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
            self.register_child_process(self.video_player_process, "视频预览播放器")
        except OSError as error:
            self.video_playing = False
            self.video_play_started_at = None
            self.draw_video_play_button()
            messagebox.showerror("播放失败", f"视频无法播放：\n{error}")
            return False

        threading.Thread(target=self._read_video_player_output, args=(self.video_player_process, generation, width, height), daemon=True).start()
        self.after(30, self._drain_video_frame_queue)
        self.schedule_video_clock()
        return True

    def _read_video_player_output(self, process, generation, width, height):
        frame_size = max(width * height * 3, 1)
        try:
            while True:
                frame = process.stdout.read(frame_size) if process.stdout else b""
                if not frame or len(frame) < frame_size:
                    break
                self.enqueue_video_frame(generation, frame, (width, height))
        except Exception:
            pass
        finally:
            if generation == self.video_decode_generation:
                self.enqueue_video_frame(generation, None, (width, height))
            self.unregister_child_process(process)

    def enqueue_video_frame(self, generation, frame, size):
        item = (generation, frame, size)
        while True:
            try:
                self.video_frame_queue.put_nowait(item)
                return
            except queue.Full:
                try:
                    self.video_frame_queue.get_nowait()
                except queue.Empty:
                    return

    def photo_from_rgb_frame(self, frame, size):
        width, height = size
        expected = max(width * height * 3, 1)
        if not frame or len(frame) < expected:
            return None
        ppm = f"P6\n{width} {height}\n255\n".encode("ascii") + frame[:expected]
        return tk.PhotoImage(data=ppm, format="PPM")

    def extract_png_frame(self, buffer):
        signature = b"\x89PNG\r\n\x1a\n"
        start = buffer.find(signature)
        if start < 0:
            keep = len(signature) - 1
            if len(buffer) > keep:
                del buffer[:-keep]
            return None
        if start > 0:
            del buffer[:start]
        offset = len(signature)
        while True:
            if len(buffer) < offset + 8:
                return None
            length = int.from_bytes(buffer[offset : offset + 4], "big")
            chunk_type = bytes(buffer[offset + 4 : offset + 8])
            end = offset + 8 + length + 4
            if len(buffer) < end:
                return None
            offset = end
            if chunk_type == b"IEND":
                frame = bytes(buffer[:offset])
                del buffer[:offset]
                return frame

    def _drain_video_frame_queue(self):
        if not hasattr(self, "subtitle_drop_area") or not self.subtitle_drop_area.winfo_exists():
            return
        saw_end = False
        latest_frame = None
        latest_size = None
        while True:
            try:
                generation, frame, size = self.video_frame_queue.get_nowait()
            except queue.Empty:
                break
            if generation != self.video_decode_generation:
                continue
            if frame is None:
                saw_end = True
                continue
            latest_frame = frame
            latest_size = size

        if latest_frame is not None and latest_size is not None:
            try:
                image = self.photo_from_rgb_frame(latest_frame, latest_size)
            except tk.TclError:
                image = None
            if image is not None:
                self.video_frame_image = image
                self.video_frame_source = self.video_path.get()
                self.video_frame_size = latest_size
                self.draw_subtitle_drop_area()
        if saw_end:
            if self.video_playing:
                self.finish_video_playback_at_end()
            return
        if self.video_playing or self.video_player_process is not None:
            self.after(45, self._drain_video_frame_queue)
