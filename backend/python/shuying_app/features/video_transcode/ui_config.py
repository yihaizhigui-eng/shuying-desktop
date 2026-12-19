# -*- coding: utf-8 -*-
"""Video transcode UI configuration and dependency wiring."""

from __future__ import annotations

from pathlib import Path

from shuying_app.features.video_transcode import runtime as transcode_runtime

_deps = {}
BASE_DIR = Path(".")
VIDEO_TRANSCODE_OUTPUT_SOURCE_LABEL = "与源文件夹相同"
VIDEO_TRANSCODE_OUTPUT_CUSTOM_LABEL = "自定义目录"
VIDEO_TRANSCODE_OUTPUT_CHOICES = (VIDEO_TRANSCODE_OUTPUT_SOURCE_LABEL, VIDEO_TRANSCODE_OUTPUT_CUSTOM_LABEL)
VIDEO_TRANSCODE_OUTPUT_LABEL_TO_MODE = {
    VIDEO_TRANSCODE_OUTPUT_SOURCE_LABEL: "source",
    VIDEO_TRANSCODE_OUTPUT_CUSTOM_LABEL: "custom",
}
VIDEO_TRANSCODE_OUTPUT_MODE_TO_LABEL = {
    "source": VIDEO_TRANSCODE_OUTPUT_SOURCE_LABEL,
    "custom": VIDEO_TRANSCODE_OUTPUT_CUSTOM_LABEL,
}

def configure_video_transcode_ui_dependencies(**deps):
    global BASE_DIR
    _deps.update(deps)
    BASE_DIR = Path(deps.get("BASE_DIR", BASE_DIR))
    transcode_runtime.configure_video_transcode_runtime_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video transcode UI dependency not configured: {name}")
    return value
