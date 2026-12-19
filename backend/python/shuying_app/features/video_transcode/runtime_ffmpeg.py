# -*- coding: utf-8 -*-
"""FFmpeg execution helpers for video transcode."""

from __future__ import annotations

import re
import os
import subprocess
import threading
from functools import lru_cache
from pathlib import Path

from .runtime_config import creation_flags, get_ffmpeg_path
from .runtime_probe import build_output_path, summarize_process_error

HARDWARE_ENCODER_ATTEMPTS = (
    {
        "key": "nvenc",
        "encoder": "h264_nvenc",
        "method": "兼容转码（NVIDIA NVENC 硬件加速）",
        "vendors": ("nvidia",),
        "video_args": [
            "-c:v",
            "h264_nvenc",
            "-preset",
            "p5",
            "-tune",
            "hq",
            "-rc",
            "vbr",
            "-cq",
            "20",
            "-b:v",
            "0",
            "-profile:v",
            "high",
            "-pix_fmt",
            "yuv420p",
        ],
    },
    {
        "key": "amf",
        "encoder": "h264_amf",
        "method": "兼容转码（AMD AMF 硬件加速）",
        "vendors": ("amd",),
        "video_args": [
            "-c:v",
            "h264_amf",
            "-usage",
            "transcoding",
            "-quality",
            "quality",
            "-rc",
            "cqp",
            "-qp_i",
            "20",
            "-qp_p",
            "20",
            "-qp_b",
            "22",
            "-profile:v",
            "high",
            "-pix_fmt",
            "yuv420p",
        ],
    },
    {
        "key": "qsv",
        "encoder": "h264_qsv",
        "method": "兼容转码（Intel QSV 硬件加速）",
        "vendors": ("intel",),
        "video_args": [
            "-vf",
            "format=nv12",
            "-c:v",
            "h264_qsv",
            "-preset",
            "medium",
            "-global_quality",
            "20",
            "-profile:v",
            "high",
        ],
    },
)


def _normalize_encoder_policy(value=None):
    return str(value if value is not None else os.environ.get("SHUYING_FFMPEG_ENCODER", "auto")).strip().lower()


def _probe_gpu_hardware_profile():
    try:
        from shuying_app.workers import asr_runtime

        return dict(asr_runtime.probe_gpu_hardware_profile() or {})
    except Exception:
        return {}


def _ordered_hardware_encoder_keys(profile=None, policy=None):
    policy = _normalize_encoder_policy(policy)
    aliases = {
        "nvidia": "nvenc",
        "cuda": "nvenc",
        "intel": "qsv",
        "quicksync": "qsv",
        "quick_sync": "qsv",
        "amd": "amf",
        "radeon": "amf",
    }
    if policy in {"cpu", "software", "libx264", "off", "disable", "disabled", "0", "false", "no"}:
        return []
    if policy in aliases:
        return [aliases[policy]]
    if policy in {"nvenc", "qsv", "amf"}:
        return [policy]

    all_keys = [spec["key"] for spec in HARDWARE_ENCODER_ATTEMPTS]
    if policy in {"all", "auto_all", "probe_all"}:
        return all_keys

    profile = dict(profile or _probe_gpu_hardware_profile() or {})
    detected = []
    if profile.get("nvidia"):
        detected.append("nvenc")
    if profile.get("amd"):
        detected.append("amf")
    if profile.get("intel"):
        detected.append("qsv")
    if detected:
        return detected
    return all_keys


def _common_reencode_prefix(input_path):
    return [
        "-hide_banner",
        "-y",
        "-i",
        str(input_path),
        "-map",
        "0:v:0?",
        "-map",
        "0:a?",
        "-sn",
        "-dn",
    ]


def _common_reencode_suffix(output_path):
    return [
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(output_path),
    ]


def build_stream_copy_args(input_path, output_path):
    return [
        "-hide_banner",
        "-y",
        "-i",
        str(input_path),
        "-map",
        "0:v:0?",
        "-map",
        "0:a?",
        "-sn",
        "-dn",
        "-c:v",
        "copy",
        "-c:a",
        "copy",
        "-movflags",
        "+faststart",
        str(output_path),
    ]


def build_reencode_args(input_path, output_path):
    return [
        *_common_reencode_prefix(input_path),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        *_common_reencode_suffix(output_path),
    ]


@lru_cache(maxsize=8)
def _get_ffmpeg_available_video_encoders_cached(ffmpeg_path):
    ffmpeg = Path(ffmpeg_path)
    if not ffmpeg.exists():
        return frozenset()
    try:
        completed = subprocess.run(
            [str(ffmpeg), "-hide_banner", "-encoders"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creation_flags(),
            timeout=8,
        )
    except Exception:
        return frozenset()
    encoders = set()
    for line in str(completed.stdout or "").splitlines():
        match = re.match(r"\s*[A-Z\.]{6}\s+([A-Za-z0-9_]+)\b", line)
        if match:
            encoders.add(match.group(1))
    return frozenset(encoders)


def get_ffmpeg_available_video_encoders(ffmpeg=None):
    ffmpeg = ffmpeg or get_ffmpeg_path()
    if not ffmpeg:
        return set()
    return set(_get_ffmpeg_available_video_encoders_cached(str(Path(ffmpeg))))


def build_reencode_attempts(input_path, output_path, ffmpeg=None, profile=None, policy=None):
    available_encoders = get_ffmpeg_available_video_encoders(ffmpeg)
    attempts = []
    by_key = {spec["key"]: spec for spec in HARDWARE_ENCODER_ATTEMPTS}
    for key in _ordered_hardware_encoder_keys(profile=profile, policy=policy):
        spec = by_key.get(key)
        if not spec or spec["encoder"] not in available_encoders:
            continue
        attempts.append(
            {
                "key": spec["key"],
                "encoder": spec["encoder"],
                "method": spec["method"],
                "args": [
                    *_common_reencode_prefix(input_path),
                    *spec["video_args"],
                    *_common_reencode_suffix(output_path),
                ],
            }
        )
    attempts.append(
        {
            "key": "cpu",
            "encoder": "libx264",
            "method": "兼容转码",
            "args": build_reencode_args(input_path, output_path),
        }
    )
    return attempts


def run_ffmpeg_with_progress(
    args,
    duration_seconds=0,
    progress_callback=None,
    should_cancel=None,
    process_started=None,
    process_finished=None,
):
    ffmpeg = get_ffmpeg_path()
    if not ffmpeg or not Path(ffmpeg).exists():
        raise RuntimeError("未找到内嵌 FFmpeg，无法转码。")
    full_command = [str(ffmpeg), "-progress", "pipe:1", "-nostats", *args]
    process = subprocess.Popen(
        full_command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creation_flags(),
    )
    if process_started:
        process_started(process)

    stderr_lines = []

    def read_stderr():
        if process.stderr is None:
            return
        for line in process.stderr:
            if line:
                stderr_lines.append(line.rstrip())

    stderr_thread = threading.Thread(target=read_stderr, daemon=True)
    stderr_thread.start()
    cancelled = False
    try:
        if process.stdout is not None:
            for raw_line in process.stdout:
                if should_cancel and should_cancel():
                    cancelled = True
                    try:
                        process.terminate()
                    except OSError:
                        pass
                    break
                line = raw_line.strip()
                match = re.match(r"out_time_(?:ms|us)=(\d+)", line)
                if match and duration_seconds:
                    current_seconds = int(match.group(1)) / 1_000_000
                    progress = max(0, min(99, round(current_seconds / max(duration_seconds, 0.001) * 100)))
                    if progress_callback:
                        progress_callback(progress)
                elif line == "progress=end" and progress_callback:
                    progress_callback(99)
        return_code = process.wait()
        stderr_thread.join(timeout=0.4)
        if cancelled or (should_cancel and should_cancel()):
            raise RuntimeError("用户已停止转码。")
        if return_code != 0:
            raise RuntimeError("\n".join(stderr_lines[-24:]) or f"FFmpeg 退出码：{return_code}")
        if progress_callback:
            progress_callback(100)
    finally:
        if process_finished:
            process_finished(process)


def convert_to_mp4(
    input_path,
    output_dir=None,
    duration_seconds=0,
    progress_callback=None,
    should_cancel=None,
    process_started=None,
    process_finished=None,
):
    source = Path(input_path)
    output_path = build_output_path(source, output_dir=output_dir)
    first_error = None
    try:
        run_ffmpeg_with_progress(
            build_stream_copy_args(source, output_path),
            duration_seconds=duration_seconds,
            progress_callback=progress_callback,
            should_cancel=should_cancel,
            process_started=process_started,
            process_finished=process_finished,
        )
        return {"output_path": str(output_path), "method": "无损封装"}
    except RuntimeError as error:
        first_error = error
        if should_cancel and should_cancel():
            raise
        try:
            if output_path.exists():
                output_path.unlink()
        except OSError:
            pass

    failed_attempts = []
    last_error = None
    for attempt in build_reencode_attempts(source, output_path):
        try:
            run_ffmpeg_with_progress(
                attempt["args"],
                duration_seconds=duration_seconds,
                progress_callback=progress_callback,
                should_cancel=should_cancel,
                process_started=process_started,
                process_finished=process_finished,
            )
            result = {
                "output_path": str(output_path),
                "method": attempt["method"],
                "fallback_reason": summarize_process_error(first_error),
            }
            if failed_attempts:
                result["hardware_fallbacks"] = failed_attempts
            return result
        except RuntimeError as error:
            last_error = error
            if should_cancel and should_cancel():
                raise
            failed_attempts.append(
                {
                    "method": attempt["method"],
                    "reason": summarize_process_error(error),
                }
            )
            try:
                if output_path.exists():
                    output_path.unlink()
            except OSError:
                pass

    if last_error:
        raise last_error
    raise RuntimeError("转码失败，未生成可用的 FFmpeg 转码方案。")
