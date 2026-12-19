# -*- coding: utf-8 -*-
"""Membership access checks and locked page UI."""

from __future__ import annotations

import threading
import time
import tkinter as tk
from tkinter import messagebox

from shuying_app.ui.components.widgets import StatusPill

_deps = {}
AUTH_SERVER_URL = ""
LICENSE_STATUS_CACHE_SECONDS = 0
AuthServerError = Exception


def configure_membership_access_dependencies(**deps):
    global _deps, AUTH_SERVER_URL, LICENSE_STATUS_CACHE_SECONDS, AuthServerError
    _deps.update(deps)
    AUTH_SERVER_URL = deps.get("AUTH_SERVER_URL", AUTH_SERVER_URL)
    LICENSE_STATUS_CACHE_SECONDS = deps.get("LICENSE_STATUS_CACHE_SECONDS", LICENSE_STATUS_CACHE_SECONDS)
    AuthServerError = deps.get("AuthServerError", AuthServerError)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"membership dependency not configured: {name}")
    return value



def build_license_display(*args, **kwargs):
    return _dep("build_license_display")(*args, **kwargs)


def call_auth_server(*args, **kwargs):
    return _dep("call_auth_server")(*args, **kwargs)


def compact_date_text(*args, **kwargs):
    return _dep("compact_date_text")(*args, **kwargs)


def format_auth_server_error_message(*args, **kwargs):
    return _dep("format_auth_server_error_message")(*args, **kwargs)


def get_local_device_id(*args, **kwargs):
    return _dep("get_local_device_id")(*args, **kwargs)


def get_local_device_name(*args, **kwargs):
    return _dep("get_local_device_name")(*args, **kwargs)


def is_membership_valid_status(*args, **kwargs):
    return _dep("is_membership_valid_status")(*args, **kwargs)


def load_license_status(*args, **kwargs):
    return _dep("load_license_status")(*args, **kwargs)


def load_login_credential_cache(*args, **kwargs):
    return _dep("load_login_credential_cache")(*args, **kwargs)


def merge_auth_device_status(*args, **kwargs):
    return _dep("merge_auth_device_status")(*args, **kwargs)


def merge_auth_subscription_status(*args, **kwargs):
    return _dep("merge_auth_subscription_status")(*args, **kwargs)


def normalize_license_status(*args, **kwargs):
    return _dep("normalize_license_status")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


def save_license_status(*args, **kwargs):
    return _dep("save_license_status")(*args, **kwargs)


def save_login_credential_cache(*args, **kwargs):
    return _dep("save_login_credential_cache")(*args, **kwargs)


class MembershipAccessMixin:
    def is_user_logged_in(self):
        self.license_status = load_license_status()
        return bool(normalize_license_status(self.license_status).get("logged_in"))

    def is_user_subscription_active(self, show_error=False):
        self.license_status = normalize_license_status(load_license_status())
        active = is_membership_valid_status(self.license_status)
        self.request_license_status_refresh(show_error=False, force=False)
        return active

    def require_login_for_feature(self, feature_name="该功能", show_message=True):
        if self.is_user_subscription_active(show_error=show_message):
            return True
        if show_message:
            status = normalize_license_status(self.license_status)
            if status.get("logged_in") and status.get("signed") and not status.get("device_authorized"):
                reason = status.get("device_error") or "本机机器码未获得当前账号授权。"
                messagebox.showinfo("设备未授权", f"{reason}\n请在已绑定的电脑上使用，或联系管理员处理设备名额。")
            elif status.get("logged_in"):
                messagebox.showinfo("请激活会员", f"当前账号未开通会员或会员已过期，请先在会员中心兑换激活码后再使用“{feature_name}”。")
            else:
                messagebox.showinfo("请先登录", f"请先登录账号并激活会员后再使用“{feature_name}”。")
        self.show_login_required_page()
        return False

    def show_login_required_page(self):
        status = normalize_license_status(getattr(self, "license_status", None) or load_license_status())
        device_blocked = bool(status.get("logged_in") and status.get("signed") and not status.get("device_authorized"))
        self.active_module = "locked"
        self._clear_body()
        self.body.columnconfigure(0, weight=1)
        for row in range(4):
            self.body.rowconfigure(row, weight=0)
        self.body.rowconfigure(2, weight=1)
        self._set_top_steps_visible(False)
        self._set_nav_active("")
        self.current_task_label.configure(text="请登录/激活")

        shell = tk.Frame(self.body, bg=self.colors["app"])
        shell.grid(row=0, column=0, sticky="nsew", pady=(28, 0))
        shell.columnconfigure(0, weight=1)

        panel = tk.Frame(shell, bg="#0d1424", highlightthickness=1, highlightbackground="#213049")
        panel.grid(row=0, column=0, sticky="ew", padx=self.layout_value("login_panel_pad", 64), ipady=34)
        panel.columnconfigure(0, weight=1)

        StatusPill(panel, self.colors, "#0d1424", text="账号提醒").grid(row=0, column=0, sticky="w", padx=28, pady=(22, 12))
        tk.Label(
            panel,
            text="本机设备未授权" if device_blocked else "请登录并激活会员后使用软件功能",
            bg="#0d1424",
            fg=self.colors["cyan"],
            font=("Microsoft YaHei UI", 25, "bold"),
            anchor="w",
        ).grid(row=1, column=0, sticky="ew", padx=28)
        tk.Label(
            panel,
            text=(
                status.get("device_error")
                or "当前账号最多绑定两台电脑，本机机器码不在已绑定设备中。"
                if device_blocked
                else "未登录、未开通会员或会员已过期时，寻找对标、视频提取、字幕提取、字幕核对、爆款洗稿等业务功能暂不可用。"
            ),
            bg="#0d1424",
            fg="#9fb2ca",
            font=("Microsoft YaHei UI", 12),
            anchor="w",
            wraplength=780,
        ).grid(row=2, column=0, sticky="ew", padx=28, pady=(14, 22))

        actions = tk.Frame(panel, bg="#0d1424")
        actions.grid(row=3, column=0, sticky="w", padx=28, pady=(0, 22))
        tk.Button(
            actions,
            text="打开会员中心",
            command=self.open_member_center,
            bd=0,
            bg="#1e9bff",
            fg="#ffffff",
            activebackground="#1488e6",
            activeforeground="#ffffff",
            cursor="hand2",
            font=("Microsoft YaHei UI", 10, "bold"),
            padx=22,
            pady=10,
        ).pack(side=tk.LEFT, padx=(0, 12))
        tk.Button(
            actions,
            text="账号登录",
            command=self.open_account_login_placeholder,
            bd=0,
            bg="#14b8a6",
            fg="#ffffff",
            activebackground="#0f9f92",
            activeforeground="#ffffff",
            cursor="hand2",
            font=("Microsoft YaHei UI", 10, "bold"),
            padx=22,
            pady=10,
        ).pack(side=tk.LEFT, padx=(0, 12))
        tk.Button(
            actions,
            text="会员续费",
            command=self.show_member_renewal_page,
            bd=0,
            bg="#f59e0b",
            fg="#ffffff",
            activebackground="#d97706",
            activeforeground="#ffffff",
            cursor="hand2",
            font=("Microsoft YaHei UI", 10, "bold"),
            padx=22,
            pady=10,
        ).pack(side=tk.LEFT)
