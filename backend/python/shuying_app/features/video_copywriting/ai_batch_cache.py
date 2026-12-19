# -*- coding: utf-8 -*-
"""Compatibility facade for video copywriting batch AI cache helpers."""

from __future__ import annotations

from shuying_app.features.video_copywriting import ai_batch_cache_config as _config
from shuying_app.features.video_copywriting.ai_batch_cache_batches import VideoCopywritingAIBatchResultsCacheMixin
from shuying_app.features.video_copywriting.ai_batch_cache_clips import VideoCopywritingAIBatchClipCacheMixin
from shuying_app.features.video_copywriting.ai_batch_cache_paths import VideoCopywritingAIBatchCachePathsMixin

BASE_DIR = _config.BASE_DIR
LOCAL_SENSING_VERSION = _config.LOCAL_SENSING_VERSION
VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION = _config.VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION
VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION = _config.VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION
VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = _config.VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE


def _sync_config_globals():
    global BASE_DIR, LOCAL_SENSING_VERSION, VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION, VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION, VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE
    BASE_DIR = _config.BASE_DIR
    LOCAL_SENSING_VERSION = _config.LOCAL_SENSING_VERSION
    VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION = _config.VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION
    VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION = _config.VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION
    VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = _config.VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE


def configure_video_copywriting_ai_batch_cache_dependencies(**deps):
    _config.configure_video_copywriting_ai_batch_cache_dependencies(**deps)
    _sync_config_globals()


class VideoCopywritingAIBatchCacheMixin(
    VideoCopywritingAIBatchResultsCacheMixin,
    VideoCopywritingAIBatchClipCacheMixin,
    VideoCopywritingAIBatchCachePathsMixin,
):
    pass
