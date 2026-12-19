# -*- coding: utf-8 -*-
"""Video copywriting bucket cleanup and local transport manifest helpers."""

from __future__ import annotations

import os
import re
from pathlib import Path

from shuying_app.config import paths as modular_paths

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


def _compact_video_copywriting_local_cache_stem(stem, digest, *, max_stem_chars=48):
    safe_stem = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff._-]+", "_", str(stem or "video")).strip("._-") or "video"
    digest_text = str(digest or "unknown").strip()[:12] or "unknown"
    max_stem_chars = max(8, int(max_stem_chars or 48))
    if len(safe_stem) > max_stem_chars:
        safe_stem = safe_stem[:max_stem_chars].rstrip("._-") or "video"
    return f"{safe_stem}_{digest_text}"



def configure_video_copywriting_bucket_local_manifest_dependencies(**deps):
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


class VideoCopywritingBucketLocalManifestMixin:

    def get_video_copywriting_unit_kind(self, item):
        item = item or {}
        clip = item.get("clip") or {}
        return "story_bucket" if str(item.get("kind") or "") == "story_bucket" or str(clip.get("kind") or "") == "story_bucket" else "clip"

    def get_video_copywriting_item_unit_label(self, item):
        return "剧情桶" if self.get_video_copywriting_unit_kind(item) == "story_bucket" else "片段"

    def get_video_copywriting_local_evidence_root(self, video_path):
        digest = self.build_video_copywriting_video_cache_digest(video_path)
        stem = Path(str(video_path or "")).stem or "video"
        root_name = _compact_video_copywriting_local_cache_stem(stem, digest)
        candidates = []
        configured_root = os.environ.get("SHUYING_CACHE_DIR", "").strip()
        if configured_root:
            candidates.append(Path(configured_root) / "video_copywriting_local_evidence" / root_name)
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip() or os.environ.get("APPDATA", "").strip()
        if local_app_data:
            candidates.append(Path(local_app_data) / "ShuYingAI" / "cache" / "video_copywriting_local_evidence" / root_name)
        candidates.append(modular_paths.runtime_state_dir() / "cache" / "video_copywriting_local_evidence" / root_name)
        candidates.append(BASE_DIR / "cache" / "video_copywriting_local_evidence" / root_name)
        for candidate in candidates:
            try:
                candidate.mkdir(parents=True, exist_ok=True)
                return candidate
            except OSError:
                continue
        return None

    def build_video_copywriting_transport_manifest(self, video_path, item, clip_payloads):
        item = item or {}
        clip = item.get("clip") or {}
        clip_index = int(item.get("index", 0) or 0)
        unit_kind = self.get_video_copywriting_unit_kind(item)
        return {
            "version": VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION,
            "evidence_mode": VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE,
            "evidence_priority": "vision > asr > ocr/cor",
            "local_sensing_version": LOCAL_SENSING_VERSION,
            "unit_kind": unit_kind,
            "clip_id": clip_index,
            "clip_total": int(item.get("total", len(clip_payloads or [])) or len(clip_payloads or [])),
            "source_clip_indexes": list(item.get("source_clip_indexes") or clip.get("source_clip_indexes") or []),
            "source_clip_count": int(item.get("source_clip_count", 0) or len(clip.get("source_clip_indexes") or []) or 0),
            "source_frame_count": int(item.get("source_frame_count", 0) or 0),
            "source_clip_summary": list(item.get("source_clip_summary") or []),
            "event_node_count": int(item.get("event_node_count", 0) or len(item.get("event_nodes") or [])),
            "event_nodes": list(item.get("event_nodes") or []),
            "structure_card": item.get("structure_card") if isinstance(item.get("structure_card"), dict) else {},
            "video": Path(str(video_path or "")).name,
            "time_range": {
                "start": float(clip.get("start_time", 0.0) or 0.0),
                "end": float(clip.get("end_time", 0.0) or 0.0),
            },
            "ocr_dialogue_check_text": str(item.get("subtitle_text") or ""),
            "audio_asr_text": str(item.get("audio_text") or ""),
            "frames": [
                {
                    "time": float((info or {}).get("time", 0.0) or 0.0),
                    "reason": str((info or {}).get("reason") or ""),
                    "priority": int((info or {}).get("priority", 1) or 1),
                    "url": str((info or {}).get("bucket_url") or ""),
                    "key": str((info or {}).get("bucket_key") or ""),
                    "local_key": str((info or {}).get("local_evidence_key") or ""),
                    "local_path": str((info or {}).get("local_evidence_path") or (info or {}).get("path") or ""),
                    "semantic_cluster": int((info or {}).get("semantic_cluster") or (info or {}).get("visual_cluster") or 0),
                    "semantic_delta": float((info or {}).get("semantic_delta", (info or {}).get("visual_delta", 0.0)) or 0.0),
                    "semantic_duplicate": bool((info or {}).get("semantic_duplicate") or (info or {}).get("visual_duplicate")),
                    "semantic_backend": str((info or {}).get("semantic_backend") or ""),
                }
                for info in item.get("frame_infos") or []
            ],
        }
