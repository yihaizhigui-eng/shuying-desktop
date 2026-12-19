# -*- coding: utf-8 -*-
"""Extract text subtitle streams without decoding the video picture."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Callable


TEXT_SUBTITLE_CODECS = {
    "ass",
    "ssa",
    "subrip",
    "srt",
    "webvtt",
    "mov_text",
    "text",
    "ttml",
    "eia_608",
    "eia_708",
}

_TIMESTAMP = r"\d{1,2}:\d{2}:\d{2}[,.]\d{1,3}"
_SRT_RANGE = re.compile(rf"^\s*({_TIMESTAMP})\s*-->\s*({_TIMESTAMP})(?:\s+.*)?$", re.I)
_ASS_DIALOGUE = re.compile(r"^Dialogue:\s*([^,]*),([^,]*),(.+)$", re.I)


def _creationflags() -> int:
    return int(getattr(subprocess, "CREATE_NO_WINDOW", 0)) if os.name == "nt" else 0


def _timestamp_seconds(value: str) -> float:
    parts = str(value).replace(",", ".").split(":")
    if len(parts) != 3:
        raise ValueError(f"invalid subtitle timestamp: {value}")
    return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])


def _format_timestamp(seconds: float) -> str:
    total_ms = max(0, int(round(float(seconds) * 1000)))
    hours, remainder = divmod(total_ms, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    millis = remainder % 1000
    secs = remainder // 1000
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"


def _clean_text(value: str) -> str:
    text = re.sub(r"<[^>]+>", "", str(value or ""))
    text = re.sub(r"\{[^{}]*\}", "", text)
    text = text.replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ")
    return "\n".join(part.strip() for part in text.splitlines()).strip()


def _parse_srt(text: str) -> list[tuple[float, float, str]]:
    rows: list[tuple[float, float, str]] = []
    blocks = re.split(r"\r?\n\s*\r?\n", str(text or "").strip())
    for block in blocks:
        lines = [line.rstrip("\r") for line in block.splitlines()]
        match_index = next((index for index, line in enumerate(lines[:3]) if _SRT_RANGE.match(line)), None)
        if match_index is None:
            continue
        match = _SRT_RANGE.match(lines[match_index])
        if not match:
            continue
        body = _clean_text("\n".join(lines[match_index + 1 :]))
        if body:
            rows.append((_timestamp_seconds(match.group(1)), _timestamp_seconds(match.group(2)), body))
    return rows


def _parse_ass(text: str) -> list[tuple[float, float, str]]:
    rows: list[tuple[float, float, str]] = []
    for line in str(text or "").splitlines():
        match = _ASS_DIALOGUE.match(line.strip())
        if not match:
            continue
        start, end, body = match.groups()
        fields = body.split(",", 7)
        if len(fields) < 1:
            continue
        body = fields[-1]
        try:
            start_parts = start.strip().split(":")
            end_parts = end.strip().split(":")
            start_seconds = int(start_parts[0]) * 3600 + int(start_parts[1]) * 60 + float(start_parts[2])
            end_seconds = int(end_parts[0]) * 3600 + int(end_parts[1]) * 60 + float(end_parts[2])
        except (ValueError, IndexError):
            continue
        body = _clean_text(body)
        if body:
            rows.append((start_seconds, end_seconds, body))
    return rows


def parse_extracted_subtitle_text(text: str, codec: str = "") -> list[tuple[float, float, str]]:
    codec = str(codec or "").strip().lower()
    if codec in {"ass", "ssa"} or re.search(r"^\s*\[Script Info\]", str(text or ""), re.I):
        rows = _parse_ass(text)
    else:
        rows = _parse_srt(text)
    normalized: list[tuple[float, float, str]] = []
    for start, end, body in rows:
        if end <= start or not body:
            continue
        normalized.append((start, end, body))
    return normalized


def _timed_text(rows: list[tuple[float, float, str]]) -> str:
    return "\n".join(
        f"[{_format_timestamp(start)} - {_format_timestamp(end)}] {body}"
        for start, end, body in rows
    )


def extract_embedded_text_subtitles(
    video_path: Path | str,
    *,
    ffprobe_path: Path | str,
    ffmpeg_path: Path | str,
    run: Callable[..., Any] = subprocess.run,
) -> dict[str, Any] | None:
    """Return one readable text track, or ``None`` when OCR must inspect pixels."""

    video = Path(video_path).expanduser().resolve()
    if not video.is_file():
        raise FileNotFoundError(video)
    probe = run(
        [
            str(ffprobe_path),
            "-v", "error",
            "-select_streams", "s",
            "-show_entries", "stream=index,codec_name:stream_tags=language,title:stream_disposition=default,forced",
            "-of", "json",
            str(video),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=20,
        creationflags=_creationflags(),
    )
    if int(getattr(probe, "returncode", 1)) != 0:
        raise RuntimeError("无法读取视频字幕轨道信息")
    try:
        streams = json.loads((probe.stdout or b"{}").decode("utf-8", errors="replace")).get("streams") or []
    except (AttributeError, json.JSONDecodeError) as error:
        raise RuntimeError("视频字幕轨道信息不是有效 JSON") from error
    candidates = [
        stream for stream in streams
        if str(stream.get("codec_name") or "").lower() in TEXT_SUBTITLE_CODECS
    ]
    candidates.sort(key=lambda stream: (
        0 if int((stream.get("disposition") or {}).get("default") or 0) else 1,
        0 if str((stream.get("tags") or {}).get("language") or "").lower() in {"zh", "chi", "zho", "cmn"} else 1,
        int(stream.get("index") or 0),
    ))
    for stream in candidates:
        stream_index = int(stream.get("index"))
        codec = str(stream.get("codec_name") or "").lower()
        result = run(
            [
                str(ffmpeg_path), "-hide_banner", "-loglevel", "error", "-nostdin",
                "-i", str(video), "-map", f"0:{stream_index}", "-c:s", "srt", "-f", "srt", "-",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=120,
            creationflags=_creationflags(),
        )
        if int(getattr(result, "returncode", 1)) != 0:
            continue
        raw = result.stdout.decode("utf-8", errors="replace") if isinstance(result.stdout, bytes) else str(result.stdout or "")
        rows = parse_extracted_subtitle_text(raw, codec)
        if not rows:
            continue
        tags = stream.get("tags") if isinstance(stream.get("tags"), dict) else {}
        return {
            "timedText": _timed_text(rows),
            "lineCount": len(rows),
            "streamIndex": stream_index,
            "codec": codec,
            "language": str(tags.get("language") or ""),
            "title": str(tags.get("title") or ""),
            "source": "embedded_subtitle_stream",
        }
    return None


__all__ = ["TEXT_SUBTITLE_CODECS", "extract_embedded_text_subtitles", "parse_extracted_subtitle_text"]
