# -*- coding: utf-8 -*-
"""Packaged resource and optional runtime locators."""

from __future__ import annotations

import importlib
import os
from pathlib import Path


def first_existing_path(candidates):
    for path in candidates:
        if path and Path(path).exists():
            return Path(path).resolve()
    return None


def get_extra_resources_dir(runtime_dirs, base_dir):
    candidates = list(runtime_dirs or []) + [
        Path(base_dir) / "r" / "resources" / "extra_resources",
        Path(base_dir) / "runtime_local" / "resources" / "extra_resources",
        Path(base_dir) / "extra_resources",
        Path(base_dir) / "resources" / "extra_resources",
        Path(base_dir).parent / "resources" / "extra_resources",
    ]
    return first_existing_path(candidates)


def get_vlc_runtime_dir(vendor_dirs, base_dir, extra_resources, os_name):
    candidates = [Path(vendor_dir) / "vlc" for vendor_dir in vendor_dirs]
    candidates.extend(
        [
            Path(base_dir) / "runtime_local" / "deps" / "vendor" / "vlc",
            Path(base_dir) / "r" / "deps" / "vendor" / "vlc",
            Path(base_dir) / "r" / "resources" / "extra_resources" / "vlc",
            Path(base_dir) / "runtime_local" / "resources" / "extra_resources" / "vlc",
            Path(base_dir) / "vlc",
            Path(base_dir) / "resources" / "vlc",
        ]
    )
    if extra_resources:
        candidates.append(Path(extra_resources) / "vlc")
    for path in candidates:
        if not path:
            continue
        lib_path = path / ("libvlc.dll" if os_name == "nt" else "libvlc.so")
        if lib_path.exists() and (path / "plugins").exists():
            return path.resolve()
    return None


def prepare_vlc_runtime(runtime_dir, dll_directories, os_name):
    if not runtime_dir:
        return None
    runtime_dir = Path(runtime_dir)
    plugin_dir = runtime_dir / "plugins"
    os.environ["VLC_PLUGIN_PATH"] = str(plugin_dir)
    path_text = os.environ.get("PATH", "")
    runtime_text = str(runtime_dir)
    if runtime_text.lower() not in [part.lower() for part in path_text.split(os.pathsep) if part]:
        os.environ["PATH"] = runtime_text + os.pathsep + path_text
    if os_name == "nt" and hasattr(os, "add_dll_directory"):
        key = str(runtime_dir).lower()
        if key not in dll_directories:
            dll_directories[key] = os.add_dll_directory(str(runtime_dir))
    return runtime_dir


def load_vlc_module(runtime_dir, dll_directories, os_name):
    runtime_dir = prepare_vlc_runtime(runtime_dir, dll_directories, os_name)
    if not runtime_dir:
        return None, "VLC runtime not found"
    try:
        module = importlib.import_module("vlc")
    except Exception as error:
        return None, str(error)
    return module, ""


def get_extension_dir(runtime_dirs, base_dir, module_file, cwd):
    candidates = list(runtime_dirs or []) + [
        Path(base_dir) / "r" / "resources" / "browser_extension",
        Path(base_dir) / "runtime_local" / "resources" / "browser_extension",
        Path(base_dir) / "browser_extension",
        Path(module_file).resolve().parent / "browser_extension",
        Path(cwd) / "browser_extension",
    ]
    found = first_existing_path(candidates)
    if found:
        return found
    return (Path(base_dir) / "browser_extension").resolve()
