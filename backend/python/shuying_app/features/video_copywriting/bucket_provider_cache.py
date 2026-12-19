# -*- coding: utf-8 -*-
"""Video copywriting provider capability cache helpers."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.parse
import uuid
from pathlib import Path

_deps = {}
BASE_DIR = Path(".")
LOCAL_SENSING_VERSION = ""
VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS = 3
VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT = 2
VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT = 3
VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT = 8
VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT = 8
VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = ""
VIDEO_COPYWRITING_PROVIDER_CAPABILITY_CACHE_VERSION = "provider-capability-v1"
VIDEO_COPYWRITING_PROVIDER_CAPABILITY_TTL_SECONDS = 7 * 24 * 60 * 60
VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = ""


def configure_bucket_provider_cache_dependencies(**deps):
    global BASE_DIR, LOCAL_SENSING_VERSION, VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS, VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT, VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION, VIDEO_COPYWRITING_PROVIDER_CAPABILITY_CACHE_VERSION, VIDEO_COPYWRITING_PROVIDER_CAPABILITY_TTL_SECONDS, VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    LOCAL_SENSING_VERSION = deps.get("LOCAL_SENSING_VERSION", LOCAL_SENSING_VERSION)
    VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS = deps.get("VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS", VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS)
    VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT", VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT)
    VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = deps.get("VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION", VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION)
    VIDEO_COPYWRITING_PROVIDER_CAPABILITY_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_PROVIDER_CAPABILITY_CACHE_VERSION", VIDEO_COPYWRITING_PROVIDER_CAPABILITY_CACHE_VERSION)
    VIDEO_COPYWRITING_PROVIDER_CAPABILITY_TTL_SECONDS = deps.get("VIDEO_COPYWRITING_PROVIDER_CAPABILITY_TTL_SECONDS", VIDEO_COPYWRITING_PROVIDER_CAPABILITY_TTL_SECONDS)
    VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = deps.get("VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE", VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting bucket routes dependency not configured: {name}")
    return value



def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


def normalize_ai_base_url(*args, **kwargs):
    return _dep("normalize_ai_base_url")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


def split_internal_model_options(*args, **kwargs):
    return _dep("split_internal_model_options")(*args, **kwargs)


class VideoCopywritingBucketProviderCacheMixin:
    def get_video_copywriting_provider_capability_cache_path(self, selected_model=None, provider=None):
        cache_dir = self.get_video_copywriting_quality_cache_dir("video_copywriting_provider_capability")
        if not cache_dir:
            return None
        cache_key = self.build_video_copywriting_provider_capability_cache_key(selected_model, provider)
        return cache_dir / f"{cache_key}.json" if cache_key else None

    def load_video_copywriting_provider_capability_payload_from_path(self, cache_path):
        if not cache_path or not Path(cache_path).exists():
            return None
        try:
            payload = json.loads(Path(cache_path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(payload, dict) or payload.get("version") != VIDEO_COPYWRITING_PROVIDER_CAPABILITY_CACHE_VERSION:
            return None
        try:
            saved_at = float(payload.get("updated_at", 0.0) or payload.get("created_at", 0.0) or 0.0)
        except (TypeError, ValueError):
            saved_at = 0.0
        if saved_at and time.time() - saved_at > VIDEO_COPYWRITING_PROVIDER_CAPABILITY_TTL_SECONDS:
            return None
        profile = payload.get("profile")
        if not isinstance(profile, dict):
            return None
        payload["profile"] = dict(profile)
        payload["_saved_at"] = saved_at
        return payload

    def find_legacy_video_copywriting_provider_capability_profile(self, selected_model=None, provider=None):
        cache_dir = self.get_video_copywriting_quality_cache_dir("video_copywriting_provider_capability")
        if not cache_dir:
            return {}
        identity, _digest = self.get_video_copywriting_active_provider_identity(selected_model, provider)
        expected_provider = str(identity.get("provider_key") or "")
        expected_base_hash = hashlib.sha1(str(identity.get("base_url") or "").encode("utf-8", errors="ignore")).hexdigest()[:16]
        expected_chat_path = str(identity.get("chat_path") or "")
        expected_api_type = str(identity.get("api_type") or "")
        expected_models = {
            str(identity.get("runtime_model") or "").strip(),
            str(identity.get("requested_model") or "").strip(),
        }
        expected_models = {model for model in expected_models if model}
        model_family = set(str(item or "").strip() for item in identity.get("model_family") or [] if str(item or "").strip())
        best_payload = None
        try:
            candidates = list(cache_dir.glob("*.json"))
        except OSError:
            candidates = []
        for candidate in candidates:
            payload = self.load_video_copywriting_provider_capability_payload_from_path(candidate)
            if not payload:
                continue
            payload_identity = payload.get("identity") or {}
            if str(payload_identity.get("provider_key") or "") != expected_provider:
                continue
            if str(payload_identity.get("base_url_hash") or "") != expected_base_hash:
                continue
            if str(payload_identity.get("chat_path") or "") != expected_chat_path:
                continue
            if str(payload_identity.get("api_type") or "") != expected_api_type:
                continue
            payload_model = str(payload_identity.get("model") or payload_identity.get("runtime_model") or "").strip()
            if expected_models and payload_model not in expected_models:
                continue
            if model_family and payload_model and payload_model not in model_family:
                continue
            if best_payload is None or float(payload.get("_saved_at", 0.0) or 0.0) > float(best_payload.get("_saved_at", 0.0) or 0.0):
                best_payload = payload
        return dict((best_payload or {}).get("profile") or {})

    def load_video_copywriting_provider_capability_profile(self, selected_model=None, provider=None):
        cache_path = self.get_video_copywriting_provider_capability_cache_path(selected_model, provider)
        cache_key = self.build_video_copywriting_provider_capability_cache_key(selected_model, provider)
        self.video_copywriting_provider_capability_cache_key = cache_key
        payload = self.load_video_copywriting_provider_capability_payload_from_path(cache_path)
        profile = dict((payload or {}).get("profile") or {})
        if not profile:
            profile = self.find_legacy_video_copywriting_provider_capability_profile(selected_model, provider)
            if profile:
                profile["migrated_from_model_profile"] = True
                self.save_video_copywriting_provider_capability_profile(selected_model, provider, profile)
        self.video_copywriting_provider_capability_profile = dict(profile)
        return dict(profile)

    def save_video_copywriting_provider_capability_profile(self, selected_model=None, provider=None, profile=None):
        if not isinstance(profile, dict):
            return None
        cache_path = self.get_video_copywriting_provider_capability_cache_path(selected_model, provider)
        if not cache_path:
            return None
        identity, cache_key = self.get_video_copywriting_active_provider_identity(selected_model, provider)
        safe_profile = dict(profile)
        safe_profile.pop("api_key", None)
        payload = {
            "version": VIDEO_COPYWRITING_PROVIDER_CAPABILITY_CACHE_VERSION,
            "provider_hash": cache_key[:32],
            "identity": {
                "provider_key": identity.get("provider_key", ""),
                "base_url_hash": hashlib.sha1(str(identity.get("base_url") or "").encode("utf-8", errors="ignore")).hexdigest()[:16],
                "chat_path": identity.get("chat_path", ""),
                "api_type": identity.get("api_type", ""),
                "model": identity.get("runtime_model", "") or identity.get("requested_model", ""),
                "requested_model": identity.get("requested_model", ""),
                "runtime_model": identity.get("runtime_model", ""),
            },
            "profile": safe_profile,
            "updated_at": time.time(),
        }
        temp_path = cache_path.with_name(f"{cache_path.name}.{uuid.uuid4().hex}.tmp")
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp_path, cache_path)
            self.video_copywriting_provider_capability_profile = dict(safe_profile)
            self.video_copywriting_provider_capability_cache_key = cache_key[:32]
            return cache_path
        except OSError:
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except OSError:
                pass
        return None
