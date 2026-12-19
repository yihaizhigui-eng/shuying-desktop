# -*- coding: utf-8 -*-
"""Shared dependencies for subtitle OCR progress UI modules."""

from __future__ import annotations

_deps = {}


def configure_subtitle_page_progress_dependencies(**deps):
    _deps.update(deps)


def dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle OCR page UI dependency not configured: {name}")
    return value


def get_subocr_dir(*args, **kwargs):
    return dep("get_subocr_dir")(*args, **kwargs)
