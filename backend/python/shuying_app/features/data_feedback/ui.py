# -*- coding: utf-8 -*-
"""Data feedback UI panels, forms, and history dialogs."""

from __future__ import annotations

from shuying_app.features.data_feedback.ui_accounts import (
    DataFeedbackUIAccountsMixin,
    configure_data_feedback_ui_accounts_dependencies,
)
from shuying_app.features.data_feedback.ui_page import (
    DataFeedbackUIPageMixin,
    configure_data_feedback_ui_page_dependencies,
)
from shuying_app.features.data_feedback.ui_script_form import (
    DataFeedbackUIScriptFormMixin,
    configure_data_feedback_ui_script_form_dependencies,
)
from shuying_app.features.data_feedback.ui_history import (
    DataFeedbackUIHistoryMixin,
    configure_data_feedback_ui_history_dependencies,
)
from shuying_app.features.data_feedback.ui_screenshot import (
    DataFeedbackUIScreenshotMixin,
    configure_data_feedback_ui_screenshot_dependencies,
)

_deps = {}
DATA_FEEDBACK_DEFAULT_ACCOUNT = ""
DATA_FEEDBACK_SOURCE_OPTIONS = ()
DATA_FEEDBACK_AGE_OPTIONS = ()
DATA_FEEDBACK_SCRIPT_PLACEHOLDER = ""


def configure_data_feedback_ui_dependencies(**deps):
    global DATA_FEEDBACK_DEFAULT_ACCOUNT, DATA_FEEDBACK_SOURCE_OPTIONS, DATA_FEEDBACK_AGE_OPTIONS, DATA_FEEDBACK_SCRIPT_PLACEHOLDER
    _deps.update(deps)
    DATA_FEEDBACK_DEFAULT_ACCOUNT = deps.get("DATA_FEEDBACK_DEFAULT_ACCOUNT", DATA_FEEDBACK_DEFAULT_ACCOUNT)
    DATA_FEEDBACK_SOURCE_OPTIONS = deps.get("DATA_FEEDBACK_SOURCE_OPTIONS", DATA_FEEDBACK_SOURCE_OPTIONS)
    DATA_FEEDBACK_AGE_OPTIONS = deps.get("DATA_FEEDBACK_AGE_OPTIONS", DATA_FEEDBACK_AGE_OPTIONS)
    DATA_FEEDBACK_SCRIPT_PLACEHOLDER = deps.get("DATA_FEEDBACK_SCRIPT_PLACEHOLDER", DATA_FEEDBACK_SCRIPT_PLACEHOLDER)
    configure_data_feedback_ui_accounts_dependencies(**deps)
    configure_data_feedback_ui_page_dependencies(**deps)
    configure_data_feedback_ui_script_form_dependencies(**deps)
    configure_data_feedback_ui_history_dependencies(**deps)
    configure_data_feedback_ui_screenshot_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"data feedback UI dependency not configured: {name}")
    return value


def ensure_data_feedback_dir(*args, **kwargs):
    return _dep("ensure_data_feedback_dir")(*args, **kwargs)


def get_data_feedback_account_dir(*args, **kwargs):
    return _dep("get_data_feedback_account_dir")(*args, **kwargs)


def get_data_feedback_account_slug(*args, **kwargs):
    return _dep("get_data_feedback_account_slug")(*args, **kwargs)


def load_data_feedback_accounts(*args, **kwargs):
    return _dep("load_data_feedback_accounts")(*args, **kwargs)


def normalize_data_feedback_account_name(*args, **kwargs):
    return _dep("normalize_data_feedback_account_name")(*args, **kwargs)


def save_data_feedback_accounts(*args, **kwargs):
    return _dep("save_data_feedback_accounts")(*args, **kwargs)


class DataFeedbackUIMixin(
    DataFeedbackUIScreenshotMixin,
    DataFeedbackUIHistoryMixin,
    DataFeedbackUIScriptFormMixin,
    DataFeedbackUIPageMixin,
    DataFeedbackUIAccountsMixin,
):
    pass
