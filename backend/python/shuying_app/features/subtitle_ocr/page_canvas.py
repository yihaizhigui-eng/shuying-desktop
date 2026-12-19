# -*- coding: utf-8 -*-
"""Canvas drawing helpers for the subtitle OCR page."""

from __future__ import annotations

import os
import tkinter as tk

from shuying_app.ui.components.widgets import get_icon, rounded_rect


class SubtitlePageCanvasMixin:
    def _make_toolbar_button(self, parent, icon, text, command):
        button = tk.Frame(parent, bg="#242338", cursor="hand2")
        button.bind("<Button-1>", lambda _event: command())
        icon_label = tk.Label(button, image=get_icon(icon, "muted", 18), bg="#242338", cursor="hand2")
        icon_label.pack(side=tk.LEFT, padx=(0, 8))
        text_label = tk.Label(button, text=text, bg="#242338", fg="#b9b7c8", font=("Microsoft YaHei UI", 10, "bold"), cursor="hand2")
        text_label.pack(side=tk.LEFT)
        icon_label.bind("<Button-1>", lambda _event: command())
        text_label.bind("<Button-1>", lambda _event: command())
        return button

    def draw_subtitle_drop_area(self, _event=None):
        if not hasattr(self, "subtitle_drop_area") or not self.subtitle_drop_area.winfo_exists():
            return
        canvas = self.subtitle_drop_area
        canvas.delete("all")
        width = max(canvas.winfo_width(), 20)
        height = max(canvas.winfo_height(), 20)
        canvas.create_rectangle(1, 1, width - 2, height - 2, outline="#4d4aa3", width=1)
        if self.is_vlc_display_active():
            return
        selected = bool(self.video_path.get())
        title = os.path.basename(self.video_path.get()) if selected else "将视频拖拽到此处"
        subtitle = self.video_path.get() if selected else "支持 MP4, MKV, AVI 等格式"
        has_video_frame = (
            selected
            and self.video_frame_image is not None
            and self.video_frame_source == self.video_path.get()
        )
        if has_video_frame:
            canvas.create_image(width / 2, height / 2, image=self.video_frame_image)
            self.draw_subtitle_anchor_boxes(canvas, width, height)
            return

        has_preview = (
            selected
            and self.subtitle_preview_image is not None
            and self.subtitle_preview_source == self.video_path.get()
            and self.subtitle_preview_size == (max(width - 4, 160), max(height - 4, 120))
        )
        if has_preview:
            canvas.create_image(width / 2, height / 2, image=self.subtitle_preview_image)
            self.draw_subtitle_anchor_boxes(canvas, width, height)
            return

        if selected:
            self.schedule_subtitle_preview()
            icon_y = height / 2 - 48
            canvas.create_image(width / 2, icon_y, image=get_icon("folder", "purple", 48))
            canvas.create_text(width / 2, height / 2 + 8, text="正在生成视频封面", fill="#d6d3ee", font=("Microsoft YaHei UI", 18, "bold"))
            canvas.create_text(width / 2, height / 2 + 42, text=subtitle, fill="#8d8aa3", font=("Microsoft YaHei UI", 10), width=max(width - 80, 240))
            return

        card_width = min(max(width * 0.34, 236), 292)
        card_height = 154
        card_x1 = width / 2 - card_width / 2
        card_y1 = max(34, height / 2 - card_height / 2 - 18)
        card_x2 = card_x1 + card_width
        card_y2 = card_y1 + card_height
        rounded_rect(canvas, card_x1 + 4, card_y1 + 6, card_x2 + 4, card_y2 + 6, 18, "#151f32", None)
        rounded_rect(canvas, card_x1, card_y1, card_x2, card_y2, 18, "#0f1a2c", "#43d5ff", width=2)
        canvas.create_line(card_x1 + 22, card_y2 - 2, card_x2 - 22, card_y2 - 2, fill="#48f29a", width=2)
        canvas.create_image(width / 2, card_y1 + 62, image=get_icon("upload-drop", "ai", 96))
        canvas.create_text(width / 2, card_y1 + 126, text="拖拽视频到这里", fill="#eaf7ff", font=("Microsoft YaHei UI", 16, "bold"))
        canvas.create_text(width / 2, card_y2 + 34, text="也可以点击选择文件", fill="#8dcae8", font=("Microsoft YaHei UI", 11, "bold"))
        canvas.create_text(width / 2, card_y2 + 62, text=subtitle, fill="#8d8aa3", font=("Microsoft YaHei UI", 10), width=max(width - 80, 240))

    def draw_subtitle_timeline(self, _event=None):
        if not hasattr(self, "subtitle_timeline") or not self.subtitle_timeline.winfo_exists():
            return
        canvas = self.subtitle_timeline
        canvas.delete("all")
        width = max(canvas.winfo_width(), 20)
        y = 9
        ratio = self.get_video_playback_ratio()
        knob_x = 8 + (width - 16) * ratio
        canvas.create_line(8, y, width - 8, y, fill="#2a293a", width=3)
        canvas.create_line(8, y, knob_x, y, fill="#746cff", width=3)
        canvas.create_oval(knob_x - 8, y - 8, knob_x + 8, y + 8, fill="#ffffff", outline="")
