# -*- coding: utf-8 -*-
"""Member center username editing helpers."""

from __future__ import annotations

import math
import random
import re
import threading
import time
import tkinter as tk
from datetime import date
from tkinter import messagebox

from shuying_app.ui.components.widgets import OcrPillButton, StyledDropdown

_deps = {}
AUTH_SERVER_URL = ""
LICENSE_CARD_LABELS = ()
REGISTER_ACTIVATION_CODE_PLACEHOLDER = ""
REGISTER_EMAIL_CODE_COOLDOWN_SECONDS = 60
AuthServerError = Exception


def configure_auth_member_center_profile_dependencies(**deps):
    global AUTH_SERVER_URL, LICENSE_CARD_LABELS, REGISTER_ACTIVATION_CODE_PLACEHOLDER, REGISTER_EMAIL_CODE_COOLDOWN_SECONDS, AuthServerError
    _deps.update(deps)
    AUTH_SERVER_URL = deps.get("AUTH_SERVER_URL", AUTH_SERVER_URL)
    LICENSE_CARD_LABELS = deps.get("LICENSE_CARD_LABELS", LICENSE_CARD_LABELS)
    REGISTER_ACTIVATION_CODE_PLACEHOLDER = deps.get("REGISTER_ACTIVATION_CODE_PLACEHOLDER", REGISTER_ACTIVATION_CODE_PLACEHOLDER)
    REGISTER_EMAIL_CODE_COOLDOWN_SECONDS = deps.get("REGISTER_EMAIL_CODE_COOLDOWN_SECONDS", REGISTER_EMAIL_CODE_COOLDOWN_SECONDS)
    AuthServerError = deps.get("AuthServerError", AuthServerError)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"auth dialog dependency not configured: {name}")
    return value



def build_license_display(*args, **kwargs):
    return _dep("build_license_display")(*args, **kwargs)


def call_auth_server(*args, **kwargs):
    return _dep("call_auth_server")(*args, **kwargs)


def clear_login_credential_cache(*args, **kwargs):
    return _dep("clear_login_credential_cache")(*args, **kwargs)


def format_auth_server_error_message(*args, **kwargs):
    return _dep("format_auth_server_error_message")(*args, **kwargs)


def get_license_card_label(*args, **kwargs):
    return _dep("get_license_card_label")(*args, **kwargs)


def get_license_card_type_from_label(*args, **kwargs):
    return _dep("get_license_card_type_from_label")(*args, **kwargs)


def is_membership_valid_status(*args, **kwargs):
    return _dep("is_membership_valid_status")(*args, **kwargs)


def load_license_status(*args, **kwargs):
    return _dep("load_license_status")(*args, **kwargs)


def load_login_credential_cache(*args, **kwargs):
    return _dep("load_login_credential_cache")(*args, **kwargs)


def merge_auth_subscription_status(*args, **kwargs):
    return _dep("merge_auth_subscription_status")(*args, **kwargs)


def normalize_license_status(*args, **kwargs):
    return _dep("normalize_license_status")(*args, **kwargs)


def parse_license_expiry(*args, **kwargs):
    return _dep("parse_license_expiry")(*args, **kwargs)


def rounded_rect(*args, **kwargs):
    return _dep("rounded_rect")(*args, **kwargs)


def save_license_status(*args, **kwargs):
    return _dep("save_license_status")(*args, **kwargs)


def save_login_credential_cache(*args, **kwargs):
    return _dep("save_login_credential_cache")(*args, **kwargs)


class AuthMemberCenterProfileMixin:
    def open_member_name_dialog(self):
        self.license_status = normalize_license_status(load_license_status())
        if not self.license_status.get("logged_in") or not self.license_status.get("access_token"):
            messagebox.showinfo("修改用户名", "请先登录账号后再修改用户名。")
            self.open_login_dialog()
            return
        if getattr(self, "member_name_dialog", None) and self.member_name_dialog.winfo_exists():
            self.member_name_dialog.lift()
            self.member_name_dialog.focus_force()
            return

        parent = self.member_center_dialog if self.member_center_dialog and self.member_center_dialog.winfo_exists() else self
        dialog = tk.Toplevel(parent)
        dialog.title("修改用户名")
        dialog.configure(bg="#ffffff")
        dialog.transient(parent)
        dialog.grab_set()
        dialog.resizable(False, False)
        self.center_dialog(dialog, 430, 236)
        self.member_name_dialog = dialog

        def close_dialog():
            self.member_name_dialog = None
            dialog.destroy()
            if self.member_center_dialog and self.member_center_dialog.winfo_exists():
                try:
                    self.member_center_dialog.grab_set()
                except tk.TclError:
                    pass

        self.install_window_manager_app_close(dialog, close_dialog)

        head = tk.Frame(dialog, bg="#ffffff")
        head.pack(fill=tk.X, padx=18, pady=(18, 12))
        head.columnconfigure(0, weight=1)
        tk.Label(head, text="修改用户名", bg="#ffffff", fg="#30343b", font=("Microsoft YaHei UI", 11, "bold")).grid(
            row=0, column=0, sticky="w"
        )
        tk.Button(
            head,
            text="×",
            command=close_dialog,
            bd=0,
            bg="#ffffff",
            fg="#444444",
            activebackground="#ffffff",
            activeforeground="#111111",
            cursor="hand2",
            font=("Microsoft YaHei UI", 16),
        ).grid(row=0, column=1, sticky="e")
        tk.Frame(dialog, bg="#edf0f4", height=1).pack(fill=tk.X)

        form = tk.Frame(dialog, bg="#ffffff")
        form.pack(fill=tk.BOTH, expand=True, padx=22, pady=(20, 0))
        form.columnconfigure(0, weight=1)

        current_name = str(self.license_status.get("username") or "").strip()
        if current_name == "-":
            current_name = ""
        name_var = tk.StringVar(value=current_name)
        entry = tk.Entry(
            form,
            textvariable=name_var,
            bd=0,
            bg="#f8fafc",
            fg="#111827",
            insertbackground="#1e9bff",
            relief=tk.FLAT,
            highlightthickness=1,
            highlightbackground="#dbe3ef",
            highlightcolor="#1e9bff",
            font=("Microsoft YaHei UI", 10),
        )
        entry.grid(row=0, column=0, sticky="ew", ipady=9)

        status_label = tk.Label(
            form,
            text="仅用于会员中心展示，不影响登录邮箱。",
            bg="#ffffff",
            fg="#8a9099",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        )
        status_label.grid(row=1, column=0, sticky="ew", pady=(10, 16))

        tk.Button(
            form,
            text="保存用户名",
            command=lambda: self.save_member_username_from_dialog(name_var.get(), status_label, close_dialog),
            bd=0,
            bg="#1e9bff",
            fg="#ffffff",
            activebackground="#1488e6",
            activeforeground="#ffffff",
            cursor="hand2",
            font=("Microsoft YaHei UI", 10, "bold"),
            pady=9,
        ).grid(row=2, column=0, sticky="ew")

        entry.focus_set()
        entry.selection_range(0, tk.END)

    def save_member_username_from_dialog(self, raw_name, status_label=None, close_dialog=None):
        name = str(raw_name or "").strip()
        if not name or name == "-":
            if status_label and status_label.winfo_exists():
                status_label.configure(text="请填写用户名。", fg="#ef4444")
            return
        if len(name) > 20:
            if status_label and status_label.winfo_exists():
                status_label.configure(text="用户名最多 20 个字符。", fg="#ef4444")
            return
        if any(ord(char) < 32 for char in name):
            if status_label and status_label.winfo_exists():
                status_label.configure(text="用户名不能包含换行或控制字符。", fg="#ef4444")
            return

        status = dict(normalize_license_status(load_license_status()))
        if not status.get("logged_in") or not status.get("access_token"):
            messagebox.showinfo("修改用户名", "登录状态已失效，请重新登录后再修改用户名。")
            return
        status["username"] = name
        try:
            self.license_status = save_license_status(status)
        except OSError as error:
            if status_label and status_label.winfo_exists():
                status_label.configure(text=f"保存失败：{error}", fg="#ef4444")
            return

        if hasattr(self, "member_username_value_label") and self.member_username_value_label and self.member_username_value_label.winfo_exists():
            self.member_username_value_label.configure(text=name)
        if hasattr(self, "target_hero_name_label") and self.target_hero_name_label.winfo_exists():
            self.target_hero_name_label.configure(text=self.get_target_hero_name_text())
        if hasattr(self, "target_stamp") and self.target_stamp and self.target_stamp.winfo_exists():
            self.target_stamp.set_text(self.get_user_stamp_text())
        if close_dialog:
            close_dialog()
        messagebox.showinfo("修改用户名", "用户名已保存。")

    def open_member_name_placeholder(self):
        self.open_member_name_dialog()
