# -*- coding: utf-8 -*-
"""Subtitle video preview playback and audio preparation helpers."""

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



def configure_subtitle_video_preview_playback_dependencies(**deps):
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



class SubtitleVideoPreviewPlaybackMixin:
    def stop_video_player_process(self, invalidate=True):
        if invalidate:
            self.video_decode_generation += 1
        process = self.video_player_process
        self.video_player_process = None
        self.terminate_process_tree(process, timeout=0.6)

    def stop_video_audio(self, invalidate=True, cleanup=True):
        if invalidate:
            self.video_audio_generation += 1
        self.video_audio_preparing = False
        process = self.video_audio_process
        self.video_audio_process = None
        self.terminate_process_tree(process, timeout=0.6)
        if winsound is not None:
            try:
                winsound.PlaySound(None, 0)
            except RuntimeError:
                pass
        if cleanup:
            self.cleanup_video_audio_files()

    def cleanup_video_audio_files(self):
        remaining = []
        for path in self.video_audio_files:
            try:
                Path(path).unlink(missing_ok=True)
            except OSError:
                remaining.append(path)
        self.video_audio_files = remaining
        self.video_audio_file = None

    def pause_video_playback(self, update_button=True):
        self.sync_video_playhead()
        self.video_playing = False
        self.video_play_started_at = None
        if self.video_backend == "vlc" and self.vlc_player is not None:
            try:
                self.vlc_player.pause()
            except Exception:
                pass
        else:
            self.stop_video_player_process(invalidate=True)
            self.stop_video_audio(invalidate=True)
        if self.video_clock_job:
            self.after_cancel(self.video_clock_job)
            self.video_clock_job = None
        if update_button:
            self.refresh_video_time_labels()
            self.draw_video_play_button()
            self.draw_subtitle_timeline()

    def toggle_video_playback(self):
        if self.video_playing or self.video_audio_preparing:
            self.pause_video_playback()
            return
        self.start_video_playback()

    def start_video_playback(self):
        source = self.video_path.get().strip()
        if not source:
            messagebox.showinfo("提示", "请先选择或拖入一个视频。")
            return
        if not Path(source).exists():
            messagebox.showerror("视频不存在", "当前视频文件找不到了，请重新选择。")
            return
        if self.video_duration_seconds > 0 and self.video_current_seconds >= self.video_duration_seconds - 0.1:
            self.video_current_seconds = 0.0

        self.stop_video_player_process(invalidate=True)
        self.stop_video_audio(invalidate=True)
        self.cancel_video_seek_frame()
        if self.start_vlc_video_playback(source):
            return
        self.stop_vlc_player(release_media=True)
        self.video_backend = ""
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg:
            messagebox.showerror("播放失败", "内嵌播放器没有启动成功，也没有找到 ffmpeg，暂时无法播放视频。")
            return
        if winsound is not None and os.name == "nt":
            self.prepare_video_audio_and_start(source, ffmpeg, self.video_current_seconds)
            return
        self.start_video_frame_playback(source, ffmpeg)

    def prepare_video_audio_and_start(self, source, ffmpeg, offset_seconds):
        self.video_audio_generation += 1
        generation = self.video_audio_generation
        self.video_audio_preparing = True
        self.draw_video_play_button()
        self.cleanup_video_audio_files()
        audio_dir = Path(tempfile.gettempdir()) / "guigui_movie_audio"
        audio_dir.mkdir(exist_ok=True)
        audio_path = audio_dir / f"preview_audio_{generation}_{int(time.time() * 1000)}.wav"
        self.video_audio_files.append(audio_path)

        def worker():
            ok = False
            process = None
            try:
                command = [
                    str(ffmpeg),
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-threads",
                    str(get_ffmpeg_worker_threads()),
                    "-ss",
                    f"{offset_seconds:.3f}",
                    "-i",
                    source,
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "22050",
                    "-sample_fmt",
                    "s16",
                ]
                if self.video_duration_seconds > 0:
                    remain = max(self.video_duration_seconds - offset_seconds, 0.2)
                    command.extend(["-t", f"{remain:.3f}"])
                command.append(str(audio_path))
                creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
                process = subprocess.Popen(
                    command,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=creationflags,
                )
                self.register_child_process(process, "视频预览音频提取")
                self.video_audio_process = process
                ok = process.wait() == 0 and audio_path.exists() and audio_path.stat().st_size > 44
            except Exception:
                ok = False
                if process and process.poll() is None:
                    self.terminate_process_tree(process, timeout=0.6)
            finally:
                self.unregister_child_process(process)
                if self.video_audio_process is process:
                    self.video_audio_process = None
            try:
                self.after(0, lambda: self.finish_video_audio_prepare(generation, source, ffmpeg, audio_path, ok))
            except (RuntimeError, tk.TclError):
                pass

        threading.Thread(target=worker, daemon=True).start()

    def finish_video_audio_prepare(self, generation, source, ffmpeg, audio_path, ok):
        if generation != self.video_audio_generation or source != self.video_path.get():
            try:
                Path(audio_path).unlink(missing_ok=True)
            except OSError:
                pass
            return
        self.video_audio_preparing = False
        started = self.start_video_frame_playback(source, ffmpeg)
        if started and ok and winsound is not None:
            self.video_audio_file = audio_path
            try:
                winsound.PlaySound(str(audio_path), winsound.SND_FILENAME | winsound.SND_ASYNC)
            except RuntimeError:
                pass
        else:
            try:
                Path(audio_path).unlink(missing_ok=True)
            except OSError:
                pass
        self.draw_video_play_button()

    def finish_video_playback_at_end(self):
        self.video_playing = False
        self.video_play_started_at = None
        if self.video_duration_seconds > 0:
            self.video_current_seconds = self.video_duration_seconds
        if self.video_backend == "vlc":
            self.stop_vlc_player(release_media=False)
        else:
            self.stop_video_player_process(invalidate=True)
            self.stop_video_audio(invalidate=True)
        if self.video_clock_job:
            self.after_cancel(self.video_clock_job)
            self.video_clock_job = None
        self.refresh_video_time_labels()
        self.draw_video_play_button()
        self.draw_subtitle_timeline()
