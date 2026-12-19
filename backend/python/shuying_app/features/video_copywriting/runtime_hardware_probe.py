# -*- coding: utf-8 -*-
"""Hardware profile probing for video copywriting diagnostics."""

from __future__ import annotations

import hashlib
import importlib.metadata as importlib_metadata
import importlib.util
import json
import os
import platform
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from shuying_app.features.video_copywriting import runtime_hardware_config as config
from shuying_app.services.process_manager import (
    build_background_process_env,
    get_background_process_creationflags,
)
from shuying_app.workers import asr_runtime as modular_asr_runtime
from shuying_app.workers import resource_planner_resources as modular_resource_planner

FFMPEG_HARDWARE_ENCODERS = ("h264_nvenc", "h264_amf", "h264_qsv", "hevc_nvenc", "hevc_amf", "hevc_qsv")


class VideoCopywritingRuntimeHardwareProbeMixin:
    def probe_video_copywriting_package_available(self, module_name, distribution_names=()):
        module_name = str(module_name or "").strip()
        distribution_names = tuple(str(item or "").strip() for item in (distribution_names or ()) if str(item or "").strip())
        available = False
        module_path = ""
        try:
            spec = importlib.util.find_spec(module_name)
            available = spec is not None
            module_path = str(getattr(spec, "origin", "") or "") if spec is not None else ""
        except Exception as error:
            return {"available": False, "error": str(error)[:140]}
        version = ""
        for dist_name in distribution_names or (module_name,):
            try:
                version = importlib_metadata.version(dist_name)
                break
            except Exception:
                continue
        return {
            "available": bool(available),
            "version": str(version or ""),
            "path": module_path,
            "probe": "find_spec",
        }

    def probe_video_copywriting_onnxruntime_profile(self, creationflags=0):
        code = (
            "import json\n"
            "try:\n"
            " import onnxruntime as ort\n"
            " print(json.dumps({'available': True, 'version': getattr(ort, '__version__', ''), 'providers': list(ort.get_available_providers() or [])}, ensure_ascii=False))\n"
            "except Exception as e:\n"
            " print(json.dumps({'available': False, 'error': str(e)[:160]}, ensure_ascii=False))\n"
        )
        try:
            probe_env = build_background_process_env(thread_budget=1)
            vendor_root = Path(config.VENDOR_DIR)
            directml_candidates = (
                vendor_root.parent / "vendor_onnxruntime_directml",
                Path(config.RUNTIME_DIR) / "deps" / "vendor_onnxruntime_directml",
            )
            directml_root = next(
                (path for path in directml_candidates if (path / "onnxruntime").is_dir()),
                directml_candidates[0],
            )
            directml_capi = directml_root / "onnxruntime" / "capi"
            python_paths = []
            if (directml_root / "onnxruntime").is_dir():
                python_paths.append(str(directml_root))
            if vendor_root.is_dir():
                python_paths.append(str(vendor_root))
            if probe_env.get("PYTHONPATH"):
                python_paths.append(probe_env["PYTHONPATH"])
            if python_paths:
                probe_env["PYTHONPATH"] = os.pathsep.join(python_paths)

            dll_paths = [
                path
                for path in (
                    directml_root,
                    directml_capi,
                    vendor_root,
                    vendor_root / "numpy.libs",
                )
                if path.is_dir()
            ]
            if probe_env.get("PATH"):
                dll_paths.append(probe_env["PATH"])
            if dll_paths:
                probe_env["PATH"] = os.pathsep.join(str(path) for path in dll_paths)
            result = subprocess.run(
                [sys.executable, "-c", code],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
                env=probe_env,
                timeout=8,
            )
            payload = json.loads((result.stdout or "").strip().splitlines()[-1])
            providers = list(payload.get("providers") or [])
            payload["directml"] = "DmlExecutionProvider" in providers
            payload["cuda"] = "CUDAExecutionProvider" in providers
            payload["probe"] = "subprocess"
            return payload
        except Exception as error:
            fallback = self.probe_video_copywriting_package_available("onnxruntime", ("onnxruntime-directml", "onnxruntime-gpu", "onnxruntime"))
            fallback["error"] = str(error)[:160]
            fallback["providers"] = []
            fallback["directml"] = False
            fallback["cuda"] = False
            fallback["probe"] = "find_spec-fallback"
            return fallback

    def probe_video_copywriting_hardware_profile(self, force=False):
        cached = getattr(self, "video_copywriting_hardware_profile", None)
        if cached and not force:
            return cached
        profile = {
            "version": config.VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "runtime": str(config.RUNTIME_DIR),
            "cpu": {},
            "gpu": {},
            "onnxruntime": {},
            "ffmpeg": {},
            "packages": {},
            "summary": {},
        }
        creationflags = get_background_process_creationflags()
        try:
            profile["cpu"] = modular_resource_planner.probe_cpu_hardware_profile()
        except Exception as error:
            profile["cpu"] = {"error": str(error)[:160]}
        profile["gpu"] = modular_asr_runtime.probe_gpu_hardware_profile()
        try:
            result = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=name,memory.total,memory.free,driver_version",
                    "--format=csv,noheader,nounits",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
                env=build_background_process_env(thread_budget=1),
                timeout=4,
            )
            if result.returncode == 0 and (result.stdout or "").strip():
                first = (result.stdout or "").splitlines()[0].strip()
                parts = [part.strip() for part in first.split(",")]
                profile["gpu"].update(
                    {
                        "nvidia": True,
                        "name": parts[0] if parts else "",
                        "memory_total_mb": parts[1] if len(parts) > 1 else "",
                        "memory_free_mb": parts[2] if len(parts) > 2 else "",
                        "driver": parts[3] if len(parts) > 3 else "",
                        "source": "nvidia-smi",
                    }
                )
        except Exception as error:
            profile["gpu"]["nvidia_smi_error"] = str(error)[:160]
        profile["onnxruntime"] = self.probe_video_copywriting_onnxruntime_profile(creationflags=creationflags)
        ffmpeg = config.get_ffmpeg_path()
        if ffmpeg:
            profile["ffmpeg"]["path"] = str(ffmpeg)
            try:
                result = subprocess.run(
                    [str(ffmpeg), "-hide_banner", "-hwaccels"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=creationflags,
                    env=build_background_process_env(thread_budget=1),
                    timeout=6,
                )
                text = result.stdout or ""
                hwaccels = [
                    item.strip()
                    for item in text.splitlines()
                    if item.strip() and not item.lower().startswith("hardware acceleration")
                ]
                profile["ffmpeg"]["hwaccels"] = hwaccels
            except Exception as error:
                profile["ffmpeg"]["error"] = str(error)[:160]
            try:
                result = subprocess.run(
                    [str(ffmpeg), "-hide_banner", "-encoders"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=creationflags,
                    env=build_background_process_env(thread_budget=1),
                    timeout=8,
                )
                text = result.stdout or ""
                encoders = [encoder for encoder in FFMPEG_HARDWARE_ENCODERS if encoder in text]
                profile["ffmpeg"]["hardware_encoders"] = encoders
            except Exception as error:
                profile["ffmpeg"]["encoder_error"] = str(error)[:160]
        package_names = {
            "cv2": ("opencv-python-headless", "opencv-python"),
            "numpy": ("numpy",),
            "decord": ("decord",),
            "PyNvVideoCodec": ("PyNvVideoCodec",),
            "ctranslate2": ("ctranslate2",),
            "faster_whisper": ("faster-whisper",),
            "rapidfuzz": ("rapidfuzz",),
            "torch": ("torch",),
            "transformers": ("transformers",),
            "torchvision": ("torchvision",),
            "timm": ("timm",),
            "open_clip": ("open-clip-torch",),
            "clip": ("open-clip-torch",),
            "faiss": ("faiss-cpu", "faiss-gpu"),
            "funasr": ("funasr",),
            "resemblyzer": ("resemblyzer",),
            "speechbrain": ("speechbrain",),
            "modelscope": ("modelscope",),
            "mediapipe": ("mediapipe",),
            "onnxruntime": ("onnxruntime-directml", "onnxruntime-gpu", "onnxruntime"),
        }
        for name, distributions in package_names.items():
            if name == "onnxruntime":
                profile["packages"][name] = {
                    "available": bool(profile.get("onnxruntime", {}).get("available")),
                    "version": str(profile.get("onnxruntime", {}).get("version") or ""),
                    "path": "",
                    "probe": str(profile.get("onnxruntime", {}).get("probe") or "subprocess"),
                }
                continue
            profile["packages"][name] = self.probe_video_copywriting_package_available(name, distributions)
        package_ok = sum(1 for item in profile["packages"].values() if item.get("available"))
        profile["local_sensing"] = {
            "version": config.LOCAL_SENSING_VERSION,
            "semantic_vision_version": config.SEMANTIC_VISION_VERSION,
            "speaker_track_version": config.SPEAKER_TRACK_VERSION,
        }
        providers = profile.get("onnxruntime", {}).get("providers") or []
        funasr_ready = bool((profile["packages"].get("funasr") or {}).get("available") and config.get_funasr_model_path())
        fast_asr_ready = modular_asr_runtime.should_try_fast_asr_for_hardware(profile=profile.get("gpu", {}))
        profile["cuda_device_count"] = modular_asr_runtime.get_ctranslate2_cuda_device_count()
        gpu_names = profile.get("gpu", {}).get("names") or []
        gpu_label = profile.get("gpu", {}).get("name") or (" / ".join(gpu_names[:2]) if gpu_names else "")
        if not gpu_label:
            gpu_label = "NVIDIA" if profile.get("gpu", {}).get("nvidia") else "AMD" if profile.get("gpu", {}).get("amd") else "Intel" if profile.get("gpu", {}).get("intel") else ""
        cpu_profile = profile.get("cpu") or {}
        cpu_label = str(cpu_profile.get("name") or "").strip()
        if not cpu_label:
            cpu_label = f"{str(cpu_profile.get('vendor') or 'unknown').upper()} {cpu_profile.get('logical_cores') or os.cpu_count() or 4}C"
        profile["summary"] = {
            "gpu": gpu_label,
            "cpu": cpu_label,
            "inference": "CUDA" if "CUDAExecutionProvider" in providers else "DirectML" if "DmlExecutionProvider" in providers else "CPU",
            "asr": "FunASR中文快转写优先" if funasr_ready else "faster-whisper CUDA优先" if fast_asr_ready else "whisper.cpp CPU兼容降级",
            "dependencies": f"{package_ok}/{len(package_names)}",
        }
        try:
            profile["recognition_plan"] = modular_resource_planner.get_video_recognition_hardware_plan(
                total_clips=12,
                total_frames=0,
                total_batches=6,
                limit=6,
                profile=profile.get("gpu", {}),
                cpu_profile=profile.get("cpu", {}),
                ffmpeg_hwaccels=profile.get("ffmpeg", {}).get("hwaccels", []),
            )
        except Exception as error:
            profile["recognition_plan"] = {"error": str(error)[:160]}
        digest_source = json.dumps(
            {
                "version": profile["version"],
                "python": profile["python"],
                "cpu": profile.get("cpu", {}),
                "gpu": profile.get("gpu", {}),
                "onnxruntime": profile.get("onnxruntime", {}),
                "ffmpeg_hwaccels": profile.get("ffmpeg", {}).get("hwaccels", []),
                "ffmpeg_hardware_encoders": profile.get("ffmpeg", {}).get("hardware_encoders", []),
                "recognition_plan": profile.get("recognition_plan", {}),
                "packages": {
                    key: {"available": value.get("available"), "version": value.get("version")}
                    for key, value in profile.get("packages", {}).items()
                },
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        profile["signature"] = hashlib.sha1(digest_source.encode("utf-8", errors="ignore")).hexdigest()[:20]
        self.video_copywriting_hardware_profile = profile
        self.video_copywriting_quality_engine_signature = profile["signature"]
        return profile
