# -*- coding: utf-8 -*-
"""Video copywriting project clip manifest builder."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import uuid
from datetime import datetime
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



def configure_video_copywriting_project_timeline_manifest_dependencies(**deps):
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


class VideoCopywritingProjectTimelineManifestMixin:
    def build_video_copywriting_project_clip_manifest(self, evidence_dir, video_path, item, recognized_text):
        item = item or {}
        clip = item.get("clip") or {}
        clip_index = int(item.get("index", 0) or 0)
        clip_total = int(item.get("total", 0) or 0)
        start = float(clip.get("start_time", 0.0) or 0.0)
        end = float(clip.get("end_time", start) or start)
        frames = self.build_video_copywriting_project_frame_records(evidence_dir, clip_index, item.get("frame_infos") or [])
        parsed_lines = [
            line.strip()
            for line in str(recognized_text or "").splitlines()
            if self.parse_video_copywriting_timeline_line(line)
        ]
        return {
            "version": VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION,
            "evidence_mode": VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE,
            "evidence_priority": "vision > asr > ocr/cor",
            "unit_kind": str(item.get("kind") or clip.get("kind") or "clip"),
            "clip_id": clip_index,
            "clip_total": clip_total,
            "source_clip_indexes": list(item.get("source_clip_indexes") or clip.get("source_clip_indexes") or []),
            "source_clip_count": int(item.get("source_clip_count", 0) or len(clip.get("source_clip_indexes") or []) or 0),
            "source_frame_count": int(item.get("source_frame_count", 0) or 0),
            "source_clip_summary": list(item.get("source_clip_summary") or []),
            "event_node_count": int(item.get("event_node_count", 0) or len(item.get("event_nodes") or [])),
            "event_nodes": list(item.get("event_nodes") or []),
            "structure_card": item.get("structure_card") if isinstance(item.get("structure_card"), dict) else {},
            "media_transport_route": str(item.get("media_transport_route") or ""),
            "native_video_input": str(item.get("native_video_input") or ""),
            "native_video_model": str(item.get("native_video_model") or ""),
            "native_video_protocol": str(item.get("native_video_protocol") or ""),
            "native_video_provider": str(item.get("native_video_provider") or ""),
            "native_video_media_source": str(item.get("native_video_media_source") or ""),
            "bucket_video_url": str(item.get("bucket_video_url") or ""),
            "bucket_video_signed_url": str(item.get("bucket_video_signed_url") or ""),
            "bucket_video_ai_route": str(item.get("bucket_video_ai_route") or ""),
            "video": {
                "name": Path(str(video_path or "")).name,
                "source_path": str(video_path or ""),
            },
            "time_range": {
                "start": round(start, 3),
                "end": round(max(end, start), 3),
                "start_text": self.format_video_copywriting_time(start),
                "end_text": self.format_video_copywriting_time(max(end, start)),
            },
            "scene_ranges": self.build_video_copywriting_project_scene_ranges(clip.get("scenes", []) or []),
            "frames": frames,
            "audio_asr_text": str(item.get("audio_text") or ""),
            "ocr_dialogue_check_text": str(item.get("subtitle_text") or ""),
            "audio_info": item.get("audio_info") if isinstance(item.get("audio_info"), dict) else {},
            "bucket_manifest_key": str(item.get("bucket_manifest_key") or ""),
            "bucket_manifest_available": bool(str(item.get("bucket_manifest_url") or "").strip()),
            "local_manifest_key": str(item.get("local_manifest_key") or ""),
            "local_manifest_path": str(item.get("local_manifest_path") or ""),
            "local_manifest_available": bool(str(item.get("local_manifest_path") or "").strip() or item.get("local_manifest_available")),
            "recognition": {
                "status": "available" if self.clean_video_copywriting_ai_text(recognized_text) else "missing",
                "timeline_line_count": len(parsed_lines),
                "text": self.clean_video_copywriting_ai_text(recognized_text),
            },
        }
