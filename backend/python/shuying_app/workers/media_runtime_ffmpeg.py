# -*- coding: utf-8 -*-
"""FFmpeg thread and hardware acceleration helpers."""

from __future__ import annotations

import os
from pathlib import Path

from shuying_app.workers import resource_planner as modular_resource_planner

from .media_runtime_paths import get_ffmpeg_path

def get_ffmpeg_worker_threads(limit=8):
    return modular_resource_planner.get_ffmpeg_worker_threads(limit)


FFMPEG_HWACCEL_CACHE = modular_resource_planner.FFMPEG_HWACCEL_CACHE

def get_ffmpeg_available_hwaccels(ffmpeg=None):
    ffmpeg = Path(ffmpeg).resolve() if ffmpeg else get_ffmpeg_path()
    return modular_resource_planner.get_ffmpeg_available_hwaccels(ffmpeg, FFMPEG_HWACCEL_CACHE)


def get_ffmpeg_hwaccel_attempt_args(ffmpeg=None):
    ffmpeg = Path(ffmpeg).resolve() if ffmpeg else get_ffmpeg_path()
    return modular_resource_planner.get_ffmpeg_hwaccel_attempt_args(ffmpeg, FFMPEG_HWACCEL_CACHE)


def get_ffmpeg_decode_attempts(ffmpeg=None, thread_limit=8):
    ffmpeg = Path(ffmpeg).resolve() if ffmpeg else get_ffmpeg_path()
    return modular_resource_planner.get_ffmpeg_decode_attempts(ffmpeg, thread_limit=thread_limit, cache=FFMPEG_HWACCEL_CACHE)


def get_ffmpeg_acceleration_label(ffmpeg=None):
    mode = os.environ.get("SHUYING_FFMPEG_HWACCEL", "auto").strip().lower()
    threads = get_ffmpeg_worker_threads()
    if mode in {"0", "false", "off", "none", "cpu", "disable", "disabled"}:
        return f"CPU 多线程解码（{threads} 线程）"
    available = get_ffmpeg_available_hwaccels(ffmpeg)
    preferred = [args[-1] for args in get_ffmpeg_hwaccel_attempt_args(ffmpeg) if args and args[-1] != "auto"]
    if preferred:
        return f"GPU 硬解优先（{', '.join(preferred)}，必要时使用 CPU {threads} 线程）"
    if available:
        return f"FFmpeg 自动硬解优先（可用：{', '.join(sorted(available))}，必要时使用 CPU {threads} 线程）"
    return f"FFmpeg 自动硬解优先（必要时使用 CPU {threads} 线程）"


def build_ffmpeg_video_input_command(ffmpeg, source, prefix_args=None, thread_limit=8):
    return modular_resource_planner.build_ffmpeg_video_input_command(
        ffmpeg,
        source,
        get_ffmpeg_decode_attempts(ffmpeg, thread_limit=thread_limit),
        prefix_args=prefix_args,
    )


def iter_ffmpeg_video_input_commands(ffmpeg, source, prefix_args=None, thread_limit=8):
    yield from modular_resource_planner.iter_ffmpeg_video_input_commands(
        ffmpeg,
        source,
        get_ffmpeg_decode_attempts(ffmpeg, thread_limit=thread_limit),
        prefix_args=prefix_args,
    )
