# -*- coding: utf-8 -*-
"""Video copywriting provider capability probing and update."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.parse
import uuid
from pathlib import Path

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


def configure_bucket_provider_update_dependencies(**deps):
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


class VideoCopywritingBucketProviderUpdateMixin:
    def update_video_copywriting_provider_capability_profile(
        self,
        selected_model=None,
        provider=None,
        event="",
        evidence_summary=None,
        error=None,
        task_id=None,
    ):
        if task_id is not None and task_id != getattr(self, "video_copywriting_task_id", None):
            return {}
        profile = dict(getattr(self, "video_copywriting_provider_capability_profile", {}) or {})
        now = time.time()
        profile.setdefault("created_at", now)
        profile["updated_at"] = now
        profile["last_event"] = str(event or "").strip()
        evidence_summary = evidence_summary or {}
        try:
            remote_count = int(evidence_summary.get("remote_image_count", 0) or 0)
            base64_count = int(evidence_summary.get("base64_image_count", 0) or 0)
            video_count = int(evidence_summary.get("video_payload_count", 0) or 0)
            image_count = int(evidence_summary.get("image_payload_count", 0) or 0)
            running_workers = int(evidence_summary.get("running_workers", 0) or 0)
        except (TypeError, ValueError):
            remote_count = base64_count = video_count = image_count = running_workers = 0
        event_key = str(event or "").strip()
        if error is not None:
            profile["last_error"] = redact_ai_secret(str(error) or error.__class__.__name__)[:260]
        if event_key == "video_url_success":
            previous_safe_workers = int(profile.get("safe_workers", 1) or 1)
            previous_probe_workers = int(profile.get("probe_max_workers", previous_safe_workers) or previous_safe_workers)
            successful_workers = max(1, running_workers or previous_safe_workers)
            success_streak = int(profile.get("video_url_success_streak", 0) or 0) + 1
            safe_workers = max(previous_safe_workers, successful_workers)
            probe_workers = max(previous_probe_workers, safe_workers)
            if success_streak >= 2 and probe_workers < 8:
                probe_workers = min(8, max(probe_workers + 1, safe_workers + 1))
                success_streak = 0
            profile.update({
                "preferred_transport": "video_url",
                "video_url_enabled": True,
                "force_local_images": False,
                "safe_workers": safe_workers,
                "probe_max_workers": probe_workers,
                "video_url_success_streak": success_streak,
                "start_frame_limit": max(remote_count or image_count or VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT),
            })
        elif event_key == "video_url_failed":
            gateway_transport_error = bool(error is not None and self.is_video_copywriting_gateway_transport_error(error))
            unsupported_video_url = bool(error is not None and self.is_video_copywriting_video_url_unsupported_error(error))
            formal_video_payload = video_count > 0 and int(evidence_summary.get("local_video_count", 0) or 0) <= 0
            if formal_video_payload:
                profile.update({
                    "preferred_transport": "local_video",
                    "video_url_enabled": False,
                    "force_local_images": False,
                    "safe_workers": 1,
                    "probe_max_workers": 1,
                    "video_url_success_streak": 0,
                    "last_video_url_failed_at": now,
                    "last_video_url_failure_kind": "formal_gateway" if gateway_transport_error else "formal_failed",
                })
            elif gateway_transport_error and not unsupported_video_url:
                previous_safe_workers = int(profile.get("safe_workers", 1) or 1)
                safe_workers = max(1, min(previous_safe_workers, max(1, running_workers - 1 if running_workers else 1)))
                profile.update({
                    "preferred_transport": "video_url",
                    "video_url_enabled": True,
                    "force_local_images": False,
                    "safe_workers": safe_workers,
                    "probe_max_workers": max(safe_workers, min(8, safe_workers + 1)),
                    "video_url_success_streak": 0,
                })
            else:
                profile["video_url_enabled"] = False
                if profile.get("preferred_transport") == "video_url":
                    profile["preferred_transport"] = "local_video"
                if task_id is not None:
                    self.disable_video_copywriting_story_bucket_video_urls_for_task(
                        task_id,
                        reason="video_url_failed",
                    )
                profile["force_local_images"] = False
        elif event_key == "local_video_success":
            profile.update({
                "preferred_transport": "local_video",
                "video_url_enabled": False,
                "force_local_images": False,
                "safe_workers": max(1, running_workers or int(profile.get("safe_workers", 1) or 1)),
            })
        elif event_key == "local_video_failed":
            profile.update({
                "preferred_transport": "local_video",
                "video_url_enabled": False,
                "force_local_images": False,
                "safe_workers": 1,
                "probe_max_workers": 1,
            })
        elif event_key in {
            "remote_images_success",
            "remote_images_failed",
            "remote_images_min_transport_failed",
            "local_lightweight_success",
            "local_lightweight_failed",
        }:
            profile.update({
                "preferred_transport": "local_video",
                "video_url_enabled": False,
                "force_local_images": False,
                "safe_workers": max(1, running_workers or int(profile.get("safe_workers", 1) or 1)),
                "probe_max_workers": max(1, int(profile.get("probe_max_workers", 1) or 1)),
            })
        elif event_key == "batch_success":
            if video_count > 0:
                if evidence_summary.get("local_video_count", 0):
                    profile["preferred_transport"] = "local_video"
                    profile["video_url_enabled"] = False
                else:
                    profile["preferred_transport"] = "video_url"
                    profile["video_url_enabled"] = True
            elif remote_count > 0 or base64_count > 0:
                profile["preferred_transport"] = "local_video"
                profile["force_local_images"] = False
            if image_count > 0:
                profile["start_frame_limit"] = max(
                    VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT,
                    min(image_count, VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT),
                )
        elif event_key == "batch_transport_failed":
            profile["video_url_enabled"] = False
            profile["safe_workers"] = 1
        self.save_video_copywriting_provider_capability_profile(selected_model, provider, profile)
        return profile
