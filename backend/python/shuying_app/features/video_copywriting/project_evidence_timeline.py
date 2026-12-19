# -*- coding: utf-8 -*-
"""Video copywriting project timeline and evidence export builders."""

from __future__ import annotations

from shuying_app.features.video_copywriting.project_timeline_story_beats import (
    VideoCopywritingProjectTimelineStoryBeatsMixin,
    configure_video_copywriting_project_timeline_story_beats_dependencies,
)
from shuying_app.features.video_copywriting.project_timeline_writing_shots import (
    VideoCopywritingProjectTimelineWritingShotsMixin,
    configure_video_copywriting_project_timeline_writing_shots_dependencies,
)
from shuying_app.features.video_copywriting.project_timeline_manifest import (
    VideoCopywritingProjectTimelineManifestMixin,
    configure_video_copywriting_project_timeline_manifest_dependencies,
)
from shuying_app.features.video_copywriting.project_timeline_save import (
    VideoCopywritingProjectTimelineSaveMixin,
    configure_video_copywriting_project_timeline_save_dependencies,
)

BASE_DIR = None
FINAL_STORY_TRACK_VERSION = None
LOCAL_SENSING_VERSION = None
VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = None
VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = None
VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = None
VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = None
WRITING_EVENT_TRACK_VERSION = None

_deps = {}


def configure_video_copywriting_project_timeline_dependencies(**deps):
    global BASE_DIR, FINAL_STORY_TRACK_VERSION, LOCAL_SENSING_VERSION, VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS, VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION, VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION, VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE, WRITING_EVENT_TRACK_VERSION
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    FINAL_STORY_TRACK_VERSION = deps.get("FINAL_STORY_TRACK_VERSION", FINAL_STORY_TRACK_VERSION)
    LOCAL_SENSING_VERSION = deps.get("LOCAL_SENSING_VERSION", LOCAL_SENSING_VERSION)
    VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = deps.get("VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS", VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS)
    VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = deps.get("VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION", VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION)
    VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = deps.get("VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION", VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION)
    VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = deps.get("VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE", VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE)
    WRITING_EVENT_TRACK_VERSION = deps.get("WRITING_EVENT_TRACK_VERSION", WRITING_EVENT_TRACK_VERSION)
    configure_video_copywriting_project_timeline_story_beats_dependencies(**deps)
    configure_video_copywriting_project_timeline_writing_shots_dependencies(**deps)
    configure_video_copywriting_project_timeline_manifest_dependencies(**deps)
    configure_video_copywriting_project_timeline_save_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting project evidence dependency not configured: {name}")
    return value


def SemanticVisionEngine(*args, **kwargs):
    return _dep("SemanticVisionEngine")(*args, **kwargs)


def build_final_story_track(*args, **kwargs):
    return _dep("build_final_story_track")(*args, **kwargs)


def build_writing_event_track(*args, **kwargs):
    return _dep("build_writing_event_track")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoCopywritingProjectTimelineMixin(
    VideoCopywritingProjectTimelineSaveMixin,
    VideoCopywritingProjectTimelineManifestMixin,
    VideoCopywritingProjectTimelineStoryBeatsMixin,
    VideoCopywritingProjectTimelineWritingShotsMixin,
):
    pass
