# -*- coding: utf-8 -*-
"""Video transcode page UI compatibility facade."""

from __future__ import annotations

from . import ui_config as _ui_config
from .ui_actions import VideoTranscodeActionsMixin
from .ui_config import (
    VIDEO_TRANSCODE_OUTPUT_CHOICES,
    VIDEO_TRANSCODE_OUTPUT_CUSTOM_LABEL,
    VIDEO_TRANSCODE_OUTPUT_LABEL_TO_MODE,
    VIDEO_TRANSCODE_OUTPUT_MODE_TO_LABEL,
    VIDEO_TRANSCODE_OUTPUT_SOURCE_LABEL,
    _dep,
    configure_video_transcode_ui_dependencies,
)
from .ui_list import VideoTranscodeListMixin
from .ui_page import VideoTranscodePageMixin
from .ui_state import VideoTranscodeStateMixin
from .ui_widgets import TranscodeFileCard, TranscodeModeButton
from .ui_worker import VideoTranscodeWorkerMixin


class VideoTranscodeMixin(
    VideoTranscodePageMixin,
    VideoTranscodeActionsMixin,
    VideoTranscodeListMixin,
    VideoTranscodeWorkerMixin,
    VideoTranscodeStateMixin,
):
    pass


def __getattr__(name):
    if name in {"BASE_DIR", "_deps"}:
        return getattr(_ui_config, name)
    raise AttributeError(name)


__all__ = [
    "TranscodeFileCard",
    "TranscodeModeButton",
    "VideoTranscodeMixin",
    "VIDEO_TRANSCODE_OUTPUT_CHOICES",
    "VIDEO_TRANSCODE_OUTPUT_CUSTOM_LABEL",
    "VIDEO_TRANSCODE_OUTPUT_LABEL_TO_MODE",
    "VIDEO_TRANSCODE_OUTPUT_MODE_TO_LABEL",
    "VIDEO_TRANSCODE_OUTPUT_SOURCE_LABEL",
    "configure_video_transcode_ui_dependencies",
]
