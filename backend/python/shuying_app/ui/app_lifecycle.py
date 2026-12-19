# -*- coding: utf-8 -*-
"""Application lifecycle, temp cleanup, and child process management."""

from __future__ import annotations

from pathlib import Path

from shuying_app.config import paths as modular_paths
from shuying_app.ui.lifecycle_process_close import (
    AppLifecycleProcessCloseMixin,
    configure_lifecycle_process_close_dependencies,
)
from shuying_app.ui.lifecycle_runtime_cleanup import (
    AppLifecycleRuntimeCleanupMixin,
    configure_lifecycle_runtime_cleanup_dependencies,
)
from shuying_app.ui.lifecycle_scheduler import (
    AppLifecycleSchedulerMixin,
    configure_lifecycle_scheduler_dependencies,
)
from shuying_app.ui.lifecycle_sensitive_cleanup import (
    AppLifecycleSensitiveCleanupMixin,
    configure_lifecycle_sensitive_cleanup_dependencies,
)

_deps = {}
BASE_DIR = modular_paths.base_dir()
LICENSE_STATUS_PATH = modular_paths.runtime_config_file("license_status.json")
RUNTIME_CACHE_REPORT_PATH = modular_paths.runtime_state_dir() / "cache" / "runtime_cleanup_report.json"
TEMP_CLEANUP_INTERVAL_MS = 30 * 60 * 1000
TEMP_CLEANUP_RETENTION_SECONDS = 24 * 60 * 60
TEMP_TASK_FINISH_CLEANUP_DELAY_MS = 2 * 60 * 1000
RUNTIME_CACHE_CLEANUP_RETENTION_SECONDS = TEMP_CLEANUP_RETENTION_SECONDS
RUNTIME_CACHE_EXCLUDED_DIR_NAMES = ()
RUNTIME_CACHE_SECRET_KEYS = ()
RUNTIME_CACHE_SIGNED_URL_KEYS = ()
RUNTIME_CACHE_TOKEN_GRACE_SECONDS = 600
FFMPEG_HWACCEL_CACHE = {}


def configure_app_lifecycle_dependencies(**deps):
    global BASE_DIR, LICENSE_STATUS_PATH, RUNTIME_CACHE_REPORT_PATH
    global TEMP_CLEANUP_INTERVAL_MS, TEMP_CLEANUP_RETENTION_SECONDS, TEMP_TASK_FINISH_CLEANUP_DELAY_MS
    global RUNTIME_CACHE_CLEANUP_RETENTION_SECONDS, RUNTIME_CACHE_EXCLUDED_DIR_NAMES
    global RUNTIME_CACHE_SECRET_KEYS, RUNTIME_CACHE_SIGNED_URL_KEYS, RUNTIME_CACHE_TOKEN_GRACE_SECONDS
    global FFMPEG_HWACCEL_CACHE
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    LICENSE_STATUS_PATH = deps.get("LICENSE_STATUS_PATH", LICENSE_STATUS_PATH)
    RUNTIME_CACHE_REPORT_PATH = deps.get("RUNTIME_CACHE_REPORT_PATH", RUNTIME_CACHE_REPORT_PATH)
    TEMP_CLEANUP_INTERVAL_MS = deps.get("TEMP_CLEANUP_INTERVAL_MS", TEMP_CLEANUP_INTERVAL_MS)
    TEMP_CLEANUP_RETENTION_SECONDS = deps.get("TEMP_CLEANUP_RETENTION_SECONDS", TEMP_CLEANUP_RETENTION_SECONDS)
    TEMP_TASK_FINISH_CLEANUP_DELAY_MS = deps.get("TEMP_TASK_FINISH_CLEANUP_DELAY_MS", TEMP_TASK_FINISH_CLEANUP_DELAY_MS)
    RUNTIME_CACHE_CLEANUP_RETENTION_SECONDS = deps.get("RUNTIME_CACHE_CLEANUP_RETENTION_SECONDS", RUNTIME_CACHE_CLEANUP_RETENTION_SECONDS)
    RUNTIME_CACHE_EXCLUDED_DIR_NAMES = deps.get("RUNTIME_CACHE_EXCLUDED_DIR_NAMES", RUNTIME_CACHE_EXCLUDED_DIR_NAMES)
    RUNTIME_CACHE_SECRET_KEYS = deps.get("RUNTIME_CACHE_SECRET_KEYS", RUNTIME_CACHE_SECRET_KEYS)
    RUNTIME_CACHE_SIGNED_URL_KEYS = deps.get("RUNTIME_CACHE_SIGNED_URL_KEYS", RUNTIME_CACHE_SIGNED_URL_KEYS)
    RUNTIME_CACHE_TOKEN_GRACE_SECONDS = deps.get("RUNTIME_CACHE_TOKEN_GRACE_SECONDS", RUNTIME_CACHE_TOKEN_GRACE_SECONDS)
    FFMPEG_HWACCEL_CACHE = deps.get("FFMPEG_HWACCEL_CACHE", FFMPEG_HWACCEL_CACHE)
    configure_lifecycle_process_close_dependencies(**deps)
    configure_lifecycle_runtime_cleanup_dependencies(**deps)
    configure_lifecycle_scheduler_dependencies(**deps)
    configure_lifecycle_sensitive_cleanup_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"app lifecycle dependency not configured: {name}")
    return value


def is_membership_valid_status(*args, **kwargs):
    return _dep("is_membership_valid_status")(*args, **kwargs)


def load_license_status(*args, **kwargs):
    return _dep("load_license_status")(*args, **kwargs)


def normalize_license_status(*args, **kwargs):
    return _dep("normalize_license_status")(*args, **kwargs)


def save_license_status(*args, **kwargs):
    return _dep("save_license_status")(*args, **kwargs)


class AppLifecycleMixin(
    AppLifecycleSchedulerMixin,
    AppLifecycleRuntimeCleanupMixin,
    AppLifecycleSensitiveCleanupMixin,
    AppLifecycleProcessCloseMixin,
):
    pass
