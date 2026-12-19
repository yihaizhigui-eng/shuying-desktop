# -*- coding: utf-8 -*-
"""Local security helpers.

The Windows DPAPI helpers are used for per-user login credential cache data.
They return an empty string on unsupported platforms or decryption failure.
"""

from __future__ import annotations

import base64
import ctypes
import os
from ctypes import wintypes


class WindowsDataBlob(ctypes.Structure):
    _fields_ = (
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    )


def protect_windows_user_text(text: str) -> str:
    text = str(text or "")
    if not text or os.name != "nt":
        return ""
    raw = text.encode("utf-8")
    input_buffer = ctypes.create_string_buffer(raw)
    input_blob = WindowsDataBlob(len(raw), ctypes.cast(input_buffer, ctypes.POINTER(ctypes.c_byte)))
    output_blob = WindowsDataBlob()
    try:
        ok = ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(input_blob),
            "ShuYing login cache",
            None,
            None,
            None,
            0,
            ctypes.byref(output_blob),
        )
        if not ok:
            return ""
        protected = ctypes.string_at(output_blob.pbData, output_blob.cbData)
        return base64.b64encode(protected).decode("ascii")
    except Exception:
        return ""
    finally:
        if output_blob.pbData:
            try:
                ctypes.windll.kernel32.LocalFree(output_blob.pbData)
            except Exception:
                pass


def unprotect_windows_user_text(encoded: str) -> str:
    encoded = str(encoded or "").strip()
    if not encoded or os.name != "nt":
        return ""
    try:
        protected = base64.b64decode(encoded)
    except (ValueError, OSError):
        return ""
    input_buffer = ctypes.create_string_buffer(protected)
    input_blob = WindowsDataBlob(len(protected), ctypes.cast(input_buffer, ctypes.POINTER(ctypes.c_byte)))
    output_blob = WindowsDataBlob()
    try:
        ok = ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(input_blob),
            None,
            None,
            None,
            None,
            0,
            ctypes.byref(output_blob),
        )
        if not ok:
            return ""
        return ctypes.string_at(output_blob.pbData, output_blob.cbData).decode("utf-8", errors="ignore")
    except Exception:
        return ""
    finally:
        if output_blob.pbData:
            try:
                ctypes.windll.kernel32.LocalFree(output_blob.pbData)
            except Exception:
                pass
