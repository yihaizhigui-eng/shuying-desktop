# -*- coding: utf-8 -*-
"""Membership renewal page construction and navigation."""

from __future__ import annotations

import tkinter as tk
from shuying_app.ui.components.widgets import StatusPill

_deps = {}
AUTH_SERVER_URL = ""
LICENSE_STATUS_CACHE_SECONDS = 0
AuthServerError = Exception


def configure_membership_renewal_page_dependencies(**deps):
    global AUTH_SERVER_URL, LICENSE_STATUS_CACHE_SECONDS, AuthServerError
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

class MembershipRenewalPageMixin:
    def show_member_renewal_page(self):
        self.active_module = "renewal"
        self._clear_body()
        self.body.columnconfigure(0, weight=1)
        for row in range(4):
            self.body.rowconfigure(row, weight=0)
        self.body.rowconfigure(2, weight=1)
        self._set_top_steps_visible(False)
        self._set_nav_active("")
        self.current_task_label.configure(text="会员续费")

        status = normalize_license_status(load_license_status())
        account_prefix = self.get_qq_email_prefix(status.get("account") or load_login_credential_cache().get("email", ""))
        account_var = tk.StringVar(value=account_prefix)
        activation_code_var = tk.StringVar()
        placeholder = "请输入激活码"

        shell = tk.Frame(self.body, bg=self.colors["app"])
        shell.grid(row=0, column=0, sticky="nsew", pady=(28, 0))
        shell.columnconfigure(0, weight=1)

        panel = tk.Frame(shell, bg="#0d1424", highlightthickness=1, highlightbackground="#213049")
        panel.grid(row=0, column=0, sticky="ew", padx=self.layout_value("login_panel_pad", 64), ipady=34)
        panel.columnconfigure(0, weight=1)

        StatusPill(panel, self.colors, "#0d1424", text="会员续费").grid(row=0, column=0, sticky="w", padx=28, pady=(22, 12))
        tk.Label(
            panel,
            text="续费当前账号会员",
            bg="#0d1424",
            fg=self.colors["cyan"],
            font=("Microsoft YaHei UI", 25, "bold"),
            anchor="w",
        ).grid(row=1, column=0, sticky="ew", padx=28)
        tk.Label(
            panel,
            text="一个激活码只能绑定一个账号，请确认账号无误后再提交。",
            bg="#0d1424",
            fg="#9fb2ca",
            font=("Microsoft YaHei UI", 12),
            anchor="w",
        ).grid(row=2, column=0, sticky="ew", padx=28, pady=(14, 22))

        form = tk.Frame(panel, bg="#0d1424")
        form.grid(row=3, column=0, sticky="ew", padx=28)
        form.columnconfigure(0, weight=1)

        tk.Label(form, text="账号", bg="#0d1424", fg="#dbeafe", font=("Microsoft YaHei UI", 10, "bold"), anchor="w").grid(row=0, column=0, sticky="ew")
        self._auth_qq_prefix_entry(form, account_var).grid(row=1, column=0, sticky="ew", pady=(8, 18))
        tk.Label(form, text="激活码", bg="#0d1424", fg="#dbeafe", font=("Microsoft YaHei UI", 10, "bold"), anchor="w").grid(row=2, column=0, sticky="ew")
        self._auth_entry(form, activation_code_var, placeholder).grid(row=3, column=0, sticky="ew", pady=(8, 0), ipady=9)
        status_label = tk.Label(
            form,
            text="确认后会把激活码绑定到这个账号。",
            bg="#0d1424",
            fg="#8fa6c4",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        )
        status_label.grid(row=4, column=0, sticky="ew", pady=(10, 20))

        bottom = tk.Frame(panel, bg="#0d1424")
        bottom.grid(row=4, column=0, sticky="ew", padx=28, pady=(0, 22))
        bottom.columnconfigure(0, weight=1)
        tk.Button(
            bottom,
            text="返回",
            command=self.return_from_member_renewal_page,
            bd=0,
            bg="#263449",
            fg="#dbeafe",
            activebackground="#32445f",
            activeforeground="#ffffff",
            cursor="hand2",
            font=("Microsoft YaHei UI", 10, "bold"),
            padx=28,
            pady=11,
        ).grid(row=0, column=0, sticky="w")
        confirm_button = tk.Button(
            bottom,
            text="确认续费",
            bd=0,
            bg="#14b8a6",
            fg="#ffffff",
            disabledforeground="#ffffff",
            activebackground="#0f9f92",
            activeforeground="#ffffff",
            cursor="hand2",
            font=("Microsoft YaHei UI", 10, "bold"),
            padx=28,
            pady=11,
        )
        confirm_button.configure(
            command=lambda: self.submit_member_renewal_page(
                account_var.get(),
                activation_code_var.get(),
                placeholder,
                status_label,
                confirm_button,
            )
        )
        confirm_button.grid(row=0, column=1, sticky="e")

        self._bind_body_mousewheel_tree(self.body)
        self._sync_body_window_size()

    def return_from_member_renewal_page(self):
        self.license_status = normalize_license_status(load_license_status())
        if is_membership_valid_status(self.license_status):
            self.show_target_page()
        else:
            self.show_login_required_page()
