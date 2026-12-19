# -*- coding: utf-8 -*-
"""Stable result directory helpers for video-copywriting evidence."""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path

from shuying_app.config import paths as modular_paths


MAX_VIDEO_STEM_CHARS = 28


def safe_video_copywriting_task_id(task_id) -> str:
    text = str(task_id if task_id is not None else "0").strip()
    text = re.sub(r"[^0-9A-Za-z_-]+", "_", text).strip("_")
    return text[:32] or "0"


def safe_video_copywriting_video_stem(video_path, max_chars=MAX_VIDEO_STEM_CHARS) -> str:
    stem = Path(str(video_path or "")).stem or "video"
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", stem).strip(" ._")
    stem = re.sub(r"\s+", "_", stem)
    stem = stem[: int(max_chars or MAX_VIDEO_STEM_CHARS)].strip(" ._")
    return stem or "video"


def video_copywriting_video_digest(video_path, task_id="") -> str:
    text = str(video_path or "").strip()
    parts = [text, safe_video_copywriting_task_id(task_id)]
    if text:
        try:
            path = Path(text).resolve()
            stat = path.stat()
            parts = [
                str(path),
                str(stat.st_size),
                str(getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1000000000))),
                safe_video_copywriting_task_id(task_id),
            ]
        except OSError:
            pass
    return hashlib.sha1("|".join(parts).encode("utf-8", errors="ignore")).hexdigest()[:12]


def result_filesystem_path(path: Path) -> Path:
    """Address the selected result tree through Windows' extended I/O syntax."""
    if os.name != "nt":
        return path
    absolute = os.path.abspath(path)
    if absolute.startswith('\\\\?\\'):
        return Path(absolute)
    if absolute.startswith('\\\\'):
        return Path('\\\\?\\UNC\\' + absolute[2:])
    return Path('\\\\?\\' + absolute)


def iter_video_copywriting_result_roots(base_dir=None, create=False):
    candidates = []
    configured_root = os.environ.get("SHUYING_VIDEO_COPYWRITING_RESULTS_DIR", "").strip()
    if configured_root:
        candidates.append(Path(configured_root))
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip() or os.environ.get("APPDATA", "").strip()
    if local_app_data:
        candidates.extend(
            [
                Path(local_app_data) / "ShuYingAI-PC" / "video_copywriting_results",
                Path(local_app_data) / "ShuYingAI" / "video_copywriting_results",
            ]
        )
    candidates.append(modular_paths.runtime_state_dir() / "video_copywriting_results")
    if base_dir:
        candidates.append(Path(base_dir) / "video_copywriting_results")
    candidates.extend(
        [
            Path.cwd() / "video_copywriting_results",
            Path(tempfile.gettempdir()) / "shuying_ai" / "video_copywriting_results",
        ]
    )
    seen = set()
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            resolved = candidate
        key = str(resolved).casefold() if os.name == "nt" else str(resolved)
        if key in seen:
            continue
        seen.add(key)
        if create:
            try:
                result_filesystem_path(resolved).mkdir(parents=True, exist_ok=True)
            except OSError:
                continue
        if create or result_filesystem_path(resolved).exists():
            yield result_filesystem_path(resolved)


def get_video_copywriting_result_root(base_dir=None, create=True) -> Path:
    for root in iter_video_copywriting_result_roots(base_dir=base_dir, create=create):
        return root
    fallback = Path(tempfile.gettempdir()) / "shuying_ai" / "video_copywriting_results"
    if create:
        result_filesystem_path(fallback).mkdir(parents=True, exist_ok=True)
    return result_filesystem_path(fallback)


def build_video_copywriting_result_dir(base_dir, video_path, task_id, stamp=None) -> Path:
    root = get_video_copywriting_result_root(base_dir=base_dir, create=True)
    stamp = str(stamp or datetime.now().strftime("%Y%m%d_%H%M%S"))
    task = safe_video_copywriting_task_id(task_id)
    stem = safe_video_copywriting_video_stem(video_path)
    digest = video_copywriting_video_digest(video_path, task)
    return result_filesystem_path(root / f"{stamp}_{stem}_{digest}_task_{task}")
