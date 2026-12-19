# -*- coding: utf-8 -*-
"""Video copywriting dependency installation worker."""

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

from shuying_app.services.process_manager import (
    build_background_process_env,
    get_background_process_creationflags,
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


def configure_runtime_dependency_install_dependencies(**deps):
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


class VideoCopywritingRuntimeDependencyInstallMixin:
    def start_video_copywriting_dependency_install_if_needed(self, task_id=None):
        if getattr(self, "video_copywriting_dependency_install_started", False):
            return
        profile = self.probe_video_copywriting_hardware_profile()
        packages = profile.get("packages", {}) or {}

        def dependency_available(name):
            item = packages.get(name) or {}
            if item.get("available"):
                return True
            if name == "clip":
                # open-clip-torch exposes `open_clip`; treating `clip` as a hard
                # separate module causes a false optional-missing warning.
                return bool((packages.get("open_clip") or {}).get("available"))
            return False

        required = ("rapidfuzz", "numpy", "cv2", "onnxruntime", "ctranslate2", "faster_whisper")
        missing = [name for name in required if not dependency_available(name)]
        heavy_optional = (
            "torch",
            "torchvision",
            "transformers",
            "timm",
            "open_clip",
            "clip",
            "faiss",
            "funasr",
            "resemblyzer",
            "speechbrain",
            "modelscope",
            "mediapipe",
        )
        missing_optional = [name for name in heavy_optional if not dependency_available(name)]
        package_map = self.get_video_copywriting_dependency_package_map()
        skipped_recent_failures = []
        runnable_missing = []
        runnable_optional = []
        queued_packages = set()
        for name in missing:
            package = package_map.get(name) or name
            if package in queued_packages:
                continue
            queued_packages.add(package)
            runnable_missing.append(name)
        for name in missing_optional:
            package = package_map.get(name)
            deferred_reason = self.get_video_copywriting_deferred_optional_dependency_reason(name, package)
            cached_failure = self.load_video_copywriting_dependency_install_failure(package)
            if deferred_reason:
                skipped_recent_failures.append({"name": name, "package": package, "error": deferred_reason})
            elif cached_failure:
                skipped_recent_failures.append({"name": name, "package": package, "error": str(cached_failure.get("error") or "")[-300:]})
            else:
                if package in queued_packages:
                    continue
                queued_packages.add(package)
                runnable_optional.append(name)
        missing = runnable_missing
        missing_optional = runnable_optional
        if getattr(sys, "frozen", False) and (missing or missing_optional):
            self.video_copywriting_dependency_install_done = True
            self.video_copywriting_dependency_install_started = False
            self.video_copywriting_dependency_install_result = {
                "status": "packaged_dependency_missing" if missing else "packaged_optional_missing",
                "missing": missing,
                "optional_missing": missing_optional,
                "skipped_recent_failures": skipped_recent_failures,
                "policy": "packaged runtime uses bundled dependencies only",
            }
            missing_text = ", ".join(list(missing or []) + list(missing_optional or [])[:8])
            self.append_video_copywriting_backend_progress(
                "99%依赖自检",
                getattr(self, "backend_live_progress_target_ratio", 0.02),
                f"客户包缺少内置依赖：{missing_text or '未知'}；请重新打包补齐依赖文件",
                task_id=task_id,
                force=True,
                level="ERROR" if missing else "WARN",
                task_key="packaged-dependency-missing",
            )
            self.append_backend_log(
                f"客户包依赖缺失，已禁止现场 pip 安装，避免客户环境和源码环境不一致：{missing_text or '未知'}",
                level="ERROR" if missing else "WARN",
            )
            return
        runtime_pip_opt_in = os.environ.get("SHUYING_ALLOW_RUNTIME_PIP_INSTALL", "").strip().lower()
        if (missing or missing_optional) and runtime_pip_opt_in not in {"1", "true", "yes", "on"}:
            self.video_copywriting_dependency_install_done = True
            self.video_copywriting_dependency_install_started = False
            self.video_copywriting_dependency_install_result = {
                "status": "source_dependency_missing" if missing else "source_optional_missing",
                "missing": missing,
                "optional_missing": missing_optional,
                "skipped_recent_failures": skipped_recent_failures,
                "policy": "runtime pip install is disabled; rebuild the shared vendor directory from the lock file",
            }
            missing_text = ", ".join(list(missing or []) + list(missing_optional or [])[:8])
            self.append_video_copywriting_backend_progress(
                "99%依赖自检",
                getattr(self, "backend_live_progress_target_ratio", 0.02),
                f"本地共享依赖缺失：{missing_text or '未知'}；已禁止原地 pip 覆盖，请按锁文件重建 vendor",
                task_id=task_id,
                force=True,
                level="ERROR" if missing else "WARN",
                task_key="source-dependency-missing",
            )
            self.append_backend_log(
                "检测到共享 vendor 依赖缺失，已禁止后台 pip --target 原地覆盖。"
                "如确需维护，请在关闭述影所有进程后显式设置 SHUYING_ALLOW_RUNTIME_PIP_INSTALL=1，"
                "并优先使用独立暂存目录完成验证后替换。",
                level="ERROR" if missing else "WARN",
            )
            return
        if not missing and not missing_optional:
            self.video_copywriting_dependency_install_done = True
            status = "deferred" if skipped_recent_failures else "ready"
            self.video_copywriting_dependency_install_result = {
                "status": status,
                "missing": [],
                "optional_missing": [],
                "skipped_recent_failures": skipped_recent_failures,
            }
            if skipped_recent_failures:
                skipped_names = "、".join(
                    str((item or {}).get("name") or (item or {}).get("package") or "").strip()
                    for item in skipped_recent_failures[:4]
                    if str((item or {}).get("name") or (item or {}).get("package") or "").strip()
                )
                self.append_video_copywriting_backend_progress(
                    "99%可选增强",
                    getattr(self, "backend_live_progress_target_ratio", 0.02),
                    f"可选增强依赖走兼容路径：{skipped_names or len(skipped_recent_failures)}；核心识别不受影响",
                    task_id=task_id,
                    force=True,
                    task_key="dependency-install-skip",
                )
                self.append_backend_log(
                    f"可选增强依赖未现场安装，已使用内置兼容路径继续识别：{skipped_names or len(skipped_recent_failures)}",
                    level="INFO",
                )
            return
        self.video_copywriting_dependency_install_started = True
        self.video_copywriting_dependency_install_done = False
        self.video_copywriting_dependency_install_result = {
            "status": "running",
            "missing": missing,
            "optional_missing": missing_optional,
            "skipped_recent_failures": skipped_recent_failures,
        }
        self.append_video_copywriting_backend_progress(
            "99%依赖自检",
            getattr(self, "backend_live_progress_target_ratio", 0.02),
            f"后台补齐依赖：核心缺失 {len(missing)}，重型增强缺失 {len(missing_optional)}；当前任务不中断",
            task_id=task_id,
            force=True,
            task_key="dependency-install",
        )
        threading.Thread(
            target=self._video_copywriting_dependency_install_worker,
            args=(task_id, missing, missing_optional, skipped_recent_failures),
            daemon=True,
        ).start()

    def _video_copywriting_dependency_install_worker(self, task_id, missing, missing_optional, skipped_recent_failures=None):
        package_map = self.get_video_copywriting_dependency_package_map()
        targets = []
        for name in list(missing or []) + list(missing_optional or []):
            package = package_map.get(name)
            if package and package not in targets:
                targets.append(package)
        result = {
            "status": "skipped",
            "packages": targets,
            "installed": [],
            "failed": [],
            "skipped_recent_failures": list(skipped_recent_failures or []),
        }
        if not targets:
            self.video_copywriting_dependency_install_result = result
            self.video_copywriting_dependency_install_done = True
            self.video_copywriting_dependency_install_started = False
            return
        vendor_dir = VENDOR_DIR
        try:
            vendor_dir.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            result["status"] = "failed"
            result["failed"].append({"package": "vendor", "error": str(error)})
            self.video_copywriting_dependency_install_result = result
            self.video_copywriting_dependency_install_done = True
            self.video_copywriting_dependency_install_started = False
            return
        creationflags = get_background_process_creationflags()
        for package in targets:
            command = [sys.executable, "-m", "pip", "install", "--upgrade", "--target", str(vendor_dir), package]
            try:
                install = subprocess.run(
                    command,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=creationflags,
                    env=build_background_process_env(thread_budget=2),
                    timeout=900,
                )
                if install.returncode == 0:
                    self.clear_video_copywriting_dependency_install_failure(package)
                    result["installed"].append(package)
                else:
                    error_text = (install.stdout or "")[-800:]
                    self.save_video_copywriting_dependency_install_failure(package, error_text)
                    result["failed"].append({"package": package, "error": error_text})
            except Exception as error:
                error_text = str(error)[:800]
                self.save_video_copywriting_dependency_install_failure(package, error_text)
                result["failed"].append({"package": package, "error": error_text})
        result["status"] = "ready" if not result["failed"] else "partial"
        if result["status"] == "ready" and result["skipped_recent_failures"]:
            result["status"] = "ready_with_deferred_optional"
        self.video_copywriting_dependency_install_result = result
        self.video_copywriting_dependency_install_done = True
        self.video_copywriting_dependency_install_started = False
        self.video_copywriting_hardware_profile = {}
        try:
            self.probe_video_copywriting_hardware_profile(force=True)
        except Exception:
            pass
        if result["installed"]:
            self.append_backend_log(f"99%依赖后台补齐完成：{', '.join(result['installed'][:12])}")
        if result["failed"]:
            failed_names = ", ".join(str(item.get("package")) for item in result["failed"][:8])
            self.append_backend_log(f"99%可选增强依赖未能现场安装，当前任务继续使用兼容路径：{failed_names}", level="INFO")
