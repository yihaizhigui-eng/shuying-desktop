# -*- coding: utf-8 -*-
"""Video copywriting chat scrollbar and message rendering."""

from __future__ import annotations

import re
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox

from shuying_app.ui.components.drawing import rounded_rect
from shuying_app.ui.components.widgets import RoundedTextButton, StyledDropdown

_deps = {}
BUCKET_PROXY_REGION_OPTIONS = ()
JIYING_COMMENTARY_STYLES = ()
JIYING_DEFAULT_STYLE_ID = ""
JIYING_STYLE_ASSET_ROOT = Path(".")
JIYING_STYLE_IMAGE_DIR = Path(".")
VOLCENGINE_STORAGE_CONSOLE_URL = ""


def configure_style_ui_chat_dependencies(**deps):
    global BUCKET_PROXY_REGION_OPTIONS, JIYING_COMMENTARY_STYLES, JIYING_DEFAULT_STYLE_ID, JIYING_STYLE_ASSET_ROOT, JIYING_STYLE_IMAGE_DIR, VOLCENGINE_STORAGE_CONSOLE_URL
    _deps.update(deps)
    BUCKET_PROXY_REGION_OPTIONS = deps.get("BUCKET_PROXY_REGION_OPTIONS", BUCKET_PROXY_REGION_OPTIONS)
    JIYING_COMMENTARY_STYLES = deps.get("JIYING_COMMENTARY_STYLES", JIYING_COMMENTARY_STYLES)
    JIYING_DEFAULT_STYLE_ID = deps.get("JIYING_DEFAULT_STYLE_ID", JIYING_DEFAULT_STYLE_ID)
    JIYING_STYLE_ASSET_ROOT = deps.get("JIYING_STYLE_ASSET_ROOT", JIYING_STYLE_ASSET_ROOT)
    JIYING_STYLE_IMAGE_DIR = deps.get("JIYING_STYLE_IMAGE_DIR", JIYING_STYLE_IMAGE_DIR)
    VOLCENGINE_STORAGE_CONSOLE_URL = deps.get("VOLCENGINE_STORAGE_CONSOLE_URL", VOLCENGINE_STORAGE_CONSOLE_URL)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting style UI dependency not configured: {name}")
    return value



def load_bucket_proxy_settings(*args, **kwargs):
    return _dep("load_bucket_proxy_settings")(*args, **kwargs)


def normalize_bucket_proxy_settings(*args, **kwargs):
    return _dep("normalize_bucket_proxy_settings")(*args, **kwargs)


def save_bucket_proxy_settings(*args, **kwargs):
    return _dep("save_bucket_proxy_settings")(*args, **kwargs)


class VideoCopywritingStyleUIChatMixin:
    def update_video_copywriting_chat_scrollbar(self, first, last):
        self.video_copywriting_chat_scroll_first = float(first)
        self.video_copywriting_chat_scroll_last = float(last)
        self.schedule_video_copywriting_chat_scrollbar_draw()

    def schedule_video_copywriting_chat_scrollbar_draw(self, delay=80):
        if not hasattr(self, "video_copywriting_chat_scrollbar") or not self.video_copywriting_chat_scrollbar.winfo_exists():
            return
        if getattr(self, "video_copywriting_chat_scrollbar_draw_job", None):
            return
        try:
            self.video_copywriting_chat_scrollbar_draw_job = self.after(
                max(int(delay or 80), 40),
                self.run_video_copywriting_chat_scrollbar_draw,
            )
        except tk.TclError:
            self.video_copywriting_chat_scrollbar_draw_job = None

    def run_video_copywriting_chat_scrollbar_draw(self):
        self.video_copywriting_chat_scrollbar_draw_job = None
        self.draw_video_copywriting_chat_scrollbar()

    def get_video_copywriting_chat_scrollbar_geometry(self):
        if not hasattr(self, "video_copywriting_chat_scrollbar") or not self.video_copywriting_chat_scrollbar.winfo_exists():
            return 0, 0, 0
        height = max(self.video_copywriting_chat_scrollbar.winfo_height(), 1)
        first = max(0.0, min(getattr(self, "video_copywriting_chat_scroll_first", 0.0), 1.0))
        last = max(first, min(getattr(self, "video_copywriting_chat_scroll_last", 1.0), 1.0))
        visible = max(last - first, 0.02)
        thumb_h = max(int(height * visible), 34)
        thumb_h = min(thumb_h, height)
        if thumb_h >= height:
            y1 = 0
        else:
            y1 = int(first / max(1.0 - visible, 0.001) * (height - thumb_h))
        y1 = max(0, min(y1, height - thumb_h))
        return y1, y1 + thumb_h, thumb_h

    def draw_video_copywriting_chat_scrollbar(self):
        if not hasattr(self, "video_copywriting_chat_scrollbar") or not self.video_copywriting_chat_scrollbar.winfo_exists():
            return
        canvas = self.video_copywriting_chat_scrollbar
        canvas.delete("all")
        if hasattr(self, "video_copywriting_chat_box") and self.video_copywriting_chat_box.winfo_exists():
            first, last = self.video_copywriting_chat_box.yview()
            self.video_copywriting_chat_scroll_first = first
            self.video_copywriting_chat_scroll_last = last
        else:
            first = getattr(self, "video_copywriting_chat_scroll_first", 0.0)
            last = getattr(self, "video_copywriting_chat_scroll_last", 1.0)
        if last - first >= 0.999:
            return
        width = max(canvas.winfo_width(), 8)
        y1, y2, _thumb_h = self.get_video_copywriting_chat_scrollbar_geometry()
        rounded_rect(canvas, width - 7, y1 + 2, width - 2, y2 - 2, 3, "#c9d3e1", None)

    def on_video_copywriting_chat_scrollbar_click(self, event):
        y1, _y2, thumb_h = self.get_video_copywriting_chat_scrollbar_geometry()
        self.video_copywriting_chat_scroll_drag_offset = max(0, min(event.y - y1, thumb_h))
        self.move_video_copywriting_chat_scrollbar_thumb(event.y - self.video_copywriting_chat_scroll_drag_offset)
        return "break"

    def on_video_copywriting_chat_scrollbar_drag(self, event):
        self.move_video_copywriting_chat_scrollbar_thumb(event.y - getattr(self, "video_copywriting_chat_scroll_drag_offset", 0))
        return "break"

    def move_video_copywriting_chat_scrollbar_thumb(self, thumb_top):
        if not hasattr(self, "video_copywriting_chat_box") or not self.video_copywriting_chat_box.winfo_exists():
            return
        height = max(self.video_copywriting_chat_scrollbar.winfo_height(), 1)
        first = max(0.0, min(getattr(self, "video_copywriting_chat_scroll_first", 0.0), 1.0))
        last = max(first, min(getattr(self, "video_copywriting_chat_scroll_last", 1.0), 1.0))
        visible = max(last - first, 0.02)
        thumb_h = max(int(height * visible), 34)
        thumb_h = min(thumb_h, height)
        travel = max(height - thumb_h, 1)
        fraction = max(0.0, min(thumb_top / travel, 1.0)) * max(1.0 - visible, 0.0)
        self.video_copywriting_chat_box.yview_moveto(fraction)
        self.draw_video_copywriting_chat_scrollbar()

    def render_video_copywriting_messages(self):
        if not hasattr(self, "video_copywriting_chat_box") or not self.video_copywriting_chat_box.winfo_exists():
            return
        if hasattr(self, "cancel_video_copywriting_stream_delta_flush"):
            self.cancel_video_copywriting_stream_delta_flush()
        box = self.video_copywriting_chat_box
        box.configure(state=tk.NORMAL)
        box.delete("1.0", tk.END)
        if not self.video_copywriting_messages:
            if str(getattr(self, "video_copywriting_last_result", "") or "").strip():
                if getattr(self, "video_copywriting_progress_pending_final", False):
                    box.insert(tk.END, "正在完成最后整理，请稍候。\n")
                else:
                    box.insert(tk.END, "识别已完成，可以开始对话写文案。\n")
            else:
                box.insert(tk.END, "")
        else:
            display_messages = [
                message
                for message in self.video_copywriting_messages
                if not (message.get("role") == "assistant_pending" and not str(message.get("content", "") or "").strip())
            ]
            for index, message in enumerate(display_messages):
                role = message.get("role", "")
                label = "你" if role == "user" else "视频识别文案助手"
                if role == "system":
                    label = "识别结果"
                elif role == "assistant_pending":
                    label = "视频识别文案助手"
                content = message.get("display_content", message.get("content", "")).strip()
                box.insert(tk.END, f"{label}\n", ("label",))
                tag = ("pending",) if role == "assistant_pending" else ()
                box.insert(tk.END, f"{content}\n", tag)
                if index < len(display_messages) - 1:
                    box.insert(tk.END, "\n")
        box.tag_configure("label", foreground="#43d5ff", font=("Microsoft YaHei UI", 10, "bold"))
        box.tag_configure("pending", foreground="#ffd863")
        box.configure(state=tk.DISABLED)
        box.see(tk.END)
        self.schedule_video_copywriting_chat_scrollbar_draw()
