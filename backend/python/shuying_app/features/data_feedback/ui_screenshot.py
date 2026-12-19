# -*- coding: utf-8 -*-
"""Deprecated data feedback screenshot parsing UI helpers."""

from __future__ import annotations

_deps = {}
DATA_FEEDBACK_DEFAULT_ACCOUNT = ""
DATA_FEEDBACK_SCRIPT_PLACEHOLDER = ""



def configure_data_feedback_ui_screenshot_dependencies(**deps):
    global DATA_FEEDBACK_DEFAULT_ACCOUNT, DATA_FEEDBACK_SCRIPT_PLACEHOLDER
    _deps.update(deps)
    DATA_FEEDBACK_DEFAULT_ACCOUNT = deps.get("DATA_FEEDBACK_DEFAULT_ACCOUNT", DATA_FEEDBACK_DEFAULT_ACCOUNT)
    DATA_FEEDBACK_SCRIPT_PLACEHOLDER = deps.get("DATA_FEEDBACK_SCRIPT_PLACEHOLDER", DATA_FEEDBACK_SCRIPT_PLACEHOLDER)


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


class DataFeedbackUIScreenshotMixin:
    def choose_data_feedback_screenshot(self):
        self.data_feedback_parsing = False
        message = "截图识别功能已下线，请手动填写数据后保存。"
        if hasattr(self, "set_data_feedback_status"):
            self.set_data_feedback_status(message, getattr(self, "colors", {}).get("muted"))

    def finish_data_feedback_screenshot_parse(self, success, payload):
        self.data_feedback_parsing = False
        self.choose_data_feedback_screenshot()
