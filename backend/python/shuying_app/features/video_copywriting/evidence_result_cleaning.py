# -*- coding: utf-8 -*-
"""Video copywriting recognition result text cleaning."""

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
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES = 12 * 1024 * 1024
VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS = 240
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE = "96k"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE = "900k"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE = "1800k"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION = "story-bucket-video-v1"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE = "video/mp4"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE = "1200k"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH = 960
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES = 64 * 1024
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO = 0.65


def configure_video_copywriting_evidence_result_cleaning_dependencies(**deps):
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


class VideoCopywritingEvidenceResultCleaningMixin:
        def clean_video_copywriting_timeline_noise_line(self, line):
            line = str(line or "").strip()
            if not line:
                return ""
            match = re.match(r"^\[(?P<start>[\d:.]+)\s*->\s*(?P<end>[\d:.]+)\]\s*(?P<body>.+)$", line)
            if not match:
                return "" if self.is_video_copywriting_ocr_noise_text(line) else line
            body = match.group("body").strip()
            parts = [part.strip() for part in body.split("|")]
            cleaned_parts = []
            for index, part in enumerate(parts):
                part = self.normalize_video_copywriting_organizer_text(part)
                if not part:
                    if index == 2:
                        cleaned_parts.append("无明显原声对白")
                    elif index == 3:
                        cleaned_parts.append("未确认")
                    else:
                        cleaned_parts.append("")
                    continue
                if self.is_video_copywriting_ocr_noise_text(part):
                    if index == 2:
                        cleaned_parts.append("无明显原声对白")
                    elif index == 3:
                        cleaned_parts.append("未确认")
                    else:
                        cleaned_parts.append("")
                    continue
                cleaned_parts.append(part)
            while cleaned_parts and not cleaned_parts[-1]:
                cleaned_parts.pop()
            meaningful = [
                part for index, part in enumerate(cleaned_parts)
                if part and part not in {"未确认", "未识别", "无明显原声对白", "事件推进：按画面顺序承接下一场动作"}
            ]
            if not meaningful:
                return ""
            return f"[{match.group('start')} -> {match.group('end')}] " + " | ".join(cleaned_parts)

        def clean_video_copywriting_recognition_result_text(self, text):
            text = self.clean_video_copywriting_ai_text(text)
            if not text:
                return ""
            cleaned_lines = []
            for raw in text.splitlines():
                line = raw.strip()
                if not line:
                    continue
                cleaned_line = self.clean_video_copywriting_timeline_noise_line(line)
                if not cleaned_line:
                    continue
                cleaned_lines.append(cleaned_line)
            return "\n".join(cleaned_lines).strip()
