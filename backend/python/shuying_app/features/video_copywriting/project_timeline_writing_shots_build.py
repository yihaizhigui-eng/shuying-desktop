# -*- coding: utf-8 -*-
"""Writing-shot entry construction and formatting."""

from __future__ import annotations


def build_video_copywriting_project_writing_shot_entries(self, organized_timeline, raw_entries, video_name="", audio_segments=None, subtitles=None):
    raw_entries = sorted(
        [dict(item) for item in (raw_entries or []) if isinstance(item, dict)],
        key=lambda item: (float(item.get("start", 0.0) or 0.0), float(item.get("end", 0.0) or 0.0)),
    )
    if not raw_entries:
        return []
    writing_entries = []
    seen_keys = set()
    organized_lines = []
    for raw_line in str(organized_timeline or "").splitlines():
        parsed = self.parse_video_copywriting_timeline_line(raw_line)
        if parsed:
            organized_lines.append(parsed)
    if not organized_lines:
        organized_lines = [
            {
                "start": self.format_video_copywriting_time(float(item.get("start", 0.0) or 0.0)),
                "end": self.format_video_copywriting_time(float(item.get("end", 0.0) or 0.0)),
                "visual": item.get("visual", ""),
                "voice": item.get("voice", ""),
                "narrative": item.get("narrative", ""),
            }
            for item in raw_entries
        ]
    asr_index = self.build_video_copywriting_asr_index(audio_segments) if audio_segments else []
    subtitle_index = self.build_video_copywriting_subtitle_index(subtitles) if subtitles else []
    for index, parsed in enumerate(organized_lines, 1):
        group_start = self.parse_video_copywriting_srt_time(parsed.get("start"))
        group_end = self.parse_video_copywriting_srt_time(parsed.get("end"))
        if group_end < group_start:
            group_end = group_start
        group_duration = max(group_end - group_start, 0.0)
        if group_duration >= 24.0:
            max_count = 3
        elif group_duration >= 14.0:
            max_count = 2
        else:
            max_count = 1
        overlapped = []
        for item in raw_entries:
            try:
                item_start = float(item.get("start", 0.0) or 0.0)
                item_end = float(item.get("end", item_start) or item_start)
            except (TypeError, ValueError):
                continue
            if item_end < group_start - 0.08:
                continue
            if item_start > group_end + 0.08:
                break
            if min(group_end, item_end) - max(group_start, item_start) >= 0.03 or group_start <= item_start <= group_end:
                overlapped.append(item)
        selected = self.select_video_copywriting_writing_shot_candidates(overlapped, group_start, group_end, max_count)
        if not selected and overlapped:
            selected = [overlapped[0]]
        for offset, item in enumerate(selected, 1):
            start_seconds = float(item.get("start", group_start) or group_start)
            end_seconds = float(item.get("end", start_seconds) or start_seconds)
            if end_seconds < start_seconds:
                end_seconds = start_seconds
            text = self.clean_video_copywriting_writing_shot_output_text(
                self.summarize_video_copywriting_writing_shot_text(item, parsed),
                fallback=item.get("visual", "") or item.get("narrative", "") or parsed.get("visual", "") or parsed.get("narrative", ""),
            )
            text = self.compact_video_copywriting_writing_shot_text(text)
            if not text or self.is_video_copywriting_ocr_noise_text(text):
                continue
            visual_text = self.clean_video_copywriting_writing_shot_output_text(item.get("visual", ""), fallback=text)
            narrative_text = self.clean_video_copywriting_writing_shot_output_text(item.get("narrative", ""), fallback=text)
            key = (
                round(start_seconds, 2),
                round(end_seconds, 2),
                self.normalize_video_copywriting_organizer_similarity_text(text)[:120],
            )
            if key in seen_keys:
                continue
            recent_texts = [str(existing.get("text") or "") for existing in writing_entries[-4:]]
            if any(self.video_copywriting_text_similarity(text, recent) >= 0.90 for recent in recent_texts):
                continue
            seen_keys.add(key)
            full_segments = self.find_video_copywriting_dialogue_segments_for_range(
                asr_index,
                group_start,
                group_end,
                max_lines=30,
                window=0.35,
            ) if asr_index else []
            full_segments = self.refine_video_copywriting_dialogue_segments_with_subtitles(full_segments, subtitle_index)
            full_segments = self.dedupe_video_copywriting_dialogue_segments_by_quality(full_segments)
            dialogues = [segment.get("text", "") for segment in full_segments if segment.get("text")]
            if not dialogues:
                fallback_dialogues = []
                for field in (parsed.get("voice", ""), item.get("voice", "")):
                    for candidate in self.split_video_copywriting_multi_dialogue(field):
                        cleaned = self.clean_video_copywriting_writing_dialogue_evidence_line(candidate)
                        if not cleaned or not self.is_video_copywriting_writing_dialogue_line_usable(cleaned):
                            continue
                        norm = self.normalize_video_copywriting_dialogue_match_text(cleaned)
                        if not norm:
                            continue
                        replaced = False
                        skip = False
                        for old_index, old in enumerate(list(fallback_dialogues)):
                            old_norm = self.normalize_video_copywriting_dialogue_match_text(old)
                            if norm == old_norm:
                                skip = True
                                break
                            if len(norm) >= 4 and len(old_norm) >= 4 and (norm in old_norm or old_norm in norm):
                                if len(norm) > len(old_norm):
                                    fallback_dialogues[old_index] = cleaned
                                skip = True
                                replaced = True
                                break
                        if replaced or skip:
                            continue
                        fallback_dialogues.append(cleaned)
                dialogues = fallback_dialogues
            dialogue_evidence = self.summarize_video_copywriting_dialogue_evidence_text(dialogues, limit=3)
            writing_entries.append(
                {
                    "clip_id": int(item.get("clip_id", 0) or 0),
                    "event_id": f"WS-{index:04d}-{offset:02d}",
                    "source_event_id": str(item.get("event_id") or ""),
                    "event_kind": str(item.get("event_kind") or "writing_shot"),
                    "start": round(start_seconds, 3),
                    "end": round(end_seconds, 3),
                    "start_text": self.format_video_copywriting_time(start_seconds),
                    "end_text": self.format_video_copywriting_time(end_seconds),
                    "text": text,
                    "shot": self.strip_video_copywriting_story_beat_prefix(item.get("shot", "")) or "写作镜头",
                    "visual": visual_text,
                    "voice": dialogue_evidence,
                    "voice_full": " / ".join(dialogues),
                    "voice_segments": full_segments,
                    "speaker": "",
                    "narrative": narrative_text,
                    "confidence": self.strip_video_copywriting_story_beat_prefix(item.get("confidence", "")) or "high",
                    "org": "镜头",
                    "video": video_name,
                    "video_pic": list(item.get("video_pic") or [])[:4],
                    "source_event_rows": len(overlapped),
                    "source_story_beat_start": round(group_start, 3),
                    "source_story_beat_end": round(group_end, 3),
                    "evidence_priority": "vision > asr > ocr/cor",
                    "layer": "writing_shot",
                }
            )
    if not writing_entries:
        return []
    return self.merge_video_copywriting_project_timeline_entries(writing_entries)


def format_video_copywriting_writing_shot_timeline(self, entries):
    lines = []
    for item in entries or []:
        if not isinstance(item, dict):
            continue
        start_text = item.get("start_text") or self.format_video_copywriting_time(item.get("start", 0.0))
        end_text = item.get("end_text") or self.format_video_copywriting_time(item.get("end", item.get("start", 0.0)))
        if str(item.get("org") or "") == "原片":
            dialogue = self.clean_video_copywriting_writing_dialogue_evidence_line(item.get("voice", "")) or str(item.get("text") or "").strip()
            if not dialogue and str(item.get("layer") or "") == "original_keep":
                visual = self.clean_video_copywriting_writing_shot_output_text(item.get("visual", ""), fallback=item.get("narrative", ""))
                narrative = self.clean_video_copywriting_writing_shot_output_text(item.get("narrative", ""), fallback=visual)
                lines.append(f"[{start_text} -> {end_text}] 原片保留 | 画面：{visual or narrative} | 依据：{narrative or visual}")
                continue
            if dialogue.startswith("["):
                text = dialogue
            else:
                speaker = self.clean_video_copywriting_speaker_hint(item.get("speaker", ""))
                text = f"[{speaker}]{dialogue}" if speaker else dialogue
            narrative = self.clean_video_copywriting_writing_shot_output_text(item.get("narrative", ""), fallback=item.get("visual", ""))
            lines.append(f"[{start_text} -> {end_text}] 原片对白 | {text} | 依据：{narrative or item.get('visual','')}")
            continue
        visual = self.clean_video_copywriting_writing_shot_output_text(item.get("text", ""), fallback=item.get("visual", ""))
        voice = self.summarize_video_copywriting_dialogue_evidence_text(
            self.split_video_copywriting_multi_dialogue(item.get("voice", "")),
            limit=2,
        )
        narrative = self.clean_video_copywriting_writing_shot_output_text(item.get("narrative", ""), fallback=visual)
        parts = [
            "写作镜头",
            visual,
            f"原声对白：{voice}" if voice else "原声对白：无",
            f"推进作用：{narrative or visual}",
        ]
        lines.append(f"[{start_text} -> {end_text}] " + " | ".join(str(part or "").strip() for part in parts))
    return "\n".join(lines).strip()
