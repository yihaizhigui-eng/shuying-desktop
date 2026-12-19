# -*- coding: utf-8 -*-
"""Video copywriting quality engine self-test helpers."""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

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


def configure_runtime_quality_selftest_dependencies(**deps):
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


class VideoCopywritingRuntimeQualitySelfTestMixin:
    def get_video_copywriting_quality_engine_signature(self, video_path="", selected_model=""):
        profile = self.probe_video_copywriting_hardware_profile()
        source = {
            "engine": VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION,
            "hardware": profile.get("signature", ""),
            "model": str(selected_model or ""),
            "video_digest": self.build_video_copywriting_video_cache_digest(video_path) if video_path else "",
            "evidence_mode": VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE,
            "scene_cache": VIDEO_COPYWRITING_SCENE_CACHE_VERSION,
            "ai_clip_cache": VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION,
            "ai_batch_cache": VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION,
        }
        return hashlib.sha1(json.dumps(source, ensure_ascii=False, sort_keys=True).encode("utf-8", errors="ignore")).hexdigest()[:24]

    def get_video_copywriting_dependency_package_map(self):
        return {
            "rapidfuzz": "rapidfuzz==3.14.5",
            "numpy": "numpy==2.4.6",
            "cv2": "opencv-python-headless==4.13.0.92",
            "onnxruntime": "onnxruntime-directml==1.24.4",
            "ctranslate2": "ctranslate2==4.8.0",
            "faster_whisper": "faster-whisper==1.1.1",
            "decord": "decord==0.6.0",
            "torch": "torch",
            "torchvision": "torchvision",
            "transformers": "transformers==4.57.3",
            "timm": "timm==1.0.22",
            "open_clip": "open-clip-torch==3.3.0",
            "clip": "open-clip-torch==3.3.0",
            "faiss": "faiss-cpu==1.13.1",
            "funasr": "funasr==1.2.8",
            "resemblyzer": "resemblyzer==0.1.4",
            "speechbrain": "speechbrain==1.0.3",
            "modelscope": "modelscope==1.32.0",
            "mediapipe": "mediapipe==0.10.31",
        }

    def get_video_copywriting_deferred_optional_dependency_reason(self, name, package):
        name = str(name or "").strip()
        package = str(package or "").strip()
        if name == "funasr" and sys.version_info >= (3, 14):
            compiler_hint = shutil.which("cl.exe") or shutil.which("gcc") or shutil.which("clang")
            if not compiler_hint:
                return "当前 Python 3.14 环境缺少 editdistance 预编译轮和本机 C++ 编译工具，已延期 FunASR 中文快转写依赖"
        if name in {"resemblyzer", "speechbrain"}:
            return "该声纹增强库在部分客户机需要本机 C++ 编译工具；默认使用内置说话人轨迹引擎，发布包应内嵌预编译 wheel/.pyd"
        return ""

    def build_video_copywriting_quality_self_test_key(self, video_path="", selected_model=""):
        profile = self.probe_video_copywriting_hardware_profile()
        source = {
            "version": VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION,
            "engine": VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION,
            "engine_signature": self.get_video_copywriting_quality_engine_signature(video_path, selected_model),
            "hardware": profile.get("signature", ""),
            "project_evidence": VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION,
            "evidence_mode": VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE,
            "scene_cache": VIDEO_COPYWRITING_SCENE_CACHE_VERSION,
            "ai_clip_cache": VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION,
            "ai_batch_cache": VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION,
        }
        return hashlib.sha1(json.dumps(source, ensure_ascii=False, sort_keys=True).encode("utf-8", errors="ignore")).hexdigest()[:28]

    def ensure_video_copywriting_quality_self_test(self, video_path, selected_model, task_id=None):
        cached = self.load_video_copywriting_quality_self_test_cache(video_path, selected_model)
        if cached:
            self.video_copywriting_quality_self_test_result = cached
            cached_missing = list(cached.get("missing_required") or [])
            if cached_missing:
                self.append_video_copywriting_backend_progress(
                    "99%质量自检",
                    getattr(self, "backend_live_progress_target_ratio", 0.02),
                    f"命中质量自检缓存：核心缺失 {len(cached_missing)}",
                    task_id=task_id,
                    force=True,
                    task_key="quality-self-test-cache",
                )
            return cached
        profile = self.probe_video_copywriting_hardware_profile()
        packages = profile.get("packages") or {}
        required = ("rapidfuzz", "numpy", "cv2", "onnxruntime", "ctranslate2", "faster_whisper")
        missing_required = [name for name in required if not (packages.get(name) or {}).get("available")]
        result = {
            "summary": "已重新验证当前硬件、依赖和缓存签名",
            "hardware_profile_signature": profile.get("signature", ""),
            "missing_required": missing_required,
            "dependency_install": getattr(self, "video_copywriting_dependency_install_result", {}),
            "cache_policy": {
                "clip": VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION,
                "batch": VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION,
                "scene": VIDEO_COPYWRITING_SCENE_CACHE_VERSION,
                "timeline": VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION,
            },
        }
        self.save_video_copywriting_quality_self_test_cache(video_path, selected_model, result, status="probe")
        self.video_copywriting_quality_self_test_result = result
        if missing_required:
            self.append_video_copywriting_backend_progress(
                "99%质量自检",
                getattr(self, "backend_live_progress_target_ratio", 0.02),
                f"质量自检已更新：核心缺失 {len(missing_required)}，缓存签名已刷新",
                task_id=task_id,
                force=True,
                task_key="quality-self-test-update",
            )
        else:
            self.append_backend_log("视频识别质量自检通过：核心依赖完整，缓存签名已刷新。", level="INFO")
        return result
