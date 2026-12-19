# -*- coding: utf-8 -*-
"""Canvas widgets used by the video transcode page."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path

from shuying_app.ui.components.widgets import get_icon, rounded_rect

class TranscodeModeButton(tk.Canvas):
    def __init__(self, parent, text, value, owner, active_color):
        super().__init__(parent, width=132, height=42, bg=parent["bg"], highlightthickness=0, cursor="hand2")
        self.text = text
        self.value = value
        self.owner = owner
        self.active_color = active_color
        self.hover = False
        self.bind("<Button-1>", lambda _event: self.owner.set_transcode_view(value))
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Configure>", lambda _event: self.draw())
        self.draw()

    def _enter(self, _event=None):
        self.hover = True
        self.draw()

    def _leave(self, _event=None):
        self.hover = False
        self.draw()

    def draw(self):
        self.delete("all")
        view_var = getattr(self.owner, "video_transcode_view_var", None)
        active = bool(view_var and view_var.get() == self.value)
        width = max(self.winfo_width(), 132)
        fill = self.active_color if active else "#1a2433" if self.hover else "#111a27"
        text_color = "#ffffff" if active else "#cbd5e1" if self.hover else "#8493a7"
        rounded_rect(self, 1, 3, width - 2, 39, 9, fill, None)
        self.create_text(width / 2, 21, text=self.text, fill=text_color, font=("Microsoft YaHei UI", 10, "bold"))


class TranscodeFileCard(tk.Canvas):
    def __init__(self, parent, owner, item_id):
        super().__init__(parent, height=118, bg=parent["bg"], highlightthickness=0)
        self.owner = owner
        self.item_id = item_id
        self.hover = False
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Configure>", lambda _event: self.draw())
        self.bind("<Button-1>", self._click)
        self.draw()

    def _enter(self, _event=None):
        self.hover = True
        self.draw()

    def _leave(self, _event=None):
        self.hover = False
        self.draw()

    def _click(self, event):
        width = max(self.winfo_width(), 720)
        item = self.owner.get_transcode_item(self.item_id)
        if not item:
            return
        if width - 218 <= event.x <= width - 122 and 70 <= event.y <= 104:
            self.owner.start_single_transcode(self.item_id)
        elif width - 110 <= event.x <= width - 28 and 70 <= event.y <= 104:
            self.owner.remove_transcode_item(self.item_id)
        elif item.get("status") == "done" and width - 330 <= event.x <= width - 234 and 70 <= event.y <= 104:
            self.owner.open_transcode_video(item)
        elif item.get("status") == "done" and width - 226 <= event.x <= width - 122 and 70 <= event.y <= 104:
            self.owner.open_transcode_output_dir(item)

    def _status_text(self, item):
        status = item.get("status", "pending")
        mapping = {
            "pending": "待机",
            "analyzing": "分析中...",
            "converting": "转换中...",
            "done": "完成",
            "error": "失败",
        }
        return mapping.get(status, status)

    def _button(self, x1, y1, x2, y2, fill, outline, text, text_color="#ffffff"):
        rounded_rect(self, x1, y1, x2, y2, 8, fill, outline, 1)
        self.create_text((x1 + x2) / 2, (y1 + y2) / 2, text=text, fill=text_color, font=("Microsoft YaHei UI", 9, "bold"))

    def draw(self):
        self.delete("all")
        item = self.owner.get_transcode_item(self.item_id)
        if not item:
            return
        width = max(self.winfo_width(), 720)
        status = item.get("status", "pending")
        border = "#7c3aed" if self.hover or status == "converting" else "#273247"
        bg = "#101827" if self.hover else "#0d1522"
        rounded_rect(self, 0, 0, width - 1, 112, 14, bg, border, 1)

        icon_fill = "#7c3aed" if status != "done" else "#16a34a"
        rounded_rect(self, 18, 20, 54, 56, 10, icon_fill, None)
        self.create_image(36, 38, image=get_icon("film", "white", 18))

        name = item.get("name") or Path(item.get("path", "")).name or "未知文件"
        if len(name) > 46:
            name = name[:22] + "..." + name[-20:]
        self.create_text(68, 24, text=name, anchor="nw", fill="#f8fafc", font=("Microsoft YaHei UI", 11, "bold"))

        details = []
        for key in ("format", "resolution", "duration", "size"):
            value = item.get(key)
            if value:
                details.append(str(value))
        detail_text = "  ·  ".join(details) if details else "等待分析"
        self.create_text(68, 50, text=detail_text, anchor="nw", fill="#94a3b8", font=("Microsoft YaHei UI", 9))

        path_text = item.get("path", "")
        if len(path_text) > 76:
            path_text = path_text[:32] + "..." + path_text[-40:]
        self.create_text(68, 75, text=path_text, anchor="nw", fill="#64748b", font=("Microsoft YaHei UI", 8))

        progress = max(0, min(int(item.get("progress", 0) or 0), 100))
        track_x1 = 68
        track_x2 = min(width - 360, max(track_x1 + 180, width - 470))
        rounded_rect(self, track_x1, 96, track_x2, 104, 4, "#1e293b", None)
        if progress:
            rounded_rect(self, track_x1, 96, track_x1 + (track_x2 - track_x1) * progress / 100, 104, 4, "#8b5cf6", None)

        status_color = {
            "pending": "#94a3b8",
            "analyzing": "#38bdf8",
            "converting": "#a78bfa",
            "done": "#4ade80",
            "error": "#fb7185",
        }.get(status, "#94a3b8")
        self.create_text(width - 28, 26, text=self._status_text(item), anchor="ne", fill=status_color, font=("Microsoft YaHei UI", 10, "bold"))
        if status == "converting":
            self.create_text(width - 28, 48, text=f"{progress}%", anchor="ne", fill="#c4b5fd", font=("Consolas", 10, "bold"))
        elif status == "error" and item.get("error"):
            error = item.get("error", "")
            if len(error) > 42:
                error = error[:42] + "..."
            self.create_text(width - 28, 48, text=error, anchor="ne", fill="#fb7185", font=("Microsoft YaHei UI", 8))
        elif status == "done":
            method = item.get("method") or "MP4"
            self.create_text(width - 28, 48, text=f"{method} -> .mp4", anchor="ne", fill="#86efac", font=("Microsoft YaHei UI", 8))

        if status == "done":
            self._button(width - 330, 72, width - 236, 102, "#166534", "#22c55e", "播放")
            self._button(width - 226, 72, width - 122, 102, "#1f2937", "#334155", "打开目录")
            self._button(width - 110, 72, width - 28, 102, "#2b1520", "#7f1d1d", "删除")
        else:
            disabled = status in {"analyzing", "converting"} or getattr(self.owner, "video_transcode_running", False)
            self._button(
                width - 218,
                72,
                width - 122,
                102,
                "#312e81" if not disabled else "#1f2937",
                "#7c3aed" if not disabled else "#334155",
                "转换",
                "#ffffff" if not disabled else "#64748b",
            )
            self._button(width - 110, 72, width - 28, 102, "#2b1520", "#7f1d1d", "删除")
