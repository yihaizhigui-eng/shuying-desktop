# -*- coding: utf-8 -*-
"""Application sensitive token and signed-url cache cleanup helpers."""

from __future__ import annotations

import json
import time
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


def configure_lifecycle_sensitive_cleanup_dependencies(**deps):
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

class AppLifecycleSensitiveCleanupMixin:
    def get_jwt_expiration_time(self, token):
        return modular_runtime_cleanup.get_jwt_expiration_time(token)

    def cleanup_expired_license_access_token(self, retention_seconds=None):
        if not LICENSE_STATUS_PATH.exists():
            return 0
        try:
            with open(LICENSE_STATUS_PATH, "r", encoding="utf-8") as file:
                raw = json.load(file)
        except (OSError, json.JSONDecodeError):
            return 0
        if not isinstance(raw, dict):
            return 0
        token = str(raw.get("access_token") or raw.get("token") or "").strip()
        if not token:
            return 0
        expires_at = self.get_jwt_expiration_time(token)
        now = time.time()
        should_clear = bool(expires_at and expires_at <= now + RUNTIME_CACHE_TOKEN_GRACE_SECONDS)
        if not should_clear:
            status = normalize_license_status(raw)
            try:
                file_old = now - LICENSE_STATUS_PATH.stat().st_mtime >= max(float(retention_seconds or RUNTIME_CACHE_CLEANUP_RETENTION_SECONDS), 60.0)
            except OSError:
                file_old = False
            should_clear = bool(file_old and not is_membership_valid_status(status))
        if not should_clear:
            return 0
        raw["access_token"] = ""
        raw.pop("token", None)
        raw["logged_in"] = bool(str(raw.get("account") or raw.get("email") or "").strip())
        raw["device_error"] = "登录令牌已过期，已转为本地登录记忆，后台会在需要时静默刷新。"
        try:
            cleaned = save_license_status(raw)
            self.license_status = cleaned
            return 1
        except OSError:
            return 0

    def looks_like_signed_url(self, value):
        return modular_runtime_cleanup.looks_like_signed_url(value)

    def parse_runtime_cache_timestamp(self, value):
        return modular_runtime_cleanup.parse_runtime_cache_timestamp(value)

    def scrub_sensitive_json_payload(self, value, now=None, scrub_all_signed_urls=False, token_retention_seconds=None):
        return modular_runtime_cleanup.scrub_sensitive_json_payload(
            value,
            secret_keys=RUNTIME_CACHE_SECRET_KEYS,
            signed_url_keys=RUNTIME_CACHE_SIGNED_URL_KEYS,
            token_grace_seconds=RUNTIME_CACHE_TOKEN_GRACE_SECONDS,
            now=now,
            scrub_all_signed_urls=scrub_all_signed_urls,
            token_retention_seconds=token_retention_seconds,
        )

    def scrub_sensitive_json_file(self, path, scrub_all_signed_urls=False, token_retention_seconds=None):
        return modular_runtime_cleanup.scrub_sensitive_json_file(
            path,
            base_dir=BASE_DIR,
            secret_keys=RUNTIME_CACHE_SECRET_KEYS,
            signed_url_keys=RUNTIME_CACHE_SIGNED_URL_KEYS,
            token_grace_seconds=RUNTIME_CACHE_TOKEN_GRACE_SECONDS,
            scrub_all_signed_urls=scrub_all_signed_urls,
            token_retention_seconds=token_retention_seconds,
        )

    def cleanup_video_copywriting_bucket_token_cache(self, retention_seconds=None):
        scrubbed = 0
        retention = max(float(retention_seconds or RUNTIME_CACHE_CLEANUP_RETENTION_SECONDS), 60.0)
        try:
            cache_dirs = list(self.iter_video_copywriting_bucket_cache_dirs(create=False))
        except Exception:
            cache_dirs = []
        for cache_dir in cache_dirs:
            if not self.is_safe_runtime_cache_root(cache_dir):
                continue
            try:
                paths = list(Path(cache_dir).glob("*.json"))
            except OSError:
                paths = []
            for path in paths:
                scrubbed += self.scrub_sensitive_json_file(path, scrub_all_signed_urls=False, token_retention_seconds=retention)
        return scrubbed

    def iter_sensitive_runtime_json_files(self, retention_seconds=None):
        yield from modular_runtime_cleanup.iter_sensitive_runtime_json_files(
            retention_seconds,
            base_dir=BASE_DIR,
            default_retention_seconds=RUNTIME_CACHE_CLEANUP_RETENTION_SECONDS,
        )

    def cleanup_sensitive_token_caches(self, retention_seconds=None):
        scrubbed = self.cleanup_expired_license_access_token(retention_seconds)
        for path, scrub_all_signed_urls in self.iter_sensitive_runtime_json_files(retention_seconds):
            scrubbed += self.scrub_sensitive_json_file(path, scrub_all_signed_urls=scrub_all_signed_urls)
        return scrubbed
