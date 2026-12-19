# -*- coding: utf-8 -*-
"""Video copywriting AI clip and batch cache helpers."""

from __future__ import annotations

from pathlib import Path

from shuying_app.features.video_copywriting.ai_clip_cache import (
    VideoCopywritingAIClipCacheMixin,
    configure_video_copywriting_ai_clip_cache_dependencies,
)
from shuying_app.features.video_copywriting.ai_batch_cache import (
    VideoCopywritingAIBatchCacheMixin,
    configure_video_copywriting_ai_batch_cache_dependencies,
)

BASE_DIR = Path(".")
LOCAL_SENSING_VERSION = ""
VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION = ""
VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION = ""
VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = ""


def configure_video_copywriting_cache_dependencies(**deps):
    global BASE_DIR, LOCAL_SENSING_VERSION, VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION, VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION, VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    LOCAL_SENSING_VERSION = deps.get("LOCAL_SENSING_VERSION", LOCAL_SENSING_VERSION)
    VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION", VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION)
    VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION", VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION)
    VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = deps.get("VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE", VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE)
    configure_video_copywriting_ai_clip_cache_dependencies(**deps)
    configure_video_copywriting_ai_batch_cache_dependencies(**deps)


class VideoCopywritingCacheMixin(
    VideoCopywritingAIBatchCacheMixin,
    VideoCopywritingAIClipCacheMixin,
):
    pass
