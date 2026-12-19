# -*- coding: utf-8 -*-
"""License status dialog page construction."""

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


def configure_auth_license_page_dependencies(**deps):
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


class AuthLicensePageMixin:
        def open_license_dialog(self):
            if self.license_dialog and self.license_dialog.winfo_exists():
                self.license_dialog.lift()
                self.license_dialog.focus_force()
                return

            self.license_status = load_license_status()
            status = normalize_license_status(self.license_status)

            dialog = tk.Toplevel(self)
            dialog.title("授权信息")
            dialog.configure(bg="#101827")
            dialog.transient(self)
            dialog.grab_set()
            dialog.resizable(False, False)
            self.center_dialog(dialog, 600, 430)
            self.license_dialog = dialog
            dialog.columnconfigure(0, weight=1)

            def close_dialog():
                self.license_dialog = None
                dialog.destroy()

            self.install_window_manager_app_close(dialog, close_dialog)

            head = tk.Frame(dialog, bg="#101827")
            head.grid(row=0, column=0, sticky="ew", padx=26, pady=(22, 12))
            head.columnconfigure(0, weight=1)
            tk.Label(head, text="授权信息", bg="#101827", fg="#ffffff", font=("Microsoft YaHei UI", 18, "bold")).grid(row=0, column=0, sticky="w")
            tk.Label(head, text="用于右上角剩余天数显示", bg="#101827", fg=self.colors["cyan"], font=("Microsoft YaHei UI", 10, "bold")).grid(
                row=1, column=0, sticky="w", pady=(5, 0)
            )
            OcrPillButton(head, "关闭", close_dialog, "#26344a", "#32425b", width=74).grid(row=0, column=1, rowspan=2, sticky="e")

            tk.Frame(dialog, bg="#22304a", height=1).grid(row=1, column=0, sticky="ew")

            card = tk.Frame(dialog, bg="#0d1424", highlightthickness=1, highlightbackground="#22304a")
            card.grid(row=2, column=0, sticky="ew", padx=26, pady=(16, 12))
            card.columnconfigure(1, weight=1)

            self.license_signed_var = tk.BooleanVar(value=status["signed"])
            self.license_card_label_var = tk.StringVar(value=status.get("card_label") or get_license_card_label(status.get("card_type")))
            self.license_activated_var = tk.StringVar(value=status.get("activated_at") or date.today().isoformat())
            self.license_expires_var = tk.StringVar(value=status["expires_at"])

            tk.Label(card, text="状态", bg="#0d1424", fg=self.colors["muted"], font=("Microsoft YaHei UI", 10, "bold")).grid(
                row=0, column=0, sticky="w", padx=(18, 12), pady=(20, 10)
            )
            tk.Checkbutton(
                card,
                text="已签约",
                variable=self.license_signed_var,
                command=self.refresh_license_dialog_preview,
                bg="#0d1424",
                fg=self.colors["text"],
                selectcolor="#08101d",
                activebackground="#0d1424",
                activeforeground="#ffffff",
                cursor="hand2",
                font=("Microsoft YaHei UI", 10, "bold"),
            ).grid(row=0, column=1, sticky="w", padx=(0, 18), pady=(20, 10))

            tk.Label(card, text="卡类型", bg="#0d1424", fg=self.colors["muted"], font=("Microsoft YaHei UI", 10, "bold")).grid(
                row=1, column=0, sticky="w", padx=(18, 12), pady=10
            )
            self.license_card_dropdown = StyledDropdown(
                card,
                self.license_card_label_var,
                LICENSE_CARD_LABELS,
                width=190,
                fill="#08101d",
                active_fill="#132238",
                outline=self.colors["line"],
                active_outline=self.colors["cyan"],
                accent=self.colors["cyan"],
            )
            self.license_card_dropdown.grid(row=1, column=1, sticky="w", padx=(0, 18), pady=10)

            tk.Label(card, text="激活日", bg="#0d1424", fg=self.colors["muted"], font=("Microsoft YaHei UI", 10, "bold")).grid(
                row=2, column=0, sticky="w", padx=(18, 12), pady=10
            )
            self.license_activated_entry = tk.Entry(
                card,
                textvariable=self.license_activated_var,
                bg="#08101d",
                disabledbackground="#121a29",
                fg=self.colors["text"],
                disabledforeground="#61708a",
                insertbackground=self.colors["cyan"],
                relief=tk.FLAT,
                highlightthickness=1,
                highlightbackground=self.colors["line"],
                highlightcolor=self.colors["cyan"],
                font=("Consolas", 10),
            )
            self.license_activated_entry.grid(row=2, column=1, sticky="ew", padx=(0, 18), pady=10, ipady=7)

            tk.Label(card, text="到期日", bg="#0d1424", fg=self.colors["muted"], font=("Microsoft YaHei UI", 10, "bold")).grid(
                row=3, column=0, sticky="w", padx=(18, 12), pady=(10, 20)
            )
            self.license_expires_entry = tk.Entry(
                card,
                textvariable=self.license_expires_var,
                bg="#08101d",
                disabledbackground="#121a29",
                fg=self.colors["text"],
                disabledforeground="#61708a",
                insertbackground=self.colors["cyan"],
                relief=tk.FLAT,
                highlightthickness=1,
                highlightbackground=self.colors["line"],
                highlightcolor=self.colors["cyan"],
                font=("Consolas", 10),
            )
            self.license_expires_entry.grid(row=3, column=1, sticky="ew", padx=(0, 18), pady=(10, 20), ipady=7)

            self.license_dialog_status = tk.Label(
                dialog,
                text="",
                bg="#101827",
                fg="#748399",
                font=("Microsoft YaHei UI", 9),
                anchor="w",
            )
            self.license_dialog_status.grid(row=3, column=0, sticky="ew", padx=26)

            bottom = tk.Frame(dialog, bg="#101827")
            bottom.grid(row=4, column=0, sticky="ew", padx=26, pady=(14, 20))
            bottom.columnconfigure(0, weight=1)
            tk.Label(
                bottom,
                text="日期格式：2026-12-31；到期日为空时按卡类型自动计算。",
                bg="#101827",
                fg="#748399",
                font=("Microsoft YaHei UI", 9),
            ).grid(row=0, column=0, sticky="w")
            OcrPillButton(bottom, "保存", self.save_license_status_from_dialog, "#13af7a", "#18c98c", width=92).grid(
                row=0, column=1
            )

            for variable in (self.license_signed_var, self.license_card_label_var, self.license_activated_var, self.license_expires_var):
                variable.trace_add("write", lambda *_: self.refresh_license_dialog_preview())
            self.refresh_license_dialog_preview()
