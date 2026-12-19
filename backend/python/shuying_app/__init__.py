# -*- coding: utf-8 -*-
"""ShuYing AI application package."""

from __future__ import annotations

import os
import sys
from pathlib import Path


_DLL_HANDLES = []
_BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _first_existing(*paths: Path, default: Path) -> Path:
    for path in paths:
        if path.exists():
            return path
    return default


_configured_runtime = os.environ.get("SHUYING_RUNTIME_LOCAL", "").strip()
_runtime_candidates = ([Path(_configured_runtime)] if _configured_runtime else []) + [
    _BACKEND_ROOT / "r",
    _BACKEND_ROOT / "runtime_local",
]
_RUNTIME_ROOT = _first_existing(*_runtime_candidates, default=_BACKEND_ROOT / "runtime_local")
_VENDOR_DIR = _RUNTIME_ROOT / "deps" / "vendor"

if _VENDOR_DIR.exists():
    _vendor = str(_VENDOR_DIR)
    if _vendor not in sys.path:
        sys.path.insert(0, _vendor)
    if hasattr(os, "add_dll_directory"):
        try:
            _DLL_HANDLES.append(os.add_dll_directory(_vendor))
        except OSError:
            pass
    _current_path = os.environ.get("PATH", "")
    _path_parts = [part for part in _current_path.split(os.pathsep) if part]
    if _vendor.lower() not in {part.lower() for part in _path_parts}:
        os.environ["PATH"] = _vendor + (os.pathsep + _current_path if _current_path else "")

__all__ = ["__version__"]

__version__ = "modularizing"
