# -*- coding: utf-8 -*-
"""Dependency bridge for project timeline story beat helpers."""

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


def configure_video_copywriting_project_timeline_story_beats_dependencies(**deps):
    global BASE_DIR, FINAL_STORY_TRACK_VERSION, LOCAL_SENSING_VERSION
    global VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS
    global VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION
    global VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION
    global VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE
    global WRITING_EVENT_TRACK_VERSION

    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    FINAL_STORY_TRACK_VERSION = deps.get("FINAL_STORY_TRACK_VERSION", FINAL_STORY_TRACK_VERSION)
    LOCAL_SENSING_VERSION = deps.get("LOCAL_SENSING_VERSION", LOCAL_SENSING_VERSION)
    VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = deps.get(
        "VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS",
        VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS,
    )
    VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = deps.get(
        "VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION",
        VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION,
    )
    VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = deps.get(
        "VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION",
        VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION,
    )
    VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = deps.get(
        "VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE",
        VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE,
    )
    WRITING_EVENT_TRACK_VERSION = deps.get("WRITING_EVENT_TRACK_VERSION", WRITING_EVENT_TRACK_VERSION)


def dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting project evidence dependency not configured: {name}")
    return value


def SemanticVisionEngine(*args, **kwargs):
    return dep("SemanticVisionEngine")(*args, **kwargs)


def build_final_story_track(*args, **kwargs):
    return dep("build_final_story_track")(*args, **kwargs)


def build_writing_event_track(*args, **kwargs):
    return dep("build_writing_event_track")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return dep("redact_ai_secret")(*args, **kwargs)
