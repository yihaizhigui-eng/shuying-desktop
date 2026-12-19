# -*- coding: utf-8 -*-
"""Video copywriting AI batch execution for the videoBucket recognition path."""

from __future__ import annotations

from pathlib import Path

from shuying_app.features.video_copywriting.batch_debug import (
    VideoCopywritingBatchDebugMixin,
    configure_video_copywriting_batch_debug_dependencies,
)
from shuying_app.features.video_copywriting.batch_primary import (
    VideoCopywritingBatchPrimaryMixin,
    configure_video_copywriting_batch_primary_dependencies,
)

_deps = {}
AITransientError = RuntimeError
BASE_DIR = Path(".")
VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT = 2
VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT = 3
VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT = 8
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_WORKERS = 2


def configure_video_copywriting_batch_recognition_dependencies(**deps):
    global AITransientError, BASE_DIR, VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_WORKERS
    _deps.update(deps)
    AITransientError = deps.get("AITransientError", AITransientError)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT", VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_WORKERS = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_WORKERS", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_WORKERS)
    configure_video_copywriting_batch_debug_dependencies(**deps)
    configure_video_copywriting_batch_primary_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting batch recognition dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def get_ai_retry_cooldown_seconds(*args, **kwargs):
    return _dep("get_ai_retry_cooldown_seconds")(*args, **kwargs)


def get_video_copywriting_ai_fallback_workers(*args, **kwargs):
    return _dep("get_video_copywriting_ai_fallback_workers")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoCopywritingBatchRecognitionMixin(
    VideoCopywritingBatchPrimaryMixin,
    VideoCopywritingBatchDebugMixin,
):
    pass
