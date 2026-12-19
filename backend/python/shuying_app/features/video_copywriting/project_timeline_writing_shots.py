# -*- coding: utf-8 -*-
"""Video copywriting project writing-shot selection and formatting helpers."""

from __future__ import annotations

BASE_DIR = None
FINAL_STORY_TRACK_VERSION = None
LOCAL_SENSING_VERSION = None
VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = None
VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = None
VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = None
VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = None
WRITING_EVENT_TRACK_VERSION = None

_deps = {}


def configure_video_copywriting_project_timeline_writing_shots_dependencies(**deps):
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


from .project_timeline_writing_shots_build import (
    build_video_copywriting_project_writing_shot_entries,
    format_video_copywriting_writing_shot_timeline,
)
from .project_timeline_writing_shots_select import (
    score_video_copywriting_writing_shot_entry,
    select_video_copywriting_writing_shot_candidates,
    summarize_video_copywriting_writing_shot_text,
)


class VideoCopywritingProjectTimelineWritingShotsMixin:
    summarize_video_copywriting_writing_shot_text = summarize_video_copywriting_writing_shot_text
    score_video_copywriting_writing_shot_entry = score_video_copywriting_writing_shot_entry
    select_video_copywriting_writing_shot_candidates = select_video_copywriting_writing_shot_candidates
    build_video_copywriting_project_writing_shot_entries = build_video_copywriting_project_writing_shot_entries
    format_video_copywriting_writing_shot_timeline = format_video_copywriting_writing_shot_timeline


__all__ = [
    "BASE_DIR",
    "FINAL_STORY_TRACK_VERSION",
    "LOCAL_SENSING_VERSION",
    "SemanticVisionEngine",
    "VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS",
    "VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION",
    "VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION",
    "VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE",
    "VideoCopywritingProjectTimelineWritingShotsMixin",
    "WRITING_EVENT_TRACK_VERSION",
    "build_final_story_track",
    "build_writing_event_track",
    "configure_video_copywriting_project_timeline_writing_shots_dependencies",
    "redact_ai_secret",
]
