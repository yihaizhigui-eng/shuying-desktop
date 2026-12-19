# -*- coding: utf-8 -*-
"""Video copywriting ASR, subtitle, and raw timeline index helpers."""

from __future__ import annotations

import difflib
import json
import math
import re
from datetime import datetime
from pathlib import Path

from shuying_app.features.video_copywriting.asr_noise import (
    assess_video_copywriting_asr_dialogue_quality,
)

_deps = {}
RAPIDFUZZ_FUZZ = None
VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS = 30.0
VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = ""



def configure_video_copywriting_timeline_indexes_dependencies(**deps):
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


class VideoCopywritingTimelineIndexesMixin:
    def build_video_copywriting_asr_index(self, audio_segments):
        index = []
        for item in audio_segments or []:
            try:
                start = float(item.get("start", 0.0) or 0.0)
                end = float(item.get("end", start) or start)
            except (AttributeError, TypeError, ValueError):
                continue
            if isinstance(item, dict) and item.get("verbatim_allowed") is False:
                continue
            text = self.normalize_video_copywriting_evidence_dialogue_text((item or {}).get("text", ""))
            if not text or self.is_video_copywriting_ocr_noise_text(text, strong_only=True):
                continue
            quality = assess_video_copywriting_asr_dialogue_quality(
                text,
                source=(item.get("source") if isinstance(item, dict) else "") or "asr",
                has_subtitle=False,
            )
            if quality.get("score", 0.0) <= 0.0:
                continue
            speaker = ""
            if isinstance(item, dict):
                speaker = self.clean_video_copywriting_speaker_hint(item.get("speaker") or item.get("role") or "")
            index.append(
                {
                    "start": max(start, 0.0),
                    "end": max(end, start),
                    "text": quality.get("text") or text,
                    "speaker": speaker,
                    "norm": self.normalize_video_copywriting_dialogue_match_text(quality.get("text") or text),
                    "asr_quality": quality.get("score", 0.0),
                    "quality_issues": list(quality.get("issues") or []),
                    "verbatim_allowed": bool(quality.get("verbatim_allowed")),
                }
            )
        index.sort(key=lambda item: (item["start"], item["end"]))
        return index

    def build_video_copywriting_subtitle_index(self, subtitles):
        index = []
        for item in subtitles or []:
            if not isinstance(item, dict):
                continue
            try:
                start = float(item.get("start", 0.0) or 0.0)
                end = float(item.get("end", start) or start)
            except (TypeError, ValueError):
                continue
            text = self.normalize_video_copywriting_evidence_dialogue_text(item.get("text", ""))
            if not text or self.is_video_copywriting_ocr_noise_text(text):
                continue
            quality = assess_video_copywriting_asr_dialogue_quality(text, source="subtitle", has_subtitle=True)
            if not quality.get("verbatim_allowed"):
                continue
            index.append(
                {
                    "start": max(start, 0.0),
                    "end": max(end, start),
                    "text": quality.get("text") or text,
                    "verbatim_allowed": True,
                    "text_source": "subtitle",
                }
            )
        index.sort(key=lambda item: (item["start"], item["end"]))
        return index

    def find_video_copywriting_index_text_for_range(self, index, start, end, max_lines=10, window=0.8):
        lines = []
        window_start = max(float(start or 0.0) - window, 0.0)
        window_end = max(float(end or 0.0) + window, window_start)
        for item in index or []:
            item_start = float(item.get("start", 0.0) or 0.0)
            item_end = float(item.get("end", item_start) or item_start)
            if item_end < window_start:
                continue
            if item_start > window_end:
                break
            overlap = min(window_end, item_end) - max(window_start, item_start)
            if overlap < 0.05 and not (window_start <= item_start <= window_end):
                continue
            speaker = self.clean_video_copywriting_speaker_hint(item.get("speaker", "")) if isinstance(item, dict) else ""
            for text in self.split_video_copywriting_multi_dialogue(item.get("text", "")):
                if isinstance(item, dict) and item.get("verbatim_allowed", True) is False:
                    continue
                if speaker and not text.startswith("[") and not self.is_video_copywriting_invalid_dialogue_role(speaker):
                    text = f"[{speaker}]{text}"
                self.append_video_copywriting_unique_organizer_text(lines, text, limit=120, threshold=0.9, drop_noise=True)
                if len(lines) >= max_lines:
                    return lines
        return lines

    def build_video_copywriting_organizer_entries(self, raw_timeline):
        entries = []
        for raw_line in str(raw_timeline or "").splitlines():
            parsed = self.parse_video_copywriting_timeline_line(raw_line)
            if not parsed:
                continue
            start = self.parse_video_copywriting_srt_time(parsed.get("start"))
            end = self.parse_video_copywriting_srt_time(parsed.get("end"))
            if end < start:
                end = start
            shot = self.normalize_video_copywriting_organizer_text(parsed.get("shot", ""))
            visual = self.normalize_video_copywriting_organizer_text(parsed.get("visual", ""))
            voice = self.normalize_video_copywriting_organizer_text(parsed.get("voice", ""))
            speaker = self.clean_video_copywriting_speaker_hint(parsed.get("speaker_field", ""))
            narrative = self.normalize_video_copywriting_organizer_text(parsed.get("narrative", ""))
            confidence = self.normalize_video_copywriting_organizer_text(parsed.get("confidence", ""))
            if self.is_video_copywriting_ocr_noise_text(voice):
                voice = ""
            if self.is_video_copywriting_ocr_noise_text(narrative) and not visual:
                narrative = ""
            if not any((shot, visual, voice, narrative)):
                continue
            entries.append(
                {
                    "start": start,
                    "end": max(end, start),
                    "shot": shot,
                    "visual": visual,
                    "voice": voice,
                    "speaker": speaker,
                    "narrative": narrative,
                    "confidence": confidence,
                    "raw": parsed.get("raw") or raw_line.strip(),
                }
            )
        entries.sort(key=lambda item: (item["start"], item["end"]))
        return entries
