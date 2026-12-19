# -*- coding: utf-8 -*-
"""Video copywriting remote bucket video probe and validation helpers."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.parse
import uuid
from pathlib import Path

from shuying_app.features.video_copywriting.output_budget import (
    plan_video_copywriting_health_probe_budget,
)
from shuying_app.services.vision_model_capabilities import NativeVideoRequiredError

_deps = {}
BASE_DIR = Path(".")
LOCAL_SENSING_VERSION = ""
VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS = 3
VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT = 2
VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT = 3
VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT = 8
VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT = 8
VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = ""
VIDEO_COPYWRITING_PROVIDER_CAPABILITY_CACHE_VERSION = "provider-capability-v1"
VIDEO_COPYWRITING_PROVIDER_CAPABILITY_TTL_SECONDS = 7 * 24 * 60 * 60
VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = ""



def configure_video_copywriting_bucket_remote_videos_dependencies(**deps):
    global BASE_DIR, LOCAL_SENSING_VERSION, VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS, VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT, VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION, VIDEO_COPYWRITING_PROVIDER_CAPABILITY_CACHE_VERSION, VIDEO_COPYWRITING_PROVIDER_CAPABILITY_TTL_SECONDS, VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    LOCAL_SENSING_VERSION = deps.get("LOCAL_SENSING_VERSION", LOCAL_SENSING_VERSION)
    VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS = deps.get("VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS", VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS)
    VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT", VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT)
    VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = deps.get("VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION", VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION)
    VIDEO_COPYWRITING_PROVIDER_CAPABILITY_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_PROVIDER_CAPABILITY_CACHE_VERSION", VIDEO_COPYWRITING_PROVIDER_CAPABILITY_CACHE_VERSION)
    VIDEO_COPYWRITING_PROVIDER_CAPABILITY_TTL_SECONDS = deps.get("VIDEO_COPYWRITING_PROVIDER_CAPABILITY_TTL_SECONDS", VIDEO_COPYWRITING_PROVIDER_CAPABILITY_TTL_SECONDS)
    VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = deps.get("VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE", VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting bucket routes dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


def normalize_ai_base_url(*args, **kwargs):
    return _dep("normalize_ai_base_url")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


def split_internal_model_options(*args, **kwargs):
    return _dep("split_internal_model_options")(*args, **kwargs)


class VideoCopywritingBucketRemoteVideosMixin:
    def build_video_copywriting_remote_video_probe_key(self, model, url):
        parsed_url = urllib.parse.urlparse(str(url or ""))
        host = parsed_url.netloc.lower()
        route_form = "query" if parsed_url.query else "plain"
        try:
            provider_key, provider = self.ai_api.get_provider()
            provider_part = f"{provider_key}:{provider.get('base_url', '')}"
        except Exception:
            provider_part = ""
        provider_hash = hashlib.sha1(provider_part.encode("utf-8", errors="ignore")).hexdigest()[:10] if provider_part else "provider"
        return f"{provider_hash}|{str(model or '').strip()}|{host}|{route_form}|video", host

    def is_video_copywriting_video_url_unsupported_error(self, error):
        text = str(error or "").lower()
        if not text:
            return False
        patterns = (
            "video_url",
            "input_video",
            "video input",
            "video inputs",
            "unsupported content type",
            "unsupported type",
            "invalid content type",
            "invalid type",
            "does not support video",
            "not support video",
            "only image",
            "only supports image",
            "unknown field",
            "unrecognized request argument",
        )
        return any(pattern in text for pattern in patterns)

    def is_video_copywriting_remote_video_fetch_error(self, error):
        text = str(error or "").lower()
        if not text:
            return False
        if self.is_video_copywriting_video_url_unsupported_error(error):
            return True
        patterns = (
            "unable to download content from the provided url",
            "download content from the provided url",
            "error while downloading file",
            "while downloading file",
            "downloading file",
            "provided url",
            "video url",
            "remote video",
            "failed to download",
            "download video",
            "download file",
            "could not fetch",
            "fetch failed",
            "timed out while downloading",
            "url expired",
            "url not found",
            "object not found",
            "no such key",
        )
        return any(pattern in text for pattern in patterns)

    def probe_video_copywriting_ai_remote_video_fetch(self, selected_model, url, task_id):
        url = str(url or "").strip()
        if not url:
            return False, "无远程桶视频URL"
        require_route = getattr(self, "require_video_copywriting_native_video_route", None)
        if not callable(require_route):
            raise RuntimeError("AI端视频预检缺少任务入口的不可变原生视频路线。")
        try:
            native_video_route_lock = require_route(
                has_user_bucket=True,
                selected_model=selected_model,
                task_id=task_id,
            )
        except Exception as error:
            raise RuntimeError(f"AI端视频预检请求路由校验失败：{redact_ai_secret(str(error))[:160]}") from error
        if os.environ.get("SHUYING_DISABLE_AI_REMOTE_VIDEO_PROBE", "").strip().lower() in {"1", "true", "yes", "on"}:
            return True, "已按环境变量跳过AI端远程视频预检"
        cache_key, host = self.build_video_copywriting_remote_video_probe_key(selected_model, url)
        now = time.time()
        cache = getattr(self, "video_copywriting_ai_remote_video_probe_cache", {}) or {}
        cached = cache.get(cache_key)
        if isinstance(cached, dict):
            try:
                cached_at = float(cached.get("time", 0.0) or 0.0)
            except (TypeError, ValueError):
                cached_at = 0.0
            ttl = 30 * 60 if cached.get("ok") else 5 * 60
            if now - cached_at < ttl:
                return bool(cached.get("ok")), str(cached.get("message") or "")
        ai = AIManager(self.ai_api)
        messages = [
            {
                "role": "system",
                "content": "你只做视频链接读取预检。能读取视频就只回答 OK，不要描述视频内容。",
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "请读取这段视频。能读取就只回答 OK。"},
                    {"type": "video_url", "video_url": {"url": url}},
                ],
            },
        ]
        last_message = ""
        attempts = 2
        for attempt in range(1, attempts + 1):
            if task_id != getattr(self, "video_copywriting_task_id", None):
                return False, "任务已取消"
            try:
                try:
                    _provider_key, provider = self.ai_api.get_provider()
                except Exception:
                    provider = {}
                probe_budget = plan_video_copywriting_health_probe_budget(
                    expected_response="OK",
                    model=str(selected_model or "").strip(),
                    provider=provider,
                )
                ai.chat(
                    messages,
                    retries=0,
                    model=str(selected_model or "").strip(),
                    temperature=0,
                    max_tokens=probe_budget.max_tokens,
                    request_timeout=90,
                    # This is the intentionally tiny, explicitly classified
                    # readability probe; it is not a generation request.
                    task_kind="video_copywriting_health_probe",
                    _native_video_route_lock=dict(native_video_route_lock),
                )
                message = f"AI端远程桶视频预检通过：{host}"
                cache[cache_key] = {"ok": True, "message": message, "time": now}
                self.video_copywriting_ai_remote_video_probe_cache = cache
                return True, message
            except NativeVideoRequiredError as error:
                message = redact_ai_secret(str(error) or error.__class__.__name__)
                raise RuntimeError(f"AI端视频预检请求路由校验失败：{message[:160]}") from error
            except Exception as error:
                last_message = redact_ai_secret(str(error) or error.__class__.__name__)
                if self.is_video_copywriting_account_level_ai_error(error):
                    self.block_video_copywriting_ai_provider_for_task(
                        selected_model,
                        error=error,
                        task_id=task_id,
                    )
                    break
                retryable = (
                    self.is_video_copywriting_remote_video_fetch_error(error)
                    or self.is_video_copywriting_gateway_transport_error(error)
                    or is_retryable_ai_error(error)
                )
                if retryable and attempt < attempts and not self.is_video_copywriting_video_url_unsupported_error(error):
                    self.append_backend_log(
                        f"AI端远程桶视频预检失败，正在重试 {attempt + 1}/{attempts}：{last_message[:120]}",
                        level="WARN",
                    )
                    time.sleep(1.5 * attempt)
                    continue
                break
        message = f"AI端远程桶视频预检失败：{host} | {last_message[:140]}"
        cache[cache_key] = {"ok": False, "message": message, "time": now}
        self.video_copywriting_ai_remote_video_probe_cache = cache
        return False, message

    def get_video_copywriting_first_bucket_video_url(self, clip_payloads):
        for item in clip_payloads or []:
            url = str((item or {}).get("bucket_video_url") or "").strip()
            if url:
                return url
        return ""

    def validate_video_copywriting_ai_remote_video_access(self, clip_payloads, selected_model, task_id):
        if not self.should_enable_video_copywriting_story_bucket_video_urls(task_id):
            raise RuntimeError("用户桶视频 URL 路线未启用，已停止识别；不会切换述影 Files 或 inline。")
        first_url = self.get_video_copywriting_first_bucket_video_url(clip_payloads)
        if not first_url:
            raise RuntimeError("用户桶未生成可读取的签名 URL，已停止识别；不会切换服务器视频路线。")
        local_ok, local_message = self.probe_video_copywriting_bucket_url_get_ready(first_url, timeout=4)
        if not local_ok:
            reason = f"本机无法读取桶视频URL：{local_message}"
            raise RuntimeError(f"{reason}；已停止识别，不切换述影 Files、inline 或本地视频上传。")
        self.append_video_copywriting_backend_progress(
            "桶视频证据",
            getattr(self, "backend_live_progress_target_ratio", 0.0),
            "正在让AI端预检远程桶视频读取能力",
            task_id=task_id,
            force=True,
            task_key="bucket-ai-video-probe",
        )
        ok, message = self.probe_video_copywriting_ai_remote_video_fetch(selected_model, first_url, task_id)
        if ok:
            self.append_backend_log(message)
            self.append_video_copywriting_backend_progress(
                "桶视频证据",
                getattr(self, "backend_live_progress_target_ratio", 0.0),
                "AI端桶视频预检通过，后续剧情桶优先使用视频URL加速",
                task_id=task_id,
                force=True,
                task_key="bucket-ai-video-probe",
            )
            return True, message
        self.append_backend_log(
            f"{message}。用户桶 URL 无法被当前上游直接读取，已停止本轮；不会把视频改传述影服务器。",
            level="ERROR",
        )
        self.append_video_copywriting_backend_progress(
            "桶视频证据",
            getattr(self, "backend_live_progress_target_ratio", 0.0),
            "AI端桶视频预检未通过，已明确失败",
            task_id=task_id,
            force=True,
            level="ERROR",
            task_key="bucket-ai-video-probe",
        )
        raise RuntimeError(f"{message}；已停止识别，不切换述影 Files、inline 或本地视频上传。")
