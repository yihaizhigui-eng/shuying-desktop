# -*- coding: utf-8 -*-
"""AI audio calibration for ASR evidence.

This layer asks an audio-capable model to listen to short movie dialogue spans.
It does not rewrite or "fix" dialogue locally; it only promotes model-heard
audio text into the verbatim dialogue pool and demotes unverified ASR text.
"""

from __future__ import annotations

import base64
import concurrent.futures
import difflib
import hashlib
import json
import math
import os
import re
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path

from shuying_app.services.process_manager import get_background_process_creationflags
from shuying_app.services.ai_gateway_task_profiles import get_ai_task_hard_timeout_slack
from shuying_app.features.video_copywriting.output_budget import (
    build_video_copywriting_audio_calibration_output_shape,
    plan_video_copywriting_output_budget,
)
from shuying_app.features.video_copywriting.asr_noise import (
    assess_video_copywriting_asr_dialogue_quality,
)
from shuying_app.features.video_copywriting.audio_calibration_gate import (
    evaluate_video_copywriting_audio_calibration_gate,
)
from .chat_ai_calls_transport import call_video_copywriting_ai_with_deadline

_deps = {}
BASE_DIR = Path(".")
AIManager = None
_AUDIO_CALIBRATION_CACHE_VERSION = "ai-audio-calibration-v4-strict-audio-only"
_AUDIO_CALIBRATION_DEFAULT_GROUP_SECONDS = 135.0
_AUDIO_CALIBRATION_MAX_GROUP_SECONDS = 210.0
_AUDIO_CALIBRATION_DEFAULT_GROUP_LINES = 80
_AUDIO_CALIBRATION_MAX_GROUP_LINES = 140
_AUDIO_CALIBRATION_DEFAULT_GAP_SECONDS = 12.0
_AUDIO_CALIBRATION_MAX_GAP_SECONDS = 42.0
_AUDIO_CALIBRATION_CLIENT_DIRECT_ROUTE = "local_video_bucket_inline"
_AUDIO_CALIBRATION_RELAY_ROUTE = "local_video_bucket_relay_url"
_AUDIO_CALIBRATION_GEMINI_FILE_ROUTE = "local_video_bucket_gemini_file_uri"
_AUDIO_CALIBRATION_BUCKET_ROUTE = "user_bucket_signed_url"
_AUDIO_CALIBRATION_MEDIA_ROUTES = frozenset(
    {
        _AUDIO_CALIBRATION_CLIENT_DIRECT_ROUTE,
        _AUDIO_CALIBRATION_RELAY_ROUTE,
        _AUDIO_CALIBRATION_GEMINI_FILE_ROUTE,
        _AUDIO_CALIBRATION_BUCKET_ROUTE,
    }
)
_AUDIO_CALIBRATION_REMOTE_ROUTES = frozenset(
    {
        _AUDIO_CALIBRATION_RELAY_ROUTE,
        _AUDIO_CALIBRATION_GEMINI_FILE_ROUTE,
        _AUDIO_CALIBRATION_BUCKET_ROUTE,
    }
)
_AUDIO_CALIBRATION_REMOTE_SOURCE_MARKERS = (
    "ai_audio_calibration",
    "asr_ai_audio",
    "cloud",
    "files_api",
    "modelapi",
    "remote",
    "shuying_api",
)


def configure_video_copywriting_media_audio_ai_calibration_dependencies(**deps):
    global BASE_DIR, AIManager
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    AIManager = deps.get("AIManager", AIManager)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting AI audio calibration dependency not configured: {name}")
    return value


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_ffmpeg_worker_threads(*args, **kwargs):
    return _dep("get_ffmpeg_worker_threads")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


def _env_bool(name, default=True):
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return bool(default)
    if raw in {"0", "false", "off", "no", "disable", "disabled"}:
        return False
    if raw in {"1", "true", "on", "yes", "enable", "enabled"}:
        return True
    return bool(default)


def _env_int(name, default, min_value, max_value):
    try:
        value = int(os.environ.get(name, "").strip() or default)
    except (TypeError, ValueError):
        value = int(default)
    return max(min(int(value), int(max_value)), int(min_value))


def _env_int_optional(name, default, min_value, max_value):
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(float(raw))
    except (TypeError, ValueError):
        return default
    return max(min(int(value), int(max_value)), int(min_value))


def _env_float(name, default, min_value, max_value):
    raw = os.environ.get(name, "").strip()
    try:
        value = float(raw) if raw else float(default)
    except (TypeError, ValueError):
        value = float(default)
    return max(min(float(value), float(max_value)), float(min_value))


def _seconds_text(seconds):
    seconds = max(float(seconds or 0.0), 0.0)
    minutes = int(seconds // 60)
    rem = seconds - minutes * 60
    return f"{minutes:02d}:{rem:06.3f}"


def _clean_text(text):
    text = _repair_mojibake_text(str(text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"^[\-\*\d\.\s、]+", "", text).strip()
    return text


def _contains_spoken_text(text):
    return bool(re.search(r"[\w\u4e00-\u9fff]", str(text or ""), flags=re.UNICODE))


def _looks_like_non_dialogue_credit_text(text):
    raw = _clean_text(text)
    if not raw:
        return False
    compact = re.sub(r"[^\w\u4e00-\u9fff]+", "", raw, flags=re.UNICODE).casefold()
    if not compact:
        return False
    latin_credit_markers = (
        "subtitle",
        "subtitles",
        "subbed",
        "translatedby",
        "timingby",
        "syncby",
        "subtitlesby",
    )
    cjk_credit_markers = (
        "\u5b57\u5e55",
        "\u65f6\u95f4\u8f74",
        "\u540e\u671f",
        "\u538b\u5236",
        "\u4ec5\u4f9b\u5b66\u4e60",
    )
    mojibake_credit_markers = (
        "???",
        "????",
        "???",
        "????",
    )
    if any(marker in compact for marker in latin_credit_markers):
        return True
    if any(marker in compact for marker in cjk_credit_markers):
        return True
    return any(marker in compact for marker in mojibake_credit_markers)


def _split_calibrated_text_for_timing(text, duration, max_parts=12):
    text = _clean_text(text)
    duration = max(float(duration or 0.0), 0.0)
    if len(text) < 60 or duration < 6.0:
        return [text] if text else []
    strong_units = [part.strip() for part in re.split(r"(?<=[\u3002\uff01\uff1f!?;\uff1b])", text) if part.strip()]
    units = []
    for unit in strong_units or [text]:
        if len(unit) > 42 and re.search(r"[,\uff0c]", unit):
            units.extend(part.strip() for part in re.split(r"(?<=[,\uff0c])", unit) if part.strip())
        else:
            units.append(unit)
    units = [unit for unit in units if unit]
    if len(units) <= 1:
        return [text]
    target_parts = max(2, min(int(math.ceil(duration / 4.5)), int(max_parts or 12)))
    while len(units) > target_parts:
        merge_index = min(
            range(len(units) - 1),
            key=lambda index: len(units[index]) + len(units[index + 1]),
        )
        units[merge_index : merge_index + 2] = [units[merge_index] + units[merge_index + 1]]
    return units


def _repair_mojibake_text(text):
    current = str(text or "")
    if not current:
        return ""
    if not re.search(r"[ÃÂÄÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖÙÚÛÜÝßàáâãäåæçèéêëìíîïðñòóôõöùúûüýÿ]", current):
        return current
    try:
        repaired = current.encode("latin1", errors="ignore").decode("utf-8", errors="ignore")
    except Exception:
        return current
    current_cjk = len(re.findall(r"[\u4e00-\u9fff]", current))
    repaired_cjk = len(re.findall(r"[\u4e00-\u9fff]", repaired))
    return repaired if repaired_cjk > current_cjk else current


def _text_hash(text):
    return hashlib.sha1(str(text or "").encode("utf-8", errors="ignore")).hexdigest()[:16]


def _compact_alignment_text(text):
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", str(text or "").lower())


def _alignment_similarity(left, right):
    left_norm = _compact_alignment_text(left)
    right_norm = _compact_alignment_text(right)
    if not left_norm or not right_norm:
        return 0.0
    score = difflib.SequenceMatcher(None, left_norm, right_norm).ratio()
    if left_norm in right_norm or right_norm in left_norm:
        score = max(score, 0.82)
    return score


def _parse_json_object(text):
    raw = str(text or "").strip()
    if not raw:
        return {}
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I).strip()
        raw = re.sub(r"\s*```$", "", raw).strip()
    try:
        return json.loads(raw)
    except Exception:
        pass
    match = re.search(r"\{.*\}", raw, flags=re.S)
    if match:
        try:
            return json.loads(match.group(0))
        except Exception:
            return {}
    return {}

def _get_audio_calibration_adaptive_group_seconds(duration=None):
    configured = os.environ.get("SHUYING_ASR_AI_CALIBRATION_GROUP_SECONDS", "").strip()
    try:
        value = float(configured) if configured else None
    except (TypeError, ValueError):
        value = None
    if value is not None:
        return max(4.0, min(float(value), _AUDIO_CALIBRATION_MAX_GROUP_SECONDS))
    try:
        duration_value = float(duration or 0.0)
    except (TypeError, ValueError):
        duration_value = 0.0
    duration_value = max(duration_value, 0.0)
    if duration_value <= 10 * 60:
        value = 60.0
    elif duration_value <= 30 * 60:
        progress = (duration_value - 10 * 60) / max(20 * 60, 1.0)
        value = 60.0 + 55.0 * max(0.0, min(progress, 1.0))
    elif duration_value <= 90 * 60:
        progress = (duration_value - 30 * 60) / max(60 * 60, 1.0)
        value = 115.0 + 35.0 * max(0.0, min(progress, 1.0))
    else:
        long_units = max((duration_value / 60.0 - 90.0) / 30.0, 0.0)
        value = 150.0 + min(42.0, math.log1p(long_units) * 16.0)
    return max(4.0, min(float(value), _AUDIO_CALIBRATION_MAX_GROUP_SECONDS))


def _get_audio_calibration_max_group_seconds(duration=None):
    return _get_audio_calibration_adaptive_group_seconds(duration)


def _get_audio_calibration_adaptive_gap_seconds(duration=None):
    configured = os.environ.get("SHUYING_ASR_AI_CALIBRATION_GAP_SECONDS", "").strip()
    try:
        value = float(configured) if configured else None
    except (TypeError, ValueError):
        value = None
    if value is not None:
        return max(0.15, min(float(value), _AUDIO_CALIBRATION_MAX_GAP_SECONDS))
    try:
        duration_value = float(duration or 0.0)
    except (TypeError, ValueError):
        duration_value = 0.0
    duration_value = max(duration_value, 0.0)
    if duration_value <= 10 * 60:
        value = _AUDIO_CALIBRATION_DEFAULT_GAP_SECONDS
    elif duration_value <= 30 * 60:
        progress = (duration_value - 10 * 60) / max(20 * 60, 1.0)
        value = 12.0 + 10.0 * max(0.0, min(progress, 1.0))
    else:
        long_minutes = max(duration_value / 60.0 - 30.0, 0.0)
        value = 22.0 + math.sqrt(long_minutes) * 1.7
    return max(0.15, min(float(value), _AUDIO_CALIBRATION_MAX_GAP_SECONDS))


def _get_audio_calibration_max_segment_seconds(duration=None):
    default = _get_audio_calibration_max_group_seconds(duration)
    try:
        value = float(os.environ.get("SHUYING_ASR_AI_CALIBRATION_MAX_SEGMENT_SECONDS", "") or default)
    except (TypeError, ValueError):
        value = default
    return max(4.0, min(float(value), _AUDIO_CALIBRATION_MAX_GROUP_SECONDS))


def _get_audio_calibration_group_duration_seconds(group):
    current = group if isinstance(group, dict) else {}
    try:
        start = float(current.get("start", 0.0) or 0.0)
        end = float(current.get("end", start) or start)
    except (TypeError, ValueError):
        return 0.0
    duration = max(end - start, 0.0)
    return duration if math.isfinite(duration) else 0.0


def _get_audio_calibration_request_timeout(group):
    duration = _get_audio_calibration_group_duration_seconds(group)
    dynamic_default = int(math.ceil(max(75.0, min(180.0, 45.0 + duration * 0.72))))
    return _env_int("SHUYING_ASR_AI_CALIBRATION_TIMEOUT", dynamic_default, 30, 180)


def _get_audio_calibration_upload_format(path=None):
    suffix = Path(path).suffix.lower().lstrip(".") if path else ""
    if suffix in {"mp3", "wav"}:
        return suffix
    configured = os.environ.get("SHUYING_ASR_AI_CALIBRATION_AUDIO_FORMAT", "").strip().lower()
    if configured in {"mp3", "wav"}:
        return configured
    return "mp3"


def _get_audio_calibration_mime_type(path=None):
    audio_format = _get_audio_calibration_upload_format(path)
    if audio_format == "mp3":
        return "audio/mpeg"
    if audio_format == "wav":
        return "audio/wav"
    return f"audio/{audio_format}"


def _get_audio_calibration_mp3_bitrate():
    value = os.environ.get("SHUYING_ASR_AI_CALIBRATION_MP3_BITRATE", "").strip() or "32k"
    value = value.lower()
    if re.fullmatch(r"(24|32|40|48|56|64)k", value):
        return value
    return "32k"


def build_video_copywriting_audio_calibration_response_format(group):
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "video_copywriting_audio_calibration",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["language", "segments"],
                "properties": {
                    "language": {"type": "string"},
                    "segments": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["text", "confidence"],
                            "properties": {
                                "text": {"type": "string"},
                                "confidence": {
                                    "type": "string",
                                    "enum": ["high", "medium", "low"],
                                },
                            },
                        },
                    },
                },
            },
        },
    }


_AUDIO_CALIBRATION_TOP_LEVEL_KEYS = frozenset({"language", "segments"})
_AUDIO_CALIBRATION_SEGMENT_KEYS = frozenset({"text", "confidence"})
_AUDIO_CALIBRATION_CONFIDENCE_VALUES = frozenset({"high", "medium", "low"})


def _looks_like_creative_audio_calibration_output(text):
    raw = _clean_text(text)
    if not raw:
        return False
    lowered = raw.casefold()
    markers = (
        "story",
        "plot",
        "scene",
        "camera",
        "narration",
        "summary",
        "character",
        "action",
        "decides",
        "therefore",
        "\u5267\u60c5",
        "\u753b\u9762",
        "\u955c\u5934",
        "\u65c1\u767d",
        "\u89e3\u8bf4",
        "\u89d2\u8272",
        "\u53d1\u751f",
        "\u51b3\u5b9a",
    )
    marker_count = sum(1 for marker in markers if marker in lowered)
    bracketed_role = bool(re.search(r"[\[\(\u3010][^\]\)\u3011]{1,24}[\]\)\u3011]", raw))
    long_narrative = len(raw) >= 80 and marker_count >= 1
    damaged_non_json_prose = raw.count("\ufffd") >= 12 and len(raw) >= 32
    return bool(
        marker_count >= 2
        or (bracketed_role and marker_count >= 1 and len(raw) >= 20)
        or (bracketed_role and len(raw) >= 40)
        or long_narrative
        or damaged_non_json_prose
    )


def _audio_calibration_schema_error(data):
    if not isinstance(data, dict) or not data:
        return "schema_invalid", "audio_model_schema_invalid"
    extra_top_level = set(data) - _AUDIO_CALIBRATION_TOP_LEVEL_KEYS
    if extra_top_level:
        return "schema_invalid", "audio_model_schema_extra_fields"
    if "language" not in data or not isinstance(data.get("language"), str):
        return "schema_invalid", "audio_model_language_invalid"
    segments = data.get("segments")
    if not isinstance(segments, list):
        return "schema_invalid", "audio_model_segments_missing"
    for item in segments:
        if not isinstance(item, dict):
            return "schema_invalid", "audio_model_segment_invalid"
        extra_segment_keys = set(item) - _AUDIO_CALIBRATION_SEGMENT_KEYS
        if extra_segment_keys:
            return "schema_invalid", "audio_model_segment_extra_fields"
        if "text" not in item or not isinstance(item.get("text"), str):
            return "schema_invalid", "audio_model_segment_text_invalid"
        confidence = item.get("confidence")
        if not isinstance(confidence, str) or confidence not in _AUDIO_CALIBRATION_CONFIDENCE_VALUES:
            return "schema_invalid", "audio_model_segment_confidence_invalid"
    return "", ""


def _audio_calibration_failure_payload(raw_text, data):
    raw_text = _repair_mojibake_text(str(raw_text or "")).strip()
    if not raw_text:
        return "empty_response", "audio_model_empty_response"
    if not isinstance(data, dict) or not data:
        if _looks_like_creative_audio_calibration_output(raw_text):
            return "creative_output", "audio_model_creative_output_not_verbatim_json"
        return "schema_invalid", "audio_model_schema_invalid"
    error_code, error = _audio_calibration_schema_error(data)
    if error_code:
        return error_code, error
    return "empty_result", "audio_model_empty_result"


class VideoCopywritingMediaAudioAICalibrationMixin:
    def is_video_copywriting_audio_ai_calibration_enabled(self):
        return _env_bool("SHUYING_ASR_AI_AUDIO_CALIBRATION", True)

    def resolve_video_copywriting_audio_calibration_media_route(self, media_transport_route=None):
        requested_route = str(media_transport_route or "").strip()
        route_state = getattr(self, "video_copywriting_media_route_state", None)
        locked_route = ""
        if isinstance(route_state, dict) and route_state.get("locked"):
            locked_route = str(route_state.get("media_transport_route") or "").strip()
        instance_route = str(
            getattr(self, "video_copywriting_media_transport_route", "") or ""
        ).strip()
        if requested_route and locked_route and requested_route != locked_route:
            raise RuntimeError(
                "音频校准媒体路线与任务入口锁定状态不一致，已停止识别；"
                f"入口={locked_route}，请求={requested_route}。"
            )
        if locked_route and instance_route and locked_route != instance_route:
            raise RuntimeError("音频校准任务内媒体路线状态不一致，已停止识别。")
        route = requested_route or locked_route or instance_route
        if route not in _AUDIO_CALIBRATION_MEDIA_ROUTES:
            raise RuntimeError(
                "音频校准媒体路线未明确锁定，已停止识别；"
                "必须显式使用 local_video_bucket_inline 或 user_bucket_signed_url。"
            )
        return route

    def require_video_copywriting_bucket_audio_calibration_route(self, route):
        active_route = self.resolve_video_copywriting_audio_calibration_media_route(route)
        if active_route not in _AUDIO_CALIBRATION_REMOTE_ROUTES:
            raise RuntimeError(
                "无桶路线禁止构造或发送音频媒体：不得使用 Base64、input_audio、audio URL、"
                "Files 上传或述影 API 音频校准。"
            )
        return active_route

    def _is_video_copywriting_local_audio_source(self, item):
        item = item if isinstance(item, dict) else {}
        source_text = " ".join(
            str(item.get(key) or "").strip().casefold()
            for key in ("source", "subtitle_source", "text_source", "timing_source")
        )
        calibration = item.get("asr_ai_calibration")
        if isinstance(calibration, dict):
            source_text += " " + str(calibration.get("source") or "").strip().casefold()
        return not any(marker in source_text for marker in _AUDIO_CALIBRATION_REMOTE_SOURCE_MARKERS)

    def build_video_copywriting_local_audio_calibration_policy(
        self,
        audio_segments,
        subtitles=None,
        duration=None,
    ):
        segments = self.sanitize_video_copywriting_audio_calibration_segments(
            audio_segments or [],
            duration=duration,
        )
        if not segments:
            return {
                "eligible": False,
                "reason": "empty_local_asr",
                "segments": [],
                "source_lines": 0,
                "timeline_span_ratio": 0.0,
                "lines_per_minute": 0.0,
                "speaker_lines": 0,
                "speaker_ratio": 0.0,
            }
        non_local_lines = sum(
            1 for item in segments if not self._is_video_copywriting_local_audio_source(item)
        )
        if non_local_lines:
            return {
                "eligible": False,
                "reason": "non_local_audio_evidence",
                "segments": segments,
                "source_lines": len(segments),
                "non_local_lines": non_local_lines,
                "timeline_span_ratio": 0.0,
                "lines_per_minute": 0.0,
                "speaker_lines": 0,
                "speaker_ratio": 0.0,
            }

        try:
            duration_value = max(float(duration or 0.0), 0.0)
        except (TypeError, ValueError):
            duration_value = 0.0
        span_start = min(float(item.get("start", 0.0) or 0.0) for item in segments)
        span_end = max(float(item.get("end", 0.0) or 0.0) for item in segments)
        span_seconds = max(span_end - span_start, 0.0)
        measured_duration = duration_value if duration_value > 1.0 else span_seconds
        span_ratio = span_seconds / measured_duration if measured_duration > 1.0 else 1.0
        minutes = max((measured_duration or span_seconds) / 60.0, 1.0)
        density = len(segments) / minutes
        dynamic_min_lines = max(2, min(120, int(math.ceil(max(measured_duration, 60.0) / 180.0))))
        min_lines = _env_int(
            "SHUYING_ASR_LOCAL_CALIBRATION_MIN_LINES",
            dynamic_min_lines,
            1,
            1200,
        )
        min_span_ratio = _env_float(
            "SHUYING_ASR_LOCAL_CALIBRATION_MIN_SPAN_RATIO",
            0.55,
            0.10,
            0.98,
        )
        min_density = _env_float(
            "SHUYING_ASR_LOCAL_CALIBRATION_MIN_LINES_PER_MINUTE",
            0.60,
            0.05,
            12.0,
        )
        speaker_lines = sum(
            1
            for item in segments
            if item.get("speaker") not in (None, "")
            or item.get("speaker_id") not in (None, "")
            or item.get("speaker_track") not in (None, "")
        )
        speaker_ratio = speaker_lines / max(len(segments), 1)
        speaker_meta = getattr(self, "video_copywriting_speaker_track_meta", None)
        speaker_mode = (
            str(speaker_meta.get("mode") or "").strip().casefold()
            if isinstance(speaker_meta, dict)
            else ""
        )
        speaker_fallback = any(
            marker in speaker_mode for marker in ("fallback", "heuristic", "rule_energy")
        )
        speaker_fusion_enabled = bool(
            not speaker_fallback
            and (
                speaker_lines
                or (isinstance(speaker_meta, dict) and speaker_meta.get("enabled"))
            )
        )
        subtitle_policy = self.build_video_copywriting_subtitle_asr_alignment_policy(
            segments,
            subtitles,
            duration=duration,
        )
        trusted_subtitles = list(subtitle_policy.get("subtitles") or [])
        overlap_window = _env_float("SHUYING_ASR_SUBTITLE_ALIGNMENT_WINDOW_SECONDS", 1.20, 0.0, 6.0)
        confirmed_lines = 0
        quality_rows = []
        for item in segments:
            start = float(item.get("start", 0.0) or 0.0)
            end = float(item.get("end", start) or start)
            has_subtitle = any(
                min(end + overlap_window, float(subtitle.get("end", 0.0) or 0.0))
                - max(start - overlap_window, float(subtitle.get("start", 0.0) or 0.0))
                >= 0.05
                for subtitle in trusted_subtitles
            )
            quality = assess_video_copywriting_asr_dialogue_quality(
                item.get("text", ""),
                source=item.get("source") or item.get("text_source") or "asr",
                has_subtitle=has_subtitle,
            )
            severe_issues = {
                "empty",
                "known_low_confidence_asr",
                "loop_repetition",
                "mojibake",
                "noise",
                "non_dialogue",
            }
            explicit_calibration = item.get("asr_ai_calibration")
            explicitly_rejected = bool(
                item.get("verbatim_allowed") is False
                or (
                    isinstance(explicit_calibration, dict)
                    and explicit_calibration.get("verified") is False
                )
            )
            verified = bool(
                not explicitly_rejected
                and not severe_issues.intersection(quality.get("issues") or [])
            )
            if verified:
                confirmed_lines += 1
            quality_rows.append(
                {
                    "verified": verified,
                    "confidence": "high" if has_subtitle else "medium" if verified else "low",
                    "has_subtitle": has_subtitle,
                    "score": float(quality.get("score", 0.0) or 0.0),
                    "issues": list(quality.get("issues") or []),
                }
            )
        unverified_lines = max(len(segments) - confirmed_lines, 0)
        quality_gate = evaluate_video_copywriting_audio_calibration_gate(
            confirmed_lines,
            unverified_lines,
        )
        reason = "local_asr_timeline_ready"
        eligible = True
        if len(segments) < min_lines:
            reason = "local_asr_lines_below_threshold"
            eligible = False
        elif span_ratio < min_span_ratio:
            reason = "local_asr_span_below_threshold"
            eligible = False
        elif density < min_density:
            reason = "local_asr_density_below_threshold"
            eligible = False
        elif not quality_gate.get("ok") or confirmed_lines <= 0:
            reason = "local_asr_dialogue_quality_below_threshold"
            eligible = False
        elif not speaker_fusion_enabled:
            # faster-whisper transcription and speaker diarization are separate
            # evidence pipelines.  Missing speaker labels must not invalidate a
            # complete, timed and quality-checked local transcript.
            reason = "local_asr_timeline_ready_without_speaker_labels"
        return {
            "eligible": eligible,
            "reason": reason,
            "segments": segments,
            "source_lines": len(segments),
            "non_local_lines": 0,
            "timeline_span_ratio": round(span_ratio, 4),
            "lines_per_minute": round(density, 4),
            "min_lines": min_lines,
            "min_span_ratio": min_span_ratio,
            "min_lines_per_minute": min_density,
            "speaker_lines": speaker_lines,
            "speaker_ratio": round(speaker_ratio, 4),
            "speaker_fusion_enabled": speaker_fusion_enabled,
            "speaker_fusion_mode": speaker_mode,
            "speaker_fallback_forbidden": speaker_fallback,
            "subtitle_lines": int(subtitle_policy.get("subtitle_lines", 0) or 0),
            "subtitle_overlap_lines": int(subtitle_policy.get("audio_overlap_lines", 0) or 0),
            "subtitle_overlap_ratio": subtitle_policy.get("audio_overlap_ratio", 0.0),
            "confirmed_lines": confirmed_lines,
            "unverified_lines": unverified_lines,
            "quality_gate": quality_gate,
            "quality_rows": quality_rows,
        }

    def calibrate_video_copywriting_audio_segments_locally(
        self,
        audio_segments,
        subtitles=None,
        duration=None,
    ):
        policy = self.build_video_copywriting_local_audio_calibration_policy(
            audio_segments,
            subtitles=subtitles,
            duration=duration,
        )
        if not policy.get("eligible"):
            raise RuntimeError(
                "无桶本地音频证据质量不足，已停止识别且不会发送音频到述影 API："
                f"{policy.get('reason') or 'unknown'}；"
                f"ASR 行数 {policy.get('source_lines', 0)}/{policy.get('min_lines', 0)}，"
                f"时间轴覆盖 {float(policy.get('timeline_span_ratio', 0.0) or 0.0):.1%}/"
                f"{float(policy.get('min_span_ratio', 0.0) or 0.0):.1%}，"
                f"密度 {float(policy.get('lines_per_minute', 0.0) or 0.0):.2f}/分钟，"
                f"说话人融合 {'完成' if policy.get('speaker_fusion_enabled') else '未完成'}，"
                f"确认对白 {policy.get('confirmed_lines', 0)}，"
                f"未确认 {policy.get('unverified_lines', 0)}。"
            )
        calibrated = []
        quality_rows = list(policy.get("quality_rows") or [])
        for index, item in enumerate(policy.get("segments") or []):
            quality = quality_rows[index] if index < len(quality_rows) else {}
            row = dict(item)
            row["text_source"] = str(row.get("text_source") or "local_asr_timeline")
            row["timing_source"] = str(row.get("timing_source") or "local_asr")
            row["verbatim_allowed"] = bool(quality.get("verified"))
            prior = row.get("asr_ai_calibration")
            prior = dict(prior) if isinstance(prior, dict) else {}
            prior.update(
                {
                    "verified": bool(quality.get("verified")),
                    "confidence": str(quality.get("confidence") or "low"),
                    "source": "local_asr_subtitle_speaker_timeline",
                    "media_transport_route": _AUDIO_CALIBRATION_CLIENT_DIRECT_ROUTE,
                    "has_subtitle": bool(quality.get("has_subtitle")),
                    "quality_score": float(quality.get("score", 0.0) or 0.0),
                    "quality_issues": list(quality.get("issues") or []),
                }
            )
            row["asr_ai_calibration"] = prior
            calibrated.append(row)
        return calibrated, policy

    def get_video_copywriting_audio_calibration_workers(self, provider_key=""):
        provider_key = str(provider_key or "").strip().casefold()
        default_workers = 2
        return _env_int("SHUYING_ASR_AI_CALIBRATION_WORKERS", default_workers, 1, 4)

    def get_video_copywriting_audio_calibration_provider_order(self):
        env_provider = os.environ.get("SHUYING_ASR_AI_CALIBRATION_PROVIDER", "").strip()
        order = []
        if env_provider:
            order.append(env_provider)
        order.extend(("shuying_official", "aggregator", "gemini", "openai"))
        try:
            active_key, _provider = self.ai_api.get_provider()
        except Exception:
            active_key = ""
        if active_key:
            order.append(str(active_key).strip())
        result = []
        for key in order:
            if key and key not in result:
                result.append(key)
        return result

    def resolve_video_copywriting_audio_calibration_route(
        self,
        selected_model="",
        media_transport_route=None,
    ):
        media_transport_route = self.resolve_video_copywriting_audio_calibration_media_route(
            media_transport_route
        )
        if media_transport_route not in _AUDIO_CALIBRATION_REMOTE_ROUTES:
            raise RuntimeError(
                "无桶路线没有远端音频校准路由；请使用客户电脑本地 ASR、字幕、"
                "说话人和时间轴融合结果。"
            )
        env_model = os.environ.get("SHUYING_ASR_AI_CALIBRATION_MODEL", "").strip()
        default_model = env_model or "gemini-3.1-pro-preview"
        chosen_provider_key = ""
        chosen_provider = {}
        for provider_key in self.get_video_copywriting_audio_calibration_provider_order():
            try:
                _key, provider = self.ai_api.get_provider(provider_key)
            except Exception:
                continue
            if not isinstance(provider, dict):
                continue
            if not str(provider.get("base_url") or "").strip() or not str(provider.get("api_key") or "").strip():
                continue
            chosen_provider_key = provider_key
            chosen_provider = provider
            break
        if not chosen_provider_key:
            raise RuntimeError("音频大模型校准 API 未就绪：客户包没有可用的自定义音频校准路由。")
        provider_model = str((chosen_provider or {}).get("model") or "").strip()
        candidate = env_model or provider_model or default_model
        candidate_lower = candidate.lower()
        provider_text = " ".join(
            str((chosen_provider or {}).get(key) or "") for key in ("label", "name", "base_url")
        ).lower()
        if "gemini" in candidate_lower:
            model = candidate
        elif "audio" in candidate_lower and ("gpt" in candidate_lower or "gemini" in candidate_lower):
            model = candidate
        elif chosen_provider_key in {"shuying_official", "aggregator", "gemini"}:
            model = default_model
        elif "openai" in provider_text or chosen_provider_key == "openai":
            model = env_model or "gpt-4o-audio-preview"
        else:
            model = default_model
        return {
            "provider_key": chosen_provider_key,
            "provider_label": str(chosen_provider.get("label") or chosen_provider.get("name") or chosen_provider_key),
            "model": model,
            "media_transport_route": media_transport_route,
        }


    def build_video_copywriting_audio_calibration_cache_model_key(self, route):
        route = route if isinstance(route, dict) else {}
        provider_key = str(route.get("provider_key") or "default").strip()
        model = str(route.get("model") or "").strip()
        return f"{provider_key}::{model}"

    def sanitize_video_copywriting_audio_calibration_segments(self, audio_segments, duration=None):
        duration_limit = None
        try:
            parsed_duration = float(duration)
            if math.isfinite(parsed_duration) and parsed_duration > 0:
                duration_limit = parsed_duration
        except (TypeError, ValueError):
            pass

        sanitized = []
        max_segment_seconds = _get_audio_calibration_max_segment_seconds(duration)
        for item in audio_segments or []:
            if not isinstance(item, dict):
                continue
            try:
                start = float(item.get("start", 0.0) or 0.0)
                end = float(item.get("end", start) or start)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(start) or not math.isfinite(end):
                continue
            text = _clean_text(item.get("text", ""))
            if not text or not _contains_spoken_text(text):
                continue
            if _looks_like_non_dialogue_credit_text(text):
                continue

            start = max(start, 0.0)
            if duration_limit is not None and start >= duration_limit:
                continue
            end = max(end, start + 0.05)
            if duration_limit is not None:
                end = min(end, duration_limit)
            if end <= start:
                continue

            cursor = start
            while cursor < end:
                slice_end = min(end, cursor + max_segment_seconds)
                row = dict(item)
                row["start"] = cursor
                row["end"] = slice_end
                row["text"] = text
                if slice_end < end or cursor > start:
                    row["audio_calibration_split"] = True
                    row["audio_calibration_source_start"] = start
                    row["audio_calibration_source_end"] = end
                sanitized.append(row)
                if slice_end >= end:
                    break
                cursor = slice_end
        return sanitized

    def build_video_copywriting_audio_calibration_groups(self, audio_segments, duration=None):
        max_group_seconds = _get_audio_calibration_max_group_seconds(duration)
        max_gap_seconds = _get_audio_calibration_adaptive_gap_seconds(duration)
        max_lines = _env_int(
            "SHUYING_ASR_AI_CALIBRATION_GROUP_LINES",
            _AUDIO_CALIBRATION_DEFAULT_GROUP_LINES,
            2,
            _AUDIO_CALIBRATION_MAX_GROUP_LINES,
        )
        normalized = []
        sanitized_segments = self.sanitize_video_copywriting_audio_calibration_segments(
            audio_segments,
            duration=duration,
        )
        for index, item in enumerate(sanitized_segments):
            start = float(item.get("start", 0.0) or 0.0)
            end = float(item.get("end", start) or start)
            text = str(item.get("text") or "")
            normalized.append(
                {
                    "index": index,
                    "start": start,
                    "end": end,
                    "text": text,
                    "speaker": item.get("speaker"),
                }
            )
        normalized.sort(key=lambda row: (row["start"], row["end"], row["index"]))
        groups = []
        current = None
        for item in normalized:
            if current is None:
                current = {"start": item["start"], "end": item["end"], "items": [item]}
                continue
            gap = item["start"] - current["end"]
            merged_duration = max(item["end"], current["end"]) - current["start"]
            if gap <= max_gap_seconds and merged_duration <= max_group_seconds and len(current["items"]) < max_lines:
                current["end"] = max(current["end"], item["end"])
                current["items"].append(item)
            else:
                groups.append(current)
                current = {"start": item["start"], "end": item["end"], "items": [item]}
        if current:
            groups.append(current)
        return groups

    def get_video_copywriting_audio_calibration_max_groups(self, groups, duration=None):
        default_limit = _env_int_optional(
            "SHUYING_ASR_AI_CALIBRATION_DEFAULT_MAX_GROUPS",
            0,
            0,
            240,
        )
        max_groups = _env_int_optional(
            "SHUYING_ASR_AI_CALIBRATION_MAX_GROUPS",
            default_limit,
            0,
            1200,
        )
        if max_groups <= 0:
            return 0
        return max(1, min(int(max_groups), len(groups or [])))

    def select_video_copywriting_audio_calibration_groups(self, groups, max_groups):
        groups = list(groups or [])
        total = len(groups)
        if max_groups <= 0 or total <= max_groups:
            return groups
        if max_groups == 1:
            return [groups[0]]

        selected_indexes = set()
        edge_count = min(4, max_groups // 6)
        if edge_count > 0:
            selected_indexes.update(range(edge_count))
            selected_indexes.update(range(max(total - edge_count, 0), total))

        remaining = max_groups - len(selected_indexes)
        if remaining > 0:
            start = edge_count
            end = max(total - edge_count - 1, start)
            if remaining == 1:
                selected_indexes.add((start + end) // 2)
            else:
                span = max(end - start, 1)
                for offset in range(remaining):
                    selected_indexes.add(round(start + span * offset / max(remaining - 1, 1)))

        if len(selected_indexes) < max_groups:
            for index in range(total):
                selected_indexes.add(index)
                if len(selected_indexes) >= max_groups:
                    break
        return [groups[index] for index in sorted(selected_indexes)[:max_groups]]

    def build_video_copywriting_subtitle_asr_alignment_policy(self, audio_segments, subtitles, duration=None):
        subtitle_segments = self.sanitize_video_copywriting_audio_calibration_segments(
            subtitles or [],
            duration=duration,
        )
        audio_segments = self.sanitize_video_copywriting_audio_calibration_segments(
            audio_segments or [],
            duration=duration,
        )
        subtitle_segments.sort(key=lambda item: (float(item.get("start", 0.0) or 0.0), float(item.get("end", 0.0) or 0.0)))
        audio_segments.sort(key=lambda item: (float(item.get("start", 0.0) or 0.0), float(item.get("end", 0.0) or 0.0)))
        trusted_sources = {"sidecar_srt", "srt", "subtitle", "manual"}
        trusted_subtitles = [
            item
            for item in subtitle_segments
            if str(item.get("source") or item.get("subtitle_source") or "").strip().lower() in trusted_sources
        ]
        require_trusted_source = _env_bool("SHUYING_ASR_SUBTITLE_ALIGNMENT_REQUIRE_TRUSTED_SOURCE", True)
        if require_trusted_source:
            candidate_subtitles = trusted_subtitles
        else:
            candidate_subtitles = trusted_subtitles or subtitle_segments
        try:
            duration_value = float(duration or 0.0)
        except (TypeError, ValueError):
            duration_value = 0.0
        duration_value = max(duration_value, 0.0)
        if candidate_subtitles:
            span_start = min(float(item.get("start", 0.0) or 0.0) for item in candidate_subtitles)
            span_end = max(float(item.get("end", 0.0) or 0.0) for item in candidate_subtitles)
        else:
            span_start = span_end = 0.0
        span_seconds = max(span_end - span_start, 0.0)
        span_ratio = span_seconds / duration_value if duration_value > 1.0 else 1.0 if candidate_subtitles else 0.0
        minutes = max((duration_value or span_seconds) / 60.0, 1.0)
        subtitle_density = len(candidate_subtitles) / minutes
        dynamic_min_lines = max(12, min(120, int(math.ceil(max(duration_value, 60.0) / 180.0))))
        min_lines = _env_int(
            "SHUYING_ASR_SUBTITLE_ALIGNMENT_MIN_LINES",
            dynamic_min_lines,
            4,
            1200,
        )
        min_span_ratio = _env_float("SHUYING_ASR_SUBTITLE_ALIGNMENT_MIN_SPAN_RATIO", 0.55, 0.10, 0.98)
        min_density = _env_float("SHUYING_ASR_SUBTITLE_ALIGNMENT_MIN_LINES_PER_MINUTE", 0.80, 0.10, 12.0)
        overlap_window = _env_float("SHUYING_ASR_SUBTITLE_ALIGNMENT_WINDOW_SECONDS", 1.20, 0.0, 6.0)

        def overlaps(left, right):
            left_start = float(left.get("start", 0.0) or 0.0) - overlap_window
            left_end = float(left.get("end", left_start) or left_start) + overlap_window
            right_start = float(right.get("start", 0.0) or 0.0)
            right_end = float(right.get("end", right_start) or right_start)
            return min(left_end, right_end) - max(left_start, right_start) >= 0.05

        matched_audio = 0
        if audio_segments and candidate_subtitles:
            subtitle_cursor = 0
            for audio in audio_segments:
                audio_start = float(audio.get("start", 0.0) or 0.0)
                while subtitle_cursor < len(candidate_subtitles):
                    current_end = float(candidate_subtitles[subtitle_cursor].get("end", 0.0) or 0.0)
                    if current_end + overlap_window >= audio_start:
                        break
                    subtitle_cursor += 1
                matched = False
                probe = subtitle_cursor
                while probe < len(candidate_subtitles):
                    subtitle = candidate_subtitles[probe]
                    subtitle_start = float(subtitle.get("start", 0.0) or 0.0)
                    if subtitle_start - overlap_window > float(audio.get("end", audio_start) or audio_start):
                        break
                    if overlaps(audio, subtitle):
                        matched = True
                        break
                    probe += 1
                if matched:
                    matched_audio += 1
        audio_overlap_ratio = matched_audio / max(len(audio_segments), 1) if audio_segments else 1.0
        eligible = (
            len(candidate_subtitles) >= min_lines
            and span_ratio >= min_span_ratio
            and subtitle_density >= min_density
        )
        reason = ""
        if not candidate_subtitles:
            reason = "no_trusted_subtitle"
        elif len(candidate_subtitles) < min_lines:
            reason = "subtitle_lines_below_threshold"
        elif span_ratio < min_span_ratio:
            reason = "subtitle_span_below_threshold"
        elif subtitle_density < min_density:
            reason = "subtitle_density_below_threshold"
        else:
            reason = "strong_subtitle_timeline"
        return {
            "eligible": bool(eligible),
            "reason": reason,
            "subtitle_lines": len(candidate_subtitles),
            "raw_subtitle_lines": len(subtitle_segments),
            "audio_lines": len(audio_segments),
            "audio_overlap_lines": matched_audio,
            "audio_overlap_ratio": round(audio_overlap_ratio, 4),
            "subtitle_span_ratio": round(span_ratio, 4),
            "subtitle_lines_per_minute": round(subtitle_density, 4),
            "min_lines": min_lines,
            "min_span_ratio": min_span_ratio,
            "min_lines_per_minute": min_density,
            "subtitles": candidate_subtitles,
            "audio_segments": audio_segments,
        }

    def build_video_copywriting_subtitle_asr_calibrated_segments(self, audio_segments, subtitles, duration=None):
        policy = self.build_video_copywriting_subtitle_asr_alignment_policy(
            audio_segments,
            subtitles,
            duration=duration,
        )
        subtitle_segments = list(policy.get("subtitles") or [])
        source_audio_segments = list(policy.get("audio_segments") or [])
        if not policy.get("eligible") or not subtitle_segments:
            return [], policy
        overlap_window = _env_float("SHUYING_ASR_SUBTITLE_ALIGNMENT_WINDOW_SECONDS", 1.20, 0.0, 6.0)
        output = []
        used_audio_indexes = set()
        for subtitle_index, subtitle in enumerate(subtitle_segments, 1):
            sub_start = float(subtitle.get("start", 0.0) or 0.0)
            sub_end = float(subtitle.get("end", sub_start) or sub_start)
            best_audio_index = None
            best_overlap = 0.0
            for audio_index, audio in enumerate(source_audio_segments):
                audio_start = float(audio.get("start", 0.0) or 0.0)
                audio_end = float(audio.get("end", audio_start) or audio_start)
                if audio_end + overlap_window < sub_start:
                    continue
                if audio_start - overlap_window > sub_end:
                    break
                overlap = min(sub_end + overlap_window, audio_end) - max(sub_start - overlap_window, audio_start)
                if overlap > best_overlap:
                    best_overlap = overlap
                    best_audio_index = audio_index
            row = dict(subtitle)
            row["source"] = "subtitle"
            row["text_source"] = "subtitle_asr_alignment"
            row["subtitle_alignment"] = True
            row["verbatim_allowed"] = True
            row["asr_ai_calibration"] = {
                "verified": True,
                "confidence": "high",
                "source": "subtitle_asr_alignment",
                "subtitle_index": subtitle_index,
            }
            if best_audio_index is not None and best_overlap >= 0.05:
                used_audio_indexes.add(best_audio_index)
                matched_audio = source_audio_segments[best_audio_index]
                row["asr_ai_calibration"]["matched_asr"] = True
                row["asr_ai_calibration"]["matched_asr_text_hash"] = _text_hash(
                    matched_audio.get("text", "")
                )
                for speaker_key in (
                    "speaker",
                    "speaker_id",
                    "speaker_track",
                    "speaker_hint",
                    "speaker_confidence",
                    "speaker_track_version",
                ):
                    if matched_audio.get(speaker_key) not in (None, ""):
                        row[speaker_key] = matched_audio.get(speaker_key)
            else:
                row["asr_ai_calibration"]["matched_asr"] = False
            output.append(row)
        for audio_index, audio in enumerate(source_audio_segments):
            if audio_index in used_audio_indexes:
                continue
            row = dict(audio)
            row["text_source"] = "asr_unverified_after_subtitle_alignment"
            row["verbatim_allowed"] = False
            row["asr_ai_calibration"] = {
                "verified": False,
                "confidence": "low",
                "source": "subtitle_asr_alignment",
                "reason": "outside_trusted_subtitle_timeline",
            }
            output.append(row)
        output.sort(key=lambda item: (float(item.get("start", 0.0) or 0.0), float(item.get("end", 0.0) or 0.0)))
        return output, policy

    def get_video_copywriting_audio_calibration_cache_dir(self):
        try:
            root = self.get_video_copywriting_audio_cache_dir()
        except Exception:
            root = BASE_DIR / "cache" / "video_copywriting_audio"
        cache_dir = Path(root) / "ai_audio_calibration"
        cache_dir.mkdir(parents=True, exist_ok=True)
        return cache_dir

    def build_video_copywriting_audio_calibration_cache_key(self, video_path, model, group):
        raw_lines = "\n".join(item.get("text", "") for item in group.get("items", []))
        seed = {
            "version": _AUDIO_CALIBRATION_CACHE_VERSION,
            "video": str(video_path or ""),
            "model": str(model or ""),
            "start": round(float(group.get("start", 0.0) or 0.0), 3),
            "end": round(float(group.get("end", 0.0) or 0.0), 3),
            "raw": raw_lines,
        }
        return _text_hash(json.dumps(seed, ensure_ascii=False, sort_keys=True))

    def load_video_copywriting_audio_calibration_cache(self, video_path, model, group):
        path = self.get_video_copywriting_audio_calibration_cache_dir() / (
            self.build_video_copywriting_audio_calibration_cache_key(video_path, model, group) + ".json"
        )
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            return None
        if payload.get("version") != _AUDIO_CALIBRATION_CACHE_VERSION:
            return None
        return payload

    def save_video_copywriting_audio_calibration_cache(self, video_path, model, group, payload):
        path = self.get_video_copywriting_audio_calibration_cache_dir() / (
            self.build_video_copywriting_audio_calibration_cache_key(video_path, model, group) + ".json"
        )
        data = dict(payload or {})
        data["version"] = _AUDIO_CALIBRATION_CACHE_VERSION
        data["cached_at"] = time.time()
        try:
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass

    def should_use_video_copywriting_audio_calibration_master(self, groups):
        if not _env_bool("SHUYING_ASR_AI_CALIBRATION_PCM_MASTER", True):
            return False
        min_groups = _env_int("SHUYING_ASR_AI_CALIBRATION_PCM_MASTER_MIN_GROUPS", 6, 2, 40)
        return len(groups or []) >= min_groups

    def get_video_copywriting_audio_calibration_master_path(self, video_path, task_id):
        source = Path(str(video_path or ""))
        try:
            stat = source.stat()
            seed = f"{source.resolve()}|{stat.st_size}|{getattr(stat, 'st_mtime_ns', int(stat.st_mtime * 1000000000))}"
        except OSError:
            seed = str(source)
        digest = hashlib.sha1(seed.encode("utf-8", errors="ignore")).hexdigest()[:20]
        temp_dir = Path(tempfile.gettempdir()) / "video_copywriting_audio" / f"task_{task_id}"
        temp_dir.mkdir(parents=True, exist_ok=True)
        return temp_dir / f"master_{digest}_16k_mono.wav"

    def is_video_copywriting_audio_calibration_master_ready(self, master_path, required_end_seconds=0.0):
        path = Path(master_path) if master_path else None
        if not path:
            return False
        try:
            if not path.exists() or path.stat().st_size <= 44:
                return False
            with wave.open(str(path), "rb") as source:
                required_frames = int(math.ceil(max(float(required_end_seconds or 0.0), 0.0) * 16000))
                frame_count = source.getnframes()
                end_tolerance_frames = max(1, int(round(16000 * 0.03)))
                format_ready = (
                    source.getnchannels() == 1
                    and source.getsampwidth() == 2
                    and source.getframerate() == 16000
                    and frame_count > 0
                    and frame_count + end_tolerance_frames >= required_frames
                )
                if not format_ready:
                    return False
                if required_frames > 0:
                    source.setpos(max(min(required_frames, frame_count) - 1, 0))
                    return len(source.readframes(1)) == source.getnchannels() * source.getsampwidth()
                return True
        except (OSError, EOFError, TypeError, ValueError, wave.Error):
            return False

    def is_video_copywriting_audio_calibration_wav_ready(self, wav_path):
        path = Path(wav_path) if wav_path else None
        if not path:
            return False
        try:
            if not path.exists() or path.stat().st_size <= 44:
                return False
            with wave.open(str(path), "rb") as source:
                channels = source.getnchannels()
                sample_width = source.getsampwidth()
                frame_rate = source.getframerate()
                frame_count = source.getnframes()
                if channels <= 0 or sample_width <= 0 or frame_rate <= 0 or frame_count <= 0:
                    return False
                source.rewind()
                return len(source.readframes(1)) == channels * sample_width
        except (OSError, EOFError, TypeError, ValueError, wave.Error):
            return False

    def is_video_copywriting_audio_calibration_upload_ready(self, audio_path):
        path = Path(audio_path) if audio_path else None
        if not path:
            return False
        if path.suffix.lower() == ".wav":
            return self.is_video_copywriting_audio_calibration_wav_ready(path)
        try:
            return path.exists() and path.stat().st_size >= 512
        except OSError:
            return False

    def encode_video_copywriting_audio_calibration_upload_file(self, wav_path, task_id=None):
        upload_format = _get_audio_calibration_upload_format()
        wav_path = Path(wav_path)
        if upload_format == "wav":
            return wav_path
        if not self.is_video_copywriting_audio_calibration_wav_ready(wav_path):
            raise RuntimeError("audio calibration wav file is invalid")
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg:
            raise RuntimeError("ffmpeg is required to encode audio calibration mp3")
        target_path = wav_path.with_suffix(".mp3")
        command = [
            str(ffmpeg),
            "-y",
            "-hide_banner",
            "-nostdin",
            "-loglevel",
            "error",
            "-i",
            str(wav_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-codec:a",
            "libmp3lame",
            "-b:a",
            _get_audio_calibration_mp3_bitrate(),
            str(target_path),
        ]
        result = self.run_video_copywriting_aux_process(
            command,
            task_id=task_id,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=get_background_process_creationflags(),
            timeout=90,
        )
        if result.returncode != 0 or not self.is_video_copywriting_audio_calibration_upload_ready(target_path):
            stderr_text = _repair_mojibake_text(
                (result.stderr.decode("utf-8", errors="replace") if isinstance(result.stderr, bytes) else str(result.stderr or ""))
            ).strip()
            detail = stderr_text[:240] if stderr_text else f"ffmpeg returncode={result.returncode}"
            raise RuntimeError(f"audio calibration mp3 encode failed: {detail}")
        try:
            wav_path.unlink(missing_ok=True)
        except OSError:
            pass
        return target_path

    def prepare_video_copywriting_audio_calibration_master(self, video_path, groups, task_id):
        max_end = max(
            (float((group or {}).get("end", 0.0) or 0.0) for group in groups or []),
            default=0.0,
        )
        master_path = self.get_video_copywriting_audio_calibration_master_path(video_path, task_id)
        if self.is_video_copywriting_audio_calibration_master_ready(master_path, required_end_seconds=max_end):
            return master_path
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg:
            raise RuntimeError("未找到 ffmpeg，无法生成音频校准母带")
        extract_seconds = max(max_end + 0.5, 1.0)
        command = [
            str(ffmpeg),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(video_path),
            "-t",
            f"{extract_seconds:.3f}",
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(master_path),
        ]
        self.append_video_copywriting_backend_progress(
            "音频对白校准",
            0.391,
            f"正在一次性准备 16kHz 音频母带，后续 {len(groups or [])} 个校准片段直接无损切片",
            task_id=task_id,
            force=True,
            task_key="ai-audio-calibration-master",
        )
        result = self.run_video_copywriting_aux_process(
            command,
            task_id=task_id,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=get_background_process_creationflags(),
            timeout=max(180, min(7200, extract_seconds * 0.6 + 180)),
        )
        if result.returncode != 0 or not self.is_video_copywriting_audio_calibration_master_ready(
            master_path,
            required_end_seconds=max_end,
        ):
            try:
                master_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise RuntimeError("音频校准母带生成失败")
        self.append_backend_log(
            f"音频校准 PCM 母带已就绪：16kHz/单声道/16bit，后续 {len(groups or [])} 个片段不再重复启动 ffmpeg。"
        )
        return master_path

    def extract_video_copywriting_audio_calibration_slice_from_master(self, master_path, group, task_id):
        start = max(float(group.get("start", 0.0) or 0.0) - 0.18, 0.0)
        end = max(float(group.get("end", start) or start) + 0.18, start + 0.6)
        temp_dir = Path(tempfile.gettempdir()) / "video_copywriting_audio" / f"task_{task_id}"
        temp_dir.mkdir(parents=True, exist_ok=True)
        wav_path = temp_dir / f"cal_{int(start * 1000):09d}_{int(end * 1000):09d}.wav"
        with wave.open(str(master_path), "rb") as source:
            frame_rate = source.getframerate()
            total_frames = source.getnframes()
            if source.getnchannels() != 1 or source.getsampwidth() != 2 or frame_rate != 16000:
                raise RuntimeError("音频校准母带格式不正确")
            start_frame = max(0, int(math.floor(start * frame_rate)))
            end_frame = max(start_frame + 1, int(math.ceil(end * frame_rate)))
            source_group_end_frame = int(
                math.ceil(max(float(group.get("end", 0.0) or 0.0), 0.0) * frame_rate)
            )
            source_end_tolerance_frames = max(1, int(round(frame_rate * 0.03)))
            if start_frame >= total_frames or source_group_end_frame > total_frames + source_end_tolerance_frames:
                raise RuntimeError(
                    f"音频校准母带覆盖不足：需要 {end_frame} 帧，实际 {total_frames} 帧"
                )
            # The final dialogue group deliberately adds 180 ms of context. At
            # EOF that padding can extend a few samples past the decoded master;
            # clamp only the synthetic padding and keep every available sample.
            end_frame = min(end_frame, total_frames)
            source.setpos(start_frame)
            expected_frames = max(end_frame - start_frame, 1)
            pcm = source.readframes(expected_frames)
            params = source.getparams()
        expected_bytes = expected_frames * params.nchannels * params.sampwidth
        if len(pcm) != expected_bytes:
            raise RuntimeError(
                f"音频校准母带切片不完整：需要 {expected_bytes} 字节，实际 {len(pcm)} 字节"
            )
        with wave.open(str(wav_path), "wb") as target:
            target.setnchannels(params.nchannels)
            target.setsampwidth(params.sampwidth)
            target.setframerate(params.framerate)
            target.setcomptype(params.comptype, params.compname)
            target.writeframes(pcm)
        if not self.is_video_copywriting_audio_calibration_wav_ready(wav_path):
            raise RuntimeError("音频校准母带切片失败")
        return self.encode_video_copywriting_audio_calibration_upload_file(wav_path, task_id=task_id)

    def extract_video_copywriting_audio_calibration_slice(self, video_path, group, task_id, master_path=None):
        if master_path:
            try:
                return self.extract_video_copywriting_audio_calibration_slice_from_master(
                    master_path,
                    group,
                    task_id,
                )
            except Exception as error:
                self.append_backend_log(
                    f"音频校准母带切片失败，当前片段回退 ffmpeg 直切：{redact_ai_secret(str(error))[:160]}",
                    level="WARN",
                )
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg:
            raise RuntimeError("未找到 ffmpeg，无法切出音频校准片段")
        start = max(float(group.get("start", 0.0) or 0.0) - 0.18, 0.0)
        end = max(float(group.get("end", start) or start) + 0.18, start + 0.6)
        temp_dir = Path(tempfile.gettempdir()) / "video_copywriting_audio" / f"task_{task_id}"
        temp_dir.mkdir(parents=True, exist_ok=True)
        wav_path = temp_dir / f"cal_{int(start * 1000):09d}_{int(end * 1000):09d}.wav"
        command = [
            str(ffmpeg),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{start:.3f}",
            "-t",
            f"{max(end - start, 0.6):.3f}",
            "-i",
            str(video_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(wav_path),
        ]
        result = self.run_video_copywriting_aux_process(
            command,
            task_id=task_id,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=get_background_process_creationflags(),
            timeout=90,
        )
        if result.returncode != 0 or not self.is_video_copywriting_audio_calibration_wav_ready(wav_path):
            raise RuntimeError("音频校准切片失败")
        return self.encode_video_copywriting_audio_calibration_upload_file(wav_path, task_id=task_id)

    def should_upload_video_copywriting_audio_calibration_to_gemini(self, audio_path, route=None, provider=None):
        active_route = self.require_video_copywriting_bucket_audio_calibration_route(
            (route or {}).get("media_transport_route") if isinstance(route, dict) else None
        )
        if active_route == _AUDIO_CALIBRATION_RELAY_ROUTE:
            return False
        disabled = os.environ.get("SHUYING_ASR_AI_CALIBRATION_DISABLE_FILE_UPLOAD", "").strip().lower()
        if disabled in {"1", "true", "yes", "on"}:
            return False
        route = route if isinstance(route, dict) else {}
        model = str(route.get("model") or "").strip().lower()
        if "gemini" not in model:
            return False
        ai_api = getattr(self, "ai_api", None)
        upload = getattr(ai_api, "upload_gemini_native_file_for_path", None)
        if not callable(upload):
            return False
        supports_upload = getattr(ai_api, "provider_supports_gemini_native_file_upload", None)
        try:
            if callable(supports_upload) and not supports_upload(provider):
                return False
        except TypeError:
            try:
                if callable(supports_upload) and not supports_upload():
                    return False
            except Exception:
                return False
        except Exception:
            return False
        path = Path(audio_path) if audio_path else None
        if not path:
            return False
        try:
            size = path.stat().st_size
        except OSError:
            return False
        min_bytes = _env_int("SHUYING_ASR_AI_CALIBRATION_FILE_UPLOAD_MIN_BYTES", 128 * 1024, 0, 8 * 1024 * 1024)
        return size >= min_bytes

    def build_video_copywriting_audio_calibration_media_part(self, audio_path, group, route=None, provider=None):
        self.require_video_copywriting_bucket_audio_calibration_route(
            (route or {}).get("media_transport_route") if isinstance(route, dict) else None
        )
        audio_format = _get_audio_calibration_upload_format(audio_path)
        mime_type = _get_audio_calibration_mime_type(audio_path)
        if self.should_upload_video_copywriting_audio_calibration_to_gemini(
            audio_path,
            route=route,
            provider=provider,
        ):
            upload = getattr(self.ai_api, "upload_gemini_native_file_for_path")
            uploaded = upload(
                audio_path,
                provider=str((route or {}).get("provider_key") or "") or None,
                mime_type=mime_type,
                display_name=Path(audio_path).name,
                timeout=_get_audio_calibration_request_timeout(group),
            )
            uri = str((uploaded or {}).get("uri") or "").strip()
            if not uri:
                raise RuntimeError("audio calibration Gemini file upload returned no file uri")
            return {"type": "audio_url", "audio_url": {"url": uri, "mime_type": str((uploaded or {}).get("mime_type") or mime_type)}}
        encoded = base64.b64encode(Path(audio_path).read_bytes()).decode("ascii")
        return {"type": "input_audio", "input_audio": {"data": encoded, "format": audio_format, "mime_type": mime_type}}

    def build_video_copywriting_audio_calibration_messages(self, audio_path, group, route=None, provider=None):
        self.require_video_copywriting_bucket_audio_calibration_route(
            (route or {}).get("media_transport_route") if isinstance(route, dict) else None
        )
        if not self.is_video_copywriting_audio_calibration_upload_ready(audio_path):
            path = Path(audio_path) if audio_path else None
            if path and path.suffix.lower() == ".wav":
                raise RuntimeError("audio calibration upload file has no valid PCM samples")
            raise RuntimeError("audio calibration upload file is invalid")
        slot_lines = []
        for index, item in enumerate(group.get("items", []), 1):
            slot_lines.append(
                f"{index}. [{_seconds_text(item.get('start'))} -> {_seconds_text(item.get('end'))}]"
            )
        prompt = (
            "Task: listen only to the uploaded audio and return verbatim spoken dialogue as strict JSON.\n"
            "This is audio transcription calibration, not story summary, commentary, translation, copywriting, or scene description.\n"
            "Do not trust the ASR candidates as text to rewrite; use the audio as the source of truth.\n"
            "If there is no clear human dialogue, return exactly "
            '{"language":"auto","segments":[]}.'
            "\n"
            "Every segment object must contain only text and confidence. "
            "Do not include time, time_slot, start, end, speaker, notes, or any extra field.\n"
            "Return one JSON object only. No Markdown, no prose outside JSON.\n"
            "Schema: "
            '{"language":"auto","segments":[{"text":"verbatim dialogue","confidence":"high|medium|low"}]}'
            "\n\n"
            "Time slots:\n"
            + "\n".join(slot_lines)
        )
        return [
            {
                "role": "system",
                "content": (
                    "You are an audio dialogue calibration engine in the video recognition pipeline. "
                    "Your only job is to listen to the uploaded audio and return strict JSON. "
                    "Story summary, narration, interpretation, action description, and invented dialogue are errors."
                ),
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    self.build_video_copywriting_audio_calibration_media_part(
                        audio_path,
                        group,
                        route=route,
                        provider=provider,
                    ),
                ],
            },
        ]

    def call_video_copywriting_audio_calibration_ai(self, wav_path, group, route):
        self.require_video_copywriting_bucket_audio_calibration_route(
            (route or {}).get("media_transport_route") if isinstance(route, dict) else None
        )
        if AIManager is None:
            raise RuntimeError("AIManager is not configured for audio calibration")
        ai = AIManager(self.ai_api)
        timeout = _get_audio_calibration_request_timeout(group)
        request_retries = 0
        request_retry_delays = ()
        hard_timeout = _env_int_optional(
            "SHUYING_ASR_AI_CALIBRATION_HARD_TIMEOUT",
            get_ai_task_hard_timeout_slack(timeout * (request_retries + 1) + sum(request_retry_delays)),
            45,
            720,
        )
        route = route if isinstance(route, dict) else {"model": str(route or "")}
        try:
            _provider_key, provider = self.ai_api.get_provider(route.get("provider_key"))
        except Exception:
            provider = {}
        messages = self.build_video_copywriting_audio_calibration_messages(
            wav_path,
            group,
            route=route,
            provider=provider,
        )
        response_format = build_video_copywriting_audio_calibration_response_format(group)
        request_budget = plan_video_copywriting_output_budget(
            messages,
            model=route.get("model"),
            provider=provider,
            task_kind="video_copywriting_asr_audio_calibration",
            response_format=response_format,
            output_shape=build_video_copywriting_audio_calibration_output_shape(group),
            source="video_copywriting_audio_calibration",
        )
        response = call_video_copywriting_ai_with_deadline(
            self,
            ai,
            messages,
            hard_timeout=hard_timeout,
            provider_key=route.get("provider_key"),
            model=route.get("model"),
            temperature=0,
            max_tokens=request_budget.max_tokens,
            output_length_contract=request_budget.output_length_contract,
            response_format=response_format,
            request_timeout=timeout,
            retries=request_retries,
            retry_delays=request_retry_delays,
            task_kind="video_copywriting_asr_audio_calibration",
        )
        text = _repair_mojibake_text(self.ai_api.extract_text(response)).strip()
        data = _parse_json_object(text)
        if not isinstance(data, dict):
            data = {}
        schema_error_code, schema_error = _audio_calibration_schema_error(data)
        if schema_error_code:
            if not data:
                schema_error_code, schema_error = _audio_calibration_failure_payload(text, data)
            return {
                "ok": False,
                "language": "",
                "segments": [],
                "empty_but_valid": False,
                "error_code": schema_error_code,
                "error": schema_error,
                "raw_response": text[:2000],
            }
        segments = data.get("segments")
        has_segment_list = isinstance(segments, list)
        if not has_segment_list:
            segments = []
        cleaned = []
        for item in segments:
            if isinstance(item, str):
                text_value = item
                confidence = "medium"
            elif isinstance(item, dict):
                text_value = item.get("text")
                confidence = str(item.get("confidence") or "medium").strip().lower()
            else:
                continue
            text_value = _clean_text(text_value)
            if not text_value or not _contains_spoken_text(text_value):
                continue
            if text_value in {"[unclear]", "unclear", "unknown", "inaudible"}:
                cleaned.append({"text": "[unclear]", "confidence": "low"})
                continue
            cleaned.append({"text": text_value, "confidence": confidence or "medium"})
        empty_but_valid = has_segment_list and not cleaned
        error_code = ""
        error = ""
        if not cleaned and not empty_but_valid:
            error_code, error = _audio_calibration_failure_payload(text, data)
        return {
            "ok": bool(cleaned) or empty_but_valid,
            "language": str(data.get("language") or "").strip(),
            "segments": cleaned,
            "empty_but_valid": empty_but_valid,
            "error_code": error_code,
            "error": error,
            "raw_response": text[:2000],
        }

    def apply_video_copywriting_audio_calibration_result(self, audio_segments, group, result):
        original_segments = [dict(item) for item in audio_segments or [] if isinstance(item, dict)]
        group_items = [item for item in group.get("items", []) if isinstance(item, dict)]
        if not group_items:
            return original_segments, {"confirmed": 0, "unverified": 0}
        group_keys = {
            (
                round(float(item.get("start", 0.0) or 0.0), 3),
                round(float(item.get("end", 0.0) or 0.0), 3),
                _clean_text(item.get("text", "")),
            )
            for item in group_items
        }

        def matches_group(row):
            key = (
                round(float(row.get("start", 0.0) or 0.0), 3),
                round(float(row.get("end", 0.0) or 0.0), 3),
                _clean_text(row.get("text", "")),
            )
            return key in group_keys

        start = min(float(item.get("start", 0.0) or 0.0) for item in group_items)
        end = max(float(item.get("end", start) or start) for item in group_items)
        duration = max(end - start, 0.1)
        calibrated = []
        for item in result.get("segments") or []:
            text = _clean_text(item.get("text") if isinstance(item, dict) else item)
            confidence = str((item or {}).get("confidence") if isinstance(item, dict) else "medium").lower()
            if not text or text in {"[听不清]", "听不清", "无法听清"} or confidence == "low":
                continue
            calibrated.append({"text": text, "confidence": confidence or "medium"})
        if len(calibrated) == 1:
            timing_parts = _split_calibrated_text_for_timing(calibrated[0]["text"], duration)
            if len(timing_parts) > 1:
                confidence = calibrated[0].get("confidence") or "medium"
                calibrated = [{"text": part, "confidence": confidence} for part in timing_parts]
        if not calibrated:
            updated = []
            unverified = 0
            for item in original_segments:
                row = dict(item)
                if matches_group(row):
                    row["verbatim_allowed"] = False
                    row["source"] = row.get("source") or "asr"
                    row["asr_ai_calibration"] = {
                        "status": "unverified",
                        "reason": "audio_model_uncertain",
                    }
                    unverified += 1
                updated.append(row)
            return updated, {"confirmed": 0, "unverified": unverified}
        step = duration / max(len(calibrated), 1)
        speakers = [item.get("speaker") for item in group_items if item.get("speaker") not in (None, "")]
        stable_speaker = speakers[0] if speakers and all(speaker == speakers[0] for speaker in speakers) else ""
        replacement = []
        raw_text = "\n".join(item.get("text", "") for item in group_items)
        assignments = self.align_video_copywriting_audio_calibration_timing(
            calibrated,
            group_items,
        )
        for offset, item in enumerate(calibrated):
            source_index = assignments[offset] if offset < len(assignments) else None
            source_item = group_items[source_index] if source_index is not None and 0 <= source_index < len(group_items) else None
            if source_item is not None:
                same_source_offsets = [
                    idx for idx, value in enumerate(assignments) if value == source_index
                ]
                source_start = float(source_item.get("start", start) or start)
                source_end = float(source_item.get("end", source_start) or source_start)
                if len(same_source_offsets) <= 1:
                    seg_start = source_start
                    seg_end = source_end
                else:
                    split_index = same_source_offsets.index(offset)
                    source_step = max(source_end - source_start, 0.05) / len(same_source_offsets)
                    seg_start = source_start + source_step * split_index
                    seg_end = source_end if split_index == len(same_source_offsets) - 1 else source_start + source_step * (split_index + 1)
            elif len(calibrated) == len(group_items):
                source_item = group_items[offset]
                seg_start = float(source_item.get("start", start) or start)
                seg_end = float(source_item.get("end", seg_start) or seg_start)
            else:
                seg_start = start + step * offset
                seg_end = end if offset == len(calibrated) - 1 else min(start + step * (offset + 1), end)
            replacement.append(
                {
                    "start": round(seg_start, 3),
                    "end": round(max(seg_end, seg_start + 0.05), 3),
                    "text": item["text"],
                    "speaker": stable_speaker,
                    "source": "asr_ai_audio",
                    "text_source": "ai_audio_calibration",
                    "verbatim_allowed": True,
                    "asr_ai_calibration": {
                        "status": "confirmed",
                        "confidence": item.get("confidence") or "medium",
                        "raw_asr_text": raw_text,
                    },
                }
            )
        updated = []
        inserted = False
        for item in original_segments:
            if matches_group(item):
                if not inserted:
                    updated.extend(replacement)
                    inserted = True
                continue
            updated.append(dict(item))
        updated.sort(key=lambda row: (float(row.get("start", 0.0) or 0.0), float(row.get("end", 0.0) or 0.0)))
        return updated, {"confirmed": len(replacement), "unverified": 0}

    def align_video_copywriting_audio_calibration_timing(self, calibrated, group_items):
        if not calibrated or not group_items:
            return []
        raw_texts = [_clean_text(item.get("text", "")) for item in group_items]
        assignments = []
        last_index = 0
        total_outputs = max(len(calibrated) - 1, 1)
        total_inputs = max(len(group_items) - 1, 1)
        for output_index, item in enumerate(calibrated):
            text = _clean_text(item.get("text") if isinstance(item, dict) else item)
            expected_index = round(output_index * total_inputs / total_outputs)
            best_index = None
            best_score = -1.0
            for source_index in range(last_index, len(raw_texts)):
                similarity = _alignment_similarity(text, raw_texts[source_index])
                order_penalty = abs(source_index - expected_index) * 0.03
                score = similarity - order_penalty
                if score > best_score:
                    best_score = score
                    best_index = source_index
            if best_index is None or best_score < 0.12:
                best_index = min(max(expected_index, last_index), len(group_items) - 1)
            best_index = max(best_index, last_index)
            assignments.append(best_index)
            last_index = best_index
        return assignments

    def calibrate_video_copywriting_audio_segments_with_ai(
        self,
        video_path,
        audio_segments,
        task_id,
        selected_model="",
        duration=None,
        subtitle_segments=None,
        media_transport_route=None,
    ):
        active_media_route = self.resolve_video_copywriting_audio_calibration_media_route(
            media_transport_route
        )
        source_segments = [dict(item) for item in audio_segments or [] if isinstance(item, dict)]
        sanitized_segments = self.sanitize_video_copywriting_audio_calibration_segments(
            source_segments,
            duration=duration,
        )
        removed_invalid_lines = max(len(source_segments) - len(sanitized_segments), 0)
        if (
            active_media_route in _AUDIO_CALIBRATION_REMOTE_ROUTES
            and not self.is_video_copywriting_audio_ai_calibration_enabled()
        ):
            return sanitized_segments, {
                "enabled": False,
                "status": "disabled",
                "removed_invalid_lines": removed_invalid_lines,
            }
        if not sanitized_segments:
            status = "empty_asr" if not source_segments else "no_valid_asr"
            if active_media_route == _AUDIO_CALIBRATION_CLIENT_DIRECT_ROUTE:
                media_info = getattr(self, "video_copywriting_media_info", None)
                media_info = media_info if isinstance(media_info, dict) else {}
                if "has_audio" in media_info and not media_info.get("has_audio"):
                    return [], {
                        "enabled": True,
                        "mode": "local_no_audio_track",
                        "media_transport_route": active_media_route,
                        "provider_key": "local",
                        "provider_label": "客户电脑本地媒体探测",
                        "model": "not_applicable",
                        "groups": 0,
                        "source_groups": 0,
                        "skipped_groups": 0,
                        "confirmed_lines": 0,
                        "unverified_lines": 0,
                        "failed_groups": 0,
                        "source_lines": 0,
                        "sanitized_lines": 0,
                        "removed_invalid_lines": removed_invalid_lines,
                        "remote_media_bytes": 0,
                        "remote_api_calls": 0,
                        "status": "原视频无音轨，本地音频校准不适用；音频媒体出站 0 字节。",
                    }
                raise RuntimeError(
                    "无桶本地音频证据质量不足，已停止识别且不会发送音频到述影 API："
                    f"{status}。"
                )
            return [], {"enabled": False, "status": status, "removed_invalid_lines": removed_invalid_lines}
        aligned_segments, alignment_policy = self.build_video_copywriting_subtitle_asr_calibrated_segments(
            sanitized_segments,
            subtitle_segments,
            duration=duration,
        )
        if aligned_segments and active_media_route in _AUDIO_CALIBRATION_REMOTE_ROUTES:
            confirmed_lines = int(alignment_policy.get("subtitle_lines", 0) or 0)
            stats = {
                "enabled": True,
                "mode": "subtitle_asr_alignment",
                "provider_key": "local",
                "provider_label": "SRT/ASR deterministic alignment",
                "model": selected_model or "gemini-3.1-pro-preview",
                "groups": 0,
                "source_groups": 0,
                "skipped_groups": 0,
                "confirmed_lines": confirmed_lines,
                "unverified_lines": 0,
                "failed_groups": 0,
                "failed_attempts": 0,
                "recovered_failed_attempts": 0,
                "failed_group_indices": [],
                "failed_group_errors": [],
                "cached_groups": 0,
                "retry_rounds": 0,
                "source_lines": len(source_segments),
                "sanitized_lines": len(sanitized_segments),
                "removed_invalid_lines": removed_invalid_lines,
                "subtitle_lines": confirmed_lines,
                "raw_subtitle_lines": int(alignment_policy.get("raw_subtitle_lines", 0) or 0),
                "audio_overlap_lines": int(alignment_policy.get("audio_overlap_lines", 0) or 0),
                "audio_overlap_ratio": alignment_policy.get("audio_overlap_ratio", 0.0),
                "subtitle_span_ratio": alignment_policy.get("subtitle_span_ratio", 0.0),
                "subtitle_lines_per_minute": alignment_policy.get("subtitle_lines_per_minute", 0.0),
            }
            stats["status"] = (
                f"SRT/ASR deterministic calibration complete, confirmed {confirmed_lines} subtitle dialogue lines; "
                "no remote audio request was needed."
            )
            self.append_video_copywriting_backend_progress(
                "音频对白校准",
                0.410,
                (
                    f"SRT/ASR 确定性校准完成 | 确认 {confirmed_lines} 行 | "
                    f"覆盖 {stats['subtitle_span_ratio']:.0%} | 不触发整片音频大模型批量校准"
                ),
                task_id=task_id,
                force=True,
                task_key="ai-audio-calibration-subtitle-alignment",
            )
            return self.sanitize_video_copywriting_audio_calibration_segments(
                aligned_segments,
                duration=duration,
            ), stats
        if active_media_route == _AUDIO_CALIBRATION_CLIENT_DIRECT_ROUTE:
            local_segments, local_policy = self.calibrate_video_copywriting_audio_segments_locally(
                aligned_segments or sanitized_segments,
                subtitles=subtitle_segments,
                duration=duration,
            )
            confirmed_lines = int(local_policy.get("confirmed_lines", 0) or 0)
            unverified_lines = int(local_policy.get("unverified_lines", 0) or 0)
            stats = {
                "enabled": True,
                "mode": "local_asr_subtitle_speaker_timeline",
                "media_transport_route": active_media_route,
                "provider_key": "local",
                "provider_label": "客户电脑本地 ASR/字幕/说话人时间轴",
                "model": "local-asr",
                "groups": 0,
                "source_groups": 0,
                "skipped_groups": 0,
                "confirmed_lines": confirmed_lines,
                "unverified_lines": unverified_lines,
                "failed_groups": 0,
                "failed_attempts": 0,
                "recovered_failed_attempts": 0,
                "failed_group_indices": [],
                "failed_group_errors": [],
                "cached_groups": 0,
                "retry_rounds": 0,
                "source_lines": len(source_segments),
                "sanitized_lines": len(sanitized_segments),
                "removed_invalid_lines": removed_invalid_lines,
                "reason": local_policy.get("reason", ""),
                "timeline_span_ratio": local_policy.get("timeline_span_ratio", 0.0),
                "lines_per_minute": local_policy.get("lines_per_minute", 0.0),
                "speaker_lines": local_policy.get("speaker_lines", 0),
                "speaker_ratio": local_policy.get("speaker_ratio", 0.0),
                "speaker_fusion_enabled": bool(local_policy.get("speaker_fusion_enabled")),
                "speaker_fusion_mode": local_policy.get("speaker_fusion_mode", ""),
                "speaker_fallback_forbidden": bool(local_policy.get("speaker_fallback_forbidden")),
                "subtitle_lines": local_policy.get("subtitle_lines", 0),
                "subtitle_overlap_lines": local_policy.get("subtitle_overlap_lines", 0),
                "subtitle_overlap_ratio": local_policy.get("subtitle_overlap_ratio", 0.0),
                "remote_media_bytes": 0,
                "remote_api_calls": 0,
            }
            stats["status"] = (
                f"无桶本地音频校准完成，确认 {confirmed_lines} 行；"
                f"时间轴覆盖 {float(stats['timeline_span_ratio'] or 0.0):.0%}；"
                "音频媒体出站 0 字节，述影 API 音频调用 0 次。"
            )
            self.append_video_copywriting_backend_progress(
                "音频对白校准",
                0.410,
                stats["status"],
                task_id=task_id,
                force=True,
                task_key="local-audio-calibration-text-only",
            )
            return local_segments, stats
        route = self.resolve_video_copywriting_audio_calibration_route(
            selected_model,
            media_transport_route=active_media_route,
        )
        route["media_transport_route"] = active_media_route
        model = str(route.get("model") or "").strip()
        if not model:
            raise RuntimeError("音频大模型校准 API 未就绪：没有可用音频模型。")
        all_groups = self.build_video_copywriting_audio_calibration_groups(
            sanitized_segments,
            duration=duration,
        )
        if not all_groups:
            return sanitized_segments, {
                "enabled": False,
                "status": "no_groups",
                "removed_invalid_lines": removed_invalid_lines,
            }
        max_groups = self.get_video_copywriting_audio_calibration_max_groups(all_groups, duration=duration)
        groups = self.select_video_copywriting_audio_calibration_groups(all_groups, max_groups)
        skipped_groups = max(0, len(all_groups) - len(groups))
        provider_label = str(route.get("provider_label") or route.get("provider_key") or "").strip()
        self.append_video_copywriting_backend_progress(
            "音频对白校准",
            0.392,
            f"启动音频大模型对白校准 | 校准 {len(groups)}/{len(all_groups)} | {provider_label} | model={model}",
            task_id=task_id,
            force=True,
            task_key="ai-audio-calibration",
        )
        updated_segments = [dict(item) for item in sanitized_segments]
        stats = {
            "enabled": True,
            "provider_key": route.get("provider_key"),
            "provider_label": provider_label,
            "model": model,
            "groups": len(groups),
            "source_groups": len(all_groups),
            "skipped_groups": skipped_groups,
            "confirmed_lines": 0,
            "unverified_lines": 0,
            "failed_groups": 0,
            "failed_attempts": 0,
            "recovered_failed_attempts": 0,
            "failed_group_indices": [],
            "failed_group_errors": [],
            "cached_groups": 0,
            "retry_rounds": 0,
            "source_lines": len(source_segments),
            "sanitized_lines": len(sanitized_segments),
            "removed_invalid_lines": removed_invalid_lines,
        }
        total = len(groups)
        base_workers = min(
            self.get_video_copywriting_audio_calibration_workers(route.get("provider_key")),
            max(total, 1),
        )
        cache_model_key = self.build_video_copywriting_audio_calibration_cache_model_key(route)
        audio_master_path = None
        if self.should_use_video_copywriting_audio_calibration_master(groups):
            needs_audio_slice = any(
                not (
                    (cached := self.load_video_copywriting_audio_calibration_cache(video_path, cache_model_key, group))
                    and (cached.get("result") or {}).get("ok")
                )
                for group in groups
            )
            if needs_audio_slice:
                try:
                    audio_master_path = self.prepare_video_copywriting_audio_calibration_master(
                        video_path,
                        groups,
                        task_id,
                    )
                except Exception as error:
                    self.append_backend_log(
                        f"音频校准母带未启用，继续使用逐段 ffmpeg 直切：{redact_ai_secret(str(error))[:180]}",
                        level="WARN",
                    )
        results = {}
        result_lock = threading.Lock()
        completed_success = 0

        def process_group(index, group, attempt=1):
            try:
                cached = None
                if attempt <= 1:
                    cached = self.load_video_copywriting_audio_calibration_cache(video_path, cache_model_key, group)
                if cached and (cached.get("result") or {}).get("ok"):
                    result = cached.get("result") or {}
                    return index, result, True, ""
                wav_path = self.extract_video_copywriting_audio_calibration_slice(
                    video_path,
                    group,
                    task_id,
                    master_path=audio_master_path,
                )
                try:
                    result = self.call_video_copywriting_audio_calibration_ai(wav_path, group, route)
                finally:
                    try:
                        Path(wav_path).unlink(missing_ok=True)
                    except OSError:
                        pass
                if result.get("ok"):
                    self.save_video_copywriting_audio_calibration_cache(
                        video_path,
                        cache_model_key,
                        group,
                        {"result": result},
                    )
                else:
                    error_text = result.get("error") or result.get("raw_response") or "audio_model_empty_result"
                    return index, result, False, str(error_text)
                return index, result, False, ""
            except Exception as error:
                return index, {"ok": False, "segments": [], "error": redact_ai_secret(str(error))[:240]}, False, str(error)

        def run_calibration_attempt(pending_items, attempt, workers):
            nonlocal completed_success
            failed_items = []
            completed_attempt = 0
            with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
                future_map = {
                    executor.submit(process_group, index, group, attempt): (index, group)
                    for index, group in pending_items
                }
                pending_futures = dict(future_map)
                last_wait_log_at = 0.0
                while pending_futures:
                    done_futures, _pending = concurrent.futures.wait(
                        tuple(pending_futures.keys()),
                        timeout=5.0,
                        return_when=concurrent.futures.FIRST_COMPLETED,
                    )
                    if not done_futures:
                        now = time.monotonic()
                        if now - last_wait_log_at >= 30:
                            last_wait_log_at = now
                            self.append_video_copywriting_backend_progress(
                                "音频对白校准",
                                0.392 + 0.014 * (completed_success / max(total, 1)),
                                (
                                    f"音频大模型校准等待中 成功 {completed_success}/{total} | "
                                    f"第 {attempt} 轮 {completed_attempt}/{len(pending_items)} | workers={workers} | "
                                    f"缓存 {stats['cached_groups']} | 失败尝试 {stats['failed_attempts']}"
                                ),
                                task_id=task_id,
                                force=True,
                                task_key="ai-audio-calibration-wait",
                            )
                        continue
                    for future in done_futures:
                        index, group = pending_futures.pop(future)
                        future_map.pop(future, None)
                        if task_id != getattr(self, "video_copywriting_task_id", task_id):
                            return failed_items, True
                        try:
                            result_index, result, cached, error_text = future.result()
                        except Exception as error:
                            result_index, result, cached, error_text = index, {"ok": False, "segments": []}, False, str(error)
                        completed_attempt += 1
                        if cached:
                            stats["cached_groups"] += 1
                        if result and result.get("ok"):
                            with result_lock:
                                if result_index not in results:
                                    completed_success += 1
                                results[result_index] = result
                        else:
                            clean_error = redact_ai_secret(str(error_text or (result or {}).get("error") or "audio_model_empty_result"))[:240]
                            stats["failed_attempts"] += 1
                            failed_items.append((result_index, group, clean_error))
                            if stats["failed_attempts"] <= 8:
                                self.append_backend_log(
                                    f"音频大模型对白校准第 {attempt} 轮失败 {result_index}/{total}：{clean_error}",
                                    level="WARN",
                                )
                        if (
                            completed_success == total
                            or completed_attempt == 1
                            or completed_attempt % max(workers * 2, 4) == 0
                            or completed_attempt == len(pending_items)
                        ):
                            progress = 0.392 + 0.014 * (completed_success / max(total, 1))
                            self.append_video_copywriting_backend_progress(
                                "音频对白校准",
                                progress,
                                (
                                    f"音频大模型校准第 {attempt} 轮 {completed_attempt}/{len(pending_items)} | "
                                    f"累计成功 {completed_success}/{total} | workers={workers} | "
                                    f"缓存 {stats['cached_groups']} | 失败尝试 {stats['failed_attempts']}"
                                ),
                                task_id=task_id,
                                force=completed_success == total,
                                task_key="ai-audio-calibration-progress",
                            )
            return failed_items, False

        retry_rounds = _env_int("SHUYING_ASR_AI_CALIBRATION_RETRY_ROUNDS", 6, 1, 10)
        pending_items = [(index, group) for index, group in enumerate(groups, 1)]
        permanent_failures = []
        for attempt in range(1, retry_rounds + 1):
            if not pending_items:
                break
            if attempt == 1:
                workers = min(base_workers, max(len(pending_items), 1))
            else:
                workers = 1
            stats["retry_rounds"] = attempt
            failed_items, cancelled = run_calibration_attempt(pending_items, attempt, workers)
            if cancelled:
                return updated_segments, {**stats, "status": "cancelled"}
            if not failed_items:
                pending_items = []
                permanent_failures = []
                break
            if attempt >= retry_rounds:
                permanent_failures = failed_items
                break
            pending_items = [(index, group) for index, group, _error in failed_items]
            retry_delay = min(45.0, 5.0 * attempt)
            self.append_video_copywriting_backend_progress(
                "音频对白校准",
                0.392 + 0.014 * (completed_success / max(total, 1)),
                f"音频校准失败片段补跑 第 {attempt + 1}/{retry_rounds} 轮 | 待补跑 {len(pending_items)} | 已成功 {completed_success}/{total}",
                task_id=task_id,
                force=True,
                task_key="ai-audio-calibration-retry",
            )
            time.sleep(retry_delay)

        if permanent_failures:
            stats["failed_groups"] = len(permanent_failures)
            stats["failed_group_indices"] = [int(index) for index, _group, _error in permanent_failures]
            stats["failed_group_errors"] = [
                {"group": int(index), "error": str(error)[:240]}
                for index, _group, error in permanent_failures[:20]
            ]
            examples = "；".join(
                f"{index}/{total}: {error}" for index, _group, error in permanent_failures[:5]
            )
            raise RuntimeError(
                f"音频大模型对白校准仍有 {len(permanent_failures)}/{total} 段未成功，"
                f"已重试 {stats['retry_rounds']} 轮，识别未完成。失败示例：{examples}"
            )

        if stats["failed_attempts"] > 0:
            stats["recovered_failed_attempts"] = int(stats["failed_attempts"])
            self.append_backend_log(
                f"音频大模型对白校准已重试恢复：曾失败 {stats['failed_attempts']} 次，最终 {total}/{total} 批全部成功。",
                level="INFO",
            )

        for index, group in enumerate(groups, 1):
            result = results.get(index) or {"ok": False, "segments": []}
            updated_segments, applied = self.apply_video_copywriting_audio_calibration_result(
                updated_segments,
                group,
                result,
            )
            stats["confirmed_lines"] += int(applied.get("confirmed", 0) or 0)
            stats["unverified_lines"] += int(applied.get("unverified", 0) or 0)
        updated_segments = self.sanitize_video_copywriting_audio_calibration_segments(
            updated_segments,
            duration=duration,
        )
        self.append_video_copywriting_backend_progress(
            "音频对白校准",
            0.410,
            f"音频大模型校准汇总 {total}/{total} | 确认 {stats['confirmed_lines']} | 未确认 {stats['unverified_lines']}",
            task_id=task_id,
            force=True,
            task_key="ai-audio-calibration-merge",
        )
        if total > 0 and stats["failed_groups"] >= total and stats["confirmed_lines"] <= 0:
            self.append_backend_log(
                f"音频大模型校准全部失败：{stats['failed_groups']}/{total}，识别不能标记为完整完成。",
                level="WARN",
            )
        status = (
            f"音频大模型校准完成，校准 {total}/{len(all_groups)}，确认 {stats['confirmed_lines']} 行，"
            f"未确认 {stats['unverified_lines']} 行，失败片段 {stats['failed_groups']}"
        )
        stats["status"] = status
        return updated_segments, stats
