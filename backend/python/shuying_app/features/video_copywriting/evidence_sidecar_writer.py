# -*- coding: utf-8 -*-
"""Video copywriting video bucket sidecar writer."""

from __future__ import annotations

import base64
import concurrent.futures
import json
import math
import os
import re
import subprocess
import uuid
from pathlib import Path

_deps = {}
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


def _is_video_copywriting_recognition_result_cache_disabled():
    for name in (
        "SHUYING_DISABLE_VIDEO_BUCKET_RESULT_CACHE",
        "SHUYING_DISABLE_ALL_RECOGNITION_RESULT_CACHE",
        "SHUYING_DISABLE_ALL_VIDEO_COPYWRITING_CACHES",
    ):
        if os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}:
            return True
    return False


def configure_video_copywriting_evidence_sidecar_writer_dependencies(**deps):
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


class VideoCopywritingEvidenceSidecarWriterMixin:
        def get_video_copywriting_story_bucket_sidecar_text_path(self, video_path, item, media_path=None):
            explicit = str((item or {}).get("local_video_text_path") or "").strip()
            if explicit:
                return Path(explicit)
            if hasattr(self, "build_video_copywriting_story_bucket_video_paths"):
                try:
                    prefix = self.build_video_copywriting_bucket_prefix(video_path)
                    expected_path, _key, _start, _end = self.build_video_copywriting_story_bucket_video_paths(
                        video_path,
                        item,
                        prefix,
                    )
                    if expected_path:
                        return Path(expected_path).with_suffix(".txt")
                except Exception:
                    pass
            return Path(media_path).with_suffix(".txt") if media_path else None

        def is_video_copywriting_video_bucket_recognition_text(self, text):
            cleaned = self.clean_video_copywriting_ai_text(text)
            if not cleaned:
                return False
            if self.is_video_copywriting_standard_video_bucket_text(cleaned):
                return True
            if "视频桶txt伴随证据" in cleaned or "镜头 |" in cleaned:
                return False
            if " | " not in cleaned and "｜" not in cleaned:
                return False
            timeline_lines = [
                line
                for line in cleaned.splitlines()
                if re.match(r"^\[[0-9:.]+\s*[-–>]+\s*[0-9:.]+\]", line.strip())
            ]
            return len(timeline_lines) >= 2

        def write_video_copywriting_video_bucket_sidecars(self, video_path, clip_payloads):
            root = self.get_video_copywriting_local_evidence_root(video_path)
            if not root:
                return None
            video_root = self.get_video_copywriting_story_bucket_video_root(video_path)
            if not video_root:
                return None
            video_list = []
            for item in clip_payloads or []:
                if not isinstance(item, dict):
                    continue
                local_path = str(
                    item.get("bucket_video_local_path")
                    or item.get("local_video_path")
                    or item.get("native_video_media_local_path")
                    or ""
                ).strip()
                if not local_path and hasattr(self, "build_video_copywriting_story_bucket_video_paths"):
                    try:
                        prefix = self.build_video_copywriting_bucket_prefix(video_path)
                        expected_path, _key, _start, _end = self.build_video_copywriting_story_bucket_video_paths(
                            video_path,
                            item,
                            prefix,
                        )
                        if expected_path and Path(expected_path).exists():
                            local_path = str(expected_path)
                    except Exception:
                        local_path = ""
                if not local_path:
                    continue
                path = Path(local_path)
                if not path.exists():
                    continue
                text_path = self.get_video_copywriting_story_bucket_sidecar_text_path(
                    video_path,
                    item,
                    media_path=path,
                )
                text_payload = ""
                try:
                    if not text_path:
                        raise OSError("unable to resolve story bucket text path")
                    text_path.parent.mkdir(parents=True, exist_ok=True)
                    result_cache_disabled = _is_video_copywriting_recognition_result_cache_disabled()
                    if text_path.exists():
                        existing_text = text_path.read_text(encoding="utf-8")
                        existing_raw = self.extract_valid_video_copywriting_video_bucket_recognition_raw(
                            existing_text,
                            item=item,
                            clip_index=int(item.get("index", 0) or 0),
                        )
                        has_source_tracks = bool(
                            item.get("video_bucket_writing_entries")
                            or item.get("video_bucket_corrected_entries")
                            or item.get("video_bucket_raw_text")
                            or item.get("video_bucket_recognition_text")
                        )
                        if existing_raw and not has_source_tracks and not result_cache_disabled:
                            text_payload = existing_text.strip() + "\n"
                            item["video_bucket_raw_text"] = existing_raw
                            item["video_bucket_recognition_text"] = existing_raw
                        elif (
                            self.is_video_copywriting_video_bucket_recognition_text(existing_text)
                            and not result_cache_disabled
                        ):
                            if not item.get("video_bucket_raw_text"):
                                item["video_bucket_raw_text"] = self.clean_video_copywriting_recognition_result_text(existing_text)
                            text_payload = self.build_video_copywriting_video_bucket_text_evidence(item)
                            text_path.write_text(text_payload, encoding="utf-8")
                        else:
                            text_payload = self.build_video_copywriting_video_bucket_text_evidence(item)
                            text_path.write_text(text_payload, encoding="utf-8")
                    else:
                        text_payload = self.build_video_copywriting_video_bucket_text_evidence(item)
                        text_path.write_text(text_payload, encoding="utf-8")
                except OSError:
                    text_path = None
                try:
                    local_rel = path.relative_to(root).as_posix()
                except ValueError:
                    local_rel = path.as_posix()
                txt_rel = ""
                if text_path:
                    try:
                        txt_rel = text_path.relative_to(root).as_posix()
                    except ValueError:
                        txt_rel = text_path.as_posix()
                shared_native_media = bool(str(item.get("native_video_media_local_path") or "").strip())
                if not shared_native_media:
                    item["local_video_path"] = str(path)
                    item["bucket_video_local_path"] = str(path)
                item["local_video_text_path"] = str(text_path or "")
                item["video_bucket_text"] = text_payload
                if text_payload:
                    item["video_bucket_writing_text"] = self.extract_video_copywriting_video_bucket_text_layer(
                        text_payload,
                        "writing",
                    )
                item["video_bucket_local"] = local_rel
                item["video_bucket_txt"] = txt_rel
                txt_online = str(item.get("bucket_text_url") or item.get("video_bucket_txt_url") or "").strip()
                try:
                    bucket_index = int(item.get("index", 0) or 0)
                except (TypeError, ValueError):
                    bucket_index = 0
                clip = item.get("clip") if isinstance(item.get("clip"), dict) else {}
                try:
                    start_seconds = max(float(clip.get("start_time", 0.0) or 0.0), 0.0)
                    end_seconds = max(
                        float(clip.get("end_time", start_seconds) or start_seconds),
                        start_seconds + 0.05,
                    )
                except (TypeError, ValueError):
                    start_seconds, end_seconds = 0.0, 0.05
                try:
                    media_source_start = max(
                        float(item.get("native_video_media_source_start_seconds", 0.0) or 0.0),
                        0.0,
                    )
                except (TypeError, ValueError):
                    media_source_start = 0.0
                video_list.append(
                    {
                        "index": bucket_index,
                        "clipIndex": bucket_index,
                        "fileIndex": max(bucket_index - 1, 0) if bucket_index > 0 else None,
                        "local": local_rel,
                        "online": str(item.get("bucket_video_url") or "").strip(),
                        "txt": txt_rel,
                        "txtOnline": txt_online,
                        "startSeconds": start_seconds,
                        "endSeconds": end_seconds,
                        "mediaSourceStartSeconds": media_source_start,
                    }
                )
            if not video_list:
                return None
            payload = [
                {
                    "video": str(video_path or ""),
                    "videoDir": f"videoBucket/{video_root.name}",
                    "videoList": video_list,
                }
            ]
            list_path = video_root.parent / "videoBucketList.json"
            try:
                temp_path = list_path.with_name(f"{list_path.name}.{uuid.uuid4().hex}.tmp")
                temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=4), encoding="utf-8")
                os.replace(temp_path, list_path)
                for item in clip_payloads or []:
                    if isinstance(item, dict):
                        item["video_bucket_list_path"] = str(list_path)
                return list_path
            except OSError:
                return None
