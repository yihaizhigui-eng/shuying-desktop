# -*- coding: utf-8 -*-
"""Skill manager list and custom scrollbar."""

from __future__ import annotations

import tkinter as tk

from shuying_app.features.skill_manager.ui_card import SkillManagerCard
from shuying_app.ui.components.widgets import OcrPillButton, rounded_rect


class SkillManagerListMixin:
    def _build_skill_manager_list_area(self, main):
        list_shell = tk.Frame(main, bg="#0b1020")
        list_shell.grid(row=2, column=0, sticky="nsew", padx=10, pady=(0, 12))
        list_shell.columnconfigure(0, weight=1)
        list_shell.rowconfigure(0, weight=1)
        self.skill_manager_list_canvas = tk.Canvas(list_shell, height=330, bg="#0b1020", highlightthickness=0)
        self.skill_manager_list_canvas.grid(row=0, column=0, sticky="nsew")
        self.skill_manager_list_scrollbar = tk.Canvas(
            list_shell,
            width=5,
            bg="#0b1020",
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.skill_manager_list_scrollbar.grid(row=0, column=1, sticky="ns", padx=(4, 0))
        self.skill_manager_list_scrollbar.bind("<Configure>", lambda _event: self.draw_skill_manager_list_scrollbar())
        self.skill_manager_list_scrollbar.bind("<Button-1>", self.on_skill_manager_list_scrollbar_click)
        self.skill_manager_list_scrollbar.bind("<B1-Motion>", self.on_skill_manager_list_scrollbar_drag)
        self.skill_manager_list_scrollbar.bind("<MouseWheel>", self._on_skill_manager_list_mousewheel)
        self.skill_manager_list_scrollbar.bind("<Button-4>", lambda _event: self._on_skill_manager_list_mousewheel_delta(-1))
        self.skill_manager_list_scrollbar.bind("<Button-5>", lambda _event: self._on_skill_manager_list_mousewheel_delta(1))
        self.skill_manager_list_canvas.configure(yscrollcommand=self.update_skill_manager_list_scrollbar)
        self.skill_manager_list_frame = tk.Frame(self.skill_manager_list_canvas, bg="#0b1020")
        self.skill_manager_list_window = self.skill_manager_list_canvas.create_window(0, 0, anchor="nw", window=self.skill_manager_list_frame)
        self.skill_manager_list_frame.bind("<Configure>", self._sync_skill_manager_list_scrollregion)
        self.skill_manager_list_canvas.bind("<Configure>", self._sync_skill_manager_list_width)
        self.skill_manager_list_canvas.bind("<MouseWheel>", self._on_skill_manager_list_mousewheel)
        self.skill_manager_list_canvas.bind("<Button-4>", lambda _event: self._on_skill_manager_list_mousewheel_delta(-1))
        self.skill_manager_list_canvas.bind("<Button-5>", lambda _event: self._on_skill_manager_list_mousewheel_delta(1))
        self.skill_manager_list_frame.columnconfigure(0, weight=1)

    def refresh_skill_manager_page(self):
        items = self.scan_client_skills()
        if hasattr(self, "skill_manager_total_label"):
            builtin_count = sum(1 for item in items if item.source == "内置")
            user_count = sum(1 for item in items if item.source == "用户")
            self.skill_manager_total_label.configure(text=str(len(items)))
            self.skill_manager_builtin_label.configure(text=str(builtin_count))
            self.skill_manager_user_label.configure(text=str(user_count))
            self.skill_manager_status_label.configure(text=self.skill_manager_status_text, fg=self.skill_manager_status_color)
        self.refresh_skill_manager_list()

    def refresh_skill_manager_list(self):
        if not hasattr(self, "skill_manager_list_frame"):
            return
        for child in self.skill_manager_list_frame.winfo_children():
            child.destroy()
        items = list(getattr(self, "skill_manager_items", []))
        if not items:
            empty = tk.Frame(self.skill_manager_list_frame, bg="#0b1020")
            empty.grid(row=0, column=0, sticky="ew", pady=(30, 0))
            tk.Label(empty, text="还没有检测到 Skill", bg="#0b1020", fg="#e2e8f0", font=("Microsoft YaHei UI", 15, "bold")).pack()
            tk.Label(empty, text="点击「导入 Skill」选择 SKILL.md；标准 Skill 文件夹会连同 references/scripts/assets 一起导入。", bg="#0b1020", fg="#94a3b8", font=("Microsoft YaHei UI", 10)).pack(pady=(8, 0))
            OcrPillButton(empty, "导入 Skill", self.import_client_skill_folder, "#123326", "#16a34a", width=124).pack(pady=(18, 0))
        else:
            for row, item in enumerate(items):
                card = SkillManagerCard(self.skill_manager_list_frame, self, item)
                card.grid(row=row, column=0, sticky="ew", pady=(0, 10))
        self._sync_skill_manager_list_scrollregion()
        self._bind_skill_manager_list_mousewheel_tree(self.skill_manager_list_frame)

    def _sync_skill_manager_list_scrollregion(self, _event=None):
        if hasattr(self, "skill_manager_list_canvas") and self.skill_manager_list_canvas.winfo_exists():
            self.skill_manager_list_canvas.configure(scrollregion=self.skill_manager_list_canvas.bbox("all"))
            self.draw_skill_manager_list_scrollbar()

    def _sync_skill_manager_list_width(self, event):
        if hasattr(self, "skill_manager_list_canvas") and hasattr(self, "skill_manager_list_window"):
            self.skill_manager_list_canvas.itemconfigure(self.skill_manager_list_window, width=max(event.width, 1))
            self.draw_skill_manager_list_scrollbar()

    def _on_skill_manager_list_mousewheel(self, event):
        direction = -1 if event.delta > 0 else 1
        return self._on_skill_manager_list_mousewheel_delta(direction)

    def _on_skill_manager_list_mousewheel_delta(self, direction):
        if not hasattr(self, "skill_manager_list_canvas") or not self.skill_manager_list_canvas.winfo_exists():
            return "break"
        first, last = self.skill_manager_list_canvas.yview()
        if last - first >= 0.999:
            return "break"
        self.skill_manager_list_canvas.yview_scroll(direction * 3, "units")
        self.draw_skill_manager_list_scrollbar()
        return "break"

    def _bind_skill_manager_list_mousewheel_tree(self, widget):
        widget.bind("<MouseWheel>", self._on_skill_manager_list_mousewheel, add="+")
        widget.bind("<Button-4>", lambda _event: self._on_skill_manager_list_mousewheel_delta(-1), add="+")
        widget.bind("<Button-5>", lambda _event: self._on_skill_manager_list_mousewheel_delta(1), add="+")
        for child in widget.winfo_children():
            self._bind_skill_manager_list_mousewheel_tree(child)

    def update_skill_manager_list_scrollbar(self, first, last):
        self.skill_manager_list_scroll_first = float(first)
        self.skill_manager_list_scroll_last = float(last)
        self.draw_skill_manager_list_scrollbar()

    def get_skill_manager_list_scrollbar_geometry(self):
        if not hasattr(self, "skill_manager_list_scrollbar") or not self.skill_manager_list_scrollbar.winfo_exists():
            return 0, 0, 0, 0, 0
        height = max(self.skill_manager_list_scrollbar.winfo_height(), 1)
        track_top = 8
        track_height = max(height - track_top * 2, 1)
        if hasattr(self, "skill_manager_list_canvas") and self.skill_manager_list_canvas.winfo_exists():
            first, last = self.skill_manager_list_canvas.yview()
        else:
            first = getattr(self, "skill_manager_list_scroll_first", 0.0)
            last = getattr(self, "skill_manager_list_scroll_last", 1.0)
        first = max(0.0, min(first, 1.0))
        last = max(first, min(last, 1.0))
        visible = max(last - first, 0.03)
        thumb_h = max(int(track_height * visible), 42)
        thumb_h = min(thumb_h, track_height)
        if thumb_h >= track_height:
            y1 = track_top
        else:
            y1 = track_top + int(first / max(1.0 - visible, 0.001) * (track_height - thumb_h))
        y1 = max(track_top, min(y1, track_top + track_height - thumb_h))
        return y1, y1 + thumb_h, thumb_h, track_top, track_height

    def draw_skill_manager_list_scrollbar(self):
        if not hasattr(self, "skill_manager_list_scrollbar") or not self.skill_manager_list_scrollbar.winfo_exists():
            return
        canvas = self.skill_manager_list_scrollbar
        canvas.delete("all")
        if hasattr(self, "skill_manager_list_canvas") and self.skill_manager_list_canvas.winfo_exists():
            first, last = self.skill_manager_list_canvas.yview()
        else:
            first = getattr(self, "skill_manager_list_scroll_first", 0.0)
            last = getattr(self, "skill_manager_list_scroll_last", 1.0)
        if last - first >= 0.999:
            return
        width = max(canvas.winfo_width(), 5)
        y1, y2, _thumb_h, _track_top, _track_height = self.get_skill_manager_list_scrollbar_geometry()
        rounded_rect(canvas, width - 3, y1, width - 1, y2, 2, "#2d3748", None)

    def on_skill_manager_list_scrollbar_click(self, event):
        y1, y2, thumb_h, _track_top, _track_height = self.get_skill_manager_list_scrollbar_geometry()
        if y1 <= event.y <= y2:
            self.skill_manager_list_scroll_drag_offset = max(0, min(event.y - y1, thumb_h))
        else:
            self.skill_manager_list_scroll_drag_offset = thumb_h // 2
        self.move_skill_manager_list_scrollbar_thumb(event.y - self.skill_manager_list_scroll_drag_offset)
        return "break"

    def on_skill_manager_list_scrollbar_drag(self, event):
        self.move_skill_manager_list_scrollbar_thumb(event.y - getattr(self, "skill_manager_list_scroll_drag_offset", 0))
        return "break"

    def move_skill_manager_list_scrollbar_thumb(self, thumb_top):
        if not hasattr(self, "skill_manager_list_canvas") or not self.skill_manager_list_canvas.winfo_exists():
            return
        _y1, _y2, thumb_h, track_top, track_height = self.get_skill_manager_list_scrollbar_geometry()
        first = max(0.0, min(getattr(self, "skill_manager_list_scroll_first", 0.0), 1.0))
        last = max(first, min(getattr(self, "skill_manager_list_scroll_last", 1.0), 1.0))
        visible = max(last - first, 0.03)
        travel = max(track_height - thumb_h, 1)
        fraction = max(0.0, min((thumb_top - track_top) / travel, 1.0)) * max(1.0 - visible, 0.0)
        self.skill_manager_list_canvas.yview_moveto(fraction)
        self.draw_skill_manager_list_scrollbar()
