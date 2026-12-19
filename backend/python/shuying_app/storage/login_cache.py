# -*- coding: utf-8 -*-
"""Login credential cache storage."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from shuying_app.config.paths import RuntimePaths
from shuying_app.utils.security import protect_windows_user_text, unprotect_windows_user_text


DEFAULT_LOGIN_CACHE_PATH = RuntimePaths().login_credentials


def load_login_cached_email_only(path=DEFAULT_LOGIN_CACHE_PATH) -> str:
    path = Path(path)
    if not path.exists():
        return ""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    if not isinstance(raw, dict):
        return ""
    return str(raw.get("email") or raw.get("account") or "").strip()


def load_login_credential_cache(path=DEFAULT_LOGIN_CACHE_PATH, fallback_email: str = "") -> dict:
    path = Path(path)
    payload = {}
    if path.exists():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                payload = raw
        except (OSError, json.JSONDecodeError):
            payload = {}
    email = str(payload.get("email") or payload.get("account") or "").strip()
    protected_password = payload.get("password_dpapi")
    password = unprotect_windows_user_text(protected_password)
    if not password and not protected_password and payload.get("password"):
        password = str(payload.get("password") or "")
    if not email:
        email = str(fallback_email or "").strip()
    return {"email": email, "password": password}


def save_login_credential_cache(email, password, path=DEFAULT_LOGIN_CACHE_PATH) -> dict:
    path = Path(path)
    email = str(email or "").strip()
    password = str(password or "").strip()
    payload = {
        "version": 1,
        "email": email,
        "password_dpapi": protect_windows_user_text(password),
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def clear_login_credential_cache(path=DEFAULT_LOGIN_CACHE_PATH) -> None:
    path = Path(path)
    try:
        path.unlink(missing_ok=True)
    except TypeError:
        if path.exists():
            path.unlink()
    except OSError:
        pass
