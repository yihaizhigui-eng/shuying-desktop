# -*- coding: utf-8 -*-
"""Password reset submit and finish flow."""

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


def configure_auth_password_reset_submit_dependencies(**deps):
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


class AuthPasswordResetSubmitMixin:
        def submit_password_reset_dialog(
            self,
            email,
            email_code,
            password,
            confirm_password,
            dialog,
            status_label=None,
            mode="reset",
        ):
            email = self.normalize_register_qq_email(email)
            email_code = str(email_code or "").strip()
            password = str(password or "").strip()
            confirm_password = str(confirm_password or "").strip()
            mode = "change" if str(mode or "").strip().lower() == "change" else "reset"
            if self.password_reset_submit_in_progress:
                return
            if not self.is_valid_qq_email(email):
                if status_label and status_label.winfo_exists():
                    status_label.configure(text="请填写正确的 QQ 号。", fg="#fca5a5")
                return
            if not re.fullmatch(r"\d{6}", email_code):
                if status_label and status_label.winfo_exists():
                    status_label.configure(text="请填写 6 位邮箱验证码。", fg="#fca5a5")
                return
            if len(password) < 6:
                if status_label and status_label.winfo_exists():
                    status_label.configure(text="新密码至少需要 6 位。", fg="#fca5a5")
                return
            if len(password) > 128:
                if status_label and status_label.winfo_exists():
                    status_label.configure(text="新密码最多 128 位。", fg="#fca5a5")
                return
            if password != confirm_password:
                if status_label and status_label.winfo_exists():
                    status_label.configure(text="两次输入的新密码不一致。", fg="#fca5a5")
                return
            self.password_reset_submit_in_progress = True
            self.show_login_loading_overlay(dialog, "正在修改密码")
            threading.Thread(
                target=self._password_reset_dialog_worker,
                args=(email, email_code, password, dialog, status_label, mode),
                daemon=True,
            ).start()

        def _password_reset_dialog_worker(self, email, email_code, password, dialog, status_label=None, mode="reset"):
            message = ""
            error = None
            try:
                result = call_auth_server(
                    "POST",
                    "/auth/password-reset",
                    {"email": email, "email_code": email_code, "password": password},
                    timeout=20,
                )
                if isinstance(result, dict) and result.get("success") is False:
                    raise AuthServerError(result.get("message") or "密码修改失败。")
                message = result.get("message") if isinstance(result, dict) else ""
                if not message:
                    message = "密码已修改，请使用新密码登录。"
            except AuthServerError as caught:
                error = format_auth_server_error_message(caught)
            except Exception as caught:
                error = f"密码修改失败：{caught}"
            try:
                self.after(
                    0,
                    lambda: self.finish_password_reset_dialog(
                        email,
                        message,
                        error,
                        dialog,
                        status_label,
                        mode,
                    ),
                )
            except tk.TclError:
                pass

        def finish_password_reset_dialog(self, email, message, error, dialog, status_label=None, mode="reset"):
            mode = "change" if str(mode or "").strip().lower() == "change" else "reset"
            self.password_reset_submit_in_progress = False
            self.hide_login_loading_overlay()
            if error:
                if status_label and status_label.winfo_exists():
                    status_label.configure(text=f"修改失败：{format_auth_server_error_message(error)}", fg="#fca5a5")
                return
            if dialog and dialog.winfo_exists():
                dialog.destroy()
            self.password_reset_dialog = None
            self.password_reset_dialog_mode = "reset"
            if mode == "change":
                session_cleared = self.finish_member_password_change_session(email)
                if not session_cleared:
                    messagebox.showwarning(
                        "修改密码",
                        "密码已经修改，但本地登录状态未能完全清理。请关闭软件后重新打开，再使用新密码登录。",
                    )
                    return
                messagebox.showinfo("修改密码", "密码已修改，请使用新密码重新登录。")
                self.open_login_dialog()
                return
            try:
                cached = load_login_credential_cache()
                if self.normalize_register_qq_email(cached.get("email", "")) == email:
                    clear_login_credential_cache()
            except OSError:
                pass
            messagebox.showinfo("找回密码", message or "密码已修改，请使用新密码登录。")
            self.open_login_dialog()
