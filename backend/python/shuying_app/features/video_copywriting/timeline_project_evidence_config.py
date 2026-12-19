# -*- coding: utf-8 -*-
"""Dependency bridge for JiYing project evidence loading."""

from __future__ import annotations

from pathlib import Path

_deps = {}
BASE_DIR = Path(".")
FINAL_STORY_TRACK_VERSION = ""
RAPIDFUZZ_FUZZ = None
VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS = 30.0
VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = ""
VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = ""
WRITING_EVENT_TRACK_VERSION = ""


def configure_video_copywriting_timeline_project_evidence_dependencies(**deps):
    global BASE_DIR, RAPIDFUZZ_FUZZ, VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS
    global FINAL_STORY_TRACK_VERSION, VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION
    global VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION, WRITING_EVENT_TRACK_VERSION
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    FINAL_STORY_TRACK_VERSION = deps.get("FINAL_STORY_TRACK_VERSION", FINAL_STORY_TRACK_VERSION)
    RAPIDFUZZ_FUZZ = deps.get("RAPIDFUZZ_FUZZ", RAPIDFUZZ_FUZZ)
    VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS = deps.get(
        "VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS",
        VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS,
    )
    VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = deps.get(
        "VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION",
        VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION,
    )
    VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = deps.get(
        "VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION",
        VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION,
    )
    WRITING_EVENT_TRACK_VERSION = deps.get("WRITING_EVENT_TRACK_VERSION", WRITING_EVENT_TRACK_VERSION)


def dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting timeline organizer dependency not configured: {name}")
    return value


def get_video_copywriting_acceleration_label(*args, **kwargs):
    return dep("get_video_copywriting_acceleration_label")(*args, **kwargs)
