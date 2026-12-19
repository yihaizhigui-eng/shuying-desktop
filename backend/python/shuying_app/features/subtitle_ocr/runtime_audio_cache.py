# -*- coding: utf-8 -*-
"""Persistent, evidence-exact cache for subtitle ASR transcripts.

The subtitle OCR bridge creates a fresh headless runner for each ASR request,
so a cache owned by the runner cannot prevent repeated model loads.  This
module keeps the reusable evidence in the application's writable state
directory and keys it by media content, model resources, decode contract and
the exact focused source ranges.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from shuying_app.config import paths as modular_paths


SUBTITLE_ASR_EVIDENCE_CACHE_VERSION = "subtitle-asr-evidence-v3"
SUBTITLE_ASR_MEDIA_HASH_CHUNK_BYTES = 4 * 1024 * 1024
SUBTITLE_ASR_CACHE_MAX_FILES = 256

_media_fingerprint_lock = threading.RLock()
_media_fingerprint_cache: dict[tuple[str, int, int], dict[str, Any]] = {}


def _path_key(path: Path) -> str:
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    return str(resolved).casefold() if os.name == "nt" else str(resolved)


def _complete_file_digest(
    path: Path,
    *,
    chunk_bytes: int = SUBTITLE_ASR_MEDIA_HASH_CHUNK_BYTES,
) -> str:
    """Hash the complete media payload so cached evidence can never be cross-video."""

    digest = hashlib.sha256()
    read_size = max(64 * 1024, int(chunk_bytes or SUBTITLE_ASR_MEDIA_HASH_CHUNK_BYTES))
    try:
        with path.open("rb") as handle:
            while True:
                chunk = handle.read(read_size)
                if not chunk:
                    break
                digest.update(chunk)
    except OSError:
        return ""
    return digest.hexdigest()


def subtitle_asr_media_fingerprint(video_path: str | Path) -> dict[str, Any]:
    """Return a path-independent fingerprint so copied identical media can reuse evidence."""

    path = Path(str(video_path or ""))
    for _attempt in range(2):
        try:
            before = path.stat()
            cache_key = (
                _path_key(path),
                int(before.st_size),
                int(getattr(before, "st_mtime_ns", int(before.st_mtime * 1_000_000_000))),
            )
        except OSError:
            return {}
        with _media_fingerprint_lock:
            cached = _media_fingerprint_cache.get(cache_key)
            if cached:
                return dict(cached)
        content_sha256 = _complete_file_digest(path)
        if not content_sha256:
            return {}
        try:
            after = path.stat()
            after_key = (
                _path_key(path),
                int(after.st_size),
                int(getattr(after, "st_mtime_ns", int(after.st_mtime * 1_000_000_000))),
            )
        except OSError:
            return {}
        if after_key != cache_key:
            continue
        fingerprint = {
            "size": cache_key[1],
            "content_sha256": content_sha256,
        }
        with _media_fingerprint_lock:
            _media_fingerprint_cache[cache_key] = dict(fingerprint)
            if len(_media_fingerprint_cache) > 24:
                for old_key in list(_media_fingerprint_cache)[:-24]:
                    _media_fingerprint_cache.pop(old_key, None)
        return fingerprint
    return {}


def subtitle_asr_model_fingerprint(model_path: str | Path) -> dict[str, Any]:
    path = Path(str(model_path or ""))
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    if not resolved.exists():
        return {"path": _path_key(resolved), "name": resolved.name, "missing": True}
    if resolved.is_file():
        try:
            stat = resolved.stat()
        except OSError:
            return {"name": resolved.name, "missing": True}
        return {
            "path": _path_key(resolved),
            "name": resolved.name,
            "size": int(stat.st_size),
            "mtime_ns": int(getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1_000_000_000))),
        }
    files = []
    try:
        candidates = sorted(
            (candidate for candidate in resolved.rglob("*") if candidate.is_file()),
            key=lambda candidate: candidate.relative_to(resolved).as_posix().casefold(),
        )
    except OSError:
        candidates = []
    for candidate in candidates:
        try:
            name = candidate.relative_to(resolved).as_posix()
        except (OSError, ValueError):
            continue
        try:
            stat = candidate.stat()
        except OSError:
            continue
        files.append(
            {
                "name": name,
                "size": int(stat.st_size),
                "mtime_ns": int(getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1_000_000_000))),
            }
        )
    return {"path": _path_key(resolved), "name": resolved.name, "files": files}


def normalize_subtitle_asr_decode_command(command: Any) -> list[str]:
    """Remove only per-run temp paths while retaining every decode option."""

    parts = [str(part) for part in (command or [])]
    normalized: list[str] = []
    volatile_value_flags = {"-f", "--file", "-of", "--output-file"}
    index = 0
    while index < len(parts):
        part = parts[index]
        normalized.append(part)
        if part in volatile_value_flags and index + 1 < len(parts):
            normalized.append("<runtime-path>")
            index += 2
            continue
        index += 1
    return normalized


def build_subtitle_asr_decode_contract(
    command: Any,
    *,
    evidence_decode_mode: bool,
    best_of: int | None,
    beam_size: int | None,
    audio_filter: str = "",
) -> dict[str, Any]:
    """Describe every output-affecting ASR setting used by the cache."""

    normalized_command = normalize_subtitle_asr_decode_command(command)
    if not normalized_command:
        return {}
    return {
        "version": "subtitle-asr-decode-contract-v1",
        "command": normalized_command,
        "task": "transcribe",
        "language": "zh",
        "timestamps": True,
        "evidence_decode_mode": bool(evidence_decode_mode),
        "best_of": int(best_of) if best_of is not None else None,
        "beam_size": int(beam_size) if beam_size is not None else None,
        "audio": {
            "channels": 1,
            "sample_rate_hz": 16000,
            "filter": str(audio_filter or ""),
        },
        "runner_defaults": {
            "condition_on_previous_text": True,
            "vad_filter": False,
            "word_timestamps": False,
        },
        # faster_whisper_runner reads this switch at execution time even when
        # the command already contains an explicit device policy.
        "environment": {
            "SHUYING_FAST_ASR_ALLOW_CPU_FALLBACK": os.environ.get(
                "SHUYING_FAST_ASR_ALLOW_CPU_FALLBACK",
                "1",
            ).strip(),
        },
    }


def normalize_subtitle_asr_focus_timeline(focus_info: dict[str, Any] | None) -> list[list[float]]:
    timeline = []
    for item in (focus_info or {}).get("timeline", []) or []:
        if not isinstance(item, dict):
            continue
        try:
            start = max(float(item.get("source_start", 0.0) or 0.0), 0.0)
            end = max(float(item.get("source_end", start) or start), start)
        except (TypeError, ValueError):
            continue
        if end > start:
            timeline.append([round(start, 3), round(end, 3)])
    return timeline


def build_subtitle_asr_evidence_cache_signature(
    video_path: str | Path,
    *,
    model_path: str | Path,
    focus_info: dict[str, Any] | None,
    prompt: str,
    evidence_decode_mode: bool,
    best_of: int | None,
    beam_size: int | None,
    decode_contract: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    media = subtitle_asr_media_fingerprint(video_path)
    if not media:
        return "", {}
    signature = {
        "version": SUBTITLE_ASR_EVIDENCE_CACHE_VERSION,
        "media": media,
        "model": subtitle_asr_model_fingerprint(model_path),
        "focus": normalize_subtitle_asr_focus_timeline(focus_info),
        "prompt": str(prompt or ""),
        "language": "zh",
        "output": "srt+txt",
        "decode_mode": "ocr_correction_evidence" if evidence_decode_mode else "full_transcript",
        "best_of": int(best_of) if best_of is not None else None,
        "beam_size": int(beam_size) if beam_size is not None else None,
        "decode_contract": dict(decode_contract or {}),
    }
    encoded = json.dumps(signature, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest(), signature


def get_subtitle_asr_evidence_cache_dir() -> Path | None:
    candidates = [
        modular_paths.runtime_state_dir() / "cache" / "subtitle_asr_evidence",
        Path(os.environ.get("SHUYING_CACHE_DIR", "")).expanduser() / "subtitle_asr_evidence"
        if os.environ.get("SHUYING_CACHE_DIR", "").strip()
        else None,
    ]
    for candidate in candidates:
        if candidate is None:
            continue
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            return candidate
        except OSError:
            continue
    return None


def _clean_cached_segments(items: Any) -> list[dict[str, Any]]:
    cleaned = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        try:
            start = max(float(item.get("start", 0.0) or 0.0), 0.0)
            end = max(float(item.get("end", start) or start), start)
        except (TypeError, ValueError):
            continue
        text = str(item.get("text") or "").strip()
        if text and end > start:
            cleaned.append({"start": start, "end": end, "text": text})
    return cleaned


def load_subtitle_asr_evidence_cache(cache_key: str, signature: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    cache_dir = get_subtitle_asr_evidence_cache_dir()
    if not cache_dir or not cache_key:
        return None
    path = cache_dir / f"{cache_key}.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    if payload.get("version") != SUBTITLE_ASR_EVIDENCE_CACHE_VERSION:
        return None
    if payload.get("signature") != signature:
        return None
    transcript = str(payload.get("transcript") or "").strip()
    segments = _clean_cached_segments(payload.get("segments"))
    if not transcript or not segments:
        return None
    stored_info = payload.get("info") if isinstance(payload.get("info"), dict) else {}
    info = {
        **stored_info,
        "enabled": True,
        "status": f"已复用音频对白转写，共 {len(segments)} 行",
        "line_count": len(segments),
        "segments": segments,
        "cache": True,
        "persistent_cache": True,
        "cache_key": cache_key,
    }
    return transcript, info


def save_subtitle_asr_evidence_cache(
    cache_key: str,
    signature: dict[str, Any],
    transcript: str,
    info: dict[str, Any],
) -> Path | None:
    segments = _clean_cached_segments((info or {}).get("segments"))
    transcript = str(transcript or "").strip()
    cache_dir = get_subtitle_asr_evidence_cache_dir()
    if not cache_dir or not cache_key or not signature or not transcript or not segments:
        return None
    path = cache_dir / f"{cache_key}.json"
    payload = {
        "version": SUBTITLE_ASR_EVIDENCE_CACHE_VERSION,
        "signature": signature,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "transcript": transcript,
        "segments": segments,
        "info": {
            key: value
            for key, value in (info or {}).items()
            if key
            in {
                "model",
                "decode_mode",
                "best_of",
                "beam_size",
                "focused",
                "focus_range_count",
                "focused_audio_seconds",
                "focused_output_seconds",
                "hardware_backend",
                "hardware_device",
            }
        },
    }
    temp_path = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temp_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        os.replace(temp_path, path)
    except OSError:
        try:
            if temp_path.exists():
                temp_path.unlink()
        except OSError:
            pass
        return None
    try:
        paths = sorted(
            cache_dir.glob("*.json"),
            key=lambda item: item.stat().st_mtime_ns,
            reverse=True,
        )
        for stale in paths[SUBTITLE_ASR_CACHE_MAX_FILES:]:
            try:
                stale.unlink()
            except OSError:
                pass
    except OSError:
        pass
    return path


__all__ = [
    "SUBTITLE_ASR_EVIDENCE_CACHE_VERSION",
    "build_subtitle_asr_decode_contract",
    "build_subtitle_asr_evidence_cache_signature",
    "get_subtitle_asr_evidence_cache_dir",
    "load_subtitle_asr_evidence_cache",
    "normalize_subtitle_asr_decode_command",
    "normalize_subtitle_asr_focus_timeline",
    "save_subtitle_asr_evidence_cache",
    "subtitle_asr_media_fingerprint",
    "subtitle_asr_model_fingerprint",
]
