# -*- coding: utf-8 -*-
"""Compatibility facade for video transcode runtime helpers."""

from __future__ import annotations

from .runtime_config import (
    VIDEO_TRANSCODE_EXTENSIONS,
    configure_video_transcode_runtime_dependencies,
    creation_flags as _creation_flags,
    get_ffmpeg_path,
    get_ffprobe_path,
)
from .runtime_ffmpeg import (
    build_reencode_args,
    build_reencode_attempts,
    build_stream_copy_args,
    convert_to_mp4,
    get_ffmpeg_available_video_encoders,
    run_ffmpeg_with_progress,
)
from .runtime_probe import (
    build_output_path,
    format_duration,
    format_file_size,
    probe_video,
    summarize_process_error,
)

__all__ = [
    "VIDEO_TRANSCODE_EXTENSIONS",
    "configure_video_transcode_runtime_dependencies",
    "get_ffmpeg_path",
    "get_ffprobe_path",
    "_creation_flags",
    "format_duration",
    "format_file_size",
    "summarize_process_error",
    "probe_video",
    "build_output_path",
    "build_stream_copy_args",
    "build_reencode_args",
    "build_reencode_attempts",
    "get_ffmpeg_available_video_encoders",
    "run_ffmpeg_with_progress",
    "convert_to_mp4",
]
