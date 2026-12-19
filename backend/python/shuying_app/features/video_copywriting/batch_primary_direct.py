# -*- coding: utf-8 -*-
"""Direct story-bucket AI batch recognition."""

from __future__ import annotations

import copy
import hashlib
import math
import os
import re
import threading
import time
from pathlib import Path

from shuying_app.features.video_copywriting.batch_primary_config import (
    AIManager,
    get_ai_retry_cooldown_seconds,
    is_retryable_ai_error,
    redact_ai_secret,
)
from shuying_app.features.video_copywriting.batch_primary_cache import (
    VideoCopywritingBatchPrimaryCacheMixin,
)
from shuying_app.features.video_copywriting.batch_primary_model import (
    VideoCopywritingBatchPrimaryModelMixin,
)
from shuying_app.features.video_copywriting.recognition_errors import (
    VideoCopywritingRecognitionCapacityError,
    VideoCopywritingRecognitionFatalError,
)
from shuying_app.features.video_copywriting.output_budget import (
    build_video_copywriting_story_bucket_output_length_contract,
    plan_video_copywriting_output_budget,
)
from shuying_app.features.video_copywriting.evidence_sidecar_layers import (
    VIDEO_COPYWRITING_RECOGNITION_PROMPT_CONTRACT_VERSION,
)
from shuying_app.features.video_copywriting.chat_ai_calls_transport import (
    call_video_copywriting_stream_with_deadline,
    extract_video_copywriting_ai_response_diagnostics,
    format_video_copywriting_ai_safety_diagnostics_for_log,
    format_video_copywriting_ai_usage_for_log,
    is_video_copywriting_ai_safety_blocked,
)
from shuying_app.services.ai_gateway_task_profiles import get_ai_task_hard_timeout_slack
from shuying_app.services.vision_model_capabilities import is_shuying_official_provider


STORY_BUCKET_RECOGNITION_TASK_KIND = "video_copywriting_recognition_batch"
STORY_BUCKET_RELAY_FILE_ROUTES = frozenset(
    (
        "local_video_bucket_relay_url",
        "local_video_bucket_gemini_file_uri",
    )
)
SHUYING_OFFICIAL_DISABLED_STORY_BUCKET_ROUTES = frozenset(
    (
        "local_video_bucket_relay_url",
        "local_video_bucket_gemini_file_uri",
    )
)


def _story_bucket_request_text_fingerprint(messages):
    parts = []
    for message in messages or ():
        if not isinstance(message, dict):
            continue
        content = message.get("content")
        if isinstance(content, str):
            parts.append(content)
            continue
        for part in content or ():
            if isinstance(part, dict) and str(part.get("type") or "").strip() == "text":
                parts.append(str(part.get("text") or ""))
    request_text = "\n".join(parts)
    return {
        "request_text_chars": len(request_text),
        "request_text_parts": len(parts),
        "request_text_sha256": hashlib.sha256(request_text.encode("utf-8")).hexdigest(),
        "prompt_contract_version": VIDEO_COPYWRITING_RECOGNITION_PROMPT_CONTRACT_VERSION,
    }


def _story_bucket_clamped_env_int(name, default, minimum, maximum):
    try:
        value = int(float(os.environ.get(str(name or ""), "").strip() or default))
    except (TypeError, ValueError):
        value = int(default)
    return max(int(minimum), min(int(maximum), value))


def _story_bucket_clamped_env_float(name, default, minimum, maximum):
    try:
        value = float(os.environ.get(str(name or ""), "").strip() or default)
    except (TypeError, ValueError):
        value = float(default)
    return max(float(minimum), min(float(maximum), value))


def _story_bucket_direct_request_attempt_limit(routes):
    route_set = {str(route or "").strip() for route in routes or ()}
    if route_set & STORY_BUCKET_RELAY_FILE_ROUTES:
        return _story_bucket_clamped_env_int(
            "SHUYING_STORY_BUCKET_REMOTE_VIDEO_FETCH_ATTEMPTS",
            4,
            2,
            6,
        )
    return 2


def _story_bucket_remote_video_fetch_cooldown_seconds(error, attempt):
    try:
        attempt = max(1, int(attempt or 1))
    except (TypeError, ValueError):
        attempt = 1
    base = get_ai_retry_cooldown_seconds(error, attempt)
    propagation_base = _story_bucket_clamped_env_float(
        "SHUYING_STORY_BUCKET_REMOTE_VIDEO_FETCH_RETRY_BASE_SECONDS",
        6.0,
        1.0,
        30.0,
    )
    propagation_cap = _story_bucket_clamped_env_float(
        "SHUYING_STORY_BUCKET_REMOTE_VIDEO_FETCH_RETRY_MAX_SECONDS",
        30.0,
        propagation_base,
        90.0,
    )
    propagation_wait = min(propagation_cap, propagation_base * (2 ** (attempt - 1)))
    return max(float(base or 0.0), propagation_wait)

RECOVERABLE_STORY_BUCKET_QUALITY_REASONS = frozenset(
    (
        "empty",
        "generic_summary",
        "low_event_node_coverage",
        "missing_audio_dialogue_overlap",
        "missing_result",
        "missing_timeline_lines",
        "timeline_too_sparse_for_story_bucket",
    )
)


def _story_bucket_compact_fragment(value, limit=260):
    def flatten(current, depth=0):
        if current is None or depth > 3:
            return []
        if isinstance(current, str):
            return [current]
        if isinstance(current, (int, float)):
            return [str(current)]
        if isinstance(current, dict):
            parts = []
            priority_keys = (
                "summary",
                "text",
                "visual",
                "action",
                "dialogue",
                "dialogue_asr",
                "audio",
                "ocr_check_low",
                "scene",
                "shot",
                "description",
                "title",
                "kind",
            )
            for key in priority_keys:
                if key in current:
                    parts.extend(flatten(current.get(key), depth + 1))
            if not parts:
                for item in list(current.values())[:8]:
                    parts.extend(flatten(item, depth + 1))
            return parts
        if isinstance(current, (list, tuple, set)):
            parts = []
            for item in list(current)[:12]:
                parts.extend(flatten(item, depth + 1))
            return parts
        return [str(current)]

    text = "；".join(part.strip() for part in flatten(value) if str(part or "").strip())
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    text = re.sub(r"^(?:\d{1,4}\s*[.、]\s*)", "", text).strip()
    text = re.sub(
        r"^\[?\d{1,2}:\d{2}(?::\d{2})?(?:[,.]\d{1,3})?\s*(?:-->|->|-|—|–)\s*"
        r"\d{1,2}:\d{2}(?::\d{2})?(?:[,.]\d{1,3})?\]?",
        "",
        text,
    ).strip(" ：:，,。；;|")
    text = text.replace("|", "，")
    if not text:
        return ""
    limit = max(int(limit or 0), 80)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _story_bucket_parse_seconds(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        seconds = float(value)
        return seconds if math.isfinite(seconds) else None
    text = str(value or "").strip()
    if not text:
        return None
    text = text.replace(",", ".")
    match = re.search(
        r"(?:(?P<hours>\d{1,2}):)?(?P<minutes>\d{1,2}):(?P<seconds>\d{1,2})(?:\.(?P<millis>\d{1,3}))?",
        text,
    )
    if match:
        hours = int(match.group("hours") or 0)
        minutes = int(match.group("minutes") or 0)
        seconds = int(match.group("seconds") or 0)
        millis = int((match.group("millis") or "0").ljust(3, "0")[:3])
        return hours * 3600.0 + minutes * 60.0 + seconds + millis / 1000.0
    try:
        seconds = float(text)
        return seconds if math.isfinite(seconds) else None
    except (TypeError, ValueError):
        return None


def _story_bucket_clip_bounds(item):
    clip = (item or {}).get("clip") or {}
    start = _story_bucket_parse_seconds(clip.get("start_time"))
    end = _story_bucket_parse_seconds(clip.get("end_time"))
    if start is None:
        start = 0.0
    if end is None:
        end = start
    if end < start:
        end = start
    return float(start), float(end)


def _story_bucket_time_label(seconds):
    seconds = max(float(seconds or 0.0), 0.0)
    whole = int(seconds)
    millis = int(round((seconds - whole) * 1000.0))
    if millis >= 1000:
        whole += 1
        millis -= 1000
    hours = whole // 3600
    minutes = (whole % 3600) // 60
    secs = whole % 60
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"


def _story_bucket_minimum_lines(item, clip_span):
    if str((item or {}).get("unit_kind") or (item or {}).get("kind") or ((item or {}).get("clip") or {}).get("kind") or "").strip() != "story_bucket":
        return 0
    clip_span = max(float(clip_span or 0.0), 0.0)
    if clip_span >= 160:
        return max(10, min(36, int(math.ceil(clip_span / 14.0))))
    if clip_span >= 80:
        return max(6, min(14, int(math.ceil(clip_span / 16.0))))
    if clip_span >= 60:
        return max(4, int(math.ceil(clip_span / 18.0)))
    if clip_span >= 40:
        return 3
    return 1


def _story_bucket_normalize_range(start, end, clip_start, clip_end):
    if start is None and end is None:
        return None, None
    span = max(float(clip_end or 0.0) - float(clip_start or 0.0), 0.0)
    if start is None:
        start = end
    if end is None:
        end = start
    try:
        start = float(start)
        end = float(end)
    except (TypeError, ValueError):
        return None, None
    if not math.isfinite(start) or not math.isfinite(end):
        return None, None
    if end < start:
        end = start
    if clip_start > 0.0 and span > 0.0 and 0.0 <= start <= span + 3.0 and 0.0 <= end <= span + 3.0:
        start += clip_start
        end += clip_start
    if end < clip_start - 2.0 or start > clip_end + 2.0:
        return None, None
    start = min(max(start, clip_start), clip_end)
    end = min(max(end, start + 0.2), clip_end)
    if end <= start:
        end = min(clip_end, start + 0.2)
    return start, end


_STORY_BUCKET_TIME_RANGE_PATTERN = re.compile(
    r"(?P<start>\d{1,2}:\d{2}(?::\d{2})?(?:[,.]\d{1,3})?)\s*(?:-->|->|-|—|–)\s*"
    r"(?P<end>\d{1,2}:\d{2}(?::\d{2})?(?:[,.]\d{1,3})?)"
)


def _story_bucket_timed_text_fragments(text, source, clip_start, clip_end, limit=80):
    fragments = []
    pending_range = None
    for raw_line in str(text or "").splitlines():
        line = str(raw_line or "").strip()
        if not line:
            pending_range = None
            continue
        range_match = _STORY_BUCKET_TIME_RANGE_PATTERN.search(line)
        if range_match:
            start = _story_bucket_parse_seconds(range_match.group("start"))
            end = _story_bucket_parse_seconds(range_match.group("end"))
            rest = _story_bucket_compact_fragment(
                line[range_match.end() :].strip(" ：:，,。；;|"),
                limit=220,
            )
            if rest:
                start, end = _story_bucket_normalize_range(start, end, clip_start, clip_end)
                fragments.append((start, end, source, rest))
            else:
                pending_range = (start, end)
            continue
        if pending_range:
            start, end = _story_bucket_normalize_range(
                pending_range[0],
                pending_range[1],
                clip_start,
                clip_end,
            )
            fragment = _story_bucket_compact_fragment(line, limit=220)
            if fragment:
                fragments.append((start, end, source, fragment))
                pending_range = None
        elif len(fragments) < limit:
            for part in re.split(r"(?<=[。！？!?；;])", line):
                fragment = _story_bucket_compact_fragment(part, limit=220)
                if fragment:
                    fragments.append((None, None, source, fragment))
                if len(fragments) >= limit:
                    break
        if len(fragments) >= limit:
            break
    return fragments[:limit]


def _story_bucket_collect_source_fragments(item):
    clip_start, clip_end = _story_bucket_clip_bounds(item)
    fragments = []

    def add(start, end, source, value, limit=260):
        fragment = _story_bucket_compact_fragment(value, limit=limit)
        if not fragment:
            return
        start, end = _story_bucket_normalize_range(start, end, clip_start, clip_end)
        fragments.append((start, end, source, fragment))

    for node in [node for node in list((item or {}).get("event_nodes") or []) if isinstance(node, dict)]:
        start = node.get("start", node.get("start_time", node.get("time")))
        end = node.get("end", node.get("end_time", start))
        parts = []
        for key in (
            "summary",
            "visual",
            "action",
            "dialogue_asr",
            "audio",
            "ocr_check_low",
            "kind",
        ):
            value = node.get(key)
            fragment = _story_bucket_compact_fragment(value, limit=160)
            if fragment:
                parts.append(fragment)
        add(start, end, "本地事件时间线", "；".join(parts), limit=260)

    for source_key, source_label, limit in (
        ("subtitle_text", "字幕/SRT", 90),
        ("audio_text", "音频ASR", 80),
        ("video_bucket_text", "videoBucket文本证据", 60),
    ):
        fragments.extend(
            _story_bucket_timed_text_fragments(
                (item or {}).get(source_key),
                source_label,
                clip_start,
                clip_end,
                limit=limit,
            )
        )

    for frame in [frame for frame in list((item or {}).get("frame_infos") or []) if isinstance(frame, dict)]:
        start = frame.get("time", frame.get("timestamp", frame.get("second")))
        parts = []
        for key in (
            "visual_text",
            "caption",
            "ocr_text",
            "text",
            "scene_label",
            "embedding_caption",
        ):
            fragment = _story_bucket_compact_fragment(frame.get(key), limit=140)
            if fragment:
                parts.append(fragment)
        if not parts:
            path_hint = _story_bucket_compact_fragment(
                frame.get("local_evidence_path") or frame.get("path") or frame.get("bucket_url"),
                limit=120,
            )
            if path_hint:
                parts.append(f"关键帧证据已落盘：{path_hint}")
        add(start, start, "关键帧", "；".join(parts), limit=220)

    for source_key, source_label in (
        ("source_clip_summary", "源片段摘要"),
        ("structure_card", "本地结构卡"),
    ):
        value = (item or {}).get(source_key)
        if isinstance(value, (list, tuple)):
            for entry in value[:60]:
                add(None, None, source_label, entry, limit=220)
        else:
            add(None, None, source_label, value, limit=260)

    unique = []
    seen = set()
    for start, end, source, fragment in fragments:
        key = re.sub(r"\s+", "", f"{source}:{fragment}")[:160]
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append((start, end, source, fragment))
    return unique


def story_bucket_quality_recoverable(quality):
    if not isinstance(quality, dict):
        return False
    if str(quality.get("identity_conflict") or "").strip():
        return False
    reason = str(quality.get("reason") or quality.get("status") or "").strip()
    return reason in RECOVERABLE_STORY_BUCKET_QUALITY_REASONS


class VideoCopywritingStoryBucketQualityError(Exception):
    def __init__(self, message, low_quality=None):
        super().__init__(message)
        self.low_quality = dict(low_quality or {})


def _is_gemini_native_payload_rejection(error) -> bool:
    """Return whether the provider rejected optional request shape, not the task.

    A native ``400 INVALID_ARGUMENT`` names no field in its message, so the only
    bounded response is to re-send the same evidence once with the optional
    thinking control removed.  Quota, account, and payload-size failures are
    never treated this way: those need the caller to change something real.
    """

    text = str(error or "").lower()
    if "gemini 原生接口返回 400" not in text:
        return False
    if not any(
        marker in text
        for marker in (
            "invalid argument",
            "invalid_argument",
            "参数无效",
        )
    ):
        return False
    return not any(
        marker in text
        for marker in (
            "quota",
            "额度",
            "余额",
            "usage limit",
            "payload",
            "too large",
            "413",
            "内容安全",
            "content_filter",
            "safety",
        )
    )


def _video_bucket_media_looks_invalid(batch, container_checker=None) -> bool:
    """Report whether any batch item's local proxy fails container integrity.

    Used only to explain a provider rejection in the log; the repair happens in
    the proxy builder, which now refuses to reuse such a file.
    """

    if not callable(container_checker):
        return False
    for item in batch or []:
        if not isinstance(item, dict):
            continue
        for key in ("native_video_media_local_path", "bucket_video_local_path", "local_video_path"):
            candidate = str(item.get(key) or "").strip()
            if not candidate or not Path(candidate).is_file():
                continue
            try:
                if not container_checker(candidate):
                    return True
            except Exception:
                return False
            break
    return False


def format_story_bucket_failure_reason(error) -> str:
    reason = redact_ai_secret(str(error) or error.__class__.__name__)
    low_quality = getattr(error, "low_quality", None)
    if not low_quality:
        return reason
    details = []
    try:
        quality_items = sorted((low_quality or {}).items(), key=lambda pair: int(pair[0]))
    except Exception:
        quality_items = list((low_quality or {}).items())
    for index, quality in quality_items[:8]:
        if isinstance(quality, dict):
            detail = (
                quality.get("identity_conflict")
                or quality.get("reason")
                or quality.get("status")
                or "质量未通过"
            )
        else:
            detail = str(quality or "质量未通过")
        details.append(f"剧情桶 {index}：{detail}")
    if details:
        return f"{reason}；" + "；".join(details)
    return reason


class VideoCopywritingBatchPrimaryDirectMixin(
    VideoCopywritingBatchPrimaryCacheMixin,
    VideoCopywritingBatchPrimaryModelMixin,
):
    @staticmethod
    def resolve_video_copywriting_story_bucket_gemini_upload_binding(batch, batch_label):
        bindings = {
            str((item or {}).get("bucket_video_gemini_upload_binding") or "").strip()
            for item in (batch or [])
            if str((item or {}).get("bucket_video_gemini_upload_binding") or "").strip()
        }
        if len(bindings) > 1:
            raise VideoCopywritingRecognitionFatalError(
                f"AI批次[{batch_label}] Gemini 上传会话绑定不一致，已停止请求。"
            )
        return next(iter(bindings), "")

    def ensure_video_copywriting_story_bucket_request_has_video(
        self,
        batch,
        evidence_summary,
        selected_model,
        batch_label,
    ):
        story_items = [
            item
            for item in (batch or [])
            if self.get_video_copywriting_unit_kind(item) == "story_bucket"
        ]
        if not story_items:
            return
        routes = {
            str((item or {}).get("media_transport_route") or "").strip()
            for item in story_items
        }
        if len(routes) != 1:
            raise VideoCopywritingRecognitionFatalError(
                f"AI批次[{batch_label}] 同一批次媒体路线不一致，已停止请求。"
            )
        route = next(iter(routes), "")
        try:
            video_payload_count = int((evidence_summary or {}).get("video_payload_count", 0) or 0)
            image_payload_count = sum(
                int((evidence_summary or {}).get(key, 0) or 0)
                for key in ("image_payload_count", "base64_image_count", "remote_image_count")
            )
        except (TypeError, ValueError):
            video_payload_count = 0
            image_payload_count = 0
        native_video_routes = {
            "local_video_bucket_inline",
            "local_video_bucket_relay_url",
            "local_video_bucket_gemini_file_uri",
            "user_bucket_signed_url",
        }
        if route not in native_video_routes:
            raise VideoCopywritingRecognitionFatalError(
                f"AI批次[{batch_label}] 未声明有效媒体路线，已停止请求。"
            )
        if not self.video_copywriting_model_supports_story_bucket_video_url(selected_model):
            raise VideoCopywritingRecognitionFatalError(
                f"AI批次[{batch_label}] 当前模型不支持剧情桶视频主链路：{selected_model or '未指定模型'}。"
            )
        disabled_indexes = [
            int((item or {}).get("index", 0) or 0)
            for item in story_items
            if (item or {}).get("_ai_disable_video_payloads")
        ]
        if disabled_indexes:
            raise VideoCopywritingRecognitionFatalError(
                f"AI批次[{batch_label}] 视频主链路被禁用：剧情桶 "
                f"{', '.join(str(index) for index in disabled_indexes if index > 0)}。"
            )
        expected_video_items = list(story_items)
        if route == "user_bucket_signed_url":
            missing_signed_url_indexes = []
            for item in story_items:
                signed_url = str(
                    (item or {}).get("bucket_video_url")
                    or (item or {}).get("bucket_video_signed_url")
                    or ""
                ).strip()
                if not signed_url.startswith(("https://", "http://")):
                    missing_signed_url_indexes.append(int((item or {}).get("index", 0) or 0))
            if missing_signed_url_indexes:
                raise VideoCopywritingRecognitionFatalError(
                    f"AI批次[{batch_label}] 有桶路线缺少客户桶签名 URL：剧情桶 "
                    f"{', '.join(str(index) for index in missing_signed_url_indexes)}，已停止请求。"
                )
        else:
            missing_native_file_indexes = [
                int((item or {}).get("index", 0) or 0)
                for item in story_items
                if not str((item or {}).get("bucket_video_gemini_file_uri") or "").strip()
                and not str(
                    (item or {}).get("native_video_media_local_path")
                    or (item or {}).get("bucket_video_local_path")
                    or (item or {}).get("local_video_path")
                    or ""
                ).strip()
            ]
            if missing_native_file_indexes:
                raise VideoCopywritingRecognitionFatalError(
                    f"AI批次[{batch_label}] 客户端原生视频路线缺少 videoBucket 文件：剧情桶 "
                    f"{', '.join(str(index) for index in missing_native_file_indexes)}，已停止请求。"
                )
        if video_payload_count > 0:
            return
        payload_errors = [
            str((item or {}).get("bucket_video_payload_error") or "").strip()
            for item in expected_video_items
            if str((item or {}).get("bucket_video_payload_error") or "").strip()
        ]
        reason = "；".join(payload_errors[:3]) or "请求内容未包含 videoBucket 视频载荷"
        raise VideoCopywritingRecognitionFatalError(
            f"AI批次[{batch_label}] 剧情桶视频未进入模型请求，已停止，避免纯文本冒充视频识别成功：{reason}"
        )

    def build_video_copywriting_conservative_story_bucket_result(
        self,
        item,
        reason="",
        parsed_text="",
    ):
        item = item or {}
        clip_start, clip_end = _story_bucket_clip_bounds(item)
        clip_span = max(clip_end - clip_start, 1.0)
        try:
            minimum_lines = int(
                self.get_video_copywriting_min_timeline_lines_for_result(item, clip_span)
            )
        except Exception:
            minimum_lines = _story_bucket_minimum_lines(item, clip_span)
        target_lines = max(1, min(36, int(minimum_lines or 1)))
        fragments = _story_bucket_collect_source_fragments(item)
        if not fragments:
            return ""

        timed_fragments = sorted(
            [fragment for fragment in fragments if fragment[0] is not None],
            key=lambda fragment: (float(fragment[0] or 0.0), float(fragment[1] or 0.0)),
        )
        untimed_fragments = [fragment for fragment in fragments if fragment[0] is None]
        ordered_fragments = timed_fragments + untimed_fragments
        if not ordered_fragments:
            return ""
        source_labels = []
        for _start, _end, source, _fragment in ordered_fragments:
            if source not in source_labels:
                source_labels.append(source)
            if len(source_labels) >= 6:
                break

        lines = [
            (
                "剧情桶保守证据补强："
                f"原因={str(reason or 'source_evidence_recovered').strip()}；"
                f"来源={ '、'.join(source_labels) or '本地证据' }；"
                "后续文案只按本桶已落盘证据使用，低置信处保持保守表述。"
            )
        ]
        if parsed_text:
            compact_parsed = _story_bucket_compact_fragment(parsed_text, limit=180)
            if compact_parsed:
                lines.append(f"模型原始稀疏输出摘要：{compact_parsed}")

        slot_seconds = clip_span / max(target_lines, 1)
        for line_index in range(target_lines):
            slot_start = clip_start + slot_seconds * line_index
            slot_end = clip_end if line_index + 1 >= target_lines else min(
                clip_end,
                clip_start + slot_seconds * (line_index + 1),
            )
            source_start, source_end, source, fragment = ordered_fragments[
                min(line_index, len(ordered_fragments) - 1)
            ]
            if source_start is not None and line_index < len(timed_fragments):
                line_start = max(clip_start, min(float(source_start or slot_start), clip_end))
                line_end = max(line_start + 0.2, min(float(source_end or slot_end), clip_end))
                if line_end > clip_end:
                    line_end = slot_end
                    line_start = slot_start
            else:
                line_start = slot_start
                line_end = slot_end
            if line_end <= line_start:
                line_end = min(clip_end, line_start + max(0.2, min(slot_seconds, 8.0)))
            if line_end <= line_start:
                line_start = slot_start
                line_end = slot_end

            visual = fragment
            if line_index >= len(ordered_fragments):
                visual = f"{fragment}；同源证据在本时间段延续，按保守证据线处理"
            voice = "字幕/音频未标明" if source not in ("字幕/SRT", "音频ASR") else fragment
            voice_part = f"对白证据：{voice}" if voice else "对白证据：字幕/音频未标明"
            lines.append(
                f"[{_story_bucket_time_label(line_start)} -> {_story_bucket_time_label(line_end)}] "
                f"{visual} | {voice_part} | "
                f"低置信补强来源：{source} | 写作约束：只使用本行源证据，不扩写未落盘细节"
            )

        recovered_text = "\n".join(line for line in lines if str(line or "").strip())
        try:
            quality = self.validate_video_copywriting_clip_result_text(
                recovered_text,
                item=item,
                clip_index=int(item.get("index", 0) or 0),
                allow_local=True,
            )
        except TypeError:
            quality = self.validate_video_copywriting_clip_result_text(
                recovered_text,
                item=item,
                clip_index=int(item.get("index", 0) or 0),
            )
        except Exception as error:
            self.append_backend_log(
                f"剧情桶 {int(item.get('index', 0) or 0)} 源证据补强结果自检异常：{redact_ai_secret(str(error)[:160])}",
                level="WARN",
            )
            return ""
        if not quality.get("ok"):
            self.append_backend_log(
                f"剧情桶 {int(item.get('index', 0) or 0)} 源证据补强未通过质量门禁：{quality.get('reason') or 'quality_failed'}",
                level="WARN",
            )
            return ""
        return recovered_text

    def recover_video_copywriting_story_bucket_results_from_source_evidence(
        self,
        batch,
        indexes,
        low_quality=None,
        parsed=None,
        reason="",
    ):
        item_by_index = {
            int((item or {}).get("index", 0) or 0): item
            for item in list(batch or [])
            if int((item or {}).get("index", 0) or 0) > 0
        }
        recovered = {}
        for raw_index in list(indexes or []):
            try:
                index = int(raw_index or 0)
            except (TypeError, ValueError):
                index = 0
            item = item_by_index.get(index)
            if not item or self.get_video_copywriting_unit_kind(item) != "story_bucket":
                continue
            quality = (low_quality or {}).get(index) or (low_quality or {}).get(str(index)) or {}
            if quality and not story_bucket_quality_recoverable(quality):
                continue
            reason_text = str(
                reason
                or (quality.get("reason") if isinstance(quality, dict) else "")
                or "source_evidence_recovered"
            ).strip()
            parsed_text = (parsed or {}).get(index) or (parsed or {}).get(str(index)) or ""
            recovered_text = self.build_video_copywriting_conservative_story_bucket_result(
                item,
                reason=reason_text,
                parsed_text=parsed_text,
            )
            if recovered_text:
                recovered[index] = recovered_text
        return recovered

    def recognize_video_copywriting_story_bucket_batch_direct(
        self,
        video_path,
        batch,
        clip_total,
        selected_model,
        task_id,
    ):
        batch = list(batch or [])
        if not batch or task_id != self.video_copywriting_task_id:
            return {}
        batch_label = self.format_video_copywriting_batch_label(batch)
        active_model = str(selected_model or "").strip()
        cached_results = self.load_valid_video_copywriting_story_bucket_batch_cache(
            video_path,
            active_model,
            batch,
            batch_label,
        )
        if cached_results:
            return cached_results

        active_batch = list(batch)
        self.resolve_video_copywriting_story_bucket_gemini_upload_binding(
            active_batch,
            batch_label,
        )
        initial_routes = tuple(
            str((item or {}).get("media_transport_route") or "").strip()
            for item in active_batch
        )

        def current_native_video_route_lock():
            route_lock = getattr(
                self,
                "video_copywriting_native_video_route",
                None,
            )
            if not isinstance(route_lock, dict):
                route_lock = getattr(
                    self,
                    "video_copywriting_media_route_state",
                    None,
                )
            if not isinstance(route_lock, dict):
                raise VideoCopywritingRecognitionFatalError(
                    f"AI批次[{batch_label}] 缺少任务入口锁定的原生视频路线，已在发送前停止。"
                )
            return copy.deepcopy(route_lock)

        initial_native_video_route_lock = current_native_video_route_lock()
        locked_provider = str(
            initial_native_video_route_lock.get("provider_identity")
            or initial_native_video_route_lock.get("provider")
            or ""
        ).strip()
        provider_key = ""
        provider = {}
        try:
            provider_key, provider = self.ai_api.get_provider()
        except Exception:
            provider_key, provider = "", {}
        if (
            any(route in SHUYING_OFFICIAL_DISABLED_STORY_BUCKET_ROUTES for route in initial_routes)
            and (
                locked_provider == "shuying_official"
                or is_shuying_official_provider(provider, provider_key)
            )
        ):
            raise VideoCopywritingRecognitionFatalError(
                f"AI批次[{batch_label}] 述影 API 官方 Gemini 的历史 Files/relay 路线已关闭，"
                "必须从任务入口重新锁定 gemini-generate-content 的 inlineData；"
                "不会上传、重传、降级或重试。"
            )

        def build_request_messages_and_summary():
            request_messages = self.build_video_copywriting_batch_recognition_messages(
                video_path,
                active_batch,
                clip_total,
                task_id=task_id,
                selected_model=active_model,
            )
            request_summary = self.annotate_video_copywriting_batch_runtime_summary(
                self.summarize_video_copywriting_batch_evidence(active_batch, request_messages),
                batch,
            )
            self.ensure_video_copywriting_story_bucket_request_has_video(
                active_batch,
                request_summary,
                active_model,
                batch_label,
            )
            return request_messages, request_summary

        messages, evidence_summary = build_request_messages_and_summary()
        ai = AIManager(self.ai_api)
        last_error = None
        last_raw = ""
        last_response_diagnostics = {}
        request_timeout = None
        source_recovered_indexes = set()

        attempt = 1
        max_attempts = _story_bucket_direct_request_attempt_limit(initial_routes)
        def format_low_quality_reasons(low_quality):
            return "；".join(
                f"{index}:{quality.get('identity_conflict') or quality.get('reason') or 'quality_failed'}"
                for index, quality in sorted((low_quality or {}).items())
                if isinstance(quality, dict)
            )

        def current_request_budget():
            try:
                _provider_key, provider = self.ai_api.get_provider()
            except Exception:
                provider = {}
            return plan_video_copywriting_output_budget(
                messages,
                model=active_model,
                provider=provider,
                task_kind=STORY_BUCKET_RECOGNITION_TASK_KIND,
                output_length_contract=(
                    build_video_copywriting_story_bucket_output_length_contract(active_batch)
                ),
                source="video_copywriting_story_bucket_batch",
            )

        # One bounded narrowing step: if the provider rejects the optional
        # thinking control, re-send the identical evidence once without it
        # instead of losing all remaining story buckets.  The evidence, media
        # route, model, and parser stay exactly the same.
        gemini_native_narrowed = False
        while attempt <= max_attempts:
            if task_id != self.video_copywriting_task_id:
                return {}
            try:
                request_budget = current_request_budget()
                max_tokens = request_budget.max_tokens
                request_timeout = self.get_video_copywriting_ai_request_timeout(
                    evidence_summary,
                    max_tokens=max_tokens,
                    attempt=attempt,
                )
                hard_timeout = get_ai_task_hard_timeout_slack(request_timeout)
                transport_detail = self.format_video_copywriting_ai_request_transport_detail(
                    evidence_summary,
                    task_id=task_id,
                )
                self.append_backend_log(
                    f"AI批次[{batch_label}] 述影式 videoBucket 识别 第 {attempt}/{max_attempts} 次：{transport_detail}"
                )
                self.append_video_copywriting_backend_progress(
                    "AI批次识别",
                    getattr(self, "backend_live_progress_target_ratio", 0.0),
                    f"批次 {batch_label} | 剧情桶 {len(batch)} | {transport_detail} | 第 {attempt}/{max_attempts} 次",
                    task_id=task_id,
                    force=True,
                    task_key=f"ai-story-bucket-direct-{batch_label}",
                )
                heartbeat_started = time.monotonic()
                heartbeat_stop = threading.Event()

                def batch_request_heartbeat():
                    while not heartbeat_stop.wait(6.0):
                        if task_id != self.video_copywriting_task_id:
                            return
                        elapsed = int(time.monotonic() - heartbeat_started)
                        self.append_video_copywriting_backend_progress(
                            "AI批次识别",
                            getattr(self, "backend_live_progress_target_ratio", 0.0),
                            f"批次 {batch_label} | 等待模型 {elapsed}s | 第 {attempt}/{max_attempts} 次",
                            task_id=task_id,
                            force=True,
                            task_key=f"ai-story-bucket-direct-{batch_label}",
                        )

                threading.Thread(target=batch_request_heartbeat, daemon=True).start()
                try:
                    last_raw = ""
                    current_routes = tuple(
                        str((item or {}).get("media_transport_route") or "").strip()
                        for item in active_batch
                    )
                    if current_routes != initial_routes:
                        raise VideoCopywritingRecognitionFatalError(
                            f"AI批次[{batch_label}] 重试期间媒体路线发生变化，已拒绝请求。"
                        )
                    gemini_thinking_options = {}
                    if "gemini" in str(active_model or "").strip().lower():
                        try:
                            _thinking_provider_key, _thinking_provider = self.ai_api.get_provider()
                        except Exception:
                            _thinking_provider = {}
                        gemini_thinking_options = (
                            self.build_video_copywriting_declared_gemini_thinking_options(
                                active_model,
                                provider=_thinking_provider,
                                message_chars=len(str(evidence_summary or "")),
                            )
                        )
                        if gemini_native_narrowed and gemini_thinking_options:
                            gemini_thinking_options = {
                                key: value
                                for key, value in gemini_thinking_options.items()
                                if key == "gemini_include_thoughts"
                            }
                        self.append_backend_log(
                            f"AI批次[{batch_label}] 思考控制："
                            + (
                                f"{gemini_thinking_options.get('gemini_thinking_level')}"
                                "（来自该模型声明的可选项）"
                                if gemini_thinking_options
                                else "该模型未声明思考级别，本次不附带 thinkingConfig"
                            )
                            + (
                                "；已按上一轮 400 降档，本轮不再附带思考级别"
                                if gemini_native_narrowed
                                else ""
                            )
                        )
                    native_video_route_lock = current_native_video_route_lock()
                    if native_video_route_lock != initial_native_video_route_lock:
                        raise VideoCopywritingRecognitionFatalError(
                            f"AI批次[{batch_label}] 重试期间任务入口媒体路线锁发生变化，已拒绝请求。"
                        )
                    private_transport_options = {}
                    gemini_upload_binding = self.resolve_video_copywriting_story_bucket_gemini_upload_binding(
                        active_batch,
                        batch_label,
                    )
                    if gemini_upload_binding:
                        private_transport_options["_gemini_upload_binding"] = gemini_upload_binding
                    response = call_video_copywriting_stream_with_deadline(
                        self,
                        ai,
                        messages,
                        hard_timeout=hard_timeout,
                        first_token_timeout=0.0,
                        retries=0,
                        model=active_model,
                        temperature=0.16,
                        max_tokens=max_tokens,
                        output_length_contract=request_budget.output_length_contract,
                        request_timeout=request_timeout,
                        task_kind=STORY_BUCKET_RECOGNITION_TASK_KIND,
                        _require_terminal_finish_reason=True,
                        _native_video_route_lock=copy.deepcopy(initial_native_video_route_lock),
                        **private_transport_options,
                        **gemini_thinking_options,
                    )
                finally:
                    heartbeat_stop.set()

                response_diagnostics = extract_video_copywriting_ai_response_diagnostics(response)
                last_response_diagnostics = response_diagnostics
                if is_video_copywriting_ai_safety_blocked(response_diagnostics):
                    safety_diagnostics_text = format_video_copywriting_ai_safety_diagnostics_for_log(
                        response_diagnostics
                    )
                    debug_path = self.save_video_copywriting_batch_debug(
                        video_path,
                        task_id,
                        batch_label,
                        {
                            "event": "story_bucket_direct_content_filter",
                            "attempt": attempt,
                            "request_timeout": request_timeout,
                            "model": str(active_model or ""),
                            "evidence": evidence_summary,
                            "finish_reason": response_diagnostics.get("finish_reason"),
                            "native_finish_reason": response_diagnostics.get("finish_details"),
                            "finish_message": response_diagnostics.get("finish_message"),
                            "finish_reasons": response_diagnostics.get("finish_reasons"),
                            "safety_ratings": response_diagnostics.get("safety_ratings"),
                            "prompt_feedback": response_diagnostics.get("prompt_feedback"),
                            "usage": response_diagnostics.get("usage"),
                            "request_max_tokens": max_tokens,
                            **_story_bucket_request_text_fingerprint(messages),
                        },
                    )
                    self.append_backend_log(
                        f"AI批次[{batch_label}] 模型返回内容安全阻断，已停止且不重试、不换模、不降证据；"
                        f"安全诊断={safety_diagnostics_text}；诊断文件：{debug_path or '未写入'}",
                        level="ERROR",
                    )
                    raise VideoCopywritingRecognitionFatalError(
                        f"AI批次[{batch_label}] 模型返回内容安全阻断，当前片段未能生成识别结果。"
                        "系统已保留原视频和任务记录，未自动重试或切换模型；"
                        "请记录页面中的任务 ID，并将视频识别日志反馈给客服处理。"
                    )

                raw = self.clean_video_copywriting_ai_text(self.ai_api.extract_text(response))
                last_raw = raw
                usage_text = format_video_copywriting_ai_usage_for_log(
                    response_diagnostics.get("usage")
                )
                self.append_backend_log(
                    f"AI批次[{batch_label}] 返回诊断："
                    f"finish_reason={response_diagnostics.get('finish_reason') or 'unknown'}，"
                    f"native_finish_reason={response_diagnostics.get('finish_details') or 'unknown'}，"
                    f"request_max_tokens={max_tokens}，response_chars={len(raw)}"
                    + (f"，{usage_text}" if usage_text else "")
                )
                parsed = self.parse_video_copywriting_batch_result(raw, active_batch)
                if not parsed:
                    expected_indexes = [
                        int(item.get("index", 0) or 0)
                        for item in active_batch
                        if int(item.get("index", 0) or 0) > 0
                    ]
                    debug_path = self.save_video_copywriting_batch_debug(
                        video_path,
                        task_id,
                        batch_label,
                        {
                            "event": "story_bucket_direct_parse_empty",
                            "attempt": attempt,
                            "request_timeout": request_timeout,
                            "model": str(active_model or ""),
                            "evidence": evidence_summary,
                            "finish_reason": response_diagnostics.get("finish_reason"),
                            "native_finish_reason": response_diagnostics.get("finish_details"),
                            "usage": response_diagnostics.get("usage"),
                            "request_max_tokens": max_tokens,
                            "response_chars": len(raw),
                            "raw_excerpt": raw,
                        },
                    )
                    self.append_backend_log(
                        f"AI批次[{batch_label}] 剧情桶返回不可解析，不使用本地保守时间线补写；诊断：{debug_path or '未写入'}",
                        level="ERROR",
                    )
                    raise VideoCopywritingRecognitionCapacityError(
                        "模型返回不可解析",
                        finish_reason=response_diagnostics.get("finish_reason"),
                        finish_details=response_diagnostics.get("finish_details"),
                        usage=response_diagnostics.get("usage"),
                        request_max_tokens=max_tokens,
                        response_chars=len(raw),
                        expected_indexes=expected_indexes,
                        parsed_indexes=[],
                    )

                missing_batch = self.get_video_copywriting_missing_batch_items(active_batch, parsed)
                if missing_batch:
                    missing_indexes = [
                        int(item.get("index", 0) or 0)
                        for item in missing_batch
                    ]
                    debug_path = self.save_video_copywriting_batch_debug(
                        video_path,
                        task_id,
                        batch_label,
                        {
                            "event": "story_bucket_direct_missing",
                            "attempt": attempt,
                            "request_timeout": request_timeout,
                            "model": str(active_model or ""),
                            "evidence": evidence_summary,
                            "parsed_indexes": sorted(int(index) for index in parsed.keys()),
                            "missing_indexes": missing_indexes,
                            "finish_reason": response_diagnostics.get("finish_reason"),
                            "native_finish_reason": response_diagnostics.get("finish_details"),
                            "usage": response_diagnostics.get("usage"),
                            "request_max_tokens": max_tokens,
                            "response_chars": len(raw),
                            "raw_excerpt": raw,
                        },
                    )
                    self.append_backend_log(
                        f"AI批次[{batch_label}] 剧情桶缺少编号 {', '.join(str(index) for index in missing_indexes)}，不使用本地保守时间线补写；诊断：{debug_path or '未写入'}",
                        level="ERROR",
                    )
                    raise VideoCopywritingRecognitionCapacityError(
                        "模型返回缺少剧情桶编号",
                        finish_reason=response_diagnostics.get("finish_reason"),
                        finish_details=response_diagnostics.get("finish_details"),
                        usage=response_diagnostics.get("usage"),
                        request_max_tokens=max_tokens,
                        response_chars=len(raw),
                        expected_indexes=[int(item.get("index", 0) or 0) for item in active_batch],
                        parsed_indexes=sorted(int(index) for index in parsed.keys()),
                    )

                item_by_index = {
                    int((item or {}).get("index", 0) or 0): item
                    for item in active_batch
                    if int((item or {}).get("index", 0) or 0) > 0
                }
                low_quality = {}
                for parsed_index, parsed_text in list(parsed.items()):
                    item = item_by_index.get(int(parsed_index or 0))
                    quality = self.validate_video_copywriting_clip_result_text(
                        parsed_text,
                        item=item,
                        clip_index=parsed_index,
                    )
                    if not quality.get("ok"):
                        low_quality[int(parsed_index)] = quality
                    else:
                        if quality.get("visual_duplicate_warning"):
                            acceptance_channel = str(
                                quality.get("low_variation_acceptance_channel") or ""
                            ).strip()
                            channel_label = {
                                "shot": "事件摘要",
                                "speech": "原声对白",
                                "dense_visual_timeline": "高密度视觉时间线",
                            }.get(acceptance_channel, "多通道")
                            try:
                                duplicate_ratio = float(
                                    quality.get("visual_duplicate_ratio") or 0.0
                                )
                            except (TypeError, ValueError):
                                duplicate_ratio = 0.0
                            self.append_backend_log(
                                f"AI批次[{batch_label}] 剧情桶 {parsed_index} 画面措辞重复率 {duplicate_ratio:.1%}，"
                                f"但有序时间线、事件覆盖与{channel_label}进展证据通过，按警告保留识别结果。",
                                level="WARN",
                            )
                        if quality.get("audio_dialogue_overlap_warning"):
                            self.append_backend_log(
                                f"AI批次[{batch_label}] 剧情桶 {parsed_index} 未完全命中ASR对白锚点，但时间线/画面覆盖通过，已保留ASR证据继续识别。",
                                level="WARN",
                            )
                if low_quality:
                    reason_text = format_low_quality_reasons(low_quality)
                    should_escalate = self.should_escalate_video_copywriting_story_bucket_model(low_quality)
                    quality_reasons = {
                        str((quality or {}).get("reason") or "").strip()
                        for quality in low_quality.values()
                        if isinstance(quality, dict)
                    }
                    if "timeline_too_sparse_for_story_bucket" in quality_reasons:
                        quality_event = "story_bucket_timeline_sparse_failure"
                    elif "repeated_visual_content" in quality_reasons:
                        quality_event = "story_bucket_repeated_visual_failure"
                    else:
                        quality_event = (
                            "story_bucket_direct_low_quality_escalate"
                            if should_escalate
                            else "story_bucket_direct_low_quality"
                        )
                    debug_path = self.save_video_copywriting_batch_debug(
                        video_path,
                        task_id,
                        batch_label,
                        {
                            "event": quality_event,
                            "attempt": attempt,
                            "request_timeout": request_timeout,
                            "model": str(active_model or ""),
                            "evidence": evidence_summary,
                            "low_quality": low_quality,
                            "raw_excerpt": raw,
                        },
                    )
                    self.append_backend_log(
                        f"AI批次[{batch_label}] 剧情桶质量未通过（{reason_text or 'quality_failed'}），不使用本地保守时间线补写；诊断：{debug_path or '未写入'}",
                        level="ERROR",
                    )
                    quality_error = VideoCopywritingStoryBucketQualityError(
                        "story bucket quality failed"
                        + (" and requires manual escalation" if should_escalate else ""),
                        low_quality=low_quality,
                    )
                    raise VideoCopywritingRecognitionFatalError(
                        f"AI批次[{batch_label}] 剧情桶内容质量未通过，已停止且不自动补写："
                        f"{reason_text or 'quality_failed'}"
                    ) from quality_error

                self.save_video_copywriting_ai_batch_cache(
                    video_path,
                    active_model,
                    [
                        {
                            key: value
                            for key, value in (item or {}).items()
                            if key != "bucket_video_gemini_upload_binding"
                        }
                        for item in batch
                    ],
                    parsed,
                    status=(
                        "story_bucket_source_recovered"
                        if source_recovered_indexes
                        else "story_bucket_direct"
                    ),
                )
                self.update_video_copywriting_provider_capability_profile(
                    active_model,
                    event=(
                        "video_url_success"
                        if int(evidence_summary.get("video_payload_count", 0) or 0)
                        > int(evidence_summary.get("local_video_count", 0) or 0)
                        else "local_video_success"
                    ),
                    evidence_summary=evidence_summary,
                    task_id=task_id,
                )
                self.append_video_copywriting_backend_progress(
                    "AI批次识别",
                    getattr(self, "backend_live_progress_target_ratio", 0.0),
                    f"批次 {batch_label} 已完成 | 返回 {len(parsed)}/{len(active_batch)} 个剧情桶",
                    task_id=task_id,
                    force=True,
                    task_key=f"ai-story-bucket-direct-{batch_label}",
                )
                return parsed
            except VideoCopywritingRecognitionFatalError:
                raise
            except Exception as caught:
                last_error = caught
                message = redact_ai_secret(str(caught) or caught.__class__.__name__)
                caught_low_quality = getattr(caught, "low_quality", None)
                self.save_video_copywriting_batch_debug(
                    video_path,
                    task_id,
                    batch_label,
                    {
                        "event": "story_bucket_direct_request_error",
                        "attempt": attempt,
                        "request_timeout": request_timeout,
                        "model": str(active_model or ""),
                        "evidence": evidence_summary,
                        "low_quality": caught_low_quality,
                        "raw_excerpt": last_raw,
                        "error": message,
                        "finish_reasons": last_response_diagnostics.get("finish_reasons"),
                        "safety_ratings": last_response_diagnostics.get("safety_ratings"),
                        "prompt_feedback": last_response_diagnostics.get("prompt_feedback"),
                    },
                )
                if (
                    int((evidence_summary or {}).get("video_payload_count", 0) or 0) > 0
                    and self.is_video_copywriting_remote_video_fetch_error(caught)
                ):
                    batch_routes = {
                        str((item or {}).get("media_transport_route") or "").strip()
                        for item in active_batch
                    }
                    is_user_bucket_url_route = batch_routes == {"user_bucket_signed_url"}
                    is_relay_file_route = bool(batch_routes & STORY_BUCKET_RELAY_FILE_ROUTES)
                    if is_relay_file_route and attempt < max_attempts:
                        retry_routes = tuple(
                            str((item or {}).get("media_transport_route") or "").strip()
                            for item in active_batch
                        )
                        if retry_routes != initial_routes:
                            raise VideoCopywritingRecognitionFatalError(
                                f"AI批次[{batch_label}] 重试前媒体路线发生变化，已拒绝请求。"
                            ) from caught
                        if current_native_video_route_lock() != initial_native_video_route_lock:
                            raise VideoCopywritingRecognitionFatalError(
                                f"AI批次[{batch_label}] 重试前任务入口媒体路线锁发生变化，已拒绝请求。"
                            ) from caught
                        for item in active_batch:
                            if not isinstance(item, dict):
                                continue
                            item.pop("bucket_video_gemini_file_uri", None)
                            item.pop("bucket_video_payload_error", None)
                            item["_force_gemini_file_reupload"] = True
                        messages, evidence_summary = build_request_messages_and_summary()
                        cooldown = _story_bucket_remote_video_fetch_cooldown_seconds(caught, attempt)
                        self.append_backend_log(
                            f"AI批次[{batch_label}] relay 文件 URI 暂时不可抓取，保持同模型、同媒体路线和同证据，"
                            f"重传当前 videoBucket 后 {cooldown:.0f}s 重试 {attempt + 1}/{max_attempts}：{message[:160]}",
                            level="WARN",
                        )
                        time.sleep(cooldown)
                        attempt += 1
                        continue
                    if not is_user_bucket_url_route:
                        break
                    self.update_video_copywriting_provider_capability_profile(
                        active_model,
                        event="video_url_failed",
                        evidence_summary=evidence_summary,
                        error=caught,
                        task_id=task_id,
                    )
                    self.append_backend_log(
                        f"AI批次[{batch_label}] 当前通道无法读取客户桶签名 URL，已停止且不切换本地视频、图片或纯文字路线：{active_model}",
                        level="ERROR",
                    )
                    raise VideoCopywritingRecognitionFatalError(
                        f"AI批次[{batch_label}] 客户桶签名 URL 未被当前通道接受，媒体路线保持不变：{message}"
                    ) from caught
                low_quality = caught_low_quality
                is_content_quality_error = bool(low_quality) or isinstance(
                    caught,
                    (
                        VideoCopywritingRecognitionCapacityError,
                        VideoCopywritingStoryBucketQualityError,
                    ),
                )
                is_image_safety_error = self.is_video_copywriting_image_safety_error(caught)
                is_payload_size_error = self.is_video_copywriting_payload_size_error(
                    caught,
                    evidence_summary,
                )
                is_account_level_error = self.is_video_copywriting_account_level_ai_error(caught)
                is_permanent_model_error = self.is_video_copywriting_permanent_model_error(caught)
                error_text = str(caught or "").lower()
                is_explicit_quota_error = any(
                    marker in error_text
                    for marker in (
                        "usage limit",
                        "limit has been reached",
                        "额度不足",
                        "余额不足",
                        "quota exceeded",
                        "insufficient quota",
                        "insufficient credits",
                    )
                )
                if is_content_quality_error:
                    reason_text = format_low_quality_reasons(low_quality)
                    self.append_backend_log(
                        f"AI批次[{batch_label}] 内容质量或批次完整性未通过（{reason_text or message}），已停止且不自动重试：{active_model}",
                        level="ERROR",
                    )
                    break
                if (
                    not gemini_native_narrowed
                    and gemini_thinking_options
                    and _is_gemini_native_payload_rejection(caught)
                    and not is_account_level_error
                    and not is_explicit_quota_error
                    and not is_payload_size_error
                    and attempt < max_attempts
                ):
                    gemini_native_narrowed = True
                    self.append_backend_log(
                        f"AI批次[{batch_label}] 厂商拒绝了请求中的可选思考字段，已保持同模型、"
                        f"同媒体路线、同证据与同解析器，去掉思考级别后重试 "
                        f"{attempt + 1}/{max_attempts}：{message[:220]}",
                        level="WARN",
                    )
                    attempt += 1
                    continue
                if (
                    _is_gemini_native_payload_rejection(caught)
                    and _video_bucket_media_looks_invalid(
                        active_batch,
                        getattr(
                            self,
                            "is_video_copywriting_story_bucket_video_container_complete",
                            None,
                        ),
                    )
                ):
                    self.append_backend_log(
                        f"AI批次[{batch_label}] 厂商拒绝了原生视频请求，且当前剧情桶视频本地完整性"
                        f"存疑（moov 元数据正常但 mdat 可能被截断）；已停止本轮，"
                        f"下次运行会重新转码该桶，不重发同一份字节：{message[:200]}",
                        level="ERROR",
                    )
                if (
                    (is_account_level_error or is_explicit_quota_error)
                    and not is_image_safety_error
                    and not is_payload_size_error
                ):
                    self.record_video_copywriting_model_failure(active_model, error=caught, task_id=task_id)
                    self.block_video_copywriting_ai_provider_for_task(active_model, error=caught, task_id=task_id)
                    self.append_backend_log(
                        f"AI批次[{batch_label}] 当前 AI 通道账号级不可用，已停止继续提交批次并保留断点缓存：{redact_ai_secret(str(caught) or caught.__class__.__name__)[:180]}",
                        level="ERROR",
                    )
                    break
                if (
                    is_permanent_model_error
                    and not is_image_safety_error
                    and not is_payload_size_error
                ):
                    self.record_video_copywriting_model_failure(
                        active_model,
                        error=caught,
                        task_id=task_id,
                    )
                    self.append_backend_log(
                        f"AI批次[{batch_label}] 任务锁定模型/通道不可用，已停止当前批次且不会切换模型：{active_model}",
                        level="ERROR",
                    )
                    break
                if is_image_safety_error or is_payload_size_error:
                    self.append_backend_log(
                        f"AI批次[{batch_label}] 内容安全或载荷大小错误不可通过原请求重试，已停止且不切换媒体路线：{active_model}",
                        level="ERROR",
                    )
                    raise VideoCopywritingRecognitionFatalError(
                        f"AI批次[{batch_label}] 当前请求不可重试，媒体路线保持不变：{message}"
                    ) from caught
                is_gateway_disconnect = self.is_video_copywriting_gateway_transport_error(caught)
                is_timeout_or_rate_limit = any(
                    marker in error_text
                    for marker in (
                        "timed out",
                        "timeout",
                        "408",
                        "429",
                        "rate limit",
                        "too many requests",
                        "请求太频繁",
                        "请求过于频繁",
                        "操作过快",
                    )
                )
                if (
                    attempt < max_attempts
                    and is_gateway_disconnect
                    and not is_timeout_or_rate_limit
                    and is_retryable_ai_error(caught)
                ):
                    retry_routes = tuple(
                        str((item or {}).get("media_transport_route") or "").strip()
                        for item in active_batch
                    )
                    if retry_routes != initial_routes:
                        raise VideoCopywritingRecognitionFatalError(
                            f"AI批次[{batch_label}] 重试前媒体路线发生变化，已拒绝请求。"
                        ) from caught
                    if current_native_video_route_lock() != initial_native_video_route_lock:
                        raise VideoCopywritingRecognitionFatalError(
                            f"AI批次[{batch_label}] 重试前任务入口媒体路线锁发生变化，已拒绝请求。"
                        ) from caught
                    cooldown = get_ai_retry_cooldown_seconds(caught, attempt)
                    self.append_backend_log(
                        f"AI批次[{batch_label}] 瞬时传输错误，保持同模型、同媒体路线和同证据请求，{cooldown:.0f}s 后幂等重试 {attempt + 1}/{max_attempts}：{message[:160]}",
                        level="INFO",
                    )
                    time.sleep(cooldown)
                    attempt += 1
                    continue
                break
            attempt += 1

        error = last_error or RuntimeError("剧情桶AI批次请求失败")
        self.record_video_copywriting_model_failure(active_model, error=error, task_id=task_id)
        reason = format_story_bucket_failure_reason(error)[:360]
        message = f"AI批次[{batch_label}] 剧情桶最终失败：{reason}"
        self.append_backend_log(
            f"{message}。已停止本轮识别，避免继续生成残缺全感知数据。",
            level="ERROR",
        )
        raise VideoCopywritingRecognitionFatalError(message) from error
