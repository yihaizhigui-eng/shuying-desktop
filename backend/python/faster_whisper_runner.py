# -*- coding: utf-8 -*-
import argparse
import ctypes
import json
import math
import os
import sys
import time
from pathlib import Path


def get_base_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


BASE_DIR = get_base_dir()
_DLL_DIRECTORY_HANDLES = []
WORD_TIMESTAMPS_SCHEMA_VERSION = "faster-whisper-word-timestamps-v1"


def _peak_working_set_bytes():
    if os.name != "nt":
        try:
            import resource

            return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) * 1024
        except Exception:
            return 0
    try:
        class ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        kernel32 = ctypes.WinDLL("kernel32.dll", use_last_error=True)
        psapi = ctypes.WinDLL("psapi.dll", use_last_error=True)
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ProcessMemoryCounters),
            ctypes.c_ulong,
        ]
        psapi.GetProcessMemoryInfo.restype = ctypes.c_int
        process = kernel32.GetCurrentProcess()
        if psapi.GetProcessMemoryInfo(process, ctypes.byref(counters), counters.cb):
            return int(counters.PeakWorkingSetSize)
    except Exception:
        pass
    return 0


def write_progress_file(path, payload):
    if not path:
        return
    progress_path = Path(path)
    progress_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = progress_path.with_name(f"{progress_path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, progress_path)


def unique_existing_paths(candidates):
    unique = []
    seen = set()
    for path in candidates:
        try:
            resolved = Path(path).resolve()
        except OSError:
            resolved = Path(path)
        key = str(resolved).lower()
        if key in seen:
            continue
        seen.add(key)
        if resolved.exists():
            unique.append(resolved)
    return unique


def get_vendor_dirs():
    bundle_dir = Path(getattr(sys, "_MEIPASS", BASE_DIR))
    module_dir = Path(__file__).resolve().parent
    candidates = [
        *[root / "r" / "deps" / "vendor" for root in iter_short_runtime_backend_roots(BASE_DIR, module_dir)],
        *[root / "runtime_local" / "deps" / "vendor" for root in iter_short_runtime_backend_roots(BASE_DIR, module_dir)],
        BASE_DIR / "r" / "deps" / "vendor",
        bundle_dir / "r" / "deps" / "vendor",
        module_dir / "r" / "deps" / "vendor",
        BASE_DIR / "runtime_local" / "deps" / "vendor",
        bundle_dir / "runtime_local" / "deps" / "vendor",
        module_dir / "runtime_local" / "deps" / "vendor",
        BASE_DIR / "vendor",
        bundle_dir / "vendor",
        module_dir / "vendor",
    ]
    return unique_existing_paths(candidates)


def get_onnxruntime_accel_dirs():
    bundle_dir = Path(getattr(sys, "_MEIPASS", BASE_DIR))
    module_dir = Path(__file__).resolve().parent
    candidates = [
        *[root / "r" / "deps" / "vendor_onnxruntime_directml" for root in iter_short_runtime_backend_roots(BASE_DIR, module_dir)],
        *[root / "runtime_local" / "deps" / "vendor_onnxruntime_directml" for root in iter_short_runtime_backend_roots(BASE_DIR, module_dir)],
        BASE_DIR / "r" / "deps" / "vendor_onnxruntime_directml",
        bundle_dir / "r" / "deps" / "vendor_onnxruntime_directml",
        module_dir / "r" / "deps" / "vendor_onnxruntime_directml",
        BASE_DIR / "runtime_local" / "deps" / "vendor_onnxruntime_directml",
        bundle_dir / "runtime_local" / "deps" / "vendor_onnxruntime_directml",
        module_dir / "runtime_local" / "deps" / "vendor_onnxruntime_directml",
        BASE_DIR / "vendor_onnxruntime_directml",
        bundle_dir / "vendor_onnxruntime_directml",
        module_dir / "vendor_onnxruntime_directml",
    ]
    return unique_existing_paths(candidates)


def iter_short_runtime_backend_roots(*anchors):
    configured = os.environ.get("SHUYING_SHORT_RUNTIME_BACKEND", "").strip()
    if configured:
        yield Path(configured)
    seen = set()
    for anchor in anchors:
        try:
            path = Path(anchor).resolve()
        except OSError:
            path = Path(anchor)
        for parent in (path, *path.parents):
            name = parent.name.lower()
            candidates = []
            if name == "protected":
                candidates.append(parent / "SY" / "a" / "resources" / "b")
            elif name == "sy":
                candidates.append(parent / "a" / "resources" / "b")
            for candidate in candidates:
                key = str(candidate).casefold() if os.name == "nt" else str(candidate)
                if key in seen:
                    continue
                seen.add(key)
                yield candidate


VENDOR_DIRS = get_vendor_dirs()
VENDOR_DIR = VENDOR_DIRS[0] if VENDOR_DIRS else BASE_DIR / "vendor"
for vendor_dir in reversed(VENDOR_DIRS):
    sys.path.insert(0, str(vendor_dir))
ONNXRUNTIME_ACCEL_DIRS = get_onnxruntime_accel_dirs()
for accel_dir in reversed(ONNXRUNTIME_ACCEL_DIRS):
    sys.path.insert(0, str(accel_dir))


def add_dll_directory(path):
    path = Path(path)
    if not path.exists():
        return
    text = str(path)
    os.environ["PATH"] = text + os.pathsep + os.environ.get("PATH", "")
    if hasattr(os, "add_dll_directory"):
        try:
            _DLL_DIRECTORY_HANDLES.append(os.add_dll_directory(text))
        except OSError:
            pass


def configure_runtime_paths():
    for vendor_dir in VENDOR_DIRS:
        add_dll_directory(vendor_dir)
        for path in (
            vendor_dir / "ctranslate2",
            vendor_dir / "av.libs",
            vendor_dir / "nvidia" / "cublas" / "bin",
            vendor_dir / "nvidia" / "cuda_nvrtc" / "bin",
            vendor_dir / "nvidia" / "cudnn" / "bin",
        ):
            add_dll_directory(path)
    for accel_dir in ONNXRUNTIME_ACCEL_DIRS:
        add_dll_directory(accel_dir)
        add_dll_directory(accel_dir / "onnxruntime" / "capi")


def format_srt_time(seconds):
    ms_total = max(int(round(float(seconds or 0.0) * 1000)), 0)
    ms = ms_total % 1000
    total_seconds = ms_total // 1000
    sec = total_seconds % 60
    total_minutes = total_seconds // 60
    minute = total_minutes % 60
    hour = total_minutes // 60
    return f"{hour:02d}:{minute:02d}:{sec:02d},{ms:03d}"


def _object_value(value, name, default=None):
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _clean_word(word, segment_start, segment_end):
    text = str(_object_value(word, "word", "") or "")
    try:
        start = float(_object_value(word, "start"))
        end = float(_object_value(word, "end"))
    except (TypeError, ValueError) as error:
        raise ValueError("faster-whisper returned a word without a valid time interval") from error
    if not math.isfinite(start) or not math.isfinite(end) or start < 0.0 or end < start:
        raise ValueError("faster-whisper returned an invalid word time interval")
    probability = _object_value(word, "probability", None)
    try:
        probability = float(probability) if probability is not None else None
    except (TypeError, ValueError):
        probability = None
    result = {
        "start": round(start, 6),
        "end": round(end, 6),
        "word": text,
    }
    if probability is not None and math.isfinite(probability):
        result["probability"] = round(max(0.0, min(probability, 1.0)), 6)
    if start < segment_start - 1.0 or end > segment_end + 1.0:
        raise ValueError("faster-whisper returned a word outside its segment interval")
    return result


def write_outputs(segments, output_base, write_txt=False, write_srt=False, language=""):
    output_base = Path(output_base)
    output_base.parent.mkdir(parents=True, exist_ok=True)
    cleaned = []
    for item in segments:
        text = str(_object_value(item, "text", "") or "").strip()
        if not text:
            continue
        start = max(float(_object_value(item, "start", 0.0) or 0.0), 0.0)
        end = max(float(_object_value(item, "end", start) or start), start)
        words = [
            _clean_word(word, start, end)
            for word in list(_object_value(item, "words", None) or [])
        ]
        if not words:
            raise ValueError("faster-whisper returned a text segment without word timestamps")
        cleaned.append({"start": start, "end": end, "text": text, "words": words})
    if write_txt:
        output_base.with_suffix(".txt").write_text(
            "\n".join(item["text"] for item in cleaned),
            encoding="utf-8",
        )
    if write_srt:
        blocks = []
        for index, item in enumerate(cleaned, 1):
            blocks.append(
                f"{index}\n{format_srt_time(item['start'])} --> {format_srt_time(item['end'])}\n{item['text']}"
            )
        output_base.with_suffix(".srt").write_text("\n\n".join(blocks), encoding="utf-8")
    payload = {
        "schema_version": WORD_TIMESTAMPS_SCHEMA_VERSION,
        "language": str(language or ""),
        "segments": cleaned,
    }
    output_json = output_base.with_suffix(".words.json")
    temporary_json = output_json.with_suffix(output_json.suffix + ".tmp")
    temporary_json.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    temporary_json.replace(output_json)
    return cleaned


def transcribe_once(args, device, compute_type, progress_callback=None):
    from faster_whisper import WhisperModel

    requested_language = str(args.language or "").strip()
    language = None if requested_language.casefold() in {"", "auto"} else requested_language
    model = WhisperModel(
        str(args.model),
        device=device,
        compute_type=compute_type,
        cpu_threads=max(int(args.threads or 1), 1),
        num_workers=1,
        local_files_only=True,
    )
    if progress_callback:
        progress_callback(
            {
                "stage": "model_loaded",
                "processed_seconds": 0.0,
                "duration_seconds": 0.0,
                "segment_count": 0,
                "device": device,
                "compute_type": compute_type,
                "peak_working_set_bytes": _peak_working_set_bytes(),
            }
        )
    segments, info = model.transcribe(
        str(args.file),
        language=language,
        task="transcribe",
        beam_size=max(int(args.beam_size or 5), 1),
        best_of=max(int(args.best_of or 5), 1),
        initial_prompt=(args.prompt or None) if language is not None else None,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
        condition_on_previous_text=not getattr(args, "no_condition_on_previous_text", False),
        word_timestamps=True,
    )
    duration = max(float(getattr(info, "duration", 0.0) or 0.0), 0.0)
    collected = []
    for segment in segments:
        collected.append(segment)
        if progress_callback:
            progress_callback(
                {
                    "stage": "transcribing",
                    "processed_seconds": max(float(getattr(segment, "end", 0.0) or 0.0), 0.0),
                    "duration_seconds": duration,
                    "segment_count": len(collected),
                    "device": device,
                    "compute_type": compute_type,
                    "peak_working_set_bytes": _peak_working_set_bytes(),
                }
            )
    if progress_callback:
        progress_callback(
            {
                "stage": "transcribed",
                "processed_seconds": duration,
                "duration_seconds": duration,
                "segment_count": len(collected),
                "device": device,
                "compute_type": compute_type,
                "peak_working_set_bytes": _peak_working_set_bytes(),
            }
        )
    return collected, info


def parse_args(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("-m", "--model", required=True)
    parser.add_argument("-f", "--file", required=True)
    parser.add_argument("-l", "--language", default="auto")
    parser.add_argument("--prompt", default="")
    parser.add_argument("--no-condition-on-previous-text", action="store_true")
    parser.add_argument("-t", "--threads", type=int, default=max((os.cpu_count() or 4) - 1, 1))
    parser.add_argument("-bo", "--best-of", dest="best_of", type=int, default=5)
    parser.add_argument("-bs", "--beam-size", dest="beam_size", type=int, default=5)
    parser.add_argument("-otxt", "--output-txt", action="store_true")
    parser.add_argument("-osrt", "--output-srt", action="store_true")
    parser.add_argument("-of", "--output-file", required=True)
    parser.add_argument("--device", default=os.environ.get("SHUYING_FAST_ASR_DEVICE", "auto"))
    parser.add_argument("--compute-type", default=os.environ.get("SHUYING_FAST_ASR_COMPUTE_TYPE", "auto"))
    parser.add_argument("--cuda-visible-device", default="")
    parser.add_argument("--cuda-device-index", default="")
    parser.add_argument("--cuda-device-name", default="")
    parser.add_argument("--progress-file", default="")
    return parser.parse_args(argv)


def get_cuda_device_count():
    try:
        import ctranslate2

        value = ctranslate2.get_cuda_device_count()
        return int(value)
    except Exception:
        return None


def build_transcribe_attempts(args, cuda_device_count=None):
    requested_device = str(args.device or "auto").strip().lower()
    requested_compute_type = str(args.compute_type or "auto").strip().lower()
    if requested_device == "auto":
        requested_device = "cuda" if cuda_device_count is None or cuda_device_count > 0 else "cpu"
    if requested_device in {"cuda", "gpu"}:
        compute_type = "float16" if requested_compute_type in {"", "auto"} else args.compute_type
        return [("cuda", compute_type)]
    compute_type = "float32" if requested_compute_type in {"", "auto"} else args.compute_type
    return [(args.device if requested_device != "cpu" else "cpu", compute_type)]


def main(argv=None):
    args = parse_args(argv or sys.argv[1:])
    requested_device = str(args.device or "auto").strip().lower()
    cuda_visible_device = str(args.cuda_visible_device or "").strip()
    if requested_device in {"cuda", "gpu"}:
        if not cuda_visible_device:
            print("fast_asr: explicit CUDA requires a locked device UUID or index", file=sys.stderr, flush=True)
            return 3
        os.environ["CUDA_VISIBLE_DEVICES"] = cuda_visible_device
    configure_runtime_paths()
    cuda_device_count = get_cuda_device_count() if requested_device == "auto" else None
    attempts = build_transcribe_attempts(args, cuda_device_count=cuda_device_count)
    if not attempts:
        print("fast_asr: CUDA unavailable and faster-whisper CPU fallback is disabled", file=sys.stderr, flush=True)
        return 3

    last_error = None
    for device, compute_type in attempts:
        started_at = time.monotonic()

        def publish_progress(payload):
            write_progress_file(
                args.progress_file,
                {
                    **payload,
                    "elapsed_seconds": round(max(time.monotonic() - started_at, 0.0), 3),
                },
            )

        identity = (
            f" locked_cuda_device={cuda_visible_device}"
            f" source_index={args.cuda_device_index or 'unknown'}"
            f" source_name={args.cuda_device_name or 'unknown'}"
            if device == "cuda"
            else ""
        )
        try:
            print(
                f"fast_asr: starting faster-whisper device={device} compute_type={compute_type}{identity}",
                flush=True,
            )
            publish_progress(
                {
                    "stage": "model_loading",
                    "processed_seconds": 0.0,
                    "duration_seconds": 0.0,
                    "segment_count": 0,
                    "device": device,
                    "compute_type": compute_type,
                    "peak_working_set_bytes": _peak_working_set_bytes(),
                }
            )
            segments, info = transcribe_once(args, device, compute_type, progress_callback=publish_progress)
            cleaned = write_outputs(
                segments,
                args.output_file,
                write_txt=args.output_txt,
                write_srt=args.output_srt,
                language=getattr(info, "language", ""),
            )
            duration = max(float(getattr(info, "duration", 0.0) or 0.0), 0.0)
            publish_progress(
                {
                    "stage": "completed",
                    "processed_seconds": duration,
                    "duration_seconds": duration,
                    "segment_count": len(cleaned),
                    "device": device,
                    "compute_type": compute_type,
                    "peak_working_set_bytes": _peak_working_set_bytes(),
                }
            )
            print(
                f"fast_asr: completed device={device} language={getattr(info, 'language', '')} "
                f"segments={len(cleaned)}{identity}",
                flush=True,
            )
            return 0
        except Exception as error:
            last_error = error
            publish_progress(
                {
                    "stage": "failed",
                    "processed_seconds": 0.0,
                    "duration_seconds": 0.0,
                    "segment_count": 0,
                    "device": device,
                    "compute_type": compute_type,
                    "peak_working_set_bytes": _peak_working_set_bytes(),
                }
            )
            print(f"fast_asr: {device} failed: {error}", file=sys.stderr, flush=True)
            continue
    print(f"fast_asr: failed: {last_error}", file=sys.stderr, flush=True)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
