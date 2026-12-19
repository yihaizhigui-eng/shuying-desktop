# -*- coding: utf-8 -*-
"""JiYing-style videoBucket project evidence save workflow."""

from __future__ import annotations

import time
from pathlib import Path

from shuying_app.features.video_copywriting import project_timeline_save_config as _config
from shuying_app.features.video_copywriting.project_timeline_save_config import (
    configure_video_copywriting_project_timeline_save_dependencies,
    redact_ai_secret,
)
from shuying_app.features.video_copywriting.project_timeline_save_manifest import (
    build_project_manifest_payload,
    build_quality_self_test,
    get_story_bucket_video_counts,
)
from shuying_app.features.video_copywriting.project_timeline_save_helpers import (
    VideoCopywritingProjectTimelineSaveHelpersMixin,
)
from shuying_app.features.video_copywriting.project_timeline_save_tracks import (
    VideoCopywritingProjectTimelineSaveTracksMixin,
)


def _dep(name):
    return _config.dep(name)


def __getattr__(name):
    if name in {
        "BASE_DIR",
        "LOCAL_SENSING_VERSION",
        "VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION",
        "VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION",
        "VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE",
        "FINAL_STORY_TRACK_VERSION",
        "WRITING_EVENT_TRACK_VERSION",
    }:
        return getattr(_config, name)
    raise AttributeError(name)


class VideoCopywritingProjectTimelineSaveMixin(
    VideoCopywritingProjectTimelineSaveTracksMixin,
    VideoCopywritingProjectTimelineSaveHelpersMixin,
):
    def save_video_copywriting_project_evidence(
        self,
        video_path,
        task_id,
        duration,
        scenes,
        clips,
        subtitles,
        clip_payloads,
        clip_results,
        timeline,
        raw_timeline,
        scene_source,
        frame_total,
        acceleration_label,
        audio_segments,
        audio_info,
        selected_model,
        source_clip_payloads=None,
        story_bucket_payloads=None,
    ):
        evidence_dir = self.get_video_copywriting_project_evidence_dir(video_path, task_id)
        evidence_dir.mkdir(parents=True, exist_ok=True)
        clips_dir = evidence_dir / "clips"
        clips_dir.mkdir(parents=True, exist_ok=True)

        source_clip_payloads = list(source_clip_payloads or [])
        story_bucket_payloads = list(story_bucket_payloads or clip_payloads or [])
        clip_results = clip_results or {}

        clip_manifests = []
        project_raw_entries = []
        project_event_nodes = []
        for item_index, item in enumerate(story_bucket_payloads, 1):
            if not isinstance(item, dict):
                continue
            try:
                index = int(item.get("index", 0) or 0)
            except (TypeError, ValueError):
                index = 0
            if index <= 0:
                continue
            clip = item.get("clip") or {}
            try:
                start = float(clip.get("start_time", 0.0) or 0.0)
                end = float(clip.get("end_time", start) or start)
            except (TypeError, ValueError):
                start, end = 0.0, 0.0
            local_video = str(item.get("bucket_video_local_path") or item.get("local_video_path") or "").strip()
            local_txt = str(item.get("local_video_text_path") or "").strip()
            if not local_txt and local_video:
                local_txt = str(Path(local_video).with_suffix(".txt"))
            recognized_text = self.clean_video_copywriting_recognition_result_text(clip_results.get(index, ""))
            quality = (
                self.validate_video_copywriting_clip_result_text(recognized_text, item=item, clip_index=index)
                if recognized_text
                else {"ok": False, "reason": "missing"}
            )
            recognition_status = "ok" if quality.get("ok") else ("low_quality" if recognized_text else "missing")
            clip_manifest = self.build_video_copywriting_project_clip_manifest(
                evidence_dir,
                video_path,
                item,
                recognized_text,
            )
            clip_manifest["video_bucket"] = {
                "local_video": local_video,
                "local_txt": local_txt,
                "online": str(item.get("bucket_video_url") or "").strip(),
                "text_online": str(item.get("bucket_text_url") or item.get("video_bucket_txt_url") or "").strip(),
            }
            recognition = clip_manifest.get("recognition") if isinstance(clip_manifest.get("recognition"), dict) else {}
            recognition.update(
                {
                    "status": recognition_status,
                    "line_count": len([line for line in recognized_text.splitlines() if line.strip()]),
                    "quality": quality,
                }
            )
            clip_manifest["recognition"] = recognition
            for node in list(item.get("event_nodes") or []):
                if isinstance(node, dict):
                    project_event_nodes.append(dict(node))
            try:
                clip_entries = self.build_video_copywriting_project_timeline_entries(clip_manifest, recognized_text)
            except Exception as entry_error:
                clip_entries = []
                try:
                    self.append_backend_log(
                        f"剧情桶 {index} 项目级源事件构建失败：{redact_ai_secret(str(entry_error))[:120]}",
                        level="WARN",
                    )
                except Exception:
                    pass
            for entry in clip_entries or []:
                if not isinstance(entry, dict):
                    continue
                copied_entry = dict(entry)
                copied_entry.setdefault("clip_id", index)
                project_raw_entries.append(copied_entry)
            manifest_path = clips_dir / f"clip_{index:04d}.json"
            self.write_video_copywriting_project_json(manifest_path, clip_manifest)
            clip_manifests.append({**clip_manifest, "manifest": str(manifest_path)})
            if item_index % 24 == 0:
                time.sleep(0.001)

        raw_timeline_text = self.clean_video_copywriting_ai_text(raw_timeline or timeline)
        raw_timeline_path = evidence_dir / "raw_video_bucket_timeline.txt"
        raw_timeline_path.write_text(raw_timeline_text, encoding="utf-8")

        organized_timeline_text = ""
        final_story_track = {}
        writing_event_track = {}
        final_story_entries = []
        writing_event_entries = []
        try:
            organized_timeline_text = self.organize_video_copywriting_timeline(
                raw_timeline_text,
                audio_segments=audio_segments,
                subtitles=subtitles,
                task_id=task_id,
            )
        except Exception as organizer_error:
            organized_timeline_text = raw_timeline_text
            try:
                self.append_backend_log(
                    f"项目级二次整理失败，继续使用原始识别时间轴生成源头轨道：{redact_ai_secret(str(organizer_error))[:120]}",
                    level="WARN",
                )
            except Exception:
                pass
        tracks = self.build_and_write_video_copywriting_project_tracks(
            evidence_dir,
            video_path,
            duration,
            project_raw_entries,
            project_event_nodes,
            organized_timeline_text,
        )
        time.sleep(0.001)
        final_story_track = tracks["final_story_track"]
        writing_event_track = tracks["writing_event_track"]
        final_story_entries = tracks["final_story_entries"]
        writing_event_entries = tracks["writing_event_entries"]
        final_story_track_path = tracks["final_story_track_path"]
        final_story_timeline_path = tracks["final_story_timeline_path"]
        writing_event_track_path = tracks["writing_event_track_path"]
        writing_event_timeline_path = tracks["writing_event_timeline_path"]

        self.refresh_video_copywriting_project_sidecars(
            video_path,
            story_bucket_payloads,
            clip_results,
            final_story_entries,
            writing_event_entries,
        )
        video_bucket_list_path = self.resolve_video_copywriting_project_bucket_list_path(
            video_path,
            story_bucket_payloads,
            task_id,
        )
        source_clip_manifests = self.build_video_copywriting_source_clip_manifests(source_clip_payloads)
        story_buckets_manifest_path, source_clips_manifest_path = self.write_video_copywriting_story_bucket_manifests(
            evidence_dir,
            clip_manifests,
            source_clip_manifests,
            video_bucket_list_path,
        )

        bucket_remote_video_count, local_bucket_video_count, avg_story_bucket_seconds = get_story_bucket_video_counts(
            story_bucket_payloads
        )
        quality_self_test = build_quality_self_test(
            evidence_dir,
            scenes,
            source_clip_manifests,
            clip_manifests,
            video_bucket_list_path,
            final_story_track_path,
            final_story_track,
            writing_event_track_path,
            writing_event_track,
            writing_event_entries,
            getattr(self, "video_copywriting_dependency_install_result", {}),
        )
        self.video_copywriting_quality_self_test_result = quality_self_test
        self.video_copywriting_last_writing_shot_timeline_text = ""

        project_manifest_path = evidence_dir / "project_manifest.json"
        project_manifest = build_project_manifest_payload(
            self,
            evidence_dir=evidence_dir,
            video_path=video_path,
            duration=duration,
            scenes=scenes,
            subtitles=subtitles,
            audio_segments=audio_segments,
            audio_info=audio_info,
            frame_total=frame_total,
            scene_source=scene_source,
            acceleration_label=acceleration_label,
            selected_model=selected_model,
            source_clip_manifests=source_clip_manifests,
            clips=clips,
            clip_manifests=clip_manifests,
            avg_story_bucket_seconds=avg_story_bucket_seconds,
            bucket_remote_video_count=bucket_remote_video_count,
            local_bucket_video_count=local_bucket_video_count,
            story_buckets_manifest_path=story_buckets_manifest_path,
            source_clips_manifest_path=source_clips_manifest_path,
            clips_dir=clips_dir,
            raw_timeline_path=raw_timeline_path,
            final_story_track_path=final_story_track_path,
            final_story_track=final_story_track,
            final_story_timeline_path=final_story_timeline_path,
            writing_event_track_path=writing_event_track_path,
            writing_event_track=writing_event_track,
            writing_event_timeline_path=writing_event_timeline_path,
            video_bucket_list_path=video_bucket_list_path,
            quality_self_test=quality_self_test,
        )
        self.write_video_copywriting_project_json(project_manifest_path, project_manifest)
        self.video_copywriting_project_evidence_path = str(project_manifest_path)
        recognition_issues = list(project_manifest.get("recognition_issues") or [])
        if recognition_issues:
            self.append_video_copywriting_backend_progress(
                "项目级证据包",
                0.965,
                "证据完整性校验未通过，已停止交付：" + "；".join(str(item) for item in recognition_issues[:6]),
                task_id=task_id,
                force=True,
                level="ERROR",
                task_key="project-evidence-integrity",
            )
            raise RuntimeError(
                "项目级识别证据完整性校验失败，已停止交付："
                + "；".join(str(item) for item in recognition_issues[:8])
            )
        self.append_video_copywriting_backend_progress(
            "项目级证据包",
            0.965,
            f"已生成述影式源头证据包：剧情桶 {len(clip_manifests)} | 写作轨 {len(writing_event_entries)} 行 | videoBucketList {Path(video_bucket_list_path).name if video_bucket_list_path else '缺失'}",
            task_id=task_id,
            force=True,
            task_key="project-evidence",
        )
        return str(project_manifest_path)
