# -*- coding: utf-8 -*-
"""Media runtime compatibility facade."""

from __future__ import annotations

from . import media_runtime_vlc as _vlc
from .media_runtime_asr import *
from .media_runtime_ffmpeg import *
from .media_runtime_paths import *
from .media_runtime_video_resources import *
from .media_runtime_vlc import *


def load_vlc_module():
    return _vlc.load_vlc_module()


def __getattr__(name):
    if name in {"VLC_MODULE_CACHE", "VLC_IMPORT_ERROR", "VLC_DLL_DIRECTORIES"}:
        return getattr(_vlc, name)
    raise AttributeError(name)


__all__ = [name for name in globals() if not name.startswith("_")]
