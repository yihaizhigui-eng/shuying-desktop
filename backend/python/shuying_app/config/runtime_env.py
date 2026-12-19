# -*- coding: utf-8 -*-
"""Runtime environment setup for bundled dependencies."""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path


DND_FILES = None
TkinterDnD = None
TKINTERDND_IMPORT_ATTEMPTED = False
TKINTERDND_IMPORT_ERROR = ""

litellm = None
LITELLM_IMPORT_ATTEMPTED = False
LITELLM_IMPORT_ERROR = ""

tos = None
TOS_IMPORT_ATTEMPTED = False
TOS_IMPORT_ERROR = ""

yt_dlp = None
YTDLP_IMPORT_ATTEMPTED = False
YTDLP_IMPORT_ERROR = ""


def runtime_dir(module_file) -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(module_file).resolve().parent


def _path_key(path: Path) -> str:
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    return str(resolved).casefold() if os.name == "nt" else str(resolved)


def _runtime_local_candidates(root: Path, *parts):
    return [
        root.joinpath("r", "deps", *parts),
        root.joinpath("r", "resources", *parts),
        root.joinpath("r", *parts),
        root.joinpath("runtime_local", "deps", *parts),
        root.joinpath("runtime_local", "resources", *parts),
        root.joinpath("runtime_local", *parts),
    ]


def iter_short_runtime_backend_roots(*anchors):
    configured = os.environ.get("SHUYING_SHORT_RUNTIME_BACKEND", "").strip()
    if configured:
        yield Path(configured)
    seen = set()
    for anchor in anchors:
        try:
            path = Path(anchor).resolve()
        except OSError:
            path = Path(anchor)
        for parent in (path, *path.parents):
            name = parent.name.lower()
            candidates = []
            if name == "protected":
                candidates.append(parent / "SY" / "a" / "resources" / "b")
            elif name == "sy":
                candidates.append(parent / "a" / "resources" / "b")
            for candidate in candidates:
                key = _path_key(candidate)
                if key in seen:
                    continue
                seen.add(key)
                yield candidate


def iter_existing_runtime_dirs(runtime_root, module_file, *parts):
    module_path = Path(module_file).resolve()
    project_root = module_path.parents[2] if len(module_path.parents) > 2 else module_path.parent
    cwd = Path.cwd()
    runtime_root = Path(runtime_root)
    bundle_root = Path(getattr(sys, "_MEIPASS", runtime_root))
    short_roots = list(iter_short_runtime_backend_roots(runtime_root, module_path.parent, bundle_root))
    candidates = [
        *[candidate for root in short_roots for candidate in _runtime_local_candidates(root, *parts)],
        *_runtime_local_candidates(project_root, *parts),
        *_runtime_local_candidates(cwd, *parts),
        *_runtime_local_candidates(runtime_root, *parts),
        *_runtime_local_candidates(bundle_root, *parts),
        project_root.joinpath(*parts),
        cwd.joinpath(*parts),
        runtime_root.joinpath(*parts),
        bundle_root.joinpath(*parts),
        *[root.joinpath(*parts) for root in short_roots],
        module_path.parent.joinpath(*parts),
    ]
    seen = set()
    for path in candidates:
        key = _path_key(path)
        if key in seen:
            continue
        seen.add(key)
        if path.exists():
            try:
                yield path.resolve()
            except OSError:
                yield path


def prepend_sys_path(paths):
    for path in reversed(list(paths or [])):
        sys.path.insert(0, str(path))


def add_runtime_dll_directory(path, handles):
    path = Path(path)
    if not path.exists():
        return
    text = str(path)
    os.environ["PATH"] = text + os.pathsep + os.environ.get("PATH", "")
    if hasattr(os, "add_dll_directory"):
        try:
            handles.append(os.add_dll_directory(text))
        except Exception:
            pass


def configure_runtime_dll_directories(vendor_dirs, onnxruntime_accel_dirs, handles):
    for vendor_dir in vendor_dirs:
        for dll_dir in (
            vendor_dir,
            vendor_dir / "numpy.libs",
            vendor_dir / "ctranslate2",
            vendor_dir / "nvidia" / "cublas" / "bin",
            vendor_dir / "nvidia" / "cuda_nvrtc" / "bin",
            vendor_dir / "nvidia" / "cudnn" / "bin",
        ):
            add_runtime_dll_directory(dll_dir, handles)
    for accel_dir in onnxruntime_accel_dirs:
        for dll_dir in (
            accel_dir,
            accel_dir / "onnxruntime" / "capi",
        ):
            add_runtime_dll_directory(dll_dir, handles)


def configure_litellm_environment():
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    os.environ.setdefault("LITELLM_MODE", "PRODUCTION")


def get_tkinterdnd_module():
    global DND_FILES, TkinterDnD, TKINTERDND_IMPORT_ATTEMPTED, TKINTERDND_IMPORT_ERROR
    if not TKINTERDND_IMPORT_ATTEMPTED:
        TKINTERDND_IMPORT_ATTEMPTED = True
        try:
            from tkinterdnd2 import DND_FILES as loaded_dnd_files, TkinterDnD as loaded_tkinter_dnd

            DND_FILES = loaded_dnd_files
            TkinterDnD = loaded_tkinter_dnd
            TKINTERDND_IMPORT_ERROR = ""
        except Exception as error:
            DND_FILES = None
            TkinterDnD = None
            TKINTERDND_IMPORT_ERROR = str(error)
    return DND_FILES, TkinterDnD


def get_optional_module(module_name, state_prefix, attempted_name=None, error_name=None):
    module_value = globals().get(state_prefix)
    attempted_name = attempted_name or f"{state_prefix.upper()}_IMPORT_ATTEMPTED"
    error_name = error_name or f"{state_prefix.upper()}_IMPORT_ERROR"
    if not globals().get(attempted_name):
        globals()[attempted_name] = True
        try:
            module_value = importlib.import_module(module_name)
            globals()[state_prefix] = module_value
            globals()[error_name] = ""
        except Exception as error:
            module_value = None
            globals()[state_prefix] = None
            globals()[error_name] = str(error)
    return module_value


def get_litellm_module():
    return get_optional_module("litellm", "litellm")


def get_ytdlp_module():
    return get_optional_module("yt_dlp", "yt_dlp", "YTDLP_IMPORT_ATTEMPTED", "YTDLP_IMPORT_ERROR")


def get_tos_module():
    return get_optional_module("tos", "tos")


def get_rapidfuzz_fuzz():
    try:
        from rapidfuzz import fuzz

        return fuzz
    except Exception:
        return None
