# -*- coding: utf-8 -*-
"""Main window sizing and root layout helpers."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox

from shuying_app.app.startup_errors import mark_startup_ready, write_startup_trace
from shuying_app.ui.components.drawing import rounded_rect
from shuying_app.ui.components.widgets import (
    AvatarIcon,
    BrandLogo,
    NavCard,
    RemainingDaysPill,
    SidebarGroup,
    TopFlowItem,
)


class LayoutWindowMixin:
    def reveal_startup_window(self):
        write_startup_trace("reveal_startup_window enter")
        if self.startup_window_revealed:
            write_startup_trace("reveal_startup_window skipped already revealed")
            return True
        try:
            write_startup_trace("reveal_startup_window update/deiconify begin")
            self.update_idletasks()
            self.deiconify()
            self.update_idletasks()
            self.lift()
            viewable = bool(self.winfo_viewable())
            try:
                state = self.state()
            except Exception as state_error:
                state = f"error:{type(state_error).__name__}:{state_error}"
            write_startup_trace(f"reveal_startup_window after lift viewable={viewable} state={state}")
            if not viewable:
                raise tk.TclError("主窗口执行 deiconify 后仍不可见。")
        except Exception as error:
            write_startup_trace(f"reveal_startup_window exception {type(error).__name__}: {error}")
            self.startup_window_revealed = False
            self.startup_window_error = error
            try:
                self.destroy()
            except Exception:
                pass
            return False
        self.startup_window_revealed = True
        write_startup_trace("reveal_startup_window mark ready")
        mark_startup_ready()
        write_startup_trace("reveal_startup_window ready complete")
        return True

    def configure_adaptive_window(self):
        self.update_idletasks()
        screen_w = max(int(self.winfo_screenwidth() or 1420), 900)
        screen_h = max(int(self.winfo_screenheight() or 890), 560)
        compact = screen_w < 1500 or screen_h < 900
        very_compact = screen_w < 1280 or screen_h < 760
        sidebar_width = 220 if very_compact else 232 if compact else 255
        sidebar_pad = 12 if compact else 16
        source_card_width = max(sidebar_width - sidebar_pad * 2, 190)
        inner_card_width = max(source_card_width - 20, 176)
        body_pad = 12 if very_compact else 16 if compact else 24
        topbar_pad = 10 if very_compact else 14 if compact else 24

        self.compact_layout = compact
        self.very_compact_layout = very_compact
        self.layout_metrics = {
            "sidebar_width": sidebar_width,
            "sidebar_pad": sidebar_pad,
            "sidebar_section_pad": 14 if compact else 20,
            "sidebar_source_card_width": source_card_width,
            "sidebar_inner_card_width": inner_card_width,
            "sidebar_brand_font": 15 if compact else 17,
            "body_pad": body_pad,
            "topbar_pad": topbar_pad,
            "topbar_height": 52 if compact else 56,
            "login_panel_pad": 24 if compact else 64,
        }

        target_w = min(1420, max(min(1280, screen_w - 24), int(screen_w * 0.92)))
        target_h = min(890, max(min(760, screen_h - 60), int(screen_h * 0.88)))
        min_w = min(1180, max(900, int(screen_w * 0.72)))
        min_h = min(760, max(540, int(screen_h * 0.68)))
        target_w = max(min(target_w, screen_w - 8), min_w)
        target_h = max(min(target_h, screen_h - 40), min_h)
        x = max((screen_w - target_w) // 2, 0)
        y = max((screen_h - target_h) // 2, 0)
        self.geometry(f"{target_w}x{target_h}+{x}+{y}")
        self.minsize(min_w, min_h)

    def layout_value(self, name, default):
        return getattr(self, "layout_metrics", {}).get(name, default)

    def _build_layout(self):
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self._build_sidebar()
        self._build_main()
