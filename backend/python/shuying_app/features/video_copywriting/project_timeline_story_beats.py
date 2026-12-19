# -*- coding: utf-8 -*-
"""Video copywriting project story beat text and frame helpers."""

from __future__ import annotations

import re

from shuying_app.features.video_copywriting.project_timeline_story_beats_config import (
    configure_video_copywriting_project_timeline_story_beats_dependencies,
)


class VideoCopywritingProjectTimelineStoryBeatsMixin:

    def is_video_copywriting_dialogue_like_story_text(self, text):
        text = self.strip_video_copywriting_story_beat_prefix(text)
        if not text:
            return False
        if text.startswith("["):
            return True
        visual_marks = (
            "镜头",
            "画面",
            "室内",
            "屋内",
            "街边",
            "夜店",
            "车",
            "门口",
            "人物",
            "男性",
            "女性",
            "众人",
            "站",
            "坐",
            "走",
            "冲",
            "追",
            "看",
            "拿",
            "抢",
            "拉",
            "推",
            "转身",
            "靠近",
            "对峙",
            "表情",
            "动作",
        )
        if any(mark in text for mark in visual_marks):
            return False
        slash_count = text.count(" / ")
        if slash_count >= 2:
            return True
        if slash_count >= 1 and len(text) <= 80:
            return True
        return bool(re.search(r"(?:^|[。；，,])(?:我|你|他|她|我们|你们|他们).{0,16}(?:吗|呢|啊|吧|了|的)(?:\s*/|$)", text))


    def build_video_copywriting_project_timeline_entries(self, clip_manifest, recognized_text):
        clip_manifest = clip_manifest or {}
        video_name = str(((clip_manifest.get("video") or {}).get("name")) or "")
        clip_id = int(clip_manifest.get("clip_id", 0) or 0)
        time_range = clip_manifest.get("time_range") or {}
        clip_start = float(time_range.get("start", 0.0) or 0.0)
        clip_end = float(time_range.get("end", clip_start) or clip_start)
        frame_records = list(clip_manifest.get("frames") or [])
        entries = []
        recognized_entries = []
        for raw_line in str(recognized_text or "").splitlines():
            parsed = self.parse_video_copywriting_timeline_line(raw_line)
            if not parsed:
                continue
            start_seconds = self.parse_video_copywriting_srt_time(parsed.get("start"))
            end_seconds = self.parse_video_copywriting_srt_time(parsed.get("end"))
            if end_seconds < start_seconds:
                end_seconds = start_seconds
            recognized_entries.append(
                {
                    "start": start_seconds,
                    "end": end_seconds,
                    "shot": parsed.get("shot", ""),
                    "visual": parsed.get("visual", ""),
                    "voice": " / ".join(self.split_video_copywriting_multi_dialogue(parsed.get("voice", ""))),
                    "narrative": parsed.get("narrative", ""),
                    "confidence": parsed.get("confidence", ""),
                    "raw": parsed.get("raw") or raw_line.strip(),
                }
            )

        # The model timeline is the semantic source of truth. Local event nodes
        # attach provenance only and never replace or coarsen recognized rows.
        event_nodes = [dict(node) for node in clip_manifest.get("event_nodes") or [] if isinstance(node, dict)]
        for recognized_index, recognized in enumerate(recognized_entries, 1):
            start_seconds = float(recognized.get("start", clip_start) or clip_start)
            end_seconds = float(recognized.get("end", start_seconds) or start_seconds)
            if end_seconds < start_seconds:
                end_seconds = start_seconds
            matched_nodes = []
            for node in event_nodes:
                node_start = float(node.get("start", clip_start) or clip_start)
                node_end = float(node.get("end", node_start) or node_start)
                overlap = min(end_seconds, node_end) - max(start_seconds, node_start)
                if overlap >= 0.05 or (
                    start_seconds - 0.2 <= node_start <= end_seconds + 0.2
                    or node_start - 0.2 <= start_seconds <= node_end + 0.2
                ):
                    matched_nodes.append((overlap, node))
            matched_nodes.sort(key=lambda pair: (-pair[0], float(pair[1].get("start", 0.0) or 0.0)))
            primary_node = matched_nodes[0][1] if matched_nodes else {}
            text = self.clean_video_copywriting_project_index_text(
                recognized.get("shot") or recognized.get("visual") or recognized.get("narrative") or ""
            )
            visual = self.clean_video_copywriting_project_index_text(recognized.get("visual") or text)
            narrative = self.clean_video_copywriting_project_index_text(recognized.get("narrative") or "")
            if not text:
                continue
            voice_lines = []
            for dialogue in self.split_video_copywriting_multi_dialogue(recognized.get("voice", "")):
                cleaned_voice = self.clean_video_copywriting_writing_dialogue_evidence_line(dialogue)
                if (
                    cleaned_voice
                    and not re.search(r"(?:无关键对白|无明显对白|无对白|没有对白)", cleaned_voice)
                    and not any(self.video_copywriting_text_similarity(cleaned_voice, old) >= 0.90 for old in voice_lines)
                ):
                    voice_lines.append(cleaned_voice)
            for _overlap, node in matched_nodes:
                for line in list(node.get("dialogue_asr") or [])[:6]:
                    cleaned_voice = self.clean_video_copywriting_project_index_text(line, allow_dialogue=True)
                    if (
                        cleaned_voice
                        and self.is_video_copywriting_writing_dialogue_line_usable(cleaned_voice)
                        and not any(self.video_copywriting_text_similarity(cleaned_voice, old) >= 0.90 for old in voice_lines)
                    ):
                        voice_lines.append(cleaned_voice)
            source_event_ids = []
            source_clip_indexes = []
            for _overlap, node in matched_nodes:
                event_id = str(node.get("event_id") or "").strip()
                if event_id and event_id not in source_event_ids:
                    source_event_ids.append(event_id)
                for source_clip_index in list(node.get("source_clip_indexes") or []):
                    if source_clip_index not in source_clip_indexes:
                        source_clip_indexes.append(source_clip_index)
            entries.append(
                {
                    "clip_id": clip_id,
                    "story_bucket_id": clip_id,
                    "event_id": source_event_ids[0] if source_event_ids else f"B{clip_id:03d}-AI{recognized_index:04d}",
                    "source_event_ids": source_event_ids,
                    "source_clip_indexes": source_clip_indexes,
                    "event_kind": str(primary_node.get("kind") or "ai_recognition_timeline"),
                    "start": round(start_seconds, 3),
                    "end": round(end_seconds, 3),
                    "start_text": self.format_video_copywriting_time(start_seconds),
                    "end_text": self.format_video_copywriting_time(end_seconds),
                    "text": text,
                    "shot": self.clean_video_copywriting_project_index_text(recognized.get("shot") or text),
                    "visual": visual,
                    "voice": " / ".join(voice_lines),
                    "speaker": "",
                    "narrative": narrative,
                    "confidence": str(recognized.get("confidence") or "high"),
                    "org": "AI原始识别",
                    "video": video_name,
                    "video_pic": self.select_video_copywriting_project_entry_frames(frame_records, start_seconds, end_seconds),
                    "cut_visual_clues": [visual] if visual and visual != text else [],
                    "ai_recognition_primary": True,
                    "recognition_raw": str(recognized.get("raw") or ""),
                    "evidence_priority": "model video recognition > local asr > ocr",
                }
            )
        if entries:
            return sorted(entries, key=lambda item: (float(item.get("start", 0.0)), float(item.get("end", 0.0))))
        return []
