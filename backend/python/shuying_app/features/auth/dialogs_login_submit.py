# -*- coding: utf-8 -*-
"""Login dialog submit and auth-server worker flow."""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import messagebox

_deps = {}
AUTH_SERVER_URL = ""
LICENSE_CARD_LABELS = ()
REGISTER_ACTIVATION_CODE_PLACEHOLDER = ""
REGISTER_EMAIL_CODE_COOLDOWN_SECONDS = 60
AuthServerError = Exception


def configure_auth_login_submit_dependencies(**deps):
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

class AuthLoginSubmitMixin:
    def submit_login_dialog(self, email, password, dialog, remember_credentials=True):
        email = self.normalize_register_qq_email(email)
        password = password.strip()
        if self.login_submit_in_progress:
            return
        if not self.is_valid_qq_email(email):
            messagebox.showinfo("登录", "请填写正确的 QQ 号。")
            return
        if not password:
            messagebox.showinfo("登录", "请填写密码。")
            return
        self.login_submit_in_progress = True
        self.show_login_loading_overlay(dialog)
        threading.Thread(
            target=self._login_dialog_worker,
            args=(email, password, bool(remember_credentials), dialog),
            daemon=True,
        ).start()

    def _login_dialog_worker(self, email, password, remember_credentials, dialog):
        auth = {}
        synced_status = {}
        error = None
        try:
            auth = call_auth_server("POST", "/auth/login", {"email": email, "password": password}, timeout=20)
            token = auth.get("access_token")
            if not token:
                raise AuthServerError("授权服务器未返回登录凭证。")
            status = dict(normalize_license_status(load_license_status()))
            status["logged_in"] = True
            status["account"] = auth.get("email") or email
            status["access_token"] = token
            status["auth_server_url"] = AUTH_SERVER_URL
            synced_status = self.fetch_subscription_status_from_server(status)
        except AuthServerError as caught:
            error = str(caught)
        except Exception as caught:
            error = f"登录请求失败：{caught}"
        try:
            self.after(0, lambda: self.finish_login_dialog(email, password, remember_credentials, auth, synced_status, error, dialog))
        except tk.TclError:
            pass

    def finish_login_dialog(self, email, password, remember_credentials, auth, synced_status, error, dialog):
        self.login_submit_in_progress = False
        self.hide_login_loading_overlay()
        if error:
            messagebox.showerror("登录失败", error)
            return
        try:
            token = auth.get("access_token")
            if not token:
                raise AuthServerError("授权服务器未返回登录凭证。")
        except AuthServerError as error:
            messagebox.showerror("登录失败", str(error))
            return
        account_email = auth.get("email") or email
        self.set_logged_in_account(account_email, token=token, synced_status=synced_status)
        try:
            if remember_credentials:
                save_login_credential_cache(account_email, password)
            else:
                clear_login_credential_cache()
        except OSError:
            pass
        if dialog and dialog.winfo_exists():
            dialog.destroy()
        self.login_dialog = None
        if is_membership_valid_status(self.license_status):
            messagebox.showinfo("登录", "登录成功，会员已生效。")
        elif self.license_status.get("signed") and not self.license_status.get("device_authorized"):
            reason = self.license_status.get("device_error") or "本机机器码未获得当前账号授权。"
            messagebox.showwarning("设备未授权", f"登录成功，但本机暂不可使用软件。\n{reason}")
        else:
            messagebox.showinfo("登录", "登录成功，但当前账号未开通会员或会员已过期，请在会员中心兑换激活码。")
