# -*- coding: utf-8 -*-
import argparse
import ctypes
import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from copy import copy
from pathlib import Path


LANG_AUTO = -1
LANG_ZH = 0
DLL_DIRECTORY_HANDLES = []
MAX_PIPELINE_ANCHOR_ATTEMPTS = 1
MAX_EMPTY_DETECTED_ANCHOR_ATTEMPTS_BEFORE_DEFAULT = 1
DEFAULT_OCR_THREAD_LIMIT = 32
DEFAULT_ANCHOR_MAX_SEC = 24
DEFAULT_ANCHOR_TIMEOUT_SEC = 18
DEFAULT_ANCHOR_PROBE_CLIP_SECONDS = 12
MIN_ANCHOR_PROBE_GAP_SECONDS = 6
ANCHOR_PROBE_WINDOW_RATIOS = (("middle", 0.50), ("late", 0.84))
BACKEND_PROFILE_VERSION = 2
BACKEND_PROFILE_FILE_NAME = "profiles-v2.json"
BACKEND_CALIBRATION_MIN_VIDEO_SECONDS = 75.0
BACKEND_CALIBRATION_CLIP_SECONDS = 30.0
BACKEND_CALIBRATION_ANCHOR_SECONDS = 12
BACKEND_CALIBRATION_TIMEOUT_SECONDS = 90
BACKEND_WIN_MARGIN = 0.03
DEFAULT_FALLBACK_VIDEO_WIDTH = 1920
DEFAULT_FALLBACK_VIDEO_HEIGHT = 1080
OCR_SAFE_SAMPLE_TARGET = 2.0
OCR_SAFE_MIN_FPS = 8
PRIMARY_SUBTITLE_Y_BAND = (0.55, 0.95)
EXPANDED_SUBTITLE_Y_BAND = (0.45, 0.97)
SUBTITLE_X_SAFE_BAND = (0.08, 0.92)
EDGE_TEXT_X_BAND = (0.18, 0.82)
MIN_AUTO_ANCHOR_WIDTH_RATIO = 0.055
MIN_EDGE_ANCHOR_WIDTH_RATIO = 0.22
PIPELINE_ANCHOR_WIDTH_SCALE = 1.45
PIPELINE_ANCHOR_EXTRA_WIDTH_RATIO = 0.16
PIPELINE_ANCHOR_MIN_WIDTH_RATIO = 0.68
PIPELINE_ANCHOR_MAX_WIDTH_RATIO = 0.96
PIPELINE_ANCHOR_HEIGHT_SCALE = 1.55
PIPELINE_ANCHOR_EXTRA_HEIGHT_RATIO = 0.035
# Keep short, stable subtitles close to the native text box. A larger box is
# only needed when the evidence says subtitles may move vertically.
PIPELINE_ANCHOR_MIN_HEIGHT_RATIO = 0.09
PIPELINE_ANCHOR_DRIFT_MIN_HEIGHT_RATIO = 0.14
PIPELINE_ANCHOR_LONG_VIDEO_THRESHOLD_SECONDS = 120.0
PIPELINE_ANCHOR_BOTTOM_EDGE_TRIGGER_RATIO = 0.94
PIPELINE_ANCHOR_MAX_HEIGHT_RATIO = 0.18
# The automatic anchor scan may not see subtitles during its initial sample.
# Keep the fallback tall and low enough to include bottom-edge burned captions.
DEFAULT_SUBTITLE_CENTER_Y_RATIO = 0.90
DEFAULT_SUBTITLE_HEIGHT_RATIO = 0.12
MULTILINE_LAYOUT_SAMPLE_FPS = 1
MULTILINE_LAYOUT_MAX_FRAMES = 24
MULTILINE_LAYOUT_MAX_DIMENSION = 1280
MULTILINE_LAYOUT_MIN_SUPPORT_FRAMES = 2
MULTILINE_LAYOUT_MIN_SUPPORT_RATIO = 0.50
MULTILINE_LAYOUT_MIN_COOCCURRENCE_FRAMES = 2
MULTILINE_LAYOUT_MIN_COOCCURRENCE_SUPPORT_RATIO = 0.60
MULTILINE_LAYOUT_ROW_CENTER_HEIGHT_RATIO = 0.5
MULTILINE_LAYOUT_ROW_HEIGHT_RATIO = 0.5
MULTILINE_LAYOUT_ROW_WIDTH_GAP_RATIO = 1.0
MULTILINE_LAYOUT_CLUSTER_CENTER_HEIGHT_RATIO = 0.65
MULTILINE_LAYOUT_MIN_ROW_GAP_RATIO = 0.012
MULTILINE_LAYOUT_MAX_ROW_GAP_RATIO = 0.18
MULTILINE_LAYOUT_MIN_HORIZONTAL_OVERLAP = 0.35
MULTILINE_LAYOUT_SINGLE_MIN_WIDTH_RATIO = 0.12
MULTILINE_LAYOUT_PAIR_SINGLE_SUPPORT_RATIO = 0.60
MULTILINE_LAYOUT_PAIR_SINGLE_HEIGHT_RATIO = 0.50
MULTILINE_LAYOUT_PAIR_SINGLE_WIDTH_RATIO = 0.25
MULTILINE_LAYOUT_Y_BAND = (0.45, 0.995)
OCR_BACKEND_AUTO = "auto"
OCR_BACKEND_CPU = "cpu"
OCR_SAFE_FPS_FALSE_VALUES = {"0", "false", "no", "off"}
STAGE_CURVE_SAMPLE_INTERVAL_SECONDS = 10.0
STAGE_CURVE_MAX_SAMPLES = 180
CPU_RUNTIME_EXCLUDED_DLLS = {
    "directml.dll",
    "onnxruntime_providers_dml.dll",
}
CPU_RUNTIME_REQUIRED_DLLS = {
    "subocr.dll",
    "onnxruntime.dll",
    "opencv_world4100.dll",
}
ACCEL_RUNTIME_SOURCE_EXCLUDED_DLLS = {
    "directml.dll",
    "onnxruntime.dll",
    "onnxruntime_providers_dml.dll",
    "onnxruntime_providers_shared.dll",
}
ACCEL_RUNTIME_REQUIRED_SOURCE_DLLS = {
    "subocr.dll",
    "opencv_world4100.dll",
}
ACCEL_RUNTIME_REQUIRED_OVERLAY_DLLS = {
    "onnxruntime.dll",
    "directml.dll",
}
ACCEL_RUNTIME_OVERLAY_DLLS = (
    "onnxruntime.dll",
    "DirectML.dll",
    "onnxruntime_providers_shared.dll",
    "onnxruntime_providers_dml.dll",
)


def coerce_int(value, default, minimum=None, maximum=None):
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    if minimum is not None:
        number = max(minimum, number)
    if maximum is not None:
        number = min(maximum, number)
    return number


def coerce_float(value, default, minimum=None, maximum=None):
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = default
    if minimum is not None:
        number = max(minimum, number)
    if maximum is not None:
        number = min(maximum, number)
    return number


def env_int(name, default, minimum=None, maximum=None):
    return coerce_int(os.environ.get(name), default, minimum, maximum)


def env_is_enabled(name, default=True):
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return bool(default)
    return raw not in OCR_SAFE_FPS_FALSE_VALUES


def get_total_physical_memory_gb():
    if os.name != "nt":
        return 0.0

    class MemoryStatusEx(ctypes.Structure):
        _fields_ = [
            ("length", ctypes.c_ulong),
            ("memory_load", ctypes.c_ulong),
            ("total_phys", ctypes.c_ulonglong),
            ("avail_phys", ctypes.c_ulonglong),
            ("total_page_file", ctypes.c_ulonglong),
            ("avail_page_file", ctypes.c_ulonglong),
            ("total_virtual", ctypes.c_ulonglong),
            ("avail_virtual", ctypes.c_ulonglong),
            ("avail_extended_virtual", ctypes.c_ulonglong),
        ]

    try:
        status = MemoryStatusEx()
        status.length = ctypes.sizeof(MemoryStatusEx)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return float(status.total_phys) / float(1024**3)
    except Exception:
        pass
    return 0.0


def get_process_rss_bytes():
    """Return this runner's resident memory without adding a dependency."""
    if os.name == "nt":
        class ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("page_fault_count", ctypes.c_ulong),
                ("peak_working_set_size", ctypes.c_size_t),
                ("working_set_size", ctypes.c_size_t),
                ("quota_peak_paged_pool_usage", ctypes.c_size_t),
                ("quota_paged_pool_usage", ctypes.c_size_t),
                ("quota_peak_non_paged_pool_usage", ctypes.c_size_t),
                ("quota_non_paged_pool_usage", ctypes.c_size_t),
                ("pagefile_usage", ctypes.c_size_t),
                ("peak_pagefile_usage", ctypes.c_size_t),
            ]

        counters = ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        try:
            get_current_process = ctypes.windll.kernel32.GetCurrentProcess
            get_current_process.restype = ctypes.c_void_p
            get_process_memory_info = ctypes.windll.psapi.GetProcessMemoryInfo
            get_process_memory_info.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
            process = get_current_process()
            if get_process_memory_info(process, ctypes.byref(counters), counters.cb):
                return int(counters.working_set_size)
        except (AttributeError, ctypes.ArgumentError, OSError):
            return 0
        return 0
    try:
        page_count = int(Path("/proc/self/statm").read_text(encoding="ascii").split()[1])
        return page_count * int(os.sysconf("SC_PAGE_SIZE"))
    except (IndexError, OSError, ValueError):
        return 0


def get_physical_core_count():
    logical = max(int(os.cpu_count() or 1), 1)
    if os.name != "nt":
        return max(1, logical // 2 if logical >= 8 else logical)
    try:
        relation_processor_core = 0
        length = ctypes.c_ulong(0)
        kernel32 = ctypes.windll.kernel32
        kernel32.GetLogicalProcessorInformationEx(relation_processor_core, None, ctypes.byref(length))
        if length.value <= 0:
            return logical
        buffer = ctypes.create_string_buffer(length.value)
        if not kernel32.GetLogicalProcessorInformationEx(
            relation_processor_core,
            ctypes.byref(buffer),
            ctypes.byref(length),
        ):
            return logical
        offset = 0
        cores = 0
        while offset + 8 <= length.value:
            relationship = ctypes.c_ulong.from_buffer(buffer, offset).value
            size = ctypes.c_ulong.from_buffer(buffer, offset + 4).value
            if size < 8 or offset + size > length.value:
                break
            if relationship == relation_processor_core:
                cores += 1
            offset += size
        return max(cores, 1) if cores else logical
    except Exception:
        return logical


def get_ocr_worker_threads():
    env_value = os.environ.get("SHUYING_OCR_THREADS", "").strip()
    logical_count = max(int(os.cpu_count() or 4), 1)
    if env_value:
        return coerce_int(env_value, min(logical_count, DEFAULT_OCR_THREAD_LIMIT), 1, logical_count)
    cpu_count = max(1, min(get_physical_core_count(), logical_count))
    memory_gb = get_total_physical_memory_gb()
    memory_limit = DEFAULT_OCR_THREAD_LIMIT
    if memory_gb and memory_gb < 8:
        memory_limit = 4
    elif memory_gb and memory_gb < 16:
        memory_limit = 8
    if cpu_count <= 4:
        return max(2, cpu_count)
    return min(max(cpu_count, 4), DEFAULT_OCR_THREAD_LIMIT, memory_limit)


def get_default_ocr_backend():
    value = (os.environ.get("SHUYING_SUBOCR_BACKEND", "").strip().lower() or "auto")
    if value in {"auto", "directml", "dml", "gpu"}:
        return OCR_BACKEND_AUTO
    return OCR_BACKEND_CPU


def normalize_subocr_backend(value):
    return OCR_BACKEND_CPU if str(value or "").strip().lower() == OCR_BACKEND_CPU else OCR_BACKEND_AUTO


def should_use_safe_effective_fps():
    value = os.environ.get("SHUYING_OCR_SAFE_FPS", "1").strip().lower()
    return value not in OCR_SAFE_FPS_FALSE_VALUES


def should_use_accel_runtime_overlay():
    value = os.environ.get("SHUYING_SUBOCR_ACCEL_OVERLAY", "1").strip().lower()
    return value not in OCR_SAFE_FPS_FALSE_VALUES


def should_expand_manual_subtitle_region():
    value = os.environ.get("SHUYING_OCR_MANUAL_REGION_EXPAND", "1").strip().lower()
    return value not in OCR_SAFE_FPS_FALSE_VALUES


def should_probe_onnxruntime_providers():
    """Keep the optional Python provider import out of the OCR hot path.

    The native SubtitleOCR DLL selects and loads its own runtime.  Importing
    Python ONNX Runtime in a second process only enriches diagnostics; it does
    not configure the DLL or alter the frames passed to it.  Make that costly
    self-check opt-in for troubleshooting.
    """
    return env_is_enabled("SHUYING_OCR_PROBE_ORT_PROVIDER", default=False)


def choose_effective_ocr_fps(requested_fps, min_subtitle_ms):
    requested = coerce_int(requested_fps, 12, 1, 60)
    if not should_use_safe_effective_fps():
        return requested
    min_ms = coerce_int(min_subtitle_ms, 250, 100, 10000)
    coverage_fps = int(math.ceil((OCR_SAFE_SAMPLE_TARGET * 1000.0) / float(min_ms)))
    safe_cap = max(OCR_SAFE_MIN_FPS, min(60, coverage_fps))
    if requested <= safe_cap:
        return requested
    return safe_cap


def choose_anchor_scan_max_sec(args):
    default_value = env_int("SHUYING_OCR_ANCHOR_MAX_SEC", DEFAULT_ANCHOR_MAX_SEC, 1, 600)
    requested = coerce_int(getattr(args, "anchor_max_sec", None), default_value, 1, 600)
    full_limit = coerce_int(getattr(args, "max_sec", requested), requested, 1, 24 * 3600)
    return max(1, min(requested, full_limit))


def choose_anchor_timeout_sec(args):
    default_value = env_int("SHUYING_OCR_ANCHOR_TIMEOUT_SEC", DEFAULT_ANCHOR_TIMEOUT_SEC, 0, 3600)
    timeout = coerce_int(getattr(args, "anchor_timeout_sec", None), default_value, 0, 3600)
    return timeout if timeout > 0 else None


def choose_pipeline_attempt_limit(_requested_attempts):
    """A full-video OCR pipeline is single-pass regardless of input length."""
    return 1


def get_arg_or_env_int(args, attr_name, env_name, default=0, minimum=0, maximum=20000):
    value = getattr(args, attr_name, 0)
    if not value:
        value = os.environ.get(env_name, "")
    return coerce_int(value, default, minimum, maximum)


def set_env_default(name, value):
    current = os.environ.get(name, "").strip()
    if current:
        return current
    os.environ[name] = str(value)
    return str(value)


def add_path_once(path):
    path = Path(path)
    if not path.exists():
        return False
    text = str(path)
    parts = [part for part in os.environ.get("PATH", "").split(os.pathsep) if part]
    if text.lower() not in [part.lower() for part in parts]:
        os.environ["PATH"] = text + os.pathsep + os.environ.get("PATH", "")
    return True


def add_dll_search_dir(path):
    path = Path(path)
    if not path.exists():
        return False
    add_path_once(path)
    if hasattr(os, "add_dll_directory"):
        try:
            DLL_DIRECTORY_HANDLES.append(os.add_dll_directory(str(path)))
        except Exception:
            return False
    return True


def resolve_ort_directml_dir(args):
    if str(getattr(args, "backend", OCR_BACKEND_AUTO) or OCR_BACKEND_AUTO).lower() == OCR_BACKEND_CPU:
        return None
    raw = str(getattr(args, "ort_directml_dir", "") or os.environ.get("SHUYING_ORT_DIRECTML_DIR", "") or "").strip()
    if not raw:
        return None
    path = Path(raw)
    if path.exists():
        return path.resolve()
    return None


def configure_ort_python_path(ort_directml_dir):
    if not ort_directml_dir:
        return None
    capi_dir = Path(ort_directml_dir)
    package_root = None
    if capi_dir.name.lower() == "capi" and capi_dir.parent.name.lower() == "onnxruntime":
        package_root = capi_dir.parent.parent
    elif (capi_dir / "onnxruntime").exists():
        package_root = capi_dir
    if package_root and package_root.exists():
        text = str(package_root)
        if text not in sys.path:
            sys.path.insert(0, text)
        return package_root
    return None


def configure_runtime_environment(subocr_dir, args):
    threads = get_ocr_worker_threads()
    backend = str(getattr(args, "backend", OCR_BACKEND_AUTO) or OCR_BACKEND_AUTO).lower()
    ort_directml_dir = resolve_ort_directml_dir(args)
    configured = {
        "requested_backend": backend,
        "ocr_threads": threads,
        "omp_threads": set_env_default("OMP_NUM_THREADS", threads),
        "mkl_threads": set_env_default("MKL_NUM_THREADS", threads),
        "openblas_threads": set_env_default("OPENBLAS_NUM_THREADS", threads),
        "numexpr_threads": set_env_default("NUMEXPR_NUM_THREADS", threads),
        "omp_dynamic": set_env_default("OMP_DYNAMIC", "FALSE"),
        "omp_wait_policy": set_env_default("OMP_WAIT_POLICY", "ACTIVE"),
    }
    configure_ort_python_path(ort_directml_dir)
    if ort_directml_dir and not (subocr_dir / "DirectML.dll").exists():
        configured["ort_directml_dir"] = str(ort_directml_dir)
        configured["path_includes_ort_directml"] = add_path_once(ort_directml_dir)
    elif ort_directml_dir:
        configured["ort_directml_dir"] = str(ort_directml_dir)
        configured["path_includes_ort_directml"] = False
    configured["path_includes_subocr"] = add_path_once(subocr_dir)
    return configured


def runtime_file_signature(path):
    path = Path(path)
    stat = path.stat()
    return f"{path.name.casefold()}-{stat.st_size:x}-{stat.st_mtime_ns:x}"


def runtime_cache_root(kind):
    return Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "ShuYingAI" / "runtime" / kind


def subocr_temp_parent():
    parent = Path(os.environ.get("SHUYING_OCR_TEMP_PARENT") or tempfile.gettempdir())
    parent.mkdir(parents=True, exist_ok=True)
    return parent


def backend_profile_path():
    return runtime_cache_root("subocr_backend_profiles") / BACKEND_PROFILE_FILE_NAME


def load_backend_profiles():
    path = backend_profile_path()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return {"version": BACKEND_PROFILE_VERSION, "profiles": {}}
    if not isinstance(payload, dict) or int(payload.get("version") or 0) != BACKEND_PROFILE_VERSION:
        return {"version": BACKEND_PROFILE_VERSION, "profiles": {}}
    profiles = payload.get("profiles")
    if not isinstance(profiles, dict):
        profiles = {}
    return {"version": BACKEND_PROFILE_VERSION, "profiles": profiles}


def save_backend_profile(fingerprint, profile):
    fingerprint = str(fingerprint or "").strip()
    if not fingerprint or not isinstance(profile, dict):
        return False
    path = backend_profile_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = load_backend_profiles()
        profiles = dict(payload.get("profiles") or {})
        profiles[fingerprint] = dict(profile)
        # Keep the cache small and leave the newest hardware/runtime profiles intact.
        if len(profiles) > 24:
            ordered = sorted(
                profiles.items(),
                key=lambda item: str((item[1] or {}).get("measured_at") or ""),
                reverse=True,
            )[:24]
            profiles = dict(ordered)
        output = {"version": BACKEND_PROFILE_VERSION, "profiles": profiles}
        temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        temporary.write_text(json.dumps(output, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        os.replace(temporary, path)
        return True
    except OSError:
        return False


def graphics_vendor(name, pnp_device_id=""):
    text = f"{name or ''} {pnp_device_id or ''}".casefold()
    if "ven_10de" in text or "nvidia" in text:
        return "nvidia"
    if "ven_1002" in text or "amd" in text or "radeon" in text:
        return "amd"
    if "ven_8086" in text or "intel" in text or "iris" in text or "uhd" in text:
        return "intel"
    if "qualcomm" in text or "adreno" in text:
        return "qualcomm"
    return "other"


def collect_graphics_adapters():
    """Return a stable, non-sensitive adapter/driver description for profiling."""
    if os.name != "nt":
        return []
    powershell = Path(os.environ.get("SystemRoot") or "C:\\Windows") / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    if not powershell.is_file():
        powershell = Path("powershell.exe")
    command = (
        "$ErrorActionPreference='Stop'; "
        "Get-CimInstance Win32_VideoController | "
        "Select-Object Name,DriverVersion,PNPDeviceID,AdapterRAM | ConvertTo-Json -Compress"
    )
    try:
        result = subprocess.run(
            [str(powershell), "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )
        if result.returncode != 0:
            return []
        payload = json.loads((result.stdout or "").strip() or "[]")
    except (OSError, ValueError, json.JSONDecodeError, subprocess.TimeoutExpired):
        return []
    rows = payload if isinstance(payload, list) else [payload]
    adapters = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = str(row.get("Name") or "").strip()
        driver = str(row.get("DriverVersion") or "").strip()
        pnp_device_id = str(row.get("PNPDeviceID") or "").strip()
        if not (name or driver or pnp_device_id):
            continue
        adapters.append(
            {
                "vendor": graphics_vendor(name, pnp_device_id),
                "name": name[:160],
                "driver": driver[:80],
                "pnp": pnp_device_id[:220],
                "memory_bytes": coerce_int(row.get("AdapterRAM"), 0, 0),
            }
        )
    return sorted(adapters, key=lambda item: (item["vendor"], item["name"], item["driver"], item["pnp"]))


def file_signature_or_empty(path):
    try:
        return runtime_file_signature(path)
    except OSError:
        return ""


def backend_profile_context(source_subocr_dir, args):
    source_subocr_dir = Path(source_subocr_dir).resolve()
    ort_directml_dir = resolve_ort_directml_dir(args)
    runtime_files = [
        file_signature_or_empty(source_subocr_dir / "subocr.dll"),
        file_signature_or_empty(source_subocr_dir / "onnxruntime.dll"),
        file_signature_or_empty(source_subocr_dir / "DirectML.dll"),
        file_signature_or_empty(source_subocr_dir / "alg-resources" / "models" / "rec_v3_zh_b1_960_fp16.onnx"),
        file_signature_or_empty(source_subocr_dir / "alg-resources" / "keys" / "keys_zh.txt"),
    ]
    if ort_directml_dir:
        runtime_files.extend(
            [
                file_signature_or_empty(ort_directml_dir / "onnxruntime.dll"),
                file_signature_or_empty(ort_directml_dir / "DirectML.dll"),
            ]
        )
    return {
        "platform": platform.platform(),
        "architecture": platform.machine(),
        "logical_cpu_count": int(os.cpu_count() or 0),
        "physical_cpu_count": int(get_physical_core_count()),
        "adapters": collect_graphics_adapters(),
        "runtime_files": [item for item in runtime_files if item],
        "fps": int(getattr(args, "effective_fps", getattr(args, "fps", 0)) or 0),
        "min_subtitle_ms": int(getattr(args, "min_subtitle_ms", 0) or 0),
    }


def backend_profile_fingerprint(context):
    encoded = json.dumps(context or {}, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:32]


def hardware_summary(adapters):
    adapters = adapters if isinstance(adapters, list) else []
    if not adapters:
        return "未识别显卡"
    labels = []
    for adapter in adapters[:3]:
        vendor = str(adapter.get("vendor") or "other").upper()
        name = str(adapter.get("name") or "").strip()
        labels.append(f"{vendor}{f' {name}' if name else ''}".strip())
    return " / ".join(labels)


def public_backend_policy(policy):
    policy = policy if isinstance(policy, dict) else {}
    hardware = policy.get("hardware") if isinstance(policy.get("hardware"), dict) else {}
    samples = []
    for sample in policy.get("benchmark") or []:
        if not isinstance(sample, dict):
            continue
        samples.append(
            {
                "backend": str(sample.get("backend") or ""),
                "ok": bool(sample.get("ok")),
                "elapsed_seconds": coerce_float(sample.get("elapsed_seconds"), 0.0, 0.0),
                "video_seconds": coerce_float(sample.get("video_seconds"), 0.0, 0.0),
                "line_count": coerce_int(sample.get("line_count"), 0, 0),
                "error": str(sample.get("error") or "")[:180],
            }
        )
    adapters = []
    for adapter in hardware.get("adapters") or []:
        if not isinstance(adapter, dict):
            continue
        adapters.append(
            {
                "vendor": str(adapter.get("vendor") or ""),
                "name": str(adapter.get("name") or "")[:160],
                "driver": str(adapter.get("driver") or "")[:80],
            }
        )
    return {
        "requested_backend": str(policy.get("requested_backend") or OCR_BACKEND_AUTO),
        "selected_backend": str(policy.get("selected_backend") or OCR_BACKEND_AUTO),
        "source": str(policy.get("source") or ""),
        "reason": str(policy.get("reason") or "")[:180],
        "hardware": {"summary": str(hardware.get("summary") or ""), "adapters": adapters},
        "benchmark": samples,
        "measured_at": str(policy.get("measured_at") or ""),
    }


def cpu_runtime_cache_dir(subocr_dir):
    subocr_dir = Path(subocr_dir).resolve()
    signature_parts = []
    for name in sorted(CPU_RUNTIME_REQUIRED_DLLS):
        path = subocr_dir / name
        if not path.is_file():
            raise FileNotFoundError(f"CPU 兼容运行库缺少文件：{path}")
        signature_parts.append(runtime_file_signature(path))
    signature = hashlib.sha256("|".join(signature_parts).encode("utf-8")).hexdigest()[:20]
    return runtime_cache_root("subocr_cpu") / signature


def copy_runtime_file(source, target):
    source = Path(source)
    target = Path(target)
    try:
        if target.is_file() and target.stat().st_size == source.stat().st_size:
            return
    except OSError:
        pass
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        shutil.copy2(source, temporary)
        os.replace(temporary, target)
    except PermissionError:
        if not target.is_file() or target.stat().st_size != source.stat().st_size:
            raise
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass


def prepare_cpu_runtime(subocr_dir):
    subocr_dir = Path(subocr_dir).resolve()
    target_dir = cpu_runtime_cache_dir(subocr_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    copied_names = set()
    for source in subocr_dir.glob("*.dll"):
        name_key = source.name.casefold()
        if name_key in CPU_RUNTIME_EXCLUDED_DLLS:
            continue
        copy_runtime_file(source, target_dir / source.name)
        copied_names.add(name_key)
    missing = sorted(name for name in CPU_RUNTIME_REQUIRED_DLLS if name.casefold() not in copied_names)
    if missing:
        raise FileNotFoundError("CPU 兼容运行库不完整：" + "、".join(missing))
    for excluded_name in CPU_RUNTIME_EXCLUDED_DLLS:
        excluded_path = target_dir / excluded_name
        try:
            excluded_path.unlink(missing_ok=True)
        except OSError:
            pass
    return target_dir.resolve()


def accel_runtime_cache_dir(subocr_dir, ort_directml_dir):
    subocr_dir = Path(subocr_dir).resolve()
    ort_directml_dir = Path(ort_directml_dir).resolve()
    signature_parts = []
    for source in sorted(subocr_dir.glob("*.dll"), key=lambda item: item.name.casefold()):
        if source.name.casefold() in ACCEL_RUNTIME_SOURCE_EXCLUDED_DLLS:
            continue
        signature_parts.append("src:" + runtime_file_signature(source))
    for name in ACCEL_RUNTIME_OVERLAY_DLLS:
        overlay = ort_directml_dir / name
        if overlay.is_file():
            signature_parts.append("ort:" + runtime_file_signature(overlay))
    for name in sorted(ACCEL_RUNTIME_REQUIRED_SOURCE_DLLS):
        if not (subocr_dir / name).is_file():
            raise FileNotFoundError(f"OCR accel runtime missing source file: {subocr_dir / name}")
    for name in sorted(ACCEL_RUNTIME_REQUIRED_OVERLAY_DLLS):
        if not (ort_directml_dir / name).is_file():
            raise FileNotFoundError(f"OCR accel runtime missing bundled DirectML file: {ort_directml_dir / name}")
    signature = hashlib.sha256("|".join(signature_parts).encode("utf-8")).hexdigest()[:20]
    return runtime_cache_root("subocr_accel") / signature


def prepare_accel_runtime(subocr_dir, ort_directml_dir):
    subocr_dir = Path(subocr_dir).resolve()
    ort_directml_dir = Path(ort_directml_dir).resolve()
    target_dir = accel_runtime_cache_dir(subocr_dir, ort_directml_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    copied_names = set()
    for source in sorted(subocr_dir.glob("*.dll"), key=lambda item: item.name.casefold()):
        name_key = source.name.casefold()
        if name_key in ACCEL_RUNTIME_SOURCE_EXCLUDED_DLLS:
            continue
        copy_runtime_file(source, target_dir / source.name)
        copied_names.add(name_key)
    for name in ACCEL_RUNTIME_OVERLAY_DLLS:
        source = ort_directml_dir / name
        if not source.is_file():
            continue
        copy_runtime_file(source, target_dir / source.name)
        copied_names.add(name.casefold())
    missing_source = sorted(name for name in ACCEL_RUNTIME_REQUIRED_SOURCE_DLLS if name.casefold() not in copied_names)
    missing_overlay = sorted(name for name in ACCEL_RUNTIME_REQUIRED_OVERLAY_DLLS if name.casefold() not in copied_names)
    if missing_source or missing_overlay:
        raise FileNotFoundError("OCR accel runtime incomplete: " + ", ".join([*missing_source, *missing_overlay]))
    return target_dir.resolve()


def prepare_runtime_subocr_dir(source_subocr_dir, args):
    backend = str(getattr(args, "backend", OCR_BACKEND_AUTO) or OCR_BACKEND_AUTO).lower()
    if backend == OCR_BACKEND_CPU:
        args.runtime_mode = "isolated_cpu"
        args.accel_overlay_error = ""
        return prepare_cpu_runtime(source_subocr_dir)
    args.runtime_mode = "source_auto"
    args.accel_overlay_error = ""
    if not should_use_accel_runtime_overlay():
        args.runtime_mode = "source_auto_overlay_disabled"
        return Path(source_subocr_dir).resolve()
    ort_directml_dir = resolve_ort_directml_dir(args)
    if not ort_directml_dir:
        args.runtime_mode = "source_auto_no_bundled_directml"
        return Path(source_subocr_dir).resolve()
    try:
        runtime_dir = prepare_accel_runtime(source_subocr_dir, ort_directml_dir)
        args.runtime_mode = "bundled_directml_overlay"
        return runtime_dir
    except Exception as error:
        args.runtime_mode = "source_auto_overlay_failed"
        args.accel_overlay_error = str(error)
        return Path(source_subocr_dir).resolve()


def boost_process_priority():
    if os.name != "nt":
        return "default"
    priority = os.environ.get("SHUYING_OCR_PRIORITY", "above_normal").strip().lower()
    priority_map = {
        "normal": 0x00000020,
        "above_normal": 0x00008000,
        "high": 0x00000080,
    }
    priority_class = priority_map.get(priority, priority_map["above_normal"])
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        kernel32.SetPriorityClass.restype = ctypes.c_int
        handle = kernel32.GetCurrentProcess()
        if kernel32.SetPriorityClass(handle, priority_class):
            return priority if priority in priority_map else "above_normal"
    except Exception:
        pass
    return "default"


def probe_onnxruntime_providers(ort_directml_dir):
    if not ort_directml_dir:
        return {
            "ort_available_providers": [],
            "ort_version": "",
            "ort_module": "",
            "ort_probe_error": "未提供 DirectML 运行库目录",
        }
    if getattr(sys, "frozen", False):
        return {
            "ort_available_providers": [],
            "ort_version": "",
            "ort_module": "",
            "ort_probe_error": "打包 OCR 子进程跳过 Provider 导入自检，避免预加载不匹配的 onnxruntime.dll",
        }
    code = r"""
import json
import os
import sys
from pathlib import Path
ort_dir = Path(sys.argv[1])
package_root = ort_dir.parent.parent if ort_dir.name.lower() == "capi" and ort_dir.parent.name.lower() == "onnxruntime" else ort_dir
sys.path.insert(0, str(package_root))
os.environ["PATH"] = str(ort_dir) + os.pathsep + os.environ.get("PATH", "")
if hasattr(os, "add_dll_directory"):
    os.add_dll_directory(str(ort_dir))
try:
    import onnxruntime as ort
    payload = {
        "ort_available_providers": list(ort.get_available_providers() or []),
        "ort_version": str(getattr(ort, "__version__", "") or ""),
        "ort_module": str(Path(getattr(ort, "__file__", "") or "").resolve()),
        "ort_probe_error": "",
    }
except Exception as error:
    payload = {
        "ort_available_providers": [],
        "ort_version": "",
        "ort_module": "",
        "ort_probe_error": str(error),
    }
print(json.dumps(payload, ensure_ascii=False))
"""
    try:
        result = subprocess.run(
            [sys.executable, "-c", code, str(ort_directml_dir)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )
        payload = json.loads((result.stdout or "{}").strip() or "{}")
        if result.returncode != 0 and not payload.get("ort_probe_error"):
            payload["ort_probe_error"] = (result.stderr or "").strip()
        return payload
    except Exception as error:
        return {
            "ort_available_providers": [],
            "ort_version": "",
            "ort_module": "",
            "ort_probe_error": str(error),
        }


def build_runtime_diagnostics(source_subocr_dir, runtime_subocr_dir, args):
    source_subocr_dir = Path(source_subocr_dir).resolve()
    runtime_subocr_dir = Path(runtime_subocr_dir).resolve()
    backend = normalize_subocr_backend(getattr(args, "backend", OCR_BACKEND_AUTO))
    requested_backend = normalize_subocr_backend(getattr(args, "requested_backend", backend))
    ort_directml_dir = resolve_ort_directml_dir(args)
    provider_probe_deferred = not should_probe_onnxruntime_providers()
    providers = (
        {
            "ort_available_providers": [],
            "ort_version": "",
            "ort_module": "",
            "ort_probe_error": "deferred_for_ocr_startup_throughput",
        }
        if provider_probe_deferred
        else probe_onnxruntime_providers(ort_directml_dir)
    )
    subocr_onnxruntime = runtime_subocr_dir / "onnxruntime.dll"
    subocr_directml = runtime_subocr_dir / "DirectML.dll"
    dml_provider = runtime_subocr_dir / "onnxruntime_providers_dml.dll"
    ort_onnxruntime = ort_directml_dir / "onnxruntime.dll" if ort_directml_dir else None
    ort_directml = ort_directml_dir / "DirectML.dll" if ort_directml_dir else None
    ort_shared = ort_directml_dir / "onnxruntime_providers_shared.dll" if ort_directml_dir else None
    ort_dml_provider = ort_directml_dir / "onnxruntime_providers_dml.dll" if ort_directml_dir else None
    ort_dml_provider_ready = "DmlExecutionProvider" in providers.get("ort_available_providers", [])
    directml_runtime_ready = (
        backend != OCR_BACKEND_CPU
        and subocr_onnxruntime.exists()
        and (subocr_directml.exists() or bool(ort_directml and ort_directml.exists()))
    )
    effective_device = -1 if backend == OCR_BACKEND_CPU else int(args.device)
    return {
        "video_name": Path(args.video).name,
        "fps": int(getattr(args, "effective_fps", args.fps)),
        "requested_fps": int(getattr(args, "requested_fps", args.fps)),
        "safe_fps_enabled": bool(getattr(args, "safe_fps_enabled", should_use_safe_effective_fps())),
        "safe_sample_target": OCR_SAFE_SAMPLE_TARGET,
        "effective_min_subtitle_samples": round(
            float(getattr(args, "effective_fps", args.fps)) * float(args.min_subtitle_ms) / 1000.0,
            3,
        ),
        "anchor_max_sec": int(getattr(args, "effective_anchor_max_sec", DEFAULT_ANCHOR_MAX_SEC) or 0),
        "anchor_timeout_sec": int(getattr(args, "effective_anchor_timeout_sec", DEFAULT_ANCHOR_TIMEOUT_SEC) or 0),
        "video_width": int(get_arg_or_env_int(args, "video_width", "SHUYING_OCR_VIDEO_WIDTH", 0, 0, 20000)),
        "video_height": int(get_arg_or_env_int(args, "video_height", "SHUYING_OCR_VIDEO_HEIGHT", 0, 0, 20000)),
        "min_subtitle_ms": int(args.min_subtitle_ms),
        "max_anchor_attempts": int(args.max_anchor_attempts),
        "device": int(args.device),
        "effective_device": effective_device,
        "requested_backend": requested_backend,
        "effective_backend": OCR_BACKEND_CPU if backend == OCR_BACKEND_CPU else "directml",
        "cpu_count": os.cpu_count() or 0,
        "physical_core_count": get_physical_core_count(),
        "total_memory_gb": round(get_total_physical_memory_gb(), 2),
        "platform": platform.platform(),
        "subocr_dir": str(source_subocr_dir),
        "runtime_subocr_dir": str(runtime_subocr_dir),
        "runtime_mode": str(getattr(args, "runtime_mode", "") or ""),
        "accel_runtime_isolated": backend != OCR_BACKEND_CPU and runtime_subocr_dir != source_subocr_dir,
        "accel_overlay_error": str(getattr(args, "accel_overlay_error", "") or "")[:300],
        "cpu_runtime_isolated": backend == OCR_BACKEND_CPU and runtime_subocr_dir != source_subocr_dir,
        "subocr_dll": (runtime_subocr_dir / "subocr.dll").exists(),
        "onnxruntime_dll": subocr_onnxruntime.exists(),
        "directml_dll": subocr_directml.exists(),
        "dml_provider_dll": dml_provider.exists(),
        "ort_directml_dir": str(ort_directml_dir or ""),
        "ort_directml_dir_exists": bool(ort_directml_dir and ort_directml_dir.exists()),
        "ort_directml_onnxruntime_dll": bool(ort_onnxruntime and ort_onnxruntime.exists()),
        "ort_directml_directml_dll": bool(ort_directml and ort_directml.exists()),
        "ort_directml_shared_dll": bool(ort_shared and ort_shared.exists()),
        "ort_directml_dml_provider_dll": bool(ort_dml_provider and ort_dml_provider.exists()),
        "directml_runtime_ready": bool(directml_runtime_ready),
        "ort_dml_provider_ready": bool(ort_dml_provider_ready),
        "ort_probe_deferred": bool(provider_probe_deferred),
        "ocr_acceleration_backend": "CPU 实测最优" if (
            backend == OCR_BACKEND_CPU
            and str((getattr(args, "backend_policy", {}) or {}).get("source") or "") in {"calibrated", "cached_measurement"}
        ) else "CPU 兼容模式" if backend == OCR_BACKEND_CPU else (
            "DirectML 运行库可用" if (directml_runtime_ready or ort_dml_provider_ready) else "自动兼容模式"
        ),
        "backend_policy": public_backend_policy(getattr(args, "backend_policy", {})),
        **providers,
    }


class SubtitleAnchor(ctypes.Structure):
    _fields_ = [
        ("center_x", ctypes.c_int),
        ("center_y", ctypes.c_int),
        ("height", ctypes.c_int),
        ("lang", ctypes.c_int),
        ("is_primary", ctypes.c_int),
        ("avg_width", ctypes.c_int),
        ("min_width", ctypes.c_int),
        ("mid_width", ctypes.c_int),
        ("max_width", ctypes.c_int),
    ]


class SubtitleAnchorArray(ctypes.Structure):
    _fields_ = [
        ("size", ctypes.c_size_t),
        ("data", ctypes.POINTER(SubtitleAnchor)),
    ]


class CharArray(ctypes.Structure):
    _fields_ = [
        ("size", ctypes.c_size_t),
        ("data", ctypes.POINTER(ctypes.c_char)),
    ]


class CStringArray(ctypes.Structure):
    _fields_ = [
        ("size", ctypes.c_size_t),
        ("data", ctypes.POINTER(CharArray)),
    ]


class Subtitle(ctypes.Structure):
    _fields_ = [
        ("start_us", ctypes.c_int64),
        ("end_us", ctypes.c_int64),
        ("cstringArray", CStringArray),
    ]


class SubtitleArray(ctypes.Structure):
    _fields_ = [
        ("size", ctypes.c_size_t),
        ("data", ctypes.POINTER(Subtitle)),
    ]


class BoundingBox(ctypes.Structure):
    _fields_ = [
        ("center_x", ctypes.c_int),
        ("center_y", ctypes.c_int),
        ("width", ctypes.c_int),
        ("height", ctypes.c_int),
    ]


class BoundingBoxArray(ctypes.Structure):
    _fields_ = [
        ("size", ctypes.c_size_t),
        ("data", ctypes.POINTER(BoundingBox)),
    ]


class CVImage(ctypes.Structure):
    _fields_ = [
        ("data", ctypes.c_void_p),
        ("width", ctypes.c_int),
        ("height", ctypes.c_int),
        ("cv_type", ctypes.c_int),
        ("bytes_per_row", ctypes.c_int),
    ]


class MultilineLayoutError(RuntimeError):
    pass


class SubocrProgress(ctypes.Structure):
    _fields_ = [
        ("is_finished", ctypes.c_int),
        ("start_us", ctypes.c_int64),
        ("current_us", ctypes.c_int64),
        ("duration_us", ctypes.c_int64),
        ("speed_up", ctypes.c_double),
    ]


def emit(event, **payload):
    payload["event"] = event
    print(json.dumps(payload, ensure_ascii=True), flush=True)


def stage_metrics_report(metrics):
    metrics = metrics if isinstance(metrics, dict) else {}
    return {
        key: metrics[key]
        for key in (
            "elapsed_seconds",
            "poll_count",
            "subtitle_query_count",
            "subtitle_batch_count",
            "subtitle_count",
            "line_count",
            "subtitle_batch_max_size",
            "subtitle_batch_average_size",
            "current_us",
            "duration_us",
            "speed_up",
            "estimated_sampled_frames",
            "estimated_sampled_frames_per_second",
            "rss_start_mb",
            "rss_end_mb",
            "rss_peak_mb",
            "curve",
        )
        if key in metrics
    }


def emit_done(args, *, text="", message="", started_at=None, metrics=None):
    metrics = dict(metrics or {})
    elapsed_seconds = max(0.0, time.perf_counter() - float(started_at or time.perf_counter()))
    current_us = max(0, int(metrics.get("current_us") or 0))
    duration_us = max(0, int(metrics.get("duration_us") or 0))
    processed_seconds = current_us / 1_000_000.0
    wall_speed_up = processed_seconds / elapsed_seconds if elapsed_seconds > 0 else 0.0
    native_speed_up = float(metrics.get("speed_up") or 0.0)
    backend = normalize_subocr_backend(getattr(args, "backend", OCR_BACKEND_AUTO))
    effective_device = -1 if backend == OCR_BACKEND_CPU else int(getattr(args, "device", 0) or 0)
    emit(
        "done",
        text=str(text or ""),
        message=str(message or ""),
        performance={
            "elapsed_seconds": round(elapsed_seconds, 3),
            "processed_seconds": round(processed_seconds, 3),
            "video_seconds": round(duration_us / 1_000_000.0, 3),
            # The native progress estimate can be optimistic because it omits
            # model startup, decode, and device submission. Public progress
            # must use wall-clock throughput.
            "speed_up": round(wall_speed_up, 3),
            "native_speed_up": round(native_speed_up, 3),
            "requested_fps": int(getattr(args, "requested_fps", getattr(args, "fps", 0)) or 0),
            "effective_fps": int(getattr(args, "effective_fps", getattr(args, "fps", 0)) or 0),
            "backend": backend,
            "effective_backend": OCR_BACKEND_CPU if backend == OCR_BACKEND_CPU else "directml",
            "effective_device": effective_device,
            "runtime_mode": str(getattr(args, "runtime_mode", "") or ""),
            "stages": metrics.get("stages") or {"pipeline": stage_metrics_report(metrics)},
        },
    )


def encode_path(path):
    return str(path).encode("utf-8")


def us_to_stamp(us):
    total_ms = max(int(us / 1000), 0)
    ms = total_ms % 1000
    total_seconds = total_ms // 1000
    seconds = total_seconds % 60
    total_minutes = total_seconds // 60
    minutes = total_minutes % 60
    hours = total_minutes // 60
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{ms:03d}"
    return f"{minutes:02d}:{seconds:02d}.{ms:03d}"


def configure_dll(dll):
    dll.subocr_init.argtypes = [ctypes.c_char_p, ctypes.c_int]
    dll.subocr_init.restype = ctypes.c_void_p

    dll.subocr_deinit.argtypes = [ctypes.c_void_p]
    dll.subocr_deinit.restype = None

    dll.subocr_start_predet.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int64, ctypes.c_int]
    dll.subocr_start_predet.restype = ctypes.c_int

    dll.subocr_start_pipeline.argtypes = [
        ctypes.c_void_p,
        ctypes.c_char_p,
        ctypes.c_int,
        SubtitleAnchorArray,
        ctypes.c_int64,
    ]
    dll.subocr_start_pipeline.restype = ctypes.c_int

    dll.subocr_query_progress.argtypes = [ctypes.c_void_p]
    dll.subocr_query_progress.restype = SubocrProgress

    dll.subocr_query_anchors.argtypes = [ctypes.c_void_p]
    dll.subocr_query_anchors.restype = SubtitleAnchorArray

    dll.subocr_query_new_subtitles.argtypes = [ctypes.c_void_p]
    dll.subocr_query_new_subtitles.restype = SubtitleArray

    dll.subocr_stop_all.argtypes = [ctypes.c_void_p]
    dll.subocr_stop_all.restype = None

    dll.SubtitleAnchorArrayFree.argtypes = [SubtitleAnchorArray]
    dll.SubtitleAnchorArrayFree.restype = None

    dll.SubtitleArrayFree.argtypes = [SubtitleArray]
    dll.SubtitleArrayFree.restype = None

    dll.CStringArrayFree.argtypes = [CStringArray]
    dll.CStringArrayFree.restype = None

    dll.charArrayFree.argtypes = [CharArray]
    dll.charArrayFree.restype = None

    optional_multibox_exports = (
        "CV_TYPE_8UC3",
        "cv_image",
        "subocr_detect",
        "subocr_lang_cls",
        "BoundingBoxArrayFree",
    )
    if all(hasattr(dll, name) for name in optional_multibox_exports):
        dll.CV_TYPE_8UC3.argtypes = []
        dll.CV_TYPE_8UC3.restype = ctypes.c_int
        dll.cv_image.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
        ]
        dll.cv_image.restype = CVImage
        dll.subocr_detect.argtypes = [ctypes.c_void_p, CVImage]
        dll.subocr_detect.restype = BoundingBoxArray
        dll.subocr_lang_cls.argtypes = [ctypes.c_void_p, CVImage, BoundingBoxArray]
        dll.subocr_lang_cls.restype = SubtitleAnchorArray
        dll.BoundingBoxArrayFree.argtypes = [BoundingBoxArray]
        dll.BoundingBoxArrayFree.restype = None


def load_dll(subocr_dir, resources_dir=None, ort_directml_dir=None):
    subocr_dir = Path(subocr_dir).resolve()
    dll_path = (subocr_dir / "subocr.dll").resolve()
    resources_dir = Path(resources_dir or (subocr_dir / "alg-resources")).resolve()
    if not dll_path.exists():
        raise FileNotFoundError(f"找不到 OCR 动态库：{dll_path}")
    if not resources_dir.exists():
        raise FileNotFoundError(f"找不到 OCR 模型资源：{resources_dir}")

    os.chdir(subocr_dir)
    add_dll_search_dir(subocr_dir)
    if ort_directml_dir and not (subocr_dir / "DirectML.dll").exists():
        add_dll_search_dir(ort_directml_dir)
    try:
        dll = ctypes.CDLL(str(dll_path))
    except OSError as error:
        raise RuntimeError(f"OCR 原生运行库加载失败：{error}") from error
    configure_dll(dll)
    return dll, resources_dir


def iter_existing_base_dirs(source_subocr_dir=None):
    configured_runtime = os.environ.get("SHUYING_RUNTIME_LOCAL", "").strip()
    configured_backend = os.environ.get("SHUYING_BACKEND_ROOT", "").strip()
    raw_bases = [
        Path(configured_runtime) if configured_runtime else None,
        Path(configured_backend) if configured_backend else None,
        Path.cwd(),
        Path(__file__).resolve().parent,
        Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "_MEIPASS", "") else None,
        Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else None,
        Path(source_subocr_dir).resolve().parent if source_subocr_dir else None,
    ]
    seen = set()
    for base in raw_bases:
        if not base:
            continue
        try:
            resolved = Path(base).resolve()
        except OSError:
            continue
        key = str(resolved).casefold()
        if key in seen:
            continue
        seen.add(key)
        yield resolved


def resolve_ffprobe_path(args=None, source_subocr_dir=None):
    candidates = []
    raw = str(getattr(args, "ffprobe_path", "") or os.environ.get("SHUYING_FFPROBE_PATH", "") or "").strip()
    if raw:
        candidates.append(Path(raw))
    for base in iter_existing_base_dirs(source_subocr_dir):
        candidates.extend(
            [
                base / "r" / "resources" / "extra_resources" / "ffmpeg" / "ffprobe.exe",
                base / "resources" / "extra_resources" / "ffmpeg" / "ffprobe.exe",
                base / "runtime_local" / "resources" / "extra_resources" / "ffmpeg" / "ffprobe.exe",
                base / "extra_resources" / "ffmpeg" / "ffprobe.exe",
                base / "ffmpeg" / "ffprobe.exe",
                base / "resources" / "ffmpeg" / "ffprobe.exe",
                base / "ffprobe.exe",
            ]
        )
    which = shutil.which("ffprobe")
    if which:
        candidates.append(Path(which))
    seen = set()
    for path in candidates:
        try:
            resolved = Path(path).resolve()
        except OSError:
            continue
        key = str(resolved).casefold()
        if key in seen:
            continue
        seen.add(key)
        if resolved.is_file():
            return resolved
    return None


def resolve_ffmpeg_path(args=None, source_subocr_dir=None):
    candidates = []
    raw = str(getattr(args, "ffmpeg_path", "") or os.environ.get("SHUYING_FFMPEG_PATH", "") or "").strip()
    if raw:
        candidates.append(Path(raw))
    for base in iter_existing_base_dirs(source_subocr_dir):
        candidates.extend(
            [
                base / "r" / "resources" / "extra_resources" / "ffmpeg" / "ffmpeg.exe",
                base / "resources" / "extra_resources" / "ffmpeg" / "ffmpeg.exe",
                base / "runtime_local" / "resources" / "extra_resources" / "ffmpeg" / "ffmpeg.exe",
                base / "extra_resources" / "ffmpeg" / "ffmpeg.exe",
                base / "ffmpeg" / "ffmpeg.exe",
                base / "resources" / "ffmpeg" / "ffmpeg.exe",
                base / "ffmpeg.exe",
            ]
        )
    which = shutil.which("ffmpeg")
    if which:
        candidates.append(Path(which))
    seen = set()
    for path in candidates:
        try:
            resolved = path.resolve()
        except OSError:
            continue
        key = str(resolved).casefold()
        if key in seen:
            continue
        seen.add(key)
        if resolved.is_file():
            return resolved
    return None


def probe_video_duration_seconds(video, args=None, source_subocr_dir=None):
    ffprobe = resolve_ffprobe_path(args, source_subocr_dir)
    if not ffprobe:
        return 0.0
    try:
        result = subprocess.run(
            [
                str(ffprobe),
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=nokey=1:noprint_wrappers=1",
                str(video),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=12,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )
        return coerce_float((result.stdout or "").strip(), 0.0, 0.0, 24 * 3600.0) if result.returncode == 0 else 0.0
    except (OSError, subprocess.TimeoutExpired):
        return 0.0


def probe_video_size(video, args=None, source_subocr_dir=None):
    width = get_arg_or_env_int(args, "video_width", "SHUYING_OCR_VIDEO_WIDTH", 0, 0, 20000)
    height = get_arg_or_env_int(args, "video_height", "SHUYING_OCR_VIDEO_HEIGHT", 0, 0, 20000)
    if width > 0 and height > 0:
        return width, height, "provided"

    ffprobe = resolve_ffprobe_path(args, source_subocr_dir)
    if ffprobe:
        try:
            result = subprocess.run(
                [
                    str(ffprobe),
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=width,height",
                    "-of",
                    "json",
                    str(video),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=6,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
            )
            if result.returncode == 0:
                payload = json.loads(result.stdout or "{}")
                streams = payload.get("streams") or []
                if streams:
                    width = coerce_int(streams[0].get("width"), 0, 0, 20000)
                    height = coerce_int(streams[0].get("height"), 0, 0, 20000)
                    if width > 0 and height > 0:
                        return width, height, str(ffprobe)
        except Exception:
            pass

    return DEFAULT_FALLBACK_VIDEO_WIDTH, DEFAULT_FALLBACK_VIDEO_HEIGHT, "default"


def build_anchor_probe_windows(video_duration_seconds, initial_scan_seconds, probe_seconds=DEFAULT_ANCHOR_PROBE_CLIP_SECONDS):
    """Plan bounded middle/late anchor scans after the opening scan has no usable region."""
    duration = coerce_float(video_duration_seconds, 0.0, 0.0, 24 * 3600.0)
    initial_seconds = coerce_int(initial_scan_seconds, DEFAULT_ANCHOR_MAX_SEC, 1, 600)
    clip_seconds = coerce_int(probe_seconds, DEFAULT_ANCHOR_PROBE_CLIP_SECONDS, 4, 60)
    # Do not extract a clip that substantially overlaps the opening scan: it
    # would repeat the same miss and delay the safe default ROI fallback.
    if duration < float(initial_seconds + clip_seconds + MIN_ANCHOR_PROBE_GAP_SECONDS):
        return []

    max_start = max(duration - float(clip_seconds), 0.0)
    windows = []
    for label, position_ratio in ANCHOR_PROBE_WINDOW_RATIOS:
        start_seconds = min(
            max(float(initial_seconds + MIN_ANCHOR_PROBE_GAP_SECONDS), duration * float(position_ratio) - clip_seconds / 2.0),
            max_start,
        )
        if start_seconds <= float(initial_seconds):
            continue
        if any(abs(start_seconds - item["start_seconds"]) < clip_seconds * 0.5 for item in windows):
            continue
        windows.append(
            {
                "label": str(label),
                "start_seconds": round(start_seconds, 3),
                "duration_seconds": int(clip_seconds),
            }
        )
    return windows


def extract_anchor_probe_clip(video, clip_path, start_seconds, seconds, args, source_subocr_dir):
    """Create a small video-only clip for a follow-up subtitle-area scan."""
    ffmpeg = resolve_ffmpeg_path(args, source_subocr_dir)
    if not ffmpeg:
        return False, "ffmpeg unavailable"
    clip_path = Path(clip_path)
    try:
        result = subprocess.run(
            [
                str(ffmpeg),
                "-hide_banner",
                "-loglevel",
                "error",
                "-nostdin",
                "-n",
                "-ss",
                f"{float(start_seconds):.3f}",
                "-i",
                str(video),
                "-t",
                f"{float(seconds):.3f}",
                "-map",
                "0:v:0",
                "-an",
                "-c:v",
                "copy",
                "-avoid_negative_ts",
                "make_zero",
                str(clip_path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, str(error)
    try:
        created = clip_path.is_file() and clip_path.stat().st_size > 0
    except OSError:
        created = False
    if result.returncode != 0 or not created:
        return False, (result.stderr or "anchor probe clip extraction failed").strip()[:240]
    return True, ""


def clone_subtitle_anchor(anchor):
    return SubtitleAnchor(
        int(anchor.center_x),
        int(anchor.center_y),
        int(anchor.height),
        int(anchor.lang),
        int(anchor.is_primary),
        int(anchor.avg_width),
        int(anchor.min_width),
        int(anchor.mid_width),
        int(anchor.max_width),
    )


def locate_anchor_from_probe_windows(
    dll,
    resources_dir,
    video,
    args,
    source_subocr_dir,
    effective_device,
    target_lang=LANG_AUTO,
    attempted_signatures=None,
):
    """Run native predet on middle/late temporary clips and retain the best existing-rule candidate."""
    windows = build_anchor_probe_windows(
        getattr(args, "video_duration_seconds", 0.0),
        getattr(args, "effective_anchor_max_sec", DEFAULT_ANCHOR_MAX_SEC),
    )
    diagnostic = {
        "strategy": "initial_then_multi_window",
        "used_multi_window": False,
        "initial_scan_seconds": int(getattr(args, "effective_anchor_max_sec", DEFAULT_ANCHOR_MAX_SEC) or 0),
        "windows": [],
        "reason": "not_needed" if not windows else "no_valid_anchor",
    }
    result = {
        "pipeline_anchors": None,
        "pipeline_anchor_buffer": None,
        "anchor_list": [],
        "selected_signature": None,
        "selected_signatures": [],
        "anchor_count": 0,
        "diagnostic": diagnostic,
    }
    if not windows:
        return result

    attempted_signatures = attempted_signatures or set()
    candidates = []
    timeout_seconds = choose_anchor_timeout_sec(args)
    with tempfile.TemporaryDirectory(prefix="shuying_anchor_probe_", dir=str(subocr_temp_parent())) as temp_dir:
        for index, window in enumerate(windows, start=1):
            outcome = dict(window)
            outcome["index"] = index
            clip_path = Path(temp_dir) / f"anchor-probe-{index}.mp4"
            ok, error = extract_anchor_probe_clip(
                video,
                clip_path,
                window["start_seconds"],
                window["duration_seconds"],
                args,
                source_subocr_dir,
            )
            if not ok:
                outcome.update({"ok": False, "reason": "clip_extract_failed", "error": str(error or "")[:180]})
                diagnostic["windows"].append(outcome)
                continue

            ctx = None
            anchors = None
            metrics = {}
            try:
                ctx = dll.subocr_init(encode_path(resources_dir), int(effective_device))
                if not ctx:
                    raise RuntimeError("native OCR initialization failed")
                ret = dll.subocr_start_predet(
                    ctx,
                    encode_path(clip_path),
                    int(window["duration_seconds"]),
                    LANG_ZH,
                )
                finished = wait_stage(
                    dll,
                    ctx,
                    "anchor_probe",
                    timeout_sec=timeout_seconds,
                    metrics=metrics,
                )
                anchors = dll.subocr_query_anchors(ctx)
                anchor_count = int(anchors.size)
                outcome.update(
                    {
                        "ok": True,
                        "anchor_count": anchor_count,
                        "partial_scan": 0 if finished else 1,
                        "start_return": int(ret),
                    }
                )
                multiline_candidate, multiline_diagnostic = create_multiline_pipeline_candidate(
                    dll,
                    ctx,
                    clip_path,
                    args,
                    source_subocr_dir,
                    anchors,
                    window["duration_seconds"],
                )
                outcome["multiline_layout"] = multiline_diagnostic
                if multiline_candidate:
                    pipeline_anchors, pipeline_anchor_buffer, anchor_list = multiline_candidate
                    candidates.append(
                        {
                            "pipeline_anchors": pipeline_anchors,
                            "pipeline_anchor_buffer": pipeline_anchor_buffer,
                            "anchor_list": anchor_list,
                            "rank": (
                                1,
                                len(multiline_diagnostic.get("cooccurrence_frames") or []),
                                sum(int(line.get("support_count") or 0) for line in multiline_diagnostic.get("lines") or []),
                            ),
                            "window": dict(outcome),
                            "source_anchor_count": anchor_count,
                            "multiline": True,
                        }
                    )
                    outcome["valid_anchor"] = 1
                    outcome["reason"] = "stable_multiline_layout"
                    diagnostic["windows"].append(outcome)
                    continue
                _pipeline_anchors, _pipeline_buffer, selected_index = select_pipeline_anchors(
                    anchors,
                    attempted_signatures,
                    target_lang,
                    int(getattr(args, "video_width", 0) or 0),
                    int(getattr(args, "video_height", 0) or 0),
                    float(getattr(args, "video_duration_seconds", 0) or 0),
                )
                if selected_index is None:
                    outcome["reason"] = "no_valid_anchor"
                else:
                    selected_anchor = clone_subtitle_anchor(anchors.data[selected_index])
                    candidates.append(
                        {
                            "anchor": selected_anchor,
                            "rank": (
                                0,
                                *anchor_pipeline_rank(
                                    selected_anchor,
                                    target_lang,
                                    int(getattr(args, "video_width", 0) or 0),
                                    int(getattr(args, "video_height", 0) or 0),
                                ),
                            ),
                            "window": dict(outcome),
                            "source_index": int(selected_index),
                            "source_anchor_count": anchor_count,
                        }
                    )
                    outcome["valid_anchor"] = 1
            except MultilineLayoutError:
                raise
            except Exception as error:
                outcome.update({"ok": False, "reason": "predet_failed", "error": str(error or "")[:180]})
            finally:
                if anchors is not None:
                    try:
                        dll.SubtitleAnchorArrayFree(anchors)
                    except Exception:
                        pass
                if ctx:
                    try:
                        dll.subocr_stop_all(ctx)
                    except Exception:
                        pass
                    try:
                        dll.subocr_deinit(ctx)
                    except Exception:
                        pass
            diagnostic["windows"].append(outcome)

    if not candidates:
        return result

    selected = max(candidates, key=lambda item: item["rank"])
    if selected.get("multiline"):
        pipeline_anchors = selected["pipeline_anchors"]
        pipeline_anchor_buffer = selected["pipeline_anchor_buffer"]
        anchor_list = selected["anchor_list"]
        for item in anchor_list:
            item["multi_window_anchor"] = 1
            item["probe_window"] = selected["window"]
        diagnostic["used_multi_window"] = True
        diagnostic["reason"] = "selected_multiline_layout"
        diagnostic["selected_window"] = selected["window"]
        diagnostic["valid_candidate_count"] = len(candidates)
        result.update(
            {
                "pipeline_anchors": pipeline_anchors,
                "pipeline_anchor_buffer": pipeline_anchor_buffer,
                "anchor_list": anchor_list,
                "selected_signatures": [anchor_signature(anchor) for anchor in pipeline_anchor_buffer],
                "anchor_count": int(pipeline_anchors.size),
            }
        )
        return result
    anchor = selected["anchor"]
    pipeline_anchor_buffer = (SubtitleAnchor * 1)()
    pipeline_anchor_buffer[0] = expand_anchor_for_pipeline(
        anchor,
        int(getattr(args, "video_width", 0) or 0),
        int(getattr(args, "video_height", 0) or 0),
        float(getattr(args, "video_duration_seconds", 0) or 0),
    )
    pipeline_anchors = SubtitleAnchorArray(1, pipeline_anchor_buffer)
    raw_anchor_buffer = (SubtitleAnchor * 1)()
    raw_anchor_buffer[0] = anchor
    anchor_list = anchors_to_list(SubtitleAnchorArray(1, raw_anchor_buffer))
    anchor_list[0]["pipeline_anchor"] = anchors_to_list(pipeline_anchors)[0]
    anchor_list[0]["selected_for_pipeline"] = 1
    anchor_list[0]["multi_window_anchor"] = 1
    anchor_list[0]["probe_window"] = selected["window"]
    anchor_list[0]["detected_anchor_index"] = selected["source_index"]
    diagnostic["used_multi_window"] = True
    diagnostic["reason"] = "selected_valid_anchor"
    diagnostic["selected_window"] = selected["window"]
    diagnostic["valid_candidate_count"] = len(candidates)
    result.update(
        {
            "pipeline_anchors": pipeline_anchors,
            "pipeline_anchor_buffer": pipeline_anchor_buffer,
            "anchor_list": anchor_list,
            "selected_signature": anchor_signature(anchor),
            # The pipeline receives one selected anchor. Candidate counts from
            # separate probe clips remain in the diagnostic instead of making
            # the UI claim that multiple regions are active.
            "anchor_count": 1,
        }
    )
    return result


def directml_candidate_available(source_subocr_dir, args):
    source_subocr_dir = Path(source_subocr_dir)
    ort_directml_dir = resolve_ort_directml_dir(args)
    if not should_use_accel_runtime_overlay() or not ort_directml_dir:
        return False
    return all((source_subocr_dir / name).is_file() for name in ACCEL_RUNTIME_REQUIRED_SOURCE_DLLS) and all(
        (ort_directml_dir / name).is_file() for name in ACCEL_RUNTIME_REQUIRED_OVERLAY_DLLS
    )


def calibration_enabled(args):
    if bool(getattr(args, "no_backend_calibration", False)):
        return False
    # The upstream OCR workflow selects an available execution provider for
    # normal jobs.  Benchmarking two cold OCR processes belongs to an explicit
    # diagnostic, not to the user's subtitle extraction critical path.
    return env_is_enabled("SHUYING_OCR_BACKEND_CALIBRATION", default=False)


def calibration_clip_duration(video_duration):
    if video_duration <= 0:
        return 0.0
    return min(BACKEND_CALIBRATION_CLIP_SECONDS, max(12.0, video_duration * 0.14))


def build_calibration_runner_command():
    if getattr(sys, "frozen", False):
        return [sys.executable, "--shuying-subocr-runner"]
    return [sys.executable, str(Path(__file__).resolve())]


def build_backend_sample_command(args, clip_path, backend):
    probe_seconds = int(
        max(
            1,
            round(calibration_clip_duration(float(getattr(args, "video_duration_seconds", 0.0) or 0.0))),
        )
    )
    command = build_calibration_runner_command() + [
        "--video",
        str(clip_path),
        "--subocr-dir",
        str(args.subocr_dir),
        "--mode",
        "pipeline",
        "--fps",
        str(int(getattr(args, "effective_fps", args.fps))),
        "--min-subtitle-ms",
        str(int(args.min_subtitle_ms)),
        "--max-sec",
        str(probe_seconds),
        "--anchor-max-sec",
        str(BACKEND_CALIBRATION_ANCHOR_SECONDS),
        "--anchor-timeout-sec",
        str(BACKEND_CALIBRATION_ANCHOR_SECONDS),
        "--max-anchor-attempts",
        "1",
        "--target-language",
        str(getattr(args, "target_language", "auto") or "auto"),
        "--backend",
        backend,
        "--device",
        str(int(getattr(args, "device", 0) or 0)),
        "--no-backend-calibration",
    ]
    subtitle_region = str(getattr(args, "subtitle_region", "") or "").strip()
    if subtitle_region:
        command.extend(["--subtitle-region", subtitle_region])
    if backend != OCR_BACKEND_CPU:
        ort_directml_dir = resolve_ort_directml_dir(args)
        if ort_directml_dir:
            command.extend(["--ort-directml-dir", str(ort_directml_dir)])
    return command


def extract_benchmark_clip(video, clip_path, seconds, args, source_subocr_dir):
    ffmpeg = resolve_ffmpeg_path(args, source_subocr_dir)
    if not ffmpeg:
        return False, "未找到 ffmpeg"
    try:
        result = subprocess.run(
            [
                str(ffmpeg),
                "-hide_banner",
                "-loglevel",
                "error",
                "-nostdin",
                "-n",
                "-ss",
                "0",
                "-i",
                str(video),
                "-t",
                f"{float(seconds):.3f}",
                "-map",
                "0:v:0",
                "-an",
                "-c:v",
                "copy",
                str(clip_path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return False, str(error)
    if result.returncode != 0 or not clip_path.is_file() or clip_path.stat().st_size <= 0:
        return False, (result.stderr or "生成性能测试片段失败").strip()[:240]
    return True, ""


def parse_backend_sample_output(stdout, returncode, backend):
    done = None
    error = ""
    subtitle_evidence = []
    for raw in str(stdout or "").splitlines():
        try:
            event = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("event") == "done":
            done = event
        elif event.get("event") == "error":
            error = str(event.get("message") or "OCR 性能测量失败")
        elif event.get("event") == "subtitle":
            subtitles = event.get("subtitles") if isinstance(event.get("subtitles"), list) else []
            if not subtitles and isinstance(event.get("subtitle"), dict):
                subtitles = [event["subtitle"]]
            for subtitle in subtitles:
                if not isinstance(subtitle, dict):
                    continue
                lines = subtitle_to_lines(subtitle)
                subtitle_evidence.append(
                    {
                        "start_us": coerce_int(subtitle.get("start_us"), 0, 0),
                        "end_us": coerce_int(subtitle.get("end_us"), 0, 0),
                        "lines": [str(line).strip() for line in lines if str(line).strip()],
                    }
                )
    performance = done.get("performance") if isinstance(done, dict) and isinstance(done.get("performance"), dict) else {}
    elapsed = coerce_float(performance.get("elapsed_seconds"), 0.0, 0.0)
    processed = coerce_float(performance.get("processed_seconds"), 0.0, 0.0)
    video_seconds = coerce_float(performance.get("video_seconds"), 0.0, 0.0)
    text = str(done.get("text") or "") if isinstance(done, dict) else ""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return {
        "backend": backend,
        "ok": bool(returncode == 0 and done and elapsed > 0 and video_seconds > 0),
        "elapsed_seconds": round(elapsed, 3),
        "processed_seconds": round(processed, 3),
        "video_seconds": round(video_seconds, 3),
        "line_count": len(lines),
        "text_digest": hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:20],
        "subtitle_count": len(subtitle_evidence),
        "subtitle_digest": (
            hashlib.sha256(
                json.dumps(subtitle_evidence, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest()[:20]
            if subtitle_evidence
            else ""
        ),
        "error": error[:240],
    }


def run_backend_sample(args, clip_path, backend):
    command = build_backend_sample_command(args, clip_path, backend)
    environment = dict(os.environ)
    environment["PYTHONIOENCODING"] = "utf-8"
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=BACKEND_CALIBRATION_TIMEOUT_SECONDS,
            env=environment,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )
        sample = parse_backend_sample_output(result.stdout, result.returncode, backend)
        if not sample["ok"] and not sample["error"]:
            sample["error"] = str(result.stderr or "OCR 性能测量未返回完成事件").strip()[:240]
        return sample
    except (OSError, subprocess.TimeoutExpired) as error:
        return {
            "backend": backend,
            "ok": False,
            "elapsed_seconds": 0.0,
            "processed_seconds": 0.0,
            "video_seconds": 0.0,
            "line_count": 0,
            "text_digest": "",
            "subtitle_count": 0,
            "subtitle_digest": "",
            "error": str(error)[:240],
        }


def choose_measured_backend(samples):
    gpu = next((item for item in samples if item.get("backend") == OCR_BACKEND_AUTO), None)
    cpu = next((item for item in samples if item.get("backend") == OCR_BACKEND_CPU), None)
    if not (isinstance(gpu, dict) and isinstance(cpu, dict) and gpu.get("ok") and cpu.get("ok")):
        return "", "sample_failed"
    if gpu.get("text_digest") != cpu.get("text_digest") or gpu.get("line_count") != cpu.get("line_count"):
        return "", "evidence_mismatch"
    gpu_timeline = str(gpu.get("subtitle_digest") or "")
    cpu_timeline = str(cpu.get("subtitle_digest") or "")
    if bool(gpu_timeline) != bool(cpu_timeline) or (gpu_timeline and gpu_timeline != cpu_timeline):
        return "", "evidence_mismatch"
    if int(gpu.get("line_count") or 0) <= 0:
        # A benchmark with no recognized subtitle is not proof that both
        # backends preserve the same evidence. Keep the existing default and
        # do not trade quality for a synthetic throughput score.
        return "", "no_subtitle_evidence"
    gpu_elapsed = coerce_float(gpu.get("elapsed_seconds"), 0.0, 0.0)
    cpu_elapsed = coerce_float(cpu.get("elapsed_seconds"), 0.0, 0.0)
    if not gpu_elapsed or not cpu_elapsed:
        return "", "invalid_elapsed"
    if gpu_elapsed <= cpu_elapsed * (1.0 - BACKEND_WIN_MARGIN):
        return OCR_BACKEND_AUTO, "directml_faster"
    if cpu_elapsed <= gpu_elapsed * (1.0 - BACKEND_WIN_MARGIN):
        return OCR_BACKEND_CPU, "cpu_faster"
    # A near tie prefers the simpler, more stable CPU runtime until a later
    # driver/runtime change yields a measurable GPU win.
    return OCR_BACKEND_CPU, "near_tie_cpu_preferred"


def select_backend_for_video(args, source_subocr_dir):
    requested = normalize_subocr_backend(getattr(args, "backend", OCR_BACKEND_AUTO))
    require_acceleration = bool(getattr(args, "require_acceleration", False))
    if require_acceleration and requested == OCR_BACKEND_CPU:
        raise RuntimeError("DirectML acceleration is required; an explicit CPU backend is not allowed")
    selection = {
        "requested_backend": requested,
        "selected_backend": requested,
        "source": "explicit_cpu" if requested == OCR_BACKEND_CPU else "uncalibrated",
        "reason": "explicit_cpu" if requested == OCR_BACKEND_CPU else "",
        "hardware": {},
        "benchmark": [],
    }
    if requested == OCR_BACKEND_CPU:
        return selection
    if not directml_candidate_available(source_subocr_dir, args):
        if require_acceleration:
            raise RuntimeError("DirectML acceleration is required but its runtime is unavailable")
        selection.update(
            {
                "selected_backend": OCR_BACKEND_CPU,
                "source": "directml_runtime_unavailable",
                "reason": "directml_runtime_unavailable",
            }
        )
        return selection
    if require_acceleration:
        selection.update(
            {
                "selected_backend": OCR_BACKEND_AUTO,
                "source": "required_acceleration",
                "reason": "directml_required",
            }
        )
        return selection

    context = backend_profile_context(source_subocr_dir, args)
    fingerprint = backend_profile_fingerprint(context)
    selection["hardware"] = {
        "fingerprint": fingerprint,
        "summary": hardware_summary(context.get("adapters")),
        "adapters": context.get("adapters") or [],
    }
    cached = (load_backend_profiles().get("profiles") or {}).get(fingerprint)
    cached_backend = normalize_subocr_backend((cached or {}).get("selected_backend"))
    if isinstance(cached, dict) and cached.get("selected_backend") in {OCR_BACKEND_AUTO, OCR_BACKEND_CPU}:
        selection.update(
            {
                "selected_backend": cached_backend,
                "source": "cached_measurement",
                "reason": str(cached.get("reason") or "cached_measurement"),
                "benchmark": list(cached.get("benchmark") or []),
                "measured_at": str(cached.get("measured_at") or ""),
            }
        )
        return selection

    if not calibration_enabled(args):
        selection.update(
            {
                "selected_backend": OCR_BACKEND_AUTO,
                "source": "directml_available",
                "reason": "directml_runtime_available",
            }
        )
        return selection

    duration = float(getattr(args, "video_duration_seconds", 0.0) or 0.0)
    if duration < BACKEND_CALIBRATION_MIN_VIDEO_SECONDS:
        selection.update(
            {
                "source": "uncalibrated_short_video" if duration > 0 else "uncalibrated_duration_unknown",
                "reason": "calibration_skipped",
            }
        )
        return selection

    clip_seconds = calibration_clip_duration(duration)
    selection["source"] = "measuring"
    selection["reason"] = "first_seen_hardware"
    emit("status", message=f"正在为 {selection['hardware']['summary']} 测量 CPU 与 DirectML OCR 性能")
    try:
        probe_root = runtime_cache_root("subocr_backend_probe")
        probe_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="probe-", dir=str(probe_root)) as temporary_dir:
            clip_path = Path(temporary_dir) / "ocr-backend-probe.mkv"
            created, error = extract_benchmark_clip(args.video, clip_path, clip_seconds, args, source_subocr_dir)
            if not created:
                selection.update({"source": "calibration_unavailable", "reason": error or "clip_creation_failed"})
                return selection
            samples = [
                run_backend_sample(args, clip_path, OCR_BACKEND_AUTO),
                run_backend_sample(args, clip_path, OCR_BACKEND_CPU),
            ]
    except Exception as error:
        selection.update({"source": "calibration_unavailable", "reason": str(error)[:240]})
        return selection

    selected_backend, reason = choose_measured_backend(samples)
    selection["benchmark"] = samples
    if not selected_backend:
        selection.update({"source": "calibration_inconclusive", "reason": reason})
        return selection
    selection.update({"selected_backend": selected_backend, "source": "calibrated", "reason": reason})
    save_backend_profile(
        fingerprint,
        {
            "selected_backend": selected_backend,
            "reason": reason,
            "benchmark": samples,
            "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "hardware_summary": selection["hardware"]["summary"],
        },
    )
    chosen = "CPU" if selected_backend == OCR_BACKEND_CPU else "DirectML GPU"
    emit("status", message=f"OCR 后端实测完成，已选择 {chosen}（{reason}）")
    return selection


def create_default_anchor_array(video, args, target_lang=LANG_AUTO, source_subocr_dir=None):
    width, height, size_source = probe_video_size(video, args, source_subocr_dir)
    text_height = min(max(int(round(height * DEFAULT_SUBTITLE_HEIGHT_RATIO)), 32), 112)
    buffer = (SubtitleAnchor * 1)()
    buffer[0] = expand_anchor_for_pipeline(
        SubtitleAnchor(
            max(int(width // 2), 1),
            max(int(round(height * DEFAULT_SUBTITLE_CENTER_Y_RATIO)), 1),
            text_height,
            LANG_ZH if target_lang == LANG_AUTO else int(target_lang),
            1,
            max(int(round(width * 0.74)), text_height * 8),
            max(int(round(width * 0.48)), text_height * 6),
            max(int(round(width * 0.82)), text_height * 9),
            max(int(round(width * 0.94)), text_height * 12),
        ),
        width,
        height,
    )
    anchor_array = SubtitleAnchorArray(1, buffer)
    anchor_list = anchors_to_list(anchor_array)
    anchor_list[0]["selected_for_pipeline"] = 1
    anchor_list[0]["fallback"] = 1
    anchor_list[0]["video_width"] = int(width)
    anchor_list[0]["video_height"] = int(height)
    anchor_list[0]["size_source"] = str(size_source)
    return anchor_array, buffer, anchor_list


def create_default_anchor_candidate(video, args, target_lang=LANG_AUTO, source_subocr_dir=None, *, reason="default"):
    pipeline_anchors, pipeline_anchor_buffer, anchor_list = create_default_anchor_array(
        video,
        args,
        target_lang,
        source_subocr_dir,
    )
    if anchor_list:
        anchor_list[0]["fallback_reason"] = reason
    return pipeline_anchors, pipeline_anchor_buffer, anchor_list


def parse_manual_subtitle_region(args):
    raw = str(getattr(args, "subtitle_region", "") or os.environ.get("SHUYING_OCR_SUBTITLE_REGION", "") or "").strip()
    if not raw:
        return None
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        parts = [part for part in re.split(r"[\s,;]+", raw) if part]
        if len(parts) < 4:
            return None
        payload = {
            "x": parts[0],
            "y": parts[1],
            "width": parts[2],
            "height": parts[3],
        }
    if not isinstance(payload, dict):
        return None
    if payload.get("enabled") is False:
        return None
    x = coerce_float(payload.get("x", payload.get("left", 0.0)), 0.0, 0.0, 1.0)
    y = coerce_float(payload.get("y", payload.get("top", 0.0)), 0.0, 0.0, 1.0)
    if "width" in payload:
        width = coerce_float(payload.get("width"), 0.0, 0.0, 1.0)
    else:
        right = coerce_float(payload.get("right"), x, 0.0, 1.0)
        width = max(0.0, right - x)
    if "height" in payload:
        height = coerce_float(payload.get("height"), 0.0, 0.0, 1.0)
    else:
        bottom = coerce_float(payload.get("bottom"), y, 0.0, 1.0)
        height = max(0.0, bottom - y)
    width = min(width, max(0.0, 1.0 - x))
    height = min(height, max(0.0, 1.0 - y))
    if width <= 0.01 or height <= 0.01:
        return None
    return {
        "x": x,
        "y": y,
        "width": width,
        "height": height,
    }


def create_manual_anchor_candidate(args, target_lang=LANG_AUTO):
    region = parse_manual_subtitle_region(args)
    if not region:
        return None
    video_width = max(int(getattr(args, "video_width", 0) or DEFAULT_FALLBACK_VIDEO_WIDTH), 1)
    video_height = max(int(getattr(args, "video_height", 0) or DEFAULT_FALLBACK_VIDEO_HEIGHT), 1)
    box_width = max(24, int(round(region["width"] * video_width)))
    box_height = max(18, int(round(region["height"] * video_height)))
    center_x = int(round((region["x"] + region["width"] / 2.0) * video_width))
    center_y = int(round((region["y"] + region["height"] / 2.0) * video_height))
    max_width = min(video_width, box_width)
    mid_width = max(1, min(max_width, int(round(box_width * 0.94))))
    avg_width = max(1, min(mid_width, int(round(box_width * 0.88))))
    min_width = max(1, min(avg_width, int(round(box_width * 0.72))))
    requested_anchor = SubtitleAnchor(
        clamp_anchor_center_x(center_x, max_width, video_width),
        clamp_anchor_center_y(center_y, box_height, video_height),
        min(box_height, video_height),
        LANG_ZH if target_lang == LANG_AUTO else int(target_lang),
        1,
        avg_width,
        min_width,
        mid_width,
        max_width,
    )
    pipeline_anchor = expand_manual_anchor_for_pipeline(requested_anchor, video_width, video_height)
    buffer = (SubtitleAnchor * 1)()
    buffer[0] = pipeline_anchor
    anchor_array = SubtitleAnchorArray(1, buffer)
    anchor_list = anchors_to_list(anchor_array)
    anchor_list[0]["selected_for_pipeline"] = 1
    anchor_list[0]["manual"] = 1
    anchor_list[0]["region"] = region
    anchor_list[0]["manual_region_expanded"] = 1 if anchor_signature(pipeline_anchor) != anchor_signature(requested_anchor) else 0
    anchor_list[0]["requested_anchor"] = {
        "center_x": int(requested_anchor.center_x),
        "center_y": int(requested_anchor.center_y),
        "height": int(requested_anchor.height),
        "avg_width": int(requested_anchor.avg_width),
        "min_width": int(requested_anchor.min_width),
        "mid_width": int(requested_anchor.mid_width),
        "max_width": int(requested_anchor.max_width),
    }
    anchor_list[0]["video_width"] = int(video_width)
    anchor_list[0]["video_height"] = int(video_height)
    return anchor_array, buffer, anchor_list


def progress_percent(progress):
    if progress.duration_us <= 0:
        return 0.0
    current = max(progress.current_us - progress.start_us, 0)
    return max(0.0, min(current / progress.duration_us, 1.0))


def wait_stage(dll, ctx, stage, collect_subtitles=None, timeout_sec=None, metrics=None, effective_fps=0):
    started_at = time.monotonic()
    while True:
        now = time.monotonic()
        elapsed_seconds = max(now - started_at, 0.0)
        progress = dll.subocr_query_progress(ctx)
        processed_seconds = max(int(progress.current_us) - int(progress.start_us), 0) / 1_000_000.0
        wall_speed_up = processed_seconds / max(elapsed_seconds, 0.001)
        rss_bytes = get_process_rss_bytes()
        if isinstance(metrics, dict):
            metrics["poll_count"] = int(metrics.get("poll_count") or 0) + 1
            metrics["elapsed_seconds"] = round(elapsed_seconds, 3)
            metrics.update(
                {
                    "current_us": int(progress.current_us),
                    "duration_us": int(progress.duration_us),
                    "speed_up": float(progress.speed_up),
                    "finished": bool(progress.is_finished),
                    "estimated_sampled_frames": round(processed_seconds * max(int(effective_fps or 0), 0), 1),
                    "estimated_sampled_frames_per_second": round(wall_speed_up * max(int(effective_fps or 0), 0), 3),
                }
            )
            if rss_bytes > 0:
                rss_mb = round(rss_bytes / (1024 * 1024), 3)
                metrics.setdefault("rss_start_mb", rss_mb)
                metrics["rss_end_mb"] = rss_mb
                metrics["rss_peak_mb"] = max(float(metrics.get("rss_peak_mb") or 0.0), rss_mb)
            curve = metrics.setdefault("curve", [])
            last_curve_at = float(
                metrics.get("last_curve_elapsed_seconds", -STAGE_CURVE_SAMPLE_INTERVAL_SECONDS)
            )
            if progress.is_finished or elapsed_seconds - last_curve_at >= STAGE_CURVE_SAMPLE_INTERVAL_SECONDS:
                sample = {
                    "elapsed_seconds": round(elapsed_seconds, 3),
                    "video_seconds": round(processed_seconds, 3),
                    "percent": round(progress_percent(progress), 6),
                    "wall_speed_up": round(wall_speed_up, 3),
                    "estimated_sampled_frames_per_second": round(wall_speed_up * max(int(effective_fps or 0), 0), 3),
                    "rss_mb": round(rss_bytes / (1024 * 1024), 3) if rss_bytes > 0 else 0.0,
                }
                if len(curve) < STAGE_CURVE_MAX_SAMPLES:
                    curve.append(sample)
                elif curve:
                    curve[-1] = sample
                metrics["last_curve_elapsed_seconds"] = elapsed_seconds
        emit(
            "progress",
            stage=stage,
            percent=progress_percent(progress),
            current_us=int(progress.current_us),
            duration_us=int(progress.duration_us),
            speed_up=float(progress.speed_up),
            wall_speed_up=round(wall_speed_up, 3),
            estimated_sampled_frames_per_second=round(wall_speed_up * max(int(effective_fps or 0), 0), 3),
            rss_mb=round(rss_bytes / (1024 * 1024), 3) if rss_bytes > 0 else 0.0,
            finished=bool(progress.is_finished),
        )
        if collect_subtitles:
            batch = collect_subtitles()
            if isinstance(metrics, dict):
                metrics["subtitle_query_count"] = int(metrics.get("subtitle_query_count") or 0) + 1
                if isinstance(batch, dict) and int(batch.get("subtitle_count") or 0) > 0:
                    subtitle_count = int(batch.get("subtitle_count") or 0)
                    metrics["subtitle_batch_count"] = int(metrics.get("subtitle_batch_count") or 0) + 1
                    metrics["subtitle_count"] = int(metrics.get("subtitle_count") or 0) + subtitle_count
                    metrics["line_count"] = int(metrics.get("line_count") or 0) + int(batch.get("line_count") or 0)
                    metrics["subtitle_batch_max_size"] = max(
                        int(metrics.get("subtitle_batch_max_size") or 0),
                        subtitle_count,
                    )
                    metrics["subtitle_batch_average_size"] = round(
                        int(metrics.get("subtitle_count") or 0) / max(int(metrics.get("subtitle_batch_count") or 0), 1),
                        3,
                    )
        if progress.is_finished:
            return True
        if timeout_sec and elapsed_seconds >= float(timeout_sec):
            try:
                dll.subocr_stop_all(ctx)
            except Exception:
                pass
            return False
        time.sleep(0.5)


def anchors_to_list(anchor_array):
    anchors = []
    for index in range(anchor_array.size):
        anchor = anchor_array.data[index]
        anchors.append(
            {
                "center_x": int(anchor.center_x),
                "center_y": int(anchor.center_y),
                "height": int(anchor.height),
                "lang": int(anchor.lang),
                "is_primary": int(anchor.is_primary),
                "avg_width": int(anchor.avg_width),
                "min_width": int(anchor.min_width),
                "mid_width": int(anchor.mid_width),
                "max_width": int(anchor.max_width),
            }
        )
    return anchors


def anchor_width(anchor):
    return max(int(anchor.max_width), int(anchor.mid_width), int(anchor.avg_width), int(anchor.min_width), 0)


def expanded_pipeline_anchor_width(anchor, video_width=0):
    current_width = max(anchor_width(anchor), int(anchor.height) * 8, 1)
    video_width = max(int(video_width or 0), 0)
    if video_width <= 0:
        return max(int(round(current_width * PIPELINE_ANCHOR_WIDTH_SCALE)), current_width + 96)
    target_width = max(
        int(round(current_width * PIPELINE_ANCHOR_WIDTH_SCALE)),
        current_width + int(round(video_width * PIPELINE_ANCHOR_EXTRA_WIDTH_RATIO)),
        int(round(video_width * PIPELINE_ANCHOR_MIN_WIDTH_RATIO)),
    )
    capped_width = min(target_width, int(round(video_width * PIPELINE_ANCHOR_MAX_WIDTH_RATIO)))
    return max(1, min(video_width, max(current_width, capped_width)))


def choose_pipeline_anchor_min_height_ratio(anchor, video_height=0, video_duration_seconds=0):
    """Choose an evidence-backed minimum height for an automatic anchor."""
    base_ratio = float(PIPELINE_ANCHOR_MIN_HEIGHT_RATIO)
    drift_ratio = max(base_ratio, float(PIPELINE_ANCHOR_DRIFT_MIN_HEIGHT_RATIO))
    try:
        height = int(video_height or 0)
        duration = max(float(video_duration_seconds or 0), 0.0)
        center_y = float(int(anchor.center_y))
        anchor_height = max(float(int(anchor.height)), 1.0)
    except (AttributeError, TypeError, ValueError):
        return base_ratio
    if height <= 0:
        return base_ratio
    bottom_ratio = (center_y + anchor_height / 2.0) / float(height)
    if duration >= float(PIPELINE_ANCHOR_LONG_VIDEO_THRESHOLD_SECONDS):
        return drift_ratio
    if bottom_ratio >= float(PIPELINE_ANCHOR_BOTTOM_EDGE_TRIGGER_RATIO):
        return drift_ratio
    return base_ratio


def expanded_pipeline_anchor_height(anchor, video_height=0, video_duration_seconds=0, min_height_ratio=None):
    current_height = max(int(anchor.height), 1)
    video_height = max(int(video_height or 0), 0)
    if video_height <= 0:
        return max(int(round(current_height * PIPELINE_ANCHOR_HEIGHT_SCALE)), current_height + 24, 42)
    if min_height_ratio is None:
        min_height_ratio = choose_pipeline_anchor_min_height_ratio(
            anchor,
            video_height,
            video_duration_seconds,
        )
    min_height_ratio = max(0.0, float(min_height_ratio))
    target_height = max(
        int(round(current_height * PIPELINE_ANCHOR_HEIGHT_SCALE)),
        current_height + int(round(video_height * PIPELINE_ANCHOR_EXTRA_HEIGHT_RATIO)),
        int(round(video_height * min_height_ratio)),
    )
    capped_height = min(target_height, int(round(video_height * PIPELINE_ANCHOR_MAX_HEIGHT_RATIO)))
    return max(1, min(video_height, max(current_height, capped_height)))


def clamp_anchor_center_x(center_x, target_width, video_width=0):
    video_width = max(int(video_width or 0), 0)
    center_x = max(int(center_x or 0), 1)
    if video_width <= 0:
        return center_x
    target_width = max(int(target_width or 0), 1)
    half_left = target_width // 2
    half_right = target_width - half_left
    return max(half_left, min(center_x, max(half_left, video_width - half_right)))


def clamp_anchor_center_y(center_y, target_height, video_height=0):
    video_height = max(int(video_height or 0), 0)
    center_y = max(int(center_y or 0), 1)
    if video_height <= 0:
        return center_y
    target_height = max(int(target_height or 0), 1)
    half_top = target_height // 2
    half_bottom = target_height - half_top
    return max(half_top, min(center_y, max(half_top, video_height - half_bottom)))


def expand_anchor_for_pipeline(
    anchor,
    video_width=0,
    video_height=0,
    video_duration_seconds=0,
    min_height_ratio=None,
):
    target_width = expanded_pipeline_anchor_width(anchor, video_width)
    target_height = expanded_pipeline_anchor_height(
        anchor,
        video_height,
        video_duration_seconds,
        min_height_ratio=min_height_ratio,
    )
    min_width = max(1, min(target_width, max(int(anchor.min_width), int(round(target_width * 0.72)))))
    avg_width = max(min_width, min(target_width, max(int(anchor.avg_width), int(round(target_width * 0.88)))))
    mid_width = max(avg_width, min(target_width, max(int(anchor.mid_width), int(round(target_width * 0.94)))))
    max_width = max(mid_width, target_width)
    return SubtitleAnchor(
        clamp_anchor_center_x(anchor.center_x, max_width, video_width),
        clamp_anchor_center_y(anchor.center_y, target_height, video_height),
        target_height,
        int(anchor.lang),
        1,
        avg_width,
        min_width,
        mid_width,
        max_width,
    )


def expand_manual_anchor_for_pipeline(anchor, video_width=0, video_height=0):
    if should_expand_manual_subtitle_region():
        expanded = expand_anchor_for_pipeline(
            anchor,
            video_width,
            video_height,
            min_height_ratio=PIPELINE_ANCHOR_DRIFT_MIN_HEIGHT_RATIO,
        )
    else:
        expanded = anchor
    return SubtitleAnchor(
        clamp_anchor_center_x(expanded.center_x, expanded.max_width, video_width),
        clamp_anchor_center_y(expanded.center_y, expanded.height, video_height),
        int(expanded.height),
        int(expanded.lang),
        int(expanded.is_primary),
        int(expanded.avg_width),
        int(expanded.min_width),
        int(expanded.mid_width),
        int(expanded.max_width),
    )


def anchor_layout(anchor, video_width=0, video_height=0):
    video_width = max(int(video_width or 0), 0)
    video_height = max(int(video_height or 0), 0)
    width = anchor_width(anchor)
    if video_width <= 0 or video_height <= 0:
        return {
            "width": width,
            "x_ratio": 0.5,
            "y_ratio": 0.82,
            "width_ratio": 0.0,
            "height_ratio": 0.0,
        }
    return {
        "width": width,
        "x_ratio": max(0.0, min(float(int(anchor.center_x)) / float(video_width), 1.0)),
        "y_ratio": max(0.0, min(float(int(anchor.center_y)) / float(video_height), 1.0)),
        "width_ratio": max(0.0, min(float(width) / float(video_width), 1.0)),
        "height_ratio": max(0.0, min(float(int(anchor.height)) / float(video_height), 1.0)),
    }


def anchor_in_band(value, band):
    return float(band[0]) <= float(value) <= float(band[1])


def is_auto_subtitle_anchor_allowed(anchor, video_width=0, video_height=0):
    if video_width <= 0 or video_height <= 0:
        return True
    layout = anchor_layout(anchor, video_width, video_height)
    x_ratio = layout["x_ratio"]
    y_ratio = layout["y_ratio"]
    width_ratio = layout["width_ratio"]
    height_ratio = layout["height_ratio"]
    if not anchor_in_band(y_ratio, EXPANDED_SUBTITLE_Y_BAND):
        return False
    if not anchor_in_band(x_ratio, SUBTITLE_X_SAFE_BAND):
        return False
    # Native predetection can group a persistent vertical title or watermark
    # into one very tall box.  Pipeline expansion intentionally never shrinks
    # a detected box, so accepting a box above the pipeline's own height cap
    # makes that overlay cover the subtitle band for the whole video.  Reject
    # it here and let the existing middle/late-window locator find the actual
    # changing subtitle row.
    if height_ratio > PIPELINE_ANCHOR_MAX_HEIGHT_RATIO:
        return False
    if width_ratio < MIN_AUTO_ANCHOR_WIDTH_RATIO:
        return False
    if not anchor_in_band(x_ratio, EDGE_TEXT_X_BAND) and width_ratio < MIN_EDGE_ANCHOR_WIDTH_RATIO:
        return False
    return True


def anchor_layout_score(anchor, target_lang=LANG_AUTO, video_width=0, video_height=0):
    layout = anchor_layout(anchor, video_width, video_height)
    x_ratio = layout["x_ratio"]
    y_ratio = layout["y_ratio"]
    width_ratio = layout["width_ratio"]
    height_ratio = layout["height_ratio"]
    score = 0
    if target_lang == LANG_ZH:
        score += 1800 if int(anchor.lang) == LANG_ZH else -1200
    else:
        score += 300 if int(anchor.is_primary) else 0
    if anchor_in_band(y_ratio, PRIMARY_SUBTITLE_Y_BAND):
        score += 2200
    elif anchor_in_band(y_ratio, EXPANDED_SUBTITLE_Y_BAND):
        score += 650
    else:
        score -= 2600
    if anchor_in_band(x_ratio, SUBTITLE_X_SAFE_BAND):
        score += 450
    else:
        score -= 1800
    center_score = max(0.0, 1.0 - abs(x_ratio - 0.5) * 2.0)
    score += int(center_score * 850)
    if width_ratio >= 0.18:
        score += 850
    elif width_ratio >= 0.08:
        score += 360
    elif width_ratio >= MIN_AUTO_ANCHOR_WIDTH_RATIO:
        score += 80
    else:
        score -= 1200
    if not anchor_in_band(x_ratio, EDGE_TEXT_X_BAND):
        score -= 2200 if width_ratio < MIN_EDGE_ANCHOR_WIDTH_RATIO else 500
    if 0.015 <= height_ratio <= 0.09:
        score += 180
    else:
        score -= 260
    score += 120 if int(anchor.is_primary) else 0
    return (score, int(anchor.center_y), layout["width"], int(anchor.height))


def anchor_signature(anchor):
    return (
        int(anchor.center_x),
        int(anchor.center_y),
        int(anchor.height),
        int(anchor.lang),
        int(anchor.avg_width),
        int(anchor.min_width),
        int(anchor.mid_width),
        int(anchor.max_width),
    )


def pipeline_anchor_regions(anchor_array, video_width, video_height):
    """Publish the actual recognizer geometry for the preview overlay."""
    regions = []
    for index in range(anchor_array.size):
        anchor = anchor_array.data[index]
        width = min(anchor_width(anchor) / video_width, 1.0)
        height = min(int(anchor.height) / video_height, 1.0)
        regions.append({
            "x": max(0.0, min(int(anchor.center_x) / video_width - width / 2, 1 - width)),
            "y": max(0.0, min(int(anchor.center_y) / video_height - height / 2, 1 - height)),
            "width": width, "height": height,
        })
    return regions


def anchor_pipeline_rank(anchor, target_lang=LANG_AUTO, video_width=0, video_height=0):
    if video_width > 0 and video_height > 0:
        return anchor_layout_score(anchor, target_lang, video_width, video_height)
    width = anchor_width(anchor)
    if target_lang == LANG_ZH:
        return (
            1 if int(anchor.lang) == LANG_ZH else 0,
            int(anchor.center_y),
            width,
            int(anchor.is_primary),
            int(anchor.height),
        )
    return (
        int(anchor.is_primary),
        int(anchor.center_y),
        width,
        int(anchor.height),
    )


def ranked_anchor_indices(anchor_array, target_lang=LANG_AUTO, video_width=0, video_height=0):
    return sorted(
        range(anchor_array.size),
        key=lambda index: anchor_pipeline_rank(anchor_array.data[index], target_lang, video_width, video_height),
        reverse=True,
    )


def native_multibox_api_available(dll):
    return all(
        hasattr(dll, name)
        for name in (
            "CV_TYPE_8UC3",
            "cv_image",
            "subocr_detect",
            "subocr_lang_cls",
            "BoundingBoxArrayFree",
        )
    )


def box_horizontal_overlap_ratio(first, second):
    overlap = max(0.0, min(float(first["right"]), float(second["right"])) - max(float(first["left"]), float(second["left"])))
    return overlap / max(min(float(first["width"]), float(second["width"])), 1.0)


def should_probe_multiline_layout(anchor_array, video_width=0, video_height=0):
    if video_width <= 0 or video_height <= 0:
        return False
    if not anchor_array or int(anchor_array.size or 0) <= 0:
        return True
    allowed = []
    for index in range(anchor_array.size):
        anchor = anchor_array.data[index]
        layout = anchor_layout(anchor, video_width, video_height)
        if not anchor_in_band(layout["y_ratio"], MULTILINE_LAYOUT_Y_BAND):
            continue
        if not anchor_in_band(layout["x_ratio"], SUBTITLE_X_SAFE_BAND):
            continue
        if layout["width_ratio"] < MIN_AUTO_ANCHOR_WIDTH_RATIO:
            continue
        allowed.append(anchor)
    return bool(allowed)


def frame_box_to_dict(box, lang, scale_x=1.0, scale_y=1.0, frame_index=0):
    center_x = int(round(float(int(box.center_x)) * float(scale_x)))
    center_y = int(round(float(int(box.center_y)) * float(scale_y)))
    width = max(1, int(round(float(int(box.width)) * float(scale_x))))
    height = max(1, int(round(float(int(box.height)) * float(scale_y))))
    left = center_x - width // 2
    top = center_y - height // 2
    return {
        "frame_index": int(frame_index),
        "center_x": center_x,
        "center_y": center_y,
        "width": width,
        "height": height,
        "left": left,
        "top": top,
        "right": left + width,
        "bottom": top + height,
        "lang": int(lang),
    }


def is_frame_text_box_candidate(box, video_width=0, video_height=0):
    if video_width <= 0 or video_height <= 0:
        return False
    x_ratio = float(box["center_x"]) / float(video_width)
    y_ratio = float(box["center_y"]) / float(video_height)
    width_ratio = float(box["width"]) / float(video_width)
    height_ratio = float(box["height"]) / float(video_height)
    if not anchor_in_band(y_ratio, MULTILINE_LAYOUT_Y_BAND):
        return False
    if not anchor_in_band(x_ratio, SUBTITLE_X_SAFE_BAND):
        return False
    if width_ratio < 0.015 or not 0.006 <= height_ratio <= 0.14:
        return False
    return True


def merge_frame_text_boxes(boxes, video_width=0, video_height=0, frame_index=0):
    candidates = [box for box in boxes if is_frame_text_box_candidate(box, video_width, video_height)]
    if not candidates:
        return []
    ordered = sorted(candidates, key=lambda item: (item["center_y"], item["center_x"]))
    heights = sorted(max(int(item["height"]), 1) for item in ordered)
    median_height = heights[len(heights) // 2]
    row_tolerance = max(
        float(median_height) * MULTILINE_LAYOUT_ROW_CENTER_HEIGHT_RATIO,
        float(video_height) * 0.006,
    )
    rows = []
    for box in ordered:
        selected = None
        selected_distance = None
        for row in rows:
            center_y = sum(item["center_y"] for item in row) / len(row)
            mean_height = sum(item["height"] for item in row) / len(row)
            distance = abs(float(box["center_y"]) - center_y)
            height_delta = abs(float(box["height"]) - mean_height)
            if height_delta > mean_height * MULTILINE_LAYOUT_ROW_HEIGHT_RATIO:
                continue
            if distance <= row_tolerance and (selected_distance is None or distance < selected_distance):
                selected = row
                selected_distance = distance
        if selected is None:
            rows.append([box])
        else:
            selected.append(box)

    contiguous_rows = []
    for row in rows:
        groups = []
        for box in sorted(row, key=lambda item: item["left"]):
            if not groups:
                groups.append([box])
                continue
            current = groups[-1]
            current_right = max(item["right"] for item in current)
            mean_height = sum(item["height"] for item in current) / len(current)
            max_gap = max(mean_height, float(box["height"])) * MULTILINE_LAYOUT_ROW_WIDTH_GAP_RATIO
            if float(box["left"]) - float(current_right) <= max_gap:
                current.append(box)
            else:
                groups.append([box])
        contiguous_rows.extend(groups)

    merged = []
    for row in contiguous_rows:
        left = min(item["left"] for item in row)
        right = max(item["right"] for item in row)
        top = min(item["top"] for item in row)
        bottom = max(item["bottom"] for item in row)
        width = max(1, right - left)
        height = max(1, bottom - top)
        center_x = left + width // 2
        center_y = top + height // 2
        width_ratio = float(width) / float(video_width)
        x_ratio = float(center_x) / float(video_width)
        if width_ratio < MIN_AUTO_ANCHOR_WIDTH_RATIO:
            continue
        if not anchor_in_band(x_ratio, EDGE_TEXT_X_BAND) and width_ratio < MIN_EDGE_ANCHOR_WIDTH_RATIO:
            continue
        language_widths = {}
        for item in row:
            language_widths[int(item["lang"])] = language_widths.get(int(item["lang"]), 0) + int(item["width"])
        lang = max(language_widths, key=lambda value: (language_widths[value], -value))
        merged.append(
            {
                "frame_index": int(frame_index),
                "center_x": center_x,
                "center_y": center_y,
                "width": width,
                "height": height,
                "left": left,
                "top": top,
                "right": right,
                "bottom": bottom,
                "lang": int(lang),
                "box_count": len(row),
            }
        )
    return sorted(merged, key=lambda item: (item["center_y"], item["center_x"]))


def cluster_frame_text_lines(lines, video_width=0, video_height=0):
    clusters = []
    for line in sorted(lines, key=lambda item: (item["frame_index"], item["center_y"], item["center_x"])):
        selected = None
        selected_distance = None
        for cluster in clusters:
            if line["frame_index"] in cluster["frame_indices"]:
                continue
            center_y = sum(item["center_y"] for item in cluster["items"]) / len(cluster["items"])
            mean_height = sum(item["height"] for item in cluster["items"]) / len(cluster["items"])
            y_tolerance = max(
                float(video_height) * MULTILINE_LAYOUT_MIN_ROW_GAP_RATIO,
                max(float(line["height"]), mean_height) * MULTILINE_LAYOUT_CLUSTER_CENTER_HEIGHT_RATIO,
            )
            distance = abs(float(line["center_y"]) - center_y)
            if distance > y_tolerance:
                continue
            representative = {
                "left": sum(item["left"] for item in cluster["items"]) / len(cluster["items"]),
                "right": sum(item["right"] for item in cluster["items"]) / len(cluster["items"]),
                "width": sum(item["width"] for item in cluster["items"]) / len(cluster["items"]),
                "center_x": sum(item["center_x"] for item in cluster["items"]) / len(cluster["items"]),
            }
            if box_horizontal_overlap_ratio(line, representative) < 0.25 and abs(
                float(line["center_x"]) - representative["center_x"]
            ) > float(video_width) * 0.22:
                continue
            if selected_distance is None or distance < selected_distance:
                selected = cluster
                selected_distance = distance
        if selected is None:
            clusters.append({"items": [line], "frame_indices": {int(line["frame_index"])}})
        else:
            selected["items"].append(line)
            selected["frame_indices"].add(int(line["frame_index"]))
    return clusters


def representative_line_cluster(cluster):
    items = list(cluster.get("items") or [])
    if not items:
        return None

    def median_int(values):
        ordered = sorted(int(value) for value in values)
        return ordered[len(ordered) // 2]

    widths = sorted(max(int(item["width"]), 1) for item in items)
    language_support = {}
    for item in items:
        language_support[int(item["lang"])] = language_support.get(int(item["lang"]), 0) + int(item["width"])
    lang = max(language_support, key=lambda value: (language_support[value], -value))
    center_x = median_int(item["center_x"] for item in items)
    center_y = median_int(item["center_y"] for item in items)
    height = median_int(item["height"] for item in items)
    min_width = widths[max(0, int(round((len(widths) - 1) * 0.10)))]
    mid_width = widths[int(round((len(widths) - 1) * 0.50))]
    max_width = widths[int(round((len(widths) - 1) * 0.90))]
    avg_width = max(1, int(round(sum(widths) / len(widths))))
    anchor = SubtitleAnchor(
        center_x,
        center_y,
        max(height, 1),
        int(lang),
        0,
        max(min_width, min(avg_width, max_width)),
        max(1, min_width),
        max(min_width, min(mid_width, max_width)),
        max(max_width, mid_width, avg_width, min_width),
    )
    left = int(anchor.center_x) - anchor_width(anchor) // 2
    return {
        "anchor": anchor,
        "support_frames": sorted(int(value) for value in cluster.get("frame_indices") or set()),
        "support_count": len(cluster.get("frame_indices") or set()),
        "left": left,
        "right": left + anchor_width(anchor),
        "width": anchor_width(anchor),
        "center_x": int(anchor.center_x),
        "center_y": int(anchor.center_y),
        "height": int(anchor.height),
        "lang": int(anchor.lang),
    }


def select_multiline_cluster_pair(
    clusters,
    frame_count=0,
    frames_with_text=0,
    video_width=0,
    video_height=0,
    target_lang=LANG_AUTO,
):
    representatives = [representative_line_cluster(cluster) for cluster in clusters]
    representatives = [item for item in representatives if item]
    min_support = max(
        MULTILINE_LAYOUT_MIN_SUPPORT_FRAMES,
        int(math.ceil(max(int(frames_with_text or 0), 1) * MULTILINE_LAYOUT_MIN_SUPPORT_RATIO)),
    )
    representatives = [item for item in representatives if int(item["support_count"]) >= min_support]
    pairs = []
    ordered = sorted(representatives, key=lambda item: (item["center_y"], item["center_x"]))
    for first_index, first in enumerate(ordered):
        for second in ordered[first_index + 1 :]:
            if target_lang == LANG_ZH and LANG_ZH not in {int(first["lang"]), int(second["lang"])}:
                continue
            gap = int(second["center_y"]) - int(first["center_y"])
            max_height = max(int(first["height"]), int(second["height"]), 1)
            min_gap = max(
                float(video_height) * MULTILINE_LAYOUT_MIN_ROW_GAP_RATIO,
                float(max_height) * 0.60,
            )
            max_gap = max(
                min_gap,
                min(
                    float(video_height) * MULTILINE_LAYOUT_MAX_ROW_GAP_RATIO,
                    float(max_height) * 3.5,
                ),
            )
            if not min_gap <= float(gap) <= max_gap:
                continue
            overlap = box_horizontal_overlap_ratio(first, second)
            if overlap < MULTILINE_LAYOUT_MIN_HORIZONTAL_OVERLAP and abs(
                int(first["center_x"]) - int(second["center_x"])
            ) > int(round(video_width * 0.18)):
                continue
            cooccurrence = sorted(set(first["support_frames"]) & set(second["support_frames"]))
            if len(cooccurrence) < MULTILINE_LAYOUT_MIN_COOCCURRENCE_FRAMES:
                continue
            required_cooccurrence = int(
                math.ceil(
                    max(int(first["support_count"]), int(second["support_count"]))
                    * MULTILINE_LAYOUT_MIN_COOCCURRENCE_SUPPORT_RATIO
                )
            )
            if len(cooccurrence) < required_cooccurrence:
                continue
            score = (
                len(cooccurrence) * 10000
                + min(int(first["support_count"]), int(second["support_count"])) * 1000
                + int(round(overlap * 500))
                + int(first["center_y"] + second["center_y"])
            )
            pairs.append((score, first, second, cooccurrence))
    if not pairs:
        return None
    _score, first, second, cooccurrence = max(pairs, key=lambda item: item[0])
    lines = [first, second]
    primary_index = next((index for index, item in enumerate(lines) if int(item["lang"]) == LANG_ZH), 0)
    for index, item in enumerate(lines):
        item["anchor"].is_primary = 1 if index == primary_index else 0
    return {
        "lines": lines,
        "cooccurrence_frames": cooccurrence,
        "frame_count": int(frame_count),
        "frames_with_text": int(frames_with_text),
        "min_support_frames": int(min_support),
        "layout_mode": "multi_line",
    }


def select_stable_single_line_cluster(
    clusters,
    frame_count=0,
    frames_with_text=0,
    video_width=0,
    video_height=0,
    target_lang=LANG_AUTO,
):
    representatives = [representative_line_cluster(cluster) for cluster in clusters]
    representatives = [item for item in representatives if item]
    min_support = max(
        MULTILINE_LAYOUT_MIN_SUPPORT_FRAMES,
        int(math.ceil(max(int(frames_with_text or 0), 1) * MULTILINE_LAYOUT_MIN_SUPPORT_RATIO)),
    )
    candidates = []
    for item in representatives:
        if int(item["support_count"]) < min_support:
            continue
        if target_lang == LANG_ZH and int(item["lang"]) != LANG_ZH:
            continue
        center_x_ratio = float(item["center_x"]) / float(max(int(video_width or 0), 1))
        center_y_ratio = float(item["center_y"]) / float(max(int(video_height or 0), 1))
        width_ratio = float(item["width"]) / float(max(int(video_width or 0), 1))
        if not anchor_in_band(center_y_ratio, PRIMARY_SUBTITLE_Y_BAND):
            continue
        if not anchor_in_band(center_x_ratio, SUBTITLE_X_SAFE_BAND):
            continue
        if width_ratio < MULTILINE_LAYOUT_SINGLE_MIN_WIDTH_RATIO:
            continue
        candidates.append(item)
    if not candidates:
        return None
    selected = max(
        candidates,
        key=lambda item: (
            int(item["support_count"]),
            int(item["width"]),
            int(item["center_y"]),
        ),
    )
    selected["anchor"].is_primary = 1
    support_frames = list(selected["support_frames"])
    return {
        "lines": [selected],
        "cooccurrence_frames": support_frames,
        "frame_count": int(frame_count),
        "frames_with_text": int(frames_with_text),
        "min_support_frames": int(min_support),
        "layout_mode": "single_line",
    }


def multiline_pair_competes_with_single(pair, single):
    if not pair or not single or not single.get("lines"):
        return True
    reference = single["lines"][0]
    reference_support = max(int(reference["support_count"]), 1)
    reference_height = max(int(reference["height"]), 1)
    reference_width = max(int(reference["anchor"].mid_width), 1)
    for line in pair.get("lines") or []:
        if int(line["support_count"]) < math.ceil(
            reference_support * MULTILINE_LAYOUT_PAIR_SINGLE_SUPPORT_RATIO
        ):
            return False
        if int(line["height"]) < reference_height * MULTILINE_LAYOUT_PAIR_SINGLE_HEIGHT_RATIO:
            return False
        if int(line["anchor"].mid_width) < reference_width * MULTILINE_LAYOUT_PAIR_SINGLE_WIDTH_RATIO:
            return False
    return True


def multiline_probe_dimensions(video_width, video_height):
    width = max(int(video_width or 0), 1)
    height = max(int(video_height or 0), 1)
    longest = max(width, height)
    if longest <= MULTILINE_LAYOUT_MAX_DIMENSION:
        return width, height
    scale = float(MULTILINE_LAYOUT_MAX_DIMENSION) / float(longest)
    target_width = max(2, int(round(width * scale / 2.0)) * 2)
    target_height = max(2, int(round(height * scale / 2.0)) * 2)
    return target_width, target_height


def subtitle_cluster_visual_change(cluster, frames, width, height, video_width, video_height):
    """Measure text-band changes on the already decoded layout samples."""
    line = representative_line_cluster(cluster)
    indices = line["support_frames"] if line else []
    if len(indices) < 8:
        return None
    scale_x, scale_y = width / video_width, height / video_height
    left = line["center_x"] - line["width"] / 2
    top = line["center_y"] - line["height"] / 2
    offsets = [
        (min(height - 1, max(0, int((top + (y + 0.5) * line["height"] / 16) * scale_y))) * width
         + min(width - 1, max(0, int((left + (x + 0.5) * line["width"] / 96) * scale_x)))) * 3
        for y in range(16) for x in range(96)
    ]
    frame_bytes = width * height * 3
    first = indices[0] * frame_bytes
    changes = []
    for index in indices[1:]:
        current = index * frame_bytes
        changed = sum(
            max(abs(frames[first + offset + c] - frames[current + offset + c]) for c in range(3)) > 24
            for offset in offsets
        )
        changes.append(changed / len(offsets))
    return {"maxChangedRatio": round(max(changes), 4),
            "changingFrames": sum(value > 0.20 for value in changes),
            "sampleCount": len(indices)}


def exclude_static_layout_overlays(clusters, frames, width, height, video_width, video_height):
    """Exclude a separate persistent title only with a changing subtitle peer.

    Geometry alone treats a title below dialogue as bilingual subtitles. Use
    pixel changes (as in VideOCR's frame comparison) before starting the one
    full-video pipeline. A held subtitle or a lone still card stays eligible.
    """
    evidence = [subtitle_cluster_visual_change(c, frames, width, height, video_width, video_height)
                for c in clusters]
    dynamic = [representative_line_cluster(c) for c, e in zip(clusters, evidence)
               if e and e["changingFrames"] >= 3]
    retained, excluded = [], []
    for cluster, temporal in zip(clusters, evidence):
        line = representative_line_cluster(cluster)
        separate_style = any(
            line["height"] > other["height"] * 1.5
            and abs(line["center_y"] - other["center_y"]) > min(line["height"], other["height"]) * 2
            for other in dynamic
        ) if line else False
        if temporal and temporal["maxChangedRatio"] <= 0.10 and separate_style:
            excluded.append({"center_y": line["center_y"], "height": line["height"], **temporal})
        else:
            retained.append(cluster)
    return retained, excluded


def probe_multiline_layout(dll, ctx, video, args, source_subocr_dir, sample_seconds):
    if not native_multibox_api_available(dll):
        raise MultilineLayoutError("OCR runtime does not expose the official multi-box detection API")
    ffmpeg = resolve_ffmpeg_path(args, source_subocr_dir)
    if not ffmpeg:
        raise MultilineLayoutError("ffmpeg is unavailable for bounded subtitle line layout sampling")
    video_width = max(int(getattr(args, "video_width", 0) or 0), 1)
    video_height = max(int(getattr(args, "video_height", 0) or 0), 1)
    sample_width, sample_height = multiline_probe_dimensions(video_width, video_height)
    seconds = max(1.0, min(float(sample_seconds or 0.0), float(MULTILINE_LAYOUT_MAX_FRAMES)))
    command = [
        str(ffmpeg),
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-ss",
        "0",
        "-t",
        f"{seconds:.3f}",
        "-i",
        str(video),
        "-vf",
        f"fps={MULTILINE_LAYOUT_SAMPLE_FPS},scale={sample_width}:{sample_height}",
        "-an",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "pipe:1",
    ]
    started_at = time.perf_counter()
    try:
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=max(30.0, seconds * 3.0),
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise MultilineLayoutError(f"subtitle line layout sampling failed: {error}") from error
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", errors="replace").strip()[:300]
        raise MultilineLayoutError(f"subtitle line layout sampling failed: {message or result.returncode}")
    frame_bytes = sample_width * sample_height * 3
    frame_count = min(len(result.stdout) // frame_bytes, MULTILINE_LAYOUT_MAX_FRAMES)
    if frame_count <= 0:
        raise MultilineLayoutError("subtitle line layout sampling returned no decoded frames")
    scale_x = float(video_width) / float(sample_width)
    scale_y = float(video_height) / float(sample_height)
    observed_lines = []
    frames_with_text = 0
    cv_type = int(dll.CV_TYPE_8UC3())
    for frame_index in range(frame_count):
        offset = frame_index * frame_bytes
        frame_raw = result.stdout[offset : offset + frame_bytes]
        frame_buffer = (ctypes.c_ubyte * len(frame_raw)).from_buffer_copy(frame_raw)
        image = dll.cv_image(
            ctypes.cast(frame_buffer, ctypes.c_void_p),
            sample_width,
            sample_height,
            cv_type,
            sample_width * 3,
        )
        boxes = dll.subocr_detect(ctx, image)
        line_languages = None
        try:
            if int(boxes.size) <= 0:
                continue
            line_languages = dll.subocr_lang_cls(ctx, image, boxes)
            if int(line_languages.size) != int(boxes.size):
                raise MultilineLayoutError("native text-box language output size does not match detection boxes")
            frame_boxes = [
                frame_box_to_dict(
                    boxes.data[index],
                    line_languages.data[index].lang,
                    scale_x,
                    scale_y,
                    frame_index,
                )
                for index in range(boxes.size)
            ]
            frame_lines = merge_frame_text_boxes(frame_boxes, video_width, video_height, frame_index)
            if frame_lines:
                frames_with_text += 1
                observed_lines.extend(frame_lines)
        finally:
            if line_languages is not None:
                dll.SubtitleAnchorArrayFree(line_languages)
            dll.BoundingBoxArrayFree(boxes)
    clusters = cluster_frame_text_lines(observed_lines, video_width, video_height)
    clusters, excluded_overlays = exclude_static_layout_overlays(
        clusters, result.stdout, sample_width, sample_height, video_width, video_height,
    )
    multiline = select_multiline_cluster_pair(
        clusters,
        frame_count,
        frames_with_text,
        video_width,
        video_height,
        LANG_ZH if getattr(args, "target_language", "auto") == "zh" else LANG_AUTO,
    )
    single = select_stable_single_line_cluster(
        clusters,
        frame_count,
        frames_with_text,
        video_width,
        video_height,
        LANG_ZH if getattr(args, "target_language", "auto") == "zh" else LANG_AUTO,
    )
    rejected_pair_reason = ""
    if multiline and single and not multiline_pair_competes_with_single(multiline, single):
        rejected_pair_reason = "weaker_than_stable_single"
        selected = single
    else:
        selected = multiline or single
    diagnostic = {
        "strategy": "native_boxes_ycenter_height_clustering",
        "sample_seconds": round(seconds, 3),
        "sample_fps": int(MULTILINE_LAYOUT_SAMPLE_FPS),
        "sample_width": int(sample_width),
        "sample_height": int(sample_height),
        "frame_count": int(frame_count),
        "frames_with_text": int(frames_with_text),
        "observed_line_count": len(observed_lines),
        "cluster_count": len(clusters),
        "excluded_static_overlays": excluded_overlays,
        "confirmed": bool(selected),
        "elapsed_seconds": round(time.perf_counter() - started_at, 3),
    }
    if not selected:
        diagnostic["reason"] = "no_stable_subtitle_layout"
        return None, diagnostic
    if rejected_pair_reason:
        diagnostic["rejectedPairReason"] = rejected_pair_reason
    diagnostic["reason"] = (
        "stable_single_line_cluster"
        if selected.get("layout_mode") == "single_line"
        else "stable_cooccurring_line_pair"
    )
    diagnostic["cooccurrence_frames"] = list(selected["cooccurrence_frames"])
    diagnostic["lines"] = [
        {
            "order": index + 1,
            "center_x": int(item["center_x"]),
            "center_y": int(item["center_y"]),
            "width": int(item["width"]),
            "height": int(item["height"]),
            "lang": int(item["lang"]),
            "support_count": int(item["support_count"]),
        }
        for index, item in enumerate(selected["lines"])
    ]
    return selected, diagnostic


def layout_line_matches_predetected_anchor(line, anchor, video_width=0, video_height=0):
    line_anchor = line.get("anchor")
    line_center_x = int(line.get("center_x", int(line_anchor.center_x)))
    line_center_y = int(line.get("center_y", int(line_anchor.center_y)))
    line_height = max(int(line.get("height", int(line_anchor.height))), 1)
    line_width = max(int(line.get("width", anchor_width(line_anchor))), 1)
    line_box = {
        "center_x": line_center_x,
        "width": line_width,
        "left": int(line.get("left", line_center_x - line_width // 2)),
        "right": int(line.get("right", line_center_x - line_width // 2 + line_width)),
    }
    anchor_height = max(int(anchor.height), 1)
    max_vertical_distance = max(
        float(video_height) * 0.06,
        float(max(line_height, anchor_height)) * 3.5,
    )
    if abs(float(line_center_y) - float(int(anchor.center_y))) > max_vertical_distance:
        return False
    anchor_width_value = max(anchor_width(anchor), 1)
    anchor_box = {
        "center_x": int(anchor.center_x),
        "width": anchor_width_value,
        "left": int(anchor.center_x) - anchor_width_value // 2,
        "right": int(anchor.center_x) - anchor_width_value // 2 + anchor_width_value,
    }
    return box_horizontal_overlap_ratio(line_box, anchor_box) >= 0.25 or abs(
        line_center_x - int(anchor.center_x)
    ) <= int(round(float(video_width) * 0.18))


def selected_layout_matches_predetected_anchors(selected, anchor_array, video_width=0, video_height=0):
    guides = []
    if anchor_array:
        guides = [
            anchor_array.data[index]
            for index in range(int(anchor_array.size))
            if is_auto_subtitle_anchor_allowed(anchor_array.data[index], video_width, video_height)
        ]
    if not guides:
        return True, 0
    matched = any(
        layout_line_matches_predetected_anchor(line, anchor, video_width, video_height)
        for line in selected.get("lines") or []
        for anchor in guides
    )
    return matched, len(guides)


def create_multiline_pipeline_candidate(
    dll,
    ctx,
    video,
    args,
    source_subocr_dir,
    anchor_array,
    sample_seconds,
):
    video_width = int(getattr(args, "video_width", 0) or 0)
    video_height = int(getattr(args, "video_height", 0) or 0)
    if not should_probe_multiline_layout(anchor_array, video_width, video_height):
        return None, {"strategy": "native_boxes_ycenter_height_clustering", "confirmed": False, "reason": "not_suspected"}
    selected, diagnostic = probe_multiline_layout(
        dll,
        ctx,
        video,
        args,
        source_subocr_dir,
        sample_seconds,
    )
    if not selected:
        return None, diagnostic
    guide_matches, guide_count = selected_layout_matches_predetected_anchors(
        selected,
        anchor_array,
        video_width,
        video_height,
    )
    diagnostic["predetectedGuideCount"] = int(guide_count)
    if not guide_matches:
        diagnostic["candidateReason"] = str(diagnostic.get("reason") or "")
        diagnostic["reason"] = "layout_conflicts_with_predetected_anchor"
        diagnostic["confirmed"] = False
        return None, diagnostic
    buffer = (SubtitleAnchor * len(selected["lines"]))()
    for index, item in enumerate(selected["lines"]):
        buffer[index] = clone_subtitle_anchor(item["anchor"])
    if len(buffer) == 1 and selected.get("layout_mode") == "single_line" and anchor_array:
        # Layout samples choose the row; full-resolution predetection owns its
        # recognition height. Scaling the sample box back can change glyphs.
        line = selected["lines"][0]
        native_matches = [
            anchor_array.data[index] for index in range(anchor_array.size)
            if abs(int(anchor_array.data[index].center_y) - int(buffer[0].center_y))
            <= min(int(anchor_array.data[index].height), int(buffer[0].height)) * MULTILINE_LAYOUT_ROW_CENTER_HEIGHT_RATIO
            and abs(int(anchor_array.data[index].height) - int(buffer[0].height))
            <= int(buffer[0].height) * MULTILINE_LAYOUT_ROW_HEIGHT_RATIO
            and layout_line_matches_predetected_anchor(line, anchor_array.data[index], video_width, video_height)
        ]
        if len(native_matches) == 1:
            buffer[0].center_y = native_matches[0].center_y
            buffer[0].height = native_matches[0].height
            diagnostic["singleLineGeometrySource"] = "native_predetection"
    anchor_array = SubtitleAnchorArray(len(buffer), buffer)
    anchor_list = anchors_to_list(anchor_array)
    layout_mode = str(selected.get("layout_mode") or "multi_line")
    for index, item in enumerate(selected["lines"]):
        serialized = anchor_list[index]
        serialized.update(
            {
                "selected_for_pipeline": 1,
                "layout_mode": layout_mode,
                "line_order": index + 1,
                "support_count": int(item["support_count"]),
                "support_frames": list(item["support_frames"]),
                "cooccurrence_frames": list(selected["cooccurrence_frames"]),
                "pipeline_anchor": dict(serialized),
                "vertical_expansion": 0,
            }
        )
    return (anchor_array, buffer, anchor_list), diagnostic


def select_pipeline_anchors(
    anchor_array,
    attempted_signatures=None,
    target_lang=LANG_AUTO,
    video_width=0,
    video_height=0,
    video_duration_seconds=0,
):
    if not anchor_array or anchor_array.size <= 0:
        return anchor_array, None, None
    attempted_signatures = attempted_signatures or set()
    best_index = None
    for index in ranked_anchor_indices(anchor_array, target_lang, video_width, video_height):
        anchor = anchor_array.data[index]
        if anchor_signature(anchor) in attempted_signatures:
            continue
        if not is_auto_subtitle_anchor_allowed(anchor, video_width, video_height):
            continue
        best_index = index
        break
    if best_index is None:
        return None, None, None
    buffer = (SubtitleAnchor * 1)()
    buffer[0] = expand_anchor_for_pipeline(
        anchor_array.data[best_index],
        video_width,
        video_height,
        video_duration_seconds,
    )
    return SubtitleAnchorArray(1, buffer), buffer, best_index


def manual_region_anchor_match_score(anchor, region, video_width=0, video_height=0, target_lang=LANG_AUTO):
    video_width = max(int(video_width or 0), 1)
    video_height = max(int(video_height or 0), 1)
    if not isinstance(region, dict):
        return None
    region_left = float(region.get("x", 0.0))
    region_top = float(region.get("y", 0.0))
    region_right = region_left + float(region.get("width", 0.0))
    region_bottom = region_top + float(region.get("height", 0.0))
    anchor_width_ratio = max(float(anchor_width(anchor)) / float(video_width), 1.0 / video_width)
    anchor_height_ratio = max(float(int(anchor.height)) / float(video_height), 1.0 / video_height)
    center_x = float(int(anchor.center_x)) / float(video_width)
    center_y = float(int(anchor.center_y)) / float(video_height)
    anchor_left = center_x - anchor_width_ratio / 2.0
    anchor_right = center_x + anchor_width_ratio / 2.0
    anchor_top = center_y - anchor_height_ratio / 2.0
    anchor_bottom = center_y + anchor_height_ratio / 2.0
    overlap_x = max(0.0, min(anchor_right, region_right) - max(anchor_left, region_left))
    overlap_y = max(0.0, min(anchor_bottom, region_bottom) - max(anchor_top, region_top))
    horizontal_cover = overlap_x / max(min(anchor_width_ratio, region_right - region_left), 1e-6)
    vertical_cover = overlap_y / max(min(anchor_height_ratio, region_bottom - region_top), 1e-6)
    center_inside = region_left <= center_x <= region_right and region_top <= center_y <= region_bottom
    if not center_inside and (horizontal_cover < 0.2 or vertical_cover < 0.35):
        return None
    region_center_x = (region_left + region_right) / 2.0
    region_center_y = (region_top + region_bottom) / 2.0
    center_distance = abs(center_x - region_center_x) + 1.5 * abs(center_y - region_center_y)
    language_match = 1 if target_lang != LANG_ZH or int(anchor.lang) == LANG_ZH else 0
    return (
        1 if center_inside else 0,
        round(vertical_cover, 6),
        round(horizontal_cover, 6),
        language_match,
        round(-center_distance, 6),
        anchor_width(anchor),
    )


def select_manual_guided_pipeline_anchor(anchor_array, args, target_lang=LANG_AUTO):
    region = parse_manual_subtitle_region(args)
    if not region or not anchor_array or anchor_array.size <= 0:
        return None
    video_width = max(int(getattr(args, "video_width", 0) or DEFAULT_FALLBACK_VIDEO_WIDTH), 1)
    video_height = max(int(getattr(args, "video_height", 0) or DEFAULT_FALLBACK_VIDEO_HEIGHT), 1)
    ranked = []
    for index in range(anchor_array.size):
        score = manual_region_anchor_match_score(
            anchor_array.data[index],
            region,
            video_width,
            video_height,
            target_lang,
        )
        if score is not None:
            ranked.append((score, index))
    if not ranked:
        return None
    _score, selected_index = max(ranked, key=lambda item: item[0])
    buffer = (SubtitleAnchor * 1)()
    buffer[0] = expand_anchor_for_pipeline(
        anchor_array.data[selected_index],
        video_width,
        video_height,
        min_height_ratio=PIPELINE_ANCHOR_DRIFT_MIN_HEIGHT_RATIO,
    )
    # The native height is the recognizer's text-line scale, not a crop box.
    # A manual guide already found this line: inflating its height can include
    # a nearby title and make the real subtitle disappear from recognition.
    buffer[0].height = int(anchor_array.data[selected_index].height)
    buffer[0].center_y = int(anchor_array.data[selected_index].center_y)
    anchor_list = anchors_to_list(anchor_array)
    selected = dict(anchor_list[selected_index])
    selected["pipeline_anchor"] = anchors_to_list(SubtitleAnchorArray(1, buffer))[0]
    selected["selected_for_pipeline"] = 1
    selected["manual"] = 1
    selected["manual_guided_detected_anchor"] = 1
    selected["detected_anchor_index"] = int(selected_index)
    selected["region"] = region
    selected["video_width"] = video_width
    selected["video_height"] = video_height
    return SubtitleAnchorArray(1, buffer), buffer, [selected]


def count_cjk_chars(text):
    return len(re.findall(r"[\u4e00-\u9fff]", str(text or "")))


def count_latin_letters(text):
    return len(re.findall(r"[A-Za-z]", str(text or "")))


def strip_timed_prefix(text):
    return re.sub(r"^\[[^\]]+\]\s*", "", str(text or "").strip())


def strip_ocr_language_prefix(text):
    text = str(text or "").strip()
    if not text:
        return ""
    language_words = (
        "中文",
        "简体中文",
        "繁体中文",
        "国语",
        "普通话",
        "粤语",
        "英文",
        "英语",
        "法语",
        "法詞",
        "法词",
        "日语",
        "韩语",
        "德语",
        "俄语",
        "西班牙语",
        "葡萄牙语",
        "意大利语",
        "泰语",
        "越南语",
        "阿拉伯语",
    )
    language_pattern = "|".join(map(re.escape, sorted(language_words, key=len, reverse=True)))
    prefix_pattern = rf"^[\s\[\]【】()（）<>《》]*\s*(?:{language_pattern})\s*[\])）】>:：、,，.。;\-_/\\|]+\s*"
    loose_prefix_pattern = rf"^[\s\[\]【】()（）<>《》]*\s*(?:法詞|法词)(?=[不是没无要在有你我他她它这那一二三四五六七八九十\dA-Za-z])"
    previous = None
    while previous != text:
        previous = text
        text = re.sub(prefix_pattern, "", text, count=1, flags=re.IGNORECASE).strip()
        text = re.sub(loose_prefix_pattern, "", text, count=1, flags=re.IGNORECASE).strip()
    return text


def is_probably_english_text(text):
    text = strip_ocr_language_prefix(strip_timed_prefix(text))
    if count_cjk_chars(text) > 0:
        return False
    return count_latin_letters(text) >= 2 and bool(re.search(r"[A-Za-z]{2,}", text))


def keep_text_for_target_language(text, target_lang=LANG_ZH):
    if target_lang != LANG_ZH:
        return True
    if count_cjk_chars(text) > 0:
        return True
    return not is_probably_english_text(text)


def filter_subtitle_for_target_language(subtitle, target_lang=LANG_ZH, preserve_ordered_texts=False):
    if target_lang != LANG_ZH or preserve_ordered_texts:
        return subtitle
    texts = [text for text in subtitle.get("texts", []) if keep_text_for_target_language(text, target_lang)]
    if not texts:
        return None
    return {
        "start_us": subtitle["start_us"],
        "end_us": subtitle["end_us"],
        "texts": texts,
    }


def subtitle_language_stats(lines):
    bodies = [strip_timed_prefix(line) for line in (lines or []) if str(line or "").strip()]
    text = "\n".join(bodies)
    cjk = count_cjk_chars(text)
    latin = count_latin_letters(text)
    meaningful = cjk + latin
    return {
        "lines": len(bodies),
        "cjk": cjk,
        "latin": latin,
        "cjk_ratio": (cjk / meaningful) if meaningful else 0.0,
        "english_like_lines": sum(1 for line in bodies if is_probably_english_text(line)),
    }


def should_retry_for_target_language(stats, anchor_count, attempted_count, max_attempts, target_lang=LANG_AUTO):
    if anchor_count <= attempted_count or attempted_count >= max_attempts:
        return False
    if target_lang != LANG_ZH:
        return stats["lines"] <= 0
    if stats["lines"] <= 0:
        return True
    if stats["cjk"] <= 0:
        return True
    if stats["latin"] >= 12 and stats["cjk_ratio"] < 0.25:
        return True
    if stats["english_like_lines"] >= max(2, stats["lines"] // 2):
        return True
    return False


def should_retry_for_unstable_subtitle_area(stats, used_fallback_anchor, attempted_count, max_attempts):
    if attempted_count >= max_attempts:
        return False
    lines = int(stats.get("lines", 0) or 0)
    # A short video may contain exactly one valid cue. Cue count alone is
    # not evidence that the detected subtitle region is wrong.
    return lines <= 0


def should_switch_to_default_anchor_after_empty_candidates(
    empty_detected_attempts,
    default_fallback_tried,
    attempt,
    max_attempts,
):
    try:
        empty_count = int(empty_detected_attempts or 0)
        current_attempt = int(attempt or 0)
        total_attempts = int(max_attempts or 0)
    except (TypeError, ValueError):
        return False
    return (
        empty_count >= MAX_EMPTY_DETECTED_ANCHOR_ATTEMPTS_BEFORE_DEFAULT
        and not bool(default_fallback_tried)
        and current_attempt < total_attempts
    )


def is_stable_final_subtitle_result(result):
    if not isinstance(result, dict):
        return False
    stats = result.get("stats") or {}
    lines = int(stats.get("lines", 0) or 0)
    return lines > 0


def is_better_target_result(current, best, target_lang=LANG_AUTO):
    if best is None:
        return True
    current_stats = current["stats"]
    best_stats = best["stats"]
    if target_lang != LANG_ZH:
        current_meaningful = current_stats["cjk"] + current_stats["latin"]
        best_meaningful = best_stats["cjk"] + best_stats["latin"]
        return (
            current_stats["lines"],
            current_meaningful,
            current_stats["cjk"] + current_stats["english_like_lines"],
        ) > (
            best_stats["lines"],
            best_meaningful,
            best_stats["cjk"] + best_stats["english_like_lines"],
        )
    return (
        current_stats["cjk"],
        current_stats["cjk_ratio"],
        current_stats["lines"],
    ) > (
        best_stats["cjk"],
        best_stats["cjk_ratio"],
        best_stats["lines"],
    )


def decode_ocr_text(raw):
    for encoding in ("utf-8", "gb18030", "gbk"):
        try:
            return strip_ocr_language_prefix(raw.decode(encoding).replace("\x00", "").strip())
        except UnicodeDecodeError:
            continue
    return strip_ocr_language_prefix(raw.decode("utf-8", errors="replace").replace("\x00", "").strip())


def decode_subtitle_array(dll, subtitle_array):
    subtitles = []
    try:
        for index in range(subtitle_array.size):
            sub = subtitle_array.data[index]
            texts = []
            for text_index in range(sub.cstringArray.size):
                char_array = sub.cstringArray.data[text_index]
                if char_array.data and char_array.size:
                    raw = ctypes.string_at(char_array.data, char_array.size)
                    texts.append(decode_ocr_text(raw))
                dll.charArrayFree(char_array)
            dll.CStringArrayFree(sub.cstringArray)
            clean_texts = [text for text in texts if text]
            if clean_texts:
                subtitles.append(
                    {
                        "start_us": int(sub.start_us),
                        "end_us": int(sub.end_us),
                        "texts": clean_texts,
                    }
                )
    finally:
        dll.SubtitleArrayFree(subtitle_array)
    return subtitles


def subtitle_to_lines(subtitle):
    start = us_to_stamp(subtitle["start_us"])
    end = us_to_stamp(subtitle["end_us"])
    return [f"[{start} - {end}] {text}" for text in subtitle["texts"]]


def append_and_emit_subtitle_batch(
    subtitles,
    all_lines,
    *,
    target_lang=LANG_ZH,
    preserve_ordered_texts=False,
):
    """Publish one native result array as one Bridge event.

    ``subocr_query_new_subtitles`` already returns an array. Splitting that
    array into one JSON line per subtitle makes the Bridge repeatedly rebuild
    and checkpoint a growing task snapshot, so long videos slow down as their
    result count grows.
    """
    accepted_subtitles = []
    batch_lines = []
    for subtitle in subtitles or []:
        filtered = filter_subtitle_for_target_language(
            subtitle,
            target_lang,
            preserve_ordered_texts=preserve_ordered_texts,
        )
        if not filtered:
            continue
        lines = subtitle_to_lines(filtered)
        if not lines:
            continue
        accepted_subtitles.append(filtered)
        batch_lines.extend(lines)
    if not batch_lines:
        return 0
    all_lines.extend(batch_lines)
    payload = {
        "subtitles": accepted_subtitles,
        "lines": batch_lines,
        "total": len(all_lines),
    }
    if len(accepted_subtitles) == 1:
        payload["subtitle"] = accepted_subtitles[0]
    emit("subtitle", **payload)
    return len(batch_lines)


def classify_runtime_error(error):
    message = str(error or "").strip()
    lowered = message.casefold()
    error_type = type(error).__name__
    if isinstance(error, FileNotFoundError) or any(token in lowered for token in ("找不到 ocr 动态库", "找不到 ocr 模型资源", "运行库缺少文件")):
        return {
            "category": "dependency_missing",
            "retryable": False,
            "error_type": error_type,
        }
    if any(token in lowered for token in ("原生运行库加载失败", "onnxruntime", "directml", "dll", "初始化失败", "winerror")):
        return {
            "category": "runtime_compatibility",
            "retryable": True,
            "error_type": error_type,
        }
    if any(token in lowered for token in ("找不到视频文件", "视频不存在")):
        return {
            "category": "input_missing",
            "retryable": False,
            "error_type": error_type,
        }
    if any(token in lowered for token in ("没有识别到字幕区域", "没有找到可用的字幕区域", "too few subtitle lines", "wrong subtitle area")):
        return {
            "category": "subtitle_not_found",
            "retryable": False,
            "error_type": error_type,
        }
    return {
        "category": "ocr_processing",
        "retryable": False,
        "error_type": error_type,
    }


def run(args):
    video = Path(args.video).resolve()
    source_subocr_dir = Path(args.subocr_dir).resolve()
    if not video.exists():
        raise FileNotFoundError(f"找不到视频文件：{video}")
    args.video = str(video)
    args.subocr_dir = str(source_subocr_dir)

    detected_video_width, detected_video_height, _video_size_source = probe_video_size(video, args, source_subocr_dir)
    if not int(getattr(args, "video_width", 0) or 0):
        args.video_width = detected_video_width
    if not int(getattr(args, "video_height", 0) or 0):
        args.video_height = detected_video_height

    requested_fps = coerce_int(args.fps, 16, 1, 60)
    effective_fps = choose_effective_ocr_fps(requested_fps, args.min_subtitle_ms)
    anchor_scan_max_sec = choose_anchor_scan_max_sec(args)
    anchor_timeout_sec = choose_anchor_timeout_sec(args)
    args.requested_fps = requested_fps
    args.effective_fps = effective_fps
    args.safe_fps_enabled = should_use_safe_effective_fps()
    args.effective_anchor_max_sec = anchor_scan_max_sec
    args.effective_anchor_timeout_sec = anchor_timeout_sec or 0
    args.manual_subtitle_region = bool(parse_manual_subtitle_region(args))
    args.video_duration_seconds = probe_video_duration_seconds(video, args, source_subocr_dir)
    args.anchor_probe_windows = build_anchor_probe_windows(
        args.video_duration_seconds,
        anchor_scan_max_sec,
    )
    args.requested_backend = normalize_subocr_backend(getattr(args, "backend", OCR_BACKEND_AUTO))
    args.backend_policy = select_backend_for_video(args, source_subocr_dir)
    args.backend = str(args.backend_policy.get("selected_backend") or args.requested_backend)
    run_started_at = float(getattr(args, "ocr_input_preparation_started_at", 0) or time.perf_counter())

    backend = normalize_subocr_backend(getattr(args, "backend", OCR_BACKEND_AUTO))
    runtime_subocr_dir = prepare_runtime_subocr_dir(source_subocr_dir, args)
    runtime_info = configure_runtime_environment(runtime_subocr_dir, args)
    runtime_info.update(build_runtime_diagnostics(source_subocr_dir, runtime_subocr_dir, args))
    runtime_info["manual_subtitle_region"] = bool(getattr(args, "manual_subtitle_region", False))
    runtime_info["anchor_locator"] = {
        "strategy": "initial_then_multi_window",
        "initial_scan_seconds": int(anchor_scan_max_sec),
        "planned_windows": list(args.anchor_probe_windows),
        "manual_region_bypasses_multi_window": bool(getattr(args, "manual_subtitle_region", False)),
    }
    runtime_info["priority"] = boost_process_priority()
    emit("diagnostic", **runtime_info)

    resources_dir = source_subocr_dir / "alg-resources"
    dll, resources_dir = load_dll(
        runtime_subocr_dir,
        resources_dir=resources_dir,
        ort_directml_dir=resolve_ort_directml_dir(args),
    )
    attempted_signatures = set()
    best_result = None
    # A pipeline attempt decodes the complete video and owns the recognizer
    # session. Re-running it for another anchor multiplies both costs on long
    # videos, so anchor selection must finish before this single invocation.
    max_attempts = choose_pipeline_attempt_limit(args.max_anchor_attempts)
    target_lang = LANG_ZH if getattr(args, "target_language", "auto") == "zh" else LANG_AUTO
    manual_anchor_requested = bool(getattr(args, "manual_subtitle_region", False))
    trusted_manual_region = bool(manual_anchor_requested and getattr(args, "trusted_subtitle_region", False))
    if manual_anchor_requested:
        max_attempts = 1
    effective_device = -1 if backend == OCR_BACKEND_CPU else int(args.device)
    force_default_next = False
    empty_detected_attempts = 0
    default_fallback_tried = False
    multi_window_probe_attempted = False

    for attempt in range(1, max_attempts + 1):
        ctx = None
        anchors = None
        pipeline_anchors = None
        pipeline_anchor_buffer = None
        all_lines = []
        anchor_metrics = {}
        pipeline_metrics = {}
        confirmed_multiline = False
        try:
            emit("status", message="正在加载望言 OCR 模型" if attempt == 1 else "正在重新加载 OCR 模型并切换字幕区域")
            ctx = dll.subocr_init(encode_path(resources_dir), effective_device)
            if not ctx:
                raise RuntimeError("望言 OCR 初始化失败")

            emit("status", message="正在快速定位字幕区域")
            ret = 0 if trusted_manual_region else dll.subocr_start_predet(ctx, encode_path(video), int(anchor_scan_max_sec), LANG_ZH)
            if ret != 0:
                emit("status", message=f"字幕区域分析已启动（返回值 {ret}）")
            if trusted_manual_region:
                predet_finished = True
            else:
                predet_finished = wait_stage(
                    dll,
                    ctx,
                    "anchors",
                    timeout_sec=anchor_timeout_sec,
                    metrics=anchor_metrics,
                )

            if trusted_manual_region:
                anchors = None
                anchor_count = 1
            else:
                anchors = dll.subocr_query_anchors(ctx)
                anchor_count = int(anchors.size)
            used_fallback_anchor = False
            manual_anchor_candidate = None
            if manual_anchor_requested:
                manual_anchor_candidate = (
                    create_manual_anchor_candidate(args, target_lang)
                    if trusted_manual_region or anchors is None
                    else select_manual_guided_pipeline_anchor(anchors, args, target_lang)
                )
                if not manual_anchor_candidate:
                    manual_anchor_candidate = create_manual_anchor_candidate(args, target_lang)
            default_reason = ""
            if not manual_anchor_candidate and not force_default_next:
                multiline_candidate, multiline_diagnostic = create_multiline_pipeline_candidate(
                    dll,
                    ctx,
                    video,
                    args,
                    source_subocr_dir,
                    anchors,
                    anchor_scan_max_sec,
                )
                emit("diagnostic", subtitle_layout=multiline_diagnostic)
                if multiline_candidate:
                    pipeline_anchors, pipeline_anchor_buffer, anchor_list = multiline_candidate
                    selected_anchor_index = 0
                    anchor_count = int(pipeline_anchors.size)
                    confirmed_multiline = True
                    attempted_signatures.update(anchor_signature(anchor) for anchor in pipeline_anchor_buffer)
                    for item in anchor_list:
                        item["attempt"] = attempt
                    emit("status", message=f"已确认 {anchor_count} 行字幕布局，正在按视觉顺序同步识别")
                elif anchor_count > 0:
                    pipeline_anchors, pipeline_anchor_buffer, selected_anchor_index = select_pipeline_anchors(
                        anchors,
                        attempted_signatures,
                        target_lang,
                        int(args.video_width),
                        int(args.video_height),
                        float(getattr(args, "video_duration_seconds", 0) or 0),
                    )
                    if selected_anchor_index is None:
                        default_reason = "detected_candidates_exhausted"
                    else:
                        attempted_signatures.add(anchor_signature(anchors.data[selected_anchor_index]))
                        for index in range(anchors.size):
                            anchors.data[index].is_primary = 1 if index == selected_anchor_index else 0
                        anchor_list = anchors_to_list(anchors)
                        pipeline_anchor_list = anchors_to_list(SubtitleAnchorArray(1, pipeline_anchor_buffer))
                        if pipeline_anchor_list:
                            anchor_list[selected_anchor_index]["pipeline_anchor"] = pipeline_anchor_list[0]
                        anchor_list[selected_anchor_index]["selected_for_pipeline"] = 1
                        anchor_list[selected_anchor_index]["layout_mode"] = "single_line"
                        anchor_list[selected_anchor_index]["attempt"] = attempt
                        if not predet_finished:
                            anchor_list[selected_anchor_index]["partial_scan"] = 1
                            emit("status", message="快速定位超时，已保留已找到的字幕区域继续识别")
                else:
                    default_reason = "no_detected_anchor"
            elif not manual_anchor_candidate and anchor_count > 0 and force_default_next:
                default_reason = "empty_detected_anchors"
                force_default_next = False
            if (
                not manual_anchor_candidate
                and pipeline_anchors is None
                and not force_default_next
                and not multi_window_probe_attempted
            ):
                multi_window_probe_attempted = True
                if args.anchor_probe_windows:
                    emit("status", message="首段未找到有效字幕区域，正在抽取中后段画面补充定位")
                probe_result = locate_anchor_from_probe_windows(
                    dll,
                    resources_dir,
                    video,
                    args,
                    source_subocr_dir,
                    effective_device,
                    target_lang,
                    attempted_signatures,
                )
                emit("diagnostic", anchor_locator=probe_result["diagnostic"])
                if probe_result["pipeline_anchors"] is not None:
                    pipeline_anchors = probe_result["pipeline_anchors"]
                    pipeline_anchor_buffer = probe_result["pipeline_anchor_buffer"]
                    anchor_list = probe_result["anchor_list"]
                    selected_anchor_index = 0
                    anchor_count = max(int(probe_result["anchor_count"]), 1)
                    confirmed_multiline = int(pipeline_anchors.size) > 1
                    selected_signatures = list(probe_result.get("selected_signatures") or [])
                    if probe_result.get("selected_signature") is not None:
                        selected_signatures.append(probe_result["selected_signature"])
                    attempted_signatures.update(selected_signatures)
                    for item in anchor_list:
                        item["attempt"] = attempt
                    default_reason = ""
                    emit(
                        "status",
                        message=(
                            f"已通过中后段画面确认 {anchor_count} 行字幕布局，继续提取字幕"
                            if confirmed_multiline
                            else "已通过中后段画面定位到有效字幕区域，继续提取字幕"
                        ),
                    )
            if not manual_anchor_candidate and default_reason:
                pipeline_anchors, pipeline_anchor_buffer, anchor_list = create_default_anchor_candidate(
                    video,
                    args,
                    target_lang,
                    source_subocr_dir,
                    reason=default_reason,
                )
                default_signature = anchor_signature(pipeline_anchor_buffer[0])
                if default_signature in attempted_signatures or default_fallback_tried:
                    break
                selected_anchor_index = 0
                anchor_count = 1
                used_fallback_anchor = True
                default_fallback_tried = True
                attempted_signatures.add(anchor_signature(pipeline_anchor_buffer[0]))
                anchor_list[0]["attempt"] = attempt
                if default_reason == "empty_detected_anchors":
                    emit("status", message="候选字幕区域连续无结果，已改用画面下方默认字幕区")
                elif default_reason == "detected_candidates_exhausted":
                    emit("status", message="自动锚点候选已试完，已改用画面下方默认字幕区")
                else:
                    emit("status", message="未在快速采样中找到字幕区域，改用画面下方默认字幕区继续识别")
            if not manual_anchor_candidate:
                manual_anchor_candidate = create_manual_anchor_candidate(args, target_lang)
            if manual_anchor_candidate:
                pipeline_anchors, pipeline_anchor_buffer, anchor_list = manual_anchor_candidate
                selected_anchor_index = 0
                anchor_count = 1
                used_fallback_anchor = False
                if trusted_manual_region and anchor_list:
                    anchor_list[0]["trusted_manual_region"] = 1
                anchor_list[0]["attempt"] = attempt
                if anchor_list[0].get("manual_guided_detected_anchor"):
                    emit("status", message="手动字幕区已吸附到框内真实字幕行")
                else:
                    emit("status", message="正在使用手动字幕区域")
            emit("anchors", count=int(anchor_count), anchors=anchor_list,
                 regions=pipeline_anchor_regions(pipeline_anchors, int(args.video_width), int(args.video_height)))

            if not predet_finished:
                if anchors is not None:
                    dll.SubtitleAnchorArrayFree(anchors)
                    anchors = None
                if ctx:
                    dll.subocr_deinit(ctx)
                    ctx = None
                if args.mode != "anchors":
                    emit("status", message="正在重新加载 OCR 模型并继续提取")
                    ctx = dll.subocr_init(encode_path(resources_dir), effective_device)
                    if not ctx:
                        raise RuntimeError("望言 OCR 初始化失败")

            if args.mode == "anchors":
                message = "快速定位未找到稳定区域，已生成默认字幕区" if used_fallback_anchor else f"锚点分析完成，找到 {anchor_count} 个字幕区域"
                anchor_metrics["stages"] = {"anchors": stage_metrics_report(anchor_metrics)}
                emit_done(args, text="", message=message, started_at=run_started_at, metrics=anchor_metrics)
                return

            if attempt == 1 and effective_fps != requested_fps:
                emit(
                    "status",
                    message=f"OCR 已按最短字幕时长启用安全有效 FPS：{requested_fps}->{effective_fps}",
                )
            if attempt == 1:
                emit("status", message="正在提取字幕")
            else:
                emit("status", message=f"正在使用第 {attempt} 个候选字幕区域重新提取")
            ret = dll.subocr_start_pipeline(ctx, encode_path(video), int(effective_fps), pipeline_anchors, int(args.min_subtitle_ms) * 1000)
            if ret != 0:
                emit("status", message=f"字幕提取已启动（返回值 {ret}）")

            def collect_new():
                subtitle_array = dll.subocr_query_new_subtitles(ctx)
                new_subtitles = decode_subtitle_array(dll, subtitle_array)
                line_count = append_and_emit_subtitle_batch(
                    new_subtitles,
                    all_lines,
                    target_lang=target_lang,
                    preserve_ordered_texts=confirmed_multiline,
                )
                return {"subtitle_count": len(new_subtitles), "line_count": line_count}

            wait_stage(
                dll,
                ctx,
                "pipeline",
                collect_subtitles=collect_new,
                metrics=pipeline_metrics,
                effective_fps=effective_fps,
            )
            pipeline_metrics["stages"] = {
                "anchors": stage_metrics_report(anchor_metrics),
                "pipeline": stage_metrics_report(pipeline_metrics),
            }
            all_lines = list(dict.fromkeys(line for line in all_lines if line.strip()))
            stats = subtitle_language_stats(all_lines)
            current_result = {
                "lines": all_lines,
                "stats": stats,
                "used_fallback_anchor": bool(used_fallback_anchor),
                "metrics": dict(pipeline_metrics),
            }
            if is_better_target_result(current_result, best_result, target_lang):
                best_result = current_result
            if int(stats.get("lines", 0) or 0) <= 0 and not used_fallback_anchor:
                empty_detected_attempts += 1
            elif int(stats.get("lines", 0) or 0) > 0:
                empty_detected_attempts = 0
            if should_switch_to_default_anchor_after_empty_candidates(
                empty_detected_attempts,
                default_fallback_tried,
                attempt,
                max_attempts,
            ):
                force_default_next = True
                emit(
                    "reset_subtitles",
                    message="候选字幕区域连续没有结果，正在切换到画面下方默认字幕区",
                    attempt=attempt + 1,
                )
                continue
            if used_fallback_anchor and int(stats.get("lines", 0) or 0) <= 0:
                emit_done(
                    args,
                    text="",
                    message="默认字幕区域也未识别到字幕",
                    started_at=run_started_at,
                    metrics=pipeline_metrics,
                )
                return
            if should_retry_for_unstable_subtitle_area(stats, used_fallback_anchor, len(attempted_signatures), max_attempts):
                if attempt >= max_attempts:
                    break
                emit(
                    "reset_subtitles",
                    message="当前字幕区域识别结果过少，正在自动切换字幕区域重试",
                    attempt=attempt + 1,
                )
                continue
            if should_retry_for_target_language(stats, int(anchor_count), len(attempted_signatures), max_attempts, target_lang):
                if attempt >= max_attempts:
                    break
                retry_message = (
                    "检测到当前区域不像中文字幕，正在自动切换字幕区域重试"
                    if target_lang == LANG_ZH
                    else "当前字幕区域没有稳定识别到字幕，正在自动切换字幕区域重试"
                )
                emit(
                    "reset_subtitles",
                    message=retry_message,
                    attempt=attempt + 1,
                )
                continue
            emit_done(
                args,
                text="\n".join(all_lines),
                message=f"字幕提取完成，共 {len(all_lines)} 条",
                started_at=run_started_at,
                metrics=pipeline_metrics,
            )
            return
        finally:
            if anchors is not None:
                dll.SubtitleAnchorArrayFree(anchors)
            if ctx:
                try:
                    dll.subocr_stop_all(ctx)
                except Exception:
                    pass
                dll.subocr_deinit(ctx)

    if best_result is not None:
        if not best_result.get("used_fallback_anchor") and not is_stable_final_subtitle_result(best_result):
            raise RuntimeError("OCR only recognized too few subtitle lines; suspected wrong subtitle area")
        lines = best_result["lines"]
        emit_done(
            args,
            text="\n".join(lines),
            message=f"字幕提取完成，共 {len(lines)} 条",
            started_at=run_started_at,
            metrics=best_result.get("metrics"),
        )
        return
    raise RuntimeError("没有找到可用的字幕区域")


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Run local Wangyan SubtitleOCR from CineFlow.")
    parser.add_argument("--video", required=True)
    parser.add_argument("--subocr-dir", required=True)
    parser.add_argument("--mode", choices=("pipeline", "anchors"), default="pipeline")
    parser.add_argument("--fps", type=int, default=16)
    parser.add_argument("--min-subtitle-ms", type=int, default=250)
    parser.add_argument("--max-sec", type=int, default=1200)
    parser.add_argument("--anchor-max-sec", type=int, default=None)
    parser.add_argument("--anchor-timeout-sec", type=int, default=None)
    parser.add_argument("--video-width", type=int, default=0)
    parser.add_argument("--video-height", type=int, default=0)
    parser.add_argument("--subtitle-region", default="")
    parser.add_argument("--trusted-subtitle-region", action="store_true")
    parser.add_argument("--ffprobe-path", default=os.environ.get("SHUYING_FFPROBE_PATH", ""))
    parser.add_argument("--ffmpeg-path", default=os.environ.get("SHUYING_FFMPEG_PATH", ""))
    parser.add_argument("--device", type=int, default=0)
    parser.add_argument("--max-anchor-attempts", type=int, default=MAX_PIPELINE_ANCHOR_ATTEMPTS)
    parser.add_argument("--target-language", choices=("auto", "zh"), default="auto")
    parser.add_argument("--ort-directml-dir", default=os.environ.get("SHUYING_ORT_DIRECTML_DIR", ""))
    parser.add_argument("--backend", choices=(OCR_BACKEND_AUTO, OCR_BACKEND_CPU), default=get_default_ocr_backend())
    parser.add_argument("--require-acceleration", action="store_true")
    parser.add_argument("--no-backend-calibration", action="store_true")
    return parser.parse_args(argv)


@contextmanager
def display_oriented_ocr_input(args):
    """Feed the native decoder displayed pixels, not sideways storage pixels.

    The native vd_* API ignores the display matrix. Apply a declared rotation
    once before anchor detection and OCR, losslessly; never retry recognition
    or modify the original video used for audio/identity and export provenance.
    """
    video = Path(args.video).resolve()
    if not video.is_file():
        raise FileNotFoundError(f"找不到视频文件：{video}")
    ffprobe = resolve_ffprobe_path(args, Path(args.subocr_dir))
    if not ffprobe:
        raise RuntimeError("字幕识别所需的视频信息读取组件缺失")
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    metadata = subprocess.run(
        [str(ffprobe), "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream_side_data=rotation:stream_tags=rotate", "-of", "json", str(video)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15,
        creationflags=creationflags,
    )
    if metadata.returncode:
        raise RuntimeError("无法读取视频的显示方向，字幕提取未启动")
    streams = json.loads(metadata.stdout).get("streams") or []
    if not streams:
        raise RuntimeError("视频中没有可读取的画面轨道")
    stream = streams[0]
    rotation = next((item["rotation"] for item in stream.get("side_data_list", [])
                     if "rotation" in item), (stream.get("tags") or {}).get("rotate", 0))
    rotation = float(rotation)
    if not math.isfinite(rotation):
        raise RuntimeError("视频的显示方向信息无效")
    if math.isclose(rotation % 360, 0, abs_tol=0.001):
        yield args
        return
    ffmpeg = resolve_ffmpeg_path(args, Path(args.subocr_dir))
    if not ffmpeg:
        raise RuntimeError("字幕识别所需的视频方向处理组件缺失")
    emit("status", message="正在按视频播放方向准备字幕画面")
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(
        prefix="shuying-ocr-orientation-",
        dir=str(subocr_temp_parent()),
    ) as folder:
        # NUT preserves the demuxer time base. Matroska rounds fractional frame
        # timestamps to milliseconds and changes exported subtitle boundaries.
        oriented = Path(folder) / "display.nut"
        result = subprocess.run(
            [str(ffmpeg), "-hide_banner", "-loglevel", "error", "-nostdin", "-n",
             "-copyts", "-start_at_zero", "-i", str(video), "-map", "0:v:0",
             "-an", "-sn", "-dn", "-map_metadata", "-1", "-fps_mode", "passthrough",
             "-enc_time_base", "demux", "-c:v", "ffv1", "-level", "3",
             # NUT does not retain YUV colorimetry. Resolve it to the displayed
             # RGB pixels before lossless encoding, as the OCR decoder consumes
             # 8-bit RGB frames; otherwise BT.709 is silently read as BT.601.
             "-pix_fmt", "bgr0", str(oriented)],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=creationflags,
        )
        if result.returncode or not oriented.is_file() or not oriented.stat().st_size:
            raise RuntimeError("视频显示方向处理失败，字幕提取未启动")
        processing_args = copy(args)
        processing_args.video = str(oriented)
        processing_args.ocr_input_preparation_started_at = started
        # Read actual displayed dimensions rather than trusting caller/env coded
        # dimensions. Manual region ratios continue to refer to the shown frame.
        output_metadata = subprocess.run(
            [str(ffprobe), "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=width,height:stream_side_data=rotation", "-of", "json", str(oriented)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15,
            creationflags=creationflags,
        )
        if output_metadata.returncode:
            raise RuntimeError("无法核对处理后的视频画面，字幕提取未启动")
        output_streams = json.loads(output_metadata.stdout).get("streams") or []
        if not output_streams:
            raise RuntimeError("处理后的视频缺少画面轨道，字幕提取未启动")
        displayed = output_streams[0]
        processing_args.video_width = int(displayed.get("width") or 0)
        processing_args.video_height = int(displayed.get("height") or 0)
        if processing_args.video_width <= 0 or processing_args.video_height <= 0:
            raise RuntimeError("处理后的视频画面尺寸无效，字幕提取未启动")
        if any(abs(float(item.get("rotation", 0))) > 0.001 for item in displayed.get("side_data_list", [])):
            raise RuntimeError("视频画面方向未正确处理，字幕提取未启动")
        emit("video_orientation", rotation=rotation, lossless=True,
             elapsed_seconds=round(time.perf_counter() - started, 3),
             temporary_bytes=oriented.stat().st_size)
        yield processing_args


def main(argv=None):
    args = parse_args(argv or sys.argv[1:])
    try:
        with display_oriented_ocr_input(args) as processing_args:
            run(processing_args)
    except Exception as error:
        details = classify_runtime_error(error)
        emit(
            "error",
            message=str(error),
            backend=str(getattr(args, "backend", OCR_BACKEND_AUTO) or OCR_BACKEND_AUTO),
            **details,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
