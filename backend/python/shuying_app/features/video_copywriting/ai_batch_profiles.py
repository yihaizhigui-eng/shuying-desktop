# -*- coding: utf-8 -*-
"""Video copywriting AI batch profile and queue slicing helpers."""

from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path

from shuying_app.features.video_copywriting.output_budget import (
    build_video_copywriting_story_bucket_output_length_contract,
)
from shuying_app.features.video_copywriting.story_bucket_capacity import (
    build_story_bucket_batch_capacity,
)
from shuying_app.services.output_length_control import estimate_output_token_cap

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
STORY_BUCKET_REQUEST_ENVELOPE_BYTES = 96 * 1024
STORY_BUCKET_MEDIA_REFERENCE_ENVELOPE_BYTES = 512
STORY_BUCKET_GEMINI_CONTEXT_TOKENS_DEFAULT = 1_048_576
STORY_BUCKET_NATIVE_CONTEXT_TOKENS_DEFAULT = 262_144
STORY_BUCKET_GEMINI_OUTPUT_TOKENS_DEFAULT = 65_536
STORY_BUCKET_NATIVE_OUTPUT_TOKENS_DEFAULT = 32_768
STORY_BUCKET_GEMINI_VIDEO_REFERENCES_DEFAULT = 10
STORY_BUCKET_NATIVE_VIDEO_REFERENCES_DEFAULT = 4
STORY_BUCKET_NATIVE_VIDEO_TOKENS_PER_SECOND_DEFAULT = 300
STORY_BUCKET_UNKNOWN_VIDEO_SECONDS_DEFAULT = 180
STORY_BUCKET_CONTEXT_USAGE_PERCENT_DEFAULT = 72
STORY_BUCKET_OUTPUT_USAGE_PERCENT_DEFAULT = 80
STORY_BUCKET_DEDICATED_REQUEST_EVENT_NODES = 48
STORY_BUCKET_GEMINI_MAX_BUCKETS_PER_REQUEST_DEFAULT = 2
STORY_BUCKET_NATIVE_MAX_BUCKETS_PER_REQUEST_DEFAULT = 2
STORY_BUCKET_GEMINI_MAX_TEXT_BYTES_PER_REQUEST_DEFAULT = 140 * 1024
STORY_BUCKET_NATIVE_MAX_TEXT_BYTES_PER_REQUEST_DEFAULT = 96 * 1024
STORY_BUCKET_GEMINI_MAX_EVENT_NODES_PER_REQUEST_DEFAULT = 96
STORY_BUCKET_NATIVE_MAX_EVENT_NODES_PER_REQUEST_DEFAULT = 80
STORY_BUCKET_GEMINI_MAX_SECONDS_PER_REQUEST_DEFAULT = 210
STORY_BUCKET_NATIVE_MAX_SECONDS_PER_REQUEST_DEFAULT = 150
STORY_BUCKET_NATIVE_VIDEO_ROUTES = frozenset(
    {
        "local_video_bucket_inline",
        "local_video_bucket_relay_url",
        "local_video_bucket_gemini_file_uri",
        "user_bucket_signed_url",
    }
)
STORY_BUCKET_SINGLE_FILE_REFERENCE_ROUTES = frozenset(
    {
        "local_video_bucket_relay_url",
        "local_video_bucket_gemini_file_uri",
    }
)



def configure_video_copywriting_ai_batch_profiles_dependencies(**deps):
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


def _get_video_recognition_hardware_plan(total_clips=1, total_frames=0, total_batches=1):
    try:
        from shuying_app.workers.resource_planner_resources import get_video_recognition_hardware_plan

        return get_video_recognition_hardware_plan(
            total_clips=total_clips,
            total_frames=total_frames,
            total_batches=total_batches,
            limit=6,
        )
    except Exception:
        return {}


class VideoCopywritingAIBatchProfilesMixin:
    @staticmethod
    def _video_copywriting_positive_number(sources, keys, default=0):
        for source in sources:
            if not isinstance(source, dict):
                continue
            for key in keys:
                try:
                    value = float(source.get(key, 0) or 0)
                except (TypeError, ValueError):
                    continue
                if value > 0:
                    return value
        return float(default or 0)

    def get_video_copywriting_story_bucket_native_capacity(self):
        route = getattr(self, "video_copywriting_media_route_state", None)
        if not isinstance(route, dict):
            route = getattr(self, "video_copywriting_native_video_route", None)
        route = route if isinstance(route, dict) else {}
        profile = getattr(self, "video_copywriting_provider_capability_profile", None)
        profile = profile if isinstance(profile, dict) else {}
        sources = (route, profile)
        model_identity = " ".join(
            str(value or "").strip().lower()
            for value in (
                route.get("selected_model"),
                route.get("protocol"),
                route.get("provider_identity"),
            )
            if str(value or "").strip()
        )
        default_context_tokens = (
            STORY_BUCKET_GEMINI_CONTEXT_TOKENS_DEFAULT
            if "gemini" in model_identity or "google" in model_identity
            else STORY_BUCKET_NATIVE_CONTEXT_TOKENS_DEFAULT
        )
        default_output_tokens = (
            STORY_BUCKET_GEMINI_OUTPUT_TOKENS_DEFAULT
            if "gemini" in model_identity or "google" in model_identity
            else STORY_BUCKET_NATIVE_OUTPUT_TOKENS_DEFAULT
        )
        context_window_tokens = int(
            self._video_copywriting_positive_number(
                sources,
                (
                    "context_window_tokens",
                    "input_context_tokens",
                    "max_input_tokens",
                    "input_token_limit",
                    "context_length",
                ),
                default_context_tokens,
            )
        )
        usage_percent = self.get_video_copywriting_env_int(
            "SHUYING_STORY_BUCKET_CONTEXT_USAGE_PERCENT",
            STORY_BUCKET_CONTEXT_USAGE_PERCENT_DEFAULT,
            40,
            90,
        )
        context_budget_tokens = max(
            16_384,
            int(context_window_tokens * max(int(usage_percent or 0), 1) / 100),
        )
        output_token_limit = int(
            self._video_copywriting_positive_number(
                sources,
                (
                    "max_output_tokens",
                    "output_token_limit",
                    "max_completion_tokens",
                ),
                default_output_tokens,
            )
        )
        output_usage_percent = self.get_video_copywriting_env_int(
            "SHUYING_STORY_BUCKET_OUTPUT_USAGE_PERCENT",
            STORY_BUCKET_OUTPUT_USAGE_PERCENT_DEFAULT,
            40,
            90,
        )
        output_budget_tokens = max(
            4_096,
            int(output_token_limit * max(int(output_usage_percent or 0), 1) / 100),
        )
        is_gemini_model = "gemini" in model_identity or "google" in model_identity
        media_route = str(route.get("media_transport_route") or "").strip()
        single_file_reference_route = media_route in STORY_BUCKET_SINGLE_FILE_REFERENCE_ROUTES
        video_tokens_per_second = self._video_copywriting_positive_number(
            sources,
            (
                "native_video_tokens_per_second",
                "video_tokens_per_second",
                "media_tokens_per_second",
            ),
            STORY_BUCKET_NATIVE_VIDEO_TOKENS_PER_SECOND_DEFAULT,
        )
        declared_video_seconds = self._video_copywriting_positive_number(
            sources,
            (
                "max_native_video_seconds_per_request",
                "native_video_max_seconds_per_request",
                "max_video_seconds_per_request",
                "max_video_duration_seconds",
            ),
            0,
        )
        context_video_seconds = context_budget_tokens / max(video_tokens_per_second, 1.0)
        max_native_video_seconds = (
            min(declared_video_seconds, context_video_seconds)
        if declared_video_seconds > 0
            else context_video_seconds
        )
        default_video_seconds_cap = (
            STORY_BUCKET_GEMINI_MAX_SECONDS_PER_REQUEST_DEFAULT
            if is_gemini_model
            else STORY_BUCKET_NATIVE_MAX_SECONDS_PER_REQUEST_DEFAULT
        )
        max_batch_video_seconds = self.get_video_copywriting_env_int(
            "SHUYING_STORY_BUCKET_MULTI_VIDEO_MAX_SECONDS",
            min(int(max_native_video_seconds), default_video_seconds_cap),
            30,
            max(30, int(max_native_video_seconds)),
        )
        declared_request_bytes = int(
            self._video_copywriting_positive_number(
                sources,
                ("max_request_text_bytes", "max_request_bytes", "request_body_max_bytes"),
                0,
            )
        )
        dynamic_request_bytes = max(
            512 * 1024,
            min(16 * 1024 * 1024, context_budget_tokens * 3),
        )
        max_request_bytes = self.get_video_copywriting_env_int(
            "SHUYING_STORY_BUCKET_MULTI_VIDEO_MAX_REQUEST_BYTES",
            declared_request_bytes or dynamic_request_bytes,
            256 * 1024,
            16 * 1024 * 1024,
        )
        max_text_bytes = self.get_video_copywriting_env_int(
            "SHUYING_STORY_BUCKET_MULTI_VIDEO_MAX_TEXT_BYTES",
            (
                STORY_BUCKET_GEMINI_MAX_TEXT_BYTES_PER_REQUEST_DEFAULT
                if is_gemini_model
                else STORY_BUCKET_NATIVE_MAX_TEXT_BYTES_PER_REQUEST_DEFAULT
            ),
            16 * 1024,
            max_request_bytes,
        )
        max_event_nodes = self.get_video_copywriting_env_int(
            "SHUYING_STORY_BUCKET_MULTI_VIDEO_MAX_EVENT_NODES",
            (
                STORY_BUCKET_GEMINI_MAX_EVENT_NODES_PER_REQUEST_DEFAULT
                if is_gemini_model
                else STORY_BUCKET_NATIVE_MAX_EVENT_NODES_PER_REQUEST_DEFAULT
            ),
            16,
            512,
        )
        default_max_story_buckets = (
            1
            if single_file_reference_route
            else (
                STORY_BUCKET_GEMINI_MAX_BUCKETS_PER_REQUEST_DEFAULT
                if is_gemini_model
                else STORY_BUCKET_NATIVE_MAX_BUCKETS_PER_REQUEST_DEFAULT
            )
        )
        max_story_buckets = self.get_video_copywriting_env_int(
            "SHUYING_STORY_BUCKET_MULTI_VIDEO_MAX_BUCKETS",
            default_max_story_buckets,
            1,
            8,
        )
        default_max_video_references = (
            1
            if single_file_reference_route
            else (
                STORY_BUCKET_GEMINI_VIDEO_REFERENCES_DEFAULT
                if "gemini" in model_identity or "google" in model_identity
                else STORY_BUCKET_NATIVE_VIDEO_REFERENCES_DEFAULT
            )
        )
        max_video_references = int(
            self._video_copywriting_positive_number(
                sources,
                (
                    "max_native_video_references_per_request",
                    "max_video_parts_per_request",
                    "max_videos_per_request",
                ),
                default_max_video_references,
            )
        )
        return {
            "context_window_tokens": context_window_tokens,
            "context_budget_tokens": context_budget_tokens,
            "output_token_limit": output_token_limit,
            "output_budget_tokens": output_budget_tokens,
            "video_tokens_per_second": float(video_tokens_per_second),
            "max_native_video_seconds": float(min(max_native_video_seconds, max_batch_video_seconds)),
            "model_native_video_seconds_cap": float(max_native_video_seconds),
            "max_batch_text_bytes": int(max_text_bytes),
            "max_batch_event_nodes": int(max_event_nodes),
            "max_story_buckets_per_request": int(max_story_buckets),
            "max_request_bytes": int(max_request_bytes),
            "max_video_references": max_video_references,
        }

    def get_video_copywriting_story_bucket_multi_video_limits(self):
        disabled = os.environ.get("SHUYING_DISABLE_MULTI_STORY_BUCKET_BATCH", "").strip().lower()
        allow_multi_story = os.environ.get("SHUYING_ALLOW_MULTI_STORY_BUCKET_BATCH", "").strip().lower()
        if disabled in {"1", "true", "yes", "on"} or allow_multi_story in {"0", "false", "no", "off"}:
            return {"enabled": False, "max_request_bytes": 0}
        capacity = self.get_video_copywriting_story_bucket_native_capacity()
        return {
            **capacity,
            "enabled": True,
            "transport": "native-video-reference",
        }

    @staticmethod
    def _video_copywriting_utf8_size(value):
        if value in (None, ""):
            return 0
        if isinstance(value, bytes):
            return len(value)
        if isinstance(value, (dict, list, tuple)):
            try:
                value = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
            except (TypeError, ValueError):
                value = str(value)
        return len(str(value).encode("utf-8", errors="ignore"))

    @staticmethod
    def _video_copywriting_story_bucket_media_reference(item):
        for key in (
            "bucket_video_gemini_file_uri",
            "bucket_video_file_uri",
            "native_video_file_uri",
            "bucket_video_signed_url",
            "bucket_video_url",
        ):
            value = str((item or {}).get(key) or "").strip()
            if value:
                return value
        return ""

    def estimate_video_copywriting_story_bucket_media_bytes(self, item):
        if self.get_video_copywriting_unit_kind(item) != "story_bucket":
            return 0
        item = item or {}
        reference = self._video_copywriting_story_bucket_media_reference(item)
        if reference:
            return self._video_copywriting_utf8_size(reference) + STORY_BUCKET_MEDIA_REFERENCE_ENVELOPE_BYTES
        route = str(item.get("media_transport_route") or "").strip()
        local_path = str(
            item.get("native_video_media_local_path")
            or item.get("bucket_video_local_path")
            or item.get("local_video_path")
            or ""
        ).strip()
        if route == "local_video_bucket_inline" and local_path:
            try:
                media_bytes = max(0, int(Path(local_path).stat().st_size))
            except (OSError, TypeError, ValueError):
                media_bytes = 0
            if media_bytes <= 0:
                return 0
            # JSON carries Base64, so plan against the real wire size instead
            # of treating a local file as a tiny URI reference.
            base64_bytes = ((media_bytes + 2) // 3) * 4
            return base64_bytes + STORY_BUCKET_MEDIA_REFERENCE_ENVELOPE_BYTES
        return 0

    def estimate_video_copywriting_story_bucket_inline_chars(self, item):
        return self.estimate_video_copywriting_story_bucket_media_bytes(item)

    def estimate_video_copywriting_story_bucket_text_chars(self, item):
        if self.get_video_copywriting_unit_kind(item) != "story_bucket":
            return 0
        total = 0
        for key in (
            "subtitle_text",
            "audio_text",
            "source_clip_summary",
            "story_bucket_summary",
            "bucket_text",
            "video_bucket_text",
            "local_vlm_text",
            "local_vlm_observations",
            "structure_card",
            "event_nodes",
        ):
            value = (item or {}).get(key)
            if value:
                total += self._video_copywriting_utf8_size(value)
        return max(0, int(total))

    @staticmethod
    def get_video_copywriting_story_bucket_seconds(item):
        try:
            seconds = float((item or {}).get("bucket_seconds") or 0.0)
        except (TypeError, ValueError):
            seconds = 0.0
        if seconds > 0.0:
            return seconds
        clip = (item or {}).get("clip") or {}
        if not isinstance(clip, dict):
            return 0.0
        try:
            start = float(clip.get("start_time", 0.0) or 0.0)
            end = float(clip.get("end_time", start) or start)
        except (TypeError, ValueError):
            return 0.0
        return max(end - start, 0.0)

    def is_video_copywriting_native_story_bucket_ready(self, item):
        if self.get_video_copywriting_unit_kind(item) != "story_bucket":
            return False
        route = str((item or {}).get("media_transport_route") or "").strip()
        if route not in STORY_BUCKET_NATIVE_VIDEO_ROUTES:
            return False
        reference = self._video_copywriting_story_bucket_media_reference(item)
        if route == "user_bucket_signed_url":
            return bool(reference)
        return bool(
            reference
            or str(
                (item or {}).get("native_video_media_local_path")
                or (item or {}).get("bucket_video_local_path")
                or (item or {}).get("local_video_path")
                or ""
            ).strip()
            or (item or {}).get("bucket_video_inline_data")
            or (item or {}).get("bucket_video_inline_bytes")
        )

    def estimate_video_copywriting_story_bucket_context_tokens(self, items, limits=None):
        limits = limits or self.get_video_copywriting_story_bucket_multi_video_limits()
        video_tokens_per_second = float(
            limits.get("video_tokens_per_second")
            or STORY_BUCKET_NATIVE_VIDEO_TOKENS_PER_SECOND_DEFAULT
        )
        total = 0
        for item in items or []:
            seconds = (
                self.get_video_copywriting_story_bucket_seconds(item)
                or STORY_BUCKET_UNKNOWN_VIDEO_SECONDS_DEFAULT
            )
            text_bytes = self.estimate_video_copywriting_story_bucket_text_chars(item)
            input_text_tokens = int(math.ceil(text_bytes / 3.0))
            total += int(math.ceil(seconds * video_tokens_per_second))
            event_node_count = int(
                (item or {}).get("event_node_count", 0)
                or len((item or {}).get("event_nodes") or [])
                or 0
            )
            total += input_text_tokens + max(event_node_count, 0) * 18 + 768
        return total

    def estimate_video_copywriting_story_bucket_output_tokens(self, items):
        items = list(items or [])
        if not items:
            return 0
        route = getattr(self, "video_copywriting_media_route_state", None)
        if not isinstance(route, dict):
            route = getattr(self, "video_copywriting_native_video_route", None)
        route = route if isinstance(route, dict) else {}
        model = str(route.get("selected_model") or "")
        provider = getattr(self, "video_copywriting_provider_capability_profile", None)
        provider = provider if isinstance(provider, dict) else route
        contract = build_video_copywriting_story_bucket_output_length_contract(items)
        return estimate_output_token_cap(contract, model=model, provider=provider)

    def build_video_copywriting_story_bucket_capacity_contract(self, items):
        batch = build_story_bucket_batch_capacity(items)
        limits = self.get_video_copywriting_story_bucket_multi_video_limits()
        required_output_tokens = self.estimate_video_copywriting_story_bucket_output_tokens(items)
        return {
            **batch.to_dict(),
            "required_output_tokens": required_output_tokens,
            "output_budget_tokens": int(limits.get("output_budget_tokens") or 0),
            "fits_output_budget": required_output_tokens
            <= int(limits.get("output_budget_tokens") or 0),
        }

    def can_append_video_copywriting_story_bucket_to_batch(
        self,
        batch,
        item,
        *,
        current_inline_chars=0,
        current_text_chars=0,
    ):
        if not batch:
            return True
        if self.get_video_copywriting_unit_kind(item) != "story_bucket":
            return True
        if not all(self.get_video_copywriting_unit_kind(existing) == "story_bucket" for existing in batch):
            return True
        limits = self.get_video_copywriting_story_bucket_multi_video_limits()
        if not limits.get("enabled"):
            return len(batch) < 1
        candidate = list(batch) + [item]
        if len(candidate) > 1 and any(
            self.video_copywriting_story_bucket_requires_dedicated_request(entry)
            for entry in candidate
        ):
            return False
        routes = {
            str((entry or {}).get("media_transport_route") or "").strip()
            for entry in candidate
        }
        if len(routes) > 1 or not routes.issubset(STORY_BUCKET_NATIVE_VIDEO_ROUTES):
            return False
        next_request_bytes = (
            STORY_BUCKET_REQUEST_ENVELOPE_BYTES
            + current_inline_chars
            + self.estimate_video_copywriting_story_bucket_media_bytes(item)
            + current_text_chars
            + self.estimate_video_copywriting_story_bucket_text_chars(item)
        )
        if next_request_bytes > int(limits.get("max_request_bytes") or 0):
            return False
        max_references = int(limits.get("max_video_references") or 0)
        if max_references > 0 and len(candidate) > max_references:
            return False
        max_story_buckets = int(limits.get("max_story_buckets_per_request") or 0)
        if max_story_buckets > 0 and len(candidate) > max_story_buckets:
            return False
        candidate_text_bytes = sum(
            self.estimate_video_copywriting_story_bucket_text_chars(entry)
            for entry in candidate
        )
        max_text_bytes = int(limits.get("max_batch_text_bytes") or 0)
        if max_text_bytes > 0 and candidate_text_bytes > max_text_bytes:
            return False
        candidate_event_nodes = sum(
            max(
                int((entry or {}).get("event_node_count", 0) or 0),
                len((entry or {}).get("event_nodes") or []),
            )
            for entry in candidate
        )
        max_event_nodes = int(limits.get("max_batch_event_nodes") or 0)
        if max_event_nodes > 0 and candidate_event_nodes > max_event_nodes:
            return False
        candidate_seconds = sum(
            self.get_video_copywriting_story_bucket_seconds(entry)
            or STORY_BUCKET_UNKNOWN_VIDEO_SECONDS_DEFAULT
            for entry in candidate
        )
        if candidate_seconds > float(limits.get("max_native_video_seconds") or 0.0):
            return False
        if self.estimate_video_copywriting_story_bucket_context_tokens(candidate, limits) > int(
            limits.get("context_budget_tokens") or 0
        ):
            return False
        if self.estimate_video_copywriting_story_bucket_output_tokens(candidate) > int(
            limits.get("output_budget_tokens") or 0
        ):
            return False
        return True

    @staticmethod
    def video_copywriting_story_bucket_requires_dedicated_request(item):
        current = item if isinstance(item, dict) else {}
        event_nodes = [
            node
            for node in list(current.get("event_nodes") or [])
            if isinstance(node, dict)
        ]
        event_node_count = max(
            int(current.get("event_node_count", 0) or 0),
            len(event_nodes),
        )
        return event_node_count >= STORY_BUCKET_DEDICATED_REQUEST_EVENT_NODES

    def resolve_video_copywriting_story_bucket_batch_clip_limits(self, clip_payloads):
        story_items = [
            item
            for item in clip_payloads or []
            if self.get_video_copywriting_unit_kind(item) == "story_bucket"
        ]
        if not story_items:
            return 1, 1
        limits = self.get_video_copywriting_story_bucket_multi_video_limits()
        if not limits.get("enabled"):
            return 1, 1
        groups = []
        current = []
        current_media_bytes = 0
        current_text_bytes = 0
        for item in story_items:
            if current and not self.can_append_video_copywriting_story_bucket_to_batch(
                current,
                item,
                current_inline_chars=current_media_bytes,
                current_text_chars=current_text_bytes,
            ):
                groups.append(current)
                current = []
                current_media_bytes = 0
                current_text_bytes = 0
            current.append(item)
            current_media_bytes += self.estimate_video_copywriting_story_bucket_media_bytes(item)
            current_text_bytes += self.estimate_video_copywriting_story_bucket_text_chars(item)
        if current:
            groups.append(current)
        dynamic_max = max((len(group) for group in groups), default=1)
        dynamic_start = max(1, min(dynamic_max, int(math.ceil(dynamic_max * 0.65))))
        return dynamic_start, dynamic_max

    def get_video_copywriting_ai_batch_profile(self, clip_payloads):
        clip_payloads = list(clip_payloads or [])
        clip_count = len(clip_payloads)
        frame_count = sum(len(item.get("frame_infos") or []) for item in clip_payloads)
        average_frames = frame_count / max(clip_count, 1)
        story_bucket_ready = any(self.get_video_copywriting_unit_kind(item) == "story_bucket" for item in clip_payloads)
        story_items = [
            item
            for item in clip_payloads
            if self.get_video_copywriting_unit_kind(item) == "story_bucket"
        ]
        story_bucket_video_ready = bool(story_items) and all(
            self.is_video_copywriting_native_story_bucket_ready(item)
            for item in story_items
        )
        story_bucket_routes = {
            str((item or {}).get("media_transport_route") or "").strip()
            for item in story_items
            if str((item or {}).get("media_transport_route") or "").strip()
        }
        story_bucket_text_only = False
        story_bucket_seconds = []
        if story_bucket_ready:
            for item in clip_payloads:
                try:
                    seconds = float((item or {}).get("bucket_seconds") or 0.0)
                except (TypeError, ValueError):
                    seconds = 0.0
                if seconds <= 0.0:
                    clip = (item or {}).get("clip") or {}
                    if isinstance(clip, dict):
                        try:
                            start_seconds = float(clip.get("start_time", 0.0) or 0.0)
                            end_seconds = float(clip.get("end_time", start_seconds) or start_seconds)
                            seconds = max(end_seconds - start_seconds, 0.0)
                        except (TypeError, ValueError):
                            seconds = 0.0
                if seconds > 0.0:
                    story_bucket_seconds.append(seconds)
        average_story_bucket_seconds = (
            sum(story_bucket_seconds) / len(story_bucket_seconds)
            if story_bucket_seconds
            else 0.0
        )
        max_story_bucket_seconds = max(story_bucket_seconds) if story_bucket_seconds else 0.0
        bucket_frames = sum(
            1
            for item in clip_payloads
            for info in item.get("frame_infos") or []
            if str((info or {}).get("bucket_url") or "").strip()
        )
        local_ready_frames = sum(
            1
            for item in clip_payloads
            for info in item.get("frame_infos") or []
            if (info or {}).get("local_evidence_ready") or str((info or {}).get("local_evidence_path") or "").strip()
        )
        manifest_count = sum(
            1
            for item in clip_payloads
            if str((item or {}).get("bucket_manifest_url") or "").strip()
            or str((item or {}).get("local_manifest_path") or "").strip()
            or bool((item or {}).get("local_manifest_available"))
        )
        bucket_ready = (
            clip_count > 0
            and (
                story_bucket_ready
                or manifest_count >= max(1, int(clip_count * 0.8))
                or bucket_frames >= max(1, int(frame_count * 0.8))
                or local_ready_frames >= max(1, int(frame_count * 0.8))
            )
        )
        force_local_images = False
        dynamic_start_clips, dynamic_max_clips = (1, 1)
        if story_bucket_video_ready:
            dynamic_start_clips, dynamic_max_clips = (
                self.resolve_video_copywriting_story_bucket_batch_clip_limits(story_items)
            )
        planning_batch_count = (
            max(1, math.ceil(clip_count / max(dynamic_start_clips, 1)))
            if story_bucket_ready
            else max(1, math.ceil(clip_count / 2))
        )
        recognition_plan = _get_video_recognition_hardware_plan(
            total_clips=clip_count,
            total_frames=frame_count,
            total_batches=max(1, planning_batch_count),
        )
        if bucket_ready:
            if story_bucket_ready:
                cpu_count = os.cpu_count() or 4
                memory_info = get_system_memory_info() or {}
                available_memory_gb = memory_info.get("available_gb")
                memory_load_percent = memory_info.get("load_percent")
                local_worker_hint = int(recognition_plan.get("local_ai_workers") or 1)
                provider_worker_cap = int(recognition_plan.get("provider_worker_cap") or 4)
                if story_bucket_video_ready:
                    default_story_workers = 2
                    default_story_max_workers = 3
                    if cpu_count <= 4 or (available_memory_gb is not None and available_memory_gb < 3.5) or (
                        memory_load_percent is not None and memory_load_percent >= 88
                    ):
                        default_story_workers = 1
                        default_story_max_workers = 1
                    elif cpu_count <= 8 or (available_memory_gb is not None and available_memory_gb < 6) or (
                        memory_load_percent is not None and memory_load_percent >= 78
                    ):
                        default_story_workers = 2
                        default_story_max_workers = 2
                    elif cpu_count >= 16 and (available_memory_gb is None or available_memory_gb >= 12) and (
                        memory_load_percent is None or memory_load_percent < 70
                    ):
                        default_story_workers = 3
                        default_story_max_workers = 4
                    short_story_buckets = (
                        len(story_bucket_seconds) >= max(4, int(clip_count * 0.8))
                        and average_story_bucket_seconds <= 60.0
                        and max_story_bucket_seconds <= 75.0
                    )
                    likely_short_bucket_resume = not story_bucket_seconds and clip_count >= 80
                    if short_story_buckets or likely_short_bucket_resume:
                        default_story_workers = max(default_story_workers, 3)
                        default_story_max_workers = max(default_story_max_workers, 3)
                    remote_request_start = min(3, provider_worker_cap, planning_batch_count)
                    if (
                        cpu_count > 4
                        and (available_memory_gb is None or available_memory_gb >= 6)
                        and (memory_load_percent is None or memory_load_percent < 78)
                    ):
                        default_story_workers = max(default_story_workers, remote_request_start)
                    default_story_workers = max(1, min(default_story_workers, provider_worker_cap))
                    default_story_max_workers = max(
                        default_story_workers,
                        min(default_story_max_workers, provider_worker_cap, planning_batch_count),
                    )
                    multi_video_limits = self.get_video_copywriting_story_bucket_multi_video_limits()
                    if multi_video_limits.get("enabled") and clip_count >= 2:
                        story_start_clips = max(1, min(dynamic_start_clips, clip_count))
                        story_max_clips = max(
                            story_start_clips,
                            min(dynamic_max_clips, clip_count),
                        )
                    else:
                        story_start_clips = 1
                        story_max_clips = 1
                else:
                    default_story_workers = 1
                    default_story_max_workers = 4
                    default_story_max_workers = max(default_story_workers, min(default_story_max_workers, provider_worker_cap))
                    story_start_clips = 1
                    story_max_clips = 1
                story_start_workers = self.get_video_copywriting_env_int(
                    "SHUYING_AI_STORY_BUCKET_START_WORKERS",
                    default_story_workers,
                    1,
                    8,
                )
                story_max_workers = self.get_video_copywriting_env_int(
                    "SHUYING_AI_STORY_BUCKET_MAX_WORKERS",
                    default_story_max_workers,
                    1,
                    8,
                )
                story_max_workers = max(story_start_workers, story_max_workers)
                profile = {
                    "max_clips": story_start_clips,
                    "max_frames": 72 * max(1, int(story_start_clips or 1)),
                    "workers": story_start_workers,
                    "adaptive_min_clips": 1,
                    "adaptive_max_clips": max(int(story_start_clips or 1), int(story_max_clips or 1)),
                    "adaptive_min_frames": 48,
                    "adaptive_max_frames": 96 * max(1, int(story_max_clips or 1)),
                    "adaptive_min_workers": story_start_workers,
                    "adaptive_max_workers": story_max_workers,
                }
            elif clip_count >= 180 or frame_count >= 9000 or average_frames >= 60:
                profile = {"max_clips": 2, "max_frames": 112, "workers": 2, "adaptive_min_clips": 1, "adaptive_max_clips": 3, "adaptive_min_frames": 48, "adaptive_max_frames": 160, "adaptive_min_workers": 1}
            elif clip_count >= 80 or frame_count >= 4500 or average_frames >= 42:
                profile = {"max_clips": 2, "max_frames": 128, "workers": 2, "adaptive_min_clips": 1, "adaptive_max_clips": 3, "adaptive_min_frames": 56, "adaptive_max_frames": 180, "adaptive_min_workers": 1}
            elif clip_count >= 30 or frame_count >= 1800 or average_frames >= 28:
                profile = {"max_clips": 3, "max_frames": 150, "workers": 3, "adaptive_min_clips": 1, "adaptive_max_clips": 4, "adaptive_min_frames": 64, "adaptive_max_frames": 220, "adaptive_min_workers": 1}
            else:
                profile = {"max_clips": 3, "max_frames": 180, "workers": 3, "adaptive_min_clips": 1, "adaptive_max_clips": 4, "adaptive_min_frames": 72, "adaptive_max_frames": 260, "adaptive_min_workers": 1}
        elif clip_count >= 180 or frame_count >= 9000 or average_frames >= 60:
            profile = {"max_clips": 2, "max_frames": 96, "workers": 2, "adaptive_min_clips": 1, "adaptive_max_clips": 3, "adaptive_min_frames": 64, "adaptive_max_frames": 128, "adaptive_min_workers": 1}
        elif clip_count >= 80 or frame_count >= 4500 or average_frames >= 42:
            profile = {"max_clips": 2, "max_frames": 96, "workers": 2, "adaptive_min_clips": 1, "adaptive_max_clips": 3, "adaptive_min_frames": 64, "adaptive_max_frames": 144, "adaptive_min_workers": 1}
        elif clip_count >= 30 or frame_count >= 1800 or average_frames >= 28:
            profile = {"max_clips": 3, "max_frames": 120, "workers": 3, "adaptive_min_clips": 1, "adaptive_max_clips": 4, "adaptive_min_frames": 80, "adaptive_max_frames": 180, "adaptive_min_workers": 1}
        else:
            profile = {"max_clips": 4, "max_frames": 160, "workers": 4, "adaptive_min_clips": 1, "adaptive_max_clips": 5, "adaptive_min_frames": 96, "adaptive_max_frames": 220, "adaptive_min_workers": 1}

        override_start_clips = self.get_video_copywriting_env_int("SHUYING_AI_BATCH_START_CLIPS", None, 1, 12)
        override_max_clips = self.get_video_copywriting_env_int("SHUYING_AI_BATCH_MAX_CLIPS", None, 1, 12)
        override_start_frames = self.get_video_copywriting_env_int("SHUYING_AI_BATCH_START_FRAMES", None, 32, 900)
        override_max_frames = self.get_video_copywriting_env_int("SHUYING_AI_BATCH_MAX_FRAMES", None, 32, 1200)
        if override_max_clips is not None:
            profile["adaptive_max_clips"] = override_max_clips
            profile["adaptive_min_clips"] = min(int(profile.get("adaptive_min_clips", 1) or 1), override_max_clips)
        if override_start_clips is not None:
            profile["max_clips"] = override_start_clips
            profile["adaptive_max_clips"] = max(int(profile.get("adaptive_max_clips", override_start_clips) or override_start_clips), override_start_clips)
        if override_max_frames is not None:
            profile["adaptive_max_frames"] = override_max_frames
            profile["adaptive_min_frames"] = min(int(profile.get("adaptive_min_frames", 32) or 32), override_max_frames)
        if override_start_frames is not None:
            profile["max_frames"] = override_start_frames
            profile["adaptive_max_frames"] = max(int(profile.get("adaptive_max_frames", override_start_frames) or override_start_frames), override_start_frames)
        allow_multi_story = os.environ.get("SHUYING_ALLOW_MULTI_STORY_BUCKET_BATCH", "").strip().lower()
        disable_multi_story = os.environ.get("SHUYING_DISABLE_MULTI_STORY_BUCKET_BATCH", "").strip().lower() in {"1", "true", "yes", "on"}
        if allow_multi_story in {"0", "false", "no", "off"}:
            disable_multi_story = True
        if story_bucket_ready and disable_multi_story:
            profile["max_clips"] = 1
            profile["adaptive_min_clips"] = 1
            profile["adaptive_max_clips"] = 1
            profile["max_frames"] = max(int(profile.get("max_frames", 112) or 112), 112)
            profile["adaptive_min_frames"] = max(96, int(profile.get("adaptive_min_frames", 96) or 96))
            profile["adaptive_max_frames"] = max(profile["max_frames"], min(int(profile.get("adaptive_max_frames", 128) or 128), 160))
        profile["bucket_ready"] = bucket_ready
        profile["story_bucket_ready"] = story_bucket_ready
        profile["story_bucket_video_ready"] = story_bucket_video_ready
        profile["story_bucket_text_only"] = story_bucket_text_only
        profile["media_transport_route"] = (
            next(iter(story_bucket_routes))
            if story_bucket_video_ready and len(story_bucket_routes) == 1
            else ""
        )
        profile["ignore_provider_worker_cache"] = bool(story_bucket_ready)
        profile["force_local_images"] = force_local_images
        profile["local_hardware_workers"] = int(recognition_plan.get("local_ai_workers") or 1)
        profile["provider_worker_cap"] = int(recognition_plan.get("provider_worker_cap") or 4)
        profile["memory_pressure"] = int(recognition_plan.get("memory_pressure") or 0)
        profile["local_frame_count"] = local_ready_frames
        profile["clip_count"] = clip_count
        profile["frame_count"] = frame_count
        profile["average_frames"] = average_frames
        profile["average_story_bucket_seconds"] = round(average_story_bucket_seconds, 3)
        profile["max_story_bucket_seconds"] = round(max_story_bucket_seconds, 3)
        profile["adaptive_min_clips"] = max(1, int(profile.get("adaptive_min_clips", 1) or 1))
        profile["adaptive_max_clips"] = max(profile["adaptive_min_clips"], int(profile.get("adaptive_max_clips", profile["max_clips"]) or profile["max_clips"]))
        profile["max_clips"] = max(profile["adaptive_min_clips"], min(int(profile.get("max_clips", 1) or 1), profile["adaptive_max_clips"]))
        profile["adaptive_min_frames"] = max(1, int(profile.get("adaptive_min_frames", 1) or 1))
        profile["adaptive_max_frames"] = max(profile["adaptive_min_frames"], int(profile.get("adaptive_max_frames", profile["max_frames"]) or profile["max_frames"]))
        profile["max_frames"] = max(profile["adaptive_min_frames"], min(int(profile.get("max_frames", 1) or 1), profile["adaptive_max_frames"]))
        profile["workers"] = max(1, int(profile.get("workers", 1) or 1))
        profile["adaptive_max_workers"] = max(profile["workers"], int(profile.get("adaptive_max_workers", profile["workers"]) or profile["workers"]))
        profile["adaptive_min_workers"] = max(1, min(int(profile.get("adaptive_min_workers", 1) or 1), profile["workers"]))
        if story_bucket_ready:
            provider_cap = max(1, int(profile.get("provider_worker_cap") or profile["adaptive_max_workers"]))
            profile["workers"] = max(1, min(profile["workers"], provider_cap))
            profile["adaptive_max_workers"] = max(profile["workers"], min(profile["adaptive_max_workers"], provider_cap))
            profile["adaptive_min_workers"] = max(1, min(profile["adaptive_min_workers"], profile["workers"]))
        return profile

    def build_video_copywriting_ai_batches(self, clip_payloads, max_clips=None, max_frames=None):
        if max_clips is None or max_frames is None:
            profile = self.get_video_copywriting_ai_batch_profile(clip_payloads)
            max_clips = profile["max_clips"] if max_clips is None else max_clips
            max_frames = profile["max_frames"] if max_frames is None else max_frames
        max_clips = max(1, int(max_clips or 1))
        max_frames = max(1, int(max_frames or 1))
        batches = []
        current = []
        current_frames = 0
        current_inline_chars = 0
        current_text_chars = 0
        for item in clip_payloads or []:
            frame_count = len(item.get("frame_infos") or [])
            if current and (
                len(current) >= max_clips
                or current_frames + frame_count > max_frames
                or not self.can_append_video_copywriting_story_bucket_to_batch(
                    current,
                    item,
                    current_inline_chars=current_inline_chars,
                    current_text_chars=current_text_chars,
                )
            ):
                batches.append(current)
                current = []
                current_frames = 0
                current_inline_chars = 0
                current_text_chars = 0
            current.append(item)
            current_frames += frame_count
            current_inline_chars += self.estimate_video_copywriting_story_bucket_inline_chars(item)
            current_text_chars += self.estimate_video_copywriting_story_bucket_text_chars(item)
        if current:
            batches.append(current)
        return batches

    def get_video_copywriting_ai_batch_workers(self, batch_count, clip_payloads=None):
        env_value = os.environ.get("SHUYING_AI_BATCH_WORKERS", "").strip()
        try:
            batch_count = max(int(batch_count or 1), 1)
        except (TypeError, ValueError):
            batch_count = 1
        if env_value:
            try:
                return max(1, min(int(env_value), 8, batch_count))
            except (TypeError, ValueError):
                pass
        if clip_payloads is not None:
            profile = self.get_video_copywriting_ai_batch_profile(clip_payloads)
            profile_workers = int(profile.get("workers", 1) or 1)
            profile_max_workers = int(profile.get("adaptive_max_workers", profile_workers) or profile_workers)
            cpu_count = os.cpu_count() or 4
            memory_info = get_system_memory_info()
            available_memory_gb = memory_info.get("available_gb")
            memory_load_percent = memory_info.get("load_percent")
            adaptive_cap = profile_max_workers
            if not profile.get("story_bucket_ready"):
                if batch_count >= 12 and cpu_count >= 16:
                    adaptive_cap = max(adaptive_cap, 6)
                elif batch_count >= 8 and cpu_count >= 10:
                    adaptive_cap = max(adaptive_cap, 5)
                elif batch_count >= 5 and cpu_count >= 8:
                    adaptive_cap = max(adaptive_cap, 4)
            if available_memory_gb is not None:
                if available_memory_gb < 3:
                    adaptive_cap = min(adaptive_cap, 2)
                elif available_memory_gb < 5:
                    adaptive_cap = min(adaptive_cap, 3)
            if memory_load_percent is not None:
                if memory_load_percent >= 90:
                    adaptive_cap = min(adaptive_cap, 2)
                elif memory_load_percent >= 82:
                    adaptive_cap = min(adaptive_cap, 3)
            return max(1, min(adaptive_cap, 8, batch_count))
        if batch_count >= 30:
            return min(6, batch_count)
        if batch_count >= 10:
            return min(5, batch_count)
        return max(1, min(4, batch_count))

    def build_video_copywriting_ai_batch_from_queue(self, pending_items, max_clips, max_frames):
        max_clips = max(1, int(max_clips or 1))
        max_frames = max(1, int(max_frames or 1))
        batch = []
        frame_total = 0
        inline_chars = 0
        text_chars = 0
        while pending_items and len(batch) < max_clips:
            item = pending_items[0]
            frame_count = len((item or {}).get("frame_infos") or [])
            if batch and frame_total + frame_count > max_frames:
                break
            if not self.can_append_video_copywriting_story_bucket_to_batch(
                batch,
                item,
                current_inline_chars=inline_chars,
                current_text_chars=text_chars,
            ):
                break
            batch.append(pending_items.popleft())
            frame_total += frame_count
            inline_chars += self.estimate_video_copywriting_story_bucket_inline_chars(item)
            text_chars += self.estimate_video_copywriting_story_bucket_text_chars(item)
        if not batch and pending_items:
            batch.append(pending_items.popleft())
        return batch
