# -*- coding: utf-8 -*-
"""Video copywriting organized timeline line and evidence graph builders."""

from __future__ import annotations

import difflib
import json
import math
import re
from datetime import datetime
from pathlib import Path

_deps = {}
RAPIDFUZZ_FUZZ = None
VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS = 30.0
VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = ""



def configure_video_copywriting_timeline_organized_lines_dependencies(**deps):
    global RAPIDFUZZ_FUZZ, VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS, VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION
    _deps.update(deps)
    RAPIDFUZZ_FUZZ = deps.get("RAPIDFUZZ_FUZZ", RAPIDFUZZ_FUZZ)
    VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS = deps.get("VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS", VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS)
    VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = deps.get("VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION", VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting timeline organizer dependency not configured: {name}")
    return value


def get_video_copywriting_acceleration_label(*args, **kwargs):
    return _dep("get_video_copywriting_acceleration_label")(*args, **kwargs)


class VideoCopywritingTimelineOrganizedLinesMixin:
    def build_video_copywriting_organized_timeline_line(self, group, asr_index, subtitle_index):
        if not group:
            return "", {}
        start = min(float(item.get("start", 0.0) or 0.0) for item in group)
        end = max(float(item.get("end", start) or start) for item in group)
        if end < start:
            end = start
        shots = []
        visuals = []
        narratives = []
        fallback_dialogues = []
        for item in group:
            self.append_video_copywriting_unique_organizer_text(shots, item.get("shot", ""), limit=24, threshold=0.86)
            self.append_video_copywriting_unique_organizer_text(visuals, item.get("visual", ""), limit=150, threshold=0.82)
            self.append_video_copywriting_unique_organizer_text(narratives, item.get("narrative", ""), limit=130, threshold=0.84)
            for dialogue in self.split_video_copywriting_multi_dialogue(item.get("voice", "")):
                speaker = self.clean_video_copywriting_speaker_hint(item.get("speaker", ""))
                if speaker and not dialogue.startswith("[") and not self.is_video_copywriting_invalid_dialogue_role(speaker):
                    dialogue = f"[{speaker}]{dialogue}"
                self.append_video_copywriting_unique_organizer_text(fallback_dialogues, dialogue, limit=110, threshold=0.9, drop_noise=True)
        asr_dialogues = self.find_video_copywriting_index_text_for_range(asr_index, start, end, max_lines=8, window=0.9)
        subtitle_dialogues = []
        if not asr_dialogues:
            subtitle_dialogues = self.find_video_copywriting_index_text_for_range(subtitle_index, start, end, max_lines=5, window=0.7)
        trusted_ai_dialogues = [
            dialogue
            for dialogue in fallback_dialogues
            if re.match(r"^\[[^\]\n]{1,20}\]\S+", str(dialogue or ""))
        ]
        dialogues = []
        dialogue_source = "ai+asr" if trusted_ai_dialogues and asr_dialogues else "ai" if trusted_ai_dialogues else "asr" if asr_dialogues else "ocr" if subtitle_dialogues else "ai"
        for dialogue in trusted_ai_dialogues or []:
            self.append_video_copywriting_unique_organizer_text(dialogues, dialogue, limit=120, threshold=0.88, drop_noise=True)
        for dialogue in asr_dialogues or []:
            if len(dialogues) >= 8:
                break
            if any(self.video_copywriting_text_similarity(dialogue, existing) >= 0.82 for existing in dialogues):
                continue
            self.append_video_copywriting_unique_organizer_text(dialogues, dialogue, limit=120, threshold=0.9, drop_noise=True)
        if not dialogues:
            for dialogue in subtitle_dialogues or fallback_dialogues[:5]:
                self.append_video_copywriting_unique_organizer_text(dialogues, dialogue, limit=120, threshold=0.9, drop_noise=True)
        shot_text = "、".join(shots[:2]) if shots else "综合镜头"
        visual_text = "；".join(visuals[:3])
        if not visual_text:
            visual_text = "画面证据不足，保留该时间段供后续上下文衔接"
        voice_text = "原声对白：" + " / ".join(dialogues) if dialogues else "无明显原声对白"
        narrative_candidates = [item for item in narratives if self.video_copywriting_text_similarity(item, visual_text) < 0.78]
        narrative_text = "事件推进：" + "；".join(narrative_candidates[:2]) if narrative_candidates else "事件推进：按画面顺序承接下一场动作"
        confidence = (
            "高：视觉角色对白优先，ASR补充核对"
            if dialogue_source == "ai+asr"
            else "高：视觉角色对白已确认"
            if dialogue_source == "ai" and trusted_ai_dialogues
            else "高：ASR主证据+画面证据"
            if dialogue_source == "asr"
            else "中：画面主证据，OCR/COR仅低权重补充"
            if dialogue_source == "ocr"
            else "中：画面主证据，AI片段结果待上下文核对"
        )
        line = (
            f"[{self.format_video_copywriting_time(start)} -> {self.format_video_copywriting_time(end)}] "
            f"{shot_text} | {visual_text} | {voice_text} | {narrative_text} | {confidence}"
        )
        return line, {
            "source": dialogue_source,
            "start": start,
            "end": end,
            "dialogue_count": len(dialogues),
        }

    def organize_video_copywriting_timeline(self, raw_timeline, audio_segments=None, subtitles=None, task_id=None):
        raw_timeline = self.clean_video_copywriting_ai_text(raw_timeline)
        cache_key = self.build_video_copywriting_organized_timeline_cache_key(raw_timeline, audio_segments, subtitles)
        cached = self.load_video_copywriting_organized_timeline_cache(cache_key)
        if cached:
            self.video_copywriting_last_organizer_stats = cached.get("stats") or {}
            self.video_copywriting_last_evidence_graph = cached.get("evidence_graph") or {}
            self.append_video_copywriting_backend_progress(
                "聚合上下文",
                0.955,
                f"二次整理命中 99% 缓存：{self.video_copywriting_last_organizer_stats.get('organized_line_count', 0)} 行",
                task_id=task_id,
                force=True,
                task_key="timeline-organizer-cache",
            )
            return str(cached.get("timeline") or raw_timeline).strip()
        entries = self.build_video_copywriting_organizer_entries(raw_timeline)
        if not entries:
            return raw_timeline
        asr_index = self.build_video_copywriting_asr_index(audio_segments)
        subtitle_index = self.build_video_copywriting_subtitle_index(subtitles)
        groups = []
        current = []
        target_max_seconds = 8.0  # 述影对齐: 从12改为8秒
        hard_max_seconds = 10.0   # 述影对齐: 从18改为10秒
        for entry in entries:
            if not current:
                current = [entry]
                continue
            current_start = min(item["start"] for item in current)
            current_end = max(item["end"] for item in current)
            gap = float(entry.get("start", 0.0) or 0.0) - current_end
            merged_end = max(current_end, float(entry.get("end", current_end) or current_end))
            merged_duration = merged_end - current_start
            current_duration = current_end - current_start

            # 述影对齐: 更严格的合并条件
            can_merge = False

            # 基础条件: 时间间隔小且合并后不超标
            if gap <= 1.0 and merged_duration <= target_max_seconds:
                can_merge = True

            # 特殊情况: 极短片段可以稍微放宽
            if not can_merge and current_duration < 3.0 and gap <= 0.5 and merged_duration <= target_max_seconds:
                can_merge = True
            if can_merge:
                current.append(entry)
            else:
                groups.append(current)
                current = [entry]
        if current:
            groups.append(current)

        organized_lines = []
        stats = {
            "raw_line_count": len(entries),
            "organized_line_count": 0,
            "asr_groups": 0,
            "ocr_fallback_groups": 0,
            "ai_fallback_groups": 0,
        }
        for group in groups:
            line, meta = self.build_video_copywriting_organized_timeline_line(group, asr_index, subtitle_index)
            if not line:
                continue
            key = self.normalize_video_copywriting_organizer_similarity_text(line)
            if any(self.video_copywriting_text_similarity(line, existing) >= 0.96 for existing in organized_lines[-3:]):
                continue
            organized_lines.append(line)
            source = meta.get("source")
            if source == "asr":
                stats["asr_groups"] += 1
            elif source == "ocr":
                stats["ocr_fallback_groups"] += 1
            else:
                stats["ai_fallback_groups"] += 1
        if not organized_lines:
            return raw_timeline
        stats["organized_line_count"] = len(organized_lines)
        self.video_copywriting_last_organizer_stats = stats
        evidence_graph = self.build_video_copywriting_evidence_graph(entries, organized_lines, asr_index, subtitle_index, stats)
        self.video_copywriting_last_evidence_graph = evidence_graph
        organized_text = "\n".join(organized_lines).strip()
        self.save_video_copywriting_organized_timeline_cache(cache_key, organized_text, stats, evidence_graph)
        self.append_video_copywriting_backend_progress(
            "聚合上下文",
            0.955,
            (
                f"二次整理完成：原始 {stats['raw_line_count']} 行 -> 整理 {stats['organized_line_count']} 行 "
                f"| ASR覆盖 {stats['asr_groups']} | OCR补充 {stats['ocr_fallback_groups']}"
            ),
            task_id=task_id,
            force=True,
            task_key="timeline-organizer",
        )
        return organized_text

    def build_video_copywriting_evidence_graph(self, entries, organized_lines, asr_index, subtitle_index, stats):
        role_counts = {}
        dialogue_count = 0
        scene_nodes = []
        for index, item in enumerate(entries or [], 1):
            speaker = self.clean_video_copywriting_speaker_hint((item or {}).get("speaker", ""))
            if speaker and not self.is_video_copywriting_invalid_dialogue_role(speaker):
                role_counts[speaker] = role_counts.get(speaker, 0) + 1
            dialogues = self.split_video_copywriting_multi_dialogue((item or {}).get("voice", ""))
            dialogue_count += len(dialogues)
            if index <= 1200:
                scene_nodes.append(
                    {
                        "id": f"shot_{index:04d}",
                        "start": round(float((item or {}).get("start", 0.0) or 0.0), 3),
                        "end": round(float((item or {}).get("end", 0.0) or 0.0), 3),
                        "shot": (item or {}).get("shot", ""),
                        "visual": self.truncate_inline_text((item or {}).get("visual", ""), 160),
                        "speaker": speaker,
                        "dialogue_count": len(dialogues),
                    }
                )
        graph = {
            "version": VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "stats": stats if isinstance(stats, dict) else {},
            "nodes": {
                "shots": len(entries or []),
                "organized_units": len(organized_lines or []),
                "asr_segments": len(asr_index or []),
                "ocr_segments": len(subtitle_index or []),
                "dialogues": dialogue_count,
                "roles": role_counts,
            },
            "sample_shots": scene_nodes,
            "rules": [
                "ASR is the primary dialogue source.",
                "OCR/COR is low-weight verification only.",
                "Organized timeline cache is invalidated by engine, hardware, ASR and subtitle signatures.",
                "Raw evidence must remain available for automatic rerun and audit.",
            ],
        }
        return graph
