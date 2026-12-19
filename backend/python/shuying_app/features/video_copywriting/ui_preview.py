# -*- coding: utf-8 -*-
"""Video copywriting video preview generation helpers."""

from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

from shuying_app.services.process_manager import (
    build_background_process_env,
    get_background_process_creationflags,
)
from shuying_app.ui.components.drawing import rounded_gradient_rect, rounded_rect
from shuying_app.ui.components.widgets import RoundedTextButton, StyledDropdown

_deps = {}
VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = 20
VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER = ""
VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS = ()
VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = ""



def configure_video_copywriting_ui_preview_dependencies(**deps):
    global VIDEO_COPYWRITING_CHAT_MEMORY_TURNS, VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER, VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS, VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER
    _deps.update(deps)
    VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = deps.get("VIDEO_COPYWRITING_CHAT_MEMORY_TURNS", VIDEO_COPYWRITING_CHAT_MEMORY_TURNS)
    VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER = deps.get("VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER", VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER)
    VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS = deps.get("VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS", VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS)
    VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = deps.get("VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER", VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting UI dependency not configured: {name}")
    return value


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_icon(*args, **kwargs):
    return _dep("get_icon")(*args, **kwargs)


def iter_ffmpeg_video_input_commands(*args, **kwargs):
    return _dep("iter_ffmpeg_video_input_commands")(*args, **kwargs)


class VideoCopywritingUIPreviewMixin:
    def on_video_copywriting_preview_click(self):
        path = self.video_copywriting_video_path.get().strip()
        if path:
            self.open_video_copywriting_player()
        else:
            self.choose_video_copywriting_video()

    def draw_video_copywriting_preview(self):
        if not hasattr(self, "video_copywriting_preview_canvas") or not self.video_copywriting_preview_canvas.winfo_exists():
            return
        now = time.monotonic()
        if getattr(self, "video_copywriting_running", False):
            last_draw = float(getattr(self, "video_copywriting_preview_last_draw_at", 0.0) or 0.0)
            if now - last_draw < 0.5:
                return
        self.video_copywriting_preview_last_draw_at = now
        canvas = self.video_copywriting_preview_canvas
        canvas.delete("all")
        width = max(canvas.winfo_width(), 120)
        height = max(canvas.winfo_height(), 120)
        canvas.create_rectangle(0, 0, width, height, fill="#08101d", outline="")
        path = self.video_copywriting_video_path.get().strip()
        has_preview = (
            path
            and self.video_copywriting_preview_image is not None
            and self.video_copywriting_preview_source == path
        )
        if has_preview:
            canvas.create_image(width / 2, height / 2, image=self.video_copywriting_preview_image)
            overlay_w = 78
            overlay_h = 58
            x1 = (width - overlay_w) / 2
            y1 = (height - overlay_h) / 2
            rounded_rect(canvas, x1, y1, x1 + overlay_w, y1 + overlay_h, 12, "#07101c", "#43d5ff", 1)
            canvas.create_polygon(
                width / 2 - 7,
                height / 2 - 13,
                width / 2 - 7,
                height / 2 + 13,
                width / 2 + 15,
                height / 2,
                fill="#43d5ff",
                outline="#43d5ff",
            )
            rounded_rect(canvas, 10, height - 34, width - 10, height - 10, 8, "#07101c", None)
            canvas.create_text(
                20,
                height - 22,
                text="点击预览视频",
                fill="#dbe8f7",
                font=("Microsoft YaHei UI", 9, "bold"),
                anchor="w",
            )
            canvas.create_rectangle(0, 0, width - 1, height - 1, outline="#2b405e")
            return
        icon = get_icon("video", "white", 24)
        if icon:
            canvas.create_image(width / 2, height / 2 - 30, image=icon)
        title = "点击预览视频" if path else "点击选择视频"
        subtitle = Path(path).name if path else "支持 MP4、MKV、MOV、AVI"
        canvas.create_text(width / 2, height / 2 + 14, text=title, fill="#dbe8f7", font=("Microsoft YaHei UI", 13, "bold"))
        canvas.create_text(width / 2, height / 2 + 40, text=subtitle, fill="#748399", font=("Microsoft YaHei UI", 9), width=max(width - 36, 120))
        canvas.create_rectangle(0, 0, width - 1, height - 1, outline="#2b405e")

    def generate_video_copywriting_preview(self, source):
        source = str(source or "").strip()
        if not source or not Path(source).exists():
            return
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg:
            self.video_copywriting_preview_image = None
            self.video_copywriting_preview_source = ""
            self.draw_video_copywriting_preview()
            return
        self.video_copywriting_preview_generation += 1
        generation = self.video_copywriting_preview_generation
        width = max(self.video_copywriting_preview_canvas.winfo_width(), 286) if hasattr(self, "video_copywriting_preview_canvas") else 286
        height = max(self.video_copywriting_preview_canvas.winfo_height(), 184) if hasattr(self, "video_copywriting_preview_canvas") else 184
        output_path = Path(tempfile.gettempdir()) / f"video_copywriting_preview_{generation}_{int(time.time() * 1000)}.png"

        def worker():
            ok = False
            try:
                vf = f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0x08101d"
                creationflags = get_background_process_creationflags()
                for base_command in iter_ffmpeg_video_input_commands(
                    ffmpeg,
                    source,
                    ["-y", "-hide_banner", "-loglevel", "error", "-ss", "00:00:01"],
                ):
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
                        env=build_background_process_env(thread_budget=1),
                        timeout=18,
                    )
                    ok = result.returncode == 0 and output_path.exists()
                    if ok:
                        break
            except Exception:
                ok = False
            try:
                self.after(0, lambda: self.finish_video_copywriting_preview(generation, source, output_path, ok))
            except (RuntimeError, tk.TclError):
                pass

        threading.Thread(target=worker, daemon=True).start()

    def finish_video_copywriting_preview(self, generation, source, output_path, ok):
        if generation != self.video_copywriting_preview_generation or source != self.video_copywriting_video_path.get():
            return
        if ok:
            try:
                self.video_copywriting_preview_image = tk.PhotoImage(file=str(output_path))
                self.video_copywriting_preview_source = source
            except tk.TclError:
                self.video_copywriting_preview_image = None
                self.video_copywriting_preview_source = ""
        self.draw_video_copywriting_preview()
