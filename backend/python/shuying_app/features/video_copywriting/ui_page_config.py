# -*- coding: utf-8 -*-
"""Video copywriting page layout construction and responsiveness."""

from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

from shuying_app.ui.components.drawing import rounded_gradient_rect, rounded_rect
from shuying_app.ui.components.widgets import RoundedTextButton, StyledDropdown

_deps = {}
VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = 20
VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER = ""
VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS = ()
VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = ""



def configure_video_copywriting_ui_page_dependencies(**deps):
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
