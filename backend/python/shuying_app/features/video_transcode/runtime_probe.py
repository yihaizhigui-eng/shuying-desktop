# -*- coding: utf-8 -*-
"""Video transcode probing, formatting, and output path helpers."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from .runtime_config import creation_flags, get_ffprobe_path


def format_duration(seconds):
    try:
        total = max(int(float(seconds or 0)), 0)
    except (TypeError, ValueError):
        total = 0
    hours = total // 3600
    minutes = (total % 3600) // 60
    secs = total % 60
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_file_size(size_bytes):
    try:
        value = float(size_bytes or 0)
    except (TypeError, ValueError):
        value = 0.0
    if value >= 1024 * 1024 * 1024:
        return f"{value / (1024 * 1024 * 1024):.2f} GB"
    if value >= 1024 * 1024:
        return f"{value / (1024 * 1024):.2f} MB"
    if value >= 1024:
        return f"{value / 1024:.2f} KB"
    return f"{int(value)} B"


def summarize_process_error(error):
    text = str(error or "").strip()
    if not text:
        return "转码失败，FFmpeg 未返回具体错误。"
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return text[:260]
    important = []
    patterns = ("error", "invalid", "could not", "failed", "not found", "unsupported")
    for line in lines:
        lower = line.lower()
        if any(pattern in lower for pattern in patterns):
            important.append(line)
    if not important:
        important = lines[-3:]
    return " / ".join(important)[-320:]


def probe_video(input_path):
    source = Path(input_path)
    if not source.exists():
        raise FileNotFoundError(f"文件不存在：{source}")
    ffprobe = get_ffprobe_path()
    if not ffprobe or not Path(ffprobe).exists():
        raise RuntimeError("未找到内嵌 FFprobe，无法分析视频。")

    command = [
        str(ffprobe),
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_streams",
        "-show_format",
        str(source),
    ]
    completed = subprocess.run(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creation_flags(),
        timeout=45,
    )
    if completed.returncode != 0:
        raise RuntimeError(summarize_process_error(completed.stderr))
    info = json.loads(completed.stdout or "{}")
    streams = info.get("streams") or []
    fmt = info.get("format") or {}
    video_stream = next((stream for stream in streams if stream.get("codec_type") == "video"), {})
    audio_stream = next((stream for stream in streams if stream.get("codec_type") == "audio"), {})
    duration = float(fmt.get("duration") or 0)
    size_bytes = int(float(fmt.get("size") or source.stat().st_size or 0))
    width = video_stream.get("width") or 0
    height = video_stream.get("height") or 0
    resolution = f"{width}x{height}" if width and height else ""
    return {
        "duration_seconds": duration,
        "duration": format_duration(duration),
        "resolution": resolution,
        "size": format_file_size(size_bytes),
        "size_bytes": size_bytes,
        "format": source.suffix.lstrip(".").upper(),
        "video_codec": video_stream.get("codec_name") or "",
        "audio_codec": audio_stream.get("codec_name") or "",
    }


def build_output_path(input_path, output_dir=None):
    source = Path(input_path)
    target_dir = Path(output_dir) if output_dir else source.parent
    target_dir.mkdir(parents=True, exist_ok=True)
    base_name = source.stem
    candidate = target_dir / f"{base_name}.mp4"
    try:
        same_file = candidate.resolve() == source.resolve()
    except OSError:
        same_file = False
    if same_file:
        candidate = target_dir / f"{base_name}_mp4.mp4"
    if not candidate.exists():
        return candidate
    index = 1
    while True:
        numbered = target_dir / f"{base_name}_{index:02d}.mp4"
        if not numbered.exists():
            return numbered
        index += 1
