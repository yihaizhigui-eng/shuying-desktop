# -*- coding: utf-8 -*-
"""Temporary artifact cleanup helpers."""

from __future__ import annotations

import shutil
import tempfile
import time
from pathlib import Path

from shuying_app.services.runtime_cleanup_common import (
    TEMP_CLEANUP_ROOT_NAMES,
    VIDEO_COPYWRITING_TASK_ROOT_NAMES,
    remove_temp_cleanup_target,
    retention_seconds,
)


def active_temp_task_names(state):
    names = set()
    active_values = []
    if getattr(state, "video_copywriting_running", False):
        active_values.append(getattr(state, "video_copywriting_task_id", 0))
    if getattr(state, "dialogue_check_running", False):
        active_values.append(getattr(state, "dialogue_task_id", 0))
    if getattr(state, "subtitle_dialogue_export_running", False):
        active_values.append(getattr(state, "subtitle_dialogue_export_generation", 0))
    for value in active_values:
        try:
            value = int(value or 0)
        except (TypeError, ValueError):
            continue
        if value > 0:
            names.add(f"task_{value}")
    return names


def is_safe_temp_cleanup_target(path, temp_root=None):
    try:
        temp_root = Path(temp_root or tempfile.gettempdir()).resolve()
        resolved = Path(path).resolve()
        resolved.relative_to(temp_root)
    except (OSError, ValueError):
        return False
    return resolved.name.startswith("video_copywriting_preview_") or any(
        part in TEMP_CLEANUP_ROOT_NAMES for part in resolved.parts
    )


def cleanup_temp_artifacts_for_task(task_id, *, state=None, temp_root=None):
    try:
        task_id = int(task_id or 0)
    except (TypeError, ValueError):
        return 0, 0
    if task_id <= 0:
        return 0, 0
    if state is not None and getattr(state, "video_copywriting_running", False):
        try:
            active_task_id = int(getattr(state, "video_copywriting_task_id", 0) or 0)
        except (TypeError, ValueError):
            active_task_id = 0
        if task_id == active_task_id:
            return 0, 0
    temp_root = Path(temp_root or tempfile.gettempdir())
    deleted_count = 0
    deleted_bytes = 0
    for root_name in VIDEO_COPYWRITING_TASK_ROOT_NAMES:
        target = temp_root / root_name / f"task_{task_id}"
        if not target.exists() or not is_safe_temp_cleanup_target(target, temp_root=temp_root):
            continue
        count, size = remove_temp_cleanup_target(target)
        deleted_count += count
        deleted_bytes += size
    return deleted_count, deleted_bytes


def cleanup_old_temp_artifacts(retention_value=None, *, default_retention_seconds, active_task_names_value=(), temp_root=None):
    temp_root = Path(temp_root or tempfile.gettempdir())
    now = time.time()
    retention = retention_seconds(retention_value, default_retention_seconds)
    active_task_names_value = set(active_task_names_value or ())
    deleted_count = 0
    deleted_bytes = 0

    cleanup_roots = [temp_root / root_name for root_name in TEMP_CLEANUP_ROOT_NAMES]
    for root in cleanup_roots:
        if not root.exists() or not root.is_dir():
            continue
        try:
            children = list(root.iterdir())
        except OSError:
            continue
        for child in children:
            if child.name in active_task_names_value:
                continue
            if not is_safe_temp_cleanup_target(child, temp_root=temp_root):
                continue
            try:
                mtime = child.stat().st_mtime
            except OSError:
                continue
            if now - mtime < retention:
                continue
            count, size = remove_temp_cleanup_target(child)
            deleted_count += count
            deleted_bytes += size
        try:
            if not any(root.iterdir()) and is_safe_temp_cleanup_target(root, temp_root=temp_root):
                shutil.rmtree(root, ignore_errors=True)
        except OSError:
            pass

    try:
        preview_files = list(temp_root.glob("video_copywriting_preview_*"))
    except OSError:
        preview_files = []
    for path in preview_files:
        if not is_safe_temp_cleanup_target(path, temp_root=temp_root):
            continue
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        if now - mtime < retention:
            continue
        count, size = remove_temp_cleanup_target(path)
        deleted_count += count
        deleted_bytes += size
    return deleted_count, deleted_bytes
