# -*- coding: utf-8 -*-
"""Video copywriting story bucket payload builders."""

from __future__ import annotations

from . import story_bucket_payloads_config as _cfg
from .story_bucket_payloads_build import build_video_copywriting_story_bucket_payloads
from .story_bucket_payloads_frames import select_video_copywriting_story_bucket_frames
from .story_bucket_payloads_policy import (
    build_video_copywriting_story_bucket_clip,
    resolve_video_copywriting_story_bucket_policy,
)
from .story_bucket_payloads_video import prepare_video_copywriting_video_clip_payloads

LOCAL_SENSING_VERSION = _cfg.LOCAL_SENSING_VERSION
VIDEO_COPYWRITING_EVENT_TIMELINE_MAX_NODES_PER_BUCKET = _cfg.VIDEO_COPYWRITING_EVENT_TIMELINE_MAX_NODES_PER_BUCKET
VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = _cfg.VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS
VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT = _cfg.VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT
VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS = _cfg.VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS
VIDEO_COPYWRITING_STORY_BUCKET_MIN_SECONDS = _cfg.VIDEO_COPYWRITING_STORY_BUCKET_MIN_SECONDS
VIDEO_COPYWRITING_STORY_BUCKET_TARGET_SECONDS = _cfg.VIDEO_COPYWRITING_STORY_BUCKET_TARGET_SECONDS
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_FIRST_TRANSPORT = _cfg.VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_FIRST_TRANSPORT
build_event_timeline_nodes = _cfg.build_event_timeline_nodes
build_story_structure_card = _cfg.build_story_structure_card


def configure_story_bucket_payloads_dependencies(**deps):
    global LOCAL_SENSING_VERSION, VIDEO_COPYWRITING_EVENT_TIMELINE_MAX_NODES_PER_BUCKET, VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT, VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_MIN_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_TARGET_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_FIRST_TRANSPORT, build_event_timeline_nodes, build_story_structure_card
    _cfg.configure_story_bucket_payloads_dependencies(**deps)
    LOCAL_SENSING_VERSION = _cfg.LOCAL_SENSING_VERSION
    VIDEO_COPYWRITING_EVENT_TIMELINE_MAX_NODES_PER_BUCKET = _cfg.VIDEO_COPYWRITING_EVENT_TIMELINE_MAX_NODES_PER_BUCKET
    VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = _cfg.VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS
    VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT = _cfg.VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT
    VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS = _cfg.VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS
    VIDEO_COPYWRITING_STORY_BUCKET_MIN_SECONDS = _cfg.VIDEO_COPYWRITING_STORY_BUCKET_MIN_SECONDS
    VIDEO_COPYWRITING_STORY_BUCKET_TARGET_SECONDS = _cfg.VIDEO_COPYWRITING_STORY_BUCKET_TARGET_SECONDS
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_FIRST_TRANSPORT = _cfg.VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_FIRST_TRANSPORT
    build_event_timeline_nodes = _cfg.build_event_timeline_nodes
    build_story_structure_card = _cfg.build_story_structure_card


class VideoCopywritingStoryBucketPayloadsMixin:
    prepare_video_copywriting_video_clip_payloads = prepare_video_copywriting_video_clip_payloads
    resolve_video_copywriting_story_bucket_policy = resolve_video_copywriting_story_bucket_policy
    build_video_copywriting_story_bucket_payloads = build_video_copywriting_story_bucket_payloads
    build_video_copywriting_story_bucket_clip = build_video_copywriting_story_bucket_clip
    select_video_copywriting_story_bucket_frames = select_video_copywriting_story_bucket_frames


__all__ = [
    "LOCAL_SENSING_VERSION",
    "VIDEO_COPYWRITING_EVENT_TIMELINE_MAX_NODES_PER_BUCKET",
    "VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS",
    "VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT",
    "VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS",
    "VIDEO_COPYWRITING_STORY_BUCKET_MIN_SECONDS",
    "VIDEO_COPYWRITING_STORY_BUCKET_TARGET_SECONDS",
    "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_FIRST_TRANSPORT",
    "VideoCopywritingStoryBucketPayloadsMixin",
    "build_event_timeline_nodes",
    "build_story_structure_card",
    "configure_story_bucket_payloads_dependencies",
]
