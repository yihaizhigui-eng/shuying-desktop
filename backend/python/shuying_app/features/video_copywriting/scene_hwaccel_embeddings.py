# -*- coding: utf-8 -*-
"""Scene detection visual embedding enhancement."""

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


def configure_scene_hwaccel_embeddings_dependencies(**deps):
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


class VideoCopywritingSceneHwaccelEmbeddingsMixin:
    def enhance_video_copywriting_scenes_with_visual_embeddings(self, video_path, duration, scenes, task_id):
        scenes = self.normalize_video_copywriting_scenes(scenes, duration)
        if not scenes or not self.should_enhance_video_copywriting_scenes(duration, scenes):
            return scenes, 0
        if os.environ.get("SHUYING_DISABLE_VISUAL_SCENE_ENHANCE", "").strip().lower() in {"1", "true", "yes", "on"}:
            return scenes, 0
        try:
            import cv2
            import numpy as np
        except Exception:
            return scenes, 0
        duration = max(float(duration or 0.0), 0.0)
        if duration <= 0:
            return scenes, 0

        def build_light_visual_vector(frame):
            resized = cv2.resize(frame, (96, 54), interpolation=cv2.INTER_AREA)
            hsv = cv2.cvtColor(resized, cv2.COLOR_BGR2HSV)
            hist_h = cv2.calcHist([hsv], [0], None, [24], [0, 180]).flatten()
            hist_s = cv2.calcHist([hsv], [1], None, [16], [0, 256]).flatten()
            gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
            small = cv2.resize(gray, (12, 8), interpolation=cv2.INTER_AREA).astype("float32")
            edge = cv2.Canny(gray, 60, 140)
            edge_small = cv2.resize(edge, (12, 8), interpolation=cv2.INTER_AREA).astype("float32")
            vector = np.concatenate(
                [
                    hist_h.astype("float32"),
                    hist_s.astype("float32"),
                    small.flatten() / 255.0,
                    edge_small.flatten() / 255.0,
                ]
            )
            norm = float(np.linalg.norm(vector))
            if norm > 0:
                vector = vector / norm
            return vector.astype("float32", copy=False)

        def open_visual_feature_scan_capture():
            alias_path, alias_label = self.get_video_copywriting_hwaccel_alias_path(video_path)
            cap_ffmpeg = getattr(cv2, "CAP_FFMPEG", 0)
            hw_prop = getattr(cv2, "CAP_PROP_HW_ACCELERATION", None)
            attempts = []
            if cap_ffmpeg and hw_prop is not None:
                for label, constant_name in VIDEO_COPYWRITING_SCENE_HWACCEL_CANDIDATES:
                    acceleration = getattr(cv2, constant_name, None)
                    if acceleration is None:
                        continue
                    attempts.append(
                        (
                            f"{label}顺序采样",
                            lambda acceleration=acceleration: cv2.VideoCapture(
                                str(alias_path),
                                cap_ffmpeg,
                                [hw_prop, acceleration],
                            ),
                        )
                    )
            attempts.append(
                (
                    "OpenCV/FFmpeg 顺序采样",
                    lambda: cv2.VideoCapture(str(alias_path), cap_ffmpeg) if cap_ffmpeg else cv2.VideoCapture(str(alias_path)),
                )
            )
            for label, factory in attempts:
                cap_candidate = None
                try:
                    cap_candidate = factory()
                    if not cap_candidate or not cap_candidate.isOpened():
                        if cap_candidate:
                            cap_candidate.release()
                        continue
                    ok, probe_frame = cap_candidate.read()
                    if not ok or probe_frame is None:
                        cap_candidate.release()
                        continue
                    try:
                        cap_candidate.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    except Exception:
                        pass
                    if alias_label:
                        label = f"{label} | {alias_label}"
                    return cap_candidate, label
                except Exception:
                    try:
                        if cap_candidate:
                            cap_candidate.release()
                    except Exception:
                        pass
            return None, ""

        sample_step = 0.5 if duration <= 1800 else 0.75
        max_samples = 3200
        expected_samples = int(math.ceil(duration / sample_step))
        if expected_samples > max_samples:
            sample_step = max(duration / max_samples, sample_step)
            expected_samples = int(math.ceil(duration / sample_step))
        self.append_video_copywriting_backend_progress(
            "本地视觉分镜",
            0.172,
            f"正在用 OpenCV 视觉特征补查弱切点 | 采样间隔 {sample_step:.2f}s",
            task_id=task_id,
            force=True,
        )
        cap = None
        try:
            cap, decode_label = open_visual_feature_scan_capture()
            if not cap:
                return scenes, 0
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
            if fps <= 0:
                media_info = getattr(self, "video_copywriting_media_info", {}) or {}
                fps = float(media_info.get("fps", 0.0) or 0.0)
            if fps <= 0:
                fps = 25.0
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            self.append_backend_log(
                f"本地视觉特征补切：{decode_label or 'OpenCV 顺序采样'} | fps={fps:.3f} | "
                f"采样间隔 {sample_step:.2f}s | 预计采样 {expected_samples}"
            )
            previous_vector = None
            previous_time = 0.0
            deltas = []
            sample_index = 0
            current_time = 0.0
            frame_index = -1
            started_at = time.monotonic()
            last_emit = 0.0
            while current_time <= duration:
                if task_id != self.video_copywriting_task_id:
                    return scenes, 0
                sample_time = min(current_time, duration)
                target_frame = max(int(round(sample_time * fps)), 0)
                if total_frames > 0:
                    target_frame = min(target_frame, total_frames - 1)
                if target_frame <= frame_index:
                    if total_frames > 0 and frame_index >= total_frames - 1:
                        break
                    current_time += sample_step
                    continue
                while frame_index + 1 < target_frame:
                    if not cap.grab():
                        target_frame = -1
                        break
                    frame_index += 1
                if target_frame < 0:
                    break
                ok, frame = cap.read()
                frame_index += 1
                if not ok or frame is None:
                    break
                vector = build_light_visual_vector(frame)
                if previous_vector is not None:
                    dot = float(np.dot(previous_vector, vector))
                    delta = round(max(0.0, min(1.0, 1.0 - dot)), 4)
                    deltas.append((sample_time, previous_time, delta))
                previous_vector = vector
                previous_time = sample_time
                sample_index += 1
                now = time.monotonic()
                if sample_index % 180 == 0 or now - last_emit >= 1.5:
                    last_emit = now
                    ratio = max(0.172, min(0.18, 0.172 + 0.008 * (sample_time / max(duration, 1.0))))
                    elapsed = max(now - started_at, 0.001)
                    scan_speed = sample_time / elapsed if sample_time > 0 else 0.0
                    self.append_video_copywriting_backend_progress(
                        "本地视觉分镜",
                        ratio,
                        (
                            f"视觉特征顺序扫描 {self.format_video_copywriting_time(sample_time)}/"
                            f"{self.format_video_copywriting_time(duration)} | {scan_speed:.1f}x"
                        ),
                        task_id=task_id,
                    )
                current_time += sample_step
        except Exception as error:
            self.append_backend_log(f"本地视觉特征补切失败，保留原分镜：{str(error)[:160]}", level="ERROR")
            return scenes, 0
        finally:
            try:
                if cap is not None:
                    cap.release()
            except Exception:
                pass
        if not deltas:
            return scenes, 0
        values = sorted(delta for _current, _previous, delta in deltas)
        median = values[len(values) // 2]
        high_index = min(len(values) - 1, max(0, int(len(values) * 0.86)))
        high = values[high_index]
        threshold = max(0.18, median * 2.4, high * 0.82)
        existing_cuts = {
            round(float(scene.get("start_time", 0.0) or 0.0), 2)
            for scene in scenes
        }
        existing_cuts.update(round(float(scene.get("end_time", 0.0) or 0.0), 2) for scene in scenes)
        candidate_pairs = []
        for current_time, previous_time, delta in deltas:
            if delta < threshold:
                continue
            cut = max(previous_time, min(current_time, duration))
            if any(abs(cut - existing) < 1.1 for existing in existing_cuts):
                continue
            if candidate_pairs and cut - candidate_pairs[-1][0] < 1.0:
                if delta > candidate_pairs[-1][1]:
                    candidate_pairs[-1] = (cut, delta)
                continue
            candidate_pairs.append((cut, delta))
        candidate_cuts = [cut for cut, _delta in candidate_pairs]
        if not candidate_cuts:
            return scenes, 0
        original_cuts = [
            float(scene.get("start_time", 0.0) or 0.0)
            for scene in scenes
        ] + [
            float(scene.get("end_time", 0.0) or 0.0)
            for scene in scenes
        ]
        merged = self.build_video_copywriting_scenes_from_cut_points([*original_cuts, *candidate_cuts], duration)
        if len(merged) <= len(scenes):
            return scenes, 0
        self.append_video_copywriting_backend_progress(
            "本地视觉分镜",
            0.18,
            f"视觉特征补切完成 | 新增弱切点 {len(merged) - len(scenes)} | 镜头 {len(scenes)} -> {len(merged)}",
            task_id=task_id,
            force=True,
        )
        return merged, len(merged) - len(scenes)
