# -*- coding: utf-8 -*-
"""Long-form ASR chunk planning, merging, and honest progress helpers.

The recognition pipeline keeps every audio interval.  Chunking is used to
bound a single hardware-backend attempt, expose completed work, and make a
failed integrated-GPU driver recoverable without restarting the whole film.
"""

from __future__ import annotations

import math
import os
import re
import json
from pathlib import Path


GPU_BACKEND_TOKENS = ("cuda", "openvino", "vulkan", "directml", "dml", "hip", "rocm", "opencl")
ASR_CHUNK_CHECKPOINT_VERSION = "asr-chunks-word-timestamps-v2"


def _env_float(name, default, lower, upper):
    raw = str(os.environ.get(name, "") or "").strip()
    try:
        value = float(raw) if raw else float(default)
    except (TypeError, ValueError):
        value = float(default)
    return max(float(lower), min(float(upper), value))


def is_integrated_gpu_profile(profile=None):
    profile = dict(profile or {})
    if bool(profile.get("integrated")):
        return True
    return any(
        str((adapter or {}).get("device_type") or "").strip().casefold() == "integrated"
        for adapter in profile.get("adapters", []) or []
        if isinstance(adapter, dict)
    )


def get_asr_chunk_seconds(duration, profile=None, backend=""):
    """Return a bounded chunk size without omitting any source audio."""
    configured = str(os.environ.get("SHUYING_ASR_CHUNK_SECONDS", "") or "").strip()
    if configured:
        chunk_seconds = _env_float("SHUYING_ASR_CHUNK_SECONDS", 480, 120, 1800)
    else:
        backend_text = str(backend or "").casefold()
        if is_integrated_gpu_profile(profile):
            # UMA drivers benefit from bounded allocations and quick recovery.
            chunk_seconds = 480.0
        elif any(token in backend_text for token in GPU_BACKEND_TOKENS):
            chunk_seconds = 720.0
        else:
            chunk_seconds = 600.0
    duration_value = max(float(duration or 0.0), 0.0)
    if duration_value <= chunk_seconds * 1.25:
        return duration_value or chunk_seconds
    return chunk_seconds


def get_asr_chunk_overlap_seconds():
    # A short overlap prevents words at a hard WAV boundary from disappearing.
    return _env_float("SHUYING_ASR_CHUNK_OVERLAP_SECONDS", 4.0, 1.0, 12.0)


def plan_asr_chunks(duration, chunk_seconds=None, overlap_seconds=None):
    duration_value = max(float(duration or 0.0), 0.0)
    if duration_value <= 0:
        return []
    chunk_value = max(float(chunk_seconds or duration_value), 1.0)
    overlap_value = max(float(overlap_seconds or 0.0), 0.0)
    total = max(1, int(math.ceil(duration_value / chunk_value)))
    chunks = []
    for index in range(total):
        keep_from = min(index * chunk_value, duration_value)
        keep_until = min((index + 1) * chunk_value, duration_value)
        input_start = max(0.0, keep_from - (overlap_value if index else 0.0))
        input_end = keep_until
        chunks.append(
            {
                "index": index,
                "number": index + 1,
                "total": total,
                "input_start": input_start,
                "input_end": input_end,
                "input_duration": max(input_end - input_start, 0.0),
                "keep_from": keep_from,
                "keep_until": keep_until,
            }
        )
    return chunks


def _normalized_segment_text(value):
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", str(value or "").casefold())


def _offset_chunk_words(words, input_start, duration_value):
    result = []
    for word in words or []:
        if not isinstance(word, dict):
            raise ValueError("ASR word timestamps contain an invalid item")
        try:
            start = input_start + float(word.get("start"))
            end = input_start + float(word.get("end"))
        except (TypeError, ValueError) as error:
            raise ValueError("ASR word timestamps contain an invalid interval") from error
        if not math.isfinite(start) or not math.isfinite(end) or start < 0.0 or end < start:
            raise ValueError("ASR word timestamps contain an invalid interval")
        copied = dict(word)
        copied["start"] = max(0.0, min(start, duration_value))
        copied["end"] = max(copied["start"], min(end, duration_value))
        if copied["end"] < copied["start"]:
            raise ValueError("ASR word timestamps fall outside the source duration")
        copied["word"] = str(copied.get("word", "") or "")
        result.append(copied)
    return result


def merge_asr_chunk_segments(existing, chunk_segments, chunk, duration=None):
    """Offset one chunk and remove only verified overlap duplicates."""
    output = [dict(item) for item in (existing or []) if isinstance(item, dict)]
    input_start = max(float((chunk or {}).get("input_start", 0.0) or 0.0), 0.0)
    keep_from = max(float((chunk or {}).get("keep_from", input_start) or input_start), 0.0)
    keep_until = max(float((chunk or {}).get("keep_until", keep_from) or keep_from), keep_from)
    duration_value = max(float(duration or 0.0), keep_until)
    for item in chunk_segments or []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text", "") or "").strip()
        if not text:
            continue
        try:
            start = input_start + max(float(item.get("start", 0.0) or 0.0), 0.0)
            end = input_start + max(float(item.get("end", 0.0) or 0.0), 0.0)
        except (TypeError, ValueError):
            continue
        end = max(end, start)
        if end < keep_from - 0.15 or start > keep_until + 0.15:
            continue
        start = max(0.0, min(start, duration_value))
        end = max(start, min(end, duration_value))
        raw_words = item.get("words")
        words = _offset_chunk_words(raw_words, input_start, duration_value) if raw_words is not None else None
        normalized = _normalized_segment_text(text)
        duplicate = None
        for previous in reversed(output[-8:]):
            previous_text = _normalized_segment_text(previous.get("text", ""))
            if not normalized or normalized != previous_text:
                continue
            previous_start = float(previous.get("start", 0.0) or 0.0)
            previous_end = float(previous.get("end", previous_start) or previous_start)
            if start <= previous_end + 1.25 and end >= previous_start - 1.25:
                duplicate = previous
                break
        if duplicate is not None:
            duplicate["start"] = min(float(duplicate.get("start", start) or start), start)
            duplicate["end"] = max(float(duplicate.get("end", end) or end), end)
            if words and not duplicate.get("words"):
                duplicate["words"] = words
            continue
        merged = dict(item)
        merged.update({"start": start, "end": end, "text": text})
        if words is not None:
            merged["words"] = words
        output.append(merged)
    output.sort(key=lambda item: (float(item.get("start", 0.0) or 0.0), float(item.get("end", 0.0) or 0.0)))
    return output


def get_asr_chunk_timeout_seconds(chunk_duration, backend=""):
    configured = str(os.environ.get("SHUYING_ASR_CHUNK_TIMEOUT_SECONDS", "") or "").strip()
    if configured:
        return _env_float("SHUYING_ASR_CHUNK_TIMEOUT_SECONDS", 900, 120, 3600)
    duration_value = max(float(chunk_duration or 0.0), 1.0)
    backend_text = str(backend or "").casefold()
    if any(token in backend_text for token in GPU_BACKEND_TOKENS):
        return max(240.0, min(1200.0, duration_value * 1.35 + 120.0))
    return max(300.0, min(1800.0, duration_value * 2.25 + 180.0))


def load_asr_chunk_checkpoint(
    path,
    *,
    chunk_count,
    chunk_seconds,
    model_identity="",
    require_word_timestamps=False,
):
    """Load only a complete, compatible prefix of finished ASR chunks."""
    checkpoint_path = Path(path)
    try:
        payload = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            return None
        if payload.get("version") != ASR_CHUNK_CHECKPOINT_VERSION:
            return None
        if int(payload.get("chunk_count") or 0) != int(chunk_count or 0):
            return None
        if abs(float(payload.get("chunk_seconds") or 0.0) - float(chunk_seconds or 0.0)) >= 0.01:
            return None
        expected_model = str(model_identity or "").strip()
        stored_model = str(payload.get("model_identity") or "").strip()
        if expected_model and stored_model != expected_model:
            return None
        completed = int(payload.get("completed_chunks") or 0)
        if completed <= 0 or completed > int(chunk_count or 0):
            return None
        completed_numbers = payload.get("completed_chunk_numbers")
        if completed_numbers != list(range(1, completed + 1)):
            return None
        raw_segments = payload.get("segments")
        if not isinstance(raw_segments, list) or not raw_segments:
            return None
        segments = []
        for item in raw_segments:
            if not isinstance(item, dict):
                return None
            text = str(item.get("text") or "").strip()
            start = float(item.get("start") or 0.0)
            end = float(item.get("end") or start)
            if not text or start < 0.0 or end < start:
                return None
            copied = {**item, "start": start, "end": end, "text": text}
            words = item.get("words")
            if require_word_timestamps and (not isinstance(words, list) or not words):
                return None
            if isinstance(words, list):
                try:
                    copied["words"] = _offset_chunk_words(words, 0.0, max(end, 0.001))
                except ValueError:
                    return None
            segments.append(copied)
        backends = [str(item).strip() for item in payload.get("backends", []) if str(item).strip()]
        return {
            "completed_chunks": completed,
            "segments": segments,
            "prefer_gpu": bool(payload.get("prefer_gpu", True)),
            "backends": backends,
        }
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None


def save_asr_chunk_checkpoint(
    path,
    *,
    chunk_count,
    chunk_seconds,
    completed_chunks,
    prefer_gpu,
    model_identity,
    model_label,
    segments,
    backends=None,
):
    """Atomically save a validated prefix so interruption never loses completed work."""
    checkpoint_path = Path(path)
    completed = max(0, min(int(completed_chunks or 0), int(chunk_count or 0)))
    payload = {
        "version": ASR_CHUNK_CHECKPOINT_VERSION,
        "chunk_count": int(chunk_count or 0),
        "chunk_seconds": float(chunk_seconds or 0.0),
        "completed_chunks": completed,
        "completed_chunk_numbers": list(range(1, completed + 1)),
        "prefer_gpu": bool(prefer_gpu),
        "model_identity": str(model_identity or ""),
        "model": str(model_label or ""),
        "backends": [str(item).strip() for item in (backends or []) if str(item).strip()],
        "segments": [dict(item) for item in (segments or []) if isinstance(item, dict)],
    }
    temp_path = checkpoint_path.with_suffix(checkpoint_path.suffix + ".tmp")
    try:
        checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        temp_path.replace(checkpoint_path)
        return True
    except OSError:
        try:
            if temp_path.exists():
                temp_path.unlink()
        except OSError:
            pass
        return False


def map_video_recognition_progress_ratio(value):
    """Give the expensive ASR phase honest visual weight while staying monotonic."""
    ratio = max(0.0, min(float(value or 0.0), 1.0))
    if ratio <= 0.36:
        return ratio
    if ratio <= 0.39:
        return 0.36 + ((ratio - 0.36) / 0.03) * 0.22
    return 0.58 + ((ratio - 0.39) / 0.61) * 0.42
