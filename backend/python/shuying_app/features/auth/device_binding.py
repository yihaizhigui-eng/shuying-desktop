# -*- coding: utf-8 -*-
"""Pure helpers for enforcing account-to-machine binding limits."""

from __future__ import annotations


DEFAULT_MAX_BIND_DEVICES = 2
MONTH_YEAR_MAX_BIND_DEVICES = 2
LIFETIME_BASE_BIND_DEVICES = 1
ABSOLUTE_MAX_BIND_DEVICES = 2

_DEVICE_ID_KEYS = ("device_id", "machine_code", "machine_id", "fingerprint")
_DEVICE_LIMIT_KEYS = (
    "max_bind_devices",
    "max_devices",
    "device_limit",
    "max_machine_codes",
    "machine_code_limit",
)
_UNBOUND_DEVICE_STATES = {"unbound", "released", "deleted", "disabled", "revoked"}


def extract_device_id(item) -> str:
    if not isinstance(item, dict):
        return ""
    for key in _DEVICE_ID_KEYS:
        value = str(item.get(key) or "").strip()
        if value:
            return value
    return ""


def extract_devices(payload) -> list:
    if not isinstance(payload, dict):
        return []
    devices = payload.get("devices")
    return list(devices) if isinstance(devices, list) else []


def is_device_bound(item, fallback=True) -> bool:
    if not isinstance(item, dict):
        return bool(fallback)
    if item.get("bound") is False or item.get("unbound") or item.get("released"):
        return False
    state = str(item.get("status") or item.get("state") or "").strip().lower()
    if state in _UNBOUND_DEVICE_STATES:
        return False
    return bool(fallback)


def _non_negative_int(value, default=0) -> int:
    try:
        return max(int(value), 0)
    except (TypeError, ValueError):
        return max(int(default), 0)


def _first_positive_limit(*payloads) -> int:
    for payload in payloads:
        if not isinstance(payload, dict):
            continue
        for key in _DEVICE_LIMIT_KEYS:
            limit = _non_negative_int(payload.get(key), 0)
            if limit > 0:
                return limit
        for nested_key in ("quota", "limits", "device_quota", "subscription"):
            nested = payload.get(nested_key)
            if isinstance(nested, dict):
                limit = _first_positive_limit(nested)
                if limit > 0:
                    return limit
    return 0


def _extract_card_type(payload) -> str:
    if not isinstance(payload, dict):
        return ""
    return str(
        payload.get("card_type")
        or payload.get("plan_type")
        or payload.get("card")
        or payload.get("type")
        or payload.get("plan")
        or ""
    ).strip().lower()


def _extract_card_label(payload) -> str:
    if not isinstance(payload, dict):
        return ""
    return str(payload.get("card_label") or payload.get("plan_name") or payload.get("title") or "").strip()


def is_lifetime_license_payload(*payloads) -> bool:
    for payload in payloads:
        if not isinstance(payload, dict):
            continue
        card_type = _extract_card_type(payload)
        card_label = _extract_card_label(payload)
        if bool(payload.get("lifetime") or payload.get("permanent")):
            return True
        if card_type in {"lifetime", "permanent"}:
            return True
        if card_label in {"永久", "永久卡", "永久授权"}:
            return True
    return False


def is_month_or_year_license_payload(*payloads) -> bool:
    for payload in payloads:
        if not isinstance(payload, dict):
            continue
        card_type = _extract_card_type(payload)
        card_label = _extract_card_label(payload)
        if card_type in {"month", "monthly", "year", "yearly", "annual"}:
            return True
        if card_label in {"月卡", "年卡"}:
            return True
    return False


def get_max_bind_devices_for_license(payload=None, license_status=None) -> int:
    payload = payload if isinstance(payload, dict) else {}
    license_status = license_status if isinstance(license_status, dict) else {}
    reported_max_devices = _first_positive_limit(payload, license_status)

    if is_lifetime_license_payload(payload, license_status):
        max_devices = reported_max_devices or LIFETIME_BASE_BIND_DEVICES
        return max(LIFETIME_BASE_BIND_DEVICES, min(max_devices, ABSOLUTE_MAX_BIND_DEVICES))

    if is_month_or_year_license_payload(payload, license_status):
        return MONTH_YEAR_MAX_BIND_DEVICES

    max_devices = reported_max_devices or DEFAULT_MAX_BIND_DEVICES
    return min(max_devices, ABSOLUTE_MAX_BIND_DEVICES)


def assess_device_binding(payload, current_device_id: str, license_status=None) -> dict:
    payload = payload if isinstance(payload, dict) else {}
    devices = extract_devices(payload)
    current_device_id = str(current_device_id or "").strip()
    has_unbound_records = any(not is_device_bound(item, True) for item in devices)
    bound_ids = {
        device_id
        for item in devices
        if is_device_bound(item, True) and (device_id := extract_device_id(item))
    }
    already_bound = bool(current_device_id and current_device_id in bound_ids)
    max_devices = get_max_bind_devices_for_license(payload, license_status)
    reported_bound_value = payload.get("bound_devices")
    if reported_bound_value in (None, "") and not has_unbound_records:
        reported_bound_value = payload.get("device_count")
    reported_bound = _non_negative_int(
        reported_bound_value if reported_bound_value not in (None, "") else len(bound_ids),
        len(bound_ids),
    )
    bound_devices = max(reported_bound, len(bound_ids))
    remaining_binds = _non_negative_int(payload.get("remaining_binds", max(max_devices - bound_devices, 0)))
    remaining_binds = min(remaining_binds, max(max_devices - bound_devices, 0))
    return {
        "devices": devices,
        "already_bound": already_bound,
        "can_bind": already_bound or bound_devices < max_devices,
        "max_bind_devices": max_devices,
        "bound_devices": bound_devices,
        "remaining_binds": remaining_binds,
    }


def build_device_limit_message(max_devices=DEFAULT_MAX_BIND_DEVICES) -> str:
    max_devices = _non_negative_int(max_devices, DEFAULT_MAX_BIND_DEVICES)
    return f"当前账号最多绑定 {max_devices} 台电脑，本机机器码尚未绑定且设备名额已用完。"


def mask_device_id(device_id: str, visible=8) -> str:
    text = str(device_id or "").strip()
    if not text:
        return "未记录"
    visible = max(int(visible), 4)
    suffix = text[-visible:]
    return f"****{suffix}"
