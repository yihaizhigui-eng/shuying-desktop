# -*- coding: utf-8 -*-
"""Profile menu popover helpers."""

from __future__ import annotations

import re
import threading
import time
import tkinter as tk
from datetime import datetime
from tkinter import messagebox

from shuying_app.ui.components.widgets import AvatarIcon, NavCard, ProviderChoiceButton, TopFlowItem

_deps = {}


def configure_profile_menu_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"backend console dependency not configured: {name}")
    return value


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class ProfileMenuMixin:
    def toggle_profile_menu(self):
        if self.profile_menu and self.profile_menu.winfo_exists():
            self.close_profile_menu()
            return
        self.open_profile_menu()

    def open_profile_menu(self):
        if not hasattr(self, "avatar_icon"):
            return

        width = 150
        logged_in = self.is_user_logged_in()
        height = 244 if logged_in else 198
        x = self.avatar_icon.winfo_rootx() - self.winfo_rootx() + self.avatar_icon.winfo_width() - width
        y = self.avatar_icon.winfo_rooty() - self.winfo_rooty() + self.avatar_icon.winfo_height() + 6
        x = min(max(x, 8), max(self.winfo_width() - width - 8, 8))
        y = min(max(y, 8), max(self.winfo_height() - height - 8, 8))

        menu = tk.Frame(self, bg="#22304a", highlightthickness=1, highlightbackground="#2c3d58")
        self.profile_menu = menu
        menu.place(x=x, y=y, width=width, height=height)
        menu.lift()

        shell = tk.Frame(menu, bg="#0d1424")
        shell.pack(fill=tk.BOTH, expand=True, padx=1, pady=1)
        if logged_in:
            items = [
                ("API设置", self.open_settings_from_profile_menu),
                ("会员中心", self.open_member_center_from_profile_menu),
                ("检查更新", self.check_update_from_profile_menu),
                ("后台", self.open_backend_console_from_profile_menu),
                ("注销", self.logout_from_profile_menu),
            ]
        else:
            items = [
                ("登录", self.open_login_placeholder),
                ("API设置", self.open_settings_from_profile_menu),
                ("会员中心", self.open_member_center_from_profile_menu),
                ("检查更新", self.check_update_from_profile_menu),
            ]
        for index, (text, command) in enumerate(items):
            pady = (8, 4) if index == 0 else (0, 8) if index == len(items) - 1 else (0, 4)
            self._profile_menu_item(shell, text, command).pack(fill=tk.X, padx=8, pady=pady)
        menu.bind("<Enter>", lambda _event: self.cancel_profile_menu_close())
        menu.bind("<Leave>", lambda _event: self.schedule_close_profile_menu())
        if not getattr(self.avatar_icon, "_profile_menu_bound", False):
            self.avatar_icon.bind("<Enter>", lambda _event: self.cancel_profile_menu_close(), add="+")
            self.avatar_icon.bind("<Leave>", lambda _event: self.schedule_close_profile_menu(), add="+")
            self.avatar_icon._profile_menu_bound = True

    def _profile_menu_item(self, parent, text, command):
        button = tk.Button(
            parent,
            text=text,
            command=command,
            bd=0,
            relief=tk.FLAT,
            bg="#101c2d",
            fg="#f4f7fb",
            activebackground="#173452",
            activeforeground="#ffffff",
            cursor="hand2",
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
            padx=18,
            pady=10,
        )
        return button

    def check_update_from_profile_menu(self):
        self.close_profile_menu()
        current_version = ""
        version_getter = getattr(self, "get_app_version_label", None)
        if callable(version_getter):
            try:
                current_version = version_getter()
            except Exception:
                current_version = ""
        if not current_version:
            current_version = "当前版本"
        messagebox.showinfo(
            "检查更新",
            (
                f"{current_version}\n\n"
                "已打开 PC 客户端的检查更新入口。\n"
                "服务器接好后，这里会读取 latest.json，判断是否有新版本、是否强制更新，"
                "并引导用户下载并重启安装。"
            ),
            parent=self,
        )

    def close_profile_menu(self):
        if self.profile_menu_close_job:
            self.after_cancel(self.profile_menu_close_job)
            self.profile_menu_close_job = None
        if self.profile_menu and self.profile_menu.winfo_exists():
            self.profile_menu.destroy()
        self.profile_menu = None

    def schedule_close_profile_menu(self):
        if not self.profile_menu or not self.profile_menu.winfo_exists():
            return
        self.cancel_profile_menu_close()
        self.profile_menu_close_job = self.after(180, self.close_profile_menu_if_pointer_outside)

    def cancel_profile_menu_close(self):
        if self.profile_menu_close_job:
            self.after_cancel(self.profile_menu_close_job)
            self.profile_menu_close_job = None

    def close_profile_menu_if_pointer_outside(self):
        self.profile_menu_close_job = None
        if not self.profile_menu or not self.profile_menu.winfo_exists():
            return
        x = self.winfo_pointerx()
        y = self.winfo_pointery()
        for widget in (self.avatar_icon, self.profile_menu):
            left = widget.winfo_rootx()
            top = widget.winfo_rooty()
            right = left + widget.winfo_width()
            bottom = top + widget.winfo_height()
            if left <= x <= right and top <= y <= bottom:
                return
        self.close_profile_menu()
