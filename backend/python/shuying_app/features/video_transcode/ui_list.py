# -*- coding: utf-8 -*-
"""List rendering and status refresh helpers for video transcode UI."""

from __future__ import annotations

import tkinter as tk

from shuying_app.ui.components.widgets import OcrPillButton, get_icon, rounded_rect

from .ui_widgets import TranscodeFileCard

class VideoTranscodeListMixin:
    def get_transcode_done_count(self):
        self.ensure_video_transcode_state()
        return sum(1 for item in self.video_transcode_items if item.get("status") == "done")
    def get_visible_transcode_items(self):
        self.ensure_video_transcode_state()
        if self.video_transcode_view_var.get() == "completed":
            return [item for item in self.video_transcode_items if item.get("status") == "done"]
        return [item for item in self.video_transcode_items if item.get("status") != "done"]
    def refresh_video_transcode_output_controls(self):
        if not hasattr(self, "video_transcode_output_label"):
            return
        custom = self.video_transcode_output_mode_var.get() == "custom"
        self.sync_video_transcode_output_choice()
        if custom:
            directory = self.video_transcode_output_dir_var.get().strip()
            self.video_transcode_output_label.configure(text=directory or "点击选择输出目录...", fg="#cbd5e1" if directory else "#64748b")
            self.video_transcode_choose_btn.grid(row=0, column=3, padx=(0, 14), pady=8)
        else:
            self.video_transcode_output_label.configure(text="与源文件夹相同", fg="#cbd5e1")
            self.video_transcode_choose_btn.grid_remove()
        if hasattr(self, "video_transcode_output_dropdown"):
            self.video_transcode_output_dropdown.draw_if_alive()
    def refresh_video_transcode_status(self):
        if not hasattr(self, "video_transcode_status_var"):
            return
        total = len(self.video_transcode_items)
        done = self.get_transcode_done_count()
        pending = sum(1 for item in self.video_transcode_items if item.get("status") == "pending")
        converting = sum(1 for item in self.video_transcode_items if item.get("status") == "converting")
        errors = sum(1 for item in self.video_transcode_items if item.get("status") == "error")
        if self.video_transcode_running:
            self.video_transcode_status_var.set(f"转换中... 已完成 {done}/{total}")
        elif total == 0:
            self.video_transcode_status_var.set("待机")
        else:
            self.video_transcode_status_var.set(f"共 {total} 项，待转换 {pending}，完成 {done}，失败 {errors}，进行中 {converting}")
    def refresh_video_transcode_mode_buttons(self):
        if not hasattr(self, "video_transcode_mode_buttons"):
            return
        self.video_transcode_mode_buttons["completed"].text = f"转换完成 ({self.get_transcode_done_count()})"
        for button in self.video_transcode_mode_buttons.values():
            button.draw()
    def refresh_video_transcode_list(self):
        if not hasattr(self, "video_transcode_list_frame"):
            return
        for child in self.video_transcode_list_frame.winfo_children():
            child.destroy()
        self.video_transcode_cards = {}
        visible_items = self.get_visible_transcode_items()
        if not visible_items:
            empty = tk.Frame(self.video_transcode_list_frame, bg="#0b1020", height=250)
            empty.grid(row=0, column=0, sticky="ew", pady=(12, 0))
            empty.grid_propagate(False)
            empty.columnconfigure(0, weight=1)
            icon = tk.Canvas(empty, width=72, height=72, bg="#0b1020", highlightthickness=0)
            icon.grid(row=0, column=0, pady=(34, 6))
            rounded_rect(icon, 8, 8, 64, 64, 18, "#161b2f", "#273247", 1)
            icon.create_image(36, 36, image=get_icon("film", "muted", 24))
            title = "暂无已完成的转换" if self.video_transcode_view_var.get() == "completed" else "点击选择 MKV 文件"
            desc = "转换完成后会显示在这里" if self.video_transcode_view_var.get() == "completed" else "支持批量添加，默认无损转 MP4"
            tk.Label(empty, text=title, bg="#0b1020", fg="#f8fafc", font=("Microsoft YaHei UI", 14, "bold")).grid(row=1, column=0)
            tk.Label(empty, text=desc, bg="#0b1020", fg="#64748b", font=("Microsoft YaHei UI", 10)).grid(row=2, column=0, pady=(6, 0))
            if self.video_transcode_view_var.get() != "completed":
                btn = OcrPillButton(empty, "添加文件", self.choose_video_transcode_files, "#be185d", "#e11d48", width=136)
                btn.grid(row=3, column=0, pady=(18, 0))
        else:
            for row, item in enumerate(visible_items):
                card = TranscodeFileCard(self.video_transcode_list_frame, self, item["id"])
                card.grid(row=row, column=0, sticky="ew", pady=(0, 10))
                self.video_transcode_cards[item["id"]] = card
        self.refresh_video_transcode_mode_buttons()
        self.refresh_video_transcode_status()
        self.after_idle(self._sync_transcode_list_scrollregion)
    def _sync_transcode_list_scrollregion(self, _event=None):
        if not hasattr(self, "video_transcode_list_canvas"):
            return
        self.video_transcode_list_canvas.configure(scrollregion=self.video_transcode_list_canvas.bbox("all"))
    def _sync_transcode_list_width(self, event):
        if not hasattr(self, "video_transcode_list_canvas"):
            return
        self.video_transcode_list_canvas.itemconfigure(self.video_transcode_list_window, width=max(event.width - 2, 1))
    def _on_video_transcode_list_mousewheel(self, event):
        if not hasattr(self, "video_transcode_list_canvas"):
            return "break"
        self.video_transcode_list_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        return "break"
