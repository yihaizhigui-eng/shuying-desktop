# -*- coding: utf-8 -*-
"""Video copywriting increment supplement worker, retries, and finish handlers."""

from __future__ import annotations

from shuying_app.features.video_copywriting.increment_worker_adjust import (
    VideoCopywritingIncrementWorkerAdjustMixin,
    configure_video_copywriting_increment_worker_adjust_dependencies,
)
from shuying_app.features.video_copywriting.increment_worker_background import (
    VideoCopywritingIncrementWorkerBackgroundMixin,
    configure_video_copywriting_increment_worker_background_dependencies,
)
from shuying_app.features.video_copywriting.increment_worker_finish import (
    VideoCopywritingIncrementWorkerFinishMixin,
    configure_video_copywriting_increment_worker_finish_dependencies,
)
from shuying_app.features.video_copywriting.increment_worker_flow import (
    VideoCopywritingIncrementWorkerFlowMixin,
    configure_video_copywriting_increment_worker_flow_dependencies,
)

_deps = {}
AITransientError = RuntimeError
VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES = 1
VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT = 2.0
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS = 1800
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES = 68
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS = 5200
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS = 14000
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS = 2200


def configure_video_copywriting_increment_worker_dependencies(**deps):
    global AITransientError, VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES, VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS
    _deps.update(deps)
    AITransientError = deps.get("AITransientError", AITransientError)
    VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES = deps.get("VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES", VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES)
    VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT = deps.get("VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT", VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS)
    configure_video_copywriting_increment_worker_adjust_dependencies(**deps)
    configure_video_copywriting_increment_worker_background_dependencies(**deps)
    configure_video_copywriting_increment_worker_finish_dependencies(**deps)
    configure_video_copywriting_increment_worker_flow_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting increment supplement dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def is_model_placeholder(*args, **kwargs):
    return _dep("is_model_placeholder")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoCopywritingIncrementWorkerMixin(
    VideoCopywritingIncrementWorkerFlowMixin,
    VideoCopywritingIncrementWorkerBackgroundMixin,
    VideoCopywritingIncrementWorkerAdjustMixin,
    VideoCopywritingIncrementWorkerFinishMixin,
):
    pass
