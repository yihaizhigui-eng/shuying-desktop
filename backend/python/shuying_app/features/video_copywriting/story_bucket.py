# -*- coding: utf-8 -*-
"""Video copywriting story-bucket grouping, evidence payloads, and transport gates."""

from __future__ import annotations

from shuying_app.features.video_copywriting.story_bucket_payloads import (
    VideoCopywritingStoryBucketPayloadsMixin,
    configure_story_bucket_payloads_dependencies,
)
from shuying_app.features.video_copywriting.story_bucket_structure import (
    VideoCopywritingStoryBucketStructureMixin,
    configure_story_bucket_structure_dependencies,
)
from shuying_app.features.video_copywriting.story_bucket_transport import (
    VideoCopywritingStoryBucketTransportMixin,
    configure_story_bucket_transport_dependencies,
)

LOCAL_SENSING_VERSION = ""
VIDEO_COPYWRITING_EVENT_TIMELINE_MAX_NODES_PER_BUCKET = 720
VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = 4.0
VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT = 72
VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS = 210.0
VIDEO_COPYWRITING_STORY_BUCKET_MIN_SECONDS = 30.0
VIDEO_COPYWRITING_STORY_BUCKET_TARGET_SECONDS = 60.0
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_FIRST_TRANSPORT = True
build_event_timeline_nodes = None
build_story_structure_card = None


def configure_video_copywriting_story_bucket_dependencies(**deps):
    global LOCAL_SENSING_VERSION, VIDEO_COPYWRITING_EVENT_TIMELINE_MAX_NODES_PER_BUCKET, VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT, VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_MIN_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_TARGET_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_FIRST_TRANSPORT, build_event_timeline_nodes, build_story_structure_card
    LOCAL_SENSING_VERSION = deps.get("LOCAL_SENSING_VERSION", LOCAL_SENSING_VERSION)
    VIDEO_COPYWRITING_EVENT_TIMELINE_MAX_NODES_PER_BUCKET = deps.get("VIDEO_COPYWRITING_EVENT_TIMELINE_MAX_NODES_PER_BUCKET", VIDEO_COPYWRITING_EVENT_TIMELINE_MAX_NODES_PER_BUCKET)
    VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = deps.get("VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS", VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS)
    VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT)
    VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS", VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS)
    VIDEO_COPYWRITING_STORY_BUCKET_MIN_SECONDS = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_MIN_SECONDS", VIDEO_COPYWRITING_STORY_BUCKET_MIN_SECONDS)
    VIDEO_COPYWRITING_STORY_BUCKET_TARGET_SECONDS = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_TARGET_SECONDS", VIDEO_COPYWRITING_STORY_BUCKET_TARGET_SECONDS)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_FIRST_TRANSPORT = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_FIRST_TRANSPORT", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_FIRST_TRANSPORT)
    build_event_timeline_nodes = deps.get("build_event_timeline_nodes", build_event_timeline_nodes)
    build_story_structure_card = deps.get("build_story_structure_card", build_story_structure_card)
    configure_story_bucket_payloads_dependencies(**deps)
    configure_story_bucket_structure_dependencies(**deps)
    configure_story_bucket_transport_dependencies(**deps)


class VideoCopywritingStoryBucketMixin(
    VideoCopywritingStoryBucketTransportMixin,
    VideoCopywritingStoryBucketStructureMixin,
    VideoCopywritingStoryBucketPayloadsMixin,
):
    pass
