# -*- coding: utf-8 -*-
"""Registration dialog page construction."""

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


def configure_auth_register_page_dependencies(**deps):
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


class AuthRegisterPageMixin:
        def open_register_dialog(self):
            if self.register_dialog and self.register_dialog.winfo_exists():
                self.register_dialog.lift()
                self.register_dialog.focus_force()
                return

            dialog = tk.Toplevel(self)
            dialog.title("注册账号")
            dialog.configure(bg="#ffffff")
            dialog.transient(self)
            dialog.grab_set()
            dialog.resizable(False, False)
            self.center_dialog(dialog, 418, 550)
            self.register_dialog = dialog

            def close_dialog():
                if self.register_submit_in_progress:
                    return
                self.hide_login_loading_overlay()
                self.cancel_register_email_code_countdown()
                self.register_email_code_sending = False
                self.register_dialog = None
                dialog.destroy()

            self.install_window_manager_app_close(dialog, close_dialog)

            head = tk.Frame(dialog, bg="#ffffff")
            head.pack(fill=tk.X, padx=18, pady=(18, 12))
            head.columnconfigure(0, weight=1)
            tk.Label(head, text="注册账号", bg="#ffffff", fg="#30343b", font=("Microsoft YaHei UI", 10)).grid(row=0, column=0, sticky="w")
            tk.Frame(dialog, bg="#edf0f4", height=1).pack(fill=tk.X)

            form = tk.Frame(dialog, bg="#ffffff")
            form.pack(fill=tk.BOTH, expand=True, padx=17, pady=(18, 0))
            form.columnconfigure(0, weight=1)

            tk.Label(
                form,
                text="只需输入 QQ 号，系统会自动补 @qq.com，注册后不可修改",
                bg="#ffffff",
                fg="#ff4d4f",
                font=("Microsoft YaHei UI", 10, "bold"),
                anchor="w",
            ).grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))

            email_var = tk.StringVar()
            captcha_var = tk.StringVar()
            email_code_var = tk.StringVar()
            password_var = tk.StringVar()
            activation_code_var = tk.StringVar()

            self._auth_qq_prefix_entry(form, email_var).grid(row=1, column=0, columnspan=2, sticky="ew")

            captcha_row = tk.Frame(form, bg="#ffffff")
            captcha_row.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(16, 0))
            captcha_row.columnconfigure(1, weight=1)
            captcha_canvas = tk.Canvas(captcha_row, width=116, height=38, bg="#d8d8d8", highlightthickness=1, highlightbackground="#d6dbe3")
            captcha_canvas.grid(row=0, column=0, sticky="w")
            tk.Button(
                captcha_row,
                text="刷新验证码",
                command=lambda: self.refresh_register_captcha(captcha_canvas),
                bd=1,
                relief=tk.SOLID,
                bg="#ffffff",
                fg="#8a9099",
                activebackground="#f6f8fb",
                activeforeground="#666",
                cursor="hand2",
                font=("Microsoft YaHei UI", 9),
                padx=18,
                pady=7,
            ).grid(row=0, column=1, sticky="w", padx=(10, 0))
            self.refresh_register_captcha(captcha_canvas)

            self._auth_entry(form, captcha_var, "图形验证码").grid(row=3, column=0, columnspan=2, sticky="ew", pady=(16, 0), ipady=9)

            email_code_row = tk.Frame(form, bg="#ffffff")
            email_code_row.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(16, 0))
            email_code_row.columnconfigure(0, weight=1)
            self._auth_entry(email_code_row, email_code_var, "邮箱验证码").grid(row=0, column=0, sticky="ew", ipady=9)
            send_code_button = tk.Button(
                email_code_row,
                text="发送验证码",
                command=lambda: self.send_register_email_code(email_var.get(), captcha_var.get(), send_code_button),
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

            self._auth_entry(
                form,
                password_var,
                "登录密码",
                show="*",
                allow_masked_placeholder=True,
            ).grid(row=5, column=0, columnspan=2, sticky="ew", pady=(16, 0), ipady=9)
            self._auth_entry(form, activation_code_var, REGISTER_ACTIVATION_CODE_PLACEHOLDER).grid(
                row=6, column=0, columnspan=2, sticky="ew", pady=(16, 0), ipady=9
            )

            bottom = tk.Frame(form, bg="#ffffff")
            bottom.grid(row=7, column=0, columnspan=2, sticky="e", pady=(18, 0))
            tk.Button(
                bottom,
                text="立即注册",
                command=lambda: self.submit_register_dialog(
                    email_var.get(), captcha_var.get(), email_code_var.get(), password_var.get(), activation_code_var.get(), dialog
                ),
                bd=0,
                bg="#1e9bff",
                fg="#ffffff",
                activebackground="#1488e6",
                activeforeground="#ffffff",
                cursor="hand2",
                font=("Microsoft YaHei UI", 10, "bold"),
                padx=22,
                pady=8,
            ).pack(side=tk.LEFT, padx=(0, 10))
            tk.Button(
                bottom,
                text="取消",
                command=close_dialog,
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
