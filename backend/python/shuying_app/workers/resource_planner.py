# -*- coding: utf-8 -*-
"""Runtime resource planning and FFmpeg capability helpers."""

from __future__ import annotations

from .resource_planner_ffmpeg import (
    FFMPEG_HWACCEL_CACHE,
    build_ffmpeg_video_input_command,
    get_ffmpeg_available_hwaccels,
    get_ffmpeg_decode_attempts,
    get_ffmpeg_hwaccel_attempt_args,
    iter_ffmpeg_video_input_commands,
)
from .resource_planner_resources import (
    _env_positive_int,
    _resource_pressure_penalty,
    classify_cpu_tier,
    classify_cpu_vendor,
    classify_video_gpu_tier,
    classify_video_gpu_vendor,
    get_ffmpeg_worker_threads,
    get_video_performance_mode,
    get_video_recognition_execution_policy,
    get_video_recognition_hardware_plan,
    get_video_target_utilization,
    get_windows_ffmpeg_hwaccel_order,
    probe_cpu_hardware_profile,
    get_system_memory_gb,
    get_system_memory_info,
    get_video_clip_prepare_workers,
    get_video_copywriting_ai_fallback_workers,
    get_video_copywriting_bucket_upload_workers,
    get_video_copywriting_story_bucket_video_pipeline_plan,
    get_video_frame_batch_extract_size,
    get_video_frame_extract_workers,
    get_whisper_worker_threads,
)


__all__ = [
    "FFMPEG_HWACCEL_CACHE",
    "_env_positive_int",
    "_resource_pressure_penalty",
    "build_ffmpeg_video_input_command",
    "classify_cpu_tier",
    "classify_cpu_vendor",
    "classify_video_gpu_tier",
    "classify_video_gpu_vendor",
    "get_ffmpeg_available_hwaccels",
    "get_ffmpeg_decode_attempts",
    "get_ffmpeg_hwaccel_attempt_args",
    "get_ffmpeg_worker_threads",
    "get_video_performance_mode",
    "get_video_recognition_execution_policy",
    "get_video_recognition_hardware_plan",
    "get_video_target_utilization",
    "get_windows_ffmpeg_hwaccel_order",
    "probe_cpu_hardware_profile",
    "get_system_memory_gb",
    "get_system_memory_info",
    "get_video_clip_prepare_workers",
    "get_video_copywriting_ai_fallback_workers",
    "get_video_copywriting_bucket_upload_workers",
    "get_video_copywriting_story_bucket_video_pipeline_plan",
    "get_video_frame_batch_extract_size",
    "get_video_frame_extract_workers",
    "get_whisper_worker_threads",
    "iter_ffmpeg_video_input_commands",
]
