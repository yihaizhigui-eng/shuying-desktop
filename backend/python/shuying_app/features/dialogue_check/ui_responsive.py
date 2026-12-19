# -*- coding: utf-8 -*-
"""Dialogue check responsive page layout hooks."""

from __future__ import annotations

import math
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

from shuying_app.ui.components.widgets import RoundedPanel, RoundedTextButton, StepLineBadge, StyledDropdown, get_icon, rounded_gradient_rect, rounded_rect


class DialogueCheckUIResponsiveMixin:
    def apply_wash_responsive(self, width):
        if not hasattr(self, "wash_work_area") or not self.wash_work_area.winfo_exists():
            return
        work = self.wash_work_area
        work.grid_configure(padx=(0, 0))
        work.columnconfigure(0, weight=1)
        work.columnconfigure(1, weight=0)
        work.rowconfigure(0, weight=1)
        work.rowconfigure(1, weight=0)
        if hasattr(self, "wash_editor_panel") and self.wash_editor_panel.winfo_exists():
            self.wash_editor_panel.grid_configure(row=0, column=0, sticky="nsew", padx=0, pady=0)

    def apply_selected_responsive(self, width):
        if not hasattr(self, "selected_work_area") or not self.selected_work_area.winfo_exists():
            return
        work = self.selected_work_area
        work.grid_configure(padx=(0, 0))
        work.columnconfigure(0, weight=1)
        work.rowconfigure(0, weight=1)
        work.rowconfigure(1, weight=0)
        if hasattr(self, "selected_editor_panel") and self.selected_editor_panel.winfo_exists():
            self.selected_editor_panel.grid_configure(row=0, column=0, sticky="nsew", padx=0, pady=0)
