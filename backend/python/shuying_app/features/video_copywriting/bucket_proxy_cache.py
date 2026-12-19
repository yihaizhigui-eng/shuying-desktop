# -*- coding: utf-8 -*-
"""Video copywriting bucket proxy cache helpers."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from datetime import datetime
from pathlib import Path

from shuying_app.config import paths as modular_paths

_deps = {}
BASE_DIR = Path(".")
BUCKET_PROXY_CACHE_MIN_TTL_SECONDS = 600
BUCKET_PROXY_CACHE_VERSION = ""
BUCKET_PROXY_OBJECT_PREFIX = "video_copywriting"
BUCKET_PROXY_REGION_OPTIONS = ()
BUCKET_PROXY_RETRY_ATTEMPTS = 3
BUCKET_PROXY_RETRY_BASE_DELAY_SECONDS = 1.5
BUCKET_PROXY_URL_EXPIRES_SECONDS = 3600


def configure_bucket_proxy_cache_dependencies(**deps):
    global BASE_DIR, BUCKET_PROXY_CACHE_MIN_TTL_SECONDS, BUCKET_PROXY_CACHE_VERSION, BUCKET_PROXY_OBJECT_PREFIX, BUCKET_PROXY_REGION_OPTIONS, BUCKET_PROXY_RETRY_ATTEMPTS, BUCKET_PROXY_RETRY_BASE_DELAY_SECONDS, BUCKET_PROXY_URL_EXPIRES_SECONDS
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    BUCKET_PROXY_CACHE_MIN_TTL_SECONDS = deps.get("BUCKET_PROXY_CACHE_MIN_TTL_SECONDS", BUCKET_PROXY_CACHE_MIN_TTL_SECONDS)
    BUCKET_PROXY_CACHE_VERSION = deps.get("BUCKET_PROXY_CACHE_VERSION", BUCKET_PROXY_CACHE_VERSION)
    BUCKET_PROXY_OBJECT_PREFIX = deps.get("BUCKET_PROXY_OBJECT_PREFIX", BUCKET_PROXY_OBJECT_PREFIX)
    BUCKET_PROXY_REGION_OPTIONS = deps.get("BUCKET_PROXY_REGION_OPTIONS", BUCKET_PROXY_REGION_OPTIONS)
    BUCKET_PROXY_RETRY_ATTEMPTS = deps.get("BUCKET_PROXY_RETRY_ATTEMPTS", BUCKET_PROXY_RETRY_ATTEMPTS)
    BUCKET_PROXY_RETRY_BASE_DELAY_SECONDS = deps.get("BUCKET_PROXY_RETRY_BASE_DELAY_SECONDS", BUCKET_PROXY_RETRY_BASE_DELAY_SECONDS)
    BUCKET_PROXY_URL_EXPIRES_SECONDS = deps.get("BUCKET_PROXY_URL_EXPIRES_SECONDS", BUCKET_PROXY_URL_EXPIRES_SECONDS)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting bucket proxy dependency not configured: {name}")
    return value



def expand_bucket_proxy_text_candidates(*args, **kwargs):
    return _dep("expand_bucket_proxy_text_candidates")(*args, **kwargs)


def format_bucket_proxy_error_summary(*args, **kwargs):
    return _dep("format_bucket_proxy_error_summary")(*args, **kwargs)


def get_tos_module(*args, **kwargs):
    return _dep("get_tos_module")(*args, **kwargs)


def normalize_bucket_proxy_settings(*args, **kwargs):
    return _dep("normalize_bucket_proxy_settings")(*args, **kwargs)


def normalize_ai_base_url(*args, **kwargs):
    return _dep("normalize_ai_base_url")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


def split_internal_model_options(*args, **kwargs):
    return _dep("split_internal_model_options")(*args, **kwargs)


class VideoCopywritingBucketProxyCacheMixin:
    def iter_video_copywriting_bucket_cache_dirs(self, create=False):
        candidates = []
        configured_root = os.environ.get("SHUYING_CACHE_DIR", "").strip()
        if configured_root:
            candidates.append(Path(configured_root) / "video_copywriting_bucket")
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip() or os.environ.get("APPDATA", "").strip()
        if local_app_data:
            candidates.append(Path(local_app_data) / "ShuYingAI" / "cache" / "video_copywriting_bucket")
        candidates.append(modular_paths.runtime_state_dir() / "cache" / "video_copywriting_bucket")
        candidates.append(BASE_DIR / "cache" / "video_copywriting_bucket")
        for parent in (BASE_DIR, *list(BASE_DIR.parents)[:5]):
            candidates.append(parent / "cache" / "video_copywriting_bucket")
        candidates.append(Path(tempfile.gettempdir()) / "shuying_ai" / "video_copywriting_bucket")

        seen = set()
        for path in candidates:
            try:
                resolved = path.resolve()
            except OSError:
                resolved = path
            key = str(resolved).lower()
            if key in seen:
                continue
            seen.add(key)
            if create:
                try:
                    resolved.mkdir(parents=True, exist_ok=True)
                except OSError:
                    continue
                yield resolved
            elif resolved.exists():
                yield resolved

    def get_video_copywriting_bucket_cache_dir(self):
        for path in self.iter_video_copywriting_bucket_cache_dirs(create=True):
            return path
        return None

    def build_video_copywriting_bucket_cache_key(self, video_path, settings, prefix):
        access_key = str((settings or {}).get("access_key") or "").strip()
        access_fingerprint = hashlib.sha1(access_key.encode("utf-8", errors="ignore")).hexdigest()[:12] if access_key else ""
        payload = {
            "version": BUCKET_PROXY_CACHE_VERSION,
            "video_prefix": str(prefix or ""),
            "bucket_name": str((settings or {}).get("bucket_name") or "").strip(),
            "region_id": str((settings or {}).get("region_id") or "").strip(),
            "access_key": access_fingerprint,
        }
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def iter_video_copywriting_bucket_cache_paths(self, video_path, settings, prefix):
        cache_key = self.build_video_copywriting_bucket_cache_key(video_path, settings, prefix)
        if not cache_key:
            return
        primary_dir = self.get_video_copywriting_bucket_cache_dir()
        seen = set()
        if primary_dir:
            path = primary_dir / f"{cache_key}.json"
            seen.add(str(path).lower())
            yield path
        for cache_dir in self.iter_video_copywriting_bucket_cache_dirs(create=False):
            path = cache_dir / f"{cache_key}.json"
            key = str(path).lower()
            if key in seen:
                continue
            seen.add(key)
            yield path

    def get_video_copywriting_bucket_cache_path(self, video_path, settings, prefix):
        cache_dir = self.get_video_copywriting_bucket_cache_dir()
        if not cache_dir:
            return None
        key = self.build_video_copywriting_bucket_cache_key(video_path, settings, prefix)
        return cache_dir / f"{key}.json" if key else None

    def load_video_copywriting_bucket_cache(self, video_path, settings, prefix):
        cache_path = self.get_video_copywriting_bucket_cache_path(video_path, settings, prefix)
        for candidate_path in self.iter_video_copywriting_bucket_cache_paths(video_path, settings, prefix):
            if not candidate_path.exists():
                continue
            try:
                with open(candidate_path, "r", encoding="utf-8") as file:
                    payload = json.load(file)
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(payload, dict) or payload.get("version") != BUCKET_PROXY_CACHE_VERSION:
                continue
            if str(payload.get("video_prefix") or "") != str(prefix or ""):
                continue
            if str(payload.get("bucket_name") or "") != str((settings or {}).get("bucket_name") or "").strip():
                continue
            if str(payload.get("region_id") or "") != str((settings or {}).get("region_id") or "").strip():
                continue
            payload.setdefault("frames", {})
            payload.setdefault("manifests", {})
            payload.setdefault("videos", {})
            if cache_path and candidate_path != cache_path:
                try:
                    self.save_video_copywriting_bucket_cache(cache_path, settings, prefix, payload)
                except OSError:
                    pass
            return payload, cache_path or candidate_path
        return {}, cache_path

    def save_video_copywriting_bucket_cache(self, cache_path, settings, prefix, cache_payload):
        if not cache_path:
            return None
        payload = dict(cache_payload or {})
        payload["version"] = BUCKET_PROXY_CACHE_VERSION
        payload["video_prefix"] = str(prefix or "")
        payload["bucket_name"] = str((settings or {}).get("bucket_name") or "").strip()
        payload["region_id"] = str((settings or {}).get("region_id") or "").strip()
        access_key = str((settings or {}).get("access_key") or "").strip()
        payload["access_key_fingerprint"] = hashlib.sha1(access_key.encode("utf-8", errors="ignore")).hexdigest()[:12] if access_key else ""
        payload["saved_at"] = datetime.now().isoformat(timespec="seconds")
        payload.setdefault("frames", {})
        payload.setdefault("manifests", {})
        payload.setdefault("videos", {})
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp_path = cache_path.with_suffix(cache_path.suffix + ".tmp")
            with open(tmp_path, "w", encoding="utf-8") as file:
                json.dump(payload, file, ensure_ascii=False, indent=2)
            os.replace(tmp_path, cache_path)
            return cache_path
        except OSError:
            return None


    def get_video_copywriting_bucket_cache_entry_key(self, entry, fallback_key=""):
        if not isinstance(entry, dict):
            return ""
        key = str(entry.get("key") or "").strip()
        if key:
            return key
        url = str(entry.get("url") or "").strip()
        if url and fallback_key:
            return str(fallback_key or "").strip()
        return ""

    def try_reuse_bucket_proxy_object(self, client, bucket_name, key):
        if not self.bucket_proxy_object_exists(client, bucket_name, key):
            return ""
        return self.presign_bucket_proxy_object(client, bucket_name, key)

    def build_video_copywriting_bucket_cache_entry(self, key, url, kind, extra=None):
        entry = {
            "key": str(key or ""),
            "url": str(url or ""),
            "kind": str(kind or ""),
            "expires_at": time.time() + BUCKET_PROXY_URL_EXPIRES_SECONDS,
            "saved_at": datetime.now().isoformat(timespec="seconds"),
        }
        if isinstance(extra, dict):
            entry.update(extra)
        return entry
