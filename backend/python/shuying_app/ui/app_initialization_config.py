# -*- coding: utf-8 -*-
"""Dependency wiring for app state initialization."""

from __future__ import annotations

from shuying_app.config.paths import user_desktop_dir


_deps = {}
DATA_FEEDBACK_DEFAULT_ACCOUNT = ""
DEFAULT_DIALOGUE_MODEL = ""
JIYING_DEFAULT_STYLE_ID = ""
VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER = ""
VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = ""
VIDEO_EXTRACT_DOWNLOAD_DIR = user_desktop_dir()


def configure_app_initialization_dependencies(**deps):
    global DATA_FEEDBACK_DEFAULT_ACCOUNT, DEFAULT_DIALOGUE_MODEL, JIYING_DEFAULT_STYLE_ID
    global VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER, VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER
    global VIDEO_EXTRACT_DOWNLOAD_DIR
    _deps.update(deps)
    DATA_FEEDBACK_DEFAULT_ACCOUNT = deps.get("DATA_FEEDBACK_DEFAULT_ACCOUNT", DATA_FEEDBACK_DEFAULT_ACCOUNT)
    DEFAULT_DIALOGUE_MODEL = deps.get("DEFAULT_DIALOGUE_MODEL", DEFAULT_DIALOGUE_MODEL)
    JIYING_DEFAULT_STYLE_ID = deps.get("JIYING_DEFAULT_STYLE_ID", JIYING_DEFAULT_STYLE_ID)
    VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER = deps.get("VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER", VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER)
    VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = deps.get("VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER", VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER)
    VIDEO_EXTRACT_DOWNLOAD_DIR = deps.get("VIDEO_EXTRACT_DOWNLOAD_DIR", VIDEO_EXTRACT_DOWNLOAD_DIR)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"app initialization dependency not configured: {name}")
    return value


def AggregateAIAPI(*args, **kwargs):
    return _dep("AggregateAIAPI")(*args, **kwargs)


def load_bucket_proxy_settings(*args, **kwargs):
    return _dep("load_bucket_proxy_settings")(*args, **kwargs)


def load_data_feedback_accounts(*args, **kwargs):
    return _dep("load_data_feedback_accounts")(*args, **kwargs)


def load_license_status(*args, **kwargs):
    return _dep("load_license_status")(*args, **kwargs)
