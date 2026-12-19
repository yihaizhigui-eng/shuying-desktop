# -*- coding: utf-8 -*-
"""Member center account state and logout actions."""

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


def configure_auth_member_center_account_dependencies(**deps):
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


class AuthMemberCenterAccountMixin:
    def set_logged_in_account(self, email, token="", subscription=None, synced_status=None):
        if synced_status is not None:
            status = dict(normalize_license_status(synced_status))
            status["logged_in"] = True
            status["account"] = email
            status["username"] = status.get("username") or "-"
            status["access_token"] = token or status.get("access_token", "")
            status["auth_server_url"] = AUTH_SERVER_URL
        else:
            status = dict(normalize_license_status(load_license_status()))
            status["logged_in"] = True
            status["account"] = email
            status["username"] = status.get("username") or "-"
            status["access_token"] = token or status.get("access_token", "")
            status["auth_server_url"] = AUTH_SERVER_URL
            if subscription is not None:
                status = merge_auth_subscription_status(status, account=email, token=token, subscription=subscription)
            else:
                status["subscription_active"] = False
                status["device_authorized"] = False
                status["signed"] = False
                status["lifetime"] = False
                status["card_type"] = ""
                status["activated_at"] = ""
                status["expires_at"] = ""
                status["plan_name"] = "未开通"
        try:
            self.license_status = save_license_status(status)
        except OSError as error:
            messagebox.showerror("账号", f"账号状态保存失败：\n{error}")
            return
        self.refresh_license_status()
        if getattr(self, "active_module", "") == "locked" and is_membership_valid_status(self.license_status):
            self.show_target_page()
        elif not is_membership_valid_status(self.license_status):
            self.show_login_required_page()
        if self.member_center_dialog and self.member_center_dialog.winfo_exists():
            self.member_center_dialog.destroy()
            self.member_center_dialog = None

    def open_change_password_dialog(self):
        status = normalize_license_status(getattr(self, "license_status", None) or load_license_status())
        account = str(status.get("account") or "").strip()
        if not status.get("logged_in") or not account:
            messagebox.showinfo("修改密码", "请先登录账号后再修改密码。")
            return
        self.open_password_reset_dialog(account, mode="change")

    def clear_member_login_session(self, dialog=None, preserve_email=""):
        status = dict(normalize_license_status(load_license_status()))
        status["logged_in"] = False
        status["account"] = ""
        status["username"] = "-"
        status["access_token"] = ""
        status["subscription_active"] = False
        status["device_authorized"] = False
        status["device_error"] = ""
        status["signed"] = False
        status["lifetime"] = False
        status["card_type"] = ""
        status["activated_at"] = ""
        status["expires_at"] = ""
        status["plan_name"] = ""
        try:
            self.license_status = save_license_status(status)
        except OSError as error:
            messagebox.showerror("账号状态更新失败", f"本地账号状态保存失败：\n{error}")
            return False
        try:
            clear_login_credential_cache()
            if preserve_email:
                save_login_credential_cache(preserve_email, "")
        except OSError as error:
            if hasattr(self, "append_backend_log"):
                self.append_backend_log(f"登录凭证缓存清理失败：{error}", level="WARN")
        self.refresh_license_status()
        try:
            if dialog and dialog.winfo_exists():
                dialog.destroy()
        except tk.TclError:
            pass
        if dialog is None or dialog is getattr(self, "member_center_dialog", None):
            self.member_center_dialog = None
        return True

    def finish_member_password_change_session(self, email):
        return self.clear_member_login_session(
            getattr(self, "member_center_dialog", None),
            preserve_email=str(email or "").strip(),
        )

    def logout_member_account(self, dialog=None):
        if not messagebox.askyesno("退出登录", "确定退出当前账号吗？"):
            return
        if not self.clear_member_login_session(dialog):
            return
        if hasattr(self, "show_login_required_page"):
            try:
                self.show_login_required_page()
            except tk.TclError:
                pass
        messagebox.showinfo("退出登录", "已退出登录。")
