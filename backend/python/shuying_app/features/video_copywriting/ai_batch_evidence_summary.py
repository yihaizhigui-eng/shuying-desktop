# -*- coding: utf-8 -*-
"""Video copywriting AI batch evidence summary helpers."""

from __future__ import annotations

import math
import os
import time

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



def configure_video_copywriting_ai_batch_evidence_summary_dependencies(**deps):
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


class VideoCopywritingAIBatchEvidenceSummaryMixin:
    def summarize_video_copywriting_clip_evidence(self, item):
        item = item or {}
        frame_infos = list(item.get("frame_infos") or [])
        frame_count = len(frame_infos)
        bucket_frame_count = sum(1 for info in frame_infos if str((info or {}).get("bucket_url") or "").strip())
        local_frame_count = sum(1 for info in frame_infos if str((info or {}).get("path") or "").strip())
        local_evidence_frame_count = sum(
            1
            for info in frame_infos
            if (info or {}).get("local_evidence_ready") or str((info or {}).get("local_evidence_path") or "").strip()
        )
        return {
            "index": int(item.get("index", 0) or 0),
            "frame_count": frame_count,
            "bucket_frame_count": bucket_frame_count,
            "local_frame_count": local_frame_count,
            "local_evidence_frame_count": local_evidence_frame_count,
            "has_manifest": bool(
                str(item.get("bucket_manifest_url") or "").strip()
                or str(item.get("local_manifest_path") or "").strip()
                or item.get("local_manifest_available")
            ),
            "has_bucket_manifest": bool(str(item.get("bucket_manifest_url") or "").strip()),
            "has_local_manifest": bool(str(item.get("local_manifest_path") or "").strip() or item.get("local_manifest_available")),
            "has_bucket_video": self.video_copywriting_item_has_bucket_video(item),
            "unit_kind": self.get_video_copywriting_unit_kind(item),
            "event_node_count": int(item.get("event_node_count", 0) or len(item.get("event_nodes") or [])),
            "subtitle_chars": len(str(item.get("subtitle_text") or "")),
            "audio_chars": len(str(item.get("audio_text") or "")),
        }

    def summarize_video_copywriting_batch_evidence(self, batch, messages=None):
        batch = list(batch or [])
        clip_summaries = [self.summarize_video_copywriting_clip_evidence(item) for item in batch]
        frame_count = sum(item["frame_count"] for item in clip_summaries)
        bucket_frame_count = sum(item["bucket_frame_count"] for item in clip_summaries)
        manifest_count = sum(1 for item in clip_summaries if item["has_manifest"])
        bucket_manifest_count = sum(1 for item in clip_summaries if item.get("has_bucket_manifest"))
        local_manifest_count = sum(1 for item in clip_summaries if item.get("has_local_manifest"))
        local_frame_count = sum(item["local_frame_count"] for item in clip_summaries)
        local_evidence_frame_count = sum(item.get("local_evidence_frame_count", 0) for item in clip_summaries)
        image_payload_count = 0
        base64_image_count = 0
        base64_image_chars = 0
        remote_image_count = 0
        video_payload_count = 0
        remote_video_count = 0
        local_video_count = 0
        local_video_chars = 0
        text_part_count = 0
        content_chars = 0
        if isinstance(messages, list):
            for message in messages:
                content = (message or {}).get("content")
                parts = content if isinstance(content, list) else [content]
                for part in parts:
                    if isinstance(part, dict):
                        part_type = str(part.get("type") or "")
                        if part_type == "image_url":
                            image_payload_count += 1
                            url = str(((part.get("image_url") or {}).get("url")) or "")
                            if url.startswith("data:"):
                                base64_image_count += 1
                                base64_image_chars += len(url)
                            elif url:
                                remote_image_count += 1
                        elif part_type == "video_url":
                            video_payload_count += 1
                            url = str(((part.get("video_url") or {}).get("url")) or "")
                            if url.startswith("data:"):
                                local_video_count += 1
                                local_video_chars += len(url)
                            elif url:
                                remote_video_count += 1
                        elif part_type == "text":
                            text_part_count += 1
                            content_chars += len(str(part.get("text") or ""))
                    elif isinstance(part, str):
                        text_part_count += 1
                        content_chars += len(part)
        return {
            "indexes": [item["index"] for item in clip_summaries if item["index"] > 0],
            "clip_count": len(batch),
            "frame_count": frame_count,
            "bucket_frame_count": bucket_frame_count,
            "local_frame_count": local_frame_count,
            "local_evidence_frame_count": local_evidence_frame_count,
            "manifest_count": manifest_count,
            "bucket_manifest_count": bucket_manifest_count,
            "local_manifest_count": local_manifest_count,
            "bucket_video_count": sum(1 for item in clip_summaries if item.get("has_bucket_video")),
            "story_bucket_count": sum(1 for item in clip_summaries if item.get("unit_kind") == "story_bucket"),
            "event_node_count": sum(item.get("event_node_count", 0) for item in clip_summaries),
            "subtitle_chars": sum(item["subtitle_chars"] for item in clip_summaries),
            "audio_chars": sum(item["audio_chars"] for item in clip_summaries),
            "image_payload_count": image_payload_count,
            "remote_image_count": remote_image_count,
            "base64_image_count": base64_image_count,
            "base64_image_chars": base64_image_chars,
            "video_payload_count": video_payload_count,
            "remote_video_count": remote_video_count,
            "local_video_count": local_video_count,
            "local_video_chars": local_video_chars,
            "text_part_count": text_part_count,
            "content_chars": content_chars,
            "clips": clip_summaries,
        }

    def annotate_video_copywriting_batch_runtime_summary(self, evidence_summary, batch):
        evidence_summary = dict(evidence_summary or {})
        batch = list(batch or [])
        try:
            running_workers = max(int((item or {}).get("_ai_running_workers", 0) or 0) for item in batch) if batch else 0
        except (TypeError, ValueError):
            running_workers = 0
        try:
            submitted_workers = max(int((item or {}).get("_ai_submitted_workers", 0) or 0) for item in batch) if batch else 0
        except (TypeError, ValueError):
            submitted_workers = 0
        try:
            batch_frame_limit = max(int((item or {}).get("_ai_batch_frame_limit", 0) or 0) for item in batch) if batch else 0
        except (TypeError, ValueError):
            batch_frame_limit = 0
        if running_workers > 0:
            evidence_summary["running_workers"] = running_workers
        if submitted_workers > 0:
            evidence_summary["submitted_workers"] = submitted_workers
        if batch_frame_limit > 0:
            evidence_summary["batch_frame_limit"] = batch_frame_limit
        return evidence_summary
