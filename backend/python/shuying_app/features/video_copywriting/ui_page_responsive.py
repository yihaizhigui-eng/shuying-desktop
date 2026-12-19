# -*- coding: utf-8 -*-
"""Video copywriting page responsive layout."""

from __future__ import annotations


class VideoCopywritingUIResponsiveMixin:
    def apply_video_copywriting_responsive(self, width):
        if not hasattr(self, "video_copywriting_shell") or not self.video_copywriting_shell.winfo_exists():
            return
        narrow = width < 920
        shell = self.video_copywriting_shell
        shell.grid_configure(padx=(0, 0), pady=(0, 0))
        if narrow:
            shell.columnconfigure(0, weight=1, minsize=0)
            shell.columnconfigure(1, weight=1, minsize=0)
            self.video_copywriting_left_panel.grid_configure(row=0, column=0, sticky="nsew", padx=(0, 0), pady=(0, 10))
            self.video_copywriting_right_panel.grid_configure(row=1, column=0, sticky="nsew", padx=(0, 0), pady=(0, 0))
            shell.rowconfigure(0, weight=0)
            shell.rowconfigure(1, weight=1)
            if hasattr(self, "video_copywriting_preview_canvas"):
                self.video_copywriting_preview_canvas.configure(height=210)
        else:
            shell.columnconfigure(0, weight=0, minsize=322)
            shell.columnconfigure(1, weight=1, minsize=420)
            self.video_copywriting_left_panel.grid_configure(row=0, column=0, sticky="nsw", padx=(0, 12), pady=(0, 0))
            self.video_copywriting_right_panel.grid_configure(row=0, column=1, sticky="nsew", padx=(0, 0), pady=(0, 0))
            shell.rowconfigure(0, weight=1)
            shell.rowconfigure(1, weight=0)
            if hasattr(self, "video_copywriting_preview_canvas"):
                self.video_copywriting_preview_canvas.configure(height=184)
        self.draw_video_copywriting_preview()
