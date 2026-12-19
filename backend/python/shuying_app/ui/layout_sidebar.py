# -*- coding: utf-8 -*-
"""Main window sidebar builders and scrolling."""

from __future__ import annotations

import re
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox

from shuying_app.config.paths import base_dir
from shuying_app.ui.components.drawing import rounded_rect
from shuying_app.ui.components.widgets import (
    AvatarIcon,
    BrandLogo,
    NavCard,
    RemainingDaysPill,
    SidebarGroup,
    TopFlowItem,
)

SHUYING_TUTORIAL_URL = ""
SHUYING_TOOLBOX_URL = ""
ORIGINAL_FOOTAGE_URL = "https://vj.vjvideo.cn/"
SHOW_LEARNING_TOOLBOX = False
SHOW_TV_WRITING_MODES = False
VERSION_INFO_PATH = base_dir() / "version_info.txt"


class LayoutSidebarMixin:
    def _build_sidebar(self):
        sidebar_width = self.layout_value("sidebar_width", 255)
        sidebar_pad = self.layout_value("sidebar_pad", 16)
        section_pad = self.layout_value("sidebar_section_pad", 20)
        source_card_width = self.layout_value("sidebar_source_card_width", 222)
        inner_card_width = self.layout_value("sidebar_inner_card_width", 202)
        sidebar_outer = tk.Frame(self, bg=self.colors["sidebar"], width=sidebar_width, highlightthickness=1, highlightbackground="#162334")
        sidebar_outer.grid(row=0, column=0, sticky="ns")
        sidebar_outer.grid_propagate(False)
        sidebar_outer.rowconfigure(0, weight=1)
        sidebar_outer.columnconfigure(0, weight=1)

        self.sidebar_canvas = tk.Canvas(sidebar_outer, bg=self.colors["sidebar"], highlightthickness=0, width=sidebar_width)
        self.sidebar_canvas.grid(row=0, column=0, sticky="nsew")
        self.sidebar_canvas.configure(yscrollcommand=self.update_sidebar_scrollbar)
        self.sidebar_scrollbar = tk.Canvas(
            sidebar_outer,
            width=5,
            bg=self.colors["sidebar"],
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.sidebar_scrollbar.place(relx=1.0, rely=0.0, x=-3, anchor="ne", width=5, relheight=1.0)
        self.sidebar_scrollbar.bind("<Configure>", lambda _event: self.schedule_sidebar_scrollbar_draw())
        self.sidebar_scrollbar.bind("<Button-1>", self.on_sidebar_scrollbar_click)
        self.sidebar_scrollbar.bind("<B1-Motion>", self.on_sidebar_scrollbar_drag)
        self.sidebar_scrollbar.bind("<MouseWheel>", self._on_sidebar_mousewheel)
        self.sidebar_scrollbar.bind("<Button-4>", lambda _event: self._on_sidebar_mousewheel_delta(-1))
        self.sidebar_scrollbar.bind("<Button-5>", lambda _event: self._on_sidebar_mousewheel_delta(1))
        sidebar = tk.Frame(self.sidebar_canvas, bg=self.colors["sidebar"], width=sidebar_width)
        self.sidebar_window = self.sidebar_canvas.create_window(0, 0, anchor="nw", window=sidebar)
        sidebar.bind("<Configure>", self._sync_sidebar_scrollregion)
        self.sidebar_canvas.bind("<Configure>", self._sync_sidebar_width)
        self.sidebar_canvas.bind("<MouseWheel>", self._on_sidebar_mousewheel)
        self.sidebar_canvas.bind("<Button-4>", lambda _event: self._on_sidebar_mousewheel_delta(-1))
        self.sidebar_canvas.bind("<Button-5>", lambda _event: self._on_sidebar_mousewheel_delta(1))
        sidebar.columnconfigure(0, weight=1)

        brand = tk.Frame(sidebar, bg=self.colors["sidebar"])
        brand.grid(row=0, column=0, sticky="ew", padx=section_pad, pady=(14 if self.compact_layout else 18, 16 if self.compact_layout else 18))
        brand.columnconfigure(1, weight=1)

        BrandLogo(brand, self.colors).grid(row=0, column=0, rowspan=2, sticky="w", padx=(0, 12))
        tk.Label(
            brand,
            text="述影AI创作",
            bg=self.colors["sidebar"],
            fg="#7fc8ff",
            font=("Microsoft YaHei UI", self.layout_value("sidebar_brand_font", 17), "bold"),
        ).grid(row=0, column=1, sticky="w")
        brand_subtitle_row = tk.Frame(brand, bg=self.colors["sidebar"])
        brand_subtitle_row.grid(row=1, column=1, sticky="w", pady=(2, 0))
        tk.Label(
            brand_subtitle_row,
            text="MOVIE WORKFLOW OS",
            bg=self.colors["sidebar"],
            fg="#607089",
            font=("Consolas", 8),
        ).pack(side=tk.LEFT)
        version_text = self.get_app_version_label()
        if version_text:
            tk.Label(
                brand_subtitle_row,
                text=version_text,
                bg=self.colors["sidebar"],
                fg="#64748b",
                font=("Microsoft YaHei UI", 8),
            ).pack(side=tk.LEFT, padx=(8, 0))

        self._sidebar_section(sidebar, 1, "基础四件套", self.colors["cyan"])
        self._nav_card(sidebar, 2, "寻找对标", "SOURCE", self.colors["cyan"], "link", self.show_target_page, active=True, flow_step=1, variant="source", padx=sidebar_pad, pady=(0, 0), width=source_card_width)
        self._nav_card(sidebar, 3, "视频提取", "EXTRACT", self.colors["blue"], "download", self.show_extract_page, flow_step=2, variant="source", padx=sidebar_pad, pady=(0, 6), width=source_card_width)
        self._nav_card(sidebar, 4, "提取字幕", "SUBTITLE", self.colors["gold"], "subtitle", self.show_subtitle_placeholder, flow_step=3, variant="source", padx=sidebar_pad, pady=(0, 2), width=source_card_width)
        self._nav_card(sidebar, 5, "字幕核对", "VERIFY", self.colors["green"], "edit", self.show_dialogue_page, flow_step=4, variant="source", padx=sidebar_pad, pady=(0, 2), width=source_card_width)

        self._divider(sidebar, 6)
        self._sidebar_section(sidebar, 7, "文案创作", self.colors["cyan"])
        edit_group = SidebarGroup(sidebar, self.colors, 316 if SHOW_TV_WRITING_MODES else 212, width=source_card_width)
        edit_group.grid(row=8, column=0, sticky="ew", padx=sidebar_pad, pady=(0, 8))
        self._nav_card(edit_group.content, 0, "数据反馈", "FEEDBACK", self.colors["green"], "grid", self.show_data_feedback_page, flow_step=4, variant="tool", padx=0, pady=(0, 8), width=inner_card_width)
        self._nav_card(edit_group.content, 1, "视频识别文案工作台", "VIDEO COPY", self.colors["cyan"], "video", self.show_video_copywriting_page, flow_step=4, variant="tool", padx=0, pady=(0, 8), width=inner_card_width)
        self._nav_card(edit_group.content, 2, "爆款洗稿（签约后）", "WRITE", self.colors["blue"], "cut", self.show_wash_movie_page, flow_step=4, variant="tool", padx=0, pady=(0, 8), width=inner_card_width)
        selected_bottom_pad = 8 if SHOW_TV_WRITING_MODES else 0
        self._nav_card(edit_group.content, 3, "精选作品（签约前）", "SELECTED", self.colors["green"], "edit", self.show_selected_movie_page, flow_step=4, variant="tool", padx=0, pady=(0, selected_bottom_pad), width=inner_card_width)
        if SHOW_TV_WRITING_MODES:
            self._nav_card(edit_group.content, 4, "电视剧（签约前）", "TV SELECTED", self.colors["gold"], "book", self.show_selected_tv_page, flow_step=4, variant="tool", padx=0, pady=(0, 8), width=inner_card_width)
            self._nav_card(edit_group.content, 5, "电视剧（签约后）", "TV WRITE", self.colors["cyan"], "film", self.show_wash_tv_page, flow_step=4, variant="tool", padx=0, pady=(0, 0), width=inner_card_width)

        self._sidebar_section(sidebar, 9, "媒体处理", self.colors["purple"])
        media_group = SidebarGroup(sidebar, self.colors, 172, width=source_card_width)
        media_group.grid(row=10, column=0, sticky="ew", padx=sidebar_pad, pady=(0, 8))
        self._nav_card(media_group.content, 0, "视频转码", "MKV 无损转 MP4", self.colors["red"], "film", self.show_video_transcode_page, flow_step=4, variant="tool", padx=0, pady=(0, 8), width=inner_card_width)
        self._nav_card(media_group.content, 1, "声音克隆", "VOICE CLONE", self.colors["green"], "user", self.show_voice_clone_page, flow_step=4, variant="tool", padx=0, pady=(0, 8), width=inner_card_width)
        self._nav_card(media_group.content, 2, "原片素材网", "VJVIDEO", self.colors["cyan"], "link", self.open_original_footage_site, flow_step=4, variant="tool", padx=0, pady=(0, 0), width=inner_card_width)

        self._sidebar_section(sidebar, 11, "资源中心", self.colors["gold"])
        resource_group = SidebarGroup(sidebar, self.colors, 160 if SHOW_LEARNING_TOOLBOX else 112, width=source_card_width)
        resource_group.grid(row=12, column=0, sticky="ew", padx=sidebar_pad, pady=(0, 8))
        self._nav_card(resource_group.content, 0, "审查 Skill", "SKILL CHECK", self.colors["cyan"], "grid", self.show_skill_manager_page, flow_step=3, variant="tool", padx=0, pady=(0, 8), width=inner_card_width)
        resource_row = 1
        if SHOW_LEARNING_TOOLBOX:
            self._nav_card(resource_group.content, resource_row, "学习资料箱", "打开工具箱", self.colors["gold"], "box", self.open_shuying_toolbox, flow_step=3, variant="tool", padx=0, pady=(0, 8), width=inner_card_width)
            resource_row += 1
        self._nav_card(resource_group.content, resource_row, "使用教程", "打开使用教程", self.colors["green"], "book", self.open_shuying_tutorial, flow_step=3, variant="tool", padx=0, pady=(0, 0), width=inner_card_width)

        sidebar.rowconfigure(13, weight=1)
        self._bind_sidebar_mousewheel_tree(sidebar)
        self.schedule_sidebar_scrollbar_draw()

    def _sync_sidebar_scrollregion(self, _event=None):
        self.sidebar_canvas.configure(scrollregion=self.sidebar_canvas.bbox("all"))
        self.schedule_sidebar_scrollbar_draw()

    def _sync_sidebar_width(self, event):
        self.sidebar_canvas.itemconfigure(self.sidebar_window, width=max(event.width, 1))
        self.schedule_sidebar_scrollbar_draw()

    def _on_sidebar_mousewheel(self, event):
        direction = -1 if event.delta > 0 else 1
        return self._on_sidebar_mousewheel_delta(direction)

    def _on_sidebar_mousewheel_delta(self, direction):
        if not hasattr(self, "sidebar_canvas") or not self.sidebar_canvas.winfo_exists():
            return "break"
        first, last = self.sidebar_canvas.yview()
        if last - first >= 0.999:
            return "break"
        self.sidebar_canvas.yview_scroll(direction * 3, "units")
        self.schedule_sidebar_scrollbar_draw(delay=40)
        return "break"

    def _bind_sidebar_mousewheel_tree(self, widget):
        widget.bind("<MouseWheel>", self._on_sidebar_mousewheel, add="+")
        widget.bind("<Button-4>", lambda _event: self._on_sidebar_mousewheel_delta(-1), add="+")
        widget.bind("<Button-5>", lambda _event: self._on_sidebar_mousewheel_delta(1), add="+")
        for child in widget.winfo_children():
            self._bind_sidebar_mousewheel_tree(child)

    def update_sidebar_scrollbar(self, first, last):
        self.sidebar_scroll_first = float(first)
        self.sidebar_scroll_last = float(last)
        self.schedule_sidebar_scrollbar_draw(delay=40)

    def schedule_sidebar_scrollbar_draw(self, delay=80):
        if not hasattr(self, "sidebar_scrollbar") or not self.sidebar_scrollbar.winfo_exists():
            return
        if getattr(self, "sidebar_scrollbar_draw_job", None):
            return
        try:
            self.sidebar_scrollbar_draw_job = self.after(
                max(int(delay or 80), 30),
                self.run_sidebar_scrollbar_draw,
            )
        except tk.TclError:
            self.sidebar_scrollbar_draw_job = None

    def run_sidebar_scrollbar_draw(self):
        self.sidebar_scrollbar_draw_job = None
        self.draw_sidebar_scrollbar()

    def get_sidebar_scrollbar_geometry(self):
        if not hasattr(self, "sidebar_scrollbar") or not self.sidebar_scrollbar.winfo_exists():
            return 0, 0, 0, 0, 0
        height = max(self.sidebar_scrollbar.winfo_height(), 1)
        track_top = 8
        track_height = max(height - track_top * 2, 1)
        if hasattr(self, "sidebar_canvas") and self.sidebar_canvas.winfo_exists():
            first, last = self.sidebar_canvas.yview()
        else:
            first = getattr(self, "sidebar_scroll_first", 0.0)
            last = getattr(self, "sidebar_scroll_last", 1.0)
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

    def draw_sidebar_scrollbar(self):
        if not hasattr(self, "sidebar_scrollbar") or not self.sidebar_scrollbar.winfo_exists():
            return
        canvas = self.sidebar_scrollbar
        canvas.delete("all")
        if hasattr(self, "sidebar_canvas") and self.sidebar_canvas.winfo_exists():
            first, last = self.sidebar_canvas.yview()
        else:
            first = getattr(self, "sidebar_scroll_first", 0.0)
            last = getattr(self, "sidebar_scroll_last", 1.0)
        if last - first >= 0.999:
            return
        width = max(canvas.winfo_width(), 5)
        y1, y2, _thumb_h, _track_top, _track_height = self.get_sidebar_scrollbar_geometry()
        rounded_rect(canvas, width - 3, y1, width - 1, y2, 2, "#263245", None)

    def on_sidebar_scrollbar_click(self, event):
        y1, y2, thumb_h, _track_top, _track_height = self.get_sidebar_scrollbar_geometry()
        if y1 <= event.y <= y2:
            self.sidebar_scroll_drag_offset = max(0, min(event.y - y1, thumb_h))
        else:
            self.sidebar_scroll_drag_offset = thumb_h // 2
        self.move_sidebar_scrollbar_thumb(event.y - self.sidebar_scroll_drag_offset)
        return "break"

    def on_sidebar_scrollbar_drag(self, event):
        self.move_sidebar_scrollbar_thumb(event.y - getattr(self, "sidebar_scroll_drag_offset", 0))
        return "break"

    def move_sidebar_scrollbar_thumb(self, thumb_top):
        if not hasattr(self, "sidebar_canvas") or not self.sidebar_canvas.winfo_exists():
            return
        _y1, _y2, thumb_h, track_top, track_height = self.get_sidebar_scrollbar_geometry()
        first = max(0.0, min(getattr(self, "sidebar_scroll_first", 0.0), 1.0))
        last = max(first, min(getattr(self, "sidebar_scroll_last", 1.0), 1.0))
        visible = max(last - first, 0.03)
        travel = max(track_height - thumb_h, 1)
        fraction = max(0.0, min((thumb_top - track_top) / travel, 1.0)) * max(1.0 - visible, 0.0)
        self.sidebar_canvas.yview_moveto(fraction)
        self.draw_sidebar_scrollbar()

    def _sidebar_section(self, parent, row, text, color):
        tk.Label(
            parent,
            text=text if text == "基础四件套" else f"✦ {text}",
            bg=self.colors["sidebar"],
            fg=color,
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
        ).grid(row=row, column=0, sticky="ew", padx=self.layout_value("sidebar_section_pad", 20), pady=(6, 4))

    def _divider(self, parent, row):
        tk.Frame(parent, bg=self.colors["sidebar_line"], height=1).grid(row=row, column=0, sticky="ew", pady=(3, 5))

    def _nav_card(self, parent, row, title, subtitle, accent, icon, command=None, active=False, flow_step=1, variant="tool", padx=16, pady=(0, 6), width=222):
        if command is None:
            command = lambda title=title: messagebox.showinfo("功能预留", f"“{title}”入口已经放好，后续可以继续接入具体功能。")

        def wrapped_command(title=title, command=command, flow_step=flow_step, variant=variant):
            if not self.require_login_for_feature(title):
                return
            if title == getattr(self, "active_nav_title", "") and getattr(self, "active_module", "") != "locked":
                return
            self._set_nav_active(title)
            self._set_top_active(flow_step)
            self._set_top_steps_visible(variant == "source")
            task_text = f"{flow_step:02d} {title}" if variant == "source" else title
            self.current_task_label.configure(text=task_text)
            command()

        card = NavCard(parent, self.colors, title, subtitle, accent, icon, wrapped_command, active, variant=variant, width=width)
        card.grid(row=row, column=0, sticky="ew", padx=padx, pady=pady)
        self.nav_cards[title] = card

    def open_shuying_tutorial(self):
        webbrowser.open(SHUYING_TUTORIAL_URL)

    def open_shuying_toolbox(self):
        webbrowser.open(SHUYING_TOOLBOX_URL)

    def open_original_footage_site(self):
        webbrowser.open(ORIGINAL_FOOTAGE_URL)

    def get_app_version_label(self):
        try:
            text = Path(VERSION_INFO_PATH).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return ""
        match = re.search(r"StringStruct\('FileVersion',\s*'([^']+)'\)", text)
        if not match:
            match = re.search(r"filevers=\((\d+),\s*(\d+),\s*(\d+),\s*(\d+)\)", text)
            if match:
                return "v" + ".".join(match.groups())
            return ""
        version = str(match.group(1) or "").strip()
        return f"v{version}" if version else ""
