# -*- coding: utf-8 -*-
"""Video copywriting runtime diagnostics, dependency self-checks, and media probing."""

from __future__ import annotations

from pathlib import Path

from shuying_app.features.video_copywriting.runtime_frames import (
    VideoCopywritingRuntimeFramesMixin,
)
from shuying_app.features.video_copywriting.runtime_hardware import (
    VideoCopywritingRuntimeHardwareMixin,
    configure_runtime_hardware_dependencies,
)
from shuying_app.features.video_copywriting.runtime_quality_selftest import (
    VideoCopywritingRuntimeQualitySelfTestMixin,
    configure_runtime_quality_selftest_dependencies,
)
from shuying_app.features.video_copywriting.runtime_dependency_install import (
    VideoCopywritingRuntimeDependencyInstallMixin,
    configure_runtime_dependency_install_dependencies,
)
from shuying_app.features.video_copywriting.runtime_media_probe import (
    VideoCopywritingRuntimeMediaProbeMixin,
    configure_runtime_media_probe_dependencies,
)

_deps = {}
LOCAL_SENSING_VERSION = ""
RUNTIME_DIR = Path(".")
SEMANTIC_VISION_VERSION = ""
SPEAKER_TRACK_VERSION = ""
VENDOR_DIR = Path(".")
VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION = ""
VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION = ""
VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = ""
VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = ""
VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION = ""
VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = ""
VIDEO_COPYWRITING_SCENE_CACHE_VERSION = ""
VIDEO_HWACCEL_DIRS = ()


def configure_video_copywriting_runtime_diagnostics_dependencies(**deps):
    global LOCAL_SENSING_VERSION, RUNTIME_DIR, SEMANTIC_VISION_VERSION, SPEAKER_TRACK_VERSION, VENDOR_DIR, VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION, VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION, VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION, VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION, VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION, VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE, VIDEO_COPYWRITING_SCENE_CACHE_VERSION, VIDEO_HWACCEL_DIRS
    _deps.update(deps)
    LOCAL_SENSING_VERSION = deps.get("LOCAL_SENSING_VERSION", LOCAL_SENSING_VERSION)
    RUNTIME_DIR = deps.get("RUNTIME_DIR", RUNTIME_DIR)
    SEMANTIC_VISION_VERSION = deps.get("SEMANTIC_VISION_VERSION", SEMANTIC_VISION_VERSION)
    SPEAKER_TRACK_VERSION = deps.get("SPEAKER_TRACK_VERSION", SPEAKER_TRACK_VERSION)
    VENDOR_DIR = deps.get("VENDOR_DIR", VENDOR_DIR)
    VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION", VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION)
    VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION", VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION)
    VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = deps.get("VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION", VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION)
    VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = deps.get("VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION", VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION)
    VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION", VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION)
    VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = deps.get("VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE", VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE)
    VIDEO_COPYWRITING_SCENE_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_SCENE_CACHE_VERSION", VIDEO_COPYWRITING_SCENE_CACHE_VERSION)
    VIDEO_HWACCEL_DIRS = deps.get("VIDEO_HWACCEL_DIRS", VIDEO_HWACCEL_DIRS)
    configure_runtime_hardware_dependencies(**deps)
    configure_runtime_quality_selftest_dependencies(**deps)
    configure_runtime_dependency_install_dependencies(**deps)
    configure_runtime_media_probe_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting runtime diagnostics dependency not configured: {name}")
    return value



def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_ffprobe_path(*args, **kwargs):
    return _dep("get_ffprobe_path")(*args, **kwargs)


def get_funasr_model_path(*args, **kwargs):
    return _dep("get_funasr_model_path")(*args, **kwargs)


def get_video_clip_prepare_workers(*args, **kwargs):
    return _dep("get_video_clip_prepare_workers")(*args, **kwargs)


def get_video_copywriting_plugin_resource_plan(*args, **kwargs):
    return _dep("get_video_copywriting_plugin_resource_plan")(*args, **kwargs)


def iter_ffmpeg_video_input_commands(*args, **kwargs):
    return _dep("iter_ffmpeg_video_input_commands")(*args, **kwargs)


class VideoCopywritingRuntimeDiagnosticsMixin(
    VideoCopywritingRuntimeMediaProbeMixin,
    VideoCopywritingRuntimeDependencyInstallMixin,
    VideoCopywritingRuntimeQualitySelfTestMixin,
    VideoCopywritingRuntimeHardwareMixin,
    VideoCopywritingRuntimeFramesMixin,
):
    pass
