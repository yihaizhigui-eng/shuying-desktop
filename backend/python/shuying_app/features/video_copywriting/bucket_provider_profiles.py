# -*- coding: utf-8 -*-
"""Video copywriting provider capability profile cache and adaptation helpers."""

from __future__ import annotations

from pathlib import Path

from shuying_app.features.video_copywriting.bucket_provider_identity import (
    VideoCopywritingBucketProviderIdentityMixin,
    configure_bucket_provider_identity_dependencies,
)
from shuying_app.features.video_copywriting.bucket_provider_cache import (
    VideoCopywritingBucketProviderCacheMixin,
    configure_bucket_provider_cache_dependencies,
)
from shuying_app.features.video_copywriting.bucket_provider_apply import (
    VideoCopywritingBucketProviderApplyMixin,
    configure_bucket_provider_apply_dependencies,
)
from shuying_app.features.video_copywriting.bucket_provider_update import (
    VideoCopywritingBucketProviderUpdateMixin,
    configure_bucket_provider_update_dependencies,
)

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


def configure_video_copywriting_bucket_provider_profiles_dependencies(**deps):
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
    configure_bucket_provider_identity_dependencies(**deps)
    configure_bucket_provider_cache_dependencies(**deps)
    configure_bucket_provider_apply_dependencies(**deps)
    configure_bucket_provider_update_dependencies(**deps)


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


class VideoCopywritingBucketProviderProfilesMixin(
    VideoCopywritingBucketProviderUpdateMixin,
    VideoCopywritingBucketProviderApplyMixin,
    VideoCopywritingBucketProviderCacheMixin,
    VideoCopywritingBucketProviderIdentityMixin,
):
    pass
