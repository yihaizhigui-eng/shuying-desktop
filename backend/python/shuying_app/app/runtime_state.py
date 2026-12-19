# -*- coding: utf-8 -*-
"""Runtime import state and bundled dependency path setup."""

from __future__ import annotations

from pathlib import Path

from shuying_app.config import runtime_env as modular_runtime_env

RUNTIME_DIR = modular_runtime_env.runtime_dir(__file__)


def iter_existing_runtime_dirs(*parts):
    yield from modular_runtime_env.iter_existing_runtime_dirs(RUNTIME_DIR, __file__, *parts)


VENDOR_DIRS = list(iter_existing_runtime_dirs("vendor"))
VENDOR_DIR = VENDOR_DIRS[0] if VENDOR_DIRS else RUNTIME_DIR / "vendor"
modular_runtime_env.prepend_sys_path(VENDOR_DIRS)

ONNXRUNTIME_ACCEL_DIRS = list(iter_existing_runtime_dirs("vendor_onnxruntime_directml"))
modular_runtime_env.prepend_sys_path(ONNXRUNTIME_ACCEL_DIRS)

VIDEO_HWACCEL_DIRS = list(iter_existing_runtime_dirs("vendor_video_hwaccel"))
modular_runtime_env.prepend_sys_path(VIDEO_HWACCEL_DIRS)

RUNTIME_DLL_DIRECTORY_HANDLES = []


def add_runtime_dll_directory(path):
    return modular_runtime_env.add_runtime_dll_directory(path, RUNTIME_DLL_DIRECTORY_HANDLES)


modular_runtime_env.configure_runtime_dll_directories(VENDOR_DIRS, ONNXRUNTIME_ACCEL_DIRS, RUNTIME_DLL_DIRECTORY_HANDLES)
modular_runtime_env.configure_litellm_environment()

DND_FILES = modular_runtime_env.DND_FILES
TkinterDnD = modular_runtime_env.TkinterDnD
TKINTERDND_IMPORT_ATTEMPTED = modular_runtime_env.TKINTERDND_IMPORT_ATTEMPTED
TKINTERDND_IMPORT_ERROR = ""
litellm = modular_runtime_env.litellm
LITELLM_IMPORT_ATTEMPTED = modular_runtime_env.LITELLM_IMPORT_ATTEMPTED
LITELLM_IMPORT_ERROR = ""
tos = modular_runtime_env.tos
TOS_IMPORT_ATTEMPTED = modular_runtime_env.TOS_IMPORT_ATTEMPTED
TOS_IMPORT_ERROR = ""
yt_dlp = modular_runtime_env.yt_dlp
YTDLP_IMPORT_ATTEMPTED = modular_runtime_env.YTDLP_IMPORT_ATTEMPTED
YTDLP_IMPORT_ERROR = ""
RAPIDFUZZ_FUZZ = modular_runtime_env.get_rapidfuzz_fuzz()


def sync_runtime_import_state():
    global DND_FILES, TkinterDnD, TKINTERDND_IMPORT_ATTEMPTED, TKINTERDND_IMPORT_ERROR
    global litellm, LITELLM_IMPORT_ATTEMPTED, LITELLM_IMPORT_ERROR
    global tos, TOS_IMPORT_ATTEMPTED, TOS_IMPORT_ERROR
    global yt_dlp, YTDLP_IMPORT_ATTEMPTED, YTDLP_IMPORT_ERROR
    DND_FILES = modular_runtime_env.DND_FILES
    TkinterDnD = modular_runtime_env.TkinterDnD
    TKINTERDND_IMPORT_ATTEMPTED = modular_runtime_env.TKINTERDND_IMPORT_ATTEMPTED
    TKINTERDND_IMPORT_ERROR = modular_runtime_env.TKINTERDND_IMPORT_ERROR
    litellm = modular_runtime_env.litellm
    LITELLM_IMPORT_ATTEMPTED = modular_runtime_env.LITELLM_IMPORT_ATTEMPTED
    LITELLM_IMPORT_ERROR = modular_runtime_env.LITELLM_IMPORT_ERROR
    tos = modular_runtime_env.tos
    TOS_IMPORT_ATTEMPTED = modular_runtime_env.TOS_IMPORT_ATTEMPTED
    TOS_IMPORT_ERROR = modular_runtime_env.TOS_IMPORT_ERROR
    yt_dlp = modular_runtime_env.yt_dlp
    YTDLP_IMPORT_ATTEMPTED = modular_runtime_env.YTDLP_IMPORT_ATTEMPTED
    YTDLP_IMPORT_ERROR = modular_runtime_env.YTDLP_IMPORT_ERROR


def get_tkinterdnd_module():
    modular_runtime_env.get_tkinterdnd_module()
    sync_runtime_import_state()
    return DND_FILES, TkinterDnD


def get_litellm_module():
    modular_runtime_env.get_litellm_module()
    sync_runtime_import_state()
    return litellm


def get_ytdlp_module():
    modular_runtime_env.get_ytdlp_module()
    sync_runtime_import_state()
    return yt_dlp


def get_tos_module():
    modular_runtime_env.get_tos_module()
    sync_runtime_import_state()
    return tos
