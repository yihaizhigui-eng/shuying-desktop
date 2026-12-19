# -*- coding: utf-8 -*-
"""Login dialog page construction."""

from __future__ import annotations

import tkinter as tk

_deps = {}
AUTH_SERVER_URL = ""
LICENSE_CARD_LABELS = ()
REGISTER_ACTIVATION_CODE_PLACEHOLDER = ""
REGISTER_EMAIL_CODE_COOLDOWN_SECONDS = 60
AuthServerError = Exception


def configure_auth_login_page_dependencies(**deps):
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

class AuthLoginPageMixin:
    def open_account_login_placeholder(self):
        self.open_login_dialog()

    def open_account_register_placeholder(self):
        self.open_register_dialog()

    def open_login_dialog(self):
        if self.login_dialog and self.login_dialog.winfo_exists():
            self.login_dialog.lift()
            self.login_dialog.focus_force()
            return

        dialog = tk.Toplevel(self)
        dialog.title("账号登录")
        dialog.configure(bg="#ffffff")
        dialog.transient(self)
        dialog.grab_set()
        dialog.resizable(False, False)
        self.center_dialog(dialog, 422, 331)
        self.login_dialog = dialog

        def close_dialog():
            if self.login_submit_in_progress:
                return
            self.hide_login_loading_overlay()
            self.login_dialog = None
            dialog.destroy()

        self.install_window_manager_app_close(dialog, close_dialog)

        head = tk.Frame(dialog, bg="#ffffff")
        head.pack(fill=tk.X, padx=18, pady=(18, 14))
        head.columnconfigure(0, weight=1)
        tk.Label(head, text="账号登录", bg="#ffffff", fg="#30343b", font=("Microsoft YaHei UI", 10)).grid(row=0, column=0, sticky="w")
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
        form.pack(fill=tk.BOTH, expand=True, padx=23, pady=(18, 0))
        form.columnconfigure(0, weight=1)

        credential_cache = load_login_credential_cache()
        email_var = tk.StringVar(value=self.get_qq_email_prefix(credential_cache.get("email", "")))
        password_var = tk.StringVar(value=credential_cache.get("password", ""))
        remember_var = tk.BooleanVar(value=True)

        email_entry = self._auth_qq_prefix_entry(form, email_var)
        email_entry.grid(row=0, column=0, sticky="ew")
        password_entry = self._auth_entry(form, password_var, "  密码", show="*")
        password_entry.grid(row=1, column=0, sticky="ew", pady=(13, 0), ipady=9)

        option_row = tk.Frame(form, bg="#ffffff")
        option_row.grid(row=2, column=0, sticky="ew", pady=(12, 16))
        option_row.columnconfigure(0, weight=1)
        remember = tk.Checkbutton(
            option_row,
            text="记住登录信息",
            variable=remember_var,
            bg="#ffffff",
            fg="#7a7f87",
            activebackground="#ffffff",
            activeforeground="#4f5660",
            selectcolor="#ffffff",
            bd=0,
            highlightthickness=0,
            cursor="hand2",
            font=("Microsoft YaHei UI", 9),
        )
        remember.grid(row=0, column=0, sticky="w")
        forgot = tk.Label(option_row, text="忘记密码？", bg="#ffffff", fg="#7a7f87", font=("Microsoft YaHei UI", 9), cursor="hand2")
        forgot.grid(row=0, column=1, sticky="e")
        forgot.bind("<Button-1>", lambda _event: (close_dialog(), self.open_password_reset_dialog(email_var.get())))

        tk.Button(
            form,
            text="登录",
            command=lambda: self.submit_login_dialog(email_var.get(), password_var.get(), dialog, remember_var.get()),
            bd=0,
            bg="#1fb8aa",
            fg="#ffffff",
            activebackground="#18a79a",
            activeforeground="#ffffff",
            cursor="hand2",
            font=("Microsoft YaHei UI", 10, "bold"),
            pady=9,
        ).grid(row=3, column=0, sticky="ew")

        bottom = tk.Frame(form, bg="#ffffff")
        bottom.grid(row=4, column=0, pady=(16, 0))
        register = tk.Label(bottom, text="注册账号", bg="#ffffff", fg="#6a6f78", font=("Microsoft YaHei UI", 9), cursor="hand2")
        register.pack(side=tk.LEFT)
        tk.Label(bottom, text="  |  仅支持QQ邮箱，邮箱注册后不可修改", bg="#ffffff", fg="#a0a6af", font=("Microsoft YaHei UI", 9)).pack(side=tk.LEFT)
        register.bind("<Button-1>", lambda _event: (close_dialog(), self.open_register_dialog()))
        dialog.bind("<Return>", lambda _event: self.submit_login_dialog(email_var.get(), password_var.get(), dialog, remember_var.get()))
        if email_var.get() and not password_var.get():
            password_entry.focus_set()
        else:
            getattr(email_entry, "qq_entry", email_entry).focus_set()

    def open_login_placeholder(self):
        self.close_profile_menu()
        self.open_login_dialog()
