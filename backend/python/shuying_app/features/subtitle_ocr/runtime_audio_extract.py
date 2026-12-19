# -*- coding: utf-8 -*-
"""Subtitle OCR audio transcript extraction flow."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from shuying_app.workers.asr_runtime import estimate_asr_expected_seconds
from shuying_app.workers.media_runtime_asr import (
    build_whisper_cpp_transcribe_command,
    get_asr_command_device,
    get_whisper_cpp_backend,
    is_fast_asr_command,
    is_funasr_command,
)

from .ffmpeg_input_path import ffmpeg_safe_input_path
from . import runtime_audio_config as cfg
from .runtime_audio_config import (
    describe_asr_command_backend,
    get_asr_command_model,
    get_asr_model_identity,
    get_asr_model_label,
    get_ffmpeg_path,
    get_ffmpeg_worker_threads,
    get_whisper_cpp_executable,
    get_whisper_model_path,
)
from .runtime_audio_cache import (
    build_subtitle_asr_decode_contract,
    build_subtitle_asr_evidence_cache_signature,
    load_subtitle_asr_evidence_cache,
    save_subtitle_asr_evidence_cache,
)
from .runtime_audio_focus import remap_subtitle_audio_focus_segments
from .subtitle_asr_inflight import get_subtitle_asr_inflight_registry


SUBTITLE_ASR_EVIDENCE_BEST_OF = 2
SUBTITLE_ASR_EVIDENCE_BEAM_SIZE = 2
SUBTITLE_ASR_EVIDENCE_PROCESS_MIN_TIMEOUT_SECONDS = 20.0
SUBTITLE_ASR_EVIDENCE_PROCESS_MAX_TIMEOUT_SECONDS = 90.0
SUBTITLE_ASR_FULL_PROCESS_MIN_TIMEOUT_SECONDS = 60.0
SUBTITLE_ASR_FULL_PROCESS_MAX_TIMEOUT_SECONDS = 180.0


def reported_asr_device(output, command, backend_label=""):
    matches = re.findall(
        r"(?:funasr|fast_asr): completed(?: faster-whisper)? device=([^\s]+)",
        str(output or ""),
        flags=re.IGNORECASE,
    )
    if matches:
        return str(matches[-1]).strip().lower()
    command_device = get_asr_command_device(command)
    if command_device and command_device != "auto":
        return command_device
    label = str(backend_label or "").casefold()
    if "cpu" in label:
        return "cpu"
    if "cuda" in label:
        return "cuda"
    if "vulkan" in label:
        return "vulkan"
    if "openvino" in label:
        return "openvino"
    if "gpu" in label:
        return "gpu"
    return command_device


def asr_cuda_device_identity(command):
    parts = [str(part) for part in (command or [])]
    values = {}
    for flag, key in (
        ("--cuda-visible-device", "uuid"),
        ("--cuda-device-index", "index"),
        ("--cuda-device-name", "name"),
    ):
        try:
            values[key] = parts[parts.index(flag) + 1]
        except (ValueError, IndexError):
            values[key] = ""
    return values


def require_subtitle_asr_device(command, device="cuda"):
    parts = [str(part) for part in (command or [])]
    requested = str(device or "cuda").strip().lower()
    if requested not in {"cuda", "vulkan", "cpu"}:
        raise RuntimeError(f"unsupported subtitle ASR device: {requested}")
    runner_command = is_funasr_command(parts) or is_fast_asr_command(parts)
    if runner_command and "--device" in parts:
        device_index = parts.index("--device") + 1
        if device_index >= len(parts):
            raise RuntimeError("ASR runner is missing its hardware device value")
        parts[device_index] = requested
    if requested == "vulkan":
        if runner_command or get_whisper_cpp_backend(parts[0] if parts else None) != "vulkan":
            raise RuntimeError("subtitle ASR requires the packaged whisper.cpp Vulkan backend")
        if any(flag in parts for flag in ("-ng", "--no-gpu")):
            raise RuntimeError("subtitle ASR selected a CPU-only command while Vulkan acceleration is required")
        return parts
    if requested == "cpu" and not any(flag in parts for flag in ("-ng", "--no-gpu")) and not runner_command:
        parts.append("-ng")
    if requested == "cuda" and any(flag in parts for flag in ("-ng", "--no-gpu")):
        raise RuntimeError("subtitle ASR selected a CPU-only command while hardware acceleration is required")
    if requested == "cuda" and not runner_command and get_whisper_cpp_backend(parts[0] if parts else None) != "cuda":
        raise RuntimeError("subtitle ASR requires a CUDA-capable backend")
    return parts


def require_accelerated_subtitle_asr_command(command):
    return require_subtitle_asr_device(command, "cuda")


def require_locked_subtitle_cuda_identity(command, *, uuid="", index=None, name=""):
    identity = asr_cuda_device_identity(command)
    expected_uuid = str(uuid or "").strip()
    if not expected_uuid or identity.get("uuid", "").casefold() != expected_uuid.casefold():
        raise RuntimeError(
            f"ASR CUDA device identity drifted: locked={expected_uuid or 'missing'} "
            f"command={identity.get('uuid') or 'missing'}"
        )
    if index is not None and str(identity.get("index") or "") != str(index):
        raise RuntimeError("ASR CUDA device index drifted after task lock")
    if name and str(identity.get("name") or "") != str(name):
        raise RuntimeError("ASR CUDA device name drifted after task lock")
    return identity


def subtitle_asr_device_matches(required_device, actual_device):
    required = str(required_device or "").strip().lower()
    actual = str(actual_device or "").strip().lower()
    if required == "cpu":
        return actual == "cpu"
    if required == "cuda":
        return actual.startswith("cuda")
    if required == "vulkan":
        return actual.startswith("vulkan")
    return False


def build_required_subtitle_asr_command(
    whisper_exe,
    whisper_model,
    wav_path,
    output_base,
    *,
    required_device,
    with_timestamps=True,
):
    requested = str(required_device or "").strip().lower()
    command = build_whisper_cpp_transcribe_command(
        whisper_exe,
        whisper_model,
        wav_path,
        output_base,
        with_timestamps=with_timestamps,
        prefer_funasr=requested != "vulkan",
        prefer_fast=requested != "vulkan",
        prefer_gpu=requested != "cpu",
    )
    return require_subtitle_asr_device(command, requested)


def _coerce_env_timeout(name, default_value, minimum, maximum):
    raw = str(os.environ.get(name, "") or "").strip()
    if not raw:
        return float(default_value)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return float(default_value)
    return max(float(minimum), min(float(maximum), value))


def _positive_seconds(value):
    try:
        return max(float(value or 0.0), 0.0)
    except (TypeError, ValueError):
        return 0.0


def subtitle_asr_evidence_extract_timeout_seconds(expected_seconds, audio_seconds):
    expected = _positive_seconds(expected_seconds)
    duration = _positive_seconds(audio_seconds)
    planned = max(15.0, expected * 2.0, duration / 12.0 + 12.0)
    return _coerce_env_timeout(
        "SHUYING_SUBTITLE_ASR_EVIDENCE_EXTRACT_TIMEOUT_SECONDS",
        min(75.0, planned),
        10.0,
        180.0,
    )


def subtitle_asr_evidence_process_timeout_seconds(expected_seconds, audio_seconds):
    expected = _positive_seconds(expected_seconds)
    duration = _positive_seconds(audio_seconds)
    planned = max(
        SUBTITLE_ASR_EVIDENCE_PROCESS_MIN_TIMEOUT_SECONDS,
        expected * 1.35,
        duration * 0.5 + 20.0,
    )
    return _coerce_env_timeout(
        "SHUYING_SUBTITLE_ASR_EVIDENCE_PROCESS_TIMEOUT_SECONDS",
        min(SUBTITLE_ASR_EVIDENCE_PROCESS_MAX_TIMEOUT_SECONDS, planned),
        10.0,
        600.0,
    )


def subtitle_asr_full_process_timeout_seconds(expected_seconds, audio_seconds):
    expected = _positive_seconds(expected_seconds)
    duration = _positive_seconds(audio_seconds)
    planned = max(
        SUBTITLE_ASR_FULL_PROCESS_MIN_TIMEOUT_SECONDS,
        expected * 1.2,
        duration * 0.75 + 45.0,
    )
    return _coerce_env_timeout(
        "SHUYING_SUBTITLE_ASR_FULL_PROCESS_TIMEOUT_SECONDS",
        min(SUBTITLE_ASR_FULL_PROCESS_MAX_TIMEOUT_SECONDS, planned),
        30.0,
        1800.0,
    )


def with_subtitle_asr_evidence_decode_options(command, enabled=False):
    """Use the benchmarked fast decode profile only for OCR correction evidence."""

    result = [str(part) for part in (command or [])]
    if not enabled:
        return result
    command_text = " ".join(result).casefold()
    if "--shuying-funasr-runner" in result or "funasr_runner.py" in command_text:
        # FunASR does not expose whisper beam/best-of flags.  Appending them
        # makes argparse reject the otherwise fast native backend.
        return result
    if "faster_whisper_runner.py" in command_text:
        # An instruction-style initial prompt is valuable for a user-facing
        # transcript, but the focused evidence decode has previously emitted
        # the prompt verbatim instead of the short audio slice.  Evidence is
        # accepted only after it agrees with OCR/visual data, so remove this
        # non-audio bias here rather than treating its echoed text as speech.
        without_prompt = []
        index = 0
        while index < len(result):
            if result[index] == "--prompt":
                index += 2
                continue
            without_prompt.append(result[index])
            index += 1
        result = without_prompt
    for flag, value in (
        ("-bo", SUBTITLE_ASR_EVIDENCE_BEST_OF),
        ("-bs", SUBTITLE_ASR_EVIDENCE_BEAM_SIZE),
    ):
        try:
            index = result.index(flag)
            result[index + 1] = str(value)
        except (ValueError, IndexError):
            result.extend([flag, str(value)])
    return result


def extract_subtitle_audio_transcript(self, video_path):
    video_path = str(video_path or "").strip()
    if not video_path or not Path(video_path).exists():
        raise RuntimeError("未找到可用于音频对照的视频")
    whisper_exe = get_whisper_cpp_executable()
    whisper_model = get_whisper_model_path()
    ffmpeg = get_ffmpeg_path()
    if not whisper_exe or not whisper_model:
        raise RuntimeError("未配置 Whisper 语音识别资源")
    if not ffmpeg:
        raise RuntimeError("未找到 ffmpeg，无法提取音频")

    asr_model = get_asr_model_identity(whisper_model)
    requested_asr_model = asr_model
    asr_model_name = get_asr_model_label(asr_model)
    required_device = str(getattr(self, "subtitle_asr_device", "cuda") or "cuda").strip().lower()
    evidence_decode_mode = bool(getattr(self, "subtitle_asr_evidence_mode", False))
    asr_timeout_override = None
    raw_asr_timeout_override = getattr(self, "subtitle_asr_timeout_seconds", None)
    if raw_asr_timeout_override not in (None, ""):
        try:
            asr_timeout_override = max(float(raw_asr_timeout_override), 1.0)
        except (TypeError, ValueError):
            asr_timeout_override = None
    video_duration = max(float(getattr(self, "video_duration_seconds", 0.0) or 0.0), 0.0)
    focus_filter, focus_info = self.build_subtitle_audio_focus_filter(video_duration)
    planned_decode_contract: dict[str, object] = {}
    planned_full_video_decode_contract: dict[str, object] = {}
    planned_best_of = None
    planned_beam_size = None
    focus_signature = ""
    if focus_filter and focus_info:
        focus_signature = ";".join(
            f"{float(item.get('source_start', 0.0) or 0.0):.2f}-{float(item.get('source_end', 0.0) or 0.0):.2f}"
            for item in focus_info.get("timeline", [])
            if isinstance(item, dict)
            )
    persistent_cache_key = ""
    persistent_cache_signature = {}

    def return_cached_result(cached_result, *, cache_scope="exact"):
        transcript, cached_info = cached_result
        cached_info = dict(cached_info or {})
        cached_info["cache_scope"] = cache_scope
        cached_info["cache"] = True
        cached_count = int(cached_info.get("line_count", 0) or 0)
        try:
            self.schedule_subtitle_status_from_worker(f"已复用音频对白转写，共 {cached_count} 行", 0.94)
        except Exception:
            pass
        return transcript, cached_info

    def cached_result_uses_required_device(cached_result):
        if not isinstance(cached_result, (list, tuple)) or len(cached_result) < 2:
            return False
        cached_info = cached_result[1] if isinstance(cached_result[1], dict) else {}
        return subtitle_asr_device_matches(required_device, cached_info.get("hardware_device"))

    try:
        video_stat = Path(video_path).stat()
        cache_key = (
            str(Path(video_path).resolve()),
            int(getattr(video_stat, "st_mtime_ns", int(video_stat.st_mtime * 1_000_000_000))),
            int(video_stat.st_size),
            str(asr_model),
            focus_signature,
            cfg.WHISPER_CHINESE_PROMPT,
            "ocr_correction_evidence" if evidence_decode_mode else "full_transcript",
            SUBTITLE_ASR_EVIDENCE_BEST_OF if evidence_decode_mode else None,
            SUBTITLE_ASR_EVIDENCE_BEAM_SIZE if evidence_decode_mode else None,
            required_device,
        )
        cached = getattr(self, "subtitle_audio_transcript_cache", {}).get(cache_key)
        if cached and cached_result_uses_required_device(cached):
            return return_cached_result(cached, cache_scope="memory")
    except OSError:
        cache_key = None

    # A complete transcript from the same model is a strict superset of a
    # focused correction request.  Check this lightweight cache before the
    # hardware-aware command planner, so a hit does not pay another GPU probe.
    full_cache_loader = getattr(self, "load_video_copywriting_audio_cache", None)
    if callable(full_cache_loader):
        try:
            cached_full = full_cache_loader(video_path, video_duration, requested_asr_model)
        except Exception:
            cached_full = None
        if cached_full:
            cached_segments, cached_info, _cached_path = cached_full
            cached_segments = list(cached_segments or [])
            cached_transcript = self.build_plain_audio_transcript(cached_segments)
            if cached_transcript and cached_segments and subtitle_asr_device_matches(
                required_device,
                (cached_info or {}).get("hardware_device") if isinstance(cached_info, dict) else "",
            ):
                cached_payload = (
                    cached_transcript,
                    {
                        **dict(cached_info or {}),
                        "enabled": True,
                        "segments": cached_segments,
                        "line_count": len(cached_segments),
                        "model": get_asr_model_label(requested_asr_model),
                        "full_evidence_reused": True,
                    },
                )
                if cache_key:
                    getattr(self, "subtitle_audio_transcript_cache", {})[cache_key] = cached_payload
                return return_cached_result(cached_payload, cache_scope="full_video_evidence")

    if evidence_decode_mode:
        try:
            planned_command = build_required_subtitle_asr_command(
                whisper_exe,
                whisper_model,
                "<subtitle-asr-audio>",
                "<subtitle-asr-output>",
                required_device=required_device,
                with_timestamps=True,
            )
            planned_command = with_subtitle_asr_evidence_decode_options(
                planned_command,
                evidence_decode_mode,
            )
            planned_command_text = " ".join(str(part) for part in planned_command).casefold()
            planned_supports_search = not (
                "--shuying-funasr-runner" in planned_command
                or "funasr_runner.py" in planned_command_text
            )
            if planned_supports_search:
                planned_best_of = SUBTITLE_ASR_EVIDENCE_BEST_OF
                planned_beam_size = SUBTITLE_ASR_EVIDENCE_BEAM_SIZE
            planned_decode_contract = build_subtitle_asr_decode_contract(
                planned_command,
                evidence_decode_mode=True,
                best_of=planned_best_of,
                beam_size=planned_beam_size,
                audio_filter=focus_filter,
            )
            planned_full_video_decode_contract = build_subtitle_asr_decode_contract(
                planned_command,
                evidence_decode_mode=True,
                best_of=planned_best_of,
                beam_size=planned_beam_size,
                audio_filter="",
            )
        except Exception:
            # An incomplete decode description must never be used as a
            # persistent cache identity.  ASR itself can still proceed through
            # its normal fallback planner below.
            planned_decode_contract = {}
        if planned_decode_contract:
            persistent_cache_key, persistent_cache_signature = build_subtitle_asr_evidence_cache_signature(
                video_path,
                model_path=requested_asr_model,
                focus_info=focus_info,
                prompt=cfg.WHISPER_CHINESE_PROMPT,
                evidence_decode_mode=True,
                best_of=planned_best_of,
                beam_size=planned_beam_size,
                decode_contract=planned_decode_contract,
            )

    if persistent_cache_key:
        cached = load_subtitle_asr_evidence_cache(
            persistent_cache_key,
            persistent_cache_signature,
        )
        if cached and cached_result_uses_required_device(cached):
            if cache_key:
                getattr(self, "subtitle_audio_transcript_cache", {})[cache_key] = cached
            return return_cached_result(cached, cache_scope="focused_evidence")
        if focus_info:
            full_evidence_key, full_evidence_signature = build_subtitle_asr_evidence_cache_signature(
                video_path,
                model_path=requested_asr_model,
                focus_info={},
                prompt=cfg.WHISPER_CHINESE_PROMPT,
                evidence_decode_mode=True,
                best_of=planned_best_of,
                beam_size=planned_beam_size,
                decode_contract=planned_full_video_decode_contract,
            )
            cached = load_subtitle_asr_evidence_cache(
                full_evidence_key,
                full_evidence_signature,
            )
            if cached and cached_result_uses_required_device(cached):
                if cache_key:
                    getattr(self, "subtitle_audio_transcript_cache", {})[cache_key] = cached
                return return_cached_result(cached, cache_scope="persistent_full_video_evidence")

    # The completed-result caches above intentionally remain the source of
    # truth.  They cannot however prevent two runners from starting the same
    # expensive decode in the small interval before either one finishes.  Join
    # only exact in-progress requests, keyed by the same media/model/focus
    # contract already used for the memory cache.
    inflight_lease = None
    if cache_key:
        inflight_lease = get_subtitle_asr_inflight_registry().acquire(cache_key)
        if not inflight_lease.is_producer:
            try:
                inflight_result = inflight_lease.wait()
                if not cached_result_uses_required_device(inflight_result):
                    raise RuntimeError("in-flight ASR result used a different execution device")
                return return_cached_result(inflight_result, cache_scope="inflight")
            except Exception as error:
                raise RuntimeError(f"音频识别复用失败：{error}") from error

    def complete_inflight(result):
        if inflight_lease is not None:
            inflight_lease.complete(result)
        return result

    def fail_inflight(error):
        nonlocal inflight_lease
        if inflight_lease is not None:
            inflight_lease.fail(error)
            inflight_lease = None
        raise error

    asr_audio_seconds = max(
        float(focus_info.get("output_seconds", focus_info.get("seconds", 0.0)) if focus_info else 0.0),
        0.0,
    ) or video_duration
    extract_expected = max(3.0, min(45.0, asr_audio_seconds / 35.0 if asr_audio_seconds else 8.0))
    focus_status = ""
    if focus_filter and focus_info:
        duration = max(float(focus_info.get("duration", 0.0) or 0.0), 0.0)
        seconds = max(float(focus_info.get("seconds", 0.0) or 0.0), 0.0)
        saved = 0
        if duration > 0:
            saved = max(0, min(99, int(round((1 - seconds / duration) * 100))))
        focus_status = f"（已按字幕时间段提速，减少约 {saved}% 音频）"

    self.schedule_subtitle_status_from_worker(f"正在提取音频对白 0%{focus_status}", 0.89, display_text="0%")
    audio_dir = Path(tempfile.gettempdir()) / "cineflow_subtitle_audio"
    audio_dir.mkdir(exist_ok=True)
    stem = f"subtitle_audio_{int(time.time() * 1000)}_{os.getpid()}"
    wav_path = audio_dir / f"{stem}.wav"
    output_base = audio_dir / f"{stem}_whisper"
    output_srt = output_base.with_suffix(".srt")
    output_txt = output_base.with_suffix(".txt")
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    try:
        with ffmpeg_safe_input_path(video_path, allow_copy=True) as ffmpeg_video_path:
            ffmpeg_command = [
                str(ffmpeg),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-threads",
                str(get_ffmpeg_worker_threads()),
                "-i",
                ffmpeg_video_path,
                "-vn",
            ]
            if focus_filter:
                ffmpeg_command.extend(["-af", focus_filter])
            ffmpeg_command.extend(
                [
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    str(wav_path),
                ]
            )
            extract_result = self.run_subtitle_aux_process(
                ffmpeg_command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                creationflags=creationflags,
                timeout=(
                    subtitle_asr_evidence_extract_timeout_seconds(extract_expected, asr_audio_seconds)
                    if evidence_decode_mode
                    else max(180, min(3600, asr_audio_seconds * 0.45 + 180 if asr_audio_seconds else 300))
                ),
                progress_callback=lambda elapsed: self.schedule_subtitle_audio_realtime_progress(
                    "正在提取音频对白",
                    elapsed,
                    extract_expected,
                    0.88,
                    0.02,
                ),
            )
        if extract_result.returncode != 0 or not wav_path.exists() or wav_path.stat().st_size <= 0:
            raise RuntimeError("音频提取失败")

        self.schedule_subtitle_status_from_worker("正在转写音频对白 0%", 0.90, display_text="0%")

        def run_subtitle_asr(command):
            required_device = str(getattr(self, "subtitle_asr_device", "cuda") or "cuda").strip().lower()
            command = require_subtitle_asr_device(command, required_device)
            command = with_subtitle_asr_evidence_decode_options(command, evidence_decode_mode)
            backend_label = describe_asr_command_backend(command)
            command_model = get_asr_command_model(command) or asr_model
            command_expected = estimate_asr_expected_seconds(asr_audio_seconds, command_model, backend_label)
            command_timeout = (
                subtitle_asr_evidence_process_timeout_seconds(command_expected, asr_audio_seconds)
                if evidence_decode_mode
                else subtitle_asr_full_process_timeout_seconds(command_expected, asr_audio_seconds)
            )
            return self.run_subtitle_aux_process(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
                timeout=(
                    asr_timeout_override
                    if asr_timeout_override is not None
                    else command_timeout
                ),
                progress_callback=lambda elapsed: self.schedule_subtitle_audio_realtime_progress(
                    "正在转写音频对白",
                    elapsed,
                    command_expected,
                    0.90,
                    0.04,
                ),
            )

        command = build_required_subtitle_asr_command(
            whisper_exe,
            whisper_model,
            wav_path,
            output_base,
            required_device=required_device,
            with_timestamps=True,
        )
        locked_cuda_uuid = getattr(self, "subtitle_cuda_device_uuid", None)
        if required_device == "cuda" and locked_cuda_uuid is not None:
            require_locked_subtitle_cuda_identity(
                command,
                uuid=locked_cuda_uuid,
                index=getattr(self, "subtitle_cuda_device_index", None),
                name=getattr(self, "subtitle_cuda_device_name", ""),
            )
        result = run_subtitle_asr(command)
        asr_model = get_asr_command_model(command) or asr_model
        asr_model_name = get_asr_model_label(asr_model)
        hardware_backend = describe_asr_command_backend(getattr(result, "args", None) or [])
        actual_command = getattr(result, "args", None) or []
        hardware_device = reported_asr_device(result.stdout, actual_command, hardware_backend)
        hardware_device_identity = asr_cuda_device_identity(actual_command)
        actual_device = str(hardware_device or "").strip().lower()
        if not subtitle_asr_device_matches(required_device, actual_device):
            raise RuntimeError(
                f"ASR 未使用任务指定设备：requested={required_device} "
                f"backend={hardware_backend or 'unknown'} device={hardware_device or 'unknown'}"
            )
        actual_command_text = " ".join(str(part) for part in actual_command).casefold()
        actual_supports_search = not (
            "--shuying-funasr-runner" in actual_command
            or "funasr_runner.py" in actual_command_text
        )
        actual_best_of = (
            SUBTITLE_ASR_EVIDENCE_BEST_OF
            if evidence_decode_mode and actual_supports_search
            else None
        )
        actual_beam_size = (
            SUBTITLE_ASR_EVIDENCE_BEAM_SIZE
            if evidence_decode_mode and actual_supports_search
            else None
        )
        actual_decode_contract = build_subtitle_asr_decode_contract(
            actual_command,
            evidence_decode_mode=evidence_decode_mode,
            best_of=actual_best_of,
            beam_size=actual_beam_size,
            audio_filter=focus_filter,
        )
        transcript = ""
        srt_text = output_srt.read_text(encoding="utf-8", errors="replace") if output_srt.exists() else ""
        segments = self.parse_video_copywriting_srt_segments(srt_text)
        if segments and focus_info:
            segments = remap_subtitle_audio_focus_segments(segments, focus_info)
        if segments:
            transcript = self.build_plain_audio_transcript(segments)
        else:
            if output_txt.exists():
                transcript = output_txt.read_text(encoding="utf-8", errors="replace").strip()
            if transcript:
                transcript = "\n".join(self.clean_subtitle_lines(transcript))
        if not transcript:
            transcript = self.clean_whisper_stdout(result.stdout)
        if result.returncode != 0:
            raise RuntimeError(
                f"ASR 硬件转写失败：backend={hardware_backend or 'unknown'} "
                f"device={hardware_device or 'unknown'} returncode={result.returncode}"
            )
        if not transcript:
            raise RuntimeError(
                f"ASR 未返回可用转写：backend={hardware_backend or 'unknown'} "
                f"device={hardware_device or 'unknown'}"
            )
        line_count = len(self.clean_subtitle_lines(transcript))
        self.schedule_subtitle_status_from_worker(f"音频对白转写完成，共 {line_count} 行", 0.94)
        result_payload = (
            transcript,
            {
                "enabled": True,
                "status": f"已启用音频 ASR 对照（{asr_model_name}），共 {line_count} 行",
                "line_count": line_count,
                "model": asr_model_name,
                "segments": segments,
                "decode_mode": "ocr_correction_evidence" if evidence_decode_mode else "full_transcript",
                "best_of": actual_best_of if evidence_decode_mode else None,
                "beam_size": actual_beam_size if evidence_decode_mode else None,
                "focused": bool(focus_info),
                "focus_range_count": int(focus_info.get("ranges", 0) or 0) if focus_info else 0,
                "focused_audio_seconds": round(float(focus_info.get("seconds", 0.0) or 0.0), 3) if focus_info else 0.0,
                "focused_output_seconds": round(float(focus_info.get("output_seconds", 0.0) or 0.0), 3) if focus_info else 0.0,
                "hardware_backend": hardware_backend,
                "hardware_device": hardware_device,
                "hardware_device_uuid": hardware_device_identity.get("uuid"),
                "hardware_device_index": hardware_device_identity.get("index"),
                "hardware_device_name": hardware_device_identity.get("name"),
            },
        )
        if cache_key:
            cache = getattr(self, "subtitle_audio_transcript_cache", {})
            cache[cache_key] = result_payload
            if len(cache) > 6:
                for old_key in list(cache.keys())[:-6]:
                    cache.pop(old_key, None)
            self.subtitle_audio_transcript_cache = cache
        requested_model_key = str(Path(str(requested_asr_model or ""))).casefold()
        actual_model_key = str(Path(str(asr_model or ""))).casefold()
        if (
            persistent_cache_key
            and requested_model_key == actual_model_key
            and actual_decode_contract == planned_decode_contract
            and segments
        ):
            save_subtitle_asr_evidence_cache(
                persistent_cache_key,
                persistent_cache_signature,
                transcript,
                result_payload[1],
            )
        if not evidence_decode_mode and not focus_info and segments:
            full_cache_saver = getattr(self, "save_video_copywriting_audio_cache", None)
            if callable(full_cache_saver):
                try:
                    full_cache_saver(
                        video_path,
                        video_duration,
                        asr_model,
                        segments,
                        result_payload[1],
                    )
                except Exception:
                    pass
        return complete_inflight(result_payload)
    except subprocess.TimeoutExpired as error:
        fail_inflight(RuntimeError(f"音频硬件识别超时：{error}"))
    except Exception as error:
        fail_inflight(error)
    finally:
        if inflight_lease is not None:
            # ``complete`` is idempotent.  This only releases waiters for an
            # unexpected BaseException that bypassed the normal fallbacks.
            inflight_lease.fail(RuntimeError("subtitle ASR producer exited without a result"))
        for temp_path in (wav_path, output_srt, output_txt):
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except OSError:
                pass
