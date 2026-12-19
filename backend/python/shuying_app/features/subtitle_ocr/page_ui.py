# -*- coding: utf-8 -*-
"""Subtitle OCR page UI, list rendering, progress, and anchor overlays."""

from __future__ import annotations

from shuying_app.features.subtitle_ocr.page_build import (
    SubtitlePageBuildMixin,
    configure_subtitle_page_build_dependencies,
)
from shuying_app.features.subtitle_ocr.page_anchors import (
    SubtitlePageAnchorsMixin,
    configure_subtitle_page_anchors_dependencies,
)
from shuying_app.features.subtitle_ocr.page_list import (
    SubtitlePageListMixin,
    configure_subtitle_page_list_dependencies,
)
from shuying_app.features.subtitle_ocr.page_progress import (
    SubtitlePageProgressMixin,
    configure_subtitle_page_progress_dependencies,
)

_deps = {}


def configure_subtitle_page_ui_dependencies(**deps):
    _deps.update(deps)
    configure_subtitle_page_build_dependencies(**deps)
    configure_subtitle_page_anchors_dependencies(**deps)
    configure_subtitle_page_list_dependencies(**deps)
    configure_subtitle_page_progress_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle OCR page UI dependency not configured: {name}")
    return value


def get_subocr_dir(*args, **kwargs):
    return _dep("get_subocr_dir")(*args, **kwargs)


class SubtitlePageUIMixin(
    SubtitlePageProgressMixin,
    SubtitlePageListMixin,
    SubtitlePageAnchorsMixin,
    SubtitlePageBuildMixin,
):
    pass
