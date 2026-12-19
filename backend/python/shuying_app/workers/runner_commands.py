# -*- coding: utf-8 -*-
"""Embedded worker command resolution and runner dispatch."""

from __future__ import annotations

import importlib.util
import json
import sys

from shuying_app.app.app_config import (
    BASE_DIR,
    FAST_ASR_RUNNER_FLAG,
    FAST_ASR_RUNNER_PATH,
    FUNASR_RUNNER_FLAG,
    FUNASR_RUNNER_PATH,
    SUBOCR_RUNNER_FLAG,
    SUBOCR_RUNNER_PATH,
)
from shuying_app.app.runtime_state import ONNXRUNTIME_ACCEL_DIRS, RUNTIME_DIR
from shuying_app.workers import runner_registry as modular_runner_registry


def build_subocr_runner_command():
    return modular_runner_registry.build_runner_command(
        SUBOCR_RUNNER_FLAG,
        get_subocr_runner_path(),
        SUBOCR_RUNNER_PATH,
    )


def get_subocr_runner_path():
    return modular_runner_registry.get_subocr_runner_path(SUBOCR_RUNNER_PATH, BASE_DIR, RUNTIME_DIR)


def get_ort_directml_capi_dir():
    return modular_runner_registry.get_ort_directml_capi_dir(ONNXRUNTIME_ACCEL_DIRS, RUNTIME_DIR, BASE_DIR)


def append_subocr_acceleration_args(command):
    return modular_runner_registry.append_subocr_acceleration_args(command, get_ort_directml_capi_dir())


def format_subocr_acceleration_diagnostic(payload):
    providers = payload.get("ort_available_providers") or []
    if isinstance(providers, str):
        providers = [providers]
    provider_text = ", ".join(str(item) for item in providers if item) or "未检测到"
    runtime_mode = str(payload.get("runtime_mode") or "")
    backend_policy = payload.get("backend_policy") if isinstance(payload.get("backend_policy"), dict) else {}
    selected_backend = str(backend_policy.get("selected_backend") or payload.get("effective_backend") or "").strip().lower()
    policy_source = str(backend_policy.get("source") or "").strip()
    if selected_backend == "cpu" and policy_source in {"calibrated", "cached_measurement"}:
        backend = "CPU 实测更快（已自动选择）"
    elif runtime_mode == "bundled_directml_overlay":
        backend = "内置 DirectML/ONNX Runtime 兼容加速"
    elif payload.get("ort_dml_provider_ready"):
        backend = "DirectML/D3D12 Provider 自检通过"
    elif payload.get("directml_runtime_ready"):
        backend = "DirectML 运行库已打包，望言OCR底层自动调度"
    else:
        backend = "CPU 兼容模式"
    requested_fps = payload.get("requested_fps")
    effective_fps = payload.get("fps")
    fps_text = str(effective_fps)
    if requested_fps and str(requested_fps) != str(effective_fps):
        fps_text = f"{requested_fps}->{effective_fps}"
    parts = [
        f"后端={backend}",
        f"fps={fps_text}",
        f"min_ms={payload.get('min_subtitle_ms')}",
        f"线程={payload.get('ocr_threads')}",
        f"优先级={payload.get('priority')}",
        f"CPU={payload.get('cpu_count')}",
        f"ORT providers={provider_text}",
        f"subocr.dll={'yes' if payload.get('subocr_dll') else 'no'}",
        f"DirectML.dll={'yes' if (payload.get('directml_dll') or payload.get('ort_directml_directml_dll')) else 'no'}",
    ]
    if payload.get("ort_version"):
        parts.append(f"ORT={payload.get('ort_version')}")
    if payload.get("ort_directml_dir"):
        parts.append(f"DirectML目录={payload.get('ort_directml_dir')}")
    if runtime_mode:
        parts.append(f"运行目录={runtime_mode}")
    if payload.get("accel_runtime_isolated"):
        parts.append("兼容加速包=yes")
    if backend_policy:
        hardware = backend_policy.get("hardware") if isinstance(backend_policy.get("hardware"), dict) else {}
        summary = str(hardware.get("summary") or "").strip()
        if summary:
            parts.append(f"硬件={summary[:160]}")
        reason = str(backend_policy.get("reason") or "").strip()
        if reason:
            parts.append(f"择优={reason}")
        samples = backend_policy.get("benchmark") if isinstance(backend_policy.get("benchmark"), list) else []
        measurements = []
        for sample in samples:
            if not isinstance(sample, dict) or not sample.get("ok"):
                continue
            backend_name = "DirectML" if str(sample.get("backend") or "").lower() == "auto" else "CPU"
            elapsed = sample.get("elapsed_seconds")
            if elapsed not in (None, ""):
                measurements.append(f"{backend_name}={elapsed}s")
        if measurements:
            parts.append("实测=" + "/".join(measurements[:2]))
    overlay_error = str(payload.get("accel_overlay_error") or "").strip()
    if overlay_error:
        parts.append(f"兼容包={overlay_error[:120]}")
    probe_error = str(payload.get("ort_probe_error") or "").strip()
    if probe_error and not providers:
        parts.append(f"Provider自检={probe_error[:120]}")
    return "OCR 硬件自检：" + "，".join(parts)


def build_funasr_runner_command():
    return modular_runner_registry.build_runner_command(
        FUNASR_RUNNER_FLAG,
        get_funasr_runner_path(),
        FUNASR_RUNNER_PATH,
    )


def get_funasr_runner_path():
    return modular_runner_registry.get_funasr_runner_path(FUNASR_RUNNER_PATH, BASE_DIR, RUNTIME_DIR)


def build_fast_asr_runner_command():
    return modular_runner_registry.build_runner_command(
        FAST_ASR_RUNNER_FLAG,
        get_fast_asr_runner_path(),
        FAST_ASR_RUNNER_PATH,
    )


def get_fast_asr_runner_path():
    return modular_runner_registry.get_fast_asr_runner_path(FAST_ASR_RUNNER_PATH, BASE_DIR, RUNTIME_DIR)


def resolve_subocr_runner_args(argv):
    return modular_runner_registry.resolve_runner_args(argv, SUBOCR_RUNNER_FLAG, "subocr_runner.py")


def resolve_funasr_runner_args(argv):
    return modular_runner_registry.resolve_runner_args(argv, FUNASR_RUNNER_FLAG, "funasr_runner.py")


def resolve_fast_asr_runner_args(argv):
    return modular_runner_registry.resolve_runner_args(argv, FAST_ASR_RUNNER_FLAG, "faster_whisper_runner.py")


def run_embedded_subocr_runner(argv):
    runner_path = get_subocr_runner_path()
    if not runner_path:
        print(json.dumps({"event": "error", "message": "缺少后台识别文件 subocr_runner.py。"}, ensure_ascii=True), flush=True)
        return 1
    spec = importlib.util.spec_from_file_location("shuying_subocr_runner", str(runner_path))
    if spec is None or spec.loader is None:
        print(json.dumps({"event": "error", "message": "无法加载后台识别文件 subocr_runner.py。"}, ensure_ascii=True), flush=True)
        return 1
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return int(module.main(argv) or 0)


def run_embedded_funasr_runner(argv):
    runner_path = get_funasr_runner_path()
    if not runner_path:
        print("funasr: missing funasr_runner.py", file=sys.stderr, flush=True)
        return 1
    spec = importlib.util.spec_from_file_location("shuying_funasr_runner", str(runner_path))
    if spec is None or spec.loader is None:
        print("funasr: cannot load funasr_runner.py", file=sys.stderr, flush=True)
        return 1
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return int(module.main(argv) or 0)


def run_embedded_fast_asr_runner(argv):
    runner_path = get_fast_asr_runner_path()
    if not runner_path:
        print("fast_asr: missing faster_whisper_runner.py", file=sys.stderr, flush=True)
        return 1
    spec = importlib.util.spec_from_file_location("shuying_fast_asr_runner", str(runner_path))
    if spec is None or spec.loader is None:
        print("fast_asr: cannot load faster_whisper_runner.py", file=sys.stderr, flush=True)
        return 1
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return int(module.main(argv) or 0)
