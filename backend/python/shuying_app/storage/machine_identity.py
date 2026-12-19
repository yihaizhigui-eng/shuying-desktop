# -*- coding: utf-8 -*-
"""Stable, persistent identity for the current computer."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path


IDENTITY_VERSION = 2
_IDENTITY_LOCK = threading.RLock()


def _utc_now_text() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clean_device_id(value) -> str:
    text = str(value or "").strip()
    if text.startswith("dev_") and len(text) >= 12:
        return text
    return ""


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def build_windows_machine_guid_fingerprint(app_namespace: str, machine_guid: str) -> str:
    machine_guid = str(machine_guid or "").strip().casefold()
    if not machine_guid:
        return ""
    return _hash_text(f"{app_namespace}|windows-machine-guid|{machine_guid}")


def build_stable_device_id(app_namespace: str, machine_guid: str) -> str:
    fingerprint = build_windows_machine_guid_fingerprint(app_namespace, machine_guid)
    if not fingerprint:
        return ""
    return "dev_" + fingerprint[:40]


def build_legacy_device_id(app_namespace: str, device_name: str, mac_node, machine_guid: str) -> str:
    parts = [
        str(app_namespace or "").strip(),
        str(device_name or "").strip(),
        str(mac_node or "").strip(),
        str(machine_guid or "").strip(),
    ]
    raw = "|".join(part for part in parts if part) or "unknown-device"
    return "dev_" + _hash_text(raw)[:40]


def load_machine_identity(path) -> dict:
    path = Path(path)
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return dict(payload) if isinstance(payload, dict) else {}


def save_machine_identity(identity, path) -> dict:
    path = Path(path)
    payload = dict(identity if isinstance(identity, dict) else {})
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
    try:
        temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp_path, path)
    finally:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
    return payload


def _read_legacy_status_hint(path) -> tuple[str, str]:
    if not path:
        return "", ""
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "", ""
    if not isinstance(payload, dict):
        return "", ""
    return _clean_device_id(payload.get("device_id")), str(payload.get("device_name") or "").strip()


def _fallback_identity(app_namespace: str, seed: str = "") -> tuple[str, str]:
    seed = str(seed or "").strip() or uuid.uuid4().hex
    digest = _hash_text(f"{app_namespace}|persistent-fallback|{seed}")
    return "dev_" + digest[:40], seed


def get_or_create_machine_identity(
    *,
    app_namespace: str,
    identity_path,
    machine_guid: str = "",
    device_name: str = "",
    mac_node=None,
    legacy_status_path=None,
) -> dict:
    """Return one machine code that survives renames, NIC changes, and restarts."""

    identity_path = Path(identity_path)
    device_name = str(device_name or "").strip()
    machine_guid = str(machine_guid or "").strip()
    current_fingerprint = build_windows_machine_guid_fingerprint(app_namespace, machine_guid)

    with _IDENTITY_LOCK:
        existing = load_machine_identity(identity_path)
        existing_id = _clean_device_id(existing.get("device_id"))
        stored_fingerprint = str(existing.get("machine_guid_fingerprint") or "").strip()
        same_machine = not (stored_fingerprint and current_fingerprint and stored_fingerprint != current_fingerprint)
        if existing_id and same_machine:
            updated = dict(existing)
            changed = False
            if device_name and updated.get("device_name") != device_name:
                updated["device_name"] = device_name
                changed = True
            if current_fingerprint and not stored_fingerprint:
                updated["machine_guid_fingerprint"] = current_fingerprint
                changed = True
            if changed:
                updated["updated_at"] = _utc_now_text()
                save_machine_identity(updated, identity_path)
            return updated

        legacy_id = ""
        legacy_name = ""
        if not existing_id:
            legacy_id, legacy_name = _read_legacy_status_hint(legacy_status_path)

        source = "windows_machine_guid"
        fallback_seed = ""
        if legacy_id:
            device_id = legacy_id
            source = "legacy_license_migration"
        elif current_fingerprint:
            device_id = "dev_" + current_fingerprint[:40]
        else:
            device_id, fallback_seed = _fallback_identity(app_namespace, existing.get("fallback_seed"))
            source = "persistent_fallback"

        now = _utc_now_text()
        identity = {
            "version": IDENTITY_VERSION,
            "device_id": device_id,
            "device_name": device_name or legacy_name or "当前电脑",
            "source": source,
            "machine_guid_fingerprint": current_fingerprint,
            "fallback_seed": fallback_seed,
            "created_at": now,
            "updated_at": now,
        }
        return save_machine_identity(identity, identity_path)
