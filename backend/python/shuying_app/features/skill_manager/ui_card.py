# -*- coding: utf-8 -*-
"""Skill manager list card widget."""

from __future__ import annotations

import tkinter as tk

from shuying_app.ui.components.widgets import get_icon, rounded_rect


class SkillManagerCard(tk.Canvas):
    CARD_HEIGHT = 142
    CARD_BODY_HEIGHT = 136
    ACTION_Y1 = 46
    ACTION_Y2 = 76

    def __init__(self, parent, owner, item):
        super().__init__(parent, height=self.CARD_HEIGHT, bg=parent["bg"], highlightthickness=0, cursor="hand2")
        self.owner = owner
        self.item = item
        self.hover = False
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Configure>", lambda _event: self.draw())
        self.bind("<Button-1>", self._click)
        self.bind("<MouseWheel>", self.owner._on_skill_manager_list_mousewheel)
        self.bind("<Button-4>", lambda _event: self.owner._on_skill_manager_list_mousewheel_delta(-1))
        self.bind("<Button-5>", lambda _event: self.owner._on_skill_manager_list_mousewheel_delta(1))
        self.draw()

    def _enter(self, _event=None):
        self.hover = True
        self.draw()

    def _leave(self, _event=None):
        self.hover = False
        self.draw()

    def _click(self, event):
        width = max(self.winfo_width(), 680)
        read_only = bool(getattr(self.item, "read_only", False))
        if hasattr(self.owner, "is_read_only_client_skill"):
            read_only = read_only or self.owner.is_read_only_client_skill(self.item)
        if read_only:
            return
        if width - 252 <= event.x <= width - 148 and self.ACTION_Y1 <= event.y <= self.ACTION_Y2:
            self.owner.delete_client_skill(self.item)
            return
        if width - 132 <= event.x <= width - 28 and self.ACTION_Y1 <= event.y <= self.ACTION_Y2:
            self.owner.open_client_skill_item_path(self.item)

    def draw(self):
        self.delete("all")
        width = max(self.winfo_width(), 680)
        accent = "#21d7f3" if self.item.source == "内置" else "#17b86a"
        bg = "#101827" if self.hover else "#0d1522"
        outline = accent if self.hover else "#273247"
        rounded_rect(self, 0, 0, width - 1, self.CARD_BODY_HEIGHT, 14, bg, outline, 1)

        rounded_rect(self, 18, 18, 56, 56, 11, "#0f2b3a" if self.item.source == "内置" else "#123326", None)
        self.create_image(37, 37, image=get_icon("grid", "white", 20))

        title = self.item.display_name or self.item.name
        if title != self.item.name:
            title = f"{title}  ·  {self.item.name}"
        if len(title) > 36:
            title = title[:34] + "..."
        self.create_text(70, 20, text=title, anchor="nw", fill="#f8fafc", font=("Microsoft YaHei UI", 12, "bold"))

        badge_fill = "#0b3a4a" if self.item.source == "内置" else "#103723"
        badge_outline = "#155e75" if self.item.source == "内置" else "#166534"
        rounded_rect(self, 70, 48, 128, 72, 8, badge_fill, badge_outline, 1)
        self.create_text(99, 60, text=self.item.source, fill=accent, font=("Microsoft YaHei UI", 8, "bold"))
        rounded_rect(self, 138, 48, 210, 72, 8, "#111827", "#334155", 1)
        status_ok = self.item.status in {"可用", "已加密"}
        self.create_text(174, 60, text=self.item.status, fill="#86efac" if status_ok else "#fbbf24", font=("Microsoft YaHei UI", 8, "bold"))

        description = self.item.description or "这个 Skill 缺少中文简介，建议补齐 SKILL.md 里的 description_zh。"
        hints = []
        if getattr(self.item, "auto_apply", False):
            hints.append("自动调用")
        modes = [str(item or "").strip() for item in (getattr(self.item, "modes", ()) or ()) if str(item or "").strip()]
        if modes:
            hints.append("流程：" + "、".join(modes[:3]))
        triggers = [str(item or "").strip() for item in (getattr(self.item, "triggers", ()) or ()) if str(item or "").strip()]
        if triggers:
            hints.append("触发：" + "、".join(triggers[:4]))
        if hints:
            description = " | ".join(hints) + "。 " + description
        desc_width = max(260, width - 112)
        desc_limit = 96 if width < 760 else 138
        if len(description) > desc_limit:
            description = description[: desc_limit - 2] + "..."
        self.create_text(
            70,
            86,
            text=description,
            anchor="nw",
            width=desc_width,
            fill="#cbd5e1",
            font=("Microsoft YaHei UI", 9),
        )

        read_only = bool(getattr(self.item, "read_only", False))
        if hasattr(self.owner, "is_read_only_client_skill"):
            read_only = read_only or self.owner.is_read_only_client_skill(self.item)
        if read_only:
            rounded_rect(self, width - 252, self.ACTION_Y1, width - 28, self.ACTION_Y2, 8, "#182235", "#334155", 1)
            label = "后台隐藏 · 只读" if getattr(self.item, "backend_hidden", False) else "只读资产 · 不可修改"
            self.create_text(width - 140, self.ACTION_Y1 + 15, text=label, fill="#bae6fd", font=("Microsoft YaHei UI", 9, "bold"))
        else:
            rounded_rect(self, width - 252, self.ACTION_Y1, width - 148, self.ACTION_Y2, 8, "#2a1320", "#7f1d1d", 1)
            self.create_text(width - 200, self.ACTION_Y1 + 15, text="删除", fill="#fecaca", font=("Microsoft YaHei UI", 9, "bold"))
            rounded_rect(self, width - 132, self.ACTION_Y1, width - 28, self.ACTION_Y2, 8, "#182235", "#334155", 1)
            self.create_text(width - 80, self.ACTION_Y1 + 15, text="打开目录", fill="#dbeafe", font=("Microsoft YaHei UI", 9, "bold"))
