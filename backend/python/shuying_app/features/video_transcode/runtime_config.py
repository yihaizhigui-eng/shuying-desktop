# -*- coding: utf-8 -*-
"""Video transcode runtime dependency wiring."""

from __future__ import annotations

import os
import subprocess

_deps = {}
VIDEO_TRANSCODE_EXTENSIONS = (".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".mp4", ".m4v")


def configure_video_transcode_runtime_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video transcode dependency not configured: {name}")
    return value


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_ffprobe_path(*args, **kwargs):
    return _dep("get_ffprobe_path")(*args, **kwargs)


def creation_flags():
    return subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
