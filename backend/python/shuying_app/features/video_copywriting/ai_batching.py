# -*- coding: utf-8 -*-
"""Video copywriting AI batching, adaptive limits, and transport helpers."""

from __future__ import annotations

from shuying_app.features.video_copywriting.ai_batch_profiles import (
    VideoCopywritingAIBatchProfilesMixin,
    configure_video_copywriting_ai_batch_profiles_dependencies,
)
from shuying_app.features.video_copywriting.ai_batch_adaptive import (
    VideoCopywritingAIBatchAdaptiveMixin,
    configure_video_copywriting_ai_batch_adaptive_dependencies,
)
from shuying_app.features.video_copywriting.ai_batch_models import (
    VideoCopywritingAIBatchModelsMixin,
    configure_video_copywriting_ai_batch_models_dependencies,
)
from shuying_app.features.video_copywriting.ai_batch_evidence_summary import (
    VideoCopywritingAIBatchEvidenceSummaryMixin,
    configure_video_copywriting_ai_batch_evidence_summary_dependencies,
)
from shuying_app.features.video_copywriting.ai_batch_transport import (
    VideoCopywritingAIBatchTransportMixin,
    configure_video_copywriting_ai_batch_transport_dependencies,
)

_deps = {}
VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_MAX_WORKERS = 3
VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS = 2
VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT = 2
VIDEO_COPYWRITING_AI_REQUEST_CLIP_FRAME_LIMIT = 24
VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT = 3
VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT = 8
VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT = 8
VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_FRAME_LIMIT = 36
VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT = 72


def configure_video_copywriting_ai_batching_dependencies(**deps):
    global VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_MAX_WORKERS, VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS, VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_CLIP_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_FRAME_LIMIT, VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT
    _deps.update(deps)
    VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_MAX_WORKERS = deps.get("VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_MAX_WORKERS", VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_MAX_WORKERS)
    VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS = deps.get("VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS", VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS)
    VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT", VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_CLIP_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_CLIP_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_CLIP_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_FRAME_LIMIT)
    VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT)
    configure_video_copywriting_ai_batch_profiles_dependencies(**deps)
    configure_video_copywriting_ai_batch_adaptive_dependencies(**deps)
    configure_video_copywriting_ai_batch_models_dependencies(**deps)
    configure_video_copywriting_ai_batch_evidence_summary_dependencies(**deps)
    configure_video_copywriting_ai_batch_transport_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting AI batching dependency not configured: {name}")
    return value


def get_system_memory_info(*args, **kwargs):
    return _dep("get_system_memory_info")(*args, **kwargs)


def is_video_copywriting_vision_model(*args, **kwargs):
    return _dep("is_video_copywriting_vision_model")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


def score_video_copywriting_vision_model_speed(*args, **kwargs):
    return _dep("score_video_copywriting_vision_model_speed")(*args, **kwargs)


def _payloads_have_story_bucket_video(clip_payloads):
    story_items = []
    for item in clip_payloads or []:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or item.get("unit_kind") or "").strip()
        if kind and kind != "story_bucket":
            continue
        story_items.append(item)
        if str(
            item.get("bucket_video_url")
            or item.get("native_video_media_local_path")
            or item.get("bucket_video_local_path")
            or item.get("local_video_path")
            or ""
        ).strip():
            continue
        return False
    return bool(story_items)


class VideoCopywritingAIBatchingMixin(
    VideoCopywritingAIBatchProfilesMixin,
    VideoCopywritingAIBatchAdaptiveMixin,
    VideoCopywritingAIBatchModelsMixin,
    VideoCopywritingAIBatchEvidenceSummaryMixin,
    VideoCopywritingAIBatchTransportMixin,
):
    def should_force_video_copywriting_local_images(self, task_id=None):
        try:
            forced_task_id = int(getattr(self, "video_copywriting_force_local_images_task_id", 0) or 0)
            active_task_id = int(task_id if task_id is not None else getattr(self, "video_copywriting_task_id", 0) or 0)
        except (TypeError, ValueError):
            return False
        return bool(active_task_id and forced_task_id == active_task_id)

    def video_copywriting_payloads_have_story_bucket_video(self, clip_payloads):
        return _payloads_have_story_bucket_video(clip_payloads)

    def get_video_copywriting_ai_batch_profile(self, clip_payloads):
        if not hasattr(self, "video_copywriting_payloads_have_story_bucket_video"):
            self.video_copywriting_payloads_have_story_bucket_video = _payloads_have_story_bucket_video
        profile = VideoCopywritingAIBatchProfilesMixin.get_video_copywriting_ai_batch_profile(self, clip_payloads)
        profile["force_local_images"] = self.should_force_video_copywriting_local_images()
        return profile
