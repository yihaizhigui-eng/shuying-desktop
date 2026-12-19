# -*- coding: utf-8 -*-
"""Video copywriting style picker, chat transcript, and bucket proxy dialogs."""

from __future__ import annotations

from pathlib import Path

from shuying_app.features.video_copywriting.style_ui_chat import (
    VideoCopywritingStyleUIChatMixin,
    configure_style_ui_chat_dependencies,
)
from shuying_app.features.video_copywriting.style_ui_picker import (
    VideoCopywritingStyleUIPickerMixin,
    configure_style_ui_picker_dependencies,
)
from shuying_app.features.video_copywriting.style_ui_bucket_settings import (
    VideoCopywritingStyleUIBucketSettingsMixin,
    configure_style_ui_bucket_settings_dependencies,
)

_deps = {}
BUCKET_PROXY_REGION_OPTIONS = ()
JIYING_COMMENTARY_STYLES = ()
JIYING_DEFAULT_STYLE_ID = ""
JIYING_STYLE_ASSET_ROOT = Path(".")
JIYING_STYLE_IMAGE_DIR = Path(".")
VOLCENGINE_STORAGE_CONSOLE_URL = ""


def configure_video_copywriting_style_ui_dependencies(**deps):
    global BUCKET_PROXY_REGION_OPTIONS, JIYING_COMMENTARY_STYLES, JIYING_DEFAULT_STYLE_ID, JIYING_STYLE_ASSET_ROOT, JIYING_STYLE_IMAGE_DIR, VOLCENGINE_STORAGE_CONSOLE_URL
    _deps.update(deps)
    BUCKET_PROXY_REGION_OPTIONS = deps.get("BUCKET_PROXY_REGION_OPTIONS", BUCKET_PROXY_REGION_OPTIONS)
    JIYING_COMMENTARY_STYLES = deps.get("JIYING_COMMENTARY_STYLES", JIYING_COMMENTARY_STYLES)
    JIYING_DEFAULT_STYLE_ID = deps.get("JIYING_DEFAULT_STYLE_ID", JIYING_DEFAULT_STYLE_ID)
    JIYING_STYLE_ASSET_ROOT = deps.get("JIYING_STYLE_ASSET_ROOT", JIYING_STYLE_ASSET_ROOT)
    JIYING_STYLE_IMAGE_DIR = deps.get("JIYING_STYLE_IMAGE_DIR", JIYING_STYLE_IMAGE_DIR)
    VOLCENGINE_STORAGE_CONSOLE_URL = deps.get("VOLCENGINE_STORAGE_CONSOLE_URL", VOLCENGINE_STORAGE_CONSOLE_URL)
    configure_style_ui_chat_dependencies(**deps)
    configure_style_ui_picker_dependencies(**deps)
    configure_style_ui_bucket_settings_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting style UI dependency not configured: {name}")
    return value



def load_bucket_proxy_settings(*args, **kwargs):
    return _dep("load_bucket_proxy_settings")(*args, **kwargs)


def normalize_bucket_proxy_settings(*args, **kwargs):
    return _dep("normalize_bucket_proxy_settings")(*args, **kwargs)


def save_bucket_proxy_settings(*args, **kwargs):
    return _dep("save_bucket_proxy_settings")(*args, **kwargs)


class VideoCopywritingStyleUIMixin(
    VideoCopywritingStyleUIBucketSettingsMixin,
    VideoCopywritingStyleUIPickerMixin,
    VideoCopywritingStyleUIChatMixin,
):
    pass
