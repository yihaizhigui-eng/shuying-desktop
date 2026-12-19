# -*- coding: utf-8 -*-
"""Shared, portable preference for the most recently used export directory."""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path

from shuying_app.config.paths import runtime_state_dir, user_desktop_dir


PREFERENCE_VERSION = 1
PREFERENCE_FILE_NAME = "export-preferences.json"


def export_preference_file() -> Path:
    return runtime_state_dir() / "config" / PREFERENCE_FILE_NAME


def _is_internal_portable_profile(candidate: Path) -> bool:
    try:
        candidate.resolve().relative_to((runtime_state_dir() / "profile").resolve())
        return True
    except (OSError, ValueError):
        return False


def _existing_directory(value: object) -> Path | None:
    text = str(value or "").strip()
    if not text:
        return None
    candidate = Path(text).expanduser()
    if not candidate.is_absolute() or not candidate.is_dir():
        return None
    resolved = candidate.resolve()
    if _is_internal_portable_profile(resolved):
        return None
    return resolved


def remembered_export_directory() -> Path | None:
    preference = export_preference_file()
    try:
        payload = json.loads(preference.read_text("utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    try:
        version = int(payload.get("version") or 0)
    except (TypeError, ValueError):
        return None
    if version != PREFERENCE_VERSION:
        return None
    return _existing_directory(payload.get("lastDirectory"))


def default_export_directory(fallback: Path | None = None) -> Path:
    remembered = remembered_export_directory()
    if remembered is not None:
        return remembered
    desktop = _existing_directory(user_desktop_dir())
    if desktop is not None:
        return desktop
    if fallback is not None:
        return Path(fallback).expanduser().resolve()
    return user_desktop_dir().expanduser()


def remember_export_directory(directory: str | Path) -> Path:
    resolved = _existing_directory(directory)
    if resolved is None:
        raise ValueError(f"Export directory does not exist: {directory}")
    preference = export_preference_file()
    preference.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": PREFERENCE_VERSION,
        "lastDirectory": str(resolved),
        "updatedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }
    temporary = preference.with_name(
        f"{preference.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    )
    try:
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", "utf-8")
        os.replace(temporary, preference)
    finally:
        temporary.unlink(missing_ok=True)
    return resolved


def remember_export_path(target: str | Path, *, is_directory: bool = False) -> Path:
    path = Path(target).expanduser()
    directory = path if is_directory else path.parent
    return remember_export_directory(directory)


def try_remember_export_path(target: str | Path, *, is_directory: bool = False) -> bool:
    try:
        remember_export_path(target, is_directory=is_directory)
        return True
    except (OSError, ValueError, TypeError):
        return False
