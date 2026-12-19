# -*- coding: utf-8 -*-
"""Isolated IndexTTS 1.x runner for ShuYing PC voice cloning."""

from __future__ import annotations

import hashlib
import heapq
import inspect
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import uuid
import wave
from array import array
from pathlib import Path


EVENT_PREFIX = "__SHUYING_VOICE_CLONE_EVENT__"
JSON_WRITE_RETRIES = 80
JSON_WRITE_RETRY_SECONDS = 0.05
JSON_FILE_LOCK_TIMEOUT_SECONDS = 30.0
JSON_FILE_OPERATION_LOCK = threading.RLock()
JSON_FILE_OPERATION_DEPTH = threading.local()
GIB_BYTES = 1024 ** 3
# CUDA commonly reports a nominal 6/8/12 GiB board a few MiB below the
# marketing boundary.  Apply a small tolerance to total capacity only; live
# free-memory and post-reserve requirements remain strict.
CUDA_TOTAL_VRAM_TOLERANCE_BYTES = 64 * 1024 ** 2

# Each tier leaves the reserve below untouched and limits how many text
# segments may be decoded together. The usable-memory floors are deliberately
# lower than the free-memory floors because model weights and the first
# sequence still need a practical working set after the reserve is removed.
CUDA_DEVICE_TIERS = (
    {"total_gib": 12.0, "free_gib": 8.0, "usable_gib": 5.5, "capacity": 4},
    {"total_gib": 8.0, "free_gib": 6.5, "usable_gib": 4.5, "capacity": 2},
    {"total_gib": 6.0, "free_gib": 5.0, "usable_gib": 3.5, "capacity": 1},
)


for _name in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE", "MODELSCOPE_OFFLINE"):
    os.environ.setdefault(_name, "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("CUDA_MODULE_LOADING", "LAZY")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("PYTHONUTF8", "1")


def emit(message: str) -> None:
    print(str(message or ""), flush=True)


def emit_event(payload: dict) -> None:
    print(EVENT_PREFIX + json.dumps(payload, ensure_ascii=False), flush=True)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def json_file_operation_lock_path(path: Path) -> Path:
    candidate = Path(path)
    for parent in (candidate, *candidate.parents):
        if parent.name.startswith("daemon_"):
            return parent.parent / ".voice_clone_file_ops.lock"
    return candidate.parent / ".voice_clone_file_ops.lock"


class JsonInterprocessFileLock:
    def __init__(self, path: Path, timeout: float = JSON_FILE_LOCK_TIMEOUT_SECONDS):
        self.path = Path(path)
        self.timeout = max(float(timeout or 0), 0.5)
        self.handle = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.path.open("a+b")
        try:
            if self.path.stat().st_size < 1:
                self.handle.write(b"\0")
                self.handle.flush()
        except OSError:
            pass
        started = time.monotonic()
        while True:
            try:
                self.handle.seek(0)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError:
                if time.monotonic() - started >= self.timeout:
                    try:
                        self.handle.close()
                    finally:
                        self.handle = None
                    raise TimeoutError(f"voice clone json lock timed out: {self.path}")
                time.sleep(0.05)

    def __exit__(self, exc_type, exc, tb):
        handle = self.handle
        self.handle = None
        if handle is not None:
            try:
                handle.seek(0)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            finally:
                handle.close()
        return False


class JsonFileOperationScope:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.outermost = False
        self.interprocess_lock = None

    def __enter__(self):
        JSON_FILE_OPERATION_LOCK.acquire()
        previous_depth = int(getattr(JSON_FILE_OPERATION_DEPTH, "value", 0) or 0)
        self.outermost = previous_depth == 0
        JSON_FILE_OPERATION_DEPTH.value = previous_depth + 1
        if self.outermost:
            self.interprocess_lock = JsonInterprocessFileLock(json_file_operation_lock_path(self.path))
            try:
                self.interprocess_lock.__enter__()
            except BaseException:
                JSON_FILE_OPERATION_DEPTH.value = previous_depth
                JSON_FILE_OPERATION_LOCK.release()
                raise
        return self

    def __exit__(self, exc_type, exc, tb):
        current_depth = int(getattr(JSON_FILE_OPERATION_DEPTH, "value", 1) or 1)
        try:
            if self.outermost and self.interprocess_lock is not None:
                self.interprocess_lock.__exit__(exc_type, exc, tb)
        finally:
            JSON_FILE_OPERATION_DEPTH.value = max(0, current_depth - 1)
            JSON_FILE_OPERATION_LOCK.release()
        return False


def write_json_atomic(path: Path, payload: dict) -> None:
    body = json.dumps(payload, ensure_ascii=False, indent=2)
    last_error = None
    for attempt in range(JSON_WRITE_RETRIES):
        temporary = None
        try:
            with JsonFileOperationScope(path):
                path.parent.mkdir(parents=True, exist_ok=True)
                temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
                temporary.write_text(body, encoding="utf-8")
                temporary.replace(path)
                return
        except (FileNotFoundError, OSError) as error:
            last_error = error
            if temporary is not None:
                try:
                    temporary.unlink()
                except OSError:
                    pass
            if attempt + 1 >= JSON_WRITE_RETRIES:
                break
            time.sleep(JSON_WRITE_RETRY_SECONDS)
    if last_error is not None:
        raise last_error


def runtime_root() -> Path:
    configured = (
        os.environ.get("SHUYING_INDEXTTS1_ROOT", "").strip()
        or os.environ.get("SHUYING_FAST_INDEXTTS1_ROOT", "").strip()
        or os.environ.get("SHUYING_VOICE_CLONE_INDEXTTS1_ROOT", "").strip()
    )
    if configured:
        return Path(configured).expanduser().resolve()
    return Path.cwd().resolve()


def configure_runtime(root: Path) -> None:
    root = Path(root).resolve()
    os.chdir(root)
    for candidate in (root, root / "indextts"):
        text = str(candidate)
        if text not in sys.path:
            sys.path.insert(0, text)
    ffmpeg_dir = root / "python310" / "ffmpeg" / "bin"
    python_dir = root / "python310"
    scripts_dir = python_dir / "Scripts"
    path_parts = [str(path) for path in (python_dir, scripts_dir, ffmpeg_dir) if path.exists()]
    if path_parts:
        os.environ["PATH"] = os.pathsep.join(path_parts + [os.environ.get("PATH", "")])


def _tn_cache_read_failed(error: BaseException) -> bool:
    message = str(error or "")
    return "Read failed" in message or "ReadFstClass" in message


def _remove_tn_fst_cache_files(cache_dir: Path) -> None:
    for filename in ("zh_tn_tagger.fst", "zh_tn_verbalizer.fst"):
        try:
            (cache_dir / filename).unlink()
        except FileNotFoundError:
            pass
        except OSError:
            pass


def install_tn_cache_path_guard() -> bool:
    """Keep legacy IndexTTS front modules off Unicode FST cache paths.

    Pynini/OpenFST's Windows reader uses a narrow path API.  The bridge stages
    ``tn`` and its FST cache beneath an ASCII-only system location, but older
    customer runtime packages still have a ``front.py`` that explicitly passes
    a cache directory under the application installation.  Intercept the
    normalizer constructor before importing IndexTTS, so both old and new
    runtime packages use the bridge cache without modifying any user-selected
    installation directory.
    """
    configured = os.environ.get("SHUYING_TN_CACHE_DIR", "").strip()
    if os.name != "nt" or not configured:
        return False
    try:
        configured.encode("ascii")
    except UnicodeEncodeError as error:
        raise RuntimeError("声音克隆的 FST 兼容缓存路径必须只包含 ASCII 字符。") from error

    cache_dir = Path(configured)
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise RuntimeError(f"无法创建声音克隆的 FST 兼容缓存目录：{cache_dir}") from error

    try:
        from tn.chinese import normalizer as chinese_normalizer
    except ModuleNotFoundError:
        # Preserve the original IndexTTS import error when the runtime itself
        # is incomplete; this guard only handles a complete runtime on a
        # Unicode installation path.
        return False

    original_normalizer = getattr(chinese_normalizer, "Normalizer", None)
    if original_normalizer is None:
        return False
    if getattr(original_normalizer, "_shuying_tn_cache_guard", False):
        return True

    class GuardedNormalizer(original_normalizer):
        _shuying_tn_cache_guard = True

        def __init__(self, *args, **kwargs):
            safe_args = list(args)
            safe_kwargs = dict(kwargs)
            if safe_args:
                safe_args[0] = str(cache_dir)
            else:
                safe_kwargs["cache_dir"] = str(cache_dir)
            overwrite_cache = bool(
                safe_args[1] if len(safe_args) > 1 else safe_kwargs.get("overwrite_cache", False)
            )
            try:
                original_normalizer.__init__(self, *safe_args, **safe_kwargs)
            except Exception as error:
                if overwrite_cache or not _tn_cache_read_failed(error):
                    raise
                _remove_tn_fst_cache_files(cache_dir)
                if len(safe_args) > 1:
                    safe_args[1] = True
                else:
                    safe_kwargs["overwrite_cache"] = True
                original_normalizer.__init__(self, *safe_args, **safe_kwargs)

    GuardedNormalizer.__name__ = getattr(original_normalizer, "__name__", "Normalizer")
    GuardedNormalizer.__qualname__ = getattr(original_normalizer, "__qualname__", "Normalizer")
    chinese_normalizer.Normalizer = GuardedNormalizer
    return True


def install_sentencepiece_model_path_guard() -> bool:
    """Redirect IndexTTS's tokenizer from a Unicode install to its ASCII cache."""
    configured = os.environ.get("SHUYING_INDEXTTS1_BPE_MODEL", "").strip()
    if not configured:
        return False
    model_path = Path(configured)
    if not model_path.is_file():
        raise RuntimeError(f"声音克隆的 SentencePiece 兼容模型不可用：{model_path}")
    try:
        str(model_path).encode("ascii")
    except UnicodeEncodeError as error:
        raise RuntimeError("声音克隆的 SentencePiece 兼容模型路径必须只包含 ASCII 字符。") from error

    try:
        from indextts.utils import front as front_module
    except ModuleNotFoundError:
        # Let IndexTTS report its original missing-runtime error. This guard
        # only changes the tokenizer path for a complete runtime.
        return False
    original_tokenizer = getattr(front_module, "TextTokenizer", None)
    if original_tokenizer is None:
        return False
    if getattr(original_tokenizer, "_shuying_sentencepiece_path_guard", False):
        return True

    class GuardedTokenizer(original_tokenizer):
        _shuying_sentencepiece_path_guard = True

        def __init__(self, *args, **kwargs):
            safe_args = list(args)
            safe_kwargs = dict(kwargs)
            if safe_args:
                safe_args[0] = str(model_path)
            else:
                safe_kwargs["vocab_file"] = str(model_path)
            original_tokenizer.__init__(self, *safe_args, **safe_kwargs)

    GuardedTokenizer.__name__ = getattr(original_tokenizer, "__name__", "TextTokenizer")
    GuardedTokenizer.__qualname__ = getattr(original_tokenizer, "__qualname__", "TextTokenizer")
    front_module.TextTokenizer = GuardedTokenizer
    return True


def env_bool(name: str, default: bool = False, environ: dict | None = None) -> bool:
    source = os.environ if environ is None else environ
    value = source.get(name, default)
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def cuda_memory_snapshot(torch_module) -> dict:
    """Read CUDA availability and live free VRAM without platform-specific APIs."""
    cuda = getattr(torch_module, "cuda", None)
    if cuda is None:
        return {
            "available": False,
            "memory_query_ok": False,
            "total_bytes": 0,
            "free_bytes": 0,
            "error": "torch.cuda is unavailable",
        }
    try:
        available = bool(cuda.is_available())
    except Exception as error:
        return {
            "available": False,
            "memory_query_ok": False,
            "total_bytes": 0,
            "free_bytes": 0,
            "error": f"CUDA availability check failed: {error}",
        }
    if not available:
        return {
            "available": False,
            "memory_query_ok": False,
            "total_bytes": 0,
            "free_bytes": 0,
            "error": "CUDA is unavailable",
        }

    try:
        properties = cuda.get_device_properties(0)
        property_total = int(getattr(properties, "total_memory", 0) or 0)
        try:
            free_bytes, reported_total = cuda.mem_get_info(0)
        except TypeError:
            # Older bundled PyTorch builds expose only the no-argument form.
            free_bytes, reported_total = cuda.mem_get_info()
        free_bytes = int(free_bytes)
        reported_total = int(reported_total)
        total_bytes = property_total or reported_total
        if total_bytes <= 0 or free_bytes < 0:
            raise RuntimeError("CUDA returned an invalid memory snapshot")
        free_bytes = min(free_bytes, total_bytes)
        return {
            "available": True,
            "memory_query_ok": True,
            "total_bytes": total_bytes,
            "free_bytes": free_bytes,
            "error": "",
        }
    except Exception as error:
        return {
            "available": True,
            "memory_query_ok": False,
            "total_bytes": 0,
            "free_bytes": 0,
            "error": f"CUDA memory query failed: {error}",
        }


def _cpu_device_plan(reason: str, snapshot: dict, *, forced: bool = False) -> dict:
    total_bytes = int(snapshot.get("total_bytes") or 0)
    free_bytes = int(snapshot.get("free_bytes") or 0)
    reserve_bytes = max(int(1.5 * GIB_BYTES), math.ceil(total_bytes * 0.20)) if total_bytes else 0
    return {
        "device": "cpu",
        "use_fp16": False,
        "capacity": 1,
        "reason": reason,
        "forced_cpu": bool(forced),
        "forced_cuda": False,
        "cuda_available": bool(snapshot.get("available")),
        "memory_query_ok": bool(snapshot.get("memory_query_ok")),
        "total_bytes": total_bytes,
        "free_bytes": free_bytes,
        "reserve_bytes": reserve_bytes,
        "usable_free_bytes": max(0, free_bytes - reserve_bytes),
    }


def plan_tts_device(torch_module, environ: dict | None = None) -> dict:
    """Choose CPU or CUDA once, before model allocation, from live VRAM."""
    force_cpu = env_bool("SHUYING_TTS_FORCE_CPU", environ=environ)
    force_cuda = env_bool("SHUYING_TTS_FORCE_CUDA", environ=environ)
    if force_cpu and force_cuda:
        raise RuntimeError("SHUYING_TTS_FORCE_CPU and SHUYING_TTS_FORCE_CUDA cannot both be enabled.")

    if force_cpu:
        return _cpu_device_plan(
            "CPU was selected by SHUYING_TTS_FORCE_CPU.",
            {"available": False, "memory_query_ok": False},
            forced=True,
        )

    snapshot = cuda_memory_snapshot(torch_module)
    if not snapshot["available"]:
        if force_cuda:
            raise RuntimeError("SHUYING_TTS_FORCE_CUDA=1, but CUDA is unavailable.")
        return _cpu_device_plan("CUDA is unavailable; CPU was selected before model loading.", snapshot)
    if not snapshot["memory_query_ok"]:
        detail = str(snapshot.get("error") or "unknown CUDA memory query error")
        if force_cuda:
            raise RuntimeError(f"SHUYING_TTS_FORCE_CUDA=1, but VRAM could not be inspected: {detail}")
        return _cpu_device_plan(
            f"VRAM could not be inspected safely; CPU was selected before model loading: {detail}",
            snapshot,
        )

    total_bytes = int(snapshot["total_bytes"])
    free_bytes = int(snapshot["free_bytes"])
    reserve_bytes = max(int(1.5 * GIB_BYTES), math.ceil(total_bytes * 0.20))
    usable_free_bytes = max(0, free_bytes - reserve_bytes)
    for tier in CUDA_DEVICE_TIERS:
        if (
            total_bytes + CUDA_TOTAL_VRAM_TOLERANCE_BYTES >= int(tier["total_gib"] * GIB_BYTES)
            and free_bytes >= int(tier["free_gib"] * GIB_BYTES)
            and usable_free_bytes >= int(tier["usable_gib"] * GIB_BYTES)
        ):
            return {
                "device": "cuda:0",
                "use_fp16": True,
                "capacity": int(tier["capacity"]),
                "reason": (
                    f"CUDA tier {int(tier['capacity'])} selected from live total/free VRAM "
                    f"({total_bytes / GIB_BYTES:.2f}/{free_bytes / GIB_BYTES:.2f} GiB)."
                ),
                "forced_cpu": False,
                "forced_cuda": bool(force_cuda),
                "cuda_available": True,
                "memory_query_ok": True,
                "total_bytes": total_bytes,
                "free_bytes": free_bytes,
                "reserve_bytes": reserve_bytes,
                "usable_free_bytes": usable_free_bytes,
            }

    message = (
        "CUDA does not have the safe startup budget for IndexTTS 1.5 "
        f"(total={total_bytes / GIB_BYTES:.2f} GiB, free={free_bytes / GIB_BYTES:.2f} GiB, "
        f"reserved={reserve_bytes / GIB_BYTES:.2f} GiB, usable={usable_free_bytes / GIB_BYTES:.2f} GiB; "
        "minimum total/free/usable is 6.00/5.00/3.50 GiB)."
    )
    if force_cuda:
        raise RuntimeError(f"SHUYING_TTS_FORCE_CUDA=1, but {message}")
    return _cpu_device_plan(f"{message} CPU was selected before model loading.", snapshot)


def build_tts():
    root = runtime_root()
    configure_runtime(root)
    install_tn_cache_path_guard()
    install_sentencepiece_model_path_guard()
    model_dir = root / "checkpoints"
    cfg_path = model_dir / "config.yaml"
    if not model_dir.is_dir():
        raise FileNotFoundError(f"IndexTTS 1.5 model directory is missing: {model_dir}")
    emit_event({"type": "status", "message": "正在导入 IndexTTS 1.5 运行库"})
    started = time.perf_counter()
    from indextts.infer import IndexTTS
    import torch

    import_seconds = time.perf_counter() - started
    emit_event({"type": "status", "message": f"IndexTTS 1.5 运行库导入完成，用时 {import_seconds:.2f} 秒"})
    emit_event({"type": "status", "message": "正在加载 IndexTTS 1.5 模型"})
    started = time.perf_counter()
    device_plan = plan_tts_device(torch)
    emit_event({
        "type": "status",
        "message": device_plan["reason"],
        "device": device_plan["device"],
        "fp16": device_plan["use_fp16"],
        "segment_capacity": device_plan["capacity"],
    })
    tts = IndexTTS(
        model_dir=str(model_dir),
        cfg_path=str(cfg_path),
        is_fp16=device_plan["use_fp16"],
        device=device_plan["device"],
        use_cuda_kernel=False,
    )
    tts.shuying_device_plan = dict(device_plan)
    load_seconds = time.perf_counter() - started
    emit_event({
        "type": "status",
        "message": f"IndexTTS 1.5 模型加载完成，用时 {load_seconds:.2f} 秒",
        "device": str(getattr(tts, "device", "")),
    })
    return tts


def validate_wav(path: Path) -> dict:
    path = Path(path)
    if not path.is_file() or path.stat().st_size < 44:
        raise RuntimeError(f"Generated WAV is missing or empty: {path}")
    with wave.open(str(path), "rb") as wav_file:
        frames = int(wav_file.getnframes())
        sample_rate = int(wav_file.getframerate())
    if frames <= 0 or sample_rate <= 0:
        raise RuntimeError(f"Generated WAV is invalid: {path}")
    return {
        "frames": frames,
        "sample_rate": sample_rate,
        "duration_seconds": round(frames / float(sample_rate), 3),
    }


def run_process(command: list[str], timeout: float = 300.0) -> str:
    process = subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )
    output = str(process.stdout or "")
    if process.returncode != 0:
        raise RuntimeError(output[-1000:] or f"Command failed with exit code {process.returncode}")
    return output


def reference_audio_suffix(path: Path) -> str:
    suffix = str(Path(path).suffix or "").lower()
    if re.fullmatch(r"\.[a-z0-9]{1,8}", suffix):
        return suffix
    return ".audio"


def reference_ffmpeg_path_variants(value: object) -> tuple[Path, ...]:
    """Expand either an FFmpeg executable or a directory containing one."""
    text = str(value or "").strip().strip('"')
    if not text:
        return ()
    candidate = Path(os.path.expandvars(text)).expanduser()
    if candidate.is_dir():
        return candidate / "ffmpeg.exe", candidate / "bin" / "ffmpeg.exe"
    return (candidate,)


def resolve_reference_ffmpeg_candidates(configured_path: str = "") -> tuple[Path, ...]:
    root = runtime_root()
    runtime_candidates = [
        str(configured_path or "").strip(),
        os.environ.get("SHUYING_FFMPEG_PATH", "").strip(),
        os.environ.get("FFMPEG_PATH", "").strip(),
        root / "python310" / "ffmpeg" / "bin",
        root / "ffmpeg" / "bin",
        root / "ffmpeg.exe",
    ]
    for ancestor in (root, *root.parents[:5]):
        runtime_candidates.extend(
            (
                ancestor / "resources" / "extra_resources" / "ffmpeg" / "ffmpeg.exe",
                ancestor / "extra_resources" / "ffmpeg" / "ffmpeg.exe",
                ancestor / "ffmpeg" / "bin" / "ffmpeg.exe",
                ancestor / "ffmpeg" / "ffmpeg.exe",
            )
        )
    seen: set[str] = set()
    resolved: list[Path] = []
    for value in runtime_candidates:
        for candidate in reference_ffmpeg_path_variants(value):
            key = os.path.normcase(os.path.normpath(str(candidate)))
            if key in seen:
                continue
            seen.add(key)
            if candidate.is_file():
                resolved.append(candidate)
    discovered = shutil.which("ffmpeg")
    for candidate in reference_ffmpeg_path_variants(discovered or ""):
        key = os.path.normcase(os.path.normpath(str(candidate)))
        if key not in seen and candidate.is_file():
            resolved.append(candidate)
    return tuple(resolved)


def resolve_reference_ffmpeg(configured_path: str = "") -> Path | None:
    candidates = resolve_reference_ffmpeg_candidates(configured_path)
    return candidates[0] if candidates else None


def convert_pcm_wav_with_stdlib(source_path: Path, target_path: Path) -> dict:
    """Normalize an uncompressed PCM WAV without external decoder libraries.

    This fallback deliberately uses only the Python standard library.  It keeps
    ordinary recorder/editor WAV files usable when the customer's FFmpeg path
    is missing, quarantined, or temporarily unavailable and torchaudio cannot
    load its native audio backend.
    """
    source = Path(source_path)
    target = Path(target_path)
    with wave.open(str(source), "rb") as wav_file:
        channels = int(wav_file.getnchannels())
        sample_width = int(wav_file.getsampwidth())
        sample_rate = int(wav_file.getframerate())
        frame_count = int(wav_file.getnframes())
        compression = str(wav_file.getcomptype() or "")
        raw = wav_file.readframes(frame_count)
    if compression != "NONE":
        raise RuntimeError(f"WAV compression is not PCM: {compression or 'unknown'}")
    if channels <= 0 or channels > 32:
        raise RuntimeError(f"Unsupported WAV channel count: {channels}")
    if sample_width not in {1, 2, 3, 4}:
        raise RuntimeError(f"Unsupported PCM sample width: {sample_width * 8} bit")
    if sample_rate <= 0 or frame_count <= 0 or not raw:
        raise RuntimeError("PCM WAV does not contain readable audio frames")

    sample_count = len(raw) // sample_width
    complete_frames = sample_count // channels
    if complete_frames <= 0:
        raise RuntimeError("PCM WAV audio payload is incomplete")
    usable_samples = complete_frames * channels
    decoded = array("h")
    if sample_width == 2:
        decoded.frombytes(raw[: usable_samples * 2])
        if sys.byteorder != "little":
            decoded.byteswap()
    else:
        view = memoryview(raw)
        for index in range(usable_samples):
            offset = index * sample_width
            if sample_width == 1:
                value = (int(view[offset]) - 128) << 8
            else:
                value = int.from_bytes(
                    view[offset : offset + sample_width],
                    byteorder="little",
                    signed=True,
                )
                value >>= (sample_width - 2) * 8
            decoded.append(max(-32768, min(32767, value)))

    if channels == 1:
        mono = decoded
    else:
        mono = array("h")
        for frame_index in range(complete_frames):
            offset = frame_index * channels
            mixed = round(sum(decoded[offset : offset + channels]) / channels)
            mono.append(max(-32768, min(32767, mixed)))

    target_rate = 24000
    if sample_rate == target_rate:
        normalized_samples = mono
    else:
        output_frames = max(1, round(len(mono) * target_rate / float(sample_rate)))
        normalized_samples = array("h")
        source_step = sample_rate / float(target_rate)
        last_index = len(mono) - 1
        for output_index in range(output_frames):
            source_position = min(last_index, output_index * source_step)
            left_index = int(source_position)
            right_index = min(last_index, left_index + 1)
            fraction = source_position - left_index
            value = round(mono[left_index] + (mono[right_index] - mono[left_index]) * fraction)
            normalized_samples.append(max(-32768, min(32767, value)))

    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f"{target.name}.{uuid.uuid4().hex}.stdlib.wav")
    try:
        output_samples = array("h", normalized_samples)
        if sys.byteorder != "little":
            output_samples.byteswap()
        with wave.open(str(temporary), "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(target_rate)
            wav_file.writeframes(output_samples.tobytes())
        info = validate_wav(temporary)
        temporary.replace(target)
        return info
    finally:
        remove_reference_work_files((temporary,))


def stage_reference_audio(source: Path, job_dir: Path, job_id: str) -> Path:
    source = Path(source)
    target_dir = Path(job_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    source_fingerprint = f"{source}|{source.stat().st_size}|{source.stat().st_mtime_ns}"
    source_token = hashlib.sha256(source_fingerprint.encode("utf-8", errors="surrogatepass")).hexdigest()[:12]
    job_token = hashlib.sha256(str(job_id or uuid.uuid4().hex).encode("utf-8", errors="surrogatepass")).hexdigest()[:12]
    staged = target_dir / f"reference_source_{source_token}_{job_token}{reference_audio_suffix(source)}"
    shutil.copyfile(source, staged)
    if staged.stat().st_size != source.stat().st_size:
        raise RuntimeError("参考音频暂存校验失败。")
    return staged


def probe_reference_audio_with_torchaudio(path: Path) -> dict:
    import torchaudio

    audio, sample_rate = torchaudio.load(str(path))
    frames = int(audio.shape[-1]) if getattr(audio, "ndim", 0) else 0
    channels = int(audio.shape[0]) if getattr(audio, "ndim", 0) >= 2 else 1
    if frames <= 0 or int(sample_rate or 0) <= 0:
        raise RuntimeError("参考音频没有可读取的声音帧。")
    return {
        "frames": frames,
        "channels": channels,
        "sample_rate": int(sample_rate),
        "duration_seconds": round(frames / float(sample_rate), 3),
    }


def remove_reference_work_files(paths: list[Path] | tuple[Path, ...]) -> None:
    seen: set[str] = set()
    for path in reversed(list(paths or [])):
        candidate = Path(path)
        key = os.path.normcase(os.path.normpath(str(candidate)))
        if key in seen:
            continue
        seen.add(key)
        for attempt in range(3):
            try:
                candidate.unlink()
                break
            except FileNotFoundError:
                break
            except OSError:
                if attempt < 2:
                    time.sleep(0.05 * (attempt + 1))


def normalize_reference_audio(
    source_path: Path,
    job_dir: Path,
    job_id: str,
    ffmpeg_path: str,
) -> tuple[Path, list[Path]]:
    """Convert a customer recording to the exact WAV layout IndexTTS expects.

    IndexTTS ultimately opens the reference through torchaudio/libsndfile.  A
    file-picker extension check is not enough here: WAV can contain unsupported
    codecs, and MP3/M4A/FLAC need a decoder.  Staging an ASCII-named PCM WAV also
    keeps the model away from unusual source filenames.
    """
    source = Path(source_path)
    if not source.is_file():
        raise FileNotFoundError(
            "参考音频文件已不可用，可能是临时文件被清理或移动；"
            "请先把音频保存到本机文件夹，再重新上传。"
        )
    if source.stat().st_size <= 0:
        raise RuntimeError("参考音频是空文件，请重新导出或上传一份可正常播放的音频。")
    target_dir = Path(job_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    cleanup_paths: list[Path] = []
    stage_error = ""
    try:
        staged_source = stage_reference_audio(source, target_dir, job_id)
        cleanup_paths.append(staged_source)
    except Exception as error:
        staged_source = source
        stage_error = str(error or "").strip()

    ffmpeg_candidates = resolve_reference_ffmpeg_candidates(ffmpeg_path)
    source_token = hashlib.sha256(str(staged_source).encode("utf-8", errors="surrogatepass")).hexdigest()[:12]
    job_token = hashlib.sha256(str(job_id or uuid.uuid4().hex).encode("utf-8", errors="surrogatepass")).hexdigest()[:12]
    normalized = target_dir / f"reference_{source_token}_{job_token}.wav"
    # Track the target before conversion so a failed decoder that leaves a
    # locked partial file cannot escape the final cleanup path.
    cleanup_paths.append(normalized)
    conversion_failures: list[str] = []
    if ffmpeg_candidates:
        emit_event({
            "type": "status",
            "job_id": str(job_id or ""),
            "message": "正在自动转换参考音频为标准 WAV",
        })
        for ffmpeg in ffmpeg_candidates:
            try:
                run_process(
                    [
                        str(ffmpeg),
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-y",
                        "-i",
                        str(staged_source),
                        "-map",
                        "0:a:0",
                        "-vn",
                        "-ac",
                        "1",
                        "-ar",
                        "24000",
                        "-c:a",
                        "pcm_s16le",
                        "-map_metadata",
                        "-1",
                        str(normalized),
                    ],
                    timeout=180.0,
                )
                info = validate_wav(normalized)
                with wave.open(str(normalized), "rb") as wav_file:
                    channels = int(wav_file.getnchannels())
                    sample_width = int(wav_file.getsampwidth())
                    sample_rate = int(wav_file.getframerate())
                if channels != 1 or sample_width != 2 or sample_rate != 24000:
                    raise RuntimeError("自动转换后的参考音频参数不正确。")
                emit_event({
                    "type": "status",
                    "job_id": str(job_id or ""),
                    "message": f"参考音频转换完成，共 {info['duration_seconds']:.1f} 秒",
                })
                return normalized, cleanup_paths
            except Exception as error:
                remove_reference_work_files((normalized,))
                reason = str(error or "").strip() or type(error).__name__
                conversion_failures.append(f"{ffmpeg}: {reason}")
    conversion_error = (
        "；".join(conversion_failures[-3:])
        if conversion_failures
        else "没有找到客户端音频转换组件。"
    )

    stdlib_error = ""
    try:
        emit_event({
            "type": "status",
            "job_id": str(job_id or ""),
            "message": "正在使用内置 PCM WAV 兼容器读取参考音频",
        })
        info = convert_pcm_wav_with_stdlib(staged_source, normalized)
        emit_event({
            "type": "status",
            "job_id": str(job_id or ""),
            "message": f"参考音频兼容转换完成，共 {info['duration_seconds']:.1f} 秒",
        })
        return normalized, cleanup_paths
    except Exception as error:
        remove_reference_work_files((normalized,))
        stdlib_error = str(error or "").strip()

    direct_error = ""
    try:
        info = probe_reference_audio_with_torchaudio(staged_source)
        emit_event({
            "type": "status",
            "job_id": str(job_id or ""),
            "message": f"自动转码未完成，已改用原格式兼容读取，共 {info['duration_seconds']:.1f} 秒",
        })
        return staged_source, cleanup_paths
    except Exception as error:
        direct_error = str(error or "").strip()

    remove_reference_work_files(cleanup_paths)
    details = []
    if stage_error:
        details.append(f"暂存：{stage_error[-240:]}")
    if conversion_error:
        details.append(f"转码：{conversion_error[-420:]}")
    if stdlib_error:
        details.append(f"内置 PCM WAV 兼容：{stdlib_error[-420:]}")
    if direct_error:
        details.append(f"兼容读取：{direct_error[-420:]}")
    message = (
        "参考音频无法读取，客户端自动转码、内置 PCM WAV 兼容和原格式读取均未成功；"
        "请先在系统播放器确认文件可以正常播放，再重新上传 WAV 或 MP3。"
    )
    if details:
        message = f"{message}\n" + "\n".join(details)
    raise RuntimeError(message)


def atempo_filter(speed_value: object) -> str:
    try:
        numeric = int(float(speed_value))
    except (TypeError, ValueError):
        numeric = 50
    ratio = 0.75 + max(0, min(numeric, 100)) / 100.0 * 0.5
    if abs(ratio - 1.0) < 0.03:
        return ""
    return f"atempo={ratio:.3f}"


def postprocess_audio(output_path: Path, ffmpeg_path: str, speed_value: object) -> None:
    filt = atempo_filter(speed_value)
    ffmpeg_candidates = resolve_reference_ffmpeg_candidates(ffmpeg_path)
    if not filt or not ffmpeg_candidates:
        return
    temporary = output_path.with_name(f"{output_path.stem}.speed.wav")
    emit_event({"type": "status", "message": "正在应用语速参数"})
    last_error: Exception | None = None
    for ffmpeg in ffmpeg_candidates:
        try:
            run_process([
                str(ffmpeg),
                "-hide_banner",
                "-y",
                "-i",
                str(output_path),
                "-filter:a",
                filt,
                str(temporary),
            ])
            validate_wav(temporary)
            temporary.replace(output_path)
            return
        except Exception as error:
            last_error = error
        finally:
            remove_reference_work_files((temporary,))
    if last_error is not None:
        raise last_error


def staged_output_path(output_path: Path, job_id: str, *, job_dir: Path | None = None) -> Path:
    safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", output_path.stem).strip("_")[:40] or "tts"
    output_token = hashlib.sha256(output_path.name.encode("utf-8", errors="surrogatepass")).hexdigest()[:12]
    job_token = hashlib.sha256(str(job_id or uuid.uuid4().hex).encode("utf-8", errors="surrogatepass")).hexdigest()[:12]
    filename = f".{safe_stem}.{output_token}.{job_token}.partial.wav"
    return Path(job_dir) / filename if job_dir is not None else output_path.with_name(filename)


_CJK_RE = re.compile(r"[\u3400-\u9fff]")
_LINE_PAUSE_RE = re.compile(r"[。！？!?；;，,、：:.…]+[\"'”’」』）)\]】]*$")
_SENTENCE_END_RE = re.compile(r"[。！？!?.；;…]+[\"'”’」』）)\]】]*$")
_SOFT_PAUSE_END_RE = re.compile(r"[，,、：:]\s*([\"'”’」』）)\]】]*)$")
_CJK_INTERNAL_SPACE_RE = re.compile(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])")
_CJK_SPACE_BEFORE_PUNCT_RE = re.compile(r"(?<=[\u3400-\u9fff])\s+(?=[，,、：:；;。！？!?.…])")
_CJK_SPACE_AFTER_PUNCT_RE = re.compile(r"(?<=[，,、：:；;。！？!?.…])\s+(?=[\u3400-\u9fff])")
_TIGHT_TEMPORAL_SUFFIX_RE = re.compile(
    r"([\u3400-\u9fff]{2,})[，,、]\s*(后|前|时)(?=$|[再才就也还却都的把被将要会能可不仍正终继开马立直回去来找夺拿抢救])"
)
_CONTINUATION_TAIL_RE = re.compile(
    r"(?:"
    r"之前|之后|以后|之时|的时候|期间|"
    r"借着|趁着|为了|因为|由于|如果|虽然|但是|于是|所以|然后|接着|直到|"
    r"正要|准备|打算|想要|开始|继续|发现|看到|听到|以为|觉得|认为|知道|明白|"
    r"后|前|时|把|被|让|给|对|向|朝|往|从|在|到|和|跟|与|为|替|将|用|拿"
    r")$"
)
_NEXT_TEMPORAL_SUFFIX_RE = re.compile(
    r"^(?:后|前|时)(?=$|[再才就也还却都的把被将要会能可不仍正终继开马立直回去来找夺拿抢救])"
)
_NEXT_CONTINUATION_START_RE = re.compile(
    r"^(?:确定|确认|证明|说明|查到|查出|发现|看见|看到|听见|听到|意识到|意味着)"
)
_NEXT_PAUSE_START_RE = re.compile(
    r"^(?:"
    r"但|但是|可|可是|却|然而|不过|只是|"
    r"结果|没想到|谁知|于是|所以|然后|接着|随后|紧接着|"
    r"这时|此时|当时|当场|后来|现在|马上|立刻|终于|突然|"
    r"另一边|与此同时|而|而且|为了|因为|如果|虽然|直到|等到|从一开始|"
    r"冷静下来以后|回到|转头|谁也没想到|只见|镜头|画面|想让"
    r")"
)
_COMPLETE_ACTION_TAIL_RE = re.compile(
    r"(?:了|起来|下去|过去|回来|出来|上来|下来|不轻|清醒|明白|结束|成功|失败|没戏|降温|醒了)$"
)
_CLOSING_QUOTES = "\"'”’」』）)]】"
_SUPPORTED_PINYIN_RE = re.compile(
    r"^(?:[bpmfdtnlgkhjqxzcsryw]|[zcs]h)?"
    r"(?:[aeiouüv]|[ae]i|u[aio]|ao|ou|i[aue]|[uüv]e|[uvü]ang?|uai|[aeiuv]n|[aeio]ng|ia[no]|i[ao]ng|er)"
    r"[1-5]$",
    re.IGNORECASE,
)
_PINYIN_PRONUNCIATION_OVERRIDES = {
    "哪吒": ("ne2", "zha1"),
}


def clean_tts_line(value: str) -> str:
    line = re.sub(r"[\t\u3000]+", " ", str(value or ""))
    line = re.sub(r"\s+", " ", line).strip()
    line = _CJK_INTERNAL_SPACE_RE.sub("", line)
    line = _CJK_SPACE_BEFORE_PUNCT_RE.sub("", line)
    line = _CJK_SPACE_AFTER_PUNCT_RE.sub("", line)
    line = _TIGHT_TEMPORAL_SUFFIX_RE.sub(r"\1\2", line)
    line = re.sub(r"([，,、：:；;。！？!?.])\1+", r"\1", line)
    return re.sub(r"…{3,}", "……", line)


def supported_pinyin_sequence(value: tuple[str, ...]) -> bool:
    return bool(value) and all(_SUPPORTED_PINYIN_RE.fullmatch(item) for item in value)


def apply_tts_pronunciation_overrides(value: str) -> str:
    text = str(value or "")
    for source, pinyin in _PINYIN_PRONUNCIATION_OVERRIDES.items():
        if source in text and supported_pinyin_sequence(pinyin):
            text = text.replace(source, " ".join(pinyin))
    return text


def finish_soft_pause(line: str, hard_mark: str) -> str:
    return _SOFT_PAUSE_END_RE.sub(hard_mark + r"\1", line)


def attach_without_pause(line: str, next_line: str, uses_cjk: bool) -> bool:
    if not uses_cjk or not next_line:
        return False
    current = line.rstrip(_CLOSING_QUOTES)
    if _LINE_PAUSE_RE.search(current) or _COMPLETE_ACTION_TAIL_RE.search(current):
        return False
    following = next_line.lstrip(_CLOSING_QUOTES)
    return bool(
        _CONTINUATION_TAIL_RE.search(current)
        or _NEXT_TEMPORAL_SUFFIX_RE.search(following)
        or _NEXT_CONTINUATION_START_RE.search(following)
    )


def prefer_tight_line_join(
    line: str,
    next_line: str,
    uses_cjk: bool,
    chars_in_sentence: int,
    max_clause_chars: int,
) -> bool:
    if not uses_cjk or not next_line:
        return False
    current = line.rstrip(_CLOSING_QUOTES)
    following = next_line.lstrip(_CLOSING_QUOTES)
    if _LINE_PAUSE_RE.search(current):
        return False
    if chars_in_sentence >= max_clause_chars:
        return False
    if _NEXT_PAUSE_START_RE.search(following):
        return False
    if _COMPLETE_ACTION_TAIL_RE.search(current):
        return False
    return True


def normalize_tts_text(value: str, *, max_clause_chars: int = 36, max_lines_per_sentence: int = 3) -> str:
    del max_clause_chars, max_lines_per_sentence
    raw_text = str(value or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw_text:
        return ""
    raw_text = re.sub(r"[ \t\u3000]+\n", "\n", raw_text)
    raw_text = re.sub(r"\n[ \t\u3000]+", "\n", raw_text)
    paragraphs: list[str] = []
    for paragraph in re.split(r"\n\s*\n+", raw_text):
        lines = [clean_tts_line(line) for line in paragraph.splitlines()]
        lines = [line for line in lines if line]
        if lines:
            paragraphs.append("\n".join(lines))
    return apply_tts_pronunciation_overrides("\n\n".join(paragraphs).strip())


def request_text(request: dict) -> str:
    text = normalize_tts_text(request.get("text") or "")
    if str(request.get("mode") or "").lower() == "preview" and len(text) > 180:
        return text[:180]
    return text


def bounded_pause_ms(value: object, default: int = 0) -> int:
    try:
        numeric = int(float(value))
    except (TypeError, ValueError):
        numeric = default
    return max(0, min(numeric, 1200))


_FALLBACK_LINE_PAUSE_MS = 120
_FALLBACK_SOFT_PAUSE_MS = 90
_FALLBACK_HARD_PAUSE_MS = 150
_FALLBACK_PARAGRAPH_PAUSE_MS = 190


def fallback_tts_segments(text: str) -> list[dict]:
    text = str(text or "").strip()
    if not text:
        return []
    uses_cjk = bool(_CJK_RE.search(text))
    if not uses_cjk:
        return [{"text": text, "pause_ms": 0, "pause_kind": "none"}]
    segments: list[dict] = []
    current: list[str] = []
    for index, char in enumerate(text):
        current.append(char)
        segment_text = "".join(current).strip()
        if char in "\u3002\uff01\uff1f!?\uff1b;" and segment_text:
            if index + 1 < len(text) and text[index + 1] == "\n":
                pause_kind = "paragraph" if index + 2 < len(text) and text[index + 2] == "\n" else "line"
            else:
                pause_kind = "hard"
            pause_ms = {
                "line": _FALLBACK_LINE_PAUSE_MS,
                "paragraph": _FALLBACK_PARAGRAPH_PAUSE_MS,
            }.get(pause_kind, _FALLBACK_HARD_PAUSE_MS)
            segments.append({"text": segment_text, "pause_ms": pause_ms, "pause_kind": pause_kind})
            current = []
        elif char == "\n" and segment_text:
            pause_kind = "paragraph" if index + 1 < len(text) and text[index + 1] == "\n" else "line"
            pause_ms = _FALLBACK_PARAGRAPH_PAUSE_MS if pause_kind == "paragraph" else _FALLBACK_LINE_PAUSE_MS
            segments.append({"text": segment_text, "pause_ms": pause_ms, "pause_kind": pause_kind})
            current = []
        elif char in "\uff0c,\u3001\uff1a:" and len(segment_text) >= 28:
            segments.append({"text": segment_text, "pause_ms": _FALLBACK_SOFT_PAUSE_MS, "pause_kind": "soft"})
            current = []
    tail = "".join(current).strip()
    if tail:
        segments.append({"text": tail, "pause_ms": 0, "pause_kind": "none"})
    if segments:
        segments[-1]["pause_ms"] = 0
        segments[-1]["pause_kind"] = "none"
    return segments or [{"text": text, "pause_ms": 0, "pause_kind": "none"}]


def request_tts_segments(request: dict) -> list[dict]:
    raw_segments = request.get("text_segments")
    segments: list[dict] = []
    if isinstance(raw_segments, list):
        for item in raw_segments:
            if not isinstance(item, dict):
                continue
            text = normalize_tts_text(item.get("text") or "")
            if not text:
                continue
            segments.append(
                {
                    "text": text,
                    "pause_ms": bounded_pause_ms(item.get("pause_ms"), 0),
                    "pause_kind": str(item.get("pause_kind") or ""),
                }
            )
    if not segments:
        text = request_text(request)
        if text:
            segments = fallback_tts_segments(text)
    if segments:
        segments[-1]["pause_ms"] = 0
        segments[-1]["pause_kind"] = "none"
    return segments


def write_silence_frames(target, frames: int, channels: int, sample_width: int) -> None:
    if frames <= 0:
        return
    target.writeframes(b"\0" * int(frames) * int(channels) * int(sample_width))


_WAV_STREAM_BLOCK_FRAMES = 65536


def copy_wav_frames(source, target, frames: int) -> int:
    remaining = max(0, int(frames))
    frame_size = int(source.getnchannels()) * int(source.getsampwidth())
    if frame_size <= 0:
        raise RuntimeError("Generated WAV segment has an invalid frame size.")
    copied = 0
    while remaining > 0:
        raw = source.readframes(min(remaining, _WAV_STREAM_BLOCK_FRAMES))
        if not raw:
            raise RuntimeError("Generated WAV segment ended before its declared frame count.")
        if len(raw) % frame_size:
            raise RuntimeError("Generated WAV segment contains a partial PCM frame.")
        copied_frames = len(raw) // frame_size
        if copied_frames <= 0 or copied_frames > remaining:
            raise RuntimeError("Generated WAV segment returned an invalid PCM frame block.")
        target.writeframesraw(raw)
        copied += copied_frames
        remaining -= copied_frames
    return copied


def concatenate_wav_segments(segments: list[tuple[Path, int]], output_path: Path) -> dict:
    if not segments:
        raise RuntimeError("No generated WAV segments to concatenate.")
    output_path = Path(output_path)
    total_frames = 0
    pause_frames = 0
    params = None
    with wave.open(str(output_path), "wb") as target:
        for index, (segment_path, pause_ms) in enumerate(segments):
            with wave.open(str(segment_path), "rb") as source:
                current_params = source.getparams()
                if params is None:
                    params = current_params
                    target.setparams(current_params)
                elif (
                    current_params.nchannels != params.nchannels
                    or current_params.sampwidth != params.sampwidth
                    or current_params.framerate != params.framerate
                    or current_params.comptype != params.comptype
                ):
                    raise RuntimeError(f"Generated WAV segment format mismatch: {segment_path}")
                frames = int(source.getnframes())
                total_frames += copy_wav_frames(source, target, frames)
                if index < len(segments) - 1:
                    silence_frames = int(round(params.framerate * bounded_pause_ms(pause_ms) / 1000.0))
                    write_silence_frames(target, silence_frames, params.nchannels, params.sampwidth)
                    total_frames += silence_frames
                    pause_frames += silence_frames
    return {
        "segment_count": len(segments),
        "inserted_pause_seconds": round(pause_frames / float(params.framerate), 3) if params else 0,
        "frames": total_frames,
    }


def _iter_wav_rms(wav_file, channels: int, window: int, hop: int):
    frame_count = int(wav_file.getnframes())
    frame_size = int(channels) * 2
    if frame_size <= 0:
        raise RuntimeError("Generated WAV has an invalid channel count.")
    buffered_samples: list[int] = []
    buffer_start = 0
    next_window_start = 0
    frames_read = 0
    while frames_read < frame_count:
        raw = wav_file.readframes(min(frame_count - frames_read, _WAV_STREAM_BLOCK_FRAMES))
        if not raw:
            raise RuntimeError("Generated WAV ended before its declared frame count.")
        if len(raw) % frame_size:
            raise RuntimeError("Generated WAV contains a partial PCM frame.")
        block_frames = len(raw) // frame_size
        if block_frames <= 0 or block_frames > frame_count - frames_read:
            raise RuntimeError("Generated WAV returned an invalid PCM frame block.")
        pcm = array("h")
        pcm.frombytes(raw)
        if sys.byteorder != "little":
            pcm.byteswap()
        if len(pcm) != block_frames * channels:
            raise RuntimeError("Generated WAV PCM sample count does not match its channel layout.")
        buffered_samples.extend(pcm[::channels] if channels > 1 else pcm)
        frames_read += block_frames

        available_end = buffer_start + len(buffered_samples)
        while next_window_start + window <= available_end:
            local_start = next_window_start - buffer_start
            frame = buffered_samples[local_start : local_start + window]
            yield math.sqrt(sum(sample * sample for sample in frame) / float(len(frame))) / 32768.0
            next_window_start += hop

        discard = next_window_start - buffer_start
        if discard > 0:
            del buffered_samples[:discard]
            buffer_start = next_window_start
    if frames_read != frame_count:
        raise RuntimeError("Generated WAV frame count changed while streaming.")


def detect_wav_silences(path: Path, *, min_duration_seconds: float = 0.18) -> dict:
    path = Path(path)
    with wave.open(str(path), "rb") as wav_file:
        channels = int(wav_file.getnchannels())
        sample_width = int(wav_file.getsampwidth())
        sample_rate = int(wav_file.getframerate())
        frame_count = int(wav_file.getnframes())
        if sample_width != 2 or sample_rate <= 0 or frame_count <= 0:
            return {"count": 0, "long_count": 0, "silences": []}

        window = max(1, int(sample_rate * 0.05))
        hop = max(1, int(sample_rate * 0.025))
        rms_count = ((frame_count - window) // hop) + 1 if frame_count >= window else 0
        if rms_count <= 0:
            return {"count": 0, "long_count": 0, "silences": []}

        quiet_rank_size = int(rms_count * 0.10) + 1
        quiet_values: list[float] = []
        observed_rms = 0
        for rms in _iter_wav_rms(wav_file, channels, window, hop):
            observed_rms += 1
            if len(quiet_values) < quiet_rank_size:
                heapq.heappush(quiet_values, -rms)
            elif rms < -quiet_values[0]:
                heapq.heapreplace(quiet_values, -rms)
        if observed_rms != rms_count or not quiet_values:
            raise RuntimeError("Generated WAV RMS window count is incomplete.")

        quiet_floor = -quiet_values[0]
        threshold = max(0.004, min(0.03, quiet_floor * 2.8 if quiet_floor > 0 else 0.004))
        wav_file.rewind()
        silences: list[dict] = []
        silence_count = 0
        long_count = 0
        start_index = None
        observed_rms = 0

        def finish_silence(end_index: int) -> None:
            nonlocal silence_count, long_count
            duration = (end_index - start_index) * hop / float(sample_rate)
            if duration < min_duration_seconds:
                return
            item = {
                "start": round(start_index * hop / float(sample_rate), 3),
                "end": round(end_index * hop / float(sample_rate), 3),
                "duration": round(duration, 3),
            }
            silence_count += 1
            if item["duration"] >= 0.25:
                long_count += 1
            if len(silences) < 80:
                silences.append(item)

        for index, rms in enumerate(_iter_wav_rms(wav_file, channels, window, hop)):
            observed_rms += 1
            is_silent = rms < threshold
            if is_silent and start_index is None:
                start_index = index
            if not is_silent and start_index is not None:
                finish_silence(index)
                start_index = None
        if observed_rms != rms_count:
            raise RuntimeError("Generated WAV RMS window count changed between streaming passes.")
        if start_index is not None:
            finish_silence(rms_count)

    return {
        "count": silence_count,
        "long_count": long_count,
        "threshold": round(threshold, 5),
        "silences": silences,
    }


def invoke_infer_fast(
    tts,
    voice_path: str,
    text: str,
    output_path: str,
    kwargs: dict,
    max_tokens: int,
    bucket_size: int,
    *,
    audio_prompt_cache_key: str = "",
    shuying_text_segments: list[dict] | None = None,
):
    try:
        parameters = inspect.signature(tts.infer_fast).parameters
    except (TypeError, ValueError):
        parameters = {}
    controls = dict(kwargs)
    if "max_text_tokens_per_segment" in parameters:
        controls["max_text_tokens_per_segment"] = max_tokens
    else:
        controls["max_text_tokens_per_sentence"] = max_tokens
    if "segments_bucket_max_size" in parameters:
        controls["segments_bucket_max_size"] = bucket_size
    else:
        controls["sentences_bucket_max_size"] = bucket_size
    if audio_prompt_cache_key and "shuying_audio_prompt_cache_key" in parameters:
        controls["shuying_audio_prompt_cache_key"] = audio_prompt_cache_key
    if shuying_text_segments is not None:
        controls["shuying_text_segments"] = shuying_text_segments
    return tts.infer_fast(
        voice_path,
        text,
        output_path,
        verbose=False,
        **controls,
    )


def infer_segmented_audio(
    tts,
    voice_path: Path,
    segments: list[dict],
    output_path: Path,
    job_dir: Path,
    job_id: str,
    kwargs: dict,
    max_tokens: int,
    bucket_size: int,
    audio_prompt_cache_key: str = "",
) -> dict:
    try:
        infer_parameters = inspect.signature(tts.infer_fast).parameters
    except (TypeError, ValueError) as error:
        raise RuntimeError("Unable to verify IndexTTS segmented batch support.") from error
    if "shuying_text_segments" not in infer_parameters:
        raise RuntimeError(
            "The bundled IndexTTS runtime does not support complete segmented batching. "
            "Update the bundled voice runtime before generating multi-segment audio."
        )

    generated_segments: list[tuple[Path, int]] = []
    temporary_paths: list[Path] = []
    total = len(segments)
    device = str(getattr(tts, "device", "") or "").strip().lower()
    is_cpu = not device or device == "cpu" or device.startswith("cpu:")
    window_size = 1 if is_cpu else max(1, int(bucket_size))
    planned_pause_ms = sum(bounded_pause_ms(item.get("pause_ms"), 0) for item in segments)
    Path(job_dir).mkdir(parents=True, exist_ok=True)
    try:
        for batch_index, start in enumerate(range(0, total, window_size), start=1):
            end = min(total, start + window_size)
            batch_segments = [
                {
                    "text": str(item.get("text") or ""),
                    "pause_ms": bounded_pause_ms(item.get("pause_ms"), 0),
                }
                for item in segments[start:end]
            ]
            batch_path = Path(job_dir) / f"segment_batch_{batch_index:04d}_{uuid.uuid4().hex[:8]}.wav"
            temporary_paths.append(batch_path)
            emit_event(
                {
                    "type": "status",
                    "job_id": job_id,
                    "message": f"正在批量生成第 {start + 1}-{end}/{total} 段配音",
                    "segment_index": start + 1,
                    "segment_end_index": end,
                    "segment_count": total,
                    "batch_index": batch_index,
                }
            )
            result_path = invoke_infer_fast(
                tts,
                str(voice_path),
                "".join(item["text"] for item in batch_segments),
                str(batch_path),
                kwargs,
                max_tokens,
                bucket_size,
                audio_prompt_cache_key=audio_prompt_cache_key,
                shuying_text_segments=batch_segments,
            )
            if str(result_path or "") and Path(str(result_path)).resolve() != batch_path.resolve():
                candidate = Path(str(result_path)).expanduser().resolve()
                if candidate.is_file():
                    shutil.copy2(candidate, batch_path)
            validate_wav(batch_path)
            # The runtime writes every planned pause, including pauses at
            # window boundaries. Outer concatenation must therefore add none.
            generated_segments.append((batch_path, 0))
            emit_event(
                {
                    "type": "status",
                    "job_id": job_id,
                    "message": f"已完成第 {end}/{total} 段配音",
                    "segment_index": end,
                    "segment_count": total,
                    "completed_segment_count": end,
                    "batch_index": batch_index,
                }
            )
        result = concatenate_wav_segments(generated_segments, output_path)
        result.update(
            {
                "segment_count": total,
                "batch_count": len(generated_segments),
                "inserted_pause_seconds": round(planned_pause_ms / 1000.0, 3),
            }
        )
        return result
    finally:
        remove_reference_work_files(tuple(temporary_paths))


def int_request(request: dict, key: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(float(request.get(key, os.environ.get(f"SHUYING_INDEXTTS1_{key.upper()}", default))))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def float_request(request: dict, key: str, default: float, minimum: float, maximum: float) -> float:
    try:
        value = float(request.get(key, os.environ.get(f"SHUYING_INDEXTTS1_{key.upper()}", default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def bool_request(request: dict, key: str, default: bool) -> bool:
    value = request.get(key, os.environ.get(f"SHUYING_INDEXTTS1_{key.upper()}", default))
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() not in {"0", "false", "no", "off", "none", ""}


def generation_options(request: dict, device_plan: dict | None = None) -> tuple[dict, int, int]:
    explicit_max_mel_tokens = request.get("max_mel_tokens")
    if explicit_max_mel_tokens is not None:
        try:
            requested_max_mel_tokens = float(explicit_max_mel_tokens)
        except (TypeError, ValueError):
            requested_max_mel_tokens = None
        if requested_max_mel_tokens is not None and requested_max_mel_tokens > 800:
            raise ValueError("max_mel_tokens cannot exceed the IndexTTS model limit of 800.")
    num_beams = int_request(request, "num_beams", 1, 1, 10)
    kwargs = {
        "do_sample": bool_request(request, "do_sample", True),
        "top_p": float_request(request, "top_p", 0.85, 0.0, 1.0),
        "top_k": int_request(request, "top_k", 40, 0, 100),
        "temperature": float_request(request, "temperature", 0.95, 0.1, 2.0),
        "length_penalty": float_request(request, "length_penalty", 0.0, -2.0, 2.0),
        "num_beams": num_beams,
        "repetition_penalty": float_request(request, "repetition_penalty", 9.0, 0.1, 20.0),
        "max_mel_tokens": int_request(request, "max_mel_tokens", 600, 50, 800),
    }
    max_tokens = int_request(request, "max_text_tokens_per_sentence", 64, 20, 240)
    requested_bucket_size = int_request(request, "sentences_bucket_max_size", 2, 1, 4)
    plan = dict(device_plan or {})
    planned_device = str(plan.get("device") or "cpu").strip().lower()
    if not planned_device.startswith("cuda"):
        # CPU inference stays serial. This avoids multiplying RAM pressure and
        # keeps injected/fake TTS instances conservative when no plan exists.
        bucket_size = 1
    else:
        capacity = max(0, int(plan.get("capacity") or 0))
        parameter_cost = (
            num_beams * (32 + max_tokens + kwargs["max_mel_tokens"])
            / float(32 + 80 + 600)
        )
        safe_bucket_size = math.floor(capacity / parameter_cost) if parameter_cost > 0 else 0
        if safe_bucket_size < 1:
            force_label = "Forced CUDA" if plan.get("forced_cuda") else "The selected CUDA tier"
            raise RuntimeError(
                f"{force_label} cannot safely run this IndexTTS request: "
                f"capacity={capacity}, parameter_cost={parameter_cost:.2f}. "
                "Reduce beam/token limits or use CPU before starting the model."
            )
        bucket_size = min(requested_bucket_size, safe_bucket_size)
    return kwargs, max_tokens, bucket_size


def run_request(request: dict, tts=None) -> dict:
    started = time.perf_counter()
    output_path = Path(str(request.get("output_path") or "")).expanduser().resolve()
    if output_path.suffix.lower() != ".wav":
        raise ValueError("IndexTTS 1.5 output path must be a WAV file.")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    voice_path = Path(str(request.get("voice_path") or "")).expanduser().resolve()
    if not voice_path.is_file():
        raise FileNotFoundError("Missing reference voice audio for IndexTTS 1.5.")
    segments = request_tts_segments(request)
    text = "".join(str(item.get("text") or "") for item in segments).strip() or request_text(request)
    if not text or not segments:
        raise ValueError("Text is empty; cannot generate cloned voice.")

    job_id = str(request.get("job_id") or uuid.uuid4().hex)
    job_dir = Path(str(request.get("job_dir") or output_path.parent))
    expected_partial_output = staged_output_path(output_path, job_id, job_dir=job_dir)
    configured_partial_output = str(request.get("staged_output_path") or "").strip()
    if configured_partial_output:
        partial_output = Path(configured_partial_output).expanduser().resolve()
        if partial_output != expected_partial_output.resolve():
            raise RuntimeError("IndexTTS 1.5 staged output path does not match this job.")
    else:
        partial_output = expected_partial_output
    inference_voice_path = voice_path
    reference_cleanup_paths: list[Path] = []
    keep_partial = False
    try:
        inference_voice_path, reference_cleanup_paths = normalize_reference_audio(
            voice_path,
            job_dir,
            job_id,
            str(request.get("ffmpeg_path") or ""),
        )
        if tts is None:
            tts = build_tts()
        device_plan = getattr(tts, "shuying_device_plan", None)
        kwargs, max_tokens, bucket_size = generation_options(request, device_plan=device_plan)
        voice_cache_key = str(request.get("voice_cache_key") or "").strip()
        emit_event({"type": "status", "job_id": job_id, "message": "正在使用 IndexTTS 1.5 快速生成"})
        inference_started = time.perf_counter()
        segment_info = {
            "segment_count": 1,
            "inserted_pause_seconds": 0,
        }
        if len(segments) > 1:
            segment_info = infer_segmented_audio(
                tts,
                inference_voice_path,
                segments,
                partial_output,
                job_dir,
                job_id,
                kwargs,
                max_tokens,
                bucket_size,
                voice_cache_key,
            )
            result_path = str(partial_output)
        else:
            result_path = invoke_infer_fast(
                tts,
                str(inference_voice_path),
                text,
                str(partial_output),
                kwargs,
                max_tokens,
                bucket_size,
                audio_prompt_cache_key=voice_cache_key,
            )
        emit_event({
            "type": "status",
            "job_id": job_id,
            "message": f"IndexTTS 1.5 推理完成，用时 {time.perf_counter() - inference_started:.2f} 秒",
        })
        if str(result_path or "") and Path(str(result_path)).resolve() != partial_output.resolve():
            candidate = Path(str(result_path)).expanduser().resolve()
            if candidate.is_file():
                shutil.copy2(candidate, partial_output)
        info = validate_wav(partial_output)
        parent_commit = bool(request.get("parent_commit"))
        if parent_commit:
            keep_partial = True
        try:
            postprocess_audio(partial_output, str(request.get("ffmpeg_path") or ""), request.get("speed", 50))
        except Exception as error:
            emit_event({
                "type": "status",
                "job_id": job_id,
                "message": f"IndexTTS 1.5 postprocess skipped; generated WAV was kept: {error}",
            })
        info = validate_wav(partial_output)
        try:
            silence_info = detect_wav_silences(partial_output)
        except Exception as error:
            emit_event({
                "type": "status",
                "job_id": job_id,
                "message": f"IndexTTS 1.5 silence scan skipped: {error}",
            })
            silence_info = {"count": 0, "long_count": 0}
        if not parent_commit:
            partial_output.replace(output_path)
        output_for_size = partial_output if parent_commit else output_path
        result = {
            "ok": True,
            "engine": "indextts1",
            "model": "IndexTTS 1.5",
            "job_id": job_id,
            "output_path": str(output_path),
            "elapsed_seconds": round(time.perf_counter() - started, 2),
            "size": output_for_size.stat().st_size,
            "tts_segments": int(segment_info.get("segment_count", len(segments))),
            "inserted_pause_seconds": float(segment_info.get("inserted_pause_seconds", 0) or 0),
            "detected_pause_count": int(silence_info.get("count", 0) or 0),
            "detected_long_pause_count": int(silence_info.get("long_count", 0) or 0),
            **info,
        }
        if parent_commit:
            result["staged_output_path"] = str(partial_output)
        return result
    finally:
        remove_reference_work_files(reference_cleanup_paths)
        if not keep_partial:
            remove_reference_work_files((partial_output,))


def parent_process_is_alive(parent_pid: int) -> bool:
    try:
        parent_pid = int(parent_pid or 0)
    except (TypeError, ValueError):
        return False
    if parent_pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            open_process = kernel32.OpenProcess
            open_process.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
            open_process.restype = wintypes.HANDLE
            wait_for_single_object = kernel32.WaitForSingleObject
            wait_for_single_object.argtypes = (wintypes.HANDLE, wintypes.DWORD)
            wait_for_single_object.restype = wintypes.DWORD
            close_handle = kernel32.CloseHandle
            close_handle.argtypes = (wintypes.HANDLE,)
            close_handle.restype = wintypes.BOOL

            # SYNCHRONIZE is enough to wait on a process handle.  Customer
            # endpoint security can still deny this query even though the
            # parent is healthy; an inconclusive probe must never terminate an
            # active model process.
            ctypes.set_last_error(0)
            handle = open_process(0x00100000, False, parent_pid)
            if not handle:
                # ERROR_INVALID_PARAMETER is the documented result for a PID
                # that no longer exists.  Access denied and other transient
                # failures mean "unknown", which is deliberately treated as
                # alive.  Normal bridge shutdown and stale-daemon cleanup still
                # provide deterministic process cleanup.
                return ctypes.get_last_error() != 87
            try:
                wait_result = int(wait_for_single_object(handle, 0))
                if wait_result == 0x00000000:  # WAIT_OBJECT_0: process exited.
                    return False
                if wait_result == 0x00000102:  # WAIT_TIMEOUT: process alive.
                    return True
                # WAIT_FAILED or an unknown result is also inconclusive.  Fail
                # open so a permissions/handle-width issue cannot silently kill
                # voice cloning immediately after the user clicks Start.
                return True
            finally:
                close_handle(handle)
        except (AttributeError, OSError):
            # A liveness probe is only a cleanup aid.  Failing it closed caused
            # healthy customer processes to be killed by both watchdogs.
            return True
    try:
        os.kill(parent_pid, 0)
        return True
    except OSError:
        return False


def start_parent_watchdog(parent_pid: int) -> None:
    if int(parent_pid or 0) <= 0:
        return

    def watch_parent() -> None:
        while True:
            time.sleep(1.0)
            if not parent_process_is_alive(parent_pid):
                os._exit(0)

    threading.Thread(target=watch_parent, name="shuying-indextts1-parent-watchdog", daemon=True).start()


def terminate_process_by_pid(process_pid: int) -> None:
    try:
        process_pid = int(process_pid or 0)
    except (TypeError, ValueError):
        return
    if process_pid <= 0:
        return
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            open_process = kernel32.OpenProcess
            open_process.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
            open_process.restype = wintypes.HANDLE
            terminate_process = kernel32.TerminateProcess
            terminate_process.argtypes = (wintypes.HANDLE, wintypes.UINT)
            terminate_process.restype = wintypes.BOOL
            close_handle = kernel32.CloseHandle
            close_handle.argtypes = (wintypes.HANDLE,)
            close_handle.restype = wintypes.BOOL
            handle = open_process(0x0001, False, process_pid)
            if not handle:
                return
            try:
                terminate_process(handle, 1)
            finally:
                close_handle(handle)
            return
        except (AttributeError, OSError):
            return
    try:
        os.kill(process_pid, 15)
    except OSError:
        pass


def watchdog_main(parent_pid: int, tts_pid: int) -> int:
    while parent_process_is_alive(tts_pid):
        if not parent_process_is_alive(parent_pid):
            terminate_process_by_pid(tts_pid)
            return 0
        time.sleep(0.5)
    return 0


def daemon_file_loop(daemon_dir: Path, tts) -> int:
    jobs_dir = daemon_dir / "jobs"
    results_dir = daemon_dir / "results"
    jobs_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)
    stop_flag = daemon_dir / "stop.flag"
    while True:
        if stop_flag.exists():
            emit_event({"type": "stopped", "message": "IndexTTS 1.5 后端已停止"})
            return 0
        jobs_dir.mkdir(parents=True, exist_ok=True)
        results_dir.mkdir(parents=True, exist_ok=True)
        try:
            jobs = sorted(jobs_dir.glob("*.json"), key=lambda path: path.stat().st_mtime)
        except OSError:
            time.sleep(0.1)
            continue
        if not jobs:
            time.sleep(0.1)
            continue
        for request_path in jobs:
            job_id = request_path.stem
            claimed_path = request_path.with_suffix(".running")
            try:
                try:
                    request_path.replace(claimed_path)
                except (FileNotFoundError, OSError):
                    continue
                request = read_json(claimed_path)
                job_id = str(request.get("job_id") or job_id)
                emit_event({"type": "status", "job_id": job_id, "message": "已收到任务，正在生成"})
                result = run_request(request, tts=tts)
                result.update({"ok": True, "type": "done", "job_id": job_id})
                write_json_atomic(results_dir / f"{job_id}.json", result)
                emit_event(result)
                emit_event({"type": "idle", "message": "IndexTTS 1.5 已预热，可直接生成"})
            except Exception as error:
                result = {
                    "ok": False,
                    "type": "error",
                    "job_id": job_id,
                    "engine": "indextts1",
                    "error": str(error),
                    "message": str(error),
                    "traceback": traceback.format_exc(),
                }
                write_json_atomic(results_dir / f"{job_id}.json", result)
                emit_event(result)
            finally:
                for stale_path in (request_path, claimed_path):
                    try:
                        stale_path.unlink()
                    except OSError:
                        pass


def daemon_main(daemon_dir_arg: str = "", parent_pid: int = 0) -> int:
    daemon_dir = Path(daemon_dir_arg) if daemon_dir_arg else None
    start_parent_watchdog(parent_pid)
    identity = {"pid": os.getpid(), "parent_pid": int(parent_pid or 0), "engine": "indextts1"}
    try:
        emit_event({"type": "status", "message": "正在后台预热 IndexTTS 1.5 模型", **identity})
        tts = build_tts()
        ready = {"type": "ready", "message": "IndexTTS 1.5 已预热，后续生成会直接复用模型", **identity}
        emit_event(ready)
        if daemon_dir:
            daemon_dir.mkdir(parents=True, exist_ok=True)
            write_json_atomic(daemon_dir / "ready.json", ready)
            write_json_atomic(daemon_dir / "state.json", ready)
    except Exception as error:
        fatal = {
            "type": "fatal",
            "message": str(error),
            "traceback": traceback.format_exc(),
            **identity,
        }
        if daemon_dir:
            daemon_dir.mkdir(parents=True, exist_ok=True)
            write_json_atomic(daemon_dir / "fatal.json", fatal)
            write_json_atomic(daemon_dir / "state.json", fatal)
        emit_event(fatal)
        return 1
    if daemon_dir:
        return daemon_file_loop(daemon_dir, tts)
    return 0


def main() -> int:
    if len(sys.argv) >= 4 and sys.argv[1] == "--watchdog":
        try:
            return watchdog_main(int(sys.argv[2]), int(sys.argv[3]))
        except (TypeError, ValueError):
            return 2
    if len(sys.argv) >= 2 and sys.argv[1] == "--daemon":
        daemon_dir_arg = sys.argv[2] if len(sys.argv) >= 3 else ""
        parent_pid = 0
        if "--parent-pid" in sys.argv:
            try:
                parent_pid = int(sys.argv[sys.argv.index("--parent-pid") + 1])
            except (IndexError, TypeError, ValueError):
                parent_pid = 0
        return daemon_main(daemon_dir_arg, parent_pid=parent_pid)
    if len(sys.argv) != 3:
        print("usage: indextts1_runner.py request.json result.json", file=sys.stderr)
        return 2
    request_path = Path(sys.argv[1])
    result_path = Path(sys.argv[2])
    try:
        request = read_json(request_path)
        request.setdefault("job_dir", str(request_path.parent))
        tts = build_tts()
        result = run_request(request, tts=tts)
        write_json_atomic(result_path, result)
        emit(f"生成完成：{result['output_path']}")
        return 0
    except Exception as error:
        result = {
            "ok": False,
            "engine": "indextts1",
            "error": str(error),
            "traceback": traceback.format_exc(),
        }
        try:
            write_json_atomic(result_path, result)
        except Exception:
            pass
        print(result["traceback"], file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
