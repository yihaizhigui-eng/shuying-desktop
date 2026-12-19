# -*- coding: utf-8 -*-
"""TransNetV2 model runtime and detection."""

from __future__ import annotations

from .scene_hwaccel_transnet_config import (
    BASE_DIR,
    VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES,
    VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES,
    VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW,
    VIDEO_HWACCEL_DIRS,
    _dep,
    add_runtime_dll_directory,
    configure_scene_hwaccel_transnet_runtime_dependencies,
    get_ffmpeg_path,
    get_video_copywriting_plugin_resource_plan,
    iter_ffmpeg_video_input_commands,
)
from .scene_hwaccel_transnet_detect import VideoCopywritingSceneHwaccelTransnetDetectMixin
from .scene_hwaccel_transnet_model import VideoCopywritingSceneHwaccelTransnetModelMixin
from .scene_hwaccel_transnet_patch import VideoCopywritingSceneHwaccelTransnetPatchMixin


class VideoCopywritingSceneHwaccelTransnetRuntimeMixin(
    VideoCopywritingSceneHwaccelTransnetModelMixin,
    VideoCopywritingSceneHwaccelTransnetPatchMixin,
    VideoCopywritingSceneHwaccelTransnetDetectMixin,
):
    pass


__all__ = [
    "VideoCopywritingSceneHwaccelTransnetRuntimeMixin",
    "configure_scene_hwaccel_transnet_runtime_dependencies",
]
