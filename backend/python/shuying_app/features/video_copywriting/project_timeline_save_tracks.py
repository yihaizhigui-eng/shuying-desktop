# -*- coding: utf-8 -*-
"""Final story and writing-event track save helpers."""

from __future__ import annotations

import re
from pathlib import Path

from shuying_app.features.video_copywriting.project_timeline_save_config import (
    build_final_story_track,
    build_writing_event_track,
    redact_ai_secret,
)


def _as_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _terminal_event_node_text(node):
    if not isinstance(node, dict):
        return ""
    values = [
        node.get("text"),
        node.get("visual"),
        node.get("narrative"),
        node.get("dialogue"),
        node.get("voice"),
        node.get("summary"),
    ]
    for value in values:
        text = re.sub(r"\s+", " ", str(value or "")).strip()
        if not text:
            continue
        lower = text.lower()
        if re.fullmatch(
            r"\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*->\s*"
            r"\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*\|\s*"
            r"source\s*:\s*[\d,\s]+\s*\|\s*shots\s*:\s*\d+",
            lower,
        ):
            continue
        if re.search(r"(?i)\b(?:ASR|OCR_low)\s*:", text) or re.search(r"[\u4e00-\u9fff]{2,}", text):
            return text
    return ""


def _terminal_event_node_final_story_entries(project_event_nodes, duration):
    nodes = [dict(node) for node in list(project_event_nodes or []) if isinstance(node, dict)]
    if not nodes:
        return []
    duration_seconds = _as_float(duration, 0.0)
    if duration_seconds <= 0:
        duration_seconds = max((_as_float(node.get("end"), 0.0) for node in nodes), default=0.0)
    terminal_window = min(max(duration_seconds * 0.03, 120.0), 240.0) if duration_seconds else 120.0
    terminal_start = max(0.0, duration_seconds - terminal_window)
    entries = []
    for node in nodes:
        start = _as_float(node.get("start"), 0.0)
        end = max(_as_float(node.get("end"), start), start)
        if end < terminal_start:
            continue
        text = _terminal_event_node_text(node)
        if not text:
            continue
        event_id = str(node.get("event_id") or "").strip()
        entries.append(
            {
                "event_id": event_id or f"TERMINAL-NODE-{len(entries) + 1:04d}",
                "source_event_ids": [event_id] if event_id else [],
                "start": start,
                "end": end,
                "text": text,
                "visual": text,
                "narrative": text,
                "voice": "",
                "org": "成片轨",
                "event_kind": str(node.get("kind") or "terminal_event_node"),
                "terminal_event_node_rescue": True,
            }
        )
    return entries


class VideoCopywritingProjectTimelineSaveTracksMixin:
    def build_and_write_video_copywriting_project_tracks(
        self,
        evidence_dir,
        video_path,
        duration,
        project_raw_entries,
        project_event_nodes,
        organized_timeline_text,
    ):
        video_name = Path(str(video_path or "")).name
        terminal_event_entries = _terminal_event_node_final_story_entries(project_event_nodes, duration)
        final_story_source_entries = list(project_raw_entries or []) + terminal_event_entries
        try:
            final_story_track = build_final_story_track(
                final_story_source_entries,
                raw_entries=final_story_source_entries,
                organized_timeline=organized_timeline_text,
                duration_seconds=float(duration or 0.0),
                video_name=video_name,
            ) or {}
            final_story_entries = [
                dict(entry)
                for entry in list(final_story_track.get("entries") or [])
                if isinstance(entry, dict)
            ]
        except Exception as final_track_error:
            final_story_track = {}
            final_story_entries = []
            try:
                self.append_backend_log(
                    f"最终故事轨源头生成失败：{redact_ai_secret(str(final_track_error))[:160]}",
                    level="ERROR",
                )
            except Exception:
                pass
        try:
            writing_event_track = build_writing_event_track(
                final_story_track if final_story_track else {"entries": project_raw_entries},
                project_raw_entries,
                event_timeline_nodes=project_event_nodes,
                duration_seconds=float(duration or 0.0),
                video_name=video_name,
            ) or {}
            writing_event_entries = [
                dict(entry)
                for entry in list(writing_event_track.get("entries") or [])
                if isinstance(entry, dict)
            ]
        except Exception as writing_track_error:
            writing_event_track = {}
            writing_event_entries = []
            try:
                self.append_backend_log(
                    f"写作事件轨源头生成失败：{redact_ai_secret(str(writing_track_error))[:160]}",
                    level="ERROR",
                )
            except Exception:
                pass

        final_story_track_path = evidence_dir / "final_story_track.json"
        final_story_timeline_path = evidence_dir / "final_story_track_timeline.txt"
        writing_event_track_path = evidence_dir / "writing_event_track.json"
        writing_event_timeline_path = evidence_dir / "writing_event_track_timeline.txt"
        final_story_timeline_text = str(final_story_track.get("timeline_text") or "").strip() if final_story_track else ""
        writing_event_timeline_text = str(writing_event_track.get("timeline_text") or "").strip() if writing_event_track else ""
        if final_story_track:
            self.write_video_copywriting_project_json(final_story_track_path, final_story_track)
            final_story_timeline_path.write_text(final_story_timeline_text, encoding="utf-8")
        if writing_event_track:
            self.write_video_copywriting_project_json(writing_event_track_path, writing_event_track)
            writing_event_timeline_path.write_text(writing_event_timeline_text, encoding="utf-8")

        self.video_copywriting_last_final_story_track_entries = final_story_entries
        self.video_copywriting_last_writing_event_track_entries = writing_event_entries
        self.video_copywriting_last_final_story_track_timeline_text = final_story_timeline_text
        self.video_copywriting_last_writing_event_track_timeline_text = writing_event_timeline_text

        return {
            "final_story_track": final_story_track,
            "writing_event_track": writing_event_track,
            "final_story_entries": final_story_entries,
            "writing_event_entries": writing_event_entries,
            "final_story_track_path": final_story_track_path,
            "final_story_timeline_path": final_story_timeline_path,
            "writing_event_track_path": writing_event_track_path,
            "writing_event_timeline_path": writing_event_timeline_path,
        }
