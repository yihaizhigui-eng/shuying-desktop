# -*- coding: utf-8 -*-
"""Video copywriting provider identity helpers."""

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


def configure_bucket_provider_identity_dependencies(**deps):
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


class VideoCopywritingBucketProviderIdentityMixin:
    def get_video_copywriting_active_provider_identity(self, selected_model=None, provider=None):
        provider_key = ""
        active_provider = provider if isinstance(provider, dict) else None
        try:
            provider_key, resolved_provider = self.ai_api.get_provider()
            if active_provider is None:
                active_provider = resolved_provider
        except Exception:
            active_provider = active_provider or self.get_active_ai_provider_settings()
        active_provider = active_provider or {}
        requested_model = str(selected_model or active_provider.get("model") or "").strip()
        runtime_model = self.resolve_video_copywriting_runtime_model(selected_model, active_provider)
        model = str(runtime_model or requested_model or active_provider.get("model") or "").strip()
        base_url = normalize_ai_base_url(str(active_provider.get("base_url") or "").strip())
        chat_path = str(active_provider.get("chat_path") or "").strip()
        api_type = str(active_provider.get("api_type") or "").strip()
        try:
            model_options = self.get_saved_ai_vision_model_options()
        except Exception:
            model_options = split_internal_model_options(active_provider.get("vision_model_options") or active_provider.get("model_options") or [])
        model_family = sorted(str(item or "").strip() for item in model_options if str(item or "").strip())[:40]
        if not model_family and model:
            model_family = [model]
        payload = {
            "provider_key": str(provider_key or ""),
            "base_url": base_url,
            "chat_path": chat_path,
            "api_type": api_type,
            "requested_model": requested_model,
            "runtime_model": model,
            "model_family": model_family,
        }
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        digest = hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest()
        return payload, digest

    def build_video_copywriting_provider_capability_cache_key(self, selected_model=None, provider=None):
        _payload, digest = self.get_video_copywriting_active_provider_identity(selected_model, provider)
        return digest[:32]
