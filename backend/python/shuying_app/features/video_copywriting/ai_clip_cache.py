# -*- coding: utf-8 -*-
"""Video copywriting single clip AI cache helpers."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import uuid
from datetime import datetime
from pathlib import Path

from shuying_app.config import paths as modular_paths

BASE_DIR = Path(".")
LOCAL_SENSING_VERSION = ""
VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION = ""
VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION = ""
VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = ""


def is_video_copywriting_ai_clip_cache_disabled():
    for name in (
        "SHUYING_DISABLE_AI_CLIP_CACHE",
        "SHUYING_DISABLE_ALL_RECOGNITION_RESULT_CACHE",
        "SHUYING_DISABLE_ALL_VIDEO_COPYWRITING_CACHES",
    ):
        if os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}:
            return True
    return False



def configure_video_copywriting_ai_clip_cache_dependencies(**deps):
    global BASE_DIR, LOCAL_SENSING_VERSION, VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION, VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION, VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    LOCAL_SENSING_VERSION = deps.get("LOCAL_SENSING_VERSION", LOCAL_SENSING_VERSION)
    VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION", VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION)
    VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION", VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION)
    VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = deps.get("VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE", VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE)


class VideoCopywritingAIClipCacheMixin:
    def get_video_copywriting_ai_clip_cache_dir(self, video_path):
        if is_video_copywriting_ai_clip_cache_disabled():
            return None
        for cache_dir in self.iter_video_copywriting_ai_clip_cache_dirs(video_path, create=True):
            return cache_dir
        return None

    def build_video_copywriting_video_cache_digest(self, video_path):
        path = Path(str(video_path or ""))
        try:
            stat = path.stat()
            source = f"{path.resolve()}|{stat.st_size}|{getattr(stat, 'st_mtime_ns', int(stat.st_mtime * 1000000000))}"
        except OSError:
            source = str(path)
        return hashlib.sha1(source.encode("utf-8", errors="ignore")).hexdigest()[:24]

    def build_video_copywriting_cache_file_fingerprint(self, path_value):
        text = str(path_value or "").strip()
        if not text:
            return {}
        path = Path(text)
        try:
            stat = path.stat()
            return {
                "name": path.name,
                "size": int(stat.st_size),
                "mtime_ns": int(getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1000000000))),
            }
        except OSError:
            return {"name": path.name, "missing": True}

    def iter_video_copywriting_ai_clip_cache_dirs(self, video_path, create=False):
        digest = self.build_video_copywriting_video_cache_digest(video_path)
        candidates = [
            modular_paths.runtime_state_dir() / "cache" / "video_copywriting_ai_clips" / digest,
            BASE_DIR / "cache" / "video_copywriting_ai_clips" / digest,
            Path(tempfile.gettempdir()) / "shuying_ai" / "video_copywriting_ai_clips" / digest,
        ]
        configured_root = os.environ.get("SHUYING_CACHE_DIR", "").strip()
        if configured_root:
            candidates.insert(0, Path(configured_root) / "video_copywriting_ai_clips" / digest)
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip() or os.environ.get("APPDATA", "").strip()
        if local_app_data:
            candidates.insert(0, Path(local_app_data) / "ShuYingAI" / "cache" / "video_copywriting_ai_clips" / digest)
        for parent in (BASE_DIR, *list(BASE_DIR.parents)[:5]):
            candidates.append(parent / "cache" / "video_copywriting_ai_clips" / digest)
        seen = set()
        for cache_dir in candidates:
            try:
                resolved = cache_dir.resolve()
            except OSError:
                resolved = cache_dir
            key = str(resolved).lower()
            if key in seen:
                continue
            seen.add(key)
            if not create and not resolved.exists():
                continue
            try:
                if create:
                    resolved.mkdir(parents=True, exist_ok=True)
                yield resolved
            except OSError:
                continue

    def build_video_copywriting_ai_clip_cache_signature(self, video_path, selected_model, item):
        item = item or {}
        clip = item.get("clip") or {}
        index = int(item.get("index", 0) or 0)
        start = float(clip.get("start_time", 0.0) or 0.0)
        end = float(clip.get("end_time", start) or start)
        scenes = []
        for scene in clip.get("scenes", []) or []:
            try:
                scenes.append(
                    [
                        round(float(scene.get("start_time", start) or start), 3),
                        round(float(scene.get("end_time", start) or start), 3),
                    ]
                )
            except (AttributeError, TypeError, ValueError):
                continue
        frames = []
        for info in item.get("frame_infos") or []:
            try:
                frame_time = round(float((info or {}).get("time", 0.0) or 0.0), 3)
            except (AttributeError, TypeError, ValueError):
                frame_time = 0.0
            frames.append(
                [
                    frame_time,
                    int((info or {}).get("priority", 1) or 1),
                    str((info or {}).get("reason") or "")[:80],
                ]
            )
        subtitle_digest = hashlib.sha1(str(item.get("subtitle_text") or "").encode("utf-8", errors="ignore")).hexdigest()
        audio_digest = hashlib.sha1(str(item.get("audio_text") or "").encode("utf-8", errors="ignore")).hexdigest()
        try:
            structure_prompt = self.format_video_copywriting_story_structure_card_for_prompt(
                item.get("structure_card"),
                limit=3200,
            )
        except Exception:
            structure_prompt = json.dumps(
                item.get("structure_card") or {},
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                default=str,
            )
        try:
            event_nodes_prompt = self.format_video_copywriting_event_nodes_for_prompt(
                item.get("event_nodes"),
            )
        except Exception:
            event_nodes_prompt = json.dumps(
                item.get("event_nodes") or [],
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                default=str,
            )
        structure_digest = hashlib.sha1(structure_prompt.encode("utf-8", errors="ignore")).hexdigest()
        event_nodes_digest = hashlib.sha1(event_nodes_prompt.encode("utf-8", errors="ignore")).hexdigest()
        video_digest = self.build_video_copywriting_video_cache_digest(video_path)
        bucket_video_key = str(item.get("bucket_video_key") or "").strip()
        if not bucket_video_key and hasattr(self, "build_video_copywriting_story_bucket_video_paths"):
            try:
                prefix = self.build_video_copywriting_bucket_prefix(video_path)
                _local_path, bucket_video_key, _start, _end = self.build_video_copywriting_story_bucket_video_paths(
                    video_path,
                    item,
                    prefix,
                )
            except Exception:
                bucket_video_key = ""
        event_nodes = []
        for node in item.get("event_nodes") or []:
            if not isinstance(node, dict):
                continue
            event_nodes.append(
                {
                    "id": str(node.get("event_id") or ""),
                    "kind": str(node.get("kind") or ""),
                    "start": round(float(node.get("start", 0.0) or 0.0), 3),
                    "end": round(float(node.get("end", 0.0) or 0.0), 3),
                    "input_start": round(float(node.get("input_media_start", 0.0) or 0.0), 3),
                    "input_end": round(float(node.get("input_media_end", 0.0) or 0.0), 3),
                    "source": list(node.get("source_clip_indexes") or [])[:8],
                    "dialogue": hashlib.sha1(
                        "\n".join(str(line or "") for line in list(node.get("dialogue_asr") or [])[:6]).encode("utf-8", errors="ignore")
                    ).hexdigest()[:12],
                    "frames": [
                        [
                            round(float((frame or {}).get("time", 0.0) or 0.0), 3),
                            int((frame or {}).get("cluster", 0) or 0),
                        ]
                        for frame in list(node.get("frame_refs") or [])[:4]
                        if isinstance(frame, dict)
                    ],
                }
            )
        return {
            "version": VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION,
            "evidence_mode": VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE,
            "video": str(Path(str(video_path or "")).name),
            "video_digest": video_digest,
            "model": str(selected_model or ""),
            "index": index,
            "total": int(item.get("total", 0) or 0),
            "start": round(start, 3),
            "end": round(end, 3),
            "native_video_request_start": round(
                float(item.get("native_video_request_start_seconds", start) or 0.0),
                3,
            ),
            "native_video_request_end": round(
                float(item.get("native_video_request_end_seconds", end) or 0.0),
                3,
            ),
            "scenes": scenes,
            "frames": frames,
            "event_timeline_version": LOCAL_SENSING_VERSION,
            "event_nodes": event_nodes,
            "event_nodes_prompt": event_nodes_digest,
            "structure_card_prompt": structure_digest,
            "audio_status": str((item.get("audio_info") or {}).get("status") or "")
            if isinstance(item.get("audio_info"), dict)
            else "",
            "subtitle": subtitle_digest,
            "audio": audio_digest,
            "bucket_video_key": bucket_video_key,
        }

    def get_video_copywriting_ai_clip_cache_path(self, video_path, selected_model, item):
        cache_dir = self.get_video_copywriting_ai_clip_cache_dir(video_path)
        if cache_dir is None:
            return None, ""
        signature = self.build_video_copywriting_ai_clip_cache_signature(video_path, selected_model, item)
        digest = hashlib.sha1(
            json.dumps(signature, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8", errors="ignore")
        ).hexdigest()[:28]
        index = max(int((item or {}).get("index", 0) or 0), 0)
        return cache_dir / f"clip_{index:04d}_{digest}.json", digest

    def iter_video_copywriting_ai_clip_cache_paths(self, video_path, selected_model, item):
        if is_video_copywriting_ai_clip_cache_disabled():
            return
        signature = self.build_video_copywriting_ai_clip_cache_signature(video_path, selected_model, item)
        digest = hashlib.sha1(
            json.dumps(signature, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8", errors="ignore")
        ).hexdigest()[:28]
        index = max(int((item or {}).get("index", 0) or 0), 0)
        file_name = f"clip_{index:04d}_{digest}.json"
        seen = set()
        primary_dir = self.get_video_copywriting_ai_clip_cache_dir(video_path)
        if primary_dir:
            primary_path = primary_dir / file_name
            seen.add(str(primary_path).lower())
            yield primary_path
        for cache_dir in self.iter_video_copywriting_ai_clip_cache_dirs(video_path, create=False):
            cache_path = cache_dir / file_name
            key = str(cache_path).lower()
            if key in seen:
                continue
            seen.add(key)
            yield cache_path
        for cache_dir in self.iter_video_copywriting_ai_clip_cache_dirs(video_path, create=False):
            try:
                loose_paths = sorted(cache_dir.glob(f"clip_{index:04d}_*.json"), key=lambda path: path.stat().st_mtime, reverse=True)
            except OSError:
                loose_paths = []
            for cache_path in loose_paths:
                key = str(cache_path).lower()
                if key in seen:
                    continue
                seen.add(key)
                yield cache_path

    def load_video_copywriting_ai_clip_cache(self, video_path, selected_model, item):
        if is_video_copywriting_ai_clip_cache_disabled():
            return ""
        primary_path, expected_cache_key = self.get_video_copywriting_ai_clip_cache_path(video_path, selected_model, item)
        for cache_path in self.iter_video_copywriting_ai_clip_cache_paths(video_path, selected_model, item):
            if cache_path is None or not cache_path.exists():
                continue
            try:
                payload = json.loads(cache_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if payload.get("version") != VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION:
                continue
            cached_cache_key = str(payload.get("cache_key") or "").strip()
            if expected_cache_key and cached_cache_key != expected_cache_key:
                continue
            expected_index = int((item or {}).get("index", 0) or 0)
            if expected_index and int(payload.get("index", 0) or 0) != expected_index:
                continue
            expected_model = str(selected_model or "").strip()
            cached_model = str(payload.get("model") or "").strip()
            if expected_model and cached_model and cached_model != expected_model:
                continue
            status = str(payload.get("status") or "ai").strip().lower()
            if status in {"local", "failed", "error", "cancelled", "text_only"}:
                continue
            text = self.clean_video_copywriting_recognition_result_text(payload.get("text", ""))
            if not text:
                continue
            quality = self.validate_video_copywriting_clip_result_text(
                text,
                item=item,
                clip_index=expected_index,
            )
            if not quality.get("ok"):
                reason = str(quality.get("identity_conflict") or quality.get("reason") or "quality_failed")
                self.append_backend_log(
                    f"AI片段缓存 {expected_index} 未通过质量门，忽略旧缓存并重新识别：{reason}",
                    level="INFO",
                )
                continue
            if primary_path and cache_path != primary_path and not primary_path.exists():
                try:
                    primary_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(cache_path, primary_path)
                except OSError:
                    pass
            return text
        return ""

    def save_video_copywriting_ai_clip_cache(self, video_path, selected_model, item, text, status="ai"):
        text = self.clean_video_copywriting_recognition_result_text(text)
        if not text:
            return None
        cache_path, cache_key = self.get_video_copywriting_ai_clip_cache_path(video_path, selected_model, item)
        if cache_path is None:
            return None
        evidence_summary = self.summarize_video_copywriting_clip_evidence(item)
        payload = {
            "version": VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION,
            "cache_key": cache_key,
            "model": str(selected_model or ""),
            "index": int((item or {}).get("index", 0) or 0),
            "status": str(status or "ai"),
            "saved_at": datetime.now().isoformat(timespec="seconds"),
            "evidence": evidence_summary,
            "text": text,
        }
        temp_path = cache_path.with_name(f"{cache_path.name}.{uuid.uuid4().hex}.tmp")
        try:
            temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp_path, cache_path)
            return cache_path
        except OSError:
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except OSError:
                pass
        return None
