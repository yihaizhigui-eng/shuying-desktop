# -*- coding: utf-8 -*-
"""Hardware-accelerated scene decoder backends."""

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


def configure_scene_hwaccel_decoders_dependencies(**deps):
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


class _DecordDLPackAdapter:
    def __init__(self, batch):
        self.batch = batch

    def __dlpack__(self, stream=None):
        return self.batch.to_dlpack()

    def __dlpack_device__(self):
        return (1, 0)


def decord_batch_to_numpy_view(batch, np_module):
    return np_module.from_dlpack(_DecordDLPackAdapter(batch))


def iter_pynvcodec_sequential_batches(decoder, total_frames, batch_size):
    decoded_count = 0
    total_frames = max(int(total_frames or 0), 0)
    batch_size = max(int(batch_size or 1), 1)
    while decoded_count < total_frames:
        requested = min(batch_size, total_frames - decoded_count)
        frames = list(decoder.get_batch_frames(requested) or [])
        if not frames:
            if decoded_count == 0:
                raise RuntimeError("PyNvVideoCodec 未返回任何解码帧")
            break
        indices = list(range(decoded_count, decoded_count + len(frames)))
        yield indices, frames
        decoded_count += len(frames)
        if len(frames) < requested:
            break


class VideoCopywritingSceneHwaccelDecodersMixin:
    def try_detect_video_copywriting_scenes_with_pynvcodec(self, video_path, duration, task_id, session, input_name, output_name, input_type, fps):
        self.prepare_video_copywriting_hwaccel_plugin_runtime("pynv")
        try:
            import cv2
            import numpy as np
            import PyNvVideoCodec as nvc
        except Exception as error:
            raise RuntimeError(f"PyNvVideoCodec 插件不可用：{error}") from error
        if fps <= 0:
            raise RuntimeError("视频帧率未知，无法使用 PyNvVideoCodec 批量分镜")
        alias_path, alias_label = self.get_video_copywriting_hwaccel_alias_path(video_path)
        decoder = nvc.ThreadedDecoder(
            str(alias_path),
            buffer_size=VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW,
            gpu_id=0,
            use_device_memory=False,
            decoder_cache_size=8,
            output_color_type=nvc.OutputColorType.RGB,
        )
        try:
            total_frames = int(len(decoder))
            if total_frames <= 0:
                raise RuntimeError("PyNvVideoCodec 未读取到视频帧")
            stream_metadata = decoder.get_stream_metadata()
            resource_plan = get_video_copywriting_plugin_resource_plan(
                total_frames,
                frame_width=getattr(stream_metadata, "width", 0),
                frame_height=getattr(stream_metadata, "height", 0),
                frame_channels=3,
                max_batch_frames=VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW,
            )
            batch_size = resource_plan["batch_size"]
            effective_duration = max(float(duration or 0.0), total_frames / float(fps))
            small_frames = []
            frame_indices = []
            cut_points = []
            start_monotonic = time.monotonic()
            self.append_backend_log(
                f"TransNetV2 视频插件：PyNvVideoCodec/NVDEC 批量解码 | 帧 {total_frames} | "
                f"batch={batch_size}/{resource_plan['decode_batch_bytes'] / (1024 ** 2):.0f}MB | "
                f"CPU {resource_plan['cpu_count']} 核 | 内存压力 {resource_plan['pressure_text']} | "
                f"{alias_label or '原始路径'}"
            )
            decoded_frame_count = 0
            for indices, decoded_frames in iter_pynvcodec_sequential_batches(decoder, total_frames, batch_size):
                if task_id != self.video_copywriting_task_id:
                    return [], "PyNvVideoCodec/NVDEC 批量分镜已取消"
                for frame_index, frame in zip(indices, decoded_frames):
                    try:
                        arr = np.from_dlpack(frame)
                    except Exception:
                        arr = np.ctypeslib.as_array(
                            ctypes.cast(int(frame.GetPtrToPlane(0)), ctypes.POINTER(ctypes.c_uint8)),
                            shape=(int(frame.shape[0]) * int(frame.shape[1]) * int(frame.shape[2]),),
                        ).reshape(tuple(frame.shape))
                    small_frames.append(self.convert_video_copywriting_rgb_frame_to_transnet_input(arr, cv2, np))
                    frame_indices.append(frame_index)
                if len(small_frames) >= VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW:
                    cut_points.extend(self.run_video_copywriting_transnetv2_sequence_detector(session, input_name, output_name, input_type, small_frames, frame_indices, fps))
                    keep = min(50, len(small_frames))
                    small_frames = small_frames[-keep:]
                    frame_indices = frame_indices[-keep:]
                decoded_frame_count += len(decoded_frames)
                current_seconds = min((indices[-1] + 1) / float(fps), effective_duration) if indices else 0.0
                self.append_video_copywriting_backend_progress(
                    "本地模型分镜",
                    0.07 + 0.10 * (current_seconds / max(effective_duration, 1.0)),
                    f"PyNvVideoCodec 硬件批量解码 | 已扫描 {self.format_video_copywriting_time(current_seconds)}/{self.format_video_copywriting_time(effective_duration)} | 内存缓冲 {len(decoded_frames)} 帧",
                    task_id=task_id,
                    task_key="transnetv2-runtime",
                )
            if len(small_frames) >= 2:
                cut_points.extend(self.run_video_copywriting_transnetv2_sequence_detector(session, input_name, output_name, input_type, small_frames, frame_indices, fps))
            scenes = self.build_video_copywriting_scenes_from_cut_points(cut_points, effective_duration)
            elapsed = max(time.monotonic() - start_monotonic, 0.001)
            self.append_backend_log(
                f"PyNvVideoCodec/NVDEC 批量分镜完成：实际解码 {decoded_frame_count}/{total_frames} 帧 | "
                f"切点 {len(cut_points)} | 片段 {len(scenes)} | 耗时 {elapsed:.1f}s"
            )
            return scenes, "TransNetV2 + PyNvVideoCodec/NVDEC 硬件批量分镜"
        finally:
            decoder.end()

    def try_detect_video_copywriting_scenes_with_decord(self, video_path, duration, task_id, session, input_name, output_name, input_type, fps):
        self.prepare_video_copywriting_hwaccel_plugin_runtime("decord")
        try:
            import cv2
            import numpy as np
            from decord import VideoReader, cpu
        except Exception as error:
            raise RuntimeError(f"Decord 插件不可用：{error}") from error
        alias_path, alias_label = self.get_video_copywriting_hwaccel_alias_path(video_path)
        resource_plan = get_video_copywriting_plugin_resource_plan()
        reader = VideoReader(str(alias_path), ctx=cpu(0), num_threads=resource_plan["decord_threads"])
        total_frames = int(len(reader))
        if total_frames <= 0:
            raise RuntimeError("Decord 未读取到视频帧")
        first_frame = reader[0]
        frame_shape = tuple(getattr(first_frame, "shape", ()) or ())
        if len(frame_shape) != 3:
            raise RuntimeError(f"Decord 返回了无法规划批次的帧尺寸：{frame_shape}")
        resource_plan = get_video_copywriting_plugin_resource_plan(
            total_frames,
            frame_width=frame_shape[1],
            frame_height=frame_shape[0],
            frame_channels=frame_shape[2],
            max_batch_frames=VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW,
        )
        if fps <= 0:
            try:
                fps = float(reader.get_avg_fps() or 0.0)
            except Exception:
                fps = 0.0
        if fps <= 0:
            raise RuntimeError("视频帧率未知，无法使用 Decord 批量分镜")
        batch_size = resource_plan["batch_size"]
        effective_duration = max(float(duration or 0.0), total_frames / float(fps))
        small_frames = []
        frame_indices = []
        cut_points = []
        start_monotonic = time.monotonic()
        self.append_backend_log(
            f"TransNetV2 视频插件：Decord CPU/内存批量读帧 | 帧 {total_frames} | "
            f"线程 {resource_plan['decord_threads']} | "
            f"batch={batch_size}/{resource_plan['decode_batch_bytes'] / (1024 ** 2):.0f}MB | CPU {resource_plan['cpu_count']} 核 | "
            f"内存压力 {resource_plan['pressure_text']} | {alias_label or '原始路径'}"
        )
        for start in range(0, total_frames, batch_size):
            if task_id != self.video_copywriting_task_id:
                return [], "Decord 批量分镜已取消"
            indices = list(range(start, min(start + batch_size, total_frames)))
            decord_batch = reader.get_batch(indices)
            batch = decord_batch_to_numpy_view(decord_batch, np)
            for frame_index, frame in zip(indices, batch):
                small_frames.append(self.convert_video_copywriting_rgb_frame_to_transnet_input(frame, cv2, np))
                frame_indices.append(frame_index)
            if len(small_frames) >= VIDEO_COPYWRITING_TRANSNETV2_PLUGIN_WINDOW:
                cut_points.extend(self.run_video_copywriting_transnetv2_sequence_detector(session, input_name, output_name, input_type, small_frames, frame_indices, fps))
                keep = min(50, len(small_frames))
                small_frames = small_frames[-keep:]
                frame_indices = frame_indices[-keep:]
            current_seconds = min((indices[-1] + 1) / float(fps), effective_duration) if indices else 0.0
            self.append_video_copywriting_backend_progress(
                "本地模型分镜",
                0.07 + 0.10 * (current_seconds / max(effective_duration, 1.0)),
                f"Decord 内存批量读帧 | 已扫描 {self.format_video_copywriting_time(current_seconds)}/{self.format_video_copywriting_time(effective_duration)} | 批量 {len(batch)} 帧",
                task_id=task_id,
                task_key="transnetv2-runtime",
            )
        if len(small_frames) >= 2:
            cut_points.extend(self.run_video_copywriting_transnetv2_sequence_detector(session, input_name, output_name, input_type, small_frames, frame_indices, fps))
        scenes = self.build_video_copywriting_scenes_from_cut_points(cut_points, effective_duration)
        elapsed = max(time.monotonic() - start_monotonic, 0.001)
        self.append_backend_log(f"Decord 批量分镜完成：切点 {len(cut_points)} | 片段 {len(scenes)} | 耗时 {elapsed:.1f}s")
        return scenes, "TransNetV2 + Decord CPU/内存批量分镜"
