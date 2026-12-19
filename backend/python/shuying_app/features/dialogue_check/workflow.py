# -*- coding: utf-8 -*-
"""Dialogue check task workflow, OCR/ASR extraction, and result saving."""

from __future__ import annotations

from pathlib import Path

from shuying_app.features.dialogue_check.workflow_product import (
    DialogueCheckWorkflowProductMixin,
    configure_dialogue_workflow_product_dependencies,
)
from shuying_app.features.dialogue_check.workflow_task import (
    DialogueCheckWorkflowTaskMixin,
    configure_dialogue_workflow_task_dependencies,
)
from shuying_app.features.dialogue_check.workflow_video_ocr import (
    DialogueCheckWorkflowVideoOcrMixin,
    configure_dialogue_workflow_video_ocr_dependencies,
)
from shuying_app.features.dialogue_check.workflow_audio_asr import (
    DialogueCheckWorkflowAudioAsrMixin,
    configure_dialogue_workflow_audio_asr_dependencies,
)

_deps = {}
BASE_DIR = Path.cwd()


def configure_dialogue_check_workflow_dependencies(**deps):
    global BASE_DIR
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    configure_dialogue_workflow_product_dependencies(**deps)
    configure_dialogue_workflow_task_dependencies(**deps)
    configure_dialogue_workflow_video_ocr_dependencies(**deps)
    configure_dialogue_workflow_audio_asr_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"dialogue check workflow dependency not configured: {name}")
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


class DialogueCheckWorkflowMixin(
    DialogueCheckWorkflowAudioAsrMixin,
    DialogueCheckWorkflowVideoOcrMixin,
    DialogueCheckWorkflowTaskMixin,
    DialogueCheckWorkflowProductMixin,
):
    pass
