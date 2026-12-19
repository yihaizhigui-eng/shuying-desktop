# -*- coding: utf-8 -*-
"""ASR backend selection and command planning."""

from __future__ import annotations

import os
from pathlib import Path

from shuying_app.workers import asr_runtime as modular_asr_runtime
from shuying_app.workers import resource_planner as modular_resource_planner
from shuying_app.workers.runner_commands import (
    FAST_ASR_RUNNER_FLAG,
    FUNASR_RUNNER_FLAG,
    build_fast_asr_runner_command,
    build_funasr_runner_command,
    get_fast_asr_runner_path,
    get_funasr_runner_path,
)
from shuying_app.workers.hardware_accelerator_selection import select_task_accelerator

from .media_runtime_paths import (
    get_faster_whisper_model_path,
    get_funasr_model_path,
    get_funasr_punc_model_path,
    get_funasr_vad_model_path,
    get_whisper_cpp_executable,
    get_whisper_cpu_fallback_model_path,
    get_whisper_resource_dir,
)

def get_whisper_worker_threads(limit=8):
    return modular_resource_planner.get_whisper_worker_threads(limit)


WHISPER_CHINESE_PROMPT = "以下是中文影视对白、旁白、环境音和字幕相关内容。请优先输出简体中文，保留原始对白，不要翻译。"


def has_funasr_package():
    return modular_asr_runtime.has_package("funasr")


def should_use_funasr():
    if modular_asr_runtime.is_native_windows_arm64():
        return False
    return bool(modular_asr_runtime.env_feature_enabled("SHUYING_FUNASR") and get_funasr_runner_path() and get_funasr_model_path() and has_funasr_package())


def should_use_faster_whisper():
    if modular_asr_runtime.is_native_windows_arm64():
        # The bundled CTranslate2 extension is win_amd64. Do not import or run it
        # under Windows-on-ARM emulation; use the native whisper.cpp helper.
        return False
    if not (
        modular_asr_runtime.env_feature_enabled("SHUYING_FAST_ASR")
        and get_fast_asr_runner_path()
        and get_faster_whisper_model_path()
    ):
        return False
    cuda_device_count = modular_asr_runtime.get_ctranslate2_cuda_device_count()
    profile = modular_asr_runtime.probe_gpu_hardware_profile()
    return bool(
        modular_asr_runtime.should_try_fast_asr_for_hardware(
            profile=profile,
            cuda_device_count=cuda_device_count,
        )
        or modular_asr_runtime.should_use_fast_asr_cpu_for_hardware(
            profile=profile,
            cuda_device_count=cuda_device_count,
        )
    )


def get_asr_model_identity(fallback_model=None):
    whisper_exe = get_whisper_cpp_executable()
    prefer_whisper_gpu = should_prefer_whisper_cpp_gpu_before_fast_asr(whisper_exe)
    if fallback_model and not prefer_whisper_gpu:
        whisper_model = choose_whisper_cpp_model(fallback_model, prefer_gpu=True, whisper_exe=whisper_exe)
    else:
        whisper_model = fallback_model
    return modular_asr_runtime.get_asr_model_identity(
        should_use_funasr(),
        get_funasr_model_path(),
        False if prefer_whisper_gpu else should_use_faster_whisper(),
        get_faster_whisper_model_path(),
        fallback_model=whisper_model,
    )


def get_asr_model_label(model_path):
    if not model_path:
        return "未配置"
    path = Path(model_path)
    return path.name or str(path)


def is_fast_asr_command(command):
    return modular_asr_runtime.is_runner_command(command, FAST_ASR_RUNNER_FLAG, "faster_whisper_runner.py")


def is_funasr_command(command):
    return modular_asr_runtime.is_runner_command(command, FUNASR_RUNNER_FLAG, "funasr_runner.py")


def describe_asr_command_backend(command):
    parts = [str(part) for part in (command or [])]
    joined = " ".join(parts)
    if is_funasr_command(parts):
        if "--device" in parts:
            try:
                device = parts[parts.index("--device") + 1]
            except (ValueError, IndexError):
                device = "auto"
        else:
            device = os.environ.get("SHUYING_FUNASR_DEVICE", "auto")
        vad_model = "VAD" if "--vad-model" in parts else "无VAD"
        punc_model = "标点" if "--punc-model" in parts else "无标点"
        return f"FunASR中文快转写 {device}（{vad_model}/{punc_model}，必要时切换备用识别）"
    if is_fast_asr_command(parts):
        if "--device" in parts:
            try:
                device = parts[parts.index("--device") + 1]
            except (ValueError, IndexError):
                device = "auto"
        else:
            device = os.environ.get("SHUYING_FAST_ASR_DEVICE", "auto")
        return f"faster-whisper {device}（CUDA 可用时走 NVIDIA，必要时使用 CPU）"
    if parts and not any(flag in parts for flag in ("-ng", "--no-gpu", "-oved", "--ov-e-device")):
        return modular_asr_runtime.describe_whisper_cpp_backend(
            executable=parts[0],
            resource_dir=get_whisper_resource_dir(),
        )
    if "-ng" in parts or "--no-gpu" in parts:
        return "whisper.cpp CPU 兼容模式"
    if "-oved" in parts:
        try:
            device = parts[parts.index("-oved") + 1]
        except (ValueError, IndexError):
            device = get_whisper_cpp_openvino_device()
        return f"whisper.cpp GPU/OpenVINO 设备={device}"
    if "--ov-e-device" in parts:
        try:
            device = parts[parts.index("--ov-e-device") + 1]
        except (ValueError, IndexError):
            device = get_whisper_cpp_openvino_device()
        return f"whisper.cpp GPU/OpenVINO 设备={device}"
    return "whisper.cpp 自动硬件路径"


def asr_output_has_content(output_base):
    return modular_asr_runtime.asr_output_has_content(output_base)


def cleanup_asr_outputs(output_base):
    return modular_asr_runtime.cleanup_asr_outputs(output_base)


def get_whisper_cpp_backend(whisper_exe=None):
    return modular_asr_runtime.get_whisper_cpp_backend_for_hardware(
        executable=whisper_exe,
        resource_dir=get_whisper_resource_dir(),
    )


def should_use_whisper_cpp_gpu(whisper_exe=None):
    return modular_asr_runtime.should_use_whisper_cpp_gpu(
        executable=whisper_exe,
        resource_dir=get_whisper_resource_dir(),
    )


def get_whisper_cpp_openvino_device():
    return modular_asr_runtime.get_whisper_cpp_openvino_device()


def get_asr_command_model(command):
    parts = [str(part) for part in (command or [])]
    for flag in ("-m", "--model"):
        if flag in parts:
            try:
                return parts[parts.index(flag) + 1]
            except (ValueError, IndexError):
                return None
    return None


def get_asr_command_device(command):
    parts = [str(part) for part in (command or [])]
    if "--device" in parts:
        try:
            return str(parts[parts.index("--device") + 1]).strip().lower()
        except (ValueError, IndexError):
            return ""
    return ""


def should_run_faster_whisper_on_cpu():
    requested_device = os.environ.get("SHUYING_FAST_ASR_DEVICE", "auto").strip().lower()
    if requested_device == "cpu":
        return True
    if requested_device not in {"", "auto"}:
        return False
    cuda_device_count = modular_asr_runtime.get_ctranslate2_cuda_device_count()
    profile = modular_asr_runtime.probe_gpu_hardware_profile()
    return modular_asr_runtime.should_use_fast_asr_cpu_for_hardware(
        profile=profile,
        cuda_device_count=cuda_device_count,
    )


def get_faster_whisper_compute_type(run_on_cpu=False, profile=None):
    """Select a CTranslate2 compute type from capability, not GPU model names."""
    if run_on_cpu:
        return os.environ.get("SHUYING_FAST_ASR_CPU_COMPUTE_TYPE", "float32").strip() or "float32"
    configured = os.environ.get("SHUYING_FAST_ASR_COMPUTE_TYPE", "").strip()
    if configured:
        return configured
    profile = dict(profile or modular_asr_runtime.probe_gpu_hardware_profile() or {})
    if not profile.get("nvidia"):
        return ""
    try:
        compute_capability = float(profile.get("compute_capability") or 0.0)
    except (TypeError, ValueError):
        compute_capability = 0.0
    try:
        memory_total_mb = int(float(profile.get("memory_total_mb") or 0))
    except (TypeError, ValueError):
        memory_total_mb = 0
    # Precision is a quality contract. Older/low-memory GPUs may be slower or
    # reject the allocation, in which case the same model runs on CPU.
    if compute_capability and compute_capability < 7.0:
        return "float32"
    return "float16"


def choose_whisper_cpp_model(whisper_model, prefer_gpu=True, whisper_exe=None):
    # The execution device may change, but the recognition model may not.
    # A smaller CPU model would make no-GPU evidence materially weaker.
    if whisper_model:
        return whisper_model
    raise RuntimeError("本地 ASR 缺少正式识别模型，禁止用小模型替代。")


def should_prefer_whisper_cpp_gpu_before_fast_asr(whisper_exe=None):
    if not should_use_whisper_cpp_gpu(whisper_exe):
        return False
    backend = get_whisper_cpp_backend(whisper_exe)
    if backend not in {"vulkan", "hip", "openvino", "cuda"}:
        return False
    profile = modular_asr_runtime.probe_gpu_hardware_profile()
    if profile.get("amd") or profile.get("intel") or profile.get("qualcomm"):
        return True
    return False


def build_whisper_cpp_transcribe_command(
    whisper_exe,
    whisper_model,
    wav_path,
    output_base,
    with_timestamps=True,
    prefer_funasr=True,
    prefer_fast=True,
    prefer_gpu=True,
    force_fast_cpu=False,
    thread_budget=None,
):
    worker_threads = get_whisper_worker_threads()
    try:
        if thread_budget is not None:
            worker_threads = max(1, min(int(thread_budget), os.cpu_count() or int(thread_budget)))
    except (TypeError, ValueError):
        worker_threads = get_whisper_worker_threads()
    funasr_model = get_funasr_model_path() if prefer_funasr and should_use_funasr() else None
    if funasr_model:
        requested_funasr_device = os.environ.get("SHUYING_FUNASR_DEVICE", "auto").strip().lower() or "auto"
        command = [
            *build_funasr_runner_command(),
            "-m",
            str(funasr_model),
            "-f",
            str(wav_path),
            "-l",
            "zh",
            "-t",
            str(worker_threads),
            "-of",
            str(output_base),
            "--device",
            requested_funasr_device,
            "--batch-size-s",
            os.environ.get("SHUYING_FUNASR_BATCH_SIZE_S", "300"),
        ]
        vad_model = get_funasr_vad_model_path()
        punc_model = get_funasr_punc_model_path()
        if vad_model:
            command.extend(["--vad-model", str(vad_model)])
        if punc_model:
            command.extend(["--punc-model", str(punc_model)])
        if requested_funasr_device in {"auto", "cuda", "gpu"}:
            gpu_profile = modular_asr_runtime.probe_gpu_hardware_profile()
            selection = select_task_accelerator(
                gpu_profile,
                modular_asr_runtime.get_ctranslate2_cuda_device_count(),
            )
            cuda_visible_device = str(selection.get("cuda_visible_device") or "").strip()
            if selection.get("route") == "nvidia_cuda" and cuda_visible_device:
                command.extend(
                    [
                        "--cuda-visible-device",
                        cuda_visible_device,
                        "--cuda-device-index",
                        str(selection.get("device_index")),
                        "--cuda-device-name",
                        str(selection.get("device_name") or "NVIDIA GPU"),
                    ]
                )
        if with_timestamps:
            command.extend(["-osrt", "-otxt"])
        else:
            command.extend(["-otxt"])
        return command

    prefer_whisper_gpu_now = prefer_gpu and should_prefer_whisper_cpp_gpu_before_fast_asr(whisper_exe)
    faster_model = (
        None
        if prefer_whisper_gpu_now
        else get_faster_whisper_model_path() if prefer_fast and should_use_faster_whisper() else None
    )
    if faster_model:
        run_fast_on_cpu = bool(force_fast_cpu or should_run_faster_whisper_on_cpu())
        gpu_profile = modular_asr_runtime.probe_gpu_hardware_profile()
        requested_device = os.environ.get("SHUYING_FAST_ASR_DEVICE", "auto").strip().lower()
        selection = select_task_accelerator(
            gpu_profile,
            modular_asr_runtime.get_ctranslate2_cuda_device_count(),
        )
        device = requested_device or "auto"
        if force_fast_cpu:
            device = "cpu"
        elif requested_device in {"", "auto"}:
            device = "cpu" if run_fast_on_cpu else selection["asr_device"]
        compute_type = get_faster_whisper_compute_type(run_fast_on_cpu, profile=gpu_profile)
        best_of = os.environ.get("SHUYING_FAST_ASR_BEST_OF", "5").strip() or "5"
        beam_size = os.environ.get("SHUYING_FAST_ASR_BEAM_SIZE", "5").strip() or "5"
        command = [
            *build_fast_asr_runner_command(),
            "-m",
            str(faster_model),
            "-f",
            str(wav_path),
            "-t",
            str(worker_threads),
            "-l",
            "auto",
            "-bo",
            best_of,
            "-bs",
            beam_size,
            "-of",
            str(output_base),
            "--device",
            device,
        ]
        if device == "cuda":
            cuda_visible_device = str(selection.get("cuda_visible_device") or "").strip()
            if not cuda_visible_device:
                raise RuntimeError("NVIDIA CUDA device identity is unavailable; refusing an unlocked ASR process")
            command.extend(
                [
                    "--cuda-visible-device",
                    cuda_visible_device,
                    "--cuda-device-index",
                    str(selection.get("device_index")),
                    "--cuda-device-name",
                    str(selection.get("device_name") or "NVIDIA GPU"),
                ]
            )
        if compute_type:
            command.extend(["--compute-type", compute_type])
        command.extend(["--progress-file", str(Path(output_base).with_suffix(".progress.json"))])
        if with_timestamps:
            command.extend(["-osrt", "-otxt"])
        else:
            command.extend(["-otxt"])
        return command

    whisper_cpp_model = (
        whisper_model
        if prefer_whisper_gpu_now
        else choose_whisper_cpp_model(whisper_model, prefer_gpu=prefer_gpu, whisper_exe=whisper_exe)
    )
    use_whisper_cpp_gpu = prefer_gpu and should_use_whisper_cpp_gpu(whisper_exe)
    whisper_cpp_backend = get_whisper_cpp_backend(whisper_exe) if use_whisper_cpp_gpu else "cpu"
    command = [
        str(whisper_exe),
        "-m",
        str(whisper_cpp_model),
        "-f",
        str(wav_path),
        "-t",
        str(worker_threads),
        "-l",
        "auto",
    ]
    if with_timestamps:
        command.extend(["-osrt", "-otxt"])
    else:
        command.extend(["-nt", "-otxt"])
    if not use_whisper_cpp_gpu:
        command.append("-ng")
        cpu_beam_size = os.environ.get("SHUYING_WHISPER_CPP_CPU_BEAM_SIZE", "5").strip() or "5"
        cpu_best_of = os.environ.get("SHUYING_WHISPER_CPP_CPU_BEST_OF", "5").strip() or "5"
        command.extend(["-bs", cpu_beam_size, "-bo", cpu_best_of])
    elif whisper_cpp_backend == "openvino":
        command.extend(["-oved", get_whisper_cpp_openvino_device()])
    command.extend(["-of", str(output_base)])
    return command
