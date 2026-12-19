# -*- coding: utf-8 -*-
"""Compatibility facade for subtitle OCR progress helpers."""

from __future__ import annotations

from shuying_app.features.subtitle_ocr.page_progress_card import SubtitlePageProgressCardMixin
from shuying_app.features.subtitle_ocr.page_progress_deps import (
    configure_subtitle_page_progress_dependencies,
    get_subocr_dir,
)
from shuying_app.features.subtitle_ocr.page_progress_mapping import SubtitlePageProgressMappingMixin
from shuying_app.features.subtitle_ocr.page_progress_state import SubtitlePageProgressStateMixin


class SubtitlePageProgressMixin(
    SubtitlePageProgressCardMixin,
    SubtitlePageProgressStateMixin,
    SubtitlePageProgressMappingMixin,
):
    pass
