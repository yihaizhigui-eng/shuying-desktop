# -*- coding: utf-8 -*-
"""Media executable and model resource paths."""

from __future__ import annotations

import os

from shuying_app.app.app_config import BASE_DIR
from shuying_app.app.runtime_state import VENDOR_DIRS
from shuying_app.services.humanizer_runtime import get_extra_resources_dir
from shuying_app.workers import asr_runtime as modular_asr_runtime

def get_subocr_dir():
    return modular_asr_runtime.get_subocr_dir(get_extra_resources_dir(), BASE_DIR)


def get_ffmpeg_path():
    return modular_asr_runtime.get_ffmpeg_path(get_extra_resources_dir(), BASE_DIR)


def get_ffprobe_path():
    return modular_asr_runtime.get_ffprobe_path(get_ffmpeg_path(), get_extra_resources_dir(), BASE_DIR)


def get_faster_whisper_model_path():
    return modular_asr_runtime.get_faster_whisper_model_path(VENDOR_DIRS, BASE_DIR, get_extra_resources_dir())


def _is_local_model_dir(path):
    return modular_asr_runtime.is_local_model_dir(path)


def get_funasr_model_base_dirs():
    return modular_asr_runtime.get_funasr_model_base_dirs(VENDOR_DIRS, BASE_DIR, get_extra_resources_dir())


def find_funasr_model_dir(names):
    return modular_asr_runtime.find_funasr_model_dir(get_funasr_model_base_dirs(), names)


def get_funasr_model_path():
    return find_funasr_model_dir((
        "paraformer-zh",
        "speech_paraformer-large_asr_nat-zh-cn-16k-common-vocab8404-pytorch",
        "damo_speech_paraformer-large_asr_nat-zh-cn-16k-common-vocab8404-pytorch",
    ))


def get_funasr_vad_model_path():
    return find_funasr_model_dir((
        "fsmn-vad",
        "speech_fsmn_vad_zh-cn-16k-common-pytorch",
        "damo_speech_fsmn_vad_zh-cn-16k-common-pytorch",
    ))


def get_funasr_punc_model_path():
    return find_funasr_model_dir((
        "ct-punc",
        "punc_ct-transformer_zh-cn-common-vocab272727-pytorch",
        "damo_punc_ct-transformer_zh-cn-common-vocab272727-pytorch",
    ))


def get_whisper_resource_dir():
    return modular_asr_runtime.get_whisper_resource_dir(VENDOR_DIRS, BASE_DIR, get_extra_resources_dir())


def get_whisper_cpp_executable():
    return modular_asr_runtime.get_whisper_cpp_executable(get_whisper_resource_dir(), os.name)


def get_whisper_model_path():
    return modular_asr_runtime.get_whisper_model_path(get_whisper_resource_dir())


def get_whisper_cpu_fallback_model_path():
    return modular_asr_runtime.get_whisper_cpu_fallback_model_path(get_whisper_resource_dir())
