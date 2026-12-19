# -*- coding: utf-8 -*-
"""Runtime cleanup shared helpers."""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime
from pathlib import Path


TEMP_CLEANUP_ROOT_NAMES = (
    "video_copywriting_slices",
    "video_copywriting_audio",
    "video_copywriting_frames",
    "guigui_movie_audio",
    "cineflow_dialogue_audio",
    "cineflow_subtitle_audio",
    "cineflow_subtitle_audio_fusion",
)


VIDEO_COPYWRITING_TASK_ROOT_NAMES = (
    "video_copywriting_slices",
    "video_copywriting_audio",
    "video_copywriting_frames",
)


RUNTIME_FORBIDDEN_PARTS = frozenset(
    {
        ".git",
        "release_build",
        "vendor",
        "vendor_onnxruntime_directml",
        "vendor_video_hwaccel",
        "assets",
        "browser_extension",
        "tools",
    }
)


RUNTIME_SENSITIVE_CACHE_NAMES = frozenset(
    {
        "video_copywriting_ai_clips",
        "video_copywriting_ai_batches",
        "video_copywriting_batch_debug",
        "video_copywriting_local_evidence",
        "video_copywriting_prewrite_review",
        "video_copywriting_organized_timeline",
        "video_copywriting_quality_self_test",
    }
)


RUNTIME_SENSITIVE_MANIFEST_NAMES = frozenset(
    {
        "manifest.json",
        "clips_manifest.json",
        "evidence_graph.json",
        "project_evidence.json",
        "writing_shot_index.json",
        "writing_event_track.json",
        "writing_event_compact_track.json",
        "writing_event_compact_track_quality.json",
    }
)


SIGNED_URL_QUERY_MARKERS = frozenset(
    {
        "signature",
        "x-tos-signature",
        "x-tos-credential",
        "x-tos-security-token",
        "x-amz-signature",
        "x-amz-credential",
        "x-amz-security-token",
        "x-oss-signature",
        "security-token",
        "expires",
    }
)


def retention_seconds(value, default, minimum=60.0):
    return max(float(value or default), float(minimum))


def write_runtime_cleanup_report(report, report_path):
    try:
        report_path = Path(report_path)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = report_path.with_suffix(report_path.suffix + ".tmp")
        tmp_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, report_path)
    except OSError:
        pass


def run_cleanup_report(
    *,
    retention_value,
    default_retention_seconds,
    report_path,
    cleanup_steps,
    include_memory=True,
    memory_cleanup=None,
):
    report = {
        "started_at": datetime.now().isoformat(timespec="seconds"),
        "retention_seconds": int(retention_value or default_retention_seconds),
        "deleted_count": 0,
        "deleted_bytes": 0,
        "scrubbed_count": 0,
        "memory_count": 0,
        "categories": {},
        "errors": [],
    }

    def add(category, deleted_count=0, deleted_bytes=0, scrubbed_count=0, memory_count=0):
        category_report = report["categories"].setdefault(
            category,
            {"deleted_count": 0, "deleted_bytes": 0, "scrubbed_count": 0, "memory_count": 0},
        )
        category_report["deleted_count"] += int(deleted_count or 0)
        category_report["deleted_bytes"] += int(deleted_bytes or 0)
        category_report["scrubbed_count"] += int(scrubbed_count or 0)
        category_report["memory_count"] += int(memory_count or 0)
        report["deleted_count"] += int(deleted_count or 0)
        report["deleted_bytes"] += int(deleted_bytes or 0)
        report["scrubbed_count"] += int(scrubbed_count or 0)
        report["memory_count"] += int(memory_count or 0)

    retention = retention_seconds(retention_value, default_retention_seconds)
    for category, cleanup in cleanup_steps:
        try:
            deleted_count, deleted_bytes, scrubbed_count, memory_count = cleanup(retention)
            add(category, deleted_count, deleted_bytes, scrubbed_count, memory_count)
        except Exception as error:
            report["errors"].append(f"{category}:{error}")

    if include_memory and memory_cleanup is not None:
        try:
            add("memory_cache", memory_count=memory_cleanup())
        except Exception as error:
            report["errors"].append(f"memory_cache:{error}")

    report["finished_at"] = datetime.now().isoformat(timespec="seconds")
    write_runtime_cleanup_report(report, report_path)
    return report


def cleanup_runtime_memory_caches(state, ffmpeg_hwaccel_cache=None, cache_limit=12):
    if (
        getattr(state, "video_copywriting_running", False)
        or getattr(state, "video_copywriting_chat_running", False)
        or getattr(state, "dialogue_check_running", False)
        or getattr(state, "subtitle_dialogue_export_running", False)
        or getattr(state, "subtitle_auto_correction_running", False)
        or getattr(state, "wash_running", False)
        or getattr(state, "selected_running", False)
    ):
        return 0

    cleared = 0
    cache_names = (
        "subtitle_role_lookup_cache",
        "subtitle_audio_transcript_cache",
        "video_copywriting_role_review_cache",
        "movie_rating_lookup_cache",
        "backend_log_status_cache",
        "video_copywriting_backend_progress_cache",
        "video_copywriting_recognition_model_failures",
        "video_copywriting_logged_model_fallbacks",
        "video_copywriting_ai_fallback_inflight",
    )
    skip_when_running = {
        "video_copywriting_backend_progress_cache",
        "video_copywriting_recognition_model_failures",
        "video_copywriting_logged_model_fallbacks",
        "video_copywriting_ai_fallback_inflight",
    }
    for name in cache_names:
        if name in skip_when_running and getattr(state, "video_copywriting_running", False):
            continue
        value = getattr(state, name, None)
        if isinstance(value, (dict, set, list)) and value:
            try:
                value.clear()
            except Exception:
                empty_value = set() if isinstance(value, set) else [] if isinstance(value, list) else {}
                setattr(state, name, empty_value)
            cleared += 1
    if isinstance(ffmpeg_hwaccel_cache, dict) and len(ffmpeg_hwaccel_cache) > cache_limit:
        ffmpeg_hwaccel_cache.clear()
        cleared += 1
    return cleared


def get_path_tree_size(path):
    path = Path(path)
    try:
        if path.is_file():
            return path.stat().st_size
    except OSError:
        return 0
    total = 0
    try:
        for item in path.rglob("*"):
            try:
                if item.is_file():
                    total += item.stat().st_size
            except OSError:
                continue
    except OSError:
        return total
    return total


def remove_temp_cleanup_target(path):
    path = Path(path)
    size = get_path_tree_size(path)
    try:
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        elif path.exists():
            path.unlink()
    except OSError:
        return 0, 0
    return 1, size
