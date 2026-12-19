# -*- coding: utf-8 -*-
"""Shared dependencies and constants for data feedback cloud learning."""

from __future__ import annotations

import os

_deps = {}

CLOUD_LEARNING_DEFAULT_BASE_URL = ""
CLOUD_LEARNING_BASE_URL = os.environ.get("SHUYING_PUBLIC_LEARNING_BASE_URL", CLOUD_LEARNING_DEFAULT_BASE_URL).rstrip("/")
CLOUD_LEARNING_TOKEN_ENDPOINT = "/v1/learning/token"
CLOUD_LEARNING_ENDPOINT = "/v1/learning/cards/batch"
CLOUD_LEARNING_QUEUE_FILE = "cloud_learning_queue.json"
CLOUD_LEARNING_MAX_PENDING = 120
CLOUD_LEARNING_MAX_BATCH = 8
CLOUD_LEARNING_SCORE_FLOOR = 72.0
CLOUD_LEARNING_MIN_SCRIPT_CHARS = 120
CLOUD_LEARNING_TIMEOUT_SECONDS = 18


def configure_data_feedback_logic_cloud_learning_dependencies(**deps):
    _deps.update(deps)


def optional_dep(name):
    return _deps.get(name)


def dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"data feedback cloud learning dependency not configured: {name}")
    return value


def call_auth_server(*args, **kwargs):
    return dep("call_auth_server")(*args, **kwargs)


def ensure_data_feedback_dir(*args, **kwargs):
    return dep("ensure_data_feedback_dir")(*args, **kwargs)


def get_local_device_id(*args, **kwargs):
    return dep("get_local_device_id")(*args, **kwargs)


def load_license_status(*args, **kwargs):
    return dep("load_license_status")(*args, **kwargs)


def load_public_learning_config(*args, **kwargs):
    loader = optional_dep("load_public_learning_config")
    return loader(*args, **kwargs) if callable(loader) else {}


def build_cloud_learning_ai_analysis(*args, **kwargs):
    builder = optional_dep("build_cloud_learning_ai_analysis")
    return builder(*args, **kwargs) if callable(builder) else {}


def normalize_data_feedback_account_name(*args, **kwargs):
    return dep("normalize_data_feedback_account_name")(*args, **kwargs)


def normalize_license_status(*args, **kwargs):
    return dep("normalize_license_status")(*args, **kwargs)


def safe_load_json_file(*args, **kwargs):
    return dep("safe_load_json_file")(*args, **kwargs)


def safe_save_json_file(*args, **kwargs):
    return dep("safe_save_json_file")(*args, **kwargs)
