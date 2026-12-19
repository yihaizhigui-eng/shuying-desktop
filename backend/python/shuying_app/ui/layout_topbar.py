# -*- coding: utf-8 -*-
"""Main window topbar builder."""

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


class LayoutTopbarMixin:
    def _build_topbar(self, parent):
        topbar = tk.Frame(parent, bg="#06111d", height=self.layout_value("topbar_height", 56), highlightthickness=1, highlightbackground="#102037")
        topbar.grid(row=0, column=0, sticky="ew")
        topbar.grid_propagate(False)
        topbar.columnconfigure(0, weight=1)

        steps = tk.Frame(topbar, bg="#06111d")
        steps.grid(row=0, column=0, sticky="w", padx=self.layout_value("topbar_pad", 24))

        labels = {
            1: "寻找对标",
            2: "提取视频",
            3: "提取字幕",
            4: "字幕核对",
        }
        for step, text in labels.items():
            item = TopFlowItem(steps, self.colors, step, text, has_line=step < len(labels))
            item.pack(side=tk.LEFT, padx=(0, 10))
            self.top_step_buttons[step] = item

        right = tk.Frame(topbar, bg="#06111d")
        self.topbar = topbar
        self.top_steps_frame = steps
        self.top_right_frame = right
        right.grid(row=0, column=1, sticky="e", padx=self.layout_value("topbar_pad", 24))

        task = tk.Frame(right, bg="#06111d")
        self.top_task_frame = task
        task.pack(side=tk.LEFT, padx=(0, 16))
        tk.Label(task, text="当前功能", bg="#06111d", fg=self.colors["muted"], font=("Microsoft YaHei UI", 8)).pack(anchor="e")
        self.current_task_label = tk.Label(
            task,
            text="01 寻找对标",
            bg="#06111d",
            fg=self.colors["cyan"],
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        self.current_task_label.pack(anchor="e")

        status = RemainingDaysPill(right, self.colors, self.get_license_display())
        self.local_status_label = status
        status.pack(side=tk.LEFT)
        self.avatar_icon = AvatarIcon(right, self.colors, self.toggle_profile_menu)
        self.avatar_icon.pack(side=tk.LEFT, padx=(16, 0))
        topbar.bind("<Configure>", lambda _event: self.schedule_responsive_layout())
