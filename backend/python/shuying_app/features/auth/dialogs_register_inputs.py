# -*- coding: utf-8 -*-
"""Registration input widgets and QQ email normalization."""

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


def configure_auth_register_inputs_dependencies(**deps):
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


class AuthRegisterInputsMixin:
        def _auth_entry(self, parent, variable, placeholder, show="", allow_masked_placeholder=False):
            placeholder_text = str(placeholder or "") if not show or allow_masked_placeholder else ""
            current_value = variable.get() if hasattr(variable, "get") else ""
            has_value = bool(str(current_value or ""))
            entry = tk.Entry(
                parent,
                textvariable=variable,
                show=show,
                bg="#ffffff",
                fg="#20242a" if has_value or not placeholder_text else "#9aa0a8",
                insertbackground="#1fb8aa",
                relief=tk.FLAT,
                highlightthickness=1,
                highlightbackground="#e1e5ea",
                highlightcolor="#1fb8aa",
                font=("Microsoft YaHei UI", 10),
            )
            if not has_value and placeholder_text:
                entry.insert(0, placeholder_text)
                entry.configure(show="")

            def on_focus_in(_event=None):
                if placeholder_text and entry.get() == placeholder_text:
                    entry.delete(0, tk.END)
                    entry.configure(fg="#20242a", show=show)

            def on_focus_out(_event=None):
                if not entry.get():
                    if placeholder_text:
                        entry.configure(show="")
                        entry.insert(0, placeholder_text)
                        entry.configure(fg="#9aa0a8")
                    else:
                        entry.configure(fg="#20242a", show=show)

            entry.bind("<FocusIn>", on_focus_in)
            entry.bind("<FocusOut>", on_focus_out)
            return entry

        def _auth_qq_prefix_entry(self, parent, variable):
            shell = tk.Frame(parent, bg="#ffffff", highlightthickness=1, highlightbackground="#e1e5ea", highlightcolor="#1fb8aa")
            shell.columnconfigure(0, weight=1)
            placeholder = "QQ号数字，如：123456"
            entry = tk.Entry(
                shell,
                textvariable=variable,
                bg="#ffffff",
                fg="#20242a",
                insertbackground="#1fb8aa",
                relief=tk.FLAT,
                highlightthickness=0,
                font=("Microsoft YaHei UI", 10),
            )
            entry.grid(row=0, column=0, sticky="ew", padx=(9, 4), ipady=9)
            initial_digits = re.sub(r"\D+", "", str(variable.get() or ""))
            if initial_digits:
                variable.set(initial_digits)
                entry.configure(fg="#20242a")
            else:
                entry.insert(0, placeholder)
                entry.configure(fg="#9aa0a8")
            tk.Label(
                shell,
                text="@qq.com",
                bg="#ffffff",
                fg="#20242a",
                font=("Microsoft YaHei UI", 10, "bold"),
            ).grid(row=0, column=1, sticky="e", padx=(4, 10))

            def on_focus_in(_event=None):
                if entry.get() == placeholder:
                    entry.delete(0, tk.END)
                    entry.configure(fg="#20242a")

            def on_focus_out(_event=None):
                text = re.sub(r"\D+", "", entry.get())
                if text != entry.get():
                    entry.delete(0, tk.END)
                    entry.insert(0, text)
                if not entry.get():
                    entry.insert(0, placeholder)
                    entry.configure(fg="#9aa0a8")

            def on_key_release(_event=None):
                text = entry.get()
                if text == placeholder:
                    return
                digits = re.sub(r"\D+", "", text)
                if digits != text:
                    cursor = entry.index(tk.INSERT)
                    entry.delete(0, tk.END)
                    entry.insert(0, digits)
                    entry.icursor(min(cursor, len(digits)))
                entry.configure(fg="#20242a")

            entry.bind("<FocusIn>", on_focus_in)
            entry.bind("<FocusOut>", on_focus_out)
            entry.bind("<KeyRelease>", on_key_release)
            shell.qq_entry = entry
            return shell

        def normalize_register_qq_email(self, value):
            raw = str(value or "").strip()
            if not raw or raw.startswith("QQ号"):
                return ""
            text = re.sub(r"\D+", "", raw)
            if re.fullmatch(r"[1-9]\d{4,11}", text):
                return f"{text}@qq.com"
            return ""

        def get_qq_email_prefix(self, value):
            text = str(value or "").strip()
            if text.lower().endswith("@qq.com"):
                text = text[:-7]
            return re.sub(r"\D+", "", text)

        def is_valid_qq_email(self, email):
            return bool(re.match(r"^[1-9]\d{4,11}@qq\.com$", str(email or "").strip(), re.IGNORECASE))
