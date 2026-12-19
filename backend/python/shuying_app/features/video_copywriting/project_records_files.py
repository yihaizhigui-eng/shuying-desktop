# -*- coding: utf-8 -*-
"""Video copywriting project evidence file and asset helpers."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from pathlib import Path

BASE_DIR = None
FINAL_STORY_TRACK_VERSION = None
LOCAL_SENSING_VERSION = None
VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = None
VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = None
VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = None
VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = None
WRITING_EVENT_TRACK_VERSION = None

_deps = {}


def configure_project_records_files_dependencies(**deps):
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

class VideoCopywritingProjectRecordsFilesMixin:
    def get_video_copywriting_project_evidence_dir(self, video_path, task_id):
        output_dir = self.get_video_copywriting_clip_result_dir(video_path, task_id)
        evidence_dir = output_dir / "evidence"
        evidence_dir.mkdir(parents=True, exist_ok=True)
        return evidence_dir

    def write_video_copywriting_project_json(self, path, payload):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_name(f".{uuid.uuid4().hex[:8]}.tmp")
        temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temp_path, path)
        return path

    def copy_video_copywriting_project_frame_asset(self, evidence_dir, clip_index, frame_index, frame_info):
        source_text = str((frame_info or {}).get("path") or "").strip()
        if not source_text:
            return ""
        source_path = Path(source_text)
        if not source_path.exists() or not source_path.is_file():
            return ""
        try:
            digest_source = f"{source_path.resolve()}|{source_path.stat().st_size}|{getattr(source_path.stat(), 'st_mtime_ns', 0)}"
        except OSError:
            digest_source = source_text
        digest = hashlib.sha1(digest_source.encode("utf-8", errors="ignore")).hexdigest()[:10]
        suffix = source_path.suffix.lower() if source_path.suffix else ".jpg"
        target_dir = Path(evidence_dir) / "videoPic"
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / f"clip_{int(clip_index or 0):04d}_{int(frame_index or 0):04d}_{digest}{suffix}"
        if not target_path.exists():
            try:
                shutil.copy2(source_path, target_path)
            except OSError:
                return ""
        return str(target_path)
