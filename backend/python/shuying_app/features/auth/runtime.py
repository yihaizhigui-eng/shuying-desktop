# -*- coding: utf-8 -*-
"""Authentication, local license status, and login cache adapters."""

from __future__ import annotations

import os
import platform
import sys
import tkinter as tk
from ctypes import wintypes
from datetime import date
from pathlib import Path

try:
    import winreg
except ImportError:
    winreg = None

from shuying_app.app.app_config import (
    APP_USER_MODEL_ID,
    AUTH_SERVER_CONFIG_PATH,
    BASE_DIR,
    DEFAULT_AUTH_SERVER_URL,
    LICENSE_CARD_OPTIONS,
    LICENSE_STATUS_PATH,
    LOGIN_CREDENTIAL_CACHE_PATH,
    MACHINE_IDENTITY_PATH,
)
from shuying_app.features.auth.device_binding import assess_device_binding
from shuying_app.services import auth_client as modular_auth_client
from shuying_app.config import paths as modular_paths
from shuying_app.storage import license_store as modular_license_store
from shuying_app.storage import login_cache as modular_login_cache
from shuying_app.storage import machine_identity as modular_machine_identity
from shuying_app.utils import security as modular_security

def load_auth_server_url():
    bundled_config_path = None
    if getattr(sys, "frozen", False):
        bundle_dir = Path(getattr(sys, "_MEIPASS", BASE_DIR))
        bundled_config_path = modular_paths.first_existing_path(
            bundle_dir / "runtime_local" / "config" / "auth_server_config.json",
            bundle_dir / "auth_server_config.json",
            default=bundle_dir / "runtime_local" / "config" / "auth_server_config.json",
        )
    return modular_auth_client.load_auth_server_url(
        DEFAULT_AUTH_SERVER_URL,
        config_path=AUTH_SERVER_CONFIG_PATH,
        bundled_config_path=bundled_config_path,
    )


AUTH_SERVER_URL = load_auth_server_url()


def normalize_license_card_type(value):
    return modular_license_store.normalize_license_card_type(value)


def get_license_card_label(card_type):
    return modular_license_store.get_license_card_label(card_type)


def get_license_card_type_from_label(label):
    return modular_license_store.get_license_card_type_from_label(label)


def parse_license_expiry(value):
    return modular_license_store.parse_license_expiry(value)


def add_calendar_months(source_date, months):
    return modular_license_store.add_calendar_months(source_date, months)


def calculate_license_expiry(activated_on, card_type):
    return modular_license_store.calculate_license_expiry(activated_on, card_type)


AuthServerError = modular_auth_client.AuthServerError


def format_auth_server_error_message(error):
    return modular_auth_client.format_auth_server_error_message(error)


def read_auth_error_message(error):
    return modular_auth_client.read_auth_error_message(error)


def call_auth_server(method, path, data=None, token=None, timeout=8):
    return modular_auth_client.call_auth_server(AUTH_SERVER_URL, method, path, data=data, token=token, timeout=timeout)


def compact_date_text(value):
    text = str(value or "").strip()
    if not text:
        return ""
    if "T" in text:
        return text.split("T", 1)[0]
    if " " in text:
        return text.split(" ", 1)[0]
    return text[:10]


def merge_auth_subscription_status(base_status, account=None, token=None, subscription=None):
    subscription = subscription if isinstance(subscription, dict) else {}
    status = dict(base_status if isinstance(base_status, dict) else {})
    if account:
        status["account"] = account
        status["logged_in"] = True
    if token:
        status["access_token"] = token
    if AUTH_SERVER_URL:
        status["auth_server_url"] = AUTH_SERVER_URL

    plan_type = normalize_license_card_type(subscription.get("plan_type"))
    subscription_active = bool(subscription.get("subscription_active"))
    server_state = str(subscription.get("status") or "").strip().lower()
    lifetime = bool(subscription.get("lifetime")) and (subscription_active or server_state == "active")
    expires_at = compact_date_text(subscription.get("expires_at"))
    starts_at = compact_date_text(subscription.get("starts_at"))
    signed = bool(subscription_active or (server_state == "expired" and (expires_at or plan_type)))
    plan_name = str(
        subscription.get("plan_name")
        or subscription.get("plan")
        or subscription.get("card_label")
        or subscription.get("title")
        or ""
    ).strip()
    for orders_key in ("orders", "order_history", "transactions", "payments"):
        if isinstance(subscription.get(orders_key), list):
            status["orders"] = subscription.get(orders_key)
            status["orders_source"] = "/subscription/status"
            status["orders_live_synced"] = True
            status["orders_sync_error"] = ""
            break

    status["subscription_active"] = subscription_active
    status["signed"] = signed
    status["lifetime"] = lifetime
    status["card_type"] = plan_type if signed else ""
    status["card_label"] = get_license_card_label(plan_type) if plan_type else ""
    status["activated_at"] = starts_at if signed else ""
    status["expires_at"] = "" if lifetime else (expires_at if signed else "")
    status["plan_name"] = plan_name or (get_license_card_label(plan_type) if signed and plan_type else "未开通")
    quota_sources = [subscription]
    for quota_key in ("quota", "limits", "device_quota"):
        quota = subscription.get(quota_key)
        if isinstance(quota, dict):
            quota_sources.append(quota)
    for source in quota_sources:
        for field in ("max_bind_devices", "max_devices", "device_limit", "max_machine_codes", "machine_code_limit"):
            if source.get(field) not in (None, ""):
                status["max_bind_devices"] = source.get(field)
                break
        if "max_bind_devices" in status:
            break
    return normalize_license_status(status)


def get_windows_machine_guid():
    if os.name != "nt" or winreg is None:
        return ""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
            value, _value_type = winreg.QueryValueEx(key, "MachineGuid")
            return str(value or "").strip()
    except OSError:
        return ""


def get_local_device_id():
    identity = modular_machine_identity.get_or_create_machine_identity(
        app_namespace=APP_USER_MODEL_ID,
        identity_path=MACHINE_IDENTITY_PATH,
        machine_guid=get_windows_machine_guid(),
        device_name=get_local_device_name(),
        legacy_status_path=LICENSE_STATUS_PATH,
    )
    return str(identity.get("device_id") or "").strip()


def get_local_device_name():
    return platform.node() or os.environ.get("COMPUTERNAME") or "当前电脑"


def merge_auth_device_status(base_status, bind_payload=None, list_payload=None):
    status = dict(base_status if isinstance(base_status, dict) else {})
    bind_payload = bind_payload if isinstance(bind_payload, dict) else {}
    list_payload = list_payload if isinstance(list_payload, dict) else {}
    current_device_id = get_local_device_id()
    payload_for_quota = list_payload or bind_payload
    assessment = assess_device_binding(payload_for_quota, current_device_id, status)
    if "device_authorized" in bind_payload:
        device_authorized = bool(bind_payload.get("device_authorized"))
    elif bind_payload:
        device_authorized = True
    else:
        device_authorized = bool(assessment.get("already_bound"))
    device_error = str(
        bind_payload.get("device_error")
        or bind_payload.get("error")
        or (bind_payload.get("message") if not device_authorized else "")
        or ""
    ).strip()
    status["device_id"] = current_device_id
    status["device_name"] = get_local_device_name()
    status["device_authorized"] = device_authorized
    status["device_error"] = device_error
    status["max_bind_devices"] = assessment.get("max_bind_devices", status.get("max_bind_devices", 2))
    status["bound_devices"] = assessment.get("bound_devices", status.get("bound_devices", 0))
    status["remaining_binds"] = assessment.get("remaining_binds", status.get("remaining_binds", 0))
    if assessment.get("devices"):
        status["devices"] = assessment.get("devices")
    elif isinstance(list_payload.get("devices"), list):
        status["devices"] = list_payload.get("devices")
    elif isinstance(bind_payload.get("device"), dict):
        status["devices"] = [bind_payload.get("device")]
    return normalize_license_status(status)


def is_license_active_status(status, today=None):
    return modular_license_store.is_license_active_status(status, today=today, auth_server_url_default=AUTH_SERVER_URL)


def is_membership_valid_status(status, today=None):
    return modular_license_store.is_membership_valid_status(status, today=today, auth_server_url_default=AUTH_SERVER_URL)


def normalize_license_status(raw=None):
    return modular_license_store.normalize_license_status(raw, auth_server_url_default=AUTH_SERVER_URL)


def load_license_status(path=LICENSE_STATUS_PATH):
    return modular_license_store.load_license_status(
        path,
        cached_email=load_login_cached_email_only(),
        auth_server_url_default=AUTH_SERVER_URL,
    )


def save_license_status(status, path=LICENSE_STATUS_PATH):
    return modular_license_store.save_license_status(status, path, auth_server_url_default=AUTH_SERVER_URL)


def load_login_cached_email_only(path=LOGIN_CREDENTIAL_CACHE_PATH):
    return modular_login_cache.load_login_cached_email_only(path)


WindowsDataBlob = modular_security.WindowsDataBlob


def protect_windows_user_text(text):
    return modular_security.protect_windows_user_text(text)


def unprotect_windows_user_text(encoded):
    return modular_security.unprotect_windows_user_text(encoded)


def load_login_credential_cache(path=LOGIN_CREDENTIAL_CACHE_PATH):
    fallback_email = ""
    try:
        fallback_email = str(load_license_status().get("account") or "").strip()
    except Exception:
        fallback_email = ""
    return modular_login_cache.load_login_credential_cache(path, fallback_email=fallback_email)


def save_login_credential_cache(email, password, path=LOGIN_CREDENTIAL_CACHE_PATH):
    return modular_login_cache.save_login_credential_cache(email, password, path)


def clear_login_credential_cache(path=LOGIN_CREDENTIAL_CACHE_PATH):
    return modular_login_cache.clear_login_credential_cache(path)


def build_license_display(status, today=None):
    status = normalize_license_status(status)
    today = today or date.today()
    auth_server_state = str(status.get("auth_server_state") or "unknown").strip().lower()
    if auth_server_state == "unavailable":
        return {
            "state": "auth_server_unavailable",
            "label": "登录服务暂时不可用",
            "compact_label": "服务不可用",
            "days": None,
            "detail": status.get("auth_server_error") or "服务器没有正常回应，请稍后刷新登录状态。",
        }
    if auth_server_state == "checking":
        return {
            "state": "auth_server_checking",
            "label": "正在检查登录服务",
            "compact_label": "检查中",
            "days": None,
            "detail": "会员状态尚未获得服务器确认。",
        }
    if auth_server_state == "rejected":
        return {
            "state": "auth_session_rejected",
            "label": "登录状态已失效",
            "compact_label": "登录失效",
            "days": None,
            "detail": status.get("auth_server_error") or "请重新登录后继续使用。",
        }
    card_label = status.get("card_label") or get_license_card_label(status.get("card_type"))
    if not status["signed"]:
        return {
            "state": "unsigned",
            "label": "未签约",
            "compact_label": "未签约",
            "days": None,
            "detail": "等待同步卡类型和激活时间。",
        }
    if status["lifetime"]:
        return {
            "state": "lifetime",
            "label": "永久授权",
            "compact_label": "永久",
            "days": None,
            "detail": "当前为永久卡授权。",
        }

    expires_on = parse_license_expiry(status.get("expires_at"))
    if expires_on is None:
        activated_on = parse_license_expiry(status.get("activated_at"))
        expires_on = calculate_license_expiry(activated_on, status.get("card_type"))
    if expires_on is None:
        return {
            "state": "signed",
            "label": card_label,
            "compact_label": card_label[:2],
            "days": None,
            "detail": f"{card_label} · 等待同步激活时间或到期日。",
        }

    days = (expires_on - today).days
    if days <= 0:
        label = "已到期"
        compact_label = "到期"
        state = "expired"
    elif days > 9999:
        label = "永久授权"
        compact_label = "永久"
        state = "lifetime"
    else:
        label = f"剩余 {days} 天"
        compact_label = f"{days} 天"
        state = "warning" if days <= 7 else "active"

    return {
        "state": state,
        "label": label,
        "compact_label": compact_label,
        "days": max(days, 0),
        "expires_on": expires_on.isoformat(),
        "card_type": status.get("card_type"),
        "detail": f"{card_label} · 到期日期：{expires_on.isoformat()}",
    }
