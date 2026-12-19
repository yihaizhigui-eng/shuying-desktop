# -*- coding: utf-8 -*-
"""Activation code dialog flow."""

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


def configure_auth_activation_dialog_dependencies(**deps):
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


class AuthActivationDialogMixin:
    def open_activation_code_dialog(self):
        self.license_status = normalize_license_status(load_license_status())
        if not self.license_status.get("logged_in") or not self.license_status.get("access_token"):
            messagebox.showinfo("兑换激活码", "请先登录账号后再兑换激活码。")
            self.open_login_dialog()
            return
        if getattr(self, "activation_dialog", None) and self.activation_dialog.winfo_exists():
            self.activation_dialog.lift()
            self.activation_dialog.focus_force()
            return

        dialog = tk.Toplevel(self)
        dialog.title("兑换激活码")
        dialog.configure(bg="#ffffff")
        dialog.transient(self)
        dialog.grab_set()
        dialog.resizable(False, False)
        self.center_dialog(dialog, 430, 230)
        self.activation_dialog = dialog

        def close_dialog():
            self.activation_dialog = None
            dialog.destroy()

        self.install_window_manager_app_close(dialog, close_dialog)

        head = tk.Frame(dialog, bg="#ffffff")
        head.pack(fill=tk.X, padx=18, pady=(18, 12))
        head.columnconfigure(0, weight=1)
        tk.Label(head, text="兑换激活码", bg="#ffffff", fg="#30343b", font=("Microsoft YaHei UI", 11, "bold")).grid(row=0, column=0, sticky="w")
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
        form.pack(fill=tk.BOTH, expand=True, padx=22, pady=(20, 0))
        form.columnconfigure(0, weight=1)
        code_var = tk.StringVar()
        placeholder = "请输入周卡/月卡/年卡/永久卡激活码"
        self._auth_entry(form, code_var, placeholder).grid(row=0, column=0, sticky="ew", ipady=9)
        tk.Label(
            form,
            text="激活码只能使用一次，兑换后会绑定当前登录账号。",
            bg="#ffffff",
            fg="#8a9099",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        ).grid(row=1, column=0, sticky="ew", pady=(10, 16))
        tk.Button(
            form,
            text="立即兑换",
            command=lambda: self.submit_activation_code_dialog(code_var.get(), dialog, placeholder),
            bd=0,
            bg="#1e9bff",
            fg="#ffffff",
            activebackground="#1488e6",
            activeforeground="#ffffff",
            cursor="hand2",
            font=("Microsoft YaHei UI", 10, "bold"),
            pady=9,
        ).grid(row=2, column=0, sticky="ew")

    def submit_activation_code_dialog(self, activation_code, dialog=None, placeholder="", status_label=None):
        def set_status(text, color="#8a9099"):
            if status_label and status_label.winfo_exists():
                status_label.configure(text=text, fg=color)

        activation_code = activation_code.strip()
        if not activation_code or activation_code == placeholder:
            set_status("请填写激活码。", "#fca5a5")
            if not status_label:
                messagebox.showinfo("兑换激活码", "请填写激活码。")
            return
        if len(activation_code) < 8:
            set_status("激活码至少需要 8 位，请检查是否复制完整。", "#fca5a5")
            if not status_label:
                messagebox.showinfo("兑换激活码", "激活码至少需要 8 位，请检查是否复制完整。")
            return
        status = normalize_license_status(load_license_status())
        token = status.get("access_token")
        if not token:
            set_status("请先登录账号后再兑换激活码。", "#fca5a5")
            if not status_label:
                messagebox.showinfo("兑换激活码", "请先登录账号后再兑换激活码。")
            return
        try:
            set_status("正在兑换激活码，请稍候...", "#93c5fd")
            redeemed = call_auth_server("POST", "/activation/redeem", {"code": activation_code}, token=token)
            subscription = redeemed.get("subscription") if isinstance(redeemed, dict) else {}
            status = merge_auth_subscription_status(status, account=status.get("account"), token=token, subscription=subscription)
            status = self.fetch_subscription_status_from_server(status)
            self.license_status = save_license_status(status)
        except (AuthServerError, OSError) as error:
            set_status(f"兑换失败：{format_auth_server_error_message(error)}", "#fca5a5")
            if not status_label:
                messagebox.showerror("兑换失败", format_auth_server_error_message(error))
            return
        self.refresh_license_status()
        if dialog and dialog.winfo_exists():
            dialog.destroy()
        self.activation_dialog = None
        if self.member_center_dialog and self.member_center_dialog.winfo_exists():
            self.member_center_dialog.destroy()
            self.member_center_dialog = None
            self.open_member_center()
        if is_membership_valid_status(self.license_status):
            self.show_target_page()
        set_status("兑换成功，会员已生效。", "#86efac")
        if not status_label:
            messagebox.showinfo("兑换激活码", "兑换成功，会员已生效。")
