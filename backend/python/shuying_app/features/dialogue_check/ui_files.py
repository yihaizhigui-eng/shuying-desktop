# -*- coding: utf-8 -*-
"""Dialogue check file selection helpers."""

from __future__ import annotations

import math
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

from shuying_app.ui.components.widgets import RoundedPanel, RoundedTextButton, StepLineBadge, StyledDropdown, get_icon, rounded_gradient_rect, rounded_rect


class DialogueCheckUIFilesMixin:
    def choose_dialogue_video(self):
        path = filedialog.askopenfilename(
            title="选择要核对的原视频",
            filetypes=(("视频文件", "*.mp4 *.mov *.mkv *.avi *.wmv *.flv *.webm *.m4v"), ("所有文件", "*.*")),
        )
        if not path:
            return
        self.dialogue_video_path.set(path)
        self.video_path.set(path)
        self.refresh_dialogue_file_labels()
        self.set_dialogue_status("已选择原视频，请继续导入 TXT 字幕。")

    def choose_dialogue_txt(self):
        path = filedialog.askopenfilename(
            title="导入要核对的 TXT 字幕",
            filetypes=(("字幕文本", "*.txt *.srt"), ("TXT 文档", "*.txt"), ("SRT 字幕", "*.srt"), ("所有文件", "*.*")),
        )
        if not path:
            return
        text = self._read_text_file(path)
        if text is None:
            return
        self.dialogue_txt_path.set(path)
        self.dialogue_txt_text = text
        learner = getattr(self, "learn_style_memory_from_user_upload", None)
        if callable(learner):
            try:
                learner(
                    "用户上传字幕",
                    text,
                    context={"movie_name": Path(path).stem, "mode": "dialogue_check"},
                )
            except Exception as error:
                if hasattr(self, "append_backend_log"):
                    self.append_backend_log(f"用户上传字幕学习失败：{error}", level="WARN")
        self.refresh_dialogue_file_labels()
        self.set_dialogue_status("TXT 字幕已导入，可以开始核对。")

    def refresh_dialogue_file_labels(self):
        if hasattr(self, "dialogue_video_label") and self.dialogue_video_label.winfo_exists():
            path = self.dialogue_video_path.get()
            self.dialogue_video_label.configure(
                text=Path(path).name if path else "未选择",
                fg="#a8d8ff" if path else self.colors["muted"],
            )
        if hasattr(self, "dialogue_txt_label") and self.dialogue_txt_label.winfo_exists():
            path = self.dialogue_txt_path.get()
            count = len([line for line in self.dialogue_txt_text.splitlines() if line.strip()])
            text = f"{Path(path).name} · {count} 行" if path else "未导入"
            self.dialogue_txt_label.configure(text=text, fg="#a8d8ff" if path else self.colors["muted"])
