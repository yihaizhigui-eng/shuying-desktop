# -*- coding: utf-8 -*-
"""Subtitle OCR quick start actions."""

from __future__ import annotations

import os
import re
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from shuying_app.ui.components.widgets import OcrPillButton, StyledDropdown

_deps = {}


def configure_subtitle_input_quick_actions_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle OCR input/settings dependency not configured: {name}")
    return value


def get_tkinterdnd_module(*args, **kwargs):
    return _dep("get_tkinterdnd_module")(*args, **kwargs)


class SubtitleInputQuickActionsMixin:
        def start_subocr_anchor_analysis(self):
            self.start_subocr_direct(anchors_only=True)

        def start_subocr_with_dialogue_marking(self):
            selected_model, message = self.validate_subtitle_dialogue_export_ai_config()
            if message:
                messagebox.showinfo("提示", message)
                return
            self.start_subocr_direct(auto_dialogue=True)
