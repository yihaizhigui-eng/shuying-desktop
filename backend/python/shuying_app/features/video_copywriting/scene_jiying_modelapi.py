# -*- coding: utf-8 -*-
"""Jiying model API scene-detection integration."""

from __future__ import annotations

from . import scene_jiying_modelapi_config as _cfg
from .scene_jiying_modelapi_config import (
    add_runtime_dll_directory,
    get_ffmpeg_path,
    get_video_copywriting_plugin_resource_plan,
    iter_ffmpeg_video_input_commands,
)
from .scene_jiying_modelapi_runtime import (
    get_jiying_modelapi_unhealthy_reason,
    get_jiying_modelapi_python,
    get_jiying_modelapi_root,
    is_jiying_modelapi_temporarily_unhealthy,
    mark_jiying_modelapi_temporarily_unhealthy,
    prepare_jiying_modelapi_input_path,
    run_jiying_modelapi_request,
    should_use_jiying_modelapi,
)
from .scene_jiying_modelapi_scenes import (
    build_video_copywriting_scenes_from_cut_points,
    detect_video_copywriting_scenes,
    detect_video_copywriting_scenes_with_jiying_modelapi,
    should_enhance_video_copywriting_scenes,
)

BASE_DIR = _cfg.BASE_DIR
VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES = _cfg.VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES
VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES = _cfg.VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES
VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW = _cfg.VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW
VIDEO_HWACCEL_DIRS = _cfg.VIDEO_HWACCEL_DIRS


def configure_video_copywriting_scene_jiying_modelapi_dependencies(**deps):
    global BASE_DIR, VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES, VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES, VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW, VIDEO_HWACCEL_DIRS
    _cfg.configure_video_copywriting_scene_jiying_modelapi_dependencies(**deps)
    BASE_DIR = _cfg.BASE_DIR
    VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES = _cfg.VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES
    VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES = _cfg.VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES
    VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW = _cfg.VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW
    VIDEO_HWACCEL_DIRS = _cfg.VIDEO_HWACCEL_DIRS


class VideoCopywritingSceneJiyingModelapiMixin:
    get_jiying_modelapi_root = get_jiying_modelapi_root
    get_jiying_modelapi_python = get_jiying_modelapi_python
    should_use_jiying_modelapi = should_use_jiying_modelapi
    mark_jiying_modelapi_temporarily_unhealthy = mark_jiying_modelapi_temporarily_unhealthy
    is_jiying_modelapi_temporarily_unhealthy = is_jiying_modelapi_temporarily_unhealthy
    get_jiying_modelapi_unhealthy_reason = get_jiying_modelapi_unhealthy_reason
    prepare_jiying_modelapi_input_path = prepare_jiying_modelapi_input_path
    run_jiying_modelapi_request = run_jiying_modelapi_request
    detect_video_copywriting_scenes_with_jiying_modelapi = detect_video_copywriting_scenes_with_jiying_modelapi
    detect_video_copywriting_scenes = detect_video_copywriting_scenes
    should_enhance_video_copywriting_scenes = should_enhance_video_copywriting_scenes
    build_video_copywriting_scenes_from_cut_points = build_video_copywriting_scenes_from_cut_points


__all__ = [
    "BASE_DIR",
    "VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES",
    "VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES",
    "VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW",
    "VIDEO_HWACCEL_DIRS",
    "VideoCopywritingSceneJiyingModelapiMixin",
    "add_runtime_dll_directory",
    "configure_video_copywriting_scene_jiying_modelapi_dependencies",
    "get_ffmpeg_path",
    "get_jiying_modelapi_unhealthy_reason",
    "get_video_copywriting_plugin_resource_plan",
    "iter_ffmpeg_video_input_commands",
]
