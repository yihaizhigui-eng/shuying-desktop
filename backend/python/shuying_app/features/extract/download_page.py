# -*- coding: utf-8 -*-
"""Video extract downloader page construction helpers."""

from __future__ import annotations

from pathlib import Path

from shuying_app.config.paths import user_desktop_dir
from shuying_app.features.extract.download_page_main import (
    ExtractDownloadMainPageMixin,
    configure_extract_download_main_page_dependencies,
)

_deps = {}
EXTENSION_STORE_URL = ""
VIDEO_EXTRACT_DOWNLOAD_DIR = user_desktop_dir()


def configure_extract_download_page_dependencies(**deps):
    global EXTENSION_STORE_URL, VIDEO_EXTRACT_DOWNLOAD_DIR
    _deps.update(deps)
    EXTENSION_STORE_URL = deps.get("EXTENSION_STORE_URL", EXTENSION_STORE_URL)
    VIDEO_EXTRACT_DOWNLOAD_DIR = deps.get("VIDEO_EXTRACT_DOWNLOAD_DIR", VIDEO_EXTRACT_DOWNLOAD_DIR)
    configure_extract_download_main_page_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"extract workflow dependency not configured: {name}")
    return value


def get_extension_dir(*args, **kwargs):
    return _dep("get_extension_dir")(*args, **kwargs)


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


class ExtractDownloadPageMixin(ExtractDownloadMainPageMixin):
    def _build_extract_page(self, parent):
        self._build_video_extract_downloader_page(parent)
