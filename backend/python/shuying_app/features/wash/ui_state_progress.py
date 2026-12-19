# -*- coding: utf-8 -*-
"""Wash activity progress animation helpers."""

from __future__ import annotations

import tkinter as tk

_deps = {}


def configure_wash_ui_state_progress_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash UI state dependency not configured: {name}")
    return value


def rounded_gradient_rect(*args, **kwargs):
    return _dep("rounded_gradient_rect")(*args, **kwargs)


def rounded_rect(*args, **kwargs):
    return _dep("rounded_rect")(*args, **kwargs)

class WashUIStateProgressMixin:
    def set_wash_activity_progress(self, running):
        self.wash_progress_running = bool(running)
        if hasattr(self, "wash_progress_bar") and self.wash_progress_bar.winfo_exists():
            self.wash_progress_bar.delete("all")
            self.wash_progress_bar.grid_remove()
        self.cancel_wash_progress_animation()

    def schedule_wash_progress_animation(self):
        if getattr(self, "wash_progress_job", None):
            return
        self.wash_progress_job = self.after(90, self.animate_wash_progress)

    def cancel_wash_progress_animation(self):
        job = getattr(self, "wash_progress_job", None)
        if job:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        self.wash_progress_job = None

    def animate_wash_progress(self):
        self.wash_progress_job = None
        if not getattr(self, "wash_progress_running", False):
            self.draw_wash_progress_bar()
            return
        self.wash_progress_pulse = (getattr(self, "wash_progress_pulse", 0) + 1) % 160
        self.draw_wash_progress_bar()
        self.schedule_wash_progress_animation()

    def draw_wash_progress_bar(self):
        if not hasattr(self, "wash_progress_bar") or not self.wash_progress_bar.winfo_exists():
            return
        canvas = self.wash_progress_bar
        canvas.delete("all")
        canvas.grid_remove()

    def set_wash_running_state(self, running):
        if hasattr(self, "wash_run_button") and self.wash_run_button.winfo_exists():
            self.wash_run_button.configure(state=tk.DISABLED if running else tk.NORMAL, text="生成中..." if running else "AI 生成")
        if hasattr(self, "wash_stop_button") and self.wash_stop_button.winfo_exists():
            self.wash_stop_button.configure(state=tk.NORMAL if running else tk.DISABLED)
        if hasattr(self, "update_wash_supplement_controls"):
            self.update_wash_supplement_controls()
        elif hasattr(self, "wash_opening_style_menu") and self.wash_opening_style_menu.winfo_exists():
            self.wash_opening_style_menu.configure(state=tk.DISABLED if running else tk.NORMAL)
        self.set_wash_activity_progress(running)
        if hasattr(self, "update_wash_output_actions"):
            self.update_wash_output_actions()
