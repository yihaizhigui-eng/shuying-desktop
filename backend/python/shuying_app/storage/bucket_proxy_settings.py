# -*- coding: utf-8 -*-
"""Bucket proxy persistence and diagnostics helpers."""

from __future__ import annotations

import base64
import re

from shuying_app.app.app_config import BUCKET_PROXY_REGION_OPTIONS, BUCKET_PROXY_SETTINGS_PATH
from shuying_app.storage import bucket_proxy_store as modular_bucket_proxy_store


def default_bucket_proxy_settings():
    return modular_bucket_proxy_store.default_bucket_proxy_settings(BUCKET_PROXY_REGION_OPTIONS)


def normalize_bucket_proxy_settings(raw):
    return modular_bucket_proxy_store.normalize_bucket_proxy_settings(raw, BUCKET_PROXY_REGION_OPTIONS)


def load_bucket_proxy_settings(path=BUCKET_PROXY_SETTINGS_PATH):
    return modular_bucket_proxy_store.load_bucket_proxy_settings(path, BUCKET_PROXY_REGION_OPTIONS)


def save_bucket_proxy_settings(settings, path=BUCKET_PROXY_SETTINGS_PATH):
    return modular_bucket_proxy_store.save_bucket_proxy_settings(settings, path, BUCKET_PROXY_REGION_OPTIONS)


def expand_bucket_proxy_text_candidates(value, max_depth=2):
    text = str(value or "").strip()
    if not text:
        return [""]
    candidates = []
    queue = [(text, 0)]
    seen = {text}

    def maybe_add(candidate):
        candidate = str(candidate or "").strip()
        if candidate and candidate not in candidates:
            candidates.append(candidate)

    while queue:
        current, depth = queue.pop(0)
        maybe_add(current)
        if depth >= max_depth or not re.fullmatch(r"[A-Za-z0-9+/=_-]+", current):
            continue
        padded = current + "=" * ((4 - len(current) % 4) % 4)
        for decoder in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                decoded = decoder(padded)
            except Exception:
                continue
            decoded_text = decoded.decode("utf-8", errors="ignore").strip("\x00\r\n\t ")
            if not decoded_text:
                continue
            printable_ratio = sum(32 <= ord(ch) < 127 for ch in decoded_text) / max(len(decoded_text), 1)
            if printable_ratio < 0.85:
                continue
            if decoded_text not in seen:
                seen.add(decoded_text)
                queue.append((decoded_text, depth + 1))
    return candidates or [text]


def format_bucket_proxy_error_summary(error):
    parts = []
    status_code = getattr(error, "status_code", None)
    if status_code:
        parts.append(f"HTTP {status_code}")
    code = getattr(error, "code", None)
    if code:
        parts.append(f"code={code}")
    ec = getattr(error, "ec", None)
    if ec:
        parts.append(f"x-tos-ec={ec}")
    response = error.args[0] if getattr(error, "args", None) else None
    headers = getattr(response, "headers", {}) if response is not None else {}
    if isinstance(headers, dict):
        header_ec = headers.get("x-tos-ec")
        if header_ec and f"x-tos-ec={header_ec}" not in parts:
            parts.append(f"x-tos-ec={header_ec}")
        request_id = headers.get("x-tos-request-id")
        if request_id:
            parts.append(f"request_id={request_id}")
    request_id = getattr(error, "request_id", None)
    if request_id and f"request_id={request_id}" not in parts:
        parts.append(f"request_id={request_id}")
    message = str(getattr(error, "message", "") or "").strip()
    if message:
        parts.append(message)
    if not parts:
        parts.append(error.__class__.__name__)
    return "；".join(parts)
