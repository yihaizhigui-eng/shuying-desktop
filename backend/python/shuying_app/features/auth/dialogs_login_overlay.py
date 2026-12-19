# -*- coding: utf-8 -*-
"""Login loading overlay animation helpers."""

from __future__ import annotations

import math
import tkinter as tk

_deps = {}
AUTH_SERVER_URL = ""
LICENSE_CARD_LABELS = ()
REGISTER_ACTIVATION_CODE_PLACEHOLDER = ""
REGISTER_EMAIL_CODE_COOLDOWN_SECONDS = 60
AuthServerError = Exception


def configure_auth_login_overlay_dependencies(**deps):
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

class AuthLoginOverlayMixin:
    def show_login_loading_overlay(self, dialog, message="正在登录中"):
        self.hide_login_loading_overlay()
        if not self.winfo_exists():
            return
        self.update_idletasks()
        overlay = tk.Toplevel(self)
        overlay.overrideredirect(True)
        overlay.configure(bg="#06111d")
        overlay.transient(self)
        try:
            overlay.attributes("-alpha", 0.96)
            overlay.attributes("-topmost", True)
        except tk.TclError:
            pass
        self.update_login_loading_overlay_geometry(overlay)
        overlay.lift()
        try:
            overlay.grab_set()
        except tk.TclError:
            pass

        loading_bg = "#06111d"
        content = tk.Frame(overlay, bg=loading_bg, highlightthickness=0)
        content.place(relx=0.5, rely=0.5, anchor="center", width=280, height=168)
        canvas = tk.Canvas(content, width=158, height=82, bg=loading_bg, highlightthickness=0, bd=0)
        canvas.pack(pady=(30, 0))
        label = tk.Label(
            content,
            text=f"{message}，请稍候。",
            bg=loading_bg,
            fg="#e6f7ff",
            font=("Microsoft YaHei UI", 11, "bold"),
        )
        label.pack(pady=(0, 0))

        self.login_loading_overlay = overlay
        self.login_loading_canvas = canvas
        self.login_loading_label = label
        self.login_loading_step = 0
        self.draw_login_loading_overlay(message)

    def update_login_loading_overlay_geometry(self, overlay=None):
        overlay = overlay or self.login_loading_overlay
        if not overlay or not overlay.winfo_exists():
            return
        try:
            self.update_idletasks()
            width = max(self.winfo_width(), 1)
            height = max(self.winfo_height(), 1)
            x = self.winfo_rootx()
            y = self.winfo_rooty()
            overlay.geometry(f"{width}x{height}+{x}+{y}")
        except tk.TclError:
            pass

    def draw_login_loading_overlay(self, message="正在登录中"):
        canvas = self.login_loading_canvas
        overlay = self.login_loading_overlay
        if not canvas or not overlay or not overlay.winfo_exists():
            self.login_loading_job = None
            return
        self.update_login_loading_overlay_geometry(overlay)
        canvas.delete("all")
        colors = ["#19aebf", "#90c7b2", "#ffd765", "#ff8067", "#ff5c5c", "#ff4c6b", "#ff6a6a"]
        center_y = 42
        start_x = 22
        gap = 19
        bar_w = 10
        for index, color in enumerate(colors):
            wave = 0.5 + 0.5 * math.sin(self.login_loading_step * 0.44 - index * 0.68)
            height = 20 + wave * 30
            x1 = start_x + index * gap
            y1 = center_y - height / 2
            rounded_rect(canvas, x1, y1, x1 + bar_w, center_y + height / 2, 5, color, None)

        if self.login_loading_label and self.login_loading_label.winfo_exists():
            dots = "." * (self.login_loading_step // 7 % 4)
            self.login_loading_label.configure(text=f"{message}，请稍候{dots or '.'}")
        self.login_loading_step += 1
        self.login_loading_job = self.after(55, lambda: self.draw_login_loading_overlay(message))

    def hide_login_loading_overlay(self):
        if self.login_loading_job:
            try:
                self.after_cancel(self.login_loading_job)
            except tk.TclError:
                pass
            self.login_loading_job = None
        if self.login_loading_overlay and self.login_loading_overlay.winfo_exists():
            try:
                self.login_loading_overlay.grab_release()
            except tk.TclError:
                pass
            self.login_loading_overlay.destroy()
        self.login_loading_overlay = None
        self.login_loading_canvas = None
        self.login_loading_label = None
