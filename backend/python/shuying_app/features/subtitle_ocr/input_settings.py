# -*- coding: utf-8 -*-
"""Subtitle OCR input, drag/drop, file loading, and settings dialog."""

from __future__ import annotations

from shuying_app.features.subtitle_ocr.input_dragdrop import (
    SubtitleInputDragDropMixin,
    configure_subtitle_input_dragdrop_dependencies,
)
from shuying_app.features.subtitle_ocr.input_files import (
    SubtitleInputFilesMixin,
    configure_subtitle_input_files_dependencies,
)
from shuying_app.features.subtitle_ocr.input_quick_actions import (
    SubtitleInputQuickActionsMixin,
    configure_subtitle_input_quick_actions_dependencies,
)
from shuying_app.features.subtitle_ocr.input_settings_dialog import (
    SubtitleInputSettingsDialogMixin,
    configure_subtitle_input_settings_dialog_dependencies,
)

_deps = {}


def configure_subtitle_input_settings_dependencies(**deps):
    _deps.update(deps)
    configure_subtitle_input_dragdrop_dependencies(**deps)
    configure_subtitle_input_files_dependencies(**deps)
    configure_subtitle_input_quick_actions_dependencies(**deps)
    configure_subtitle_input_settings_dialog_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle OCR input/settings dependency not configured: {name}")
    return value


def get_tkinterdnd_module(*args, **kwargs):
    return _dep("get_tkinterdnd_module")(*args, **kwargs)


class SubtitleInputSettingsMixin(
    SubtitleInputFilesMixin,
    SubtitleInputDragDropMixin,
    SubtitleInputSettingsDialogMixin,
    SubtitleInputQuickActionsMixin,
):
    pass
