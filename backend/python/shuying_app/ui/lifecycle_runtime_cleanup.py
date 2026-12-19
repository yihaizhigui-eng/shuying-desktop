# -*- coding: utf-8 -*-
"""Application temp and runtime cache cleanup helpers."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from shuying_app.config import paths as modular_paths
from shuying_app.services import runtime_cleanup as modular_runtime_cleanup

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


def configure_lifecycle_runtime_cleanup_dependencies(**deps):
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

class AppLifecycleRuntimeCleanupMixin:
    def get_active_temp_task_names(self):
        return modular_runtime_cleanup.active_temp_task_names(self)

    def cleanup_temp_artifacts_for_task(self, task_id):
        return modular_runtime_cleanup.cleanup_temp_artifacts_for_task(task_id, state=self)

    def schedule_video_copywriting_task_temp_cleanup(self, task_id, delay_ms=TEMP_TASK_FINISH_CLEANUP_DELAY_MS):
        try:
            task_id = int(task_id or 0)
        except (TypeError, ValueError):
            return
        if task_id <= 0:
            return

        def cleanup_finished_task():
            deleted_count, deleted_bytes = self.cleanup_temp_artifacts_for_task(task_id)
            if deleted_count:
                self.append_backend_log(
                    f"已定时清理全感知临时清单 task_{task_id}：{deleted_count} 个目录，释放约 {deleted_bytes / (1024 * 1024):.1f} MB"
                )

        try:
            self.after(max(int(delay_ms or 0), 1000), cleanup_finished_task)
        except tk.TclError:
            pass

    def is_safe_temp_cleanup_target(self, path, temp_root=None):
        return modular_runtime_cleanup.is_safe_temp_cleanup_target(path, temp_root=temp_root)

    def get_path_tree_size(self, path):
        return modular_runtime_cleanup.get_path_tree_size(path)

    def remove_temp_cleanup_target(self, path):
        return modular_runtime_cleanup.remove_temp_cleanup_target(path)

    def cleanup_old_temp_artifacts(self, retention_seconds=None):
        return modular_runtime_cleanup.cleanup_old_temp_artifacts(
            retention_seconds,
            default_retention_seconds=TEMP_CLEANUP_RETENTION_SECONDS,
            active_task_names_value=self.get_active_temp_task_names(),
        )

    def is_safe_runtime_cache_root(self, path):
        return modular_runtime_cleanup.is_safe_runtime_cache_root(path, BASE_DIR)

    def is_safe_runtime_cleanup_target(self, path):
        return modular_runtime_cleanup.is_safe_runtime_cleanup_target(path, BASE_DIR)

    def is_runtime_cache_item_old(self, path, now, retention):
        return modular_runtime_cleanup.is_runtime_cache_item_old(path, now, retention)

    def cleanup_runtime_cache_tree(self, root, retention_seconds, recursive=True):
        return modular_runtime_cleanup.cleanup_runtime_cache_tree(
            root,
            retention_seconds,
            base_dir=BASE_DIR,
            excluded_dir_names=RUNTIME_CACHE_EXCLUDED_DIR_NAMES,
            video_copywriting_running=getattr(self, "video_copywriting_running", False),
            recursive=recursive,
        )

    def cleanup_old_runtime_cache_artifacts(self, retention_seconds=None):
        return modular_runtime_cleanup.cleanup_old_runtime_cache_artifacts(
            retention_seconds,
            base_dir=BASE_DIR,
            default_retention_seconds=RUNTIME_CACHE_CLEANUP_RETENTION_SECONDS,
            excluded_dir_names=RUNTIME_CACHE_EXCLUDED_DIR_NAMES,
            video_copywriting_running=getattr(self, "video_copywriting_running", False),
        )

    def iter_runtime_cache_base_dirs(self, create=False):
        yield from modular_runtime_cleanup.runtime_cache_base_dirs(BASE_DIR, create=create)

    def cleanup_python_bytecode_caches(self, retention_seconds=None):
        return modular_runtime_cleanup.cleanup_python_bytecode_caches(
            retention_seconds,
            base_dir=BASE_DIR,
            default_retention_seconds=RUNTIME_CACHE_CLEANUP_RETENTION_SECONDS,
        )

    def cleanup_old_ocr_artifacts(self, retention_seconds=None):
        return modular_runtime_cleanup.cleanup_old_ocr_artifacts(
            retention_seconds,
            base_dir=BASE_DIR,
            default_retention_seconds=RUNTIME_CACHE_CLEANUP_RETENTION_SECONDS,
            excluded_dir_names=RUNTIME_CACHE_EXCLUDED_DIR_NAMES,
        )

    def cleanup_video_copywriting_result_scratch(self, retention_seconds=None):
        return modular_runtime_cleanup.cleanup_video_copywriting_result_scratch(
            retention_seconds,
            base_dir=BASE_DIR,
            default_retention_seconds=RUNTIME_CACHE_CLEANUP_RETENTION_SECONDS,
            excluded_dir_names=RUNTIME_CACHE_EXCLUDED_DIR_NAMES,
        )

    def cleanup_video_copywriting_edit_budget_cache(self):
        return modular_runtime_cleanup.cleanup_video_copywriting_edit_budget_cache(
            base_dir=BASE_DIR,
        )
