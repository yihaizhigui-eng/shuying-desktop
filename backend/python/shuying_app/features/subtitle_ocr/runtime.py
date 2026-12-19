# -*- coding: utf-8 -*-
"""Subtitle OCR runtime, worker process handling, and automatic dialogue marking."""

from __future__ import annotations

from pathlib import Path

from shuying_app.features.subtitle_ocr.runtime_ocr_process import (
    SubtitleRuntimeOcrProcessMixin,
    configure_subtitle_runtime_ocr_process_dependencies,
)
from shuying_app.features.subtitle_ocr.runtime_batch import (
    SubtitleRuntimeBatchMixin,
    configure_subtitle_runtime_batch_dependencies,
)
from shuying_app.features.subtitle_ocr.runtime_correction import (
    SubtitleRuntimeCorrectionMixin,
    configure_subtitle_runtime_correction_dependencies,
)
from shuying_app.features.subtitle_ocr.runtime_dialogue_after_ocr import (
    SubtitleRuntimeDialogueAfterOcrMixin,
    configure_subtitle_runtime_dialogue_after_ocr_dependencies,
)
from shuying_app.features.subtitle_ocr.runtime_audio import (
    SubtitleRuntimeAudioMixin,
    configure_subtitle_runtime_audio_dependencies,
)
from shuying_app.features.subtitle_ocr.runtime_export_dialogs import (
    SubtitleRuntimeExportDialogsMixin,
    configure_subtitle_runtime_export_dialogs_dependencies,
)

_deps = {}
BASE_DIR = Path.cwd()
WHISPER_CHINESE_PROMPT = ""


def configure_subtitle_runtime_dependencies(**deps):
    global BASE_DIR, WHISPER_CHINESE_PROMPT
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    WHISPER_CHINESE_PROMPT = deps.get("WHISPER_CHINESE_PROMPT", WHISPER_CHINESE_PROMPT)
    configure_subtitle_runtime_ocr_process_dependencies(**deps)
    configure_subtitle_runtime_batch_dependencies(**deps)
    configure_subtitle_runtime_correction_dependencies(**deps)
    configure_subtitle_runtime_dialogue_after_ocr_dependencies(**deps)
    configure_subtitle_runtime_audio_dependencies(**deps)
    configure_subtitle_runtime_export_dialogs_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle OCR runtime dependency not configured: {name}")
    return value


def append_subocr_acceleration_args(*args, **kwargs):
    return _dep("append_subocr_acceleration_args")(*args, **kwargs)


def build_subocr_runner_command(*args, **kwargs):
    return _dep("build_subocr_runner_command")(*args, **kwargs)


def format_subocr_acceleration_diagnostic(*args, **kwargs):
    return _dep("format_subocr_acceleration_diagnostic")(*args, **kwargs)


def get_asr_model_identity(*args, **kwargs):
    return _dep("get_asr_model_identity")(*args, **kwargs)


def get_asr_model_label(*args, **kwargs):
    return _dep("get_asr_model_label")(*args, **kwargs)


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_ffmpeg_worker_threads(*args, **kwargs):
    return _dep("get_ffmpeg_worker_threads")(*args, **kwargs)


def get_subocr_dir(*args, **kwargs):
    return _dep("get_subocr_dir")(*args, **kwargs)


def get_subocr_runner_path(*args, **kwargs):
    return _dep("get_subocr_runner_path")(*args, **kwargs)


def get_whisper_cpp_executable(*args, **kwargs):
    return _dep("get_whisper_cpp_executable")(*args, **kwargs)


def get_whisper_model_path(*args, **kwargs):
    return _dep("get_whisper_model_path")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class SubtitleRuntimeMixin(
    SubtitleRuntimeExportDialogsMixin,
    SubtitleRuntimeDialogueAfterOcrMixin,
    SubtitleRuntimeAudioMixin,
    SubtitleRuntimeCorrectionMixin,
    SubtitleRuntimeBatchMixin,
    SubtitleRuntimeOcrProcessMixin,
):
    pass
