# -*- coding: utf-8 -*-
"""In-memory lookup for prompt fragments extracted from protected bytecode."""

from __future__ import annotations

import hashlib
import hmac
import os
import threading
from pathlib import Path
from typing import Any

from shuying_app.features.skill_manager.logic_protected_bundle import (
    decrypt_protected_payload,
)


CORE_PROMPT_BUNDLE_TYPE = "core_python_prompts"
CORE_PROMPT_BUNDLE_VERSION = 1
CORE_PROMPT_BUNDLE_FILENAME = "core_prompt_library.bin"

_bundle_lock = threading.RLock()
_bundle_cache: dict[str, str] | None = None
_bundle_cache_path: Path | None = None


class ProtectedPromptRuntimeError(RuntimeError):
    """A protected prompt bundle is absent, corrupt, or inconsistent."""


def core_prompt_bundle_path(backend_root: Path | str | None = None) -> Path:
    explicit = str(os.environ.get("SHUYING_CORE_PROMPT_BUNDLE") or "").strip()
    if explicit and backend_root is None:
        return Path(explicit).expanduser().resolve()
    if backend_root is None:
        configured = str(os.environ.get("SHUYING_BACKEND_ROOT") or "").strip()
        backend_root = configured or Path(__file__).resolve().parents[1]
    return (
        Path(backend_root).expanduser().resolve()
        / "extra_resources"
        / CORE_PROMPT_BUNDLE_FILENAME
    )


def load_core_prompt_entries(
    bundle_path: Path | str | None = None,
) -> dict[str, str]:
    path = (
        Path(bundle_path).expanduser().resolve()
        if bundle_path is not None
        else core_prompt_bundle_path()
    )
    if not path.is_file():
        raise ProtectedPromptRuntimeError(f"Protected prompt bundle is missing: {path}")
    try:
        payload = decrypt_protected_payload(path)
    except (OSError, ValueError) as error:
        raise ProtectedPromptRuntimeError(
            f"Protected prompt bundle cannot be decrypted: {path}: {error}"
        ) from error
    if payload.get("version") != CORE_PROMPT_BUNDLE_VERSION:
        raise ProtectedPromptRuntimeError("Unsupported protected prompt bundle version.")
    if payload.get("bundleType") != CORE_PROMPT_BUNDLE_TYPE:
        raise ProtectedPromptRuntimeError("Unexpected protected prompt bundle type.")
    raw_entries = payload.get("entries")
    if (
        not isinstance(raw_entries, dict)
        or not raw_entries
        or payload.get("entryCount") != len(raw_entries)
    ):
        raise ProtectedPromptRuntimeError("Protected prompt bundle entry count is invalid.")

    entries: dict[str, str] = {}
    for raw_key, raw_entry in raw_entries.items():
        key = str(raw_key or "").strip()
        if not key or not isinstance(raw_entry, dict):
            raise ProtectedPromptRuntimeError("Protected prompt bundle has an invalid entry.")
        text = raw_entry.get("text")
        digest = str(raw_entry.get("sha256") or "").strip().lower()
        sensitive = raw_entry.get("sensitive")
        if not isinstance(text, str):
            raise ProtectedPromptRuntimeError(f"Protected prompt entry {key} has no text.")
        if not isinstance(sensitive, bool):
            raise ProtectedPromptRuntimeError(
                f"Protected prompt entry {key} has invalid sensitivity metadata."
            )
        encoded = text.encode("utf-8")
        actual_digest = hashlib.sha256(encoded).hexdigest()
        expected_key = "cp_" + actual_digest[:40]
        if not hmac.compare_digest(key, expected_key):
            raise ProtectedPromptRuntimeError(
                f"Protected prompt entry key is invalid: {key}"
            )
        if not hmac.compare_digest(digest, actual_digest):
            raise ProtectedPromptRuntimeError(
                f"Protected prompt entry {key} failed digest validation."
            )
        if raw_entry.get("chars") != len(text) or raw_entry.get("utf8Bytes") != len(encoded):
            raise ProtectedPromptRuntimeError(
                f"Protected prompt entry {key} failed size validation."
            )
        entries[key] = text
    return entries


def protected_prompt_text(key: Any) -> str:
    """Return one authenticated prompt fragment without writing plaintext."""

    normalized = str(key or "").strip()
    if not normalized:
        raise ProtectedPromptRuntimeError("Protected prompt key is required.")
    path = core_prompt_bundle_path()
    global _bundle_cache, _bundle_cache_path
    with _bundle_lock:
        if _bundle_cache is None or _bundle_cache_path != path:
            _bundle_cache = load_core_prompt_entries(path)
            _bundle_cache_path = path
        try:
            return _bundle_cache[normalized]
        except KeyError as error:
            raise ProtectedPromptRuntimeError(
                f"Protected prompt entry is missing: {normalized}"
            ) from error


def clear_protected_prompt_cache() -> None:
    global _bundle_cache, _bundle_cache_path
    with _bundle_lock:
        _bundle_cache = None
        _bundle_cache_path = None


__all__ = [
    "CORE_PROMPT_BUNDLE_FILENAME",
    "CORE_PROMPT_BUNDLE_TYPE",
    "CORE_PROMPT_BUNDLE_VERSION",
    "ProtectedPromptRuntimeError",
    "clear_protected_prompt_cache",
    "core_prompt_bundle_path",
    "load_core_prompt_entries",
    "protected_prompt_text",
]
