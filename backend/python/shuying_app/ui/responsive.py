# -*- coding: utf-8 -*-
"""Responsive layout and lightweight progress animation helpers."""

from __future__ import annotations

import tkinter as tk


class ResponsiveLayoutMixin:
    def schedule_subtitle_progress_animation(self):
        if getattr(self, "subtitle_progress_job", None):
            return
        self.subtitle_progress_job = self.after(120, self.animate_subtitle_progress)

    def cancel_subtitle_progress_animation(self):
        job = getattr(self, "subtitle_progress_job", None)
        if job:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        self.subtitle_progress_job = None

    def animate_subtitle_progress(self):
        self.subtitle_progress_job = None
        if not getattr(self, "subtitle_progress_running", False):
            self.draw_batch_progress_bar()
            return
        self.subtitle_progress_pulse = (getattr(self, "subtitle_progress_pulse", 0) + 1) % 120
        current = max(0.0, min(getattr(self, "subtitle_progress_ratio", 0.0), 1.0))
        target = max(current, min(getattr(self, "subtitle_progress_target_ratio", current), getattr(self, "subtitle_progress_cap_ratio", current)))
        if current < target:
            current = min(target, current + max((target - current) * 0.18, 0.002))
        self.subtitle_progress_ratio = current
        self.update_subtitle_progress_percent_label()
        self.update_batch_progress_card(running=True)
        self.schedule_subtitle_progress_animation()

    def format_seconds(self, seconds):
        seconds = max(int(seconds), 0)
        return f"{seconds // 60:02d}:{seconds % 60:02d}"

    def format_video_time(self, seconds):
        return self.format_seconds(seconds)

    def get_subtitle_video_frame_size(self):
        if hasattr(self, "subtitle_drop_area") and self.subtitle_drop_area.winfo_exists():
            width = max(self.subtitle_drop_area.winfo_width() - 4, 160)
            height = max(self.subtitle_drop_area.winfo_height() - 4, 120)
            return width, height
        return 640, 360


    def _bind_target_action_hover(self, root):
        def bind_widget(widget):
            widget.bind("<Enter>", lambda _event: self._set_target_action_hover(True), add="+")
            widget.bind("<Leave>", lambda _event: self.after(30, self._clear_target_action_hover_if_outside), add="+")
            for child in widget.winfo_children():
                bind_widget(child)

        bind_widget(root)

    def _set_target_action_hover(self, hovered):
        if not hasattr(self, "target_action_panel"):
            return
        self.target_action_panel.set_outline("#0c7893" if hovered else "#22304a")

    def _clear_target_action_hover_if_outside(self):
        if not hasattr(self, "target_action_panel"):
            return
        panel = self.target_action_panel
        x = panel.winfo_pointerx()
        y = panel.winfo_pointery()
        left = panel.winfo_rootx()
        top = panel.winfo_rooty()
        right = left + panel.winfo_width()
        bottom = top + panel.winfo_height()
        if not (left <= x <= right and top <= y <= bottom):
            self._set_target_action_hover(False)

    def schedule_responsive_layout(self):
        if self._responsive_job:
            self.after_cancel(self._responsive_job)
        self._responsive_job = self.after(60, self.apply_responsive_layout)

    def apply_responsive_layout(self):
        self._responsive_job = None
        body_width = self.body_canvas.winfo_width() if hasattr(self, "body_canvas") else self.winfo_width()
        top_width = self.topbar.winfo_width() if hasattr(self, "topbar") else self.winfo_width()
        self.apply_topbar_responsive(top_width)
        if self.active_module == "target" and hasattr(self, "target_action_panel"):
            self.apply_target_responsive(body_width)
        if self.active_module == "extract" and hasattr(self, "extract_install_panel"):
            self.apply_extract_responsive(body_width)
        if self.active_module == "subtitle" and hasattr(self, "subtitle_ocr_panel"):
            self.apply_subtitle_responsive(body_width)
        if self.active_module == "dialogue" and hasattr(self, "dialogue_shell"):
            self.apply_dialogue_responsive(body_width)
        if self.active_module == "video_copywriting" and hasattr(self, "video_copywriting_shell"):
            self.apply_video_copywriting_responsive(body_width)
        if self.active_module == "wash" and hasattr(self, "wash_work_area"):
            self.apply_wash_responsive(body_width)
        if self.active_module == "selected" and hasattr(self, "selected_work_area"):
            self.apply_selected_responsive(body_width)
        if self.active_module == "data_feedback" and hasattr(self, "data_feedback_shell"):
            self.apply_data_feedback_responsive(body_width)

    def apply_topbar_responsive(self, width):
        compact = width < 940
        tight = width < 780
        for item in self.top_step_buttons.values():
            item.set_compact(compact)

        if tight:
            if self.top_task_frame.winfo_ismapped():
                self.top_task_frame.pack_forget()
            self.local_status_label.set_compact(True)
            self.top_right_frame.grid_configure(padx=8)
        else:
            if not self.top_task_frame.winfo_ismapped():
                self.top_task_frame.pack(side=tk.LEFT, padx=(0, 16), before=self.local_status_label)
            self.local_status_label.set_compact(False)
            self.top_right_frame.grid_configure(padx=self.layout_value("topbar_pad", 24) if not compact else min(self.layout_value("topbar_pad", 24), 10))

    def apply_target_responsive(self, width):
        narrow = width < 850
        very_narrow = width < 700
        panel_pad = 96 if width >= 940 else 36 if width >= 760 else 8

        if narrow:
            self.target_intro.configure(height=170)
            self.target_intro_copy.grid_configure(row=0, column=0, sticky="nw", pady=(22, 0))
        else:
            self.target_intro.configure(height=190)
            self.target_intro_copy.grid_configure(row=0, column=0, sticky="nw", pady=(34, 0))

        self.target_hero_panel.grid_configure(padx=(0, 0), pady=(0, 24))
        self.target_action_panel.grid_configure(padx=(panel_pad, panel_pad))

        if hasattr(self, "target_stamp"):
            if width < 720:
                self.target_stamp.grid_remove()
            else:
                self.target_stamp.grid()

        for index in range(3):
            self.target_actions.columnconfigure(index, weight=1 if not very_narrow else 0)

        if very_narrow:
            self.target_action_panel.configure(height=274)
            for index, button in enumerate(self.target_action_buttons):
                button.grid_configure(row=index, column=0, sticky="ew", padx=0, pady=(0 if index == 0 else 10, 0))
            self.target_actions.columnconfigure(0, weight=1)
        else:
            self.target_action_panel.configure(height=154)
            for index, button in enumerate(self.target_action_buttons):
                button.grid_configure(row=0, column=index, sticky="ew", padx=(0, 10) if index < 2 else (0, 0), pady=0)

    def apply_extract_responsive(self, width):
        narrow = width < 850
        panel_width = 768 if not narrow else max(width - 16, 360)
        panel_pad = max(int((width - panel_width) / 2), 0)

        if narrow:
            self.extract_intro.configure(height=170)
            self.extract_intro_copy.grid_configure(row=0, column=0, sticky="nw", pady=(22, 0))
        else:
            self.extract_intro.configure(height=190)
            self.extract_intro_copy.grid_configure(row=0, column=0, sticky="nw", pady=(34, 0))

        self.extract_install_panel.grid_configure(padx=(panel_pad, panel_pad))
        self.extract_features_panel.grid_configure(padx=(panel_pad, panel_pad))
        self.extract_install_desc.configure(wraplength=max(panel_width - 88, 300))

        manual_open = self.extract_manual_panel.winfo_ismapped()
        self.extract_install_panel.configure(height=520 if manual_open else 278)

    def apply_subtitle_responsive(self, width):
        if width < 850:
            self.subtitle_ocr_panel.grid_configure(padx=(0, 0), pady=(10, 10))
            self.subtitle_ocr_panel.columnconfigure(2, minsize=280)
        else:
            self.subtitle_ocr_panel.grid_configure(padx=(8, 8), pady=(16, 12))
            self.subtitle_ocr_panel.columnconfigure(2, minsize=310)
        self.schedule_subtitle_preview()

    def apply_dialogue_responsive(self, width):
        panel_pad = 96 if width >= 940 else 36 if width >= 760 else 8
        self.dialogue_shell.grid_configure(padx=(panel_pad, panel_pad))
        self.dialogue_intro.configure(height=172)
        if hasattr(self, "dialogue_intro_desc") and self.dialogue_intro_desc.winfo_exists():
            self.dialogue_intro_desc.configure(wraplength=max(width - 24, 320))

    def apply_data_feedback_responsive(self, width):
        shell = getattr(self, "data_feedback_shell", None)
        left = getattr(self, "data_feedback_left_panel", None)
        right = getattr(self, "data_feedback_right_panel", None)
        if not shell or not left or not right:
            return
        if not shell.winfo_exists() or not left.winfo_exists() or not right.winfo_exists():
            return

        narrow = width < 1050
        for row in range(2):
            shell.rowconfigure(row, weight=0)
        for column in range(2):
            shell.columnconfigure(column, weight=0)

        if narrow:
            shell.columnconfigure(0, weight=1)
            left.grid_configure(row=0, column=0, sticky="nsew", padx=(0, 0), pady=(0, 12))
            right.grid_configure(row=1, column=0, sticky="nsew", padx=(0, 0), pady=(0, 0))
            if hasattr(self, "data_feedback_script_text") and self.data_feedback_script_text.winfo_exists():
                self.data_feedback_script_text.configure(height=12)
            if hasattr(self, "data_feedback_profile_box") and self.data_feedback_profile_box.winfo_exists():
                self.data_feedback_profile_box.configure(height=14)
        else:
            shell.rowconfigure(0, weight=1)
            shell.columnconfigure(0, weight=1)
            shell.columnconfigure(1, weight=1)
            left.grid_configure(row=0, column=0, sticky="nsew", padx=(0, 10), pady=(0, 0))
            right.grid_configure(row=0, column=1, sticky="nsew", padx=(10, 0), pady=(0, 0))
            if hasattr(self, "data_feedback_script_text") and self.data_feedback_script_text.winfo_exists():
                self.data_feedback_script_text.configure(height=15)
            if hasattr(self, "data_feedback_profile_box") and self.data_feedback_profile_box.winfo_exists():
                self.data_feedback_profile_box.configure(height=20)
