# -*- coding: utf-8 -*-
"""Helper methods for saving video copywriting project evidence."""

from __future__ import annotations

from pathlib import Path

from shuying_app.features.video_copywriting import project_timeline_save_config as config
from shuying_app.features.video_copywriting.project_timeline_save_config import redact_ai_secret


class VideoCopywritingProjectTimelineSaveHelpersMixin:
    def refresh_video_copywriting_project_sidecars(self, video_path, story_bucket_payloads, clip_results, final_story_entries, writing_event_entries):
        for item in story_bucket_payloads:
            if not isinstance(item, dict):
                continue
            try:
                index = int(item.get("index", 0) or 0)
            except (TypeError, ValueError):
                index = 0
            raw_text = self.clean_video_copywriting_recognition_result_text(clip_results.get(index, ""))
            if raw_text:
                item["video_bucket_raw_text"] = raw_text
                item["video_bucket_recognition_text"] = raw_text
            if final_story_entries:
                item["video_bucket_corrected_entries"] = self.filter_video_copywriting_bucket_entries_for_item(
                    final_story_entries,
                    item,
                )
            if writing_event_entries:
                item["video_bucket_writing_entries"] = self.filter_video_copywriting_bucket_entries_for_item(
                    writing_event_entries,
                    item,
                )
        refreshed_video_bucket_list_path = self.write_video_copywriting_video_bucket_sidecars(video_path, story_bucket_payloads)
        if refreshed_video_bucket_list_path:
            try:
                self.append_backend_log(f"标准三层 videoBucket txt 已从源头写回：{refreshed_video_bucket_list_path}")
            except Exception:
                pass

    def resolve_video_copywriting_project_bucket_list_path(self, video_path, story_bucket_payloads, task_id):
        video_bucket_list_path = ""
        for item in story_bucket_payloads:
            if isinstance(item, dict) and str(item.get("video_bucket_list_path") or "").strip():
                video_bucket_list_path = str(item.get("video_bucket_list_path") or "").strip()
                break
        if not video_bucket_list_path:
            try:
                video_root = self.get_video_copywriting_story_bucket_video_root(video_path)
                candidate = video_root.parent / "videoBucketList.json" if video_root else None
                if candidate and candidate.exists():
                    video_bucket_list_path = str(candidate)
            except Exception:
                video_bucket_list_path = ""

        if video_bucket_list_path and hasattr(self, "sync_video_copywriting_video_bucket_sidecars_to_bucket"):
            try:
                synced_video_bucket_list_path = self.sync_video_copywriting_video_bucket_sidecars_to_bucket(
                    video_path,
                    story_bucket_payloads,
                    task_id,
                )
                if synced_video_bucket_list_path:
                    video_bucket_list_path = str(synced_video_bucket_list_path)
            except Exception as sync_error:
                try:
                    self.append_backend_log(
                        f"标准三层 videoBucket txt/list 同步桶失败，本地证据继续可用：{redact_ai_secret(str(sync_error))[:160]}",
                        level="WARN",
                    )
                except Exception:
                    pass
        return video_bucket_list_path

    def build_video_copywriting_source_clip_manifests(self, source_clip_payloads):
        source_clip_manifests = []
        for source_index, source_item in enumerate(source_clip_payloads, 1):
            if not isinstance(source_item, dict):
                continue
            source_clip = source_item.get("clip") or {}
            try:
                source_start = float(source_clip.get("start_time", 0.0) or 0.0)
                source_end = float(source_clip.get("end_time", source_start) or source_start)
            except (TypeError, ValueError):
                source_start, source_end = 0.0, 0.0
            source_clip_manifests.append(
                {
                    "clip_id": int(source_item.get("index", source_index) or source_index),
                    "time_range": {
                        "start": round(source_start, 3),
                        "end": round(max(source_end, source_start), 3),
                        "start_text": self.format_video_copywriting_time(source_start),
                        "end_text": self.format_video_copywriting_time(max(source_end, source_start)),
                    },
                    "scene_count": len(source_clip.get("scenes") or []),
                }
            )
        return source_clip_manifests

    def write_video_copywriting_story_bucket_manifests(
        self,
        evidence_dir,
        clip_manifests,
        source_clip_manifests,
        video_bucket_list_path,
    ):
        story_buckets_manifest_path = evidence_dir / "story_buckets_manifest.json"
        self.write_video_copywriting_project_json(
            story_buckets_manifest_path,
            {
                "version": config.VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION,
                "evidence_mode": config.VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE,
                "story_bucket_total": len(clip_manifests),
                "source_clip_total": len(source_clip_manifests),
                "video_bucket_list": video_bucket_list_path,
                "buckets": clip_manifests,
            },
        )

        source_clips_manifest_path = evidence_dir / "source_clips_manifest.json"
        self.write_video_copywriting_project_json(
            source_clips_manifest_path,
            {
                "version": config.VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION,
                "source_clip_total": len(source_clip_manifests),
                "source_clips": source_clip_manifests,
            },
        )
        return story_buckets_manifest_path, source_clips_manifest_path
