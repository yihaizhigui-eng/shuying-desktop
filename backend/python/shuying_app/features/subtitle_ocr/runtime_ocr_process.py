# -*- coding: utf-8 -*-
"""Subtitle OCR process startup, stdout draining, and event handling."""

from __future__ import annotations

from .runtime_ocr_process_config import (
    WHISPER_CHINESE_PROMPT,
    _dep,
    append_subocr_acceleration_args,
    build_subocr_runner_command,
    configure_subtitle_runtime_ocr_process_dependencies,
    format_subocr_acceleration_diagnostic,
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
from .runtime_ocr_process_events import SubtitleRuntimeOcrProcessEventsMixin
from .runtime_ocr_process_queue import SubtitleRuntimeOcrProcessQueueMixin
from .runtime_ocr_process_start import SubtitleRuntimeOcrProcessStartMixin


class SubtitleRuntimeOcrProcessMixin(
    SubtitleRuntimeOcrProcessStartMixin,
    SubtitleRuntimeOcrProcessQueueMixin,
    SubtitleRuntimeOcrProcessEventsMixin,
):
    pass


__all__ = [
    "SubtitleRuntimeOcrProcessMixin",
    "configure_subtitle_runtime_ocr_process_dependencies",
]
