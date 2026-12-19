# -*- coding: utf-8 -*-
"""Compatibility exports for the modular desktop application.

The former monolithic runtime has been split into focused modules.  This
facade preserves the legacy names consumed by the current mixin assembly while
new code imports directly from the owning module.
"""

from __future__ import annotations

from shuying_app.app import runtime_state as modular_runtime_state
from shuying_app.workers import media_runtime as modular_media_runtime

from shuying_app.app.runtime_state import *
from shuying_app.app.full_sensing_runtime import *
from shuying_app.app.app_config import *
from shuying_app.workers.runner_commands import *
from shuying_app.ui.app_assets import *
from shuying_app.features.auth.runtime import *
from shuying_app.storage.bucket_proxy_settings import *
from shuying_app.services.ai_runtime import *
from shuying_app.features.wash.config import *
from shuying_app.services.humanizer_runtime import *
from shuying_app.storage.user_stores import *
from shuying_app.workers.media_runtime import *

_RUNTIME_IMPORT_STATE_NAMES = (
    "DND_FILES",
    "TkinterDnD",
    "TKINTERDND_IMPORT_ATTEMPTED",
    "TKINTERDND_IMPORT_ERROR",
    "litellm",
    "LITELLM_IMPORT_ATTEMPTED",
    "LITELLM_IMPORT_ERROR",
    "tos",
    "TOS_IMPORT_ATTEMPTED",
    "TOS_IMPORT_ERROR",
    "yt_dlp",
    "YTDLP_IMPORT_ATTEMPTED",
    "YTDLP_IMPORT_ERROR",
)

_MEDIA_RUNTIME_STATE_NAMES = (
    "VLC_MODULE_CACHE",
    "VLC_IMPORT_ERROR",
)


def sync_runtime_import_state():
    modular_runtime_state.sync_runtime_import_state()
    for name in _RUNTIME_IMPORT_STATE_NAMES:
        globals()[name] = getattr(modular_runtime_state, name)


def get_tkinterdnd_module():
    result = modular_runtime_state.get_tkinterdnd_module()
    sync_runtime_import_state()
    return result


def get_litellm_module():
    result = modular_runtime_state.get_litellm_module()
    sync_runtime_import_state()
    return result


def get_ytdlp_module():
    result = modular_runtime_state.get_ytdlp_module()
    sync_runtime_import_state()
    return result


def get_tos_module():
    result = modular_runtime_state.get_tos_module()
    sync_runtime_import_state()
    return result


def sync_media_runtime_state():
    for name in _MEDIA_RUNTIME_STATE_NAMES:
        globals()[name] = getattr(modular_media_runtime, name)


def load_vlc_module():
    result = modular_media_runtime.load_vlc_module()
    sync_media_runtime_state()
    return result


sync_runtime_import_state()
sync_media_runtime_state()
