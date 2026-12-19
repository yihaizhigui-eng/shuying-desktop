# -*- coding: utf-8 -*-
"""Membership cached-login and automatic login helpers."""

from __future__ import annotations

import threading
import time
import tkinter as tk
from tkinter import messagebox

from shuying_app.ui.components.widgets import StatusPill

_deps = {}
AUTH_SERVER_URL = ""
LICENSE_STATUS_CACHE_SECONDS = 0
AuthServerError = Exception


def configure_membership_auto_login_dependencies(**deps):
    global _deps, AUTH_SERVER_URL, LICENSE_STATUS_CACHE_SECONDS, AuthServerError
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


class MembershipAutoLoginMixin:
    def get_cached_login_credentials(self):
        credentials = load_login_credential_cache()
        email = str(credentials.get("email") or "").strip()
        password = str(credentials.get("password") or "").strip()
        if not email or not password or not self.is_valid_qq_email(email):
            return {}
        return {"email": email, "password": password}

    def has_cached_login_credentials(self):
        return bool(self.get_cached_login_credentials())

    def show_auto_login_page(self):
        self.active_module = "locked"
        self._clear_body()
        self.body.columnconfigure(0, weight=1)
        for row in range(4):
            self.body.rowconfigure(row, weight=0)
        self.body.rowconfigure(2, weight=1)
        self._set_top_steps_visible(False)
        self._set_nav_active("")
        self.current_task_label.configure(text="正在自动登录")

        panel = tk.Frame(self.body, bg="#ffffff", highlightthickness=1, highlightbackground="#e4ebf3")
        panel.grid(row=0, column=0, sticky="ew", padx=self.layout_value("login_panel_pad", 64), pady=(36, 0), ipady=28)
        panel.columnconfigure(0, weight=1)
        tk.Label(panel, text="正在恢复登录", bg="#ffffff", fg="#1f2937", font=("Microsoft YaHei UI", 15, "bold")).grid(row=0, column=0, pady=(0, 8))
        tk.Label(panel, text="已检测到本机登录记录，正在自动进入软件。", bg="#ffffff", fg="#64748b", font=("Microsoft YaHei UI", 10)).grid(row=1, column=0)
        self._bind_body_mousewheel_tree(self.body)
        self._sync_body_window_size()

    def start_cached_login(self):
        credentials = self.get_cached_login_credentials()
        if not credentials or getattr(self, "auto_login_in_progress", False):
            return False
        self.auto_login_in_progress = True
        self.auto_login_generation += 1
        generation = self.auto_login_generation
        self.append_backend_log(f"检测到本机登录缓存，正在自动恢复账号 {credentials['email']}")
        threading.Thread(
            target=self._cached_login_worker,
            args=(credentials["email"], credentials["password"], generation),
            daemon=True,
        ).start()
        return True

    def _cached_login_worker(self, email, password, generation):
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
            error = f"自动登录失败：{caught}"
        try:
            self.after(0, lambda: self.finish_cached_login(email, password, auth, synced_status, error, generation))
        except tk.TclError:
            pass

    def finish_cached_login(self, email, password, auth, synced_status, error, generation):
        if generation != getattr(self, "auto_login_generation", 0):
            return
        self.auto_login_in_progress = False
        if error:
            self.append_backend_log(redact_ai_secret(f"自动登录失败：{error}")[:180], level="ERROR")
            self.open_main_page_if_membership_valid()
            return
        token = auth.get("access_token")
        if not token:
            self.append_backend_log("自动登录失败：授权服务器未返回登录凭证。", level="ERROR")
            self.open_main_page_if_membership_valid()
            return
        account_email = auth.get("email") or email
        try:
            save_login_credential_cache(account_email, password)
        except OSError:
            pass
        self.set_logged_in_account(account_email, token=token, synced_status=synced_status)
        if is_membership_valid_status(self.license_status):
            self.show_target_page()
        else:
            self.show_login_required_page()

    def open_main_page_if_membership_valid(self):
        self.license_status = normalize_license_status(load_license_status())
        if is_membership_valid_status(self.license_status):
            self.show_target_page()
        else:
            self.show_login_required_page()
