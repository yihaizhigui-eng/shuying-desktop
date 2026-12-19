# -*- coding: utf-8 -*-
"""Subtitle OCR audio transcript extraction helpers."""

from __future__ import annotations

from . import runtime_audio_config as _cfg
from .runtime_audio_config import (
    append_subocr_acceleration_args,
    build_subocr_runner_command,
    format_subocr_acceleration_diagnostic,
    describe_asr_command_backend,
    get_asr_command_model,
    get_asr_model_identity,
    get_asr_model_label,
    get_ffmpeg_path,
    get_ffmpeg_worker_threads,
    get_subocr_dir,
    get_subocr_runner_path,
    get_whisper_cpp_executable,
    get_whisper_model_path,
    redact_ai_secret,
)
from .runtime_audio_extract import extract_subtitle_audio_transcript
from .runtime_audio_focus import build_subtitle_audio_focus_filter
from .runtime_audio_process import (
    run_subtitle_aux_process,
    schedule_subtitle_audio_realtime_progress,
    schedule_subtitle_status_from_worker,
)

BASE_DIR = _cfg.BASE_DIR
WHISPER_CHINESE_PROMPT = _cfg.WHISPER_CHINESE_PROMPT


def configure_subtitle_runtime_audio_dependencies(**deps):
    global BASE_DIR, WHISPER_CHINESE_PROMPT
    _cfg.configure_subtitle_runtime_audio_dependencies(**deps)
    BASE_DIR = _cfg.BASE_DIR
    WHISPER_CHINESE_PROMPT = _cfg.WHISPER_CHINESE_PROMPT


class SubtitleRuntimeAudioMixin:
    schedule_subtitle_status_from_worker = schedule_subtitle_status_from_worker
    run_subtitle_aux_process = run_subtitle_aux_process
    schedule_subtitle_audio_realtime_progress = schedule_subtitle_audio_realtime_progress
    build_subtitle_audio_focus_filter = build_subtitle_audio_focus_filter
    extract_subtitle_audio_transcript = extract_subtitle_audio_transcript


__all__ = [
    "BASE_DIR",
    "WHISPER_CHINESE_PROMPT",
    "SubtitleRuntimeAudioMixin",
    "append_subocr_acceleration_args",
    "build_subocr_runner_command",
    "configure_subtitle_runtime_audio_dependencies",
    "describe_asr_command_backend",
    "format_subocr_acceleration_diagnostic",
    "get_asr_command_model",
    "get_asr_model_identity",
    "get_asr_model_label",
    "get_ffmpeg_path",
    "get_ffmpeg_worker_threads",
    "get_subocr_dir",
    "get_subocr_runner_path",
    "get_whisper_cpp_executable",
    "get_whisper_model_path",
    "redact_ai_secret",
]
