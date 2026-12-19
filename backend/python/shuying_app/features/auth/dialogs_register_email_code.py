# -*- coding: utf-8 -*-
"""Registration captcha and email-code flow."""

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


def configure_auth_register_email_code_dependencies(**deps):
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


class AuthRegisterEmailCodeMixin:
        def refresh_register_captcha(self, canvas):
            self.register_captcha_code = "".join(str(random.randint(0, 9)) for _ in range(4))
            canvas.delete("all")
            canvas.create_rectangle(0, 0, 116, 38, fill="#d8d8d8", outline="")
            for _ in range(18):
                x = random.randint(0, 116)
                y = random.randint(0, 38)
                canvas.create_oval(x, y, x + 1, y + 1, fill="#a0a0a0", outline="")
            canvas.create_line(8, 24, 108, 12, fill="#757575", width=2)
            canvas.create_text(58, 19, text=self.register_captcha_code, fill="#333333", font=("Consolas", 18, "bold"))

        def send_register_email_code(self, email, captcha, button=None):
            email = self.normalize_register_qq_email(email)
            captcha = captcha.strip()
            if self.register_email_code_sending:
                return
            remaining = self.get_register_email_code_remaining_seconds()
            if remaining > 0:
                self.update_register_email_code_button(button)
                return
            if not self.is_valid_qq_email(email):
                messagebox.showinfo("发送验证码", "请先填写正确的 QQ 号。")
                return
            if captcha.lower() != self.register_captcha_code.lower():
                messagebox.showinfo("发送验证码", "请先填写正确的图形验证码。")
                return
            self.register_email_code_sending = True
            if button:
                button.configure(state=tk.DISABLED, text="发送中...")
            threading.Thread(
                target=self._send_register_email_code_worker,
                args=(email, button),
                daemon=True,
            ).start()

        def _send_register_email_code_worker(self, email, button=None):
            try:
                result = call_auth_server("POST", "/auth/email-code/send", {"email": email}, timeout=8)
                message = result.get("message") if isinstance(result, dict) else ""
                if not message:
                    message = "邮箱验证码已发送，请查收。"
                self.after(0, lambda message=message: self._finish_send_register_email_code(button, message, None, True))
            except AuthServerError as error:
                self.after(0, lambda error=error: self._finish_send_register_email_code(button, "", error, False))
            except Exception as error:
                self.after(0, lambda error=error: self._finish_send_register_email_code(button, "", error, False))

        def _finish_send_register_email_code(self, button=None, message="", error=None, sent=False):
            self.register_email_code_sending = False
            if error:
                self.register_email_code_available_at = 0.0
                self.update_register_email_code_button(button)
                messagebox.showerror("邮箱验证码无法发送", format_auth_server_error_message(error))
                return
            if sent:
                self.start_register_email_code_countdown(button)
            messagebox.showinfo("发送验证码", message)

        def get_register_email_code_remaining_seconds(self):
            remaining = int(math.ceil(self.register_email_code_available_at - time.monotonic()))
            return max(0, remaining)

        def start_register_email_code_countdown(self, button=None):
            self.register_email_code_available_at = time.monotonic() + REGISTER_EMAIL_CODE_COOLDOWN_SECONDS
            self.update_register_email_code_button(button)

        def update_register_email_code_button(self, button=None):
            if not button:
                return
            try:
                if not button.winfo_exists():
                    return
                remaining = self.get_register_email_code_remaining_seconds()
                if remaining > 0:
                    button.configure(state=tk.DISABLED, text=f"{remaining}s后重发")
                    self.cancel_register_email_code_countdown()
                    self.register_email_code_countdown_job = self.after(
                        1000,
                        lambda: self.update_register_email_code_button(button),
                    )
                elif self.register_email_code_sending:
                    button.configure(state=tk.DISABLED, text="发送中...")
                else:
                    button.configure(state=tk.NORMAL, text="发送验证码")
                    self.cancel_register_email_code_countdown()
            except tk.TclError:
                self.cancel_register_email_code_countdown()

        def cancel_register_email_code_countdown(self):
            if self.register_email_code_countdown_job:
                try:
                    self.after_cancel(self.register_email_code_countdown_job)
                except tk.TclError:
                    pass
                self.register_email_code_countdown_job = None
