# -*- coding: utf-8 -*-
"""Sensitive runtime cache scrubbing helpers."""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.parse
import uuid
from datetime import datetime
from pathlib import Path

from shuying_app.services.runtime_cleanup_cache import (
    is_runtime_cache_item_old,
    is_safe_runtime_cleanup_target,
)
from shuying_app.services.runtime_cleanup_common import (
    RUNTIME_SENSITIVE_CACHE_NAMES,
    RUNTIME_SENSITIVE_MANIFEST_NAMES,
    SIGNED_URL_QUERY_MARKERS,
    retention_seconds,
)


def get_jwt_expiration_time(token):
    token = str(token or "").strip()
    parts = token.split(".")
    if len(parts) < 2:
        return None
    payload_part = parts[1] if len(parts) >= 3 else parts[0]
    payload = payload_part + "=" * (-len(payload_part) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode(payload.encode("ascii")).decode("utf-8"))
    except Exception:
        return None
    try:
        return float(data.get("exp", 0) or 0)
    except (TypeError, ValueError):
        return None


def looks_like_signed_url(value):
    value = str(value or "").strip()
    if not value.lower().startswith(("http://", "https://")):
        return False
    parsed = urllib.parse.urlparse(value)
    query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
    query_keys = {key.lower() for key in query}
    return bool(query_keys & SIGNED_URL_QUERY_MARKERS)


def parse_runtime_cache_timestamp(value):
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return parsed.timestamp()
    except (TypeError, ValueError, OSError):
        return None


def scrub_sensitive_json_payload(
    value,
    *,
    secret_keys,
    signed_url_keys,
    token_grace_seconds,
    now=None,
    scrub_all_signed_urls=False,
    token_retention_seconds=None,
):
    now = time.time() if now is None else float(now)
    scrubbed = 0
    if isinstance(value, dict):
        expires_at = None
        try:
            expires_at = float(value.get("expires_at", 0) or 0)
        except (TypeError, ValueError):
            expires_at = None
        expired_entry = bool(expires_at and expires_at <= now + token_grace_seconds)
        saved_timestamp = parse_runtime_cache_timestamp(value.get("saved_at") or value.get("created_at") or value.get("updated_at"))
        stale_entry = bool(token_retention_seconds and saved_timestamp and now - saved_timestamp >= float(token_retention_seconds))
        for key, item in list(value.items()):
            key_text = str(key or "")
            key_lower = key_text.lower()
            if key_lower in secret_keys and isinstance(item, str) and item:
                value[key] = ""
                scrubbed += 1
                continue
            is_signed_key = key_lower in signed_url_keys or (key_lower == "url" and looks_like_signed_url(item))
            if is_signed_key and isinstance(item, str) and item and (scrub_all_signed_urls or expired_entry or stale_entry):
                value[key] = ""
                scrubbed += 1
                continue
            scrubbed += scrub_sensitive_json_payload(
                item,
                secret_keys=secret_keys,
                signed_url_keys=signed_url_keys,
                token_grace_seconds=token_grace_seconds,
                now=now,
                scrub_all_signed_urls=scrub_all_signed_urls,
                token_retention_seconds=token_retention_seconds,
            )
    elif isinstance(value, list):
        for item in value:
            scrubbed += scrub_sensitive_json_payload(
                item,
                secret_keys=secret_keys,
                signed_url_keys=signed_url_keys,
                token_grace_seconds=token_grace_seconds,
                now=now,
                scrub_all_signed_urls=scrub_all_signed_urls,
                token_retention_seconds=token_retention_seconds,
            )
    return scrubbed


def scrub_sensitive_json_file(
    path,
    *,
    base_dir,
    secret_keys,
    signed_url_keys,
    token_grace_seconds,
    scrub_all_signed_urls=False,
    token_retention_seconds=None,
):
    path = Path(path)
    if not path.exists() or not path.is_file() or not is_safe_runtime_cleanup_target(path, base_dir):
        return 0
    try:
        if path.stat().st_size > 80 * 1024 * 1024:
            return 0
    except OSError:
        return 0
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return 0
    scrubbed = scrub_sensitive_json_payload(
        payload,
        secret_keys=secret_keys,
        signed_url_keys=signed_url_keys,
        token_grace_seconds=token_grace_seconds,
        scrub_all_signed_urls=scrub_all_signed_urls,
        token_retention_seconds=token_retention_seconds,
    )
    if not scrubbed:
        return 0
    try:
        tmp_path = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, path)
        return scrubbed
    except OSError:
        return 0


def iter_sensitive_runtime_json_files(retention_value=None, *, base_dir, default_retention_seconds):
    now = time.time()
    retention = retention_seconds(retention_value, default_retention_seconds)
    cache_root = Path(base_dir) / "cache"
    for name in RUNTIME_SENSITIVE_CACHE_NAMES:
        root = cache_root / name
        if not root.exists() or not root.is_dir():
            continue
        try:
            for path in root.rglob("*.json"):
                if is_runtime_cache_item_old(path, now, retention):
                    yield path, True
        except OSError:
            continue
    result_root = Path(base_dir) / "video_copywriting_results"
    if result_root.exists() and result_root.is_dir():
        try:
            for result_dir in result_root.iterdir():
                evidence_dir = result_dir / "evidence"
                if not evidence_dir.exists() or not evidence_dir.is_dir():
                    continue
                for path in evidence_dir.rglob("*.json"):
                    if path.name not in RUNTIME_SENSITIVE_MANIFEST_NAMES:
                        continue
                    if is_runtime_cache_item_old(path, now, retention):
                        yield path, True
        except OSError:
            pass
