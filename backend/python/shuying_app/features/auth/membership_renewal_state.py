# -*- coding: utf-8 -*-
"""Membership renewal loading state and success text helpers."""

from __future__ import annotations

import tkinter as tk

_deps = {}
AUTH_SERVER_URL = ""
LICENSE_STATUS_CACHE_SECONDS = 0
AuthServerError = Exception


def configure_membership_renewal_state_dependencies(**deps):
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

class MembershipRenewalStateMixin:
    def set_member_renewal_submit_loading(self, submit_button=None, running=True):
        if self.member_renewal_loading_job:
            try:
                self.after_cancel(self.member_renewal_loading_job)
            except tk.TclError:
                pass
            self.member_renewal_loading_job = None
        if submit_button and submit_button.winfo_exists():
            if running:
                submit_button.configure(state=tk.DISABLED, text="续费中", bg="#64748b", activebackground="#64748b", cursor="watch")
            else:
                submit_button.configure(state=tk.NORMAL, text="确认续费", bg="#14b8a6", activebackground="#0f9f92", cursor="hand2")

    def animate_member_renewal_submit_loading(self, status_label=None, submit_button=None):
        if not getattr(self, "member_renewal_submit_in_progress", False):
            self.member_renewal_loading_job = None
            return
        dots = "." * (self.member_renewal_loading_step % 4)
        self.member_renewal_loading_step += 1
        if submit_button and submit_button.winfo_exists():
            submit_button.configure(text=f"续费中{dots}")
        if status_label and status_label.winfo_exists():
            status_label.configure(text=f"正在提交续费，请稍候{dots}", fg="#93c5fd")
        try:
            self.member_renewal_loading_job = self.after(
                320,
                lambda: self.animate_member_renewal_submit_loading(status_label, submit_button),
            )
        except tk.TclError:
            self.member_renewal_loading_job = None

    def build_member_renewal_success_message(self, subscription=None):
        subscription = subscription if isinstance(subscription, dict) else {}
        if bool(subscription.get("lifetime")):
            return "续费成功，会员有效期：永久。"
        expires_at = compact_date_text(subscription.get("expires_at"))
        if expires_at:
            return f"续费成功，会员有效期至 {expires_at}。"
        return "续费成功。"
