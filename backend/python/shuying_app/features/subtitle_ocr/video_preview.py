# -*- coding: utf-8 -*-
"""Subtitle OCR video preview, VLC/ffmpeg playback, seeking, and preview frame generation."""

from __future__ import annotations

from pathlib import Path

from shuying_app.features.subtitle_ocr.video_preview_status import (
    SubtitleVideoPreviewStatusMixin,
    configure_subtitle_video_preview_status_dependencies,
)
from shuying_app.features.subtitle_ocr.video_preview_vlc import (
    SubtitleVideoPreviewVlcMixin,
    configure_subtitle_video_preview_vlc_dependencies,
)
from shuying_app.features.subtitle_ocr.video_preview_playback import (
    SubtitleVideoPreviewPlaybackMixin,
    configure_subtitle_video_preview_playback_dependencies,
)
from shuying_app.features.subtitle_ocr.video_preview_frames import (
    SubtitleVideoPreviewFramesMixin,
    configure_subtitle_video_preview_frames_dependencies,
)
from shuying_app.features.subtitle_ocr.video_preview_seek import (
    SubtitleVideoPreviewSeekMixin,
    configure_subtitle_video_preview_seek_dependencies,
)
from shuying_app.features.subtitle_ocr.video_preview_static import (
    SubtitleVideoPreviewStaticMixin,
    configure_subtitle_video_preview_static_dependencies,
)

_deps = {}
BASE_DIR = Path.cwd()


def configure_subtitle_video_preview_dependencies(**deps):
    global BASE_DIR
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    configure_subtitle_video_preview_status_dependencies(**deps)
    configure_subtitle_video_preview_vlc_dependencies(**deps)
    configure_subtitle_video_preview_playback_dependencies(**deps)
    configure_subtitle_video_preview_frames_dependencies(**deps)
    configure_subtitle_video_preview_seek_dependencies(**deps)
    configure_subtitle_video_preview_static_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle OCR video preview dependency not configured: {name}")
    return value


def build_ffmpeg_video_input_command(*args, **kwargs):
    return _dep("build_ffmpeg_video_input_command")(*args, **kwargs)


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_ffmpeg_worker_threads(*args, **kwargs):
    return _dep("get_ffmpeg_worker_threads")(*args, **kwargs)


def get_ffprobe_path(*args, **kwargs):
    return _dep("get_ffprobe_path")(*args, **kwargs)


def get_subocr_dir(*args, **kwargs):
    return _dep("get_subocr_dir")(*args, **kwargs)


def get_subocr_runner_path(*args, **kwargs):
    return _dep("get_subocr_runner_path")(*args, **kwargs)


def get_vlc_import_error():
    getter = _deps.get("get_vlc_import_error")
    if getter is None:
        return ""
    return getter()


def iter_ffmpeg_video_input_commands(*args, **kwargs):
    return _dep("iter_ffmpeg_video_input_commands")(*args, **kwargs)


def load_vlc_module(*args, **kwargs):
    return _dep("load_vlc_module")(*args, **kwargs)


class SubtitleVideoPreviewMixin(
    SubtitleVideoPreviewStaticMixin,
    SubtitleVideoPreviewSeekMixin,
    SubtitleVideoPreviewFramesMixin,
    SubtitleVideoPreviewPlaybackMixin,
    SubtitleVideoPreviewVlcMixin,
    SubtitleVideoPreviewStatusMixin,
):
    pass
