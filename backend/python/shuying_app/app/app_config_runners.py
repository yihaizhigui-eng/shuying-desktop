# -*- coding: utf-8 -*-
"""Embedded runner flags and runner script paths."""

from __future__ import annotations

from .app_config_paths import BASE_DIR
from shuying_app.config import paths as modular_paths

SUBOCR_RUNNER_FLAG = "--shuying-subocr-runner"
FUNASR_RUNNER_FLAG = "--shuying-funasr-runner"
FAST_ASR_RUNNER_FLAG = "--shuying-fast-asr-runner"
FUNASR_RUNNER_PATH = modular_paths.first_existing_path(
    BASE_DIR / "funasr_runner.py",
    BASE_DIR / "funasr_runner.pyc",
    modular_paths.bundle_dir() / "funasr_runner.py",
    modular_paths.bundle_dir() / "funasr_runner.pyc",
    default=BASE_DIR / "funasr_runner.py",
)
FAST_ASR_RUNNER_PATH = modular_paths.first_existing_path(
    BASE_DIR / "faster_whisper_runner.py",
    BASE_DIR / "faster_whisper_runner.pyc",
    modular_paths.bundle_dir() / "faster_whisper_runner.py",
    modular_paths.bundle_dir() / "faster_whisper_runner.pyc",
    default=BASE_DIR / "faster_whisper_runner.py",
)
