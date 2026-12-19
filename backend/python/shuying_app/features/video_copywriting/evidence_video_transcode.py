# -*- coding: utf-8 -*-
"""Video copywriting story bucket local video transcoding helpers."""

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

from shuying_app.services.process_manager import (
    build_background_process_env,
    get_background_process_creationflags,
)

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
STORY_BUCKET_HARDWARE_ENCODERS = ("h264_nvenc", "h264_amf", "h264_qsv")
STORY_BUCKET_ENCODER_BY_VENDOR = {
    "nvidia": "h264_nvenc",
    "amd": "h264_amf",
    "intel": "h264_qsv",
}
STORY_BUCKET_ENCODER_POLICY_ALIASES = {
    "nvidia": "h264_nvenc",
    "cuda": "h264_nvenc",
    "nvenc": "h264_nvenc",
    "h264_nvenc": "h264_nvenc",
    "amd": "h264_amf",
    "radeon": "h264_amf",
    "amf": "h264_amf",
    "h264_amf": "h264_amf",
    "intel": "h264_qsv",
    "qsv": "h264_qsv",
    "quick_sync": "h264_qsv",
    "quicksync": "h264_qsv",
    "h264_qsv": "h264_qsv",
}


def _env_flag_enabled(name, default=False):
    value = os.environ.get(name, "").strip().lower()
    if not value:
        return bool(default)
    return value in {"1", "true", "yes", "on"}


def _get_story_bucket_encoder_policy():
    return str(
        os.environ.get("SHUYING_STORY_BUCKET_VIDEO_ENCODER")
        or os.environ.get("SHUYING_FFMPEG_ENCODER")
        or "auto"
    ).strip().lower()


def _parse_video_copywriting_kilobits(value, default=0):
    text = str(value or "").strip().lower()
    if not text:
        return int(default or 0)
    multiplier = 1.0
    if text.endswith("mbps"):
        multiplier = 1000.0
        text = text[:-4]
    elif text.endswith("m"):
        multiplier = 1000.0
        text = text[:-1]
    elif text.endswith("kbps"):
        text = text[:-4]
    elif text.endswith("k"):
        text = text[:-1]
    try:
        return max(1, int(round(float(text) * multiplier)))
    except (TypeError, ValueError):
        return int(default or 0)


def _format_video_copywriting_kilobits(value):
    try:
        return f"{max(1, int(round(float(value))))}k"
    except (TypeError, ValueError):
        return "1k"


def _probe_gpu_hardware_profile():
    try:
        from shuying_app.workers import asr_runtime

        return dict(asr_runtime.probe_gpu_hardware_profile() or {})
    except Exception:
        return {}


def _ordered_story_bucket_hardware_encoders(profile=None, policy=None):
    policy = str(policy if policy is not None else _get_story_bucket_encoder_policy()).strip().lower()
    if policy in {"cpu", "software", "libx264", "off", "disable", "disabled", "0", "false", "no"}:
        return []
    if policy in STORY_BUCKET_ENCODER_POLICY_ALIASES:
        return [STORY_BUCKET_ENCODER_POLICY_ALIASES[policy]]
    if policy in {"all", "auto_all", "probe_all"}:
        return list(STORY_BUCKET_HARDWARE_ENCODERS)

    profile = dict(profile or _probe_gpu_hardware_profile() or {})
    ordered = []
    for vendor in ("nvidia", "amd", "intel"):
        if profile.get(vendor):
            ordered.append(STORY_BUCKET_ENCODER_BY_VENDOR[vendor])
    return ordered or list(STORY_BUCKET_HARDWARE_ENCODERS)


def _ffmpeg_decode_hwaccel_name(decode_args):
    args = [str(item or "").strip() for item in (decode_args or [])]
    for index, item in enumerate(args):
        if item == "-hwaccel":
            try:
                return args[index + 1].lower()
            except IndexError:
                return ""
    return ""


def configure_evidence_video_transcode_dependencies(**deps):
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


class VideoCopywritingEvidenceVideoTranscodeMixin:
    def mark_video_copywriting_story_bucket_video_encoder_failed(self, encoder, reason=""):
        encoder = str(encoder or "").strip()
        if not encoder or encoder == "libx264":
            return
        failed = getattr(self, "_video_copywriting_story_bucket_failed_video_encoders", None)
        if not isinstance(failed, set):
            failed = set()
            self._video_copywriting_story_bucket_failed_video_encoders = failed
        if encoder in failed:
            return
        failed.add(encoder)
        try:
            text = str(reason or "").replace("\r", " ").replace("\n", " ").strip()
            detail = f"；原因：{text[:160]}" if text else ""
            self.append_backend_log(
                f"剧情桶视频硬件编码 {encoder} 当前不可用，后续片段跳过该编码器并改用兼容编码；证据质量不变{detail}",
                level="WARN",
            )
        except Exception:
            pass

    def get_video_copywriting_story_bucket_video_encoder_candidates(self, ffmpeg):
        disabled = _env_flag_enabled("SHUYING_DISABLE_STORY_BUCKET_HWENC")
        encoders = set()
        if not disabled:
            cached = getattr(self, "_video_copywriting_story_bucket_video_encoders", None)
            if isinstance(cached, set):
                encoders = set(cached)
            else:
                creationflags = get_background_process_creationflags()
                try:
                    result = subprocess.run(
                        [str(ffmpeg), "-hide_banner", "-encoders"],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        creationflags=creationflags,
                        env=build_background_process_env(thread_budget=2),
                        timeout=8,
                    )
                    output = result.stdout or ""
                    for encoder in STORY_BUCKET_HARDWARE_ENCODERS:
                        if encoder in output:
                            encoders.add(encoder)
                except Exception:
                    encoders = set()
                self._video_copywriting_story_bucket_video_encoders = set(encoders)
        candidates = []
        failed = getattr(self, "_video_copywriting_story_bucket_failed_video_encoders", None)
        failed = failed if isinstance(failed, set) else set()
        for encoder in _ordered_story_bucket_hardware_encoders():
            if encoder in encoders and encoder not in failed:
                candidates.append(encoder)
        candidates.append("libx264")
        unique = []
        seen = set()
        for encoder in candidates:
            if encoder in seen:
                continue
            seen.add(encoder)
            unique.append(encoder)
        return unique

    def get_video_copywriting_story_bucket_video_pipeline_plan(self, total_items=1, encoder=""):
        try:
            from shuying_app.workers.resource_planner_resources import (
                get_video_copywriting_story_bucket_video_pipeline_plan,
            )

            return get_video_copywriting_story_bucket_video_pipeline_plan(
                total_items,
                encoder=encoder,
                limit=6,
            )
        except Exception:
            return {"workers": 2, "transcode_workers": 1, "ffmpeg_threads": 2}

    def get_video_copywriting_story_bucket_video_threads(self, encoder=""):
        mode = os.environ.get("SHUYING_LOCAL_EVIDENCE_PIPELINE", "").strip().lower()
        default = 1 if mode in {"stagger", "smooth", "safe"} else 2
        raw = os.environ.get("SHUYING_STORY_BUCKET_VIDEO_FFMPEG_THREADS", "").strip()
        if raw:
            try:
                return max(1, min(int(float(raw)), 4))
            except (TypeError, ValueError):
                pass
        if mode in {"stagger", "smooth", "safe"}:
            return default
        try:
            plan = self.get_video_copywriting_story_bucket_video_pipeline_plan(encoder=encoder)
            return max(1, min(int(plan.get("ffmpeg_threads") or default), 8))
        except Exception:
            pass
        return default

    def mark_video_copywriting_story_bucket_decode_hwaccel_failed(self, video_path, decode_args, reason=""):
        hwaccel = _ffmpeg_decode_hwaccel_name(decode_args)
        if not hwaccel:
            return
        try:
            video_key = str(Path(video_path).resolve()).casefold()
        except OSError:
            video_key = str(video_path or "").casefold()
        failed = getattr(self, "_video_copywriting_story_bucket_failed_decode_hwaccels", None)
        if not isinstance(failed, set):
            failed = set()
            self._video_copywriting_story_bucket_failed_decode_hwaccels = failed
        key = (video_key, hwaccel)
        if key in failed:
            return
        failed.add(key)
        try:
            text = str(reason or "").replace("\r", " ").replace("\n", " ").strip()
            detail = f"；原因：{text[:160]}" if text else ""
            self.append_backend_log(
                f"剧情桶视频硬件解码 {hwaccel} 对当前素材不可用，已自动改用下一个解码方案；证据质量不变{detail}",
                level="WARN",
            )
        except Exception:
            pass

    def get_video_copywriting_story_bucket_video_decode_attempts(self, ffmpeg, video_path=None, thread_limit=None):
        thread_limit = max(1, int(thread_limit or self.get_video_copywriting_story_bucket_video_threads() or 1))
        mode = os.environ.get("SHUYING_STORY_BUCKET_VIDEO_HWDECODE", "auto").strip().lower()
        if mode in {"0", "false", "off", "none", "cpu", "disable", "disabled"}:
            return [["-threads", str(thread_limit)]]
        try:
            from shuying_app.workers.resource_planner_ffmpeg import get_ffmpeg_decode_attempts

            attempts = get_ffmpeg_decode_attempts(ffmpeg, thread_limit=thread_limit)
        except Exception:
            attempts = [["-threads", str(thread_limit)]]
        try:
            video_key = str(Path(video_path).resolve()).casefold() if video_path else ""
        except OSError:
            video_key = str(video_path or "").casefold()
        failed = getattr(self, "_video_copywriting_story_bucket_failed_decode_hwaccels", None)
        failed = failed if isinstance(failed, set) else set()
        unique = []
        seen = set()
        for args in attempts or ():
            args = [str(item) for item in (args or [])]
            hwaccel = _ffmpeg_decode_hwaccel_name(args)
            if hwaccel and (video_key, hwaccel) in failed:
                continue
            key = tuple(args)
            if key in seen:
                continue
            seen.add(key)
            unique.append(args)
        software_args = ["-threads", str(thread_limit)]
        if tuple(software_args) not in seen:
            unique.append(software_args)
        return unique or [software_args]

    def get_video_copywriting_story_bucket_video_bitrates(self, length):
        try:
            seconds = max(float(length or 0.0), 1.0)
        except (TypeError, ValueError):
            seconds = 1.0
        configured_video = _parse_video_copywriting_kilobits(
            VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE,
            default=420,
        )
        configured_audio = _parse_video_copywriting_kilobits(
            VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE,
            default=64,
        )
        effective_limit_getter = getattr(
            self,
            "get_video_copywriting_story_bucket_effective_inline_video_max_bytes",
            None,
        )
        if callable(effective_limit_getter):
            try:
                inline_limit = int(effective_limit_getter() or 0)
            except (TypeError, ValueError):
                inline_limit = 0
        else:
            inline_limit = 0
        if inline_limit <= 0:
            try:
                inline_limit = int(float(os.environ.get("SHUYING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES", "") or VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES))
            except (TypeError, ValueError):
                inline_limit = int(VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES)
        inline_limit = max(512 * 1024, inline_limit)
        if seconds >= 90.0:
            safety_ratio = 0.78
        elif seconds >= 60.0:
            safety_ratio = 0.82
        else:
            safety_ratio = 0.88
        target_media_bytes = int(inline_limit * safety_ratio)
        minimum_total_kbps = 28 if seconds >= 90.0 else (36 if seconds >= 60.0 else 64)
        target_total_kbps = max(minimum_total_kbps, int((target_media_bytes * 8) / (seconds * 1000)))
        if seconds >= 90.0 or target_total_kbps < 44:
            audio_floor = 10
            video_floor = 12
            container_reserve = 4
        elif seconds >= 60.0 or target_total_kbps < 72:
            audio_floor = 12
            video_floor = 18
            container_reserve = 6
        else:
            audio_floor = 24
            video_floor = 32
            container_reserve = 8
        audio_kbps = min(configured_audio, max(audio_floor, int(target_total_kbps * 0.24)))
        video_budget = max(video_floor, target_total_kbps - audio_kbps - container_reserve)
        video_kbps = max(video_floor, min(configured_video, video_budget))
        maxrate_kbps = max(video_kbps + max(6, container_reserve * 2), int(round(video_kbps * 1.35)))
        bufsize_kbps = max(maxrate_kbps * 2, int(round(video_kbps * 2.4)))
        return {
            "video": _format_video_copywriting_kilobits(video_kbps),
            "audio": _format_video_copywriting_kilobits(audio_kbps),
            "maxrate": _format_video_copywriting_kilobits(maxrate_kbps),
            "bufsize": _format_video_copywriting_kilobits(bufsize_kbps),
            "target_inline_bytes": inline_limit,
        }

    def build_video_copywriting_story_bucket_video_transcode_command(self, ffmpeg, video_path, local_path, start, length, encoder, decode_args=None):
        scale_filter = f"scale=min({int(VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH)}\\,iw):-2"
        bitrate_plan = self.get_video_copywriting_story_bucket_video_bitrates(length)
        audio_kbps = _parse_video_copywriting_kilobits(bitrate_plan.get("audio"), default=24)
        audio_sample_rate = "22050" if audio_kbps <= 12 else "44100"
        command = [
            str(ffmpeg),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-nostdin",
        ]
        if decode_args is None:
            command.extend(["-threads", str(self.get_video_copywriting_story_bucket_video_threads(encoder))])
        else:
            command.extend(str(item) for item in (decode_args or []))
        command.extend(
            [
            "-ss",
            f"{start:.3f}",
            "-t",
            f"{length:.3f}",
            "-i",
            str(video_path),
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            "-vf",
            scale_filter,
            "-c:v",
            str(encoder),
            ]
        )
        if encoder == "h264_nvenc":
            command.extend(
                [
                    "-preset",
                    "fast",
                    "-b:v",
                    bitrate_plan["video"],
                    "-maxrate",
                    bitrate_plan["maxrate"],
                    "-bufsize",
                    bitrate_plan["bufsize"],
                    "-pix_fmt",
                    "yuv420p",
                ]
            )
        elif encoder == "h264_qsv":
            command.extend(
                [
                    "-preset",
                    "veryfast",
                    "-b:v",
                    bitrate_plan["video"],
                    "-maxrate",
                    bitrate_plan["maxrate"],
                    "-bufsize",
                    bitrate_plan["bufsize"],
                ]
            )
        elif encoder == "h264_amf":
            command.extend(
                [
                    "-quality",
                    "speed",
                    "-b:v",
                    bitrate_plan["video"],
                    "-maxrate",
                    bitrate_plan["maxrate"],
                    "-bufsize",
                    bitrate_plan["bufsize"],
                ]
            )
        else:
            command.extend(
                [
                    "-preset",
                    "veryfast",
                    "-b:v",
                    bitrate_plan["video"],
                    "-maxrate",
                    bitrate_plan["maxrate"],
                    "-bufsize",
                    bitrate_plan["bufsize"],
                    "-pix_fmt",
                    "yuv420p",
                ]
            )
        command.extend(
            [
                "-c:a",
                "aac",
                "-b:a",
                bitrate_plan["audio"],
                "-ac",
                "1",
                "-ar",
                audio_sample_rate,
                # No ``+faststart``: it is a post-encode rewrite of the whole
                # file, and on the 2026-11-18 runs it left every proxy with a
                # moov-sized gap — mdat declared 40-70KB past the real end.  The
                # provider answered each one with 400 INVALID_ARGUMENT.  A plain
                # moov-after-mdat file is read by the same inline-video path;
                # complete bytes matter more than box ordering.
                str(local_path),
            ]
        )
        return command

    def transcode_video_copywriting_story_bucket_video_file(self, video_path, local_path, start, length, expected_duration, task_id):
        if not local_path:
            return None
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg:
            return None
        if task_id != getattr(self, "video_copywriting_task_id", None):
            return None
        try:
            start = max(float(start or 0.0), 0.0)
            length = max(float(length or 0.0), 0.05)
            expected_duration = max(float(expected_duration or length), 0.05)
        except (TypeError, ValueError):
            return None
        creationflags = get_background_process_creationflags()
        local_path = Path(local_path)
        local_path.parent.mkdir(parents=True, exist_ok=True)

        def remove_incomplete_video():
            for candidate in (local_path, self.get_video_copywriting_story_bucket_video_meta_path(local_path)):
                try:
                    if candidate and Path(candidate).exists():
                        Path(candidate).unlink()
                except OSError:
                    pass

        for encoder in self.get_video_copywriting_story_bucket_video_encoder_candidates(ffmpeg):
            thread_budget = max(2, self.get_video_copywriting_story_bucket_video_threads(encoder))
            for decode_args in self.get_video_copywriting_story_bucket_video_decode_attempts(
                ffmpeg,
                video_path=video_path,
                thread_limit=thread_budget,
            ):
                decode_hwaccel = _ffmpeg_decode_hwaccel_name(decode_args)
                transcode_command = self.build_video_copywriting_story_bucket_video_transcode_command(
                    ffmpeg,
                    video_path,
                    local_path,
                    start,
                    length,
                    encoder,
                    decode_args=decode_args,
                )
                try:
                    result = subprocess.run(
                        transcode_command,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.PIPE,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        creationflags=creationflags,
                        env=build_background_process_env(thread_budget=thread_budget),
                        timeout=max(60, min(900, length * 8 + 60)),
                    )
                    if result.returncode == 0:
                        self.write_video_copywriting_story_bucket_video_file_meta(local_path, expected_duration)
                    if result.returncode == 0 and self.is_video_copywriting_story_bucket_video_file_ready(local_path, expected_duration):
                        if (encoder != "libx264" or decode_hwaccel) and not getattr(self, "_video_copywriting_story_bucket_hw_path_logged", False):
                            self._video_copywriting_story_bucket_hw_path_logged = True
                            decode_label = decode_hwaccel or "software"
                            encode_label = encoder
                            try:
                                self.append_backend_log(
                                    f"剧情桶视频已启用硬件优先路径：硬解 {decode_label}，编码 {encode_label}；不减少证据数据量。"
                                )
                            except Exception:
                                pass
                        return local_path
                    stderr_text = (result.stderr or "")[-500:] or f"ffmpeg exited with code {result.returncode}"
                    if decode_hwaccel:
                        self.mark_video_copywriting_story_bucket_decode_hwaccel_failed(video_path, decode_args, stderr_text)
                        remove_incomplete_video()
                        continue
                    if encoder != "libx264":
                        self.mark_video_copywriting_story_bucket_video_encoder_failed(
                            encoder,
                            stderr_text,
                        )
                except Exception as error:
                    if decode_hwaccel:
                        self.mark_video_copywriting_story_bucket_decode_hwaccel_failed(video_path, decode_args, str(error))
                        remove_incomplete_video()
                        continue
                    if encoder != "libx264":
                        self.mark_video_copywriting_story_bucket_video_encoder_failed(encoder, str(error))
                break
            remove_incomplete_video()
        if os.environ.get("SHUYING_STORY_BUCKET_VIDEO_ALLOW_COPY_FALLBACK", "").strip().lower() not in {"1", "true", "yes", "on"}:
            return None
        copy_command = [
            str(ffmpeg),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-nostdin",
            "-ss",
            f"{start:.3f}",
            "-t",
            f"{length:.3f}",
            "-i",
            str(video_path),
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            "-c",
            "copy",
            "-avoid_negative_ts",
            "make_zero",
            str(local_path),
        ]
        try:
            result = subprocess.run(
                copy_command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
                env=build_background_process_env(thread_budget=2),
                timeout=max(18, min(240, length * 3 + 18)),
            )
            if result.returncode == 0:
                self.write_video_copywriting_story_bucket_video_file_meta(local_path, expected_duration)
            if result.returncode == 0 and self.is_video_copywriting_story_bucket_video_file_ready(local_path, expected_duration):
                return local_path
        except Exception:
            pass
        remove_incomplete_video()
        return None

    def prepare_video_copywriting_story_bucket_local_video_file(self, video_path, item, prefix, task_id):
        local_path, _key, start, end = self.build_video_copywriting_story_bucket_video_paths(video_path, item, prefix)
        if not local_path:
            return None
        expected_duration = max(end - start, 0.05)
        try:
            if self.is_video_copywriting_story_bucket_video_file_ready(local_path, expected_duration):
                return local_path
        except OSError:
            pass
        return self.transcode_video_copywriting_story_bucket_video_file(
            video_path,
            local_path,
            start,
            expected_duration,
            expected_duration,
            task_id,
        )
