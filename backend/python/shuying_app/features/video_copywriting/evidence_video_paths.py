# -*- coding: utf-8 -*-
"""Video copywriting story bucket video path and readiness helpers."""

from __future__ import annotations

import base64
import concurrent.futures
import hashlib
import json
import math
import os
import subprocess
import threading
import uuid
from pathlib import Path

from shuying_app.services.process_manager import (
    build_background_process_env,
    get_background_process_creationflags,
)

_deps = {}
# Positive decodability results only.  A ready file is checked several times per
# run (plan, prepare, submit), and each check costs a short real decode.  A
# failure is never cached, so a rebuilt proxy is always re-verified.
_VIDEO_PROXY_DECODE_CACHE: dict = {}
_VIDEO_PROXY_DECODE_CACHE_LOCK = threading.Lock()
BUCKET_PROXY_RETRY_ATTEMPTS = 3
VIDEO_COPYWRITING_AI_LOCAL_IMAGE_HARD_BYTES = 1024 * 1024
VIDEO_COPYWRITING_AI_LOCAL_IMAGE_MAX_DIM = 960
VIDEO_COPYWRITING_AI_LOCAL_IMAGE_TARGET_BYTES = 420 * 1024
VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT = 3
VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT = 6
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_COUNT = 8
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_SECONDS = 36
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_TARGET_BYTES = 8 * 1024 * 1024
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES = 18 * 1024 * 1024
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_COUNT = 6
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_SECONDS = 60
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES = 384 * 1024
VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS = 240
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE = "48k"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE = "260k"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE = "680k"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION = "story-bucket-video-proxy-v16-safe-object-key"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE = "video/mp4"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE = "340k"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH = 360
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES = 64 * 1024
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO = 0.65
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_DURATION_RATIO = 1.12


def configure_evidence_video_paths_dependencies(**deps):
    global BUCKET_PROXY_RETRY_ATTEMPTS, VIDEO_COPYWRITING_AI_LOCAL_IMAGE_HARD_BYTES, VIDEO_COPYWRITING_AI_LOCAL_IMAGE_MAX_DIM, VIDEO_COPYWRITING_AI_LOCAL_IMAGE_TARGET_BYTES, VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_COUNT, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_TARGET_BYTES, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_COUNT, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES, VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO
    _deps.update(deps)
    BUCKET_PROXY_RETRY_ATTEMPTS = deps.get("BUCKET_PROXY_RETRY_ATTEMPTS", BUCKET_PROXY_RETRY_ATTEMPTS)
    VIDEO_COPYWRITING_AI_LOCAL_IMAGE_HARD_BYTES = deps.get("VIDEO_COPYWRITING_AI_LOCAL_IMAGE_HARD_BYTES", VIDEO_COPYWRITING_AI_LOCAL_IMAGE_HARD_BYTES)
    VIDEO_COPYWRITING_AI_LOCAL_IMAGE_MAX_DIM = deps.get("VIDEO_COPYWRITING_AI_LOCAL_IMAGE_MAX_DIM", VIDEO_COPYWRITING_AI_LOCAL_IMAGE_MAX_DIM)
    VIDEO_COPYWRITING_AI_LOCAL_IMAGE_TARGET_BYTES = deps.get("VIDEO_COPYWRITING_AI_LOCAL_IMAGE_TARGET_BYTES", VIDEO_COPYWRITING_AI_LOCAL_IMAGE_TARGET_BYTES)
    VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_COUNT = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_COUNT", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_COUNT)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_SECONDS = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_SECONDS", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_SECONDS)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_TARGET_BYTES = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_TARGET_BYTES", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_TARGET_BYTES)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_COUNT = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_COUNT", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_COUNT)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_SECONDS = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_SECONDS", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_SECONDS)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES)
    VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS", VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting evidence payload dependency not configured: {name}")
    return value



def format_bucket_proxy_error_summary(*args, **kwargs):
    return _dep("format_bucket_proxy_error_summary")(*args, **kwargs)


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_ffprobe_path(*args, **kwargs):
    return _dep("get_ffprobe_path")(*args, **kwargs)


def get_tos_module(*args, **kwargs):
    return _dep("get_tos_module")(*args, **kwargs)


def get_video_copywriting_bucket_upload_workers(*args, **kwargs):
    return _dep("get_video_copywriting_bucket_upload_workers")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


def save_bucket_proxy_settings(*args, **kwargs):
    return _dep("save_bucket_proxy_settings")(*args, **kwargs)


class VideoCopywritingEvidenceVideoPathsMixin:
    def get_video_copywriting_story_bucket_inline_video_max_bytes(self):
        try:
            value = int(
                float(
                    os.environ.get("SHUYING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES", "")
                    or VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES
                )
            )
        except (TypeError, ValueError):
            value = int(VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES)
        return max(int(VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES), value)

    def get_video_copywriting_story_bucket_local_video_max_bytes(self):
        try:
            value = int(
                float(
                    os.environ.get("SHUYING_STORY_BUCKET_LOCAL_VIDEO_MAX_BYTES", "")
                    or 64 * 1024 * 1024
                )
            )
        except (TypeError, ValueError):
            value = 64 * 1024 * 1024
        return max(int(VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES), value)

    def get_video_copywriting_story_bucket_video_root(self, video_path):
        root = self.get_video_copywriting_local_evidence_root(video_path)
        if not root:
            return None
        video_root = root / "videoBucket" / self.build_video_copywriting_bucket_object_safe_stem(video_path)
        try:
            video_root.mkdir(parents=True, exist_ok=True)
            return video_root
        except OSError as error:
            try:
                detail = str(error).replace("\r", " ").replace("\n", " ").strip()
                self.append_backend_log(
                    f"本地剧情桶 videoBucket 目录创建失败：{detail[:180]}",
                    level="ERROR",
                )
            except Exception:
                pass
            return None

    def build_video_copywriting_bucket_object_safe_stem(self, video_path):
        path = Path(str(video_path or ""))
        parts = [path.name or "video"]
        try:
            stat = path.stat()
            parts.extend((str(stat.st_size), str(getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1_000_000_000)))))
        except OSError:
            parts.append(str(path))
        digest = hashlib.sha1("|".join(parts).encode("utf-8", errors="ignore")).hexdigest()[:16]
        return f"video_{digest}"

    def get_video_copywriting_story_bucket_video_bounds(self, item):
        clip = (item or {}).get("clip") or {}
        try:
            start = max(
                float(
                    (item or {}).get("native_video_request_start_seconds")
                    if (item or {}).get("native_video_request_start_seconds") is not None
                    else clip.get("start_time", 0.0)
                ),
                0.0,
            )
        except (TypeError, ValueError):
            start = 0.0
        try:
            end = max(
                float(
                    (item or {}).get("native_video_request_end_seconds")
                    if (item or {}).get("native_video_request_end_seconds") is not None
                    else clip.get("end_time", start)
                ),
                start,
            )
        except (TypeError, ValueError):
            end = start
        return start, max(end, start + 0.05)

    def build_video_copywriting_story_bucket_video_paths(self, video_path, item, prefix):
        clip_index = int((item or {}).get("index", 0) or 0)
        start, end = self.get_video_copywriting_story_bucket_video_bounds(item)
        root = self.get_video_copywriting_story_bucket_video_root(video_path)
        safe_stem = self.build_video_copywriting_bucket_object_safe_stem(video_path)
        file_index = max(clip_index - 1, 0)
        file_name = f"{file_index}.mp4"
        start_ms = max(0, int(round(start * 1000.0)))
        end_ms = max(start_ms, int(round(end * 1000.0)))
        remote_file_name = f"{file_index}_{start_ms:09d}_{end_ms:09d}.mp4"
        key = f"{prefix}/{safe_stem}/{remote_file_name}".strip("/")
        local_path = root / file_name if root else None
        return local_path, key, start, end

    def get_video_copywriting_story_bucket_video_meta_path(self, local_path):
        path = Path(local_path) if local_path else None
        if not path:
            return None
        return path.with_name(f"{path.name}.meta.json")

    def write_video_copywriting_story_bucket_video_file_meta(self, local_path, expected_duration=0.0):
        meta_path = self.get_video_copywriting_story_bucket_video_meta_path(local_path)
        if not meta_path:
            return None
        try:
            payload = {
                "cache_version": VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION,
                "inline_max_bytes": int(self.get_video_copywriting_story_bucket_inline_video_max_bytes()),
                "local_max_bytes": int(self.get_video_copywriting_story_bucket_local_video_max_bytes()),
                "max_width": int(VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH),
                "video_bitrate": str(VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE),
                "audio_bitrate": str(VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE),
                "expected_duration": float(expected_duration or 0.0),
            }
            meta_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            return meta_path
        except (OSError, TypeError, ValueError):
            return None

    def is_video_copywriting_story_bucket_video_file_meta_ready(self, local_path):
        meta_path = self.get_video_copywriting_story_bucket_video_meta_path(local_path)
        if not meta_path or not meta_path.exists():
            return False
        try:
            payload = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        if not isinstance(payload, dict):
            return False
        return str(payload.get("cache_version") or "") == VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION

    @staticmethod
    def read_iso_bmff_atoms(path, head_bytes=4096 * 1024):
        """Return declared (type, start, size) for the leading ISO-BMFF boxes.

        Only boxes that begin inside ``head_bytes`` are parsed; an MP4 written
        with ``+faststart`` keeps ``ftyp``/``moov``/``mdat`` in the head, and a
        box that declares a size past the real end of file is exactly the
        truncation signature seen in corrupted story-bucket proxies.
        """

        atoms = []
        try:
            with open(path, "rb") as handle:
                head = handle.read(int(head_bytes))
                file_size = Path(path).stat().st_size
        except OSError:
            return atoms, 0
        offset = 0
        while offset + 8 <= len(head):
            size = int.from_bytes(head[offset:offset + 4], "big")
            box_type = head[offset + 4:offset + 8].decode("latin-1", errors="replace")
            header = 8
            if size == 1:
                if offset + 16 > len(head):
                    break
                size = int.from_bytes(head[offset + 8:offset + 16], "big")
                header = 16
            elif size == 0:
                size = file_size - offset
            if size < header:
                break
            atoms.append((box_type, offset, header, size))
            if offset + size >= file_size:
                break
            offset += size
        if not any(atom[0] == "mdat" for atom in atoms):
            # A box declared with size 0 swallowed the rest of the file, or the
            # head slice ended early.  Locate the payload directly so a missing
            # mdat is treated as truncation, never as "ready".
            marker = head.find(b"mdat")
            if marker >= 4:
                declared = int.from_bytes(head[marker - 4:marker], "big")
                if declared in {0, 1}:
                    body = max(file_size, 0)
                else:
                    body = marker - 4 + declared
                atoms.append(("mdat", marker - 4, 8, max(body - (marker - 4), 8)))
        return atoms, file_size

    def is_video_copywriting_story_bucket_video_container_complete(self, path):
        """Reject a proxy whose declared box sizes run past the real end of file.

        A truncated ``mdat`` is invisible to ``ffprobe`` metadata queries — the
        ``moov`` at the head still reports width, height, and duration — yet the
        provider rejects the media with ``400 INVALID_ARGUMENT``.  Checking the
        declared box geometry catches it before any upload.
        """

        atoms, file_size = self.read_iso_bmff_atoms(path)
        if not atoms or file_size <= 0:
            return False
        media_boxes = [atom for atom in atoms if atom[0] in {"mdat", "moov"}]
        if not media_boxes:
            return False
        for box_type, start, header, size in atoms:
            end = start + size
            if size == 0:
                continue
            # A top-level box may only reach the end of the file; anything past
            # it means the writer never finished the file.
            if end > file_size:
                return False
        return True

    def is_video_copywriting_story_bucket_video_decodable(self, path):
        """Decode a short slice so only media the provider can actually read passes.

        ``ffprobe`` reads container metadata and reports a broken ``mdat`` as a
        healthy 360x202 clip.  A bounded decode is the cheapest check that
        rejects those files locally instead of spending a provider round trip.
        """

        ffmpeg = get_ffmpeg_path()
        if not ffmpeg:
            return True
        try:
            stat = Path(path).stat()
            identity = (str(Path(path).resolve()), int(stat.st_size), int(stat.st_mtime_ns))
        except OSError:
            return False
        with _VIDEO_PROXY_DECODE_CACHE_LOCK:
            if _VIDEO_PROXY_DECODE_CACHE.get(identity):
                return True
        try:
            creationflags = get_background_process_creationflags()
            result = subprocess.run(
                [
                    str(ffmpeg),
                    "-v", "error",
                    "-xerror",
                    "-nostdin",
                    "-ss", "0",
                    "-t", "3",
                    "-i", str(path),
                    "-map", "0:v:0",
                    "-f", "null",
                    "-",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
                env=build_background_process_env(thread_budget=1),
                timeout=25,
            )
            if result.returncode != 0:
                return False
            with _VIDEO_PROXY_DECODE_CACHE_LOCK:
                _VIDEO_PROXY_DECODE_CACHE[identity] = True
            return True
        except Exception:
            return False

    def is_video_copywriting_story_bucket_video_file_ready(self, local_path, expected_duration=0.0):
        path = Path(local_path) if local_path else None
        if not path:
            return False
        try:
            stat = path.stat()
            if not path.exists() or stat.st_size < VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES:
                return False
            if stat.st_size > self.get_video_copywriting_story_bucket_local_video_max_bytes():
                return False
        except OSError:
            return False
        if not self.is_video_copywriting_story_bucket_video_file_meta_ready(path):
            return False
        if not self.is_video_copywriting_story_bucket_video_container_complete(path):
            return False
        if not self.is_video_copywriting_story_bucket_video_decodable(path):
            return False
        ffprobe = get_ffprobe_path()
        if not ffprobe:
            return True
        try:
            creationflags = get_background_process_creationflags()
            result = subprocess.run(
                [
                    str(ffprobe),
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "format=duration:stream=width,height,codec_type",
                    "-of",
                    "json",
                    str(path),
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
                env=build_background_process_env(thread_budget=1),
                timeout=8,
            )
            if result.returncode != 0:
                return False
            payload = json.loads(result.stdout or "{}")
            streams = payload.get("streams", []) if isinstance(payload, dict) else []
            stream = streams[0] if streams else {}
            width = int(stream.get("width") or 0)
            height = int(stream.get("height") or 0)
            if width <= 0 or height <= 0:
                return False
            duration = max(float(((payload.get("format") or {}).get("duration")) or 0.0), 0.0)
            expected = max(float(expected_duration or 0.0), 0.0)
            if expected >= 1.0 and duration < expected * VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO:
                return False
            if expected >= 1.0:
                maximum = max(
                    expected * VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_DURATION_RATIO,
                    expected + 2.0,
                )
                if duration > maximum:
                    return False
            return True
        except Exception:
            return False

    def is_video_copywriting_story_bucket_video_cache_entry_ready(self, entry, local_path, expected_duration=0.0):
        if not isinstance(entry, dict):
            return False
        if str(entry.get("cache_version") or "") != VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION:
            return False
        candidate_path = str(entry.get("local_path") or local_path or "").strip()
        if candidate_path and not self.is_video_copywriting_story_bucket_video_file_ready(candidate_path, expected_duration):
                return False
        return True
