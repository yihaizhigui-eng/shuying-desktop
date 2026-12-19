# -*- coding: utf-8 -*-
"""Password reset dialog page construction."""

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


def configure_auth_password_reset_page_dependencies(**deps):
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


class AuthPasswordResetPageMixin:
        def open_password_reset_dialog(self, initial_email="", mode="reset"):
            mode = "change" if str(mode or "").strip().lower() == "change" else "reset"
            if self.password_reset_dialog and self.password_reset_dialog.winfo_exists():
                self.password_reset_dialog.lift()
                self.password_reset_dialog.focus_force()
                return

            dialog_title = "修改密码" if mode == "change" else "找回密码"
            dialog = tk.Toplevel(self)
            dialog.title(dialog_title)
            dialog.configure(bg="#ffffff")
            dialog.transient(self)
            dialog.grab_set()
            dialog.resizable(False, False)
            self.center_dialog(dialog, 418, 468)
            self.password_reset_dialog = dialog
            self.password_reset_dialog_mode = mode

            def close_dialog(open_login=False):
                if self.password_reset_submit_in_progress:
                    return
                self.hide_login_loading_overlay()
                self.cancel_password_reset_email_code_countdown()
                self.password_reset_email_code_sending = False
                self.password_reset_dialog = None
                self.password_reset_dialog_mode = "reset"
                dialog.destroy()
                if open_login:
                    self.open_login_dialog()

            self.install_window_manager_app_close(dialog, close_dialog)

            head = tk.Frame(dialog, bg="#ffffff")
            head.pack(fill=tk.X, padx=18, pady=(18, 12))
            head.columnconfigure(0, weight=1)
            tk.Label(head, text=dialog_title, bg="#ffffff", fg="#30343b", font=("Microsoft YaHei UI", 10)).grid(row=0, column=0, sticky="w")
            tk.Button(
                head,
                text="×",
                command=close_dialog,
                bd=0,
                bg="#ffffff",
                fg="#444",
                activebackground="#ffffff",
                activeforeground="#111",
                cursor="hand2",
                font=("Microsoft YaHei UI", 16),
            ).grid(row=0, column=1, sticky="e")
            tk.Frame(dialog, bg="#edf0f4", height=1).pack(fill=tk.X)

            form = tk.Frame(dialog, bg="#ffffff")
            form.pack(fill=tk.BOTH, expand=True, padx=17, pady=(18, 0))
            form.columnconfigure(0, weight=1)

            email_var = tk.StringVar(value=self.get_qq_email_prefix(initial_email))
            email_code_var = tk.StringVar()
            password_var = tk.StringVar()
            confirm_password_var = tk.StringVar()

            account_entry = self._auth_qq_prefix_entry(form, email_var)
            account_entry.grid(row=0, column=0, columnspan=2, sticky="ew")
            if mode == "change":
                qq_entry = getattr(account_entry, "qq_entry", account_entry)
                qq_entry.configure(
                    state=tk.DISABLED,
                    disabledbackground="#f8fafc",
                    disabledforeground="#475569",
                )

            email_code_row = tk.Frame(form, bg="#ffffff")
            email_code_row.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(16, 0))
            email_code_row.columnconfigure(0, weight=1)
            email_code_entry = self._auth_entry(email_code_row, email_code_var, "邮箱验证码")
            email_code_entry.grid(row=0, column=0, sticky="ew", ipady=9)
            send_code_button = tk.Button(
                email_code_row,
                text="发送验证码",
                command=lambda: self.send_password_reset_email_code(email_var.get(), send_code_button, status_label),
                bd=1,
                relief=tk.SOLID,
                bg="#ffffff",
                fg="#8a9099",
                activebackground="#f6f8fb",
                activeforeground="#666",
                cursor="hand2",
                font=("Microsoft YaHei UI", 9),
                padx=18,
                pady=8,
            )
            send_code_button.grid(row=0, column=1, sticky="e", padx=(10, 0))

            password_field = tk.Frame(form, bg="#ffffff")
            password_field.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(14, 0))
            password_field.columnconfigure(0, weight=1)
            tk.Label(
                password_field,
                text="新密码",
                bg="#ffffff",
                fg="#64748b",
                font=("Microsoft YaHei UI", 9),
                anchor="w",
            ).grid(row=0, column=0, sticky="ew", pady=(0, 6))
            self._auth_entry(password_field, password_var, "", show="*").grid(
                row=1,
                column=0,
                sticky="ew",
                ipady=9,
            )

            confirm_password_field = tk.Frame(form, bg="#ffffff")
            confirm_password_field.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(12, 0))
            confirm_password_field.columnconfigure(0, weight=1)
            tk.Label(
                confirm_password_field,
                text="确认新密码",
                bg="#ffffff",
                fg="#64748b",
                font=("Microsoft YaHei UI", 9),
                anchor="w",
            ).grid(row=0, column=0, sticky="ew", pady=(0, 6))
            self._auth_entry(confirm_password_field, confirm_password_var, "", show="*").grid(
                row=1,
                column=0,
                sticky="ew",
                ipady=9,
            )
            status_label = tk.Label(
                form,
                text=(
                    "为保护账号安全，验证码会发送到当前登录 QQ 邮箱。"
                    if mode == "change"
                    else "验证码会发送到这个 QQ 邮箱，请填写后设置新密码。"
                ),
                bg="#ffffff",
                fg="#8a9099",
                font=("Microsoft YaHei UI", 9),
                anchor="w",
                justify=tk.LEFT,
            )
            status_label.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(10, 0))

            bottom = tk.Frame(form, bg="#ffffff")
            bottom.grid(row=5, column=0, columnspan=2, sticky="e", pady=(18, 0))
            tk.Button(
                bottom,
                text="确认修改",
                command=lambda: self.submit_password_reset_dialog(
                    email_var.get(),
                    email_code_var.get(),
                    password_var.get(),
                    confirm_password_var.get(),
                    dialog,
                    status_label,
                    mode,
                ),
                bd=0,
                bg="#1fb8aa",
                fg="#ffffff",
                activebackground="#18a79a",
                activeforeground="#ffffff",
                cursor="hand2",
                font=("Microsoft YaHei UI", 10, "bold"),
                padx=22,
                pady=8,
            ).pack(side=tk.LEFT, padx=(0, 10))
            tk.Button(
                bottom,
                text="取消" if mode == "change" else "返回登录",
                command=close_dialog if mode == "change" else lambda: close_dialog(open_login=True),
                bd=1,
                relief=tk.SOLID,
                bg="#ffffff",
                fg="#6a6f78",
                activebackground="#f6f8fb",
                cursor="hand2",
                font=("Microsoft YaHei UI", 10),
                padx=18,
                pady=7,
            ).pack(side=tk.LEFT)

            dialog.bind(
                "<Return>",
                lambda _event: self.submit_password_reset_dialog(
                    email_var.get(),
                    email_code_var.get(),
                    password_var.get(),
                    confirm_password_var.get(),
                    dialog,
                    status_label,
                    mode,
                ),
            )

            if email_var.get():
                email_code_entry.focus_set()
            else:
                getattr(account_entry, "qq_entry", account_entry).focus_set()
