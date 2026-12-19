# -*- coding: utf-8 -*-
"""Application scheduled runtime cleanup orchestration."""

from __future__ import annotations

import threading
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


def configure_lifecycle_scheduler_dependencies(**deps):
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

class AppLifecycleSchedulerMixin:
    def schedule_temp_cleanup(self, initial=False):
        if getattr(self, "app_closing", False):
            return
        if getattr(self, "temp_cleanup_job", None):
            try:
                self.after_cancel(self.temp_cleanup_job)
            except tk.TclError:
                pass
            self.temp_cleanup_job = None
        delay = 1500 if initial else TEMP_CLEANUP_INTERVAL_MS
        self.temp_cleanup_job = self.after(delay, self.run_scheduled_temp_cleanup)

    def run_scheduled_temp_cleanup(self):
        self.temp_cleanup_job = None
        if getattr(self, "app_closing", False):
            return
        if getattr(self, "temp_cleanup_running", False):
            self.schedule_temp_cleanup(initial=False)
            return
        self.temp_cleanup_running = True

        def worker():
            report = {}
            try:
                report = self.cleanup_all_runtime_caches()
            except Exception:
                report = {}
            finally:
                try:
                    self.after(0, lambda: self.finish_scheduled_temp_cleanup(report))
                except (RuntimeError, tk.TclError):
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def finish_scheduled_temp_cleanup(self, report=None, deleted_bytes=None):
        self.temp_cleanup_running = False
        if getattr(self, "app_closing", False):
            return
        if not isinstance(report, dict):
            report = {
                "deleted_count": int(report or 0),
                "deleted_bytes": int(deleted_bytes or 0),
            }
        deleted_count = int(report.get("deleted_count", 0) or 0)
        scrubbed_count = int(report.get("scrubbed_count", 0) or 0)
        memory_count = int(report.get("memory_count", 0) or 0)
        if deleted_count:
            size_mb = int(report.get("deleted_bytes", 0) or 0) / (1024 * 1024)
            self.append_backend_log(f"定时清理运行缓存：删除 {deleted_count} 项，释放约 {size_mb:.1f} MB")
        if scrubbed_count:
            self.append_backend_log(f"定时清理安全令牌缓存：清理 {scrubbed_count} 项临时令牌或签名 URL")
            try:
                self.license_status = load_license_status()
                self.update_license_status_ui()
            except Exception:
                pass
        if memory_count:
            self.append_backend_log(f"定时释放内存缓存：{memory_count} 组")
        self.schedule_temp_cleanup(initial=False)

    def cleanup_all_runtime_caches(self, retention_seconds=None, include_memory=True):
        cleanup_steps = (
            ("system_temp", lambda retention: (*self.cleanup_old_temp_artifacts(retention), 0, 0)),
            ("runtime_cache_files", lambda retention: (*self.cleanup_old_runtime_cache_artifacts(retention), 0, 0)),
            ("python_bytecode", lambda retention: (*self.cleanup_python_bytecode_caches(retention), 0, 0)),
            ("ocr_artifacts", lambda retention: (*self.cleanup_old_ocr_artifacts(retention), 0, 0)),
            ("video_result_scratch", lambda retention: (*self.cleanup_video_copywriting_result_scratch(retention), 0, 0)),
            ("video_edit_budget", lambda retention: (*self.cleanup_video_copywriting_edit_budget_cache(), 0, 0)),
            ("bucket_signed_urls", lambda retention: (0, 0, self.cleanup_video_copywriting_bucket_token_cache(retention), 0)),
            ("api_tokens", lambda retention: (0, 0, self.cleanup_sensitive_token_caches(retention), 0)),
        )
        return modular_runtime_cleanup.run_cleanup_report(
            retention_value=retention_seconds,
            default_retention_seconds=RUNTIME_CACHE_CLEANUP_RETENTION_SECONDS,
            report_path=RUNTIME_CACHE_REPORT_PATH,
            cleanup_steps=cleanup_steps,
            include_memory=include_memory,
            memory_cleanup=self.cleanup_runtime_memory_caches,
        )

    def write_runtime_cleanup_report(self, report):
        return modular_runtime_cleanup.write_runtime_cleanup_report(report, RUNTIME_CACHE_REPORT_PATH)

    def cleanup_runtime_memory_caches(self):
        return modular_runtime_cleanup.cleanup_runtime_memory_caches(self, FFMPEG_HWACCEL_CACHE)
