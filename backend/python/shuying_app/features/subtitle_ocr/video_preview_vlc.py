# -*- coding: utf-8 -*-
"""Subtitle video preview VLC backend helpers."""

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



def configure_subtitle_video_preview_vlc_dependencies(**deps):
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



class SubtitleVideoPreviewVlcMixin:
    def is_vlc_display_active(self):
        return (
            self.video_backend == "vlc"
            and self.vlc_player is not None
            and self.vlc_video_source
            and self.vlc_video_source == self.video_path.get()
        )

    def ensure_vlc_player(self):
        if self.vlc_player is not None:
            return True
        self.vlc_module = load_vlc_module()
        if self.vlc_module is None:
            self.vlc_last_error = get_vlc_import_error() or "VLC runtime not available"
            return False
        try:
            if self.vlc_instance is None:
                self.vlc_instance = self.vlc_module.Instance(
                    "--no-video-title-show",
                    "--no-sub-autodetect-file",
                    "--no-spu",
                    "--quiet",
                    "--avcodec-hw=any",
                    "--drop-late-frames",
                    "--skip-frames",
                )
            if self.vlc_instance is None:
                self.vlc_last_error = "VLC instance could not be created"
                return False
            self.vlc_player = self.vlc_instance.media_player_new()
            self.vlc_ready = self.vlc_player is not None
            if not self.vlc_ready:
                self.vlc_last_error = "VLC player could not be created"
            return self.vlc_ready
        except Exception as error:
            self.vlc_last_error = str(error)
            self.vlc_player = None
            self.vlc_ready = False
            return False

    def bind_vlc_video_window(self):
        if not self.vlc_player or not hasattr(self, "subtitle_drop_area") or not self.subtitle_drop_area.winfo_exists():
            return False
        try:
            self.subtitle_drop_area.update_idletasks()
            handle = self.subtitle_drop_area.winfo_id()
            if os.name == "nt" and hasattr(self.vlc_player, "set_hwnd"):
                self.vlc_player.set_hwnd(handle)
            elif sys.platform == "darwin" and hasattr(self.vlc_player, "set_nsobject"):
                self.vlc_player.set_nsobject(handle)
            elif hasattr(self.vlc_player, "set_xwindow"):
                self.vlc_player.set_xwindow(handle)
            else:
                return False
            return True
        except Exception as error:
            self.vlc_last_error = str(error)
            return False

    def configure_vlc_media(self, source):
        if not self.vlc_instance or not self.vlc_player:
            return False
        if self.vlc_video_source == source and self.vlc_media is not None:
            return True
        try:
            self.vlc_player.stop()
        except Exception:
            pass
        try:
            media = self.vlc_instance.media_new_path(source)
        except Exception:
            try:
                media = self.vlc_instance.media_new(source)
            except Exception as error:
                self.vlc_last_error = str(error)
                return False
        if media is None:
            self.vlc_last_error = "VLC media could not be created"
            return False
        try:
            media.add_option(":no-video-title-show")
            media.add_option(":no-sub-autodetect-file")
            media.add_option(":no-spu")
            media.add_option(":input-fast-seek")
        except Exception:
            pass
        try:
            self.vlc_player.set_media(media)
        except Exception as error:
            self.vlc_last_error = str(error)
            return False
        self.vlc_media = media
        self.vlc_video_source = source
        return True

    def stop_vlc_player(self, release_media=False):
        player = self.vlc_player
        if player is not None:
            try:
                player.stop()
            except Exception:
                pass
        if release_media:
            self.vlc_video_source = ""
            self.vlc_media = None
            if self.video_backend == "vlc":
                self.video_backend = ""

    def release_vlc_player(self):
        player = self.vlc_player
        self.vlc_player = None
        self.vlc_media = None
        self.vlc_video_source = ""
        self.vlc_ready = False
        self.video_backend = "" if self.video_backend == "vlc" else self.video_backend
        if player is not None:
            try:
                player.stop()
            except Exception:
                pass
            try:
                player.release()
            except Exception:
                pass
        if self.vlc_instance is not None:
            try:
                self.vlc_instance.release()
            except Exception:
                pass
            self.vlc_instance = None

    def seek_vlc_player(self, seconds):
        if not self.vlc_player or self.vlc_video_source != self.video_path.get():
            return False
        seconds = max(float(seconds or 0.0), 0.0)
        try:
            result = self.vlc_player.set_time(int(seconds * 1000))
            if result == -1 and self.video_duration_seconds > 0:
                ratio = max(0.0, min(seconds / self.video_duration_seconds, 1.0))
                self.vlc_player.set_position(ratio)
            return True
        except Exception:
            return False

    def refresh_vlc_duration_from_player(self):
        if not self.vlc_player or self.vlc_video_source != self.video_path.get():
            return
        try:
            length = int(self.vlc_player.get_length() or 0)
        except Exception:
            length = 0
        if length > 0:
            duration = length / 1000.0
            if abs(duration - self.video_duration_seconds) > 0.2:
                self.video_duration_seconds = duration
                self.refresh_video_time_labels()
                self.draw_subtitle_timeline()

    def is_vlc_ended(self):
        if not self.vlc_module or not self.vlc_player:
            return False
        try:
            return self.vlc_player.get_state() == self.vlc_module.State.Ended
        except Exception:
            return False

    def start_vlc_video_playback(self, source):
        if not self.ensure_vlc_player():
            return False
        if not self.bind_vlc_video_window():
            return False
        if not self.configure_vlc_media(source):
            return False
        try:
            self.video_backend = "vlc"
            self.video_playing = True
            self.video_play_started_at = time.time()
            self.video_play_offset = self.video_current_seconds
            self.draw_subtitle_drop_area()
            result = self.vlc_player.play()
            if result == -1:
                raise RuntimeError("VLC play returned -1")
            self.disable_subtitle_vlc_subtitles()
            self.after(220, self.disable_subtitle_vlc_subtitles)
            self.after(650, self.disable_subtitle_vlc_subtitles)
            start_at = self.video_current_seconds
            self.after(120, lambda: self.seek_vlc_player(start_at))
            self.after(350, self.refresh_vlc_duration_from_player)
            self.draw_video_play_button()
            self.refresh_video_time_labels()
            self.draw_subtitle_timeline()
            self.schedule_video_clock()
            return True
        except Exception as error:
            self.vlc_last_error = str(error)
            self.video_playing = False
            self.video_play_started_at = None
            self.video_backend = ""
            try:
                self.vlc_player.stop()
            except Exception:
                pass
            return False

    def disable_subtitle_vlc_subtitles(self):
        player = getattr(self, "vlc_player", None)
        if player is None:
            return
        for method_name in ("video_set_spu", "set_spu"):
            method = getattr(player, method_name, None)
            if method is None:
                continue
            try:
                method(-1)
            except Exception:
                pass
