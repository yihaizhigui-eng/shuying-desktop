# -*- coding: utf-8 -*-
"""Video copywriting story bucket transport gates."""

from __future__ import annotations

import os

LOCAL_SENSING_VERSION = ""
VIDEO_COPYWRITING_EVENT_TIMELINE_MAX_NODES_PER_BUCKET = 720
VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = 4.0
VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT = 72
VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS = 135.0
VIDEO_COPYWRITING_STORY_BUCKET_MIN_SECONDS = 30.0
VIDEO_COPYWRITING_STORY_BUCKET_TARGET_SECONDS = 60.0
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_FIRST_TRANSPORT = True
build_event_timeline_nodes = None
build_story_structure_card = None


def configure_story_bucket_transport_dependencies(**deps):
    global LOCAL_SENSING_VERSION, VIDEO_COPYWRITING_EVENT_TIMELINE_MAX_NODES_PER_BUCKET, VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT, VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_MIN_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_TARGET_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_FIRST_TRANSPORT, build_event_timeline_nodes, build_story_structure_card
    LOCAL_SENSING_VERSION = deps.get("LOCAL_SENSING_VERSION", LOCAL_SENSING_VERSION)
    VIDEO_COPYWRITING_EVENT_TIMELINE_MAX_NODES_PER_BUCKET = deps.get("VIDEO_COPYWRITING_EVENT_TIMELINE_MAX_NODES_PER_BUCKET", VIDEO_COPYWRITING_EVENT_TIMELINE_MAX_NODES_PER_BUCKET)
    VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = deps.get("VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS", VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS)
    VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT)
    VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS", VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS)
    VIDEO_COPYWRITING_STORY_BUCKET_MIN_SECONDS = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_MIN_SECONDS", VIDEO_COPYWRITING_STORY_BUCKET_MIN_SECONDS)
    VIDEO_COPYWRITING_STORY_BUCKET_TARGET_SECONDS = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_TARGET_SECONDS", VIDEO_COPYWRITING_STORY_BUCKET_TARGET_SECONDS)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_FIRST_TRANSPORT = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_FIRST_TRANSPORT", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_FIRST_TRANSPORT)
    build_event_timeline_nodes = deps.get("build_event_timeline_nodes", build_event_timeline_nodes)
    build_story_structure_card = deps.get("build_story_structure_card", build_story_structure_card)


class VideoCopywritingStoryBucketTransportMixin:
    def get_video_copywriting_env_int(self, name, default=None, minimum=None, maximum=None):
        raw_value = os.environ.get(str(name or ""), "").strip()
        if not raw_value:
            value = default
        else:
            try:
                value = int(float(raw_value))
            except (TypeError, ValueError):
                return default
        if value is None:
            return None
        if minimum is not None:
            value = max(int(minimum), value)
        if maximum is not None:
            value = min(int(maximum), value)
        return value


    def should_enable_video_copywriting_story_bucket_video_urls(self, task_id=None):
        disabled = os.environ.get("SHUYING_DISABLE_STORY_BUCKET_VIDEO_URLS", "").strip().lower()
        if disabled in {"1", "true", "yes", "on"}:
            return False
        enabled = os.environ.get("SHUYING_ENABLE_STORY_BUCKET_VIDEO_URLS", "").strip().lower()
        if enabled in {"0", "false", "no", "off"}:
            return False
        active_task_id = task_id if task_id is not None else getattr(self, "video_copywriting_task_id", 0)
        try:
            active_task_id = int(active_task_id or 0)
            disabled_task_id = int(getattr(self, "video_copywriting_video_url_disabled_task_id", 0) or 0)
        except (TypeError, ValueError):
            active_task_id = 0
            disabled_task_id = 0
        if active_task_id > 0 and disabled_task_id == active_task_id:
            return False
        return True

    def video_copywriting_model_supports_story_bucket_video_url(self, model):
        model_key = str(model or "").strip().lower()
        if not model_key:
            return False
        profile = getattr(self, "video_copywriting_provider_capability_profile", {}) or {}
        if isinstance(profile, dict) and profile.get("video_url_enabled") is True and profile.get("preferred_transport") == "video_url":
            return True
        enabled = os.environ.get("SHUYING_ENABLE_STORY_BUCKET_VIDEO_URLS", "").strip().lower()
        if enabled in {"1", "true", "yes", "on"}:
            return True
        supported_markers = (
            "gemini",
            "gemma",
            "google/",
            "models/gemini",
            "vision",
            "video",
            "vl",
        )
        return any(marker in model_key for marker in supported_markers)

    def should_use_video_copywriting_story_bucket_video_url_for_model(self, model, task_id=None):
        if not self.should_enable_video_copywriting_story_bucket_video_urls(task_id):
            return False
        if not self.video_copywriting_model_supports_story_bucket_video_url(model):
            return False
        profile = getattr(self, "video_copywriting_provider_capability_profile", {}) or {}
        if profile.get("video_url_enabled") is False:
            return False
        return True

    def disable_video_copywriting_story_bucket_video_urls_for_task(self, task_id, reason=""):
        if task_id != getattr(self, "video_copywriting_task_id", None):
            return False
        self.video_copywriting_video_url_disabled_task_id = int(task_id or 0)
        self.video_copywriting_video_url_disabled_reason = str(reason or "").strip()
        return True


    def clear_video_copywriting_story_bucket_video_urls(self, clip_payloads):
        cleared = 0
        for item in clip_payloads or []:
            if not isinstance(item, dict):
                continue
            if str(item.get("bucket_video_url") or "").strip():
                cleared += 1
            item["bucket_video_url"] = ""
            item["bucket_video_key"] = ""
            item["bucket_video_signed_url"] = ""
            item["bucket_video_ai_route"] = ""
            item["bucket_video_public_ai_url"] = False
            item["bucket_video_local_retry"] = True
        return cleared

    def video_copywriting_item_has_bucket_video(self, item):
        return bool(str((item or {}).get("bucket_video_url") or "").strip())


    def video_copywriting_item_has_story_bucket_video(self, item):
        if self.get_video_copywriting_unit_kind(item) != "story_bucket":
            return False
        return bool(
            str(
                (item or {}).get("bucket_video_url")
                or (item or {}).get("native_video_media_local_path")
                or (item or {}).get("bucket_video_local_path")
                or (item or {}).get("local_video_path")
                or ""
            ).strip()
        )

    def video_copywriting_payloads_have_story_bucket_video(self, clip_payloads):
        story_items = [
            item
            for item in clip_payloads or []
            if self.get_video_copywriting_unit_kind(item) == "story_bucket"
        ]
        return bool(story_items) and all(self.video_copywriting_item_has_story_bucket_video(item) for item in story_items)

    def get_video_copywriting_story_bucket_video_url(self, item, task_id=None, model=None):
        if model is not None:
            if not self.should_use_video_copywriting_story_bucket_video_url_for_model(model, task_id):
                return ""
        elif not self.should_enable_video_copywriting_story_bucket_video_urls(task_id):
            return ""
        if self.get_video_copywriting_unit_kind(item) != "story_bucket":
            return ""
        route = str((item or {}).get("media_transport_route") or "").strip()
        if route in {
            "local_video_bucket_inline",
            "local_video_bucket_relay_url",
            "local_video_bucket_gemini_file_uri",
        }:
            return ""
        if route and route != "user_bucket_signed_url":
            return ""
        return str((item or {}).get("bucket_video_url") or "").strip()
