# -*- coding: utf-8 -*-
"""Dependency bridge for dialogue check workflow tasks."""

from __future__ import annotations

from pathlib import Path

_deps = {}
BASE_DIR = Path.cwd()


def configure_dialogue_workflow_task_dependencies(**deps):
    global BASE_DIR
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)


def dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"dialogue check workflow dependency not configured: {name}")
    return value


def append_subocr_acceleration_args(*args, **kwargs):
    return dep("append_subocr_acceleration_args")(*args, **kwargs)


def build_subocr_runner_command(*args, **kwargs):
    return dep("build_subocr_runner_command")(*args, **kwargs)


def format_subocr_acceleration_diagnostic(*args, **kwargs):
    return dep("format_subocr_acceleration_diagnostic")(*args, **kwargs)


def get_asr_model_identity(*args, **kwargs):
    return dep("get_asr_model_identity")(*args, **kwargs)


def get_asr_model_label(*args, **kwargs):
    return dep("get_asr_model_label")(*args, **kwargs)


def get_ffmpeg_path(*args, **kwargs):
    return dep("get_ffmpeg_path")(*args, **kwargs)


def get_ffmpeg_worker_threads(*args, **kwargs):
    return dep("get_ffmpeg_worker_threads")(*args, **kwargs)


def get_subocr_dir(*args, **kwargs):
    return dep("get_subocr_dir")(*args, **kwargs)


def get_subocr_runner_path(*args, **kwargs):
    return dep("get_subocr_runner_path")(*args, **kwargs)


def get_whisper_cpp_executable(*args, **kwargs):
    return dep("get_whisper_cpp_executable")(*args, **kwargs)


def get_whisper_model_path(*args, **kwargs):
    return dep("get_whisper_model_path")(*args, **kwargs)
