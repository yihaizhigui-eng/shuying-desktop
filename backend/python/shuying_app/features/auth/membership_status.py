# -*- coding: utf-8 -*-
"""Membership license status refresh helpers."""

from __future__ import annotations

import threading
import time
import tkinter as tk
from tkinter import messagebox

from shuying_app.features.auth.device_binding import assess_device_binding, build_device_limit_message
from shuying_app.ui.components.widgets import StatusPill

_deps = {}
AUTH_SERVER_URL = ""
LICENSE_STATUS_CACHE_SECONDS = 0
AuthServerError = Exception
ORDER_HISTORY_ENDPOINTS = (
    "/subscription/orders",
    "/subscription/order-history",
    "/orders",
    "/payments/history",
    "/transactions",
)


def configure_membership_status_dependencies(**deps):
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


def _extract_order_history(payload):
    if isinstance(payload, list):
        return payload
    if not isinstance(payload, dict):
        return None
    for key in ("orders", "order_history", "transactions", "payments", "records", "items", "data"):
        value = payload.get(key)
        if isinstance(value, list):
            return value
    return None


class MembershipStatusMixin:
    def get_license_display(self):
        return build_license_display(self.license_status)

    def fetch_subscription_status_from_server(self, status):
        status = normalize_license_status(status)
        token = status.get("access_token")
        if not token:
            return status
        subscription = call_auth_server("GET", "/subscription/status", token=token)
        status = merge_auth_subscription_status(status, subscription=subscription)
        member_center_open = False
        dialog = getattr(self, "member_center_dialog", None)
        try:
            member_center_open = bool(dialog and dialog.winfo_exists())
        except tk.TclError:
            member_center_open = False
        if member_center_open or getattr(self, "member_center_order_refresh_requested", False):
            status = self.fetch_order_history_from_server(status, token)
        current_device_id = get_local_device_id()
        list_payload = call_auth_server("GET", "/devices/list", token=token)
        assessment = assess_device_binding(list_payload, current_device_id, status)
        if assessment.get("already_bound"):
            bind_payload = {"device_authorized": True}
            try:
                heartbeat_payload = call_auth_server(
                    "POST",
                    "/devices/bind",
                    {"device_id": current_device_id, "device_name": get_local_device_name()},
                    token=token,
                )
            except (AuthServerError, OSError):
                heartbeat_payload = {}
            if isinstance(heartbeat_payload, dict):
                bind_payload.update(heartbeat_payload)
                bind_payload["device_authorized"] = bool(bind_payload.get("device_authorized", True))
        elif not assessment.get("can_bind"):
            bind_payload = {
                "device_authorized": False,
                "device_error": build_device_limit_message(assessment.get("max_bind_devices", 2)),
            }
        else:
            bind_payload = call_auth_server(
                "POST",
                "/devices/bind",
                {"device_id": current_device_id, "device_name": get_local_device_name()},
                token=token,
            )
            bind_payload = dict(bind_payload if isinstance(bind_payload, dict) else {})
            bind_payload["device_authorized"] = bool(bind_payload.get("device_authorized", True))
            try:
                list_payload = call_auth_server("GET", "/devices/list", token=token)
            except (AuthServerError, OSError):
                pass
        return merge_auth_device_status(status, bind_payload=bind_payload, list_payload=list_payload)

    def fetch_order_history_from_server(self, status, token):
        status = dict(status if isinstance(status, dict) else {})
        has_live_orders = bool(status.get("orders_live_synced"))
        status["orders_live_synced"] = False
        status["orders_syncing"] = False
        status["orders_sync_error"] = ""
        last_error = ""
        for endpoint in ORDER_HISTORY_ENDPOINTS:
            try:
                payload = call_auth_server("GET", endpoint, token=token, timeout=6)
            except (AuthServerError, OSError) as error:
                last_error = str(error)
                continue
            orders = _extract_order_history(payload)
            if orders is None:
                continue
            status["orders"] = orders
            status["orders_source"] = endpoint
            status["orders_live_synced"] = True
            status["orders_sync_error"] = ""
            return normalize_license_status(status)
        if has_live_orders:
            status["orders_live_synced"] = True
            status["orders_sync_error"] = ""
            return normalize_license_status(status)
        status["orders"] = []
        status["orders_source"] = ""
        status["orders_sync_error"] = last_error or "授权服务器暂未返回历史订单。"
        return normalize_license_status(status)

    def sync_subscription_from_server(self, show_error=False, force=False):
        now = time.monotonic()
        status = normalize_license_status(load_license_status())
        token = status.get("access_token")
        if not token:
            self.license_status = status
            self.license_last_sync_at = now
            return status
        if not force and now - getattr(self, "license_last_sync_at", 0) < LICENSE_STATUS_CACHE_SECONDS:
            self.license_status = status
            return self.license_status
        try:
            status = self.fetch_subscription_status_from_server(status)
            self.license_status = save_license_status(status)
            self.license_last_sync_at = time.monotonic()
        except (AuthServerError, OSError) as error:
            status["device_error"] = str(error)
            self.license_status = status
            if show_error:
                messagebox.showinfo("会员校验失败", str(error))
        return self.license_status

    def request_license_status_refresh(self, show_error=False, force=False):
        if getattr(self, "license_sync_in_progress", False):
            return
        now = time.monotonic()
        if not force and now - getattr(self, "license_last_sync_at", 0) < LICENSE_STATUS_CACHE_SECONDS:
            return
        status = normalize_license_status(load_license_status())
        token = status.get("access_token")
        self.license_status = status
        if not token:
            self.license_last_sync_at = now
            self.update_license_status_ui()
            return
        if getattr(self, "member_center_dialog", None) and self.member_center_dialog.winfo_exists():
            self.license_status = dict(status)
            self.license_status["orders_syncing"] = True
            self.license_status["orders_live_synced"] = False
            self.license_status["orders_sync_error"] = ""
            self.update_license_status_ui(enforce_lock=False)
        self.license_sync_in_progress = True
        self.license_sync_generation += 1
        generation = self.license_sync_generation
        threading.Thread(
            target=self._license_status_refresh_worker,
            args=(status, token, show_error, generation),
            daemon=True,
        ).start()

    def _license_status_refresh_worker(self, status, token, show_error, generation):
        error = None
        try:
            refreshed = self.fetch_subscription_status_from_server(status)
        except (AuthServerError, OSError) as caught:
            refreshed = status
            error = str(caught)
        try:
            self.after(0, lambda: self.finish_license_status_refresh(generation, token, refreshed, error, show_error))
        except (RuntimeError, tk.TclError):
            pass

    def finish_license_status_refresh(self, generation, token, status, error=None, show_error=False):
        if generation != getattr(self, "license_sync_generation", 0):
            return
        self.license_sync_in_progress = False
        self.license_last_sync_at = time.monotonic()
        current = normalize_license_status(load_license_status())
        if current.get("access_token") != token:
            self.license_status = current
            self.update_license_status_ui()
            return
        if error:
            current["device_error"] = error
            self.license_status = current
            if show_error:
                messagebox.showinfo("会员校验失败", error)
        else:
            try:
                self.license_status = save_license_status(status)
            except OSError as save_error:
                self.license_status = normalize_license_status(status)
                if show_error:
                    messagebox.showinfo("会员校验失败", f"授权状态保存失败：{save_error}")
        self.member_center_order_refresh_requested = False
        self.update_license_status_ui(enforce_lock=not bool(error))

    def update_license_status_ui(self, enforce_lock=True):
        if hasattr(self, "local_status_label") and self.local_status_label.winfo_exists():
            self.local_status_label.set_license_display(self.get_license_display())
        if hasattr(self, "refresh_member_center_view"):
            self.refresh_member_center_view()
        if hasattr(self, "target_hero_name_label") and self.target_hero_name_label.winfo_exists():
            self.target_hero_name_label.configure(text=self.get_target_hero_name_text())
        if hasattr(self, "target_stamp") and self.target_stamp and self.target_stamp.winfo_exists():
            self.target_stamp.set_text(self.get_user_stamp_text())
        if is_membership_valid_status(self.license_status) and getattr(self, "active_module", "") == "locked":
            self.show_target_page()
            return
        if enforce_lock and hasattr(self, "body") and not is_membership_valid_status(self.license_status):
            if getattr(self, "active_module", "") != "locked":
                self.show_login_required_page()

    def refresh_license_status(self, force=False, background=True):
        self.license_status = normalize_license_status(load_license_status())
        self.update_license_status_ui()
        if background:
            self.request_license_status_refresh(force=force)
        else:
            self.sync_subscription_from_server(show_error=False, force=force)
            self.update_license_status_ui()

    def schedule_license_refresh(self):
        if self.license_refresh_job:
            try:
                self.after_cancel(self.license_refresh_job)
            except tk.TclError:
                pass
        self.license_refresh_job = self.after(60000, self.refresh_license_status_periodically)

    def refresh_license_status_periodically(self):
        self.license_refresh_job = None
        self.refresh_license_status()
        self.schedule_license_refresh()
