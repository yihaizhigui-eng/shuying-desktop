# -*- coding: utf-8 -*-
"""License dialog payload, preview, and save flow."""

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


def configure_auth_license_state_dependencies(**deps):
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


class AuthLicenseStateMixin:
        def get_license_dialog_payload(self):
            card_type = get_license_card_type_from_label(self.license_card_label_var.get())
            return {
                "signed": bool(self.license_signed_var.get()),
                "lifetime": card_type == "lifetime",
                "card_type": card_type,
                "plan_name": get_license_card_label(card_type),
                "activated_at": self.license_activated_var.get().strip(),
                "expires_at": self.license_expires_var.get().strip(),
            }

        def refresh_license_dialog_preview(self):
            if not hasattr(self, "license_dialog_status") or not self.license_dialog_status.winfo_exists():
                return
            payload = self.get_license_dialog_payload()
            signed = payload["signed"]
            lifetime = signed and payload["card_type"] == "lifetime"
            date_state = tk.DISABLED if not signed or lifetime else tk.NORMAL
            if hasattr(self, "license_activated_entry") and self.license_activated_entry.winfo_exists():
                self.license_activated_entry.configure(state=date_state)
            if hasattr(self, "license_expires_entry") and self.license_expires_entry.winfo_exists():
                self.license_expires_entry.configure(state=date_state)

            display = build_license_display(payload)
            colors = {
                "active": "#66f2a6",
                "lifetime": "#66f2a6",
                "signed": "#7fc8ff",
                "warning": "#ffd863",
                "expired": self.colors["red"],
                "unsigned": "#748399",
            }
            self.license_dialog_status.configure(
                text=f"{display['label']} · {display['detail']}",
                fg=colors.get(display["state"], "#748399"),
            )

        def save_license_status_from_dialog(self):
            payload = self.get_license_dialog_payload()
            signed = payload["signed"]
            lifetime = signed and payload["card_type"] == "lifetime"
            activated_at = payload["activated_at"]
            expires_at = payload["expires_at"]
            if not signed:
                payload["lifetime"] = False
                payload["plan_name"] = ""
                payload["card_type"] = ""
                payload["activated_at"] = ""
                payload["expires_at"] = ""
            elif lifetime:
                payload["lifetime"] = True
                payload["expires_at"] = ""
            else:
                activated_on = parse_license_expiry(activated_at)
                if activated_on is None:
                    self.license_dialog_status.configure(text="请填写有效激活日，格式如：2026-12-31。", fg=self.colors["red"])
                    return
                payload["activated_at"] = activated_on.isoformat()
                if expires_at:
                    expires_on = parse_license_expiry(expires_at)
                    if expires_on is None:
                        self.license_dialog_status.configure(text="到期日格式不正确，应为：2026-12-31。", fg=self.colors["red"])
                        return
                    payload["expires_at"] = expires_on.isoformat()
                else:
                    payload["expires_at"] = ""

            try:
                self.license_status = save_license_status(payload)
            except OSError as error:
                self.license_dialog_status.configure(text=f"授权信息保存失败：{error}", fg=self.colors["red"])
                return

            if hasattr(self, "local_status_label") and self.local_status_label.winfo_exists():
                self.local_status_label.set_license_display(self.get_license_display())
            self.refresh_license_dialog_preview()
            self.license_dialog_status.configure(text="授权信息已保存，右上角剩余天数已更新。", fg="#66f2a6")
