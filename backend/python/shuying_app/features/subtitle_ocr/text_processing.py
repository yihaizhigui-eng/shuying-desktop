# -*- coding: utf-8 -*-
"""Subtitle OCR text cleaning, import, and export helpers."""

from __future__ import annotations

from pathlib import Path

from shuying_app.features.subtitle_ocr.text_processing_bridge import (
    SubtitleTextProcessingBridgeMixin,
    configure_subtitle_text_processing_bridge_dependencies,
)
from shuying_app.features.subtitle_ocr.text_processing_cleaning import (
    SubtitleTextProcessingCleaningMixin,
    configure_subtitle_text_processing_cleaning_dependencies,
)
from shuying_app.features.subtitle_ocr.text_processing_export import (
    SubtitleTextProcessingExportMixin,
    configure_subtitle_text_processing_export_dependencies,
)
from shuying_app.features.subtitle_ocr.text_processing_import import (
    SubtitleTextProcessingImportMixin,
    configure_subtitle_text_processing_import_dependencies,
)

BASE_DIR = Path(".")


def configure_subtitle_text_processing_dependencies(**deps):
    global BASE_DIR
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    configure_subtitle_text_processing_bridge_dependencies(**deps)
    configure_subtitle_text_processing_cleaning_dependencies(**deps)
    configure_subtitle_text_processing_export_dependencies(**deps)
    configure_subtitle_text_processing_import_dependencies(**deps)


class SubtitleTextProcessingMixin(
    SubtitleTextProcessingBridgeMixin,
    SubtitleTextProcessingImportMixin,
    SubtitleTextProcessingCleaningMixin,
    SubtitleTextProcessingExportMixin,
):
    pass
