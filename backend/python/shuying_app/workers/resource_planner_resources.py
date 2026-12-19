# -*- coding: utf-8 -*-
"""Runtime CPU, memory, and worker-count planning."""

from __future__ import annotations

import ctypes
import json
import os
import platform
import subprocess
from pathlib import Path

_CPU_HARDWARE_PROFILE_CACHE = None
_AGGRESSIVE_PERFORMANCE_MODES = {"adaptive", "performance", "turbo", "max", "maximum"}
_SAFE_PERFORMANCE_MODES = {"safe", "smooth", "quiet", "eco"}


def _clamp_int(value, lower, upper, default=None):
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        number = default if default is not None else lower
    return max(int(lower), min(int(number), int(upper)))


def _env_positive_int(name, upper_bound=32):
    env_value = os.environ.get(name, "").strip()
    if env_value:
        try:
            value = int(env_value)
            if value > 0:
                return max(1, min(value, upper_bound))
        except ValueError:
            pass
    return None


def get_video_performance_mode():
    value = (
        os.environ.get("SHUYING_VIDEO_PERFORMANCE_MODE")
        or os.environ.get("SHUYING_PERFORMANCE_MODE")
        or "adaptive"
    )
    mode = str(value or "adaptive").strip().casefold()
    if mode in _SAFE_PERFORMANCE_MODES:
        return "safe"
    if mode in _AGGRESSIVE_PERFORMANCE_MODES:
        return "adaptive" if mode in {"adaptive", "performance"} else mode
    return "balanced"


def get_video_target_utilization(performance_mode=None):
    configured = os.environ.get("SHUYING_VIDEO_TARGET_UTILIZATION", "").strip()
    if configured:
        return _clamp_int(configured, 65, 95, default=90)
    mode = str(performance_mode or get_video_performance_mode()).strip().casefold()
    if mode == "safe":
        return 72
    if mode == "balanced":
        return 82
    if mode in {"max", "maximum"}:
        return 93
    return 90


def _is_aggressive_performance_mode(performance_mode=None):
    return str(performance_mode or get_video_performance_mode()).strip().casefold() in _AGGRESSIVE_PERFORMANCE_MODES


def _safe_positive_int(value, default=None, upper_bound=None):
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return default
    if number <= 0:
        return default
    if upper_bound is not None:
        number = min(number, int(upper_bound))
    return max(1, number)


def _dedupe_texts(items):
    unique = []
    seen = set()
    for item in items or ():
        text = str(item or "").strip()
        if not text:
            continue
        key = text.casefold()
        if key in seen:
            continue
        seen.add(key)
        unique.append(text)
    return unique


def _background_creationflags():
    if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW"):
        return subprocess.CREATE_NO_WINDOW
    return 0


def _probe_windows_cpu_records():
    if os.name != "nt":
        return []
    command = [
        "powershell",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        (
            "$items = Get-CimInstance Win32_Processor | "
            "Select-Object Name,Manufacturer,NumberOfCores,NumberOfLogicalProcessors; "
            "$items | ConvertTo-Json -Compress"
        ),
    ]
    try:
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_background_creationflags(),
            timeout=4,
        )
    except Exception:
        return []
    if result.returncode != 0:
        return []
    text = str(result.stdout or "").strip()
    if not text:
        return []
    try:
        payload = json.loads(text)
    except Exception:
        return []
    if isinstance(payload, dict):
        payload = [payload]
    records = []
    for item in payload or ():
        if not isinstance(item, dict):
            continue
        records.append(
            {
                "name": str(item.get("Name") or "").strip(),
                "manufacturer": str(item.get("Manufacturer") or "").strip(),
                "physical_cores": _safe_positive_int(item.get("NumberOfCores")),
                "logical_cores": _safe_positive_int(item.get("NumberOfLogicalProcessors")),
            }
        )
    return records


def _probe_proc_cpu_records():
    cpuinfo_path = Path("/proc/cpuinfo")
    if not cpuinfo_path.exists():
        return []
    try:
        text = cpuinfo_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return []
    names = []
    manufacturers = []
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, value = [part.strip() for part in line.split(":", 1)]
        if key.casefold() in {"model name", "hardware", "processor"}:
            names.append(value)
        elif key.casefold() in {"vendor_id", "cpu implementer"}:
            manufacturers.append(value)
    names = _dedupe_texts(names)
    manufacturers = _dedupe_texts(manufacturers)
    if not names and not manufacturers:
        return []
    return [
        {
            "name": names[0] if names else "",
            "manufacturer": manufacturers[0] if manufacturers else "",
            "physical_cores": None,
            "logical_cores": os.cpu_count() or None,
        }
    ]


def _cpu_profile_text(profile):
    profile = dict(profile or {})
    values = []
    for key in ("name", "manufacturer", "processor_identifier"):
        value = profile.get(key)
        if value:
            values.append(value)
    for key in ("names", "manufacturers"):
        raw_items = profile.get(key) or []
        if isinstance(raw_items, (str, bytes)):
            raw_items = [raw_items]
        values.extend(raw_items)
    return " ".join(str(item or "") for item in values).casefold()


def classify_cpu_vendor(profile=None):
    if isinstance(profile, str):
        profile = {"name": profile}
    profile = dict(profile or {})
    text = _cpu_profile_text(profile)
    arch_text = str(profile.get("architecture") or platform.machine() or "").casefold()
    text_without_amd64 = text.replace("amd64", " ").replace("x86_64", " ")
    if any(token in text for token in ("nvidia grace", "grace cpu", "nvidia-carmel", "tegra")):
        return "nvidia"
    if any(token in text_without_amd64 for token in ("authenticamd", "advanced micro devices", "amd ", "ryzen", "threadripper", "epyc", "athlon")):
        return "amd"
    if any(token in text for token in ("genuineintel", "intel", "core(tm)", "xeon", "celeron", "pentium", " atom")):
        return "intel"
    if any(token in text for token in ("qualcomm", "snapdragon", "microsoft sq", "ampere altra", "cortex", "apple m")):
        return "arm"
    if any(token in arch_text for token in ("arm64", "aarch64")):
        return "arm"
    return "unknown"


def classify_cpu_tier(profile=None):
    if isinstance(profile, str):
        profile = {"name": profile}
    profile = dict(profile or {})
    logical_cores = _safe_positive_int(profile.get("logical_cores"), os.cpu_count() or 4)
    text = _cpu_profile_text(profile)
    low_tokens = (
        "atom",
        "celeron",
        "pentium",
        "intel n100",
        "intel n200",
        "intel n305",
        "athlon silver",
        "athlon gold",
        "ryzen 3",
        "core i3",
    )
    strong_high_tokens = ("threadripper", "epyc", "nvidia grace", "grace cpu")
    high_tokens = ("ryzen 9", "ryzen 7", "core i9", "core ultra 9", "core ultra 7", "xeon")
    if logical_cores <= 4:
        return "low"
    if any(token in text for token in low_tokens) and logical_cores <= 8:
        return "low"
    if logical_cores >= 16:
        return "high"
    if any(token in text for token in strong_high_tokens) and logical_cores >= 8:
        return "high"
    if any(token in text for token in high_tokens) and logical_cores >= 12:
        return "high"
    return "mid"


def probe_cpu_hardware_profile(force=False):
    global _CPU_HARDWARE_PROFILE_CACHE
    if _CPU_HARDWARE_PROFILE_CACHE is not None and not force:
        return dict(_CPU_HARDWARE_PROFILE_CACHE)
    records = _probe_windows_cpu_records()
    source = "windows-cim" if records else ""
    if not records:
        records = _probe_proc_cpu_records()
        source = "proc-cpuinfo" if records else ""
    names = _dedupe_texts(record.get("name") for record in records)
    manufacturers = _dedupe_texts(record.get("manufacturer") for record in records)
    logical_values = [record.get("logical_cores") for record in records if record.get("logical_cores")]
    physical_values = [record.get("physical_cores") for record in records if record.get("physical_cores")]
    env_identifier = str(os.environ.get("PROCESSOR_IDENTIFIER") or "").strip()
    fallback_name = str(platform.processor() or env_identifier or "").strip()
    if not names and fallback_name:
        names = [fallback_name]
    logical_cores = sum(int(value) for value in logical_values) if logical_values else os.cpu_count() or 4
    physical_cores = sum(int(value) for value in physical_values) if physical_values else None
    profile = {
        "name": names[0] if names else "",
        "names": names,
        "manufacturer": manufacturers[0] if manufacturers else "",
        "manufacturers": manufacturers,
        "processor_identifier": env_identifier,
        "architecture": str(platform.machine() or os.environ.get("PROCESSOR_ARCHITECTURE") or "").strip(),
        "logical_cores": max(1, int(logical_cores or 4)),
        "physical_cores": physical_cores,
        "source": source or "platform",
    }
    vendor = classify_cpu_vendor(profile)
    profile["vendor"] = vendor
    profile["primary_vendor"] = vendor
    profile["tier"] = classify_cpu_tier(profile)
    _CPU_HARDWARE_PROFILE_CACHE = dict(profile)
    return profile


def _normalize_cpu_hardware_profile(profile=None):
    profile = dict(profile or probe_cpu_hardware_profile() or {})
    runtime_cpu_count = _safe_positive_int(os.cpu_count(), None)
    cpu_count = runtime_cpu_count or _safe_positive_int(profile.get("logical_cores"), 4)
    profile["logical_cores"] = max(1, int(cpu_count or 4))
    if not profile.get("name"):
        names = profile.get("names") or []
        if isinstance(names, (str, bytes)):
            names = [names]
        profile["name"] = str(names[0] if names else platform.processor() or "").strip()
    vendor = str(profile.get("vendor") or profile.get("primary_vendor") or "").strip().casefold()
    if vendor not in {"intel", "amd", "arm", "nvidia", "unknown"}:
        vendor = classify_cpu_vendor(profile)
    profile["vendor"] = vendor or "unknown"
    profile["primary_vendor"] = profile["vendor"]
    tier = str(profile.get("tier") or "").strip().casefold()
    if tier not in {"low", "mid", "high"}:
        tier = classify_cpu_tier(profile)
    profile["tier"] = tier
    return profile


def _cpu_windows_reserve_cores(cpu_count, cpu_tier="mid", pressure=0, performance_mode=None):
    cpu_count = max(1, int(cpu_count or 1))
    if cpu_count <= 2:
        reserve = 0
    elif cpu_count < 8:
        reserve = 1
    elif cpu_count < 16:
        reserve = 2
    elif cpu_count < 24:
        reserve = 3
    else:
        reserve = 4
    performance_mode = str(performance_mode or get_video_performance_mode()).strip().casefold()
    if pressure == 0 and _is_aggressive_performance_mode(performance_mode) and cpu_count >= 4:
        target = get_video_target_utilization(performance_mode)
        target_reserve = max(1, int(cpu_count * max(100 - target, 0) / 100.0))
        reserve = min(reserve, target_reserve)
    if cpu_tier == "low":
        reserve = max(reserve, 1)
    if pressure >= 2:
        reserve += 1
    if pressure >= 3:
        reserve += 1
    return min(max(0, reserve), max(cpu_count - 1, 0))


def _cpu_route_label(cpu_vendor, cpu_tier):
    if cpu_vendor in {"intel", "amd"}:
        return f"{cpu_vendor}-{cpu_tier}-throughput"
    if cpu_vendor == "nvidia":
        return f"nvidia-grace-{cpu_tier}-balanced"
    if cpu_vendor == "arm":
        return f"arm-{cpu_tier}-balanced"
    return f"generic-{cpu_tier}-balanced"


def _cpu_only_transcode_lane_goal(cpu_vendor, cpu_tier, cpu_count, cpu_budget, pressure, performance_mode):
    if cpu_tier == "high":
        lanes = 4 if cpu_count >= 24 else 3
    elif cpu_tier == "mid":
        lanes = 2 if cpu_count >= 8 else 1
    else:
        lanes = 1
    if cpu_vendor in {"intel", "amd"} and cpu_tier == "high" and cpu_count >= 32:
        lanes = 5
    if cpu_vendor in {"arm", "nvidia"}:
        if cpu_count >= 32 and cpu_tier == "high":
            lanes = min(lanes, 4)
        elif cpu_tier == "high":
            lanes = min(lanes, 2)
        else:
            lanes = min(lanes, 1)
    if cpu_vendor == "unknown" and cpu_tier != "high":
        lanes = min(lanes, 1)
    if _is_aggressive_performance_mode(performance_mode) and cpu_tier == "high" and pressure == 0:
        lanes += 1
    if pressure >= 3:
        lanes = 1
    elif pressure >= 2:
        lanes = max(1, lanes - 2)
    elif pressure >= 1:
        lanes = max(1, lanes - 1)
    return max(1, min(int(lanes or 1), max(1, int(cpu_budget or 1))))


def _cpu_ffmpeg_thread_cap(cpu_vendor, cpu_tier, hardware_encoder=False):
    if cpu_tier == "low":
        return 2
    if cpu_tier == "high":
        return 5 if hardware_encoder else 6
    if cpu_vendor in {"arm", "nvidia"}:
        return 3
    return 4


def get_ffmpeg_worker_threads(limit=8):
    value = _env_positive_int("SHUYING_FFMPEG_THREADS")
    if value is not None:
        return value
    cpu_profile = _normalize_cpu_hardware_profile()
    cpu_count = int(cpu_profile.get("logical_cores") or os.cpu_count() or 4)
    if cpu_count <= 2:
        return max(1, cpu_count)
    pressure = _resource_pressure_penalty(get_system_memory_info())
    reserve = _cpu_windows_reserve_cores(cpu_count, cpu_tier=cpu_profile.get("tier") or "mid", pressure=pressure)
    if cpu_count >= 24:
        base = 6
    elif cpu_count >= 16:
        base = 5
    elif cpu_count >= 8:
        base = 4
    elif cpu_count >= 4:
        base = 3
    else:
        base = max(1, cpu_count - reserve)
    base = min(base, _cpu_ffmpeg_thread_cap(cpu_profile.get("vendor") or "unknown", cpu_profile.get("tier") or "mid"))
    if pressure:
        base = max(1, base - pressure)
    return max(1, min(cpu_count - reserve, limit, base))


def get_whisper_worker_threads(limit=8):
    value = _env_positive_int("SHUYING_WHISPER_THREADS")
    if value is not None:
        return value
    cpu_profile = _normalize_cpu_hardware_profile()
    cpu_count = int(cpu_profile.get("logical_cores") or os.cpu_count() or 4)
    if cpu_count <= 2:
        return max(1, cpu_count)
    if cpu_count >= 16:
        base = 8
    elif cpu_count >= 12:
        base = 6
    elif cpu_count >= 8:
        base = 5
    elif cpu_count >= 4:
        base = 3
    else:
        base = max(1, cpu_count - 1)
    pressure = _resource_pressure_penalty(get_system_memory_info())
    if pressure:
        base = max(2 if cpu_count >= 6 else 1, base - pressure)
    return max(1, min(base, int(limit or 8)))


def get_system_memory_info():
    info = {"total_gb": None, "available_gb": None, "load_percent": None}
    try:
        if os.name == "nt":
            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = MEMORYSTATUSEX()
            status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                info["total_gb"] = status.ullTotalPhys / (1024 ** 3)
                info["available_gb"] = status.ullAvailPhys / (1024 ** 3)
                info["load_percent"] = int(status.dwMemoryLoad)
                return info
        if hasattr(os, "sysconf"):
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            info["total_gb"] = (pages * page_size) / (1024 ** 3)
            meminfo_path = Path("/proc/meminfo")
            if meminfo_path.exists():
                for line in meminfo_path.read_text(encoding="utf-8", errors="ignore").splitlines():
                    if line.startswith("MemAvailable:"):
                        parts = line.split()
                        if len(parts) >= 2:
                            info["available_gb"] = int(parts[1]) / (1024 ** 2)
                        break
    except Exception:
        return {"total_gb": None, "available_gb": None, "load_percent": None}
    return info


def get_system_memory_gb():
    return get_system_memory_info().get("total_gb")


def _probe_gpu_hardware_profile():
    try:
        from shuying_app.workers import asr_runtime

        return dict(asr_runtime.probe_gpu_hardware_profile() or {})
    except Exception:
        return {}


def _resource_pressure_penalty(memory_info):
    available_memory_gb = memory_info.get("available_gb")
    memory_load_percent = memory_info.get("load_percent")
    penalty = 0
    if available_memory_gb is not None:
        if available_memory_gb < 2.5:
            penalty = max(penalty, 3)
        elif available_memory_gb < 4:
            penalty = max(penalty, 2)
        elif available_memory_gb < 7:
            penalty = max(penalty, 1)
    if memory_load_percent is not None:
        if memory_load_percent >= 92:
            penalty = max(penalty, 3)
        elif memory_load_percent >= 84:
            penalty = max(penalty, 2)
        elif memory_load_percent >= 76:
            penalty = max(penalty, 1)
    return penalty


def _gpu_profile_text(profile):
    profile = dict(profile or {})
    names = profile.get("names") or []
    if isinstance(names, (str, bytes)):
        names = [names]
    return " ".join(str(item or "") for item in names).casefold()


def classify_video_gpu_tier(profile=None):
    profile = dict(profile or _probe_gpu_hardware_profile() or {})
    name_text = _gpu_profile_text(profile)
    if not name_text and not any(profile.get(vendor) for vendor in ("nvidia", "amd", "intel")):
        return "cpu"
    low_tokens = (
        "gt 1030",
        "gtx 750",
        "gtx 950",
        "gtx 960m",
        "gtx 1050",
        "mx130",
        "mx150",
        "mx250",
        "uhd graphics",
        "hd graphics",
        "vega 3",
        "vega 8",
    )
    high_tokens = (
        "rtx 30",
        "rtx 40",
        "rtx 50",
        "rtx 2080",
        "rtx 2070",
        "rtx 2060",
        "gtx 1080",
        "rx 67",
        "rx 68",
        "rx 69",
        "rx 77",
        "rx 78",
        "rx 79",
        "arc a7",
    )
    if any(token in name_text for token in low_tokens):
        return "low"
    if any(token in name_text for token in high_tokens):
        return "high"
    if (profile.get("intel") or profile.get("qualcomm")) and not profile.get("nvidia") and not profile.get("amd"):
        return "low"
    return "mid"


def classify_video_gpu_vendor(profile=None):
    profile = dict(profile or _probe_gpu_hardware_profile() or {})
    for vendor in ("nvidia", "amd", "intel", "qualcomm"):
        if profile.get(vendor):
            return vendor
    primary = str(profile.get("primary_vendor") or "").strip().casefold()
    if primary in {"nvidia", "amd", "intel", "qualcomm"}:
        return primary
    return "cpu" if classify_video_gpu_tier(profile) == "cpu" else "unknown"


def is_ultra_video_gpu_profile(profile=None):
    profile = dict(profile or _probe_gpu_hardware_profile() or {})
    try:
        memory_total_mb = int(float(profile.get("memory_total_mb") or profile.get("memory_total") or 0))
    except (TypeError, ValueError):
        memory_total_mb = 0
    if memory_total_mb >= 16384:
        return True
    name_text = _gpu_profile_text(profile)
    return any(
        token in name_text
        for token in (
            "rtx 5090",
            "rtx 5080",
            "rtx 4090",
            "rtx 4080",
            "rtx a6000",
            "rtx 6000 ada",
            "rx 7900 xtx",
            "rx 7900 xt",
        )
    )


def get_windows_ffmpeg_hwaccel_order(profile=None):
    profile = dict(profile or _probe_gpu_hardware_profile() or {})
    if profile.get("nvidia"):
        return ("cuda", "d3d11va", "dxva2", "d3d12va", "qsv")
    if profile.get("amd") and not profile.get("intel"):
        return ("d3d11va", "dxva2", "d3d12va", "vulkan", "opencl")
    if profile.get("intel"):
        return ("d3d11va", "qsv", "dxva2", "d3d12va", "vulkan")
    if profile.get("qualcomm"):
        return ("d3d12va", "d3d11va", "vulkan", "opencl")
    return ("d3d11va", "dxva2", "cuda", "qsv", "d3d12va")


def _memory_pressure_label(pressure):
    if pressure >= 3:
        return "critical"
    if pressure == 2:
        return "high"
    if pressure == 1:
        return "moderate"
    return "normal"


def _inference_provider_order_for_profile(profile=None):
    profile = dict(profile or {})
    if profile.get("nvidia"):
        return ("CUDAExecutionProvider", "DmlExecutionProvider", "CPUExecutionProvider")
    if profile.get("amd") or profile.get("intel") or profile.get("qualcomm"):
        return ("DmlExecutionProvider", "CPUExecutionProvider")
    return ("CPUExecutionProvider",)


def _asr_backend_order_for_profile(profile=None):
    profile = dict(profile or {})
    if profile.get("nvidia"):
        return ("funasr-auto", "faster-whisper-cuda-auto", "whisper.cpp-cpu")
    if profile.get("amd"):
        return ("funasr-auto", "whisper.cpp-vulkan-or-hip", "faster-whisper-cpu-int8", "whisper.cpp-cpu")
    if profile.get("intel"):
        return ("funasr-auto", "whisper.cpp-openvino-or-vulkan", "faster-whisper-cpu-int8", "whisper.cpp-cpu")
    if profile.get("qualcomm"):
        return ("whisper.cpp-vulkan-or-opencl", "directml-onnx", "whisper.cpp-arm64-cpu")
    return ("funasr-auto", "whisper.cpp-cpu", "faster-whisper-cpu-int8")


def get_video_recognition_execution_policy(profile=None, cpu_profile=None, memory_info=None):
    """Choose bounded parallelism for complete local evidence preparation."""
    gpu_profile = dict(profile or _probe_gpu_hardware_profile() or {})
    cpu_profile = _normalize_cpu_hardware_profile(cpu_profile)
    cpu_count = int(cpu_profile.get("logical_cores") or os.cpu_count() or 4)
    cpu_tier = str(cpu_profile.get("tier") or "mid")
    memory_info = dict(memory_info or get_system_memory_info() or {})
    pressure = _resource_pressure_penalty(memory_info)
    performance_mode = get_video_performance_mode()
    target_utilization = get_video_target_utilization(performance_mode)
    reserve = _cpu_windows_reserve_cores(
        cpu_count,
        cpu_tier=cpu_tier,
        pressure=pressure,
        performance_mode=performance_mode,
    )
    cpu_budget = max(1, cpu_count - reserve)
    gpu_vendor = classify_video_gpu_vendor(gpu_profile)
    local_mode = os.environ.get("SHUYING_LOCAL_EVIDENCE_PIPELINE", "").strip().casefold()

    if local_mode in {"safe", "smooth", "stagger"} or performance_mode == "safe":
        parallel_evidence = False
    elif pressure >= 2:
        parallel_evidence = False
    elif local_mode in {"parallel", "fast", "1"}:
        parallel_evidence = True
    else:
        parallel_evidence = bool(
            (gpu_vendor in {"nvidia", "amd", "intel", "qualcomm"} and cpu_count >= 6)
            or cpu_count >= 8
        )

    if parallel_evidence:
        if gpu_vendor in {"nvidia", "amd", "intel", "qualcomm"}:
            ocr_threads = max(2, min(cpu_budget, max(4, int(round(cpu_budget * 0.75)))))
            asr_threads = max(2, min(8, cpu_budget, max(4, int(round(cpu_budget * 0.55)))))
        else:
            ocr_threads = max(2, min(cpu_budget, int(round(cpu_budget * 0.55))))
            asr_threads = max(2, min(8, cpu_budget, int(round(cpu_budget * 0.40))))
        pipeline_workers = 4
        prefetch_workers = max(1, min(4, cpu_budget // 3 or 1))
    else:
        ocr_threads = max(1, min(cpu_budget, 32))
        asr_threads = max(1, min(8, cpu_budget))
        pipeline_workers = 1
        prefetch_workers = 1

    return {
        "performance_mode": performance_mode,
        "target_utilization_percent": target_utilization,
        "parallel_evidence": parallel_evidence,
        "pipeline_workers": pipeline_workers,
        "prefetch_workers": prefetch_workers,
        "ocr_threads": ocr_threads,
        "asr_threads": asr_threads,
        "cpu_count": cpu_count,
        "cpu_worker_budget": cpu_budget,
        "cpu_reserve_cores": reserve,
        "gpu_vendor": gpu_vendor,
        "gpu_tier": classify_video_gpu_tier(gpu_profile),
        "gpu_ultra": is_ultra_video_gpu_profile(gpu_profile),
        "memory_pressure": pressure,
        "memory_pressure_label": _memory_pressure_label(pressure),
        "max_memory_load_percent": 88,
        "max_gpu_memory_percent": 92,
        "evidence_policy": "complete-no-silent-reduction",
        "backpressure": "bounded-stage-futures",
    }


def _story_bucket_encoder_vendor(encoder, profile=None):
    text = str(encoder or "").strip().casefold()
    if "nvenc" in text:
        return "nvidia"
    if "amf" in text:
        return "amd"
    if "qsv" in text:
        return "intel"
    profile = dict(profile or {})
    for vendor in ("nvidia", "amd", "intel"):
        if profile.get(vendor):
            return vendor
    return "cpu"


def get_video_copywriting_story_bucket_video_pipeline_plan(total_items=1, encoder="", limit=6, profile=None, cpu_profile=None):
    try:
        total_items = max(int(total_items or 1), 1)
    except (TypeError, ValueError):
        total_items = 1
    try:
        limit = max(int(limit or 6), 1)
    except (TypeError, ValueError):
        limit = 6

    raw_workers = _env_positive_int("SHUYING_STORY_BUCKET_VIDEO_WORKERS", 16)
    raw_transcode_workers = _env_positive_int("SHUYING_STORY_BUCKET_VIDEO_TRANSCODE_WORKERS", 8)
    raw_threads = _env_positive_int("SHUYING_STORY_BUCKET_VIDEO_FFMPEG_THREADS", 8)
    mode = os.environ.get("SHUYING_LOCAL_EVIDENCE_PIPELINE", "").strip().casefold()
    performance_mode = get_video_performance_mode()

    profile = dict(profile or _probe_gpu_hardware_profile() or {})
    tier = classify_video_gpu_tier(profile)
    gpu_ultra = is_ultra_video_gpu_profile(profile)
    vendor = _story_bucket_encoder_vendor(encoder, profile)
    cpu_profile = _normalize_cpu_hardware_profile(cpu_profile)
    cpu_count = int(cpu_profile.get("logical_cores") or os.cpu_count() or 4)
    cpu_vendor = str(cpu_profile.get("vendor") or "unknown")
    cpu_tier = str(cpu_profile.get("tier") or "mid")
    memory_info = get_system_memory_info()
    pressure = _resource_pressure_penalty(memory_info)
    reserve = _cpu_windows_reserve_cores(cpu_count, cpu_tier=cpu_tier, pressure=pressure)
    cpu_budget = max(1, cpu_count - reserve)

    if mode in {"safe", "smooth", "stagger"} or performance_mode == "safe":
        transcode_workers = 1
        ffmpeg_threads = 1
        workers = 1 if mode == "safe" or performance_mode == "safe" else min(2, total_items, limit)
    elif vendor in {"nvidia", "amd", "intel"}:
        base_by_tier = {"low": 1, "mid": 2, "high": 3}
        transcode_workers = base_by_tier.get(tier, 2)
        if vendor == "intel":
            transcode_workers = min(transcode_workers, 2)
        if vendor == "amd" and tier != "high":
            transcode_workers = min(transcode_workers, 2)
        if cpu_tier == "low" and cpu_count <= 4:
            transcode_workers = min(transcode_workers, 1)
        if _is_aggressive_performance_mode(performance_mode) and tier == "high" and pressure == 0:
            transcode_workers += 1
        if cpu_tier == "high" and tier == "high" and cpu_budget >= 20 and pressure == 0:
            transcode_workers += 1
        if gpu_ultra and pressure == 0:
            transcode_workers += 1
        if pressure >= 3:
            transcode_workers = 1
        elif pressure >= 2:
            transcode_workers -= 1
        transcode_workers = max(1, min(transcode_workers, 6, total_items, limit))

        ffmpeg_threads = max(
            1,
            min(
                _cpu_ffmpeg_thread_cap(cpu_vendor, cpu_tier, hardware_encoder=True),
                cpu_budget // max(transcode_workers, 1),
            ),
        )
        if cpu_count >= 8 and pressure == 0:
            ffmpeg_threads = max(ffmpeg_threads, 3 if transcode_workers <= 2 else 2)
        if cpu_tier == "low":
            ffmpeg_threads = min(ffmpeg_threads, 2)
        if pressure >= 2:
            ffmpeg_threads = min(ffmpeg_threads, 2)
        workers = max(transcode_workers + 1, min(total_items, limit))
        if pressure >= 3:
            workers = min(workers, max(transcode_workers + 1, 2))
        elif pressure >= 2:
            workers = min(workers, max(transcode_workers + 2, 3))
    else:
        lane_goal = _cpu_only_transcode_lane_goal(
            cpu_vendor,
            cpu_tier,
            cpu_count,
            cpu_budget,
            pressure,
            performance_mode,
        )
        transcode_workers = max(1, min(total_items, limit, lane_goal))
        ffmpeg_threads = max(
            1,
            min(
                get_ffmpeg_worker_threads(limit=_cpu_ffmpeg_thread_cap(cpu_vendor, cpu_tier, hardware_encoder=False)),
                _cpu_ffmpeg_thread_cap(cpu_vendor, cpu_tier, hardware_encoder=False),
                cpu_budget // max(transcode_workers, 1),
            ),
        )
        if pressure >= 2:
            transcode_workers = 1
            ffmpeg_threads = min(ffmpeg_threads, 2)
        workers = max(1, min(total_items, transcode_workers + 1, limit))

    if raw_threads is not None:
        ffmpeg_threads = raw_threads
    if raw_transcode_workers is not None:
        transcode_workers = raw_transcode_workers
    transcode_workers = max(1, min(int(transcode_workers or 1), total_items, 8))
    if raw_workers is not None:
        workers = raw_workers
    workers = max(1, min(int(workers or 1), total_items, limit, 16))
    workers = max(workers, min(total_items, transcode_workers))
    ffmpeg_threads = max(1, min(int(ffmpeg_threads or 1), 8))

    return {
        "workers": workers,
        "transcode_workers": transcode_workers,
        "ffmpeg_threads": ffmpeg_threads,
        "gpu_tier": tier,
        "gpu_vendor": vendor,
        "gpu_ultra": gpu_ultra,
        "cpu_count": cpu_count,
        "cpu_logical_cores": cpu_count,
        "cpu_physical_cores": cpu_profile.get("physical_cores"),
        "cpu_vendor": cpu_vendor,
        "cpu_tier": cpu_tier,
        "cpu_name": cpu_profile.get("name") or "",
        "cpu_worker_budget": cpu_budget,
        "cpu_reserve_cores": reserve,
        "cpu_route": _cpu_route_label(cpu_vendor, cpu_tier),
        "memory_pressure": pressure,
        "performance_mode": performance_mode,
        "target_utilization_percent": get_video_target_utilization(performance_mode),
        "evidence_policy": "complete-no-silent-reduction",
    }


def get_video_recognition_hardware_plan(
    total_clips=1,
    total_frames=0,
    total_batches=1,
    limit=6,
    encoder="",
    profile=None,
    cpu_profile=None,
    ffmpeg_hwaccels=None,
):
    """Plan the whole local video-recognition pipeline without reducing evidence."""
    try:
        total_clips = max(int(total_clips or 1), 1)
    except (TypeError, ValueError):
        total_clips = 1
    try:
        total_frames = max(int(total_frames or 0), 0)
    except (TypeError, ValueError):
        total_frames = 0
    try:
        total_batches = max(int(total_batches or 1), 1)
    except (TypeError, ValueError):
        total_batches = 1
    try:
        limit = max(int(limit or 6), 1)
    except (TypeError, ValueError):
        limit = 6

    gpu_profile = dict(profile or _probe_gpu_hardware_profile() or {})
    cpu_profile = _normalize_cpu_hardware_profile(cpu_profile)
    cpu_count = int(cpu_profile.get("logical_cores") or os.cpu_count() or 4)
    cpu_vendor = str(cpu_profile.get("vendor") or "unknown")
    cpu_tier = str(cpu_profile.get("tier") or "mid")
    memory_info = get_system_memory_info()
    pressure = _resource_pressure_penalty(memory_info)
    reserve = _cpu_windows_reserve_cores(cpu_count, cpu_tier=cpu_tier, pressure=pressure)
    cpu_budget = max(1, cpu_count - reserve)
    performance_mode = get_video_performance_mode()
    local_mode = os.environ.get("SHUYING_LOCAL_EVIDENCE_PIPELINE", "").strip().casefold()

    gpu_vendor = classify_video_gpu_vendor(gpu_profile)
    gpu_tier = classify_video_gpu_tier(gpu_profile)
    execution_policy = get_video_recognition_execution_policy(
        profile=gpu_profile,
        cpu_profile=cpu_profile,
        memory_info=memory_info,
    )
    default_encoder = {
        "nvidia": "h264_nvenc",
        "amd": "h264_amf",
        "intel": "h264_qsv",
    }.get(gpu_vendor, "libx264")
    story_plan = get_video_copywriting_story_bucket_video_pipeline_plan(
        total_clips,
        encoder=encoder or default_encoder,
        limit=limit,
        profile=gpu_profile,
        cpu_profile=cpu_profile,
    )
    frame_workers = get_video_frame_extract_workers(limit=limit)
    frame_batch_size = get_video_frame_batch_extract_size(default=16)
    clip_prepare_workers = get_video_clip_prepare_workers(total_clips, limit=limit)
    upload_workers = get_video_copywriting_bucket_upload_workers(total_clips, limit=12)
    asr_threads = min(
        get_whisper_worker_threads(limit=8),
        int(execution_policy.get("asr_threads") or 8),
    )
    ffmpeg_threads = int(story_plan.get("ffmpeg_threads") or get_ffmpeg_worker_threads(limit=8) or 1)

    available_hwaccels = []
    if ffmpeg_hwaccels is not None:
        if isinstance(ffmpeg_hwaccels, (str, bytes)):
            available_hwaccels = [str(ffmpeg_hwaccels)]
        else:
            available_hwaccels = [str(item) for item in ffmpeg_hwaccels or []]
    if gpu_vendor == "cpu":
        preferred_decode = []
    else:
        preferred_decode = list(get_windows_ffmpeg_hwaccel_order(gpu_profile)) if os.name == "nt" else ["cuda", "vaapi", "qsv", "vulkan"]
    if available_hwaccels:
        available_lookup = {item.strip().casefold() for item in available_hwaccels if str(item).strip()}
        preferred_decode = [item for item in preferred_decode if item in available_lookup]
    preferred_decode.append("auto")
    decode_hwaccels = []
    seen_decode = set()
    for item in preferred_decode:
        key = str(item or "").strip().casefold()
        if not key or key in seen_decode:
            continue
        seen_decode.add(key)
        decode_hwaccels.append(key)

    provider_cap = 4
    if total_batches >= 12 and cpu_count >= 16 and pressure == 0:
        provider_cap = 6
    elif total_batches >= 8 and cpu_count >= 10 and pressure <= 1:
        provider_cap = 5
    if pressure >= 3:
        provider_cap = 2
    elif pressure >= 2:
        provider_cap = min(provider_cap, 3)

    local_ai_workers = 1
    if gpu_vendor == "nvidia" and gpu_tier in {"mid", "high"} and pressure <= 1:
        local_ai_workers = 2 if gpu_tier == "mid" else 3
    elif gpu_vendor in {"amd", "intel"} and pressure == 0:
        local_ai_workers = 2
    if cpu_tier == "high" and cpu_budget >= 20 and pressure == 0:
        local_ai_workers = max(local_ai_workers, 3)
    if _is_aggressive_performance_mode(performance_mode) and pressure == 0 and cpu_tier == "high":
        local_ai_workers += 1
    if pressure >= 3:
        local_ai_workers = 1
    elif pressure >= 2:
        local_ai_workers = min(local_ai_workers, 2)
    local_ai_workers = _clamp_int(local_ai_workers, 1, min(6, total_batches, max(cpu_budget, 1)), default=1)

    safe_pipeline = local_mode in {"safe", "smooth", "stagger"} or performance_mode == "safe"
    if safe_pipeline:
        provider_cap = min(provider_cap, 2)
        local_ai_workers = 1
        upload_workers = min(upload_workers, 4)
        clip_prepare_workers = min(clip_prepare_workers, 2)
        frame_workers = min(frame_workers, 1 if local_mode == "safe" or performance_mode == "safe" else 2)

    process_priority = "below-normal" if os.name == "nt" else "normal"
    if safe_pipeline or pressure >= 3:
        process_priority = "below-normal"

    return {
        "version": "video-recognition-hardware-plan-v3",
        "evidence_policy": "complete-no-silent-reduction",
        "gpu_vendor": gpu_vendor,
        "gpu_tier": gpu_tier,
        "gpu_ultra": bool(execution_policy.get("gpu_ultra")),
        "gpu_names": list(gpu_profile.get("names") or ([gpu_profile.get("name")] if gpu_profile.get("name") else [])),
        "cpu_vendor": cpu_vendor,
        "cpu_tier": cpu_tier,
        "cpu_name": cpu_profile.get("name") or "",
        "cpu_logical_cores": cpu_count,
        "cpu_physical_cores": cpu_profile.get("physical_cores"),
        "cpu_worker_budget": cpu_budget,
        "cpu_reserve_cores": reserve,
        "cpu_route": _cpu_route_label(cpu_vendor, cpu_tier),
        "memory_info": memory_info,
        "memory_pressure": pressure,
        "memory_pressure_label": _memory_pressure_label(pressure),
        "performance_mode": performance_mode,
        "target_utilization_percent": execution_policy.get("target_utilization_percent"),
        "local_evidence_mode": local_mode or "auto",
        "parallel_evidence": bool(execution_policy.get("parallel_evidence")),
        "evidence_pipeline_workers": int(execution_policy.get("pipeline_workers") or 1),
        "evidence_prefetch_workers": int(execution_policy.get("prefetch_workers") or 1),
        "ocr_threads": int(execution_policy.get("ocr_threads") or 1),
        "ffmpeg_decode_hwaccels": decode_hwaccels,
        "ffmpeg_threads": ffmpeg_threads,
        "frame_extract_workers": max(1, int(frame_workers or 1)),
        "frame_batch_size": max(1, int(frame_batch_size or 1)),
        "clip_prepare_workers": max(1, int(clip_prepare_workers or 1)),
        "bucket_upload_workers": max(1, int(upload_workers or 1)),
        "story_bucket_workers": max(1, int(story_plan.get("workers") or 1)),
        "story_bucket_transcode_workers": max(1, int(story_plan.get("transcode_workers") or 1)),
        "story_bucket_encoder": encoder or default_encoder,
        "asr_threads": max(1, int(asr_threads or 1)),
        "asr_backend_order": list(_asr_backend_order_for_profile(gpu_profile)),
        "onnx_provider_order": list(_inference_provider_order_for_profile(gpu_profile)),
        "local_ai_workers": local_ai_workers,
        "provider_worker_cap": _clamp_int(provider_cap, 1, min(8, total_batches), default=4),
        "background_process_priority": process_priority,
        "windows_guardrails": {
            "reserve_cores": reserve,
            "background_priority": process_priority == "below-normal",
            "memory_pressure_backoff": pressure > 0,
            "hardware_fallback": True,
            "max_memory_load_percent": execution_policy.get("max_memory_load_percent"),
            "max_gpu_memory_percent": execution_policy.get("max_gpu_memory_percent"),
            "bounded_backpressure": True,
        },
    }


def get_video_frame_extract_workers(limit=6):
    value = _env_positive_int("SHUYING_FRAME_EXTRACT_WORKERS", 12)
    if value is not None:
        return value
    cpu_profile = _normalize_cpu_hardware_profile()
    cpu_count = int(cpu_profile.get("logical_cores") or os.cpu_count() or 4)
    cpu_vendor = str(cpu_profile.get("vendor") or "unknown")
    cpu_tier = str(cpu_profile.get("tier") or "mid")
    memory_info = get_system_memory_info()
    memory_gb = memory_info.get("total_gb")

    cpu_workers = 1
    if cpu_count >= 24 and cpu_tier == "high":
        cpu_workers = 6
    elif cpu_count >= 16:
        cpu_workers = 5
    elif cpu_count >= 12:
        cpu_workers = 4
    elif cpu_count >= 8:
        cpu_workers = 3
    elif cpu_count >= 6:
        cpu_workers = 3
    elif cpu_count >= 4:
        cpu_workers = 2
    if cpu_vendor in {"arm", "nvidia"} and cpu_count < 16:
        cpu_workers = min(cpu_workers, 2)
    if cpu_tier == "low":
        cpu_workers = min(cpu_workers, 2)

    memory_workers = 4
    if memory_gb is not None:
        if memory_gb >= 24:
            memory_workers = 6
        elif memory_gb >= 16:
            memory_workers = 5
        elif memory_gb >= 10:
            memory_workers = 4
        elif memory_gb >= 6:
            memory_workers = 3
        else:
            memory_workers = 2

    try:
        ffmpeg_threads = max(1, int(get_ffmpeg_worker_threads(limit=4) or 1))
    except (TypeError, ValueError):
        ffmpeg_threads = 2
    reserve = _cpu_windows_reserve_cores(cpu_count, cpu_tier=cpu_tier, pressure=_resource_pressure_penalty(memory_info))
    cpu_budget_workers = max(1, (max(cpu_count - reserve, 1) + ffmpeg_threads - 1) // ffmpeg_threads)
    base_workers = max(1, min(cpu_workers, memory_workers, limit, cpu_budget_workers))
    floor_workers = 1 if base_workers <= 2 else 2
    return max(floor_workers, base_workers - _resource_pressure_penalty(memory_info))


def get_video_frame_batch_extract_size(default=16):
    value = _env_positive_int("SHUYING_BATCH_FRAME_EXTRACT_SIZE", 32)
    if value is not None:
        return max(4, value)
    return max(4, min(int(default or 16), 32))


def get_video_copywriting_ai_fallback_workers(total_items=1, limit=4):
    try:
        total_items = max(int(total_items or 1), 1)
    except (TypeError, ValueError):
        total_items = 1
    try:
        limit = max(int(limit or 4), 1)
    except (TypeError, ValueError):
        limit = 4
    value = _env_positive_int("SHUYING_AI_FALLBACK_WORKERS", limit)
    if value is not None:
        return max(1, min(value, limit, total_items))
    if total_items >= 3:
        return min(3, total_items, limit)
    return 1


def get_video_copywriting_bucket_upload_workers(total_items=1, limit=12):
    try:
        total_items = max(int(total_items or 1), 1)
    except (TypeError, ValueError):
        total_items = 1
    try:
        limit = max(int(limit or 12), 1)
    except (TypeError, ValueError):
        limit = 12
    value = _env_positive_int("SHUYING_BUCKET_UPLOAD_WORKERS", 24)
    if value is not None:
        return max(1, min(value, 24, total_items))
    cpu_profile = _normalize_cpu_hardware_profile()
    cpu_count = int(cpu_profile.get("logical_cores") or os.cpu_count() or 4)
    cpu_tier = str(cpu_profile.get("tier") or "mid")
    cpu_vendor = str(cpu_profile.get("vendor") or "unknown")
    if cpu_count >= 24 and cpu_tier == "high":
        workers = 14
    elif cpu_count >= 16:
        workers = 12
    elif cpu_count >= 10:
        workers = 10
    elif cpu_count >= 6:
        workers = 8
    else:
        workers = 5
    if cpu_vendor in {"arm", "nvidia"} and cpu_count < 16:
        workers = min(workers, 6)
    if cpu_tier == "low":
        workers = min(workers, 5)
    workers -= {0: 0, 1: 1, 2: 3, 3: 5}.get(_resource_pressure_penalty(get_system_memory_info()), 0)
    return max(2 if total_items >= 4 else 1, min(workers, limit, total_items))


def get_video_clip_prepare_workers(total_clips=1, limit=6):
    try:
        total_clips = max(int(total_clips or 1), 1)
    except (TypeError, ValueError):
        total_clips = 1
    value = _env_positive_int("SHUYING_CLIP_PREPARE_WORKERS", 8)
    if value is not None:
        return max(1, min(value, 8, total_clips))
    cpu_profile = _normalize_cpu_hardware_profile()
    cpu_count = int(cpu_profile.get("logical_cores") or os.cpu_count() or 4)
    cpu_tier = str(cpu_profile.get("tier") or "mid")
    cpu_vendor = str(cpu_profile.get("vendor") or "unknown")
    if cpu_count >= 24 and cpu_tier == "high":
        base = 6
    elif cpu_count >= 16:
        base = 5
    elif cpu_count >= 12:
        base = 4
    elif cpu_count >= 8:
        base = 3
    elif cpu_count >= 6:
        base = 3
    else:
        base = 1
    if cpu_vendor in {"arm", "nvidia"} and cpu_count < 16:
        base = min(base, 2)
    if cpu_tier == "low":
        base = min(base, 2)
    memory_info = get_system_memory_info()
    available_memory_gb = memory_info.get("available_gb")
    memory_load_percent = memory_info.get("load_percent")
    if available_memory_gb is not None and available_memory_gb < 4:
        base = min(base, 1)
    elif available_memory_gb is not None and available_memory_gb < 7:
        base = min(base, 3)
    if memory_load_percent is not None and memory_load_percent >= 84:
        base = min(base, 1)
    elif memory_load_percent is not None and memory_load_percent >= 76:
        base = min(base, 3)
    return max(1, min(base, int(limit or 4), max(cpu_count - 2, 1), total_clips))
