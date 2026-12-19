# -*- coding: utf-8 -*-
"""Hardware-accelerated TransNet sequence detector."""

from __future__ import annotations

import ctypes
import hashlib
import json
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

_deps = {}
BASE_DIR = Path(".")
VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES = ()
VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES = ()
VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW = 100
VIDEO_HWACCEL_DIRS = ()


def configure_scene_hwaccel_sequence_dependencies(**deps):
    global BASE_DIR, VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES, VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES, VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW, VIDEO_HWACCEL_DIRS
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES = deps.get("VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES", VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES)
    VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES = deps.get("VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES", VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES)
    VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW = deps.get("VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW", VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW)
    VIDEO_HWACCEL_DIRS = deps.get("VIDEO_HWACCEL_DIRS", VIDEO_HWACCEL_DIRS)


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


class VideoCopywritingSceneHwaccelSequenceMixin:
    def run_video_copywriting_transnetv2_sequence_detector(self, session, input_name, output_name, input_type, small_frames, frame_indices, fps):
        import numpy as np

        if len(small_frames) < 2 or fps <= 0:
            return []
        window_size = VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW
        request_outputs = [output_name] if output_name else None
        batch = []
        batch_times = []
        for start in range(0, len(small_frames), 50):
            window = small_frames[start : start + window_size]
            times = frame_indices[start : start + window_size]
            if len(window) < window_size:
                pad_count = window_size - len(window)
                pad_frame = window[-1]
                pad_time = times[-1]
                window = [*window, *([pad_frame] * pad_count)]
                times = [*times, *([pad_time] * pad_count)]
            batch.append(np.stack(window, axis=0))
            batch_times.append(np.asarray(times, dtype=np.int64))
        if not batch:
            return []
        pixels = np.stack(batch, axis=0)
        if "float16" in input_type:
            pixels = pixels.astype(np.float16, copy=False)
        elif "float" in input_type:
            pixels = pixels.astype(np.float32, copy=False)
        elif "uint8" in input_type:
            pixels = np.clip(pixels, 0, 255).astype(np.uint8, copy=False)
        input_shape = []
        try:
            input_shape = list(session.get_inputs()[0].shape or [])
        except Exception:
            input_shape = []
        fixed_batch = None
        if input_shape:
            try:
                fixed_batch = int(input_shape[0])
            except (TypeError, ValueError):
                fixed_batch = None
        if fixed_batch == 1 and pixels.shape[0] > 1:
            pred_parts = [
                np.asarray(session.run(request_outputs, {input_name: pixels[index : index + 1]})[0])
                for index in range(pixels.shape[0])
            ]
            pred = np.concatenate(pred_parts, axis=0)
        else:
            pred = session.run(request_outputs, {input_name: pixels})[0]
        pred = np.asarray(pred)
        if pred.ndim == 2:
            pred = np.expand_dims(pred, axis=-1)
        cut_points = []
        previous_active = 0
        for batch_index in range(min(pred.shape[0], len(batch_times))):
            values = pred[batch_index, 25:75, 0]
            times = batch_times[batch_index][25:75]
            for score, frame_index in zip(values, times):
                active = 1 if float(score) > 0.45 else 0
                if previous_active == 0 and active == 1 and frame_index > 0:
                    cut_points.append(float(frame_index) / float(fps))
                previous_active = active
        return cut_points
