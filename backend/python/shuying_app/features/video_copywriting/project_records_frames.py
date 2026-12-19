# -*- coding: utf-8 -*-
"""Video copywriting project scene and frame record helpers."""

from __future__ import annotations

BASE_DIR = None
FINAL_STORY_TRACK_VERSION = None
LOCAL_SENSING_VERSION = None
VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = None
VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = None
VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = None
VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = None
WRITING_EVENT_TRACK_VERSION = None

_deps = {}


def configure_project_records_frames_dependencies(**deps):
    global BASE_DIR, FINAL_STORY_TRACK_VERSION, LOCAL_SENSING_VERSION, VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS, VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION, VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION, VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE, WRITING_EVENT_TRACK_VERSION
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    FINAL_STORY_TRACK_VERSION = deps.get("FINAL_STORY_TRACK_VERSION", FINAL_STORY_TRACK_VERSION)
    LOCAL_SENSING_VERSION = deps.get("LOCAL_SENSING_VERSION", LOCAL_SENSING_VERSION)
    VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = deps.get("VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS", VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS)
    VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = deps.get("VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION", VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION)
    VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = deps.get("VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION", VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION)
    VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = deps.get("VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE", VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE)
    WRITING_EVENT_TRACK_VERSION = deps.get("WRITING_EVENT_TRACK_VERSION", WRITING_EVENT_TRACK_VERSION)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting project evidence dependency not configured: {name}")
    return value


def SemanticVisionEngine(*args, **kwargs):
    return _dep("SemanticVisionEngine")(*args, **kwargs)


def build_final_story_track(*args, **kwargs):
    return _dep("build_final_story_track")(*args, **kwargs)


def build_writing_event_track(*args, **kwargs):
    return _dep("build_writing_event_track")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)

class VideoCopywritingProjectRecordsFramesMixin:
    def build_video_copywriting_project_scene_ranges(self, scenes):
        ranges = []
        for index, scene in enumerate(scenes or [], 1):
            try:
                start = float((scene or {}).get("start_time", 0.0) or 0.0)
                end = float((scene or {}).get("end_time", start) or start)
            except (AttributeError, TypeError, ValueError):
                continue
            ranges.append(
                {
                    "index": index,
                    "start": round(start, 3),
                    "end": round(max(end, start), 3),
                    "start_text": self.format_video_copywriting_time(start),
                    "end_text": self.format_video_copywriting_time(max(end, start)),
                }
            )
        return ranges

    def build_video_copywriting_project_frame_records(self, evidence_dir, clip_index, frame_infos):
        records = []
        for frame_index, info in enumerate(sorted(list(frame_infos or []), key=lambda item: float((item or {}).get("time", 0.0) or 0.0)), 1):
            try:
                frame_time = float((info or {}).get("time", 0.0) or 0.0)
            except (TypeError, ValueError):
                frame_time = 0.0
            project_path = self.copy_video_copywriting_project_frame_asset(evidence_dir, clip_index, frame_index, info)
            records.append(
                {
                    "index": frame_index,
                    "time": round(max(frame_time, 0.0), 3),
                    "time_text": self.format_video_copywriting_time(frame_time),
                    "reason": str((info or {}).get("reason") or ""),
                    "priority": int((info or {}).get("priority", 1) or 1),
                    "source_path": str((info or {}).get("path") or ""),
                    "project_path": project_path,
                    "bucket_key": str((info or {}).get("bucket_key") or ""),
                    "bucket_url_available": bool(str((info or {}).get("bucket_url") or "").strip()),
                    "visual_embed_version": str((info or {}).get("visual_embed_version") or ""),
                    "visual_signature": str((info or {}).get("visual_signature") or ""),
                    "visual_delta": float((info or {}).get("visual_delta", 0.0) or 0.0),
                    "visual_duplicate": bool((info or {}).get("visual_duplicate")),
                    "visual_cluster": int((info or {}).get("visual_cluster", 0) or 0),
                    "visual_cluster_distance": float((info or {}).get("visual_cluster_distance", 0.0) or 0.0),
                    "visual_brightness": float((info or {}).get("visual_brightness", 0.0) or 0.0),
                    "visual_edge_density": float((info or {}).get("visual_edge_density", 0.0) or 0.0),
                    "visual_reason": str((info or {}).get("visual_reason") or ""),
                    "semantic_embed_version": str((info or {}).get("semantic_embed_version") or ""),
                    "semantic_backend": str((info or {}).get("semantic_backend") or ""),
                    "semantic_mode": str((info or {}).get("semantic_mode") or ""),
                    "semantic_signature": str((info or {}).get("semantic_signature") or ""),
                    "semantic_delta": float((info or {}).get("semantic_delta", (info or {}).get("visual_delta", 0.0)) or 0.0),
                    "semantic_duplicate": bool((info or {}).get("semantic_duplicate") or (info or {}).get("visual_duplicate")),
                    "semantic_cluster": int((info or {}).get("semantic_cluster") or (info or {}).get("visual_cluster") or 0),
                    "semantic_cluster_distance": float((info or {}).get("semantic_cluster_distance", (info or {}).get("visual_cluster_distance", 0.0)) or 0.0),
                    "semantic_face_count": int((info or {}).get("semantic_face_count", 0) or 0),
                    "semantic_face_area_ratio": float((info or {}).get("semantic_face_area_ratio", 0.0) or 0.0),
                    "semantic_colorfulness": float((info or {}).get("semantic_colorfulness", 0.0) or 0.0),
                    "semantic_reason": str((info or {}).get("semantic_reason") or ""),
                }
            )
        return records

    def select_video_copywriting_project_entry_frames(self, frame_records, start_seconds, end_seconds, limit=4):
        frames = list(frame_records or [])
        if not frames:
            return []
        try:
            start_seconds = float(start_seconds)
            end_seconds = float(end_seconds)
        except (TypeError, ValueError):
            start_seconds = 0.0
            end_seconds = 0.0
        inside = [
            item for item in frames
            if start_seconds - 0.25 <= float(item.get("time", 0.0) or 0.0) <= end_seconds + 0.25
        ]
        if not inside:
            mid = (start_seconds + end_seconds) / 2 if end_seconds >= start_seconds else start_seconds
            inside = sorted(frames, key=lambda item: abs(float(item.get("time", 0.0) or 0.0) - mid))[:limit]
        selected = sorted(inside, key=lambda item: float(item.get("time", 0.0) or 0.0))[:limit]
        paths = []
        for item in selected:
            path = str(item.get("project_path") or item.get("source_path") or "").strip()
            if path:
                paths.append(path)
        return paths

    def build_video_copywriting_project_text_from_event_node(self, node, recognized_entries=None):
        node = node or {}
        dialogue_lines = []
        for line in list(node.get("dialogue_asr") or [])[:3]:
            cleaned_line = self.clean_video_copywriting_project_index_text(line, allow_dialogue=True)
            if cleaned_line and not self.is_video_copywriting_ocr_noise_text(cleaned_line):
                dialogue_lines.append(cleaned_line)
        dialogue = " / ".join(dialogue_lines)
        visual = ""
        frame_reasons = []
        for frame in list(node.get("frame_refs") or [])[:3]:
            if not isinstance(frame, dict):
                continue
            reason = str(frame.get("reason") or "").strip()
            reason = self.clean_video_copywriting_project_index_text(reason)
            if reason and reason not in frame_reasons:
                frame_reasons.append(reason)
        if frame_reasons:
            visual = "；".join(frame_reasons[:2])
        matched_visual = ""
        matched_narrative = ""
        start = float(node.get("start", 0.0) or 0.0)
        end = float(node.get("end", start) or start)
        best_overlap = 0.0
        for entry in recognized_entries or []:
            try:
                entry_start = float(entry.get("start", 0.0) or 0.0)
                entry_end = float(entry.get("end", entry_start) or entry_start)
            except (AttributeError, TypeError, ValueError):
                continue
            overlap = min(end, entry_end) - max(start, entry_start)
            if overlap > best_overlap:
                best_overlap = overlap
                matched_visual = str(entry.get("visual") or "").strip()
                matched_narrative = str(entry.get("narrative") or "").strip()
        matched_visual = self.clean_video_copywriting_project_index_text(matched_visual)
        matched_narrative = self.clean_video_copywriting_project_index_text(matched_narrative)
        if not matched_visual and recognized_entries:
            matched_visual = self.clean_video_copywriting_project_index_text((recognized_entries[0] or {}).get("visual", ""))
        visual = matched_visual or visual
        summary = str(node.get("summary") or "").strip()
        # Narrative is the AI-recognized plot fact and carries evidence-backed
        # character names; visual remains the untouched editing anchor.
        text = matched_narrative or visual
        if not text and dialogue:
            text = "人物围绕原声对白继续交锋，关系和矛盾继续推进"
        if not text:
            text = summary
        org = "镜头"
        text = self.clean_video_copywriting_project_index_text(text, allow_dialogue=bool(dialogue))
        if not text:
            text = "镜头继续推进人物行动与情绪变化"
        return text, org, visual, matched_narrative

    def merge_video_copywriting_project_timeline_entries(self, entries):
        merged = []
        for entry in sorted(
            list(entries or []),
            key=lambda item: (float((item or {}).get("start", 0.0) or 0.0), float((item or {}).get("end", 0.0) or 0.0)),
        ):
            if not isinstance(entry, dict):
                continue
            current = dict(entry)
            text_key = self.normalize_video_copywriting_organizer_similarity_text(current.get("text", ""))
            if merged:
                previous = merged[-1]
                previous_key = self.normalize_video_copywriting_organizer_similarity_text(previous.get("text", ""))
                gap = float(current.get("start", 0.0) or 0.0) - float(previous.get("end", 0.0) or 0.0)
                merged_duration = float(current.get("end", 0.0) or 0.0) - float(previous.get("start", 0.0) or 0.0)
                same_text = bool(text_key and previous_key and text_key == previous_key)
                same_org = str(current.get("org") or "") == str(previous.get("org") or "")
                merge_limit = 6.2 if str(current.get("org") or "") == "原片" else 7.2
                if same_text and same_org and gap <= 0.35 and merged_duration <= merge_limit:
                    previous["end"] = round(max(float(previous.get("end", 0.0) or 0.0), float(current.get("end", 0.0) or 0.0)), 3)
                    previous["end_text"] = self.format_video_copywriting_time(previous["end"])
                    previous_pics = list(previous.get("video_pic") or [])
                    for pic in list(current.get("video_pic") or []):
                        if pic and pic not in previous_pics:
                            previous_pics.append(pic)
                    previous["video_pic"] = previous_pics[:6]
                    continue
            merged.append(current)
        return merged
