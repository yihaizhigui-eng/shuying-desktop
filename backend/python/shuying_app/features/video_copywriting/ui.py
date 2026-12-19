# -*- coding: utf-8 -*-
"""Video copywriting page, preview, progress, and chat UI state."""

from __future__ import annotations

from shuying_app.features.video_copywriting.ui_page import (
    VideoCopywritingUIPageMixin,
    configure_video_copywriting_ui_page_dependencies,
)
from shuying_app.features.video_copywriting.ui_video_state import (
    VideoCopywritingUIVideoStateMixin,
    configure_video_copywriting_ui_video_state_dependencies,
)
from shuying_app.features.video_copywriting.ui_progress import (
    VideoCopywritingUIProgressMixin,
    configure_video_copywriting_ui_progress_dependencies,
)
from shuying_app.features.video_copywriting.ui_preview import (
    VideoCopywritingUIPreviewMixin,
    configure_video_copywriting_ui_preview_dependencies,
)
from shuying_app.features.video_copywriting.ui_player import (
    VideoCopywritingUIPlayerMixin,
    configure_video_copywriting_ui_player_dependencies,
)
from shuying_app.features.video_copywriting.ui_chat_state import (
    VideoCopywritingUIChatStateMixin,
    configure_video_copywriting_ui_chat_state_dependencies,
)

_deps = {}
VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = 20
VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER = ""
VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS = ()
VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = ""


def configure_video_copywriting_ui_dependencies(**deps):
    global VIDEO_COPYWRITING_CHAT_MEMORY_TURNS, VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER, VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS, VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER
    _deps.update(deps)
    VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = deps.get("VIDEO_COPYWRITING_CHAT_MEMORY_TURNS", VIDEO_COPYWRITING_CHAT_MEMORY_TURNS)
    VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER = deps.get("VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER", VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER)
    VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS = deps.get("VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS", VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS)
    VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = deps.get("VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER", VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER)
    configure_video_copywriting_ui_page_dependencies(**deps)
    configure_video_copywriting_ui_video_state_dependencies(**deps)
    configure_video_copywriting_ui_progress_dependencies(**deps)
    configure_video_copywriting_ui_preview_dependencies(**deps)
    configure_video_copywriting_ui_player_dependencies(**deps)
    configure_video_copywriting_ui_chat_state_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting UI dependency not configured: {name}")
    return value


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_icon(*args, **kwargs):
    return _dep("get_icon")(*args, **kwargs)


def iter_ffmpeg_video_input_commands(*args, **kwargs):
    return _dep("iter_ffmpeg_video_input_commands")(*args, **kwargs)


class VideoCopywritingUIMixin(
    VideoCopywritingUIChatStateMixin,
    VideoCopywritingUIPlayerMixin,
    VideoCopywritingUIPreviewMixin,
    VideoCopywritingUIProgressMixin,
    VideoCopywritingUIVideoStateMixin,
    VideoCopywritingUIPageMixin,
):
    pass
