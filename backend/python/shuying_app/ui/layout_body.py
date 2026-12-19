# -*- coding: utf-8 -*-
"""Main content body and scroll helpers."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox

from shuying_app.ui.components.drawing import rounded_rect
from shuying_app.ui.components.widgets import (
    AvatarIcon,
    BrandLogo,
    NavCard,
    RemainingDaysPill,
    SidebarGroup,
    TopFlowItem,
)


class LayoutBodyMixin:
    def _build_main(self):
        main = tk.Frame(self, bg=self.colors["app"])
        main.grid(row=0, column=1, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)

        self._build_topbar(main)

        self.body_shell = tk.Frame(main, bg=self.colors["app"])
        body_pad = self.layout_value("body_pad", 24)
        self.body_shell.grid(row=1, column=0, sticky="nsew", padx=body_pad, pady=(0, body_pad))
        self.body_shell.columnconfigure(0, weight=1)
        self.body_shell.rowconfigure(0, weight=1)

        self.body_canvas = tk.Canvas(self.body_shell, bg=self.colors["app"], highlightthickness=0)
        self.body_canvas.grid(row=0, column=0, sticky="nsew")

        self.body = tk.Frame(self.body_canvas, bg=self.colors["app"])
        self.body_window = self.body_canvas.create_window(0, 0, anchor="nw", window=self.body)
        self.body.bind("<Configure>", self._sync_body_scrollregion)
        self.body_canvas.bind("<Configure>", self._sync_body_width)
        self.body_canvas.bind("<MouseWheel>", self._on_body_mousewheel)
        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(2, weight=1)
        if self.is_user_subscription_active(show_error=False):
            self.show_target_page()
        elif self.has_cached_login_credentials():
            self.show_auto_login_page()
            self.start_cached_login()
        else:
            self.show_login_required_page()

    def _sync_body_scrollregion(self, _event=None):
        self.body_canvas.configure(scrollregion=self.body_canvas.bbox("all"))

    def _sync_body_window_size(self, event=None):
        if not hasattr(self, "body_canvas") or not hasattr(self, "body_window"):
            return
        width = max(getattr(event, "width", 0) or self.body_canvas.winfo_width(), 1)
        options = {"width": width}
        if self.is_body_scroll_locked():
            height = max(getattr(event, "height", 0) or self.body_canvas.winfo_height(), 1)
            options["height"] = height
            self.body_canvas.yview_moveto(0)
        else:
            options["height"] = 0
        self.body_canvas.itemconfigure(self.body_window, **options)

    def _sync_body_width(self, event):
        self._sync_body_window_size(event)
        self.schedule_responsive_layout()

    def _on_body_mousewheel(self, event):
        if self.is_body_scroll_locked():
            if isinstance(getattr(event, "widget", None), tk.Text):
                return None
            return "break"
        self.body_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        return "break"

    def is_body_scroll_locked(self):
        return getattr(self, "active_module", "") in {
            "dialogue",
            "video_copywriting",
            "voice_clone",
            "wash",
            "selected",
            "skill_manager",
        }

    def _bind_body_mousewheel_tree(self, widget):
        if isinstance(widget, tk.Text):
            return
        if not getattr(widget, "_body_wheel_bound", False):
            widget.bind("<MouseWheel>", self._on_body_mousewheel, add="+")
            widget._body_wheel_bound = True
        for child in widget.winfo_children():
            self._bind_body_mousewheel_tree(child)

    def _refresh_body_scrollregion(self):
        self.update_idletasks()
        if hasattr(self, "body_canvas") and self.body_canvas.winfo_exists():
            self.body_canvas.configure(scrollregion=self.body_canvas.bbox("all"))

    def _scroll_body_to_widget(self, widget, margin=18):
        if not widget.winfo_exists():
            return
        self._refresh_body_scrollregion()
        bbox = self.body_canvas.bbox("all")
        if not bbox:
            return
        widget_top = widget.winfo_rooty() - self.body.winfo_rooty()
        widget_bottom = widget_top + widget.winfo_height()
        visible_top = self.body_canvas.canvasy(0)
        visible_bottom = visible_top + self.body_canvas.winfo_height()
        target_top = None
        if widget_bottom + margin > visible_bottom:
            target_top = widget_bottom + margin - self.body_canvas.winfo_height()
        elif widget_top - margin < visible_top:
            target_top = widget_top - margin
        if target_top is None:
            return
        scroll_height = max(bbox[3] - bbox[1], 1)
        self.body_canvas.yview_moveto(max(0, target_top) / scroll_height)
