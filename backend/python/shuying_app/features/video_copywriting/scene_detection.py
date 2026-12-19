# -*- coding: utf-8 -*-
"""Video copywriting scene detection, TransNetV2 integration, and clip range slicing."""

from __future__ import annotations

from pathlib import Path

from shuying_app.features.video_copywriting.scene_jiying_modelapi import (
    VideoCopywritingSceneJiyingModelapiMixin,
    configure_video_copywriting_scene_jiying_modelapi_dependencies,
)
from shuying_app.features.video_copywriting.scene_hwaccel_transnet import (
    VideoCopywritingSceneHwaccelTransnetMixin,
    configure_video_copywriting_scene_hwaccel_transnet_dependencies,
)
from shuying_app.features.video_copywriting.scene_fallback_detectors import (
    VideoCopywritingSceneFallbackDetectorsMixin,
    configure_video_copywriting_scene_fallback_detectors_dependencies,
)
from shuying_app.features.video_copywriting.scene_ranges import (
    VideoCopywritingSceneRangesMixin,
    configure_video_copywriting_scene_ranges_dependencies,
)

_deps = {}
BASE_DIR = Path(".")
VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES = ()
VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES = ()
VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW = 100
VIDEO_HWACCEL_DIRS = ()


def configure_video_copywriting_scene_detection_dependencies(**deps):
    global BASE_DIR, VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES, VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES, VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW, VIDEO_HWACCEL_DIRS
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES = deps.get("VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES", VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES)
    VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES = deps.get("VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES", VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES)
    VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW = deps.get("VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW", VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW)
    VIDEO_HWACCEL_DIRS = deps.get("VIDEO_HWACCEL_DIRS", VIDEO_HWACCEL_DIRS)
    configure_video_copywriting_scene_jiying_modelapi_dependencies(**deps)
    configure_video_copywriting_scene_hwaccel_transnet_dependencies(**deps)
    configure_video_copywriting_scene_fallback_detectors_dependencies(**deps)
    configure_video_copywriting_scene_ranges_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting scene detection dependency not configured: {name}")
    return value


def add_runtime_dll_directory(*args, **kwargs):
    return _dep("add_runtime_dll_directory")(*args, **kwargs)


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_video_copywriting_plugin_resource_plan(*args, **kwargs):
    return _dep("get_video_copywriting_plugin_resource_plan")(*args, **kwargs)


def iter_ffmpeg_video_input_commands(*args, **kwargs):
    return _dep("iter_ffmpeg_video_input_commands")(*args, **kwargs)


class VideoCopywritingSceneDetectionMixin(
    VideoCopywritingSceneRangesMixin,
    VideoCopywritingSceneFallbackDetectorsMixin,
    VideoCopywritingSceneHwaccelTransnetMixin,
    VideoCopywritingSceneJiyingModelapiMixin,
):
    pass
