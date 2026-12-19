# -*- coding: utf-8 -*-
"""Target discovery and video extraction/download workflow."""

from __future__ import annotations

from pathlib import Path

from shuying_app.config.paths import user_desktop_dir
from shuying_app.features.extract.target_page import (
    ExtractTargetPageMixin,
    configure_extract_target_page_dependencies,
)
from shuying_app.features.extract.download_page import (
    ExtractDownloadPageMixin,
    configure_extract_download_page_dependencies,
)
from shuying_app.features.extract.download_inputs import (
    ExtractDownloadInputsMixin,
    configure_extract_download_inputs_dependencies,
)
from shuying_app.features.extract.download_runner import (
    ExtractDownloadRunnerMixin,
    configure_extract_download_runner_dependencies,
)
from shuying_app.features.extract.extension_help import (
    ExtractExtensionHelpMixin,
    configure_extract_extension_help_dependencies,
)

_deps = {}
EXTENSION_STORE_URL = ""
VIDEO_EXTRACT_DOWNLOAD_DIR = user_desktop_dir()


def configure_extract_workflow_dependencies(**deps):
    global EXTENSION_STORE_URL, VIDEO_EXTRACT_DOWNLOAD_DIR
    _deps.update(deps)
    EXTENSION_STORE_URL = deps.get("EXTENSION_STORE_URL", EXTENSION_STORE_URL)
    VIDEO_EXTRACT_DOWNLOAD_DIR = deps.get("VIDEO_EXTRACT_DOWNLOAD_DIR", VIDEO_EXTRACT_DOWNLOAD_DIR)
    configure_extract_target_page_dependencies(**deps)
    configure_extract_download_page_dependencies(**deps)
    configure_extract_download_inputs_dependencies(**deps)
    configure_extract_download_runner_dependencies(**deps)
    configure_extract_extension_help_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"extract workflow dependency not configured: {name}")
    return value


def get_extension_dir(*args, **kwargs):
    return _dep("get_extension_dir")(*args, **kwargs)


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


class ExtractWorkflowMixin(
    ExtractExtensionHelpMixin,
    ExtractDownloadRunnerMixin,
    ExtractDownloadInputsMixin,
    ExtractDownloadPageMixin,
    ExtractTargetPageMixin,
):
    pass
