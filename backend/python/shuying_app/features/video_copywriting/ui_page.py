# -*- coding: utf-8 -*-
"""Video copywriting page layout construction and responsiveness."""

from __future__ import annotations

import tkinter as tk

from .ui_page_config import (
    VIDEO_COPYWRITING_CHAT_MEMORY_TURNS,
    VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER,
    VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS,
    VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER,
    _dep,
    configure_video_copywriting_ui_page_dependencies,
    get_ffmpeg_path,
    get_icon,
    iter_ffmpeg_video_input_commands,
)
from .ui_page_left import VideoCopywritingUILeftMixin
from .ui_page_responsive import VideoCopywritingUIResponsiveMixin
from .ui_page_right import VideoCopywritingUIRightMixin


class VideoCopywritingUIPageMixin(
    VideoCopywritingUIResponsiveMixin,
    VideoCopywritingUILeftMixin,
    VideoCopywritingUIRightMixin,
):
    def _build_video_copywriting_page(self, parent):
        shell = tk.Frame(parent, bg=self.colors["app"])
        self.video_copywriting_shell = shell
        shell.grid(row=0, column=0, sticky="nsew", padx=0, pady=0)
        parent.rowconfigure(0, weight=1)
        parent.columnconfigure(0, weight=1)
        shell.columnconfigure(0, weight=0, minsize=322)
        shell.columnconfigure(1, weight=1, minsize=420)
        shell.rowconfigure(0, weight=1)

        self.build_video_copywriting_left_panel(shell)
        self.build_video_copywriting_right_panel(shell)
        self.refresh_video_copywriting_video_state()
        self.render_video_copywriting_messages()


__all__ = [
    "VideoCopywritingUIPageMixin",
    "configure_video_copywriting_ui_page_dependencies",
]
