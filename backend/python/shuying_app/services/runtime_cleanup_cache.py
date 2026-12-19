# -*- coding: utf-8 -*-
"""Runtime cache cleanup helpers."""

from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

from shuying_app.services.runtime_cleanup_common import (
    RUNTIME_FORBIDDEN_PARTS,
    remove_temp_cleanup_target,
    retention_seconds,
)

VIDEO_COPYWRITING_EDIT_BUDGET_CACHE_NAMES = frozenset(
    {
        "shuying_edit_budget_map.json",
        "shuying_edit_budget_map.csv",
    }
)
VIDEO_COPYWRITING_EDIT_BUDGET_RETENTION_SECONDS = 30 * 24 * 60 * 60
VIDEO_COPYWRITING_EDIT_BUDGET_COMPARE_RETENTION_SECONDS = 7 * 24 * 60 * 60
VIDEO_COPYWRITING_EDIT_BUDGET_GRACE_SECONDS = 24 * 60 * 60


def runtime_cache_base_dirs(base_dir, create=False):
    candidates = [
        Path(base_dir) / "runtime_local" / "state" / "cache",
        Path(base_dir) / "cache",
    ]
    configured_root = os.environ.get("SHUYING_CACHE_DIR", "").strip()
    if configured_root:
        candidates.append(Path(configured_root))
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip() or os.environ.get("APPDATA", "").strip()
    if local_app_data:
        candidates.append(Path(local_app_data) / "ShuYingAI" / "cache")
    candidates.append(Path(tempfile.gettempdir()) / "shuying_ai")
    seen = set()
    for path in candidates:
        try:
            resolved = Path(path).resolve()
        except OSError:
            resolved = Path(path)
        key = str(resolved).lower()
        if key in seen:
            continue
        seen.add(key)
        if create:
            try:
                resolved.mkdir(parents=True, exist_ok=True)
            except OSError:
                continue
        if resolved.exists() and is_safe_runtime_cache_root(resolved, base_dir):
            yield resolved


def runtime_cache_allowed_roots(base_dir):
    base_dir = Path(base_dir)
    allowed_roots = [
        base_dir / "runtime_local" / "state" / "cache",
        base_dir / "cache",
        base_dir / "ocr_previews",
        base_dir / "ocr_results",
        base_dir / "video_copywriting_results",
        Path(tempfile.gettempdir()) / "shuying_ai",
    ]
    configured_root = os.environ.get("SHUYING_CACHE_DIR", "").strip()
    if configured_root:
        allowed_roots.append(Path(configured_root))
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip() or os.environ.get("APPDATA", "").strip()
    if local_app_data:
        allowed_roots.append(Path(local_app_data) / "ShuYingAI" / "cache")
        allowed_roots.append(Path(local_app_data) / "ShuYingAI" / "video_copywriting_results")
        allowed_roots.append(Path(local_app_data) / "ShuYingAI-PC" / "video_copywriting_results")
    return allowed_roots


def is_safe_runtime_cache_root(path, base_dir):
    try:
        resolved = Path(path).resolve()
    except OSError:
        return False
    for root in runtime_cache_allowed_roots(base_dir):
        try:
            resolved.relative_to(Path(root).resolve())
            return True
        except (OSError, ValueError):
            continue
    return False


def is_safe_runtime_cleanup_target(path, base_dir):
    try:
        resolved = Path(path).resolve()
    except OSError:
        return False
    if any(part in RUNTIME_FORBIDDEN_PARTS for part in resolved.parts):
        return False
    return is_safe_runtime_cache_root(resolved, base_dir)


def is_runtime_cache_item_old(path, now, retention):
    try:
        return now - Path(path).stat().st_mtime >= retention
    except OSError:
        return False


def cleanup_runtime_cache_tree(root, retention_value, *, base_dir, excluded_dir_names=(), video_copywriting_running=False, recursive=True):
    root = Path(root)
    excluded_dir_names = set(excluded_dir_names or ())
    if not root.exists() or not root.is_dir() or not is_safe_runtime_cache_root(root, base_dir):
        return 0, 0
    if root.name in excluded_dir_names:
        return 0, 0
    if video_copywriting_running and root.name.startswith("video_copywriting"):
        return 0, 0
    now = time.time()
    deleted_count = 0
    deleted_bytes = 0
    try:
        iterator = root.rglob("*") if recursive else root.iterdir()
        items = sorted((item for item in iterator), key=lambda item: len(item.parts), reverse=True)
    except OSError:
        return 0, 0
    for item in items:
        if item == root or item.name in excluded_dir_names:
            continue
        if not is_safe_runtime_cleanup_target(item, base_dir):
            continue
        if item.is_dir():
            try:
                if any(item.iterdir()):
                    continue
            except OSError:
                continue
        elif not is_runtime_cache_item_old(item, now, retention_value):
            continue
        if item.is_dir() or is_runtime_cache_item_old(item, now, retention_value):
            count, size = remove_temp_cleanup_target(item)
            deleted_count += count
            deleted_bytes += size
    return deleted_count, deleted_bytes


def cleanup_old_runtime_cache_artifacts(retention_value=None, *, base_dir, default_retention_seconds, excluded_dir_names=(), video_copywriting_running=False):
    retention = retention_seconds(retention_value, default_retention_seconds)
    excluded_dir_names = set(excluded_dir_names or ())
    deleted_count = 0
    deleted_bytes = 0
    for cache_root in runtime_cache_base_dirs(base_dir, create=False):
        if not cache_root.exists() or not cache_root.is_dir():
            continue
        try:
            roots = list(cache_root.iterdir())
        except OSError:
            roots = []
        for root in roots:
            if root.name in excluded_dir_names:
                continue
            if root.name in {"runtime_cleanup_report.json"}:
                continue
            if root.is_file():
                if is_runtime_cache_item_old(root, time.time(), retention) and is_safe_runtime_cleanup_target(root, base_dir):
                    count, size = remove_temp_cleanup_target(root)
                    deleted_count += count
                    deleted_bytes += size
                continue
            count, size = cleanup_runtime_cache_tree(
                root,
                retention,
                base_dir=base_dir,
                excluded_dir_names=excluded_dir_names,
                video_copywriting_running=video_copywriting_running,
                recursive=True,
            )
            deleted_count += count
            deleted_bytes += size
    return deleted_count, deleted_bytes


def cleanup_python_bytecode_caches(retention_value=None, *, base_dir, default_retention_seconds):
    base_dir = Path(base_dir)
    retention = retention_seconds(retention_value, default_retention_seconds)
    now = time.time()
    deleted_count = 0
    deleted_bytes = 0
    roots = [base_dir / "__pycache__"]
    for tools_cache in (base_dir / "tools", base_dir / "ui-mockups"):
        roots.append(tools_cache / "__pycache__")
    for root in roots:
        if not root.exists() or not root.is_dir():
            continue
        if not is_runtime_cache_item_old(root, now, retention):
            continue
        try:
            resolved = root.resolve()
            resolved.relative_to(base_dir.resolve())
        except (OSError, ValueError):
            continue
        count, size = remove_temp_cleanup_target(root)
        deleted_count += count
        deleted_bytes += size
    return deleted_count, deleted_bytes


def cleanup_old_ocr_artifacts(retention_value=None, *, base_dir, default_retention_seconds, excluded_dir_names=()):
    retention = retention_seconds(retention_value, default_retention_seconds)
    deleted_count = 0
    deleted_bytes = 0
    for root in (Path(base_dir) / "ocr_previews", Path(base_dir) / "ocr_results"):
        count, size = cleanup_runtime_cache_tree(
            root,
            retention,
            base_dir=base_dir,
            excluded_dir_names=excluded_dir_names,
            recursive=True,
        )
        deleted_count += count
        deleted_bytes += size
    return deleted_count, deleted_bytes


def cleanup_video_copywriting_result_scratch(retention_value=None, *, base_dir, default_retention_seconds, excluded_dir_names=()):
    retention = retention_seconds(retention_value, default_retention_seconds)
    result_root = Path(base_dir) / "video_copywriting_results"
    if not result_root.exists() or not result_root.is_dir():
        return 0, 0
    now = time.time()
    deleted_count = 0
    deleted_bytes = 0
    scratch_patterns = (
        "final_story_track_*test*.json",
        "*_test*.json",
        "*_debug*.json",
        "*.tmp",
    )
    try:
        result_dirs = list(result_root.iterdir())
    except OSError:
        return 0, 0
    for result_dir in result_dirs:
        if not result_dir.is_dir() or not is_safe_runtime_cleanup_target(result_dir, base_dir):
            continue
        if result_dir.name.startswith("preview_") and is_runtime_cache_item_old(result_dir, now, retention):
            count, size = remove_temp_cleanup_target(result_dir)
            deleted_count += count
            deleted_bytes += size
            continue
        evidence_dir = result_dir / "evidence"
        if evidence_dir.exists() and evidence_dir.is_dir():
            for pattern in scratch_patterns:
                try:
                    candidates = list(evidence_dir.glob(pattern))
                except OSError:
                    candidates = []
                for candidate in candidates:
                    if not candidate.is_file() or not is_safe_runtime_cleanup_target(candidate, base_dir):
                        continue
                    if not is_runtime_cache_item_old(candidate, now, retention):
                        continue
                    count, size = remove_temp_cleanup_target(candidate)
                    deleted_count += count
                    deleted_bytes += size
        try:
            if not any(result_dir.iterdir()) and is_runtime_cache_item_old(result_dir, now, retention):
                count, size = remove_temp_cleanup_target(result_dir)
                deleted_count += count
                deleted_bytes += size
        except OSError:
            pass
    return deleted_count, deleted_bytes


def is_safe_video_copywriting_edit_budget_cache_target(path, base_dir):
    path = Path(path)
    if path.name not in VIDEO_COPYWRITING_EDIT_BUDGET_CACHE_NAMES:
        return False
    try:
        resolved = path.resolve()
        base = Path(base_dir).resolve()
    except OSError:
        return False
    if any(part in RUNTIME_FORBIDDEN_PARTS for part in resolved.parts):
        return False
    allowed_roots = (
        base / "video_copywriting_results",
        base / "compare_outputs",
    )
    for root in allowed_roots:
        try:
            resolved.relative_to(root.resolve())
            return True
        except (OSError, ValueError):
            continue
    return False


def _cleanup_video_copywriting_edit_budget_root(root, *, base_dir, retention_seconds, now):
    root = Path(root)
    if not root.exists() or not root.is_dir():
        return 0, 0
    deleted_count = 0
    deleted_bytes = 0
    try:
        candidates = [
            item
            for item in root.rglob("*")
            if item.is_file() and item.name in VIDEO_COPYWRITING_EDIT_BUDGET_CACHE_NAMES
        ]
    except OSError:
        return 0, 0
    retention = max(float(retention_seconds or 0), float(VIDEO_COPYWRITING_EDIT_BUDGET_GRACE_SECONDS))
    for candidate in candidates:
        if not is_safe_video_copywriting_edit_budget_cache_target(candidate, base_dir):
            continue
        try:
            age = now - candidate.stat().st_mtime
        except OSError:
            continue
        if age < retention or age < VIDEO_COPYWRITING_EDIT_BUDGET_GRACE_SECONDS:
            continue
        count, size = remove_temp_cleanup_target(candidate)
        deleted_count += count
        deleted_bytes += size
    return deleted_count, deleted_bytes


def cleanup_video_copywriting_edit_budget_cache(retention_value=None, *, base_dir):
    now = time.time()
    base_dir = Path(base_dir)
    deleted_count = 0
    deleted_bytes = 0
    count, size = _cleanup_video_copywriting_edit_budget_root(
        base_dir / "video_copywriting_results",
        base_dir=base_dir,
        retention_seconds=VIDEO_COPYWRITING_EDIT_BUDGET_RETENTION_SECONDS,
        now=now,
    )
    deleted_count += count
    deleted_bytes += size
    count, size = _cleanup_video_copywriting_edit_budget_root(
        base_dir / "compare_outputs",
        base_dir=base_dir,
        retention_seconds=VIDEO_COPYWRITING_EDIT_BUDGET_COMPARE_RETENTION_SECONDS,
        now=now,
    )
    deleted_count += count
    deleted_bytes += size
    return deleted_count, deleted_bytes
