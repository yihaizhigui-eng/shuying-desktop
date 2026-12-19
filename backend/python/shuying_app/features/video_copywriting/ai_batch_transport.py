# -*- coding: utf-8 -*-
"""Video copywriting AI request timeout, transport, and payload retry helpers."""

from __future__ import annotations

import math

_deps = {}
VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_MAX_WORKERS = 3
VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS = 2
VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT = 2
VIDEO_COPYWRITING_AI_REQUEST_CLIP_FRAME_LIMIT = 24
VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT = 3
VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT = 8
VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT = 8
VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_FRAME_LIMIT = 36
VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT = 72



def configure_video_copywriting_ai_batch_transport_dependencies(**deps):
    global VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_MAX_WORKERS, VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS, VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_CLIP_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_FRAME_LIMIT, VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT
    _deps.update(deps)
    VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_MAX_WORKERS = deps.get("VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_MAX_WORKERS", VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_MAX_WORKERS)
    VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS = deps.get("VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS", VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS)
    VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT", VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_CLIP_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_CLIP_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_CLIP_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_FRAME_LIMIT)
    VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting AI batching dependency not configured: {name}")
    return value


def get_system_memory_info(*args, **kwargs):
    return _dep("get_system_memory_info")(*args, **kwargs)


def is_video_copywriting_vision_model(*args, **kwargs):
    return _dep("is_video_copywriting_vision_model")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


def score_video_copywriting_vision_model_speed(*args, **kwargs):
    return _dep("score_video_copywriting_vision_model_speed")(*args, **kwargs)


class VideoCopywritingAIBatchTransportMixin:
    def get_video_copywriting_default_ai_request_timeout(self):
        api = getattr(self, "ai_api", None)
        if hasattr(api, "get_request_timeout"):
            try:
                configured = api.get_request_timeout()
            except Exception:
                configured = None
            try:
                return max(0, int(float(configured or 0)))
            except (TypeError, ValueError, OverflowError):
                return 0
        try:
            configured = ((getattr(api, "settings", {}) or {}).get("request", {}) or {}).get("timeout")
            return max(0, int(float(configured or 0)))
        except (TypeError, ValueError, OverflowError):
            return 0

    def get_video_copywriting_ai_request_timeout(self, evidence_summary=None, max_tokens=0, attempt=1):
        evidence_summary = evidence_summary or {}
        try:
            attempt = max(int(attempt or 1), 1)
        except (TypeError, ValueError):
            attempt = 1
        image_count = max(int(evidence_summary.get("image_payload_count", 0) or 0), 0)
        remote_count = max(int(evidence_summary.get("remote_image_count", 0) or 0), 0)
        video_count = max(int(evidence_summary.get("video_payload_count", 0) or 0), 0)
        base64_count = max(int(evidence_summary.get("base64_image_count", 0) or 0), 0)
        clip_count = max(int(evidence_summary.get("clip_count", 0) or 0), 1)
        content_chars = max(int(evidence_summary.get("content_chars", 0) or 0), 0)
        try:
            max_tokens = max(int(max_tokens or 0), 0)
        except (TypeError, ValueError):
            max_tokens = 0

        default_timeout = self.get_video_copywriting_default_ai_request_timeout()
        timeout_cap = self.get_video_copywriting_env_int("SHUYING_VIDEO_AI_REQUEST_TIMEOUT_MAX", 480, 120, 900)
        min_timeout = self.get_video_copywriting_env_int("SHUYING_VIDEO_AI_REQUEST_TIMEOUT_MIN", 75, 30, timeout_cap)
        timeout = max(default_timeout, min_timeout)
        timeout += clip_count * 6
        timeout += image_count * 0.9
        timeout += remote_count * 0.35
        timeout += video_count * 35
        timeout += base64_count * 0.85
        timeout += content_chars / 1000.0
        timeout += max_tokens / 130.0
        timeout += (attempt - 1) * 30

        if image_count >= 96 or remote_count >= 80:
            timeout = max(timeout, 240)
        elif image_count >= 64 or remote_count >= 48:
            timeout = max(timeout, 190)
        elif image_count >= 32:
            timeout = max(timeout, 140)
        if video_count > 0:
            timeout = max(timeout, 220)
        if base64_count >= 32:
            timeout = max(timeout, 210)
        elif base64_count >= 12:
            timeout = max(timeout, 150)

        timeout = min(timeout, max(timeout_cap, default_timeout))
        return max(default_timeout, int(math.ceil(timeout / 5.0) * 5))


    def is_video_copywriting_gateway_transport_error(self, error):
        text = str(error or "").lower()
        if not text:
            return False
        patterns = (
            "gateway connection",
            "connection was closed",
            "connection reset",
            "remote end closed",
            "server disconnected",
            "upstream disconnected",
            "聚合网关",
            "网关连接",
            "连接被服务器断开",
            "服务器断开",
        )
        return any(pattern in text for pattern in patterns)

    def is_video_copywriting_payload_size_error(self, error, evidence_summary=None):
        text = str(error or "").lower()
        size_patterns = (
            "413",
            "payload too large",
            "request entity too large",
            "request body too large",
            "body too large",
            "request too large",
            "content length",
            "content too large",
            "too many images",
            "context length",
            "maximum context",
            "超过上限",
            "请求体过大",
            "请求过大",
            "图片过多",
        )
        return any(pattern in text for pattern in size_patterns)

    def is_video_copywriting_image_safety_error(self, error):
        text = str(error or "").lower()
        if not text:
            return False
        patterns = (
            "input image may contain content",
            "content safety system",
            "image may contain content",
            "image content policy",
            "safety system",
            "blocked by safety",
            "content that is not allowed",
        )
        return any(pattern in text for pattern in patterns)

    def disable_video_copywriting_image_payloads_for_retry(self, batch, reason=""):
        changed = 0
        for item in batch or []:
            if not isinstance(item, dict):
                continue
            if not item.get("_ai_disable_image_payloads"):
                changed += 1
            item["_ai_disable_image_payloads"] = True
            item["_ai_disable_image_payloads_reason"] = str(reason or "").strip()
        return changed

    def disable_video_copywriting_video_payloads_for_retry(self, batch, reason=""):
        changed = 0
        for item in batch or []:
            if not isinstance(item, dict):
                continue
            if not item.get("_ai_disable_video_payloads"):
                changed += 1
            item["_ai_disable_video_payloads"] = True
            item["_ai_disable_video_payloads_reason"] = str(reason or "").strip()
        return changed


    def format_video_copywriting_payload_size(self, size):
        try:
            size = max(0, int(size or 0))
        except (TypeError, ValueError):
            size = 0
        if size >= 1024 * 1024:
            return f"{size / 1024 / 1024:.1f}MB"
        if size >= 1024:
            return f"{math.ceil(size / 1024)}KB"
        return f"{size}B"

    def format_video_copywriting_ai_request_transport_detail(self, evidence_summary=None, task_id=None):
        evidence_summary = evidence_summary or {}
        try:
            image_count = int(evidence_summary.get("image_payload_count", 0) or 0)
            remote_count = int(evidence_summary.get("remote_image_count", 0) or 0)
            video_count = int(evidence_summary.get("video_payload_count", 0) or 0)
            local_video_count = int(evidence_summary.get("local_video_count", 0) or 0)
            local_video_chars = int(evidence_summary.get("local_video_chars", 0) or 0)
            base64_count = int(evidence_summary.get("base64_image_count", 0) or 0)
            base64_chars = int(evidence_summary.get("base64_image_chars", 0) or 0)
            content_chars = int(evidence_summary.get("content_chars", 0) or 0)
        except (TypeError, ValueError):
            image_count = remote_count = video_count = local_video_count = local_video_chars = base64_count = base64_chars = content_chars = 0
        if video_count > 0:
            if local_video_count > 0:
                size_text = f" | 视频约 {self.format_video_copywriting_payload_size(local_video_chars)}" if local_video_chars > 0 else ""
                return f"本地 videoBucket 运行中 | 视频 {local_video_count}{size_text} | 文本 {content_chars}字"
            return f"远程桶视频运行中 | 视频 {video_count} | 文本 {content_chars}字"
        if base64_count > 0:
            return f"关键帧兜底运行中 | 图片 {base64_count} | 文本 {content_chars}字"
        if remote_count > 0:
            return f"远程关键帧兜底运行中 | 图片 {remote_count} | 文本 {content_chars}字"
        return f"videoBucket 文本伴随证据运行中 | 文本 {content_chars}字"
