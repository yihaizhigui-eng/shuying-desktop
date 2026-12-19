# -*- coding: utf-8 -*-
"""Registration submit and activation flow."""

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


def configure_auth_register_submit_dependencies(**deps):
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


class AuthRegisterSubmitMixin:
        def submit_register_dialog(self, email, captcha, email_code, password, activation_code, dialog):
            email = self.normalize_register_qq_email(email)
            captcha = captcha.strip()
            email_code = email_code.strip()
            password = password.strip()
            if password == "登录密码":
                password = ""
            activation_code = activation_code.strip()
            if self.register_submit_in_progress:
                return
            if not self.is_valid_qq_email(email):
                messagebox.showinfo("注册", "请填写正确的 QQ 号。")
                return
            if captcha.lower() != self.register_captcha_code.lower():
                messagebox.showinfo("注册", "图形验证码不正确。")
                return
            if not re.fullmatch(r"\d{6}", email_code):
                messagebox.showinfo("注册", "请填写 6 位邮箱验证码。")
                return
            if len(password) < 6:
                messagebox.showinfo("注册", "密码至少需要 6 位。")
                return
            if not activation_code or activation_code == REGISTER_ACTIVATION_CODE_PLACEHOLDER:
                messagebox.showinfo("注册", "请填写激活码。")
                return
            self.register_submit_in_progress = True
            self.show_login_loading_overlay(dialog, "正在注册中")
            threading.Thread(
                target=self._register_dialog_worker,
                args=(email, email_code, password, activation_code, dialog),
                daemon=True,
            ).start()

        def _register_dialog_worker(self, email, email_code, password, activation_code, dialog):
            auth = {}
            token = ""
            synced_status = {}
            register_error = None
            activation_error = None
            try:
                auth = call_auth_server("POST", "/auth/register", {"email": email, "password": password, "email_code": email_code})
                token = auth.get("access_token")
                if not token:
                    raise AuthServerError("授权服务器未返回登录凭证。")
            except AuthServerError as error:
                register_error = format_auth_server_error_message(error)
            except Exception as error:
                register_error = f"注册请求失败：{error}"
            if register_error:
                try:
                    self.after(0, lambda: self.finish_register_dialog(email, password, auth, token, synced_status, register_error, None, dialog))
                except (RuntimeError, tk.TclError):
                    pass
                return
            try:
                redeemed = call_auth_server("POST", "/activation/redeem", {"code": activation_code}, token=token)
                subscription = redeemed.get("subscription") if isinstance(redeemed, dict) else {}
                synced_status = dict(normalize_license_status(load_license_status()))
                synced_status["logged_in"] = True
                synced_status["account"] = auth.get("email") or email
                synced_status["access_token"] = token
                synced_status["auth_server_url"] = AUTH_SERVER_URL
                synced_status = merge_auth_subscription_status(
                    synced_status,
                    account=auth.get("email") or email,
                    token=token,
                    subscription=subscription,
                )
                synced_status = self.fetch_subscription_status_from_server(synced_status)
            except AuthServerError as error:
                activation_error = format_auth_server_error_message(error)
            except Exception as error:
                activation_error = f"激活码兑换失败：{error}"
            try:
                self.after(0, lambda: self.finish_register_dialog(email, password, auth, token, synced_status, None, activation_error, dialog))
            except (RuntimeError, tk.TclError):
                pass

        def finish_register_dialog(self, email, password, auth, token, synced_status, register_error, activation_error, dialog):
            self.register_submit_in_progress = False
            self.hide_login_loading_overlay()
            if register_error:
                messagebox.showerror("注册失败", format_auth_server_error_message(register_error))
                return
            if activation_error:
                self.set_logged_in_account(email, token=token)
                try:
                    save_login_credential_cache(email, password)
                except OSError:
                    pass
                messagebox.showerror(
                    "激活失败",
                    f"账号已注册，但激活码兑换失败：\n{format_auth_server_error_message(activation_error)}\n\n你可以登录后在会员中心重新兑换激活码。",
                )
                return
            if not token:
                messagebox.showerror("注册失败", "授权服务器未返回登录凭证。")
                return
            account_email = auth.get("email") or email
            self.set_logged_in_account(account_email, token=token, synced_status=synced_status)
            try:
                save_login_credential_cache(account_email, password)
            except OSError:
                pass
            if dialog and dialog.winfo_exists():
                dialog.destroy()
            self.register_dialog = None
            messagebox.showinfo("注册", "注册成功，激活码已兑换，会员已生效。")
