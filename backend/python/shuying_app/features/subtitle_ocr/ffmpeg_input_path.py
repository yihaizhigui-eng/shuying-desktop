# -*- coding: utf-8 -*-
"""Helpers for feeding Windows-hostile paths to ffmpeg safely."""

from __future__ import annotations

import contextlib
import ctypes
import hashlib
import os
import shutil
import tempfile
import time
from pathlib import Path


def _is_ascii_path(value):
    try:
        str(value).encode("ascii")
    except UnicodeEncodeError:
        return False
    return True


def _same_drive(left, right):
    if os.name != "nt":
        return True
    return Path(left).drive.lower() == Path(right).drive.lower()


def _windows_short_path(path):
    if os.name != "nt":
        return ""
    try:
        kernel32 = ctypes.windll.kernel32
        get_short_path = kernel32.GetShortPathNameW
        get_short_path.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
        get_short_path.restype = ctypes.c_uint
        needed = get_short_path(str(path), None, 0)
        if needed <= 0:
            return ""
        buffer = ctypes.create_unicode_buffer(needed + 1)
        written = get_short_path(str(path), buffer, needed + 1)
        candidate = buffer.value if written else ""
    except Exception:
        return ""
    if candidate and _is_ascii_path(candidate) and Path(candidate).exists():
        return candidate
    return ""


def _ascii_alias_dirs(source_path):
    candidates = []
    temp_root = Path(tempfile.gettempdir())
    if _same_drive(source_path, temp_root):
        candidates.append(temp_root / "shuying_ffmpeg_input")
    if os.name == "nt" and source_path.anchor:
        candidates.append(Path(source_path.anchor) / "shuying_ffmpeg_input")
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data and _same_drive(source_path, local_app_data):
        candidates.append(Path(local_app_data) / "ShuYingAI" / "ffmpeg_input")

    seen = set()
    for candidate in candidates:
        key = str(candidate).lower()
        if key in seen or not _is_ascii_path(candidate):
            continue
        seen.add(key)
        yield candidate


def _safe_alias_suffix(path):
    suffix = Path(path).suffix
    if suffix and _is_ascii_path(suffix) and len(suffix) <= 16:
        return suffix
    return ".media"


def _make_ascii_alias(source_path, *, allow_copy=False):
    source_path = Path(source_path).resolve()
    digest = hashlib.sha256(str(source_path).encode("utf-8", errors="ignore")).hexdigest()[:16]
    suffix = _safe_alias_suffix(source_path)
    last_error = None
    for alias_dir in _ascii_alias_dirs(source_path):
        try:
            alias_dir.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            last_error = error
            continue
        alias_path = alias_dir / f"in_{os.getpid()}_{time.time_ns()}_{digest}{suffix}"
        try:
            os.link(str(source_path), str(alias_path))
            return alias_path
        except OSError as error:
            last_error = error
            if not allow_copy:
                continue
        if allow_copy:
            try:
                shutil.copyfile(str(source_path), str(alias_path))
                return alias_path
            except OSError as error:
                last_error = error
                continue
    if last_error:
        return None
    return None


@contextlib.contextmanager
def ffmpeg_safe_input_path(video_path, *, allow_copy=False):
    """Yield an ffmpeg-readable input path, preferring zero-copy aliases."""

    original = Path(str(video_path or ""))
    original_text = str(original)
    if os.name != "nt" or _is_ascii_path(original_text):
        yield original_text
        return

    short_path = _windows_short_path(original)
    if short_path:
        yield short_path
        return

    alias_path = _make_ascii_alias(original, allow_copy=allow_copy)
    if not alias_path:
        yield original_text
        return
    try:
        yield str(alias_path)
    finally:
        try:
            alias_path.unlink(missing_ok=True)
        except OSError:
            pass


__all__ = ["ffmpeg_safe_input_path"]
