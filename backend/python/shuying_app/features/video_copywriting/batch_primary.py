# -*- coding: utf-8 -*-
"""Video copywriting primary AI batch recognition flow facade.

The active movie-recognition path is intentionally narrow:
story buckets use videoBucket evidence, retry the same batch, and leave failed
buckets for resume. Old image/base64/text/smaller-part fallback routes are not
part of the runtime path.
"""

from __future__ import annotations

from shuying_app.features.video_copywriting import batch_primary_config as _config
from shuying_app.features.video_copywriting.batch_primary_config import (
    AIManager,
    configure_video_copywriting_batch_primary_dependencies,
    get_ai_retry_cooldown_seconds,
    is_retryable_ai_error,
    redact_ai_secret,
)
from shuying_app.features.video_copywriting.batch_primary_direct import (
    VideoCopywritingBatchPrimaryDirectMixin,
    VideoCopywritingStoryBucketQualityError,
)
from shuying_app.features.video_copywriting.batch_primary_routes import (
    VideoCopywritingBatchPrimaryRoutesMixin,
)


def _dep(name):
    return _config.dep(name)


def __getattr__(name):
    if name in {
        "AITransientError",
        "BASE_DIR",
        "VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT",
        "VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT",
        "VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_WORKERS",
    }:
        return getattr(_config, name)
    raise AttributeError(name)


class VideoCopywritingBatchPrimaryMixin(
    VideoCopywritingBatchPrimaryRoutesMixin,
    VideoCopywritingBatchPrimaryDirectMixin,
):
    pass


__all__ = [
    "VideoCopywritingBatchPrimaryMixin",
    "VideoCopywritingStoryBucketQualityError",
    "configure_video_copywriting_batch_primary_dependencies",
    "_dep",
    "AIManager",
    "get_ai_retry_cooldown_seconds",
    "is_retryable_ai_error",
    "redact_ai_secret",
]
