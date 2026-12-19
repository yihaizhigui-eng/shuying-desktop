# -*- coding: utf-8 -*-
"""Object key builders for video bucket evidence preparation."""

from __future__ import annotations

from pathlib import Path


class VideoCopywritingEvidenceVideoBucketKeysMixin:
    def build_video_copywriting_video_bucket_sidecar_object_key(self, video_path, item, prefix, suffix=".txt"):
        item = item or {}
        video_key = str(item.get("bucket_video_key") or "").strip().replace("\\", "/")
        suffix = str(suffix or ".txt")
        if not suffix.startswith("."):
            suffix = "." + suffix
        if not video_key and hasattr(self, "build_video_copywriting_story_bucket_video_paths"):
            try:
                _local_path, video_key, _start, _end = self.build_video_copywriting_story_bucket_video_paths(
                    video_path,
                    item,
                    prefix,
                )
            except Exception:
                video_key = ""
        if video_key:
            folder, _, filename = video_key.rpartition("/")
            stem = filename.rsplit(".", 1)[0] if "." in filename else filename
            text_name = f"{stem or '0'}{suffix}"
            return f"{folder}/{text_name}".strip("/") if folder else text_name

        video_root = self.get_video_copywriting_story_bucket_video_root(video_path)
        if hasattr(self, "build_video_copywriting_bucket_object_safe_stem"):
            safe_stem = self.build_video_copywriting_bucket_object_safe_stem(video_path)
        else:
            safe_stem = video_root.name if video_root else self.sanitize_video_copywriting_bucket_path_segment(
                Path(str(video_path or "")).stem or "video",
            )
        try:
            file_index = max(int(item.get("index", 0) or 0) - 1, 0)
        except (TypeError, ValueError):
            file_index = 0
        return f"{str(prefix or '').strip('/')}/{safe_stem}/{file_index}{suffix}".strip("/")

    def build_video_copywriting_video_bucket_list_object_key(self, video_path, clip_payloads, prefix):
        for item in clip_payloads or []:
            if not isinstance(item, dict):
                continue
            text_key = str(item.get("bucket_text_key") or "").strip().replace("\\", "/")
            video_key = str(item.get("bucket_video_key") or "").strip().replace("\\", "/")
            key = text_key or video_key
            if key and "/" in key:
                return key.rsplit("/", 1)[0].rstrip("/") + "/videoBucketList.json"
        video_root = self.get_video_copywriting_story_bucket_video_root(video_path)
        if hasattr(self, "build_video_copywriting_bucket_object_safe_stem"):
            safe_stem = self.build_video_copywriting_bucket_object_safe_stem(video_path)
        else:
            safe_stem = video_root.name if video_root else self.sanitize_video_copywriting_bucket_path_segment(
                Path(str(video_path or "")).stem or "video",
            )
        return f"{str(prefix or '').strip('/')}/{safe_stem}/videoBucketList.json".strip("/")
