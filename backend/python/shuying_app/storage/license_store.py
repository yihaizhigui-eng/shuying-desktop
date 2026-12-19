# -*- coding: utf-8 -*-
"""License status normalization and persistence."""

from __future__ import annotations

import calendar
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path

from shuying_app.config.paths import RuntimePaths
from shuying_app.features.auth.device_binding import get_max_bind_devices_for_license


LICENSE_CARD_OPTIONS = (
    ("test", "测试卡 1 天"),
    ("three_day", "三天卡"),
    ("week", "周卡"),
    ("month", "月卡"),
    ("year", "年卡"),
    ("lifetime", "永久卡"),
)
LICENSE_CARD_LABEL_BY_TYPE = dict(LICENSE_CARD_OPTIONS)
LICENSE_CARD_TYPE_BY_LABEL = {label: card_type for card_type, label in LICENSE_CARD_OPTIONS}
DEFAULT_LICENSE_STATUS_PATH = RuntimePaths().license_status


def normalize_license_card_type(value) -> str:
    text = str(value or "").strip()
    lower = text.lower()
    aliases = {
        "test": "test",
        "trial": "test",
        "test_card": "test",
        "trial_card": "test",
        "one_day": "test",
        "1day": "test",
        "测试": "test",
        "测试卡": "test",
        "体验卡": "test",
        "three_day": "three_day",
        "three_day_card": "three_day",
        "three_days": "three_day",
        "three_days_card": "three_day",
        "3day": "three_day",
        "3days": "three_day",
        "三天": "three_day",
        "三天卡": "three_day",
        "week": "week",
        "weekly": "week",
        "week_card": "week",
        "周卡": "week",
        "month": "month",
        "monthly": "month",
        "month_card": "month",
        "月卡": "month",
        "year": "year",
        "yearly": "year",
        "annual": "year",
        "annual_card": "year",
        "年卡": "year",
        "lifetime": "lifetime",
        "permanent": "lifetime",
        "永久": "lifetime",
        "永久卡": "lifetime",
    }
    return aliases.get(lower) or aliases.get(text) or ""


def get_license_card_label(card_type) -> str:
    card_type = normalize_license_card_type(card_type)
    return LICENSE_CARD_LABEL_BY_TYPE.get(card_type, "周卡")


def get_license_card_type_from_label(label) -> str:
    return LICENSE_CARD_TYPE_BY_LABEL.get(str(label or "").strip(), normalize_license_card_type(label) or "week")


def parse_license_expiry(value):
    text = str(value or "").strip()
    if not text:
        return None
    text = text.replace("/", "-").replace(".", "-")
    if "T" in text:
        text = text.split("T", 1)[0]
    if " " in text:
        text = text.split(" ", 1)[0]
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def add_calendar_months(source_date, months):
    month_index = source_date.month - 1 + months
    year = source_date.year + month_index // 12
    month = month_index % 12 + 1
    day = min(source_date.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def calculate_license_expiry(activated_on, card_type):
    card_type = normalize_license_card_type(card_type)
    if not activated_on or card_type == "lifetime":
        return None
    if card_type == "test":
        return activated_on + timedelta(days=1)
    if card_type == "three_day":
        return activated_on + timedelta(days=3)
    if card_type == "week":
        return activated_on + timedelta(days=7)
    if card_type == "month":
        return add_calendar_months(activated_on, 1)
    if card_type == "year":
        return add_calendar_months(activated_on, 12)
    return None


def normalize_license_status(raw=None, auth_server_url_default="") -> dict:
    raw = raw if isinstance(raw, dict) else {}
    expires_at = str(raw.get("expires_at") or raw.get("expire_date") or raw.get("expires") or "").strip()
    activated_at = str(raw.get("activated_at") or raw.get("start_at") or raw.get("started_at") or raw.get("issued_at") or "").strip()
    card_type = normalize_license_card_type(raw.get("card_type") or raw.get("card") or raw.get("type") or raw.get("plan_type"))
    lifetime_requested = bool(raw.get("lifetime") or raw.get("permanent") or card_type == "lifetime")
    subscription_active = bool(raw.get("subscription_active") or raw.get("member_active") or raw.get("license_active"))
    if "signed" in raw:
        signed = bool(raw.get("signed"))
    else:
        signed = bool(raw.get("active") or subscription_active or lifetime_requested or expires_at or activated_at or card_type)
    lifetime = bool(signed and lifetime_requested)
    plan_name = str(raw.get("plan_name") or raw.get("plan") or "").strip()
    card_label = get_license_card_label(card_type)
    account = str(raw.get("account") or raw.get("email") or raw.get("phone") or "").strip()
    username = str(raw.get("username") or raw.get("nickname") or raw.get("display_name") or "-").strip() or "-"
    access_token = str(raw.get("access_token") or raw.get("token") or "").strip()
    auth_server_url = str(raw.get("auth_server_url") or raw.get("server_url") or auth_server_url_default).strip()
    raw_logged_in = bool(raw.get("logged_in") or raw.get("is_logged_in") or raw.get("login") or account)
    logged_in = bool(raw_logged_in and account)
    if "device_authorized" in raw:
        device_authorized = bool(raw.get("device_authorized"))
    else:
        device_authorized = False if logged_in else True
    device_id = str(raw.get("device_id") or "").strip()
    device_name = str(raw.get("device_name") or "").strip()
    device_error = str(raw.get("device_error") or "").strip()
    devices = raw.get("devices") if isinstance(raw.get("devices"), list) else []
    max_bind_devices = get_max_bind_devices_for_license(raw, {"lifetime": lifetime, "card_type": card_type})
    try:
        bound_devices = int(raw.get("bound_devices", raw.get("device_count", len(devices))) or 0)
    except (TypeError, ValueError):
        bound_devices = len(devices)
    try:
        remaining_binds = int(raw.get("remaining_binds", max(max_bind_devices - bound_devices, 0)) or 0)
    except (TypeError, ValueError):
        remaining_binds = max(max_bind_devices - bound_devices, 0)
    try:
        remaining_unbinds = int(raw.get("remaining_unbinds", raw.get("unbind_count", 2)) or 0)
    except (TypeError, ValueError):
        remaining_unbinds = 2
    orders = []
    for orders_key in ("orders", "order_history", "transactions", "payments"):
        if isinstance(raw.get(orders_key), list):
            orders = raw.get(orders_key)
            break
    orders_sync_error = str(raw.get("orders_sync_error") or "").strip()
    orders_source = str(raw.get("orders_source") or "").strip()
    auth_server_state = str(
        raw.get("auth_server_state")
        or raw.get("authServerState")
        or "unknown"
    ).strip().lower()
    if auth_server_state not in {"unknown", "checking", "available", "unavailable", "rejected"}:
        auth_server_state = "unknown"
    auth_server_error = str(
        raw.get("auth_server_error")
        or raw.get("authServerError")
        or ""
    ).strip()
    # A rejected state is the authoritative result of a protected-session
    # check.  Never let an old login error copied into the cache leak back into
    # the member or task UI.
    if auth_server_state == "rejected":
        auth_server_error = "登录状态已失效，请重新登录。"
    try:
        auth_server_status_code = int(
            raw.get("auth_server_status_code", raw.get("authServerStatusCode", 0)) or 0
        )
    except (TypeError, ValueError):
        auth_server_status_code = 0
    auth_server_checked_at = str(
        raw.get("auth_server_checked_at")
        or raw.get("authServerCheckedAt")
        or ""
    ).strip()
    return {
        "logged_in": logged_in,
        "account": account,
        "username": username,
        "access_token": access_token,
        "auth_server_url": auth_server_url,
        "subscription_active": subscription_active,
        "device_authorized": device_authorized,
        "device_id": device_id,
        "device_name": device_name,
        "device_error": device_error,
        "signed": signed,
        "lifetime": lifetime,
        "card_type": card_type,
        "card_label": card_label,
        "activated_at": activated_at,
        "expires_at": expires_at,
        "plan_name": plan_name or (card_label if signed else "未签约"),
        "max_bind_devices": max(max_bind_devices, 0),
        "bound_devices": max(bound_devices, 0),
        "remaining_binds": max(remaining_binds, 0),
        "remaining_unbinds": max(remaining_unbinds, 0),
        "devices": devices,
        "orders": orders,
        "orders_source": orders_source,
        "orders_live_synced": bool(raw.get("orders_live_synced")),
        "orders_syncing": bool(raw.get("orders_syncing")),
        "orders_sync_error": orders_sync_error,
        "auth_server_state": auth_server_state,
        "auth_server_error": auth_server_error,
        "auth_server_status_code": max(auth_server_status_code, 0),
        "auth_server_checked_at": auth_server_checked_at,
    }


def is_license_active_status(status, today=None, auth_server_url_default="") -> bool:
    status = normalize_license_status(status, auth_server_url_default=auth_server_url_default)
    if not status.get("logged_in") or not status.get("signed") or not status.get("device_authorized"):
        return False
    if status.get("lifetime"):
        return True
    today = today or date.today()
    expires_on = parse_license_expiry(status.get("expires_at"))
    if expires_on is None:
        activated_on = parse_license_expiry(status.get("activated_at"))
        expires_on = calculate_license_expiry(activated_on, status.get("card_type"))
    return bool(expires_on and expires_on > today)


def is_membership_valid_status(status, today=None, auth_server_url_default="") -> bool:
    status = normalize_license_status(status, auth_server_url_default=auth_server_url_default)
    if not status.get("logged_in") or not status.get("signed") or not status.get("device_authorized"):
        return False
    if status.get("lifetime"):
        return True
    today = today or date.today()
    expires_on = parse_license_expiry(status.get("expires_at"))
    if expires_on is None:
        activated_on = parse_license_expiry(status.get("activated_at"))
        expires_on = calculate_license_expiry(activated_on, status.get("card_type"))
    return bool(expires_on and expires_on > today)


def apply_license_env_overrides(raw: dict) -> dict:
    raw = dict(raw if isinstance(raw, dict) else {})
    env_card_type = os.environ.get("CINEFLOW_LICENSE_CARD_TYPE", "").strip()
    env_activated = os.environ.get("CINEFLOW_LICENSE_ACTIVATED_AT", "").strip()
    env_expires = os.environ.get("CINEFLOW_LICENSE_EXPIRES_AT", "").strip()
    env_lifetime = os.environ.get("CINEFLOW_LICENSE_LIFETIME", "").strip().lower()
    env_account = os.environ.get("CINEFLOW_ACCOUNT", "").strip()
    env_username = os.environ.get("CINEFLOW_USERNAME", "").strip()
    if env_account:
        raw["account"] = env_account
        raw["logged_in"] = True
    if env_username:
        raw["username"] = env_username
    if env_card_type:
        raw["card_type"] = env_card_type
        raw["signed"] = True
    if env_activated:
        raw["activated_at"] = env_activated
        raw["signed"] = True
    if env_expires:
        raw["expires_at"] = env_expires
        raw["signed"] = True
    if env_lifetime in {"1", "true", "yes", "y"}:
        raw["card_type"] = "lifetime"
        raw["lifetime"] = True
        raw["signed"] = True
    return raw


def load_license_status(path=DEFAULT_LICENSE_STATUS_PATH, cached_email="", auth_server_url_default="") -> dict:
    path = Path(path)
    raw = {}
    if path.exists():
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                raw.update(payload)
        except (OSError, json.JSONDecodeError):
            pass
    if not str(raw.get("account") or raw.get("email") or "").strip() and cached_email:
        raw["account"] = str(cached_email or "").strip()
        raw["logged_in"] = True
    raw = apply_license_env_overrides(raw)
    return normalize_license_status(raw, auth_server_url_default=auth_server_url_default)


def save_license_status(status, path=DEFAULT_LICENSE_STATUS_PATH, auth_server_url_default="") -> dict:
    normalized = normalize_license_status(status, auth_server_url_default=auth_server_url_default)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
    return normalized
