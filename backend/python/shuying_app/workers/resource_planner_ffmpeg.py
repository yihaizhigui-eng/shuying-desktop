# -*- coding: utf-8 -*-
"""FFmpeg hardware-acceleration capability helpers."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from .resource_planner_resources import get_ffmpeg_worker_threads, get_windows_ffmpeg_hwaccel_order

FFMPEG_HWACCEL_CACHE = {}


def get_ffmpeg_available_hwaccels(ffmpeg, cache=FFMPEG_HWACCEL_CACHE):
    if not ffmpeg:
        return set()
    ffmpeg = Path(ffmpeg).resolve()
    cache_key = str(ffmpeg)
    if cache_key in cache:
        return set(cache[cache_key])
    available = set()
    try:
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        result = subprocess.run(
            [str(ffmpeg), "-hide_banner", "-hwaccels"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
            timeout=8,
        )
        output = (result.stdout or "") + "\n" + (result.stderr or "")
        known = {"cuda", "d3d11va", "d3d12va", "dxva2", "qsv", "amf", "vulkan", "opencl", "videotoolbox", "vaapi"}
        for raw in output.splitlines():
            item = raw.strip().lower()
            if item in known:
                available.add(item)
    except Exception:
        available = set()
    cache[cache_key] = tuple(sorted(available))
    return available


def _probe_gpu_hardware_profile():
    try:
        from shuying_app.workers import asr_runtime

        return dict(asr_runtime.probe_gpu_hardware_profile() or {})
    except Exception:
        return {}


def _windows_preferred_hwaccels_for_profile(profile):
    return get_windows_ffmpeg_hwaccel_order(profile)


def get_ffmpeg_hwaccel_attempt_args(ffmpeg=None, cache=FFMPEG_HWACCEL_CACHE):
    mode = os.environ.get("SHUYING_FFMPEG_HWACCEL", "auto").strip().lower()
    if mode in {"0", "false", "off", "none", "cpu", "disable", "disabled"}:
        return []
    explicit_modes = {"cuda", "d3d11va", "d3d12va", "dxva2", "qsv", "amf", "vulkan", "opencl", "videotoolbox", "vaapi"}
    if mode in explicit_modes:
        return [["-hwaccel", mode], ["-hwaccel", "auto"]]
    available = get_ffmpeg_available_hwaccels(ffmpeg, cache)
    if os.name == "nt":
        preferred = _windows_preferred_hwaccels_for_profile(_probe_gpu_hardware_profile())
    elif sys.platform == "darwin":
        preferred = ("videotoolbox",)
    else:
        preferred = ("cuda", "vaapi", "qsv", "vulkan")
    attempts = [["-hwaccel", item] for item in preferred if item in available]
    attempts.append(["-hwaccel", "auto"])
    unique = []
    seen = set()
    for args in attempts:
        key = tuple(args)
        if key in seen:
            continue
        seen.add(key)
        unique.append(args)
    return unique


def get_ffmpeg_decode_attempts(ffmpeg=None, thread_limit=8, cache=FFMPEG_HWACCEL_CACHE):
    thread_args = ["-threads", str(get_ffmpeg_worker_threads(thread_limit))]
    attempts = []
    for hw_args in get_ffmpeg_hwaccel_attempt_args(ffmpeg, cache):
        if hw_args:
            attempts.append(hw_args + thread_args)
    attempts.append(thread_args)
    unique = []
    seen = set()
    for args in attempts:
        key = tuple(args)
        if key in seen:
            continue
        seen.add(key)
        unique.append(args)
    return unique


def build_ffmpeg_video_input_command(ffmpeg, source, decode_attempts, prefix_args=None):
    return [
        str(ffmpeg),
        *(prefix_args or []),
        *decode_attempts[0],
        "-i",
        source,
    ]


def iter_ffmpeg_video_input_commands(ffmpeg, source, decode_attempts, prefix_args=None):
    for decode_args in decode_attempts:
        yield [
            str(ffmpeg),
            *(prefix_args or []),
            *decode_args,
            "-i",
            source,
        ]
