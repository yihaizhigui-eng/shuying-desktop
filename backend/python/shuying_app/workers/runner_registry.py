# -*- coding: utf-8 -*-
"""Embedded worker runner discovery and dispatch helpers."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


def first_existing_path(candidates):
    for path in candidates:
        try:
            path = Path(path)
            if path.exists():
                return path.resolve()
        except OSError:
            continue
    return None


def python_script_variants(path):
    path = Path(path)
    variants = [path]
    if path.suffix.lower() == ".py":
        variants.append(path.with_suffix(".pyc"))
        try:
            variants.extend(
                sorted(
                    (path.parent / "__pycache__").glob(f"{path.stem}.*.pyc"),
                    key=lambda item: item.stat().st_mtime,
                    reverse=True,
                )
            )
        except OSError:
            pass
    return variants


def build_runner_command(flag, runner_path, fallback_path):
    if getattr(sys, "frozen", False):
        return [sys.executable, flag]
    return [sys.executable, str(runner_path or fallback_path)]


def get_subocr_runner_path(subocr_runner_path, base_dir, runtime_dir):
    bundle_dir = Path(getattr(sys, "_MEIPASS", base_dir))
    return first_existing_path(
        [
            *python_script_variants(subocr_runner_path),
            *python_script_variants(bundle_dir / "subocr_runner.py"),
            *python_script_variants(Path(runtime_dir) / "subocr_runner.py"),
        ]
    )


def get_funasr_runner_path(funasr_runner_path, base_dir, runtime_dir):
    bundle_dir = Path(getattr(sys, "_MEIPASS", base_dir))
    return first_existing_path(
        [
            *python_script_variants(funasr_runner_path),
            *python_script_variants(bundle_dir / "funasr_runner.py"),
            *python_script_variants(Path(runtime_dir) / "funasr_runner.py"),
        ]
    )


def get_fast_asr_runner_path(fast_asr_runner_path, base_dir, runtime_dir):
    bundle_dir = Path(getattr(sys, "_MEIPASS", base_dir))
    return first_existing_path(
        [
            *python_script_variants(fast_asr_runner_path),
            *python_script_variants(bundle_dir / "faster_whisper_runner.py"),
            *python_script_variants(Path(runtime_dir) / "faster_whisper_runner.py"),
        ]
    )


def get_ort_directml_capi_dir(onnxruntime_accel_dirs, runtime_dir, base_dir):
    bundle_dir = Path(getattr(sys, "_MEIPASS", base_dir))
    candidates = [Path(path) / "onnxruntime" / "capi" for path in onnxruntime_accel_dirs]
    candidates.extend(
        [
            Path(runtime_dir) / "runtime_local" / "deps" / "vendor_onnxruntime_directml" / "onnxruntime" / "capi",
            bundle_dir / "runtime_local" / "deps" / "vendor_onnxruntime_directml" / "onnxruntime" / "capi",
            Path(base_dir) / "runtime_local" / "deps" / "vendor_onnxruntime_directml" / "onnxruntime" / "capi",
            Path(runtime_dir) / "vendor_onnxruntime_directml" / "onnxruntime" / "capi",
            bundle_dir / "vendor_onnxruntime_directml" / "onnxruntime" / "capi",
            Path(base_dir) / "vendor_onnxruntime_directml" / "onnxruntime" / "capi",
        ]
    )
    seen = set()
    for path in candidates:
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path
        key = str(resolved).lower()
        if key in seen:
            continue
        seen.add(key)
        if (resolved / "onnxruntime.dll").exists() and (resolved / "DirectML.dll").exists():
            return resolved
    return None


def append_subocr_acceleration_args(command, ort_directml_dir):
    if ort_directml_dir:
        command.extend(["--ort-directml-dir", str(ort_directml_dir)])
    return command


def resolve_runner_args(argv, flag, script_name):
    args = list(argv or [])
    if not args:
        return False, []
    first = str(args[0] or "")
    if first == flag:
        return True, args[1:]
    try:
        first_name = Path(first).name.lower()
        expected_name = script_name.lower()
        expected_compiled = str(Path(script_name).with_suffix(".pyc")).lower()
        if first_name in {expected_name, expected_compiled}:
            return True, args[1:]
    except (OSError, ValueError):
        pass
    return False, args


def run_python_module_main(runner_path, module_name, argv):
    spec = importlib.util.spec_from_file_location(module_name, str(runner_path))
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return int(module.main(argv) or 0)


def print_json_error(message):
    print(json.dumps({"event": "error", "message": message}, ensure_ascii=True), flush=True)
