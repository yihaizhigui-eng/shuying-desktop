# -*- coding: utf-8 -*-
"""Video copywriting audio evidence grouping and formatting helpers."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from shuying_app.features.video_copywriting.asr_noise import (
    assess_video_copywriting_asr_dialogue_quality,
    filter_video_copywriting_asr_noise_lines,
)

_deps = {}
BASE_DIR = Path(".")
SPEAKER_TRACK_VERSION = "speaker-track-unavailable"
SpeakerTrackEngine = None
VIDEO_COPYWRITING_OCR_FPS = 12
VIDEO_COPYWRITING_OCR_MIN_SUBTITLE_MS = 250
VIDEO_COPYWRITING_OCR_TARGET_LANGUAGE = "auto"
VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS = 30.0
VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_GAP_SECONDS = 3.0
VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MIN_LINES = 2
VIDEO_COPYWRITING_ORIGINAL_SEGMENT_PREFERRED_MIN_LINES = 2



def configure_video_copywriting_media_audio_evidence_dependencies(**deps):
    global BASE_DIR, SPEAKER_TRACK_VERSION, SpeakerTrackEngine, VIDEO_COPYWRITING_OCR_FPS, VIDEO_COPYWRITING_OCR_MIN_SUBTITLE_MS, VIDEO_COPYWRITING_OCR_TARGET_LANGUAGE, VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS, VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_GAP_SECONDS, VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MIN_LINES, VIDEO_COPYWRITING_ORIGINAL_SEGMENT_PREFERRED_MIN_LINES
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    SPEAKER_TRACK_VERSION = deps.get("SPEAKER_TRACK_VERSION", SPEAKER_TRACK_VERSION)
    SpeakerTrackEngine = deps.get("SpeakerTrackEngine", SpeakerTrackEngine)
    VIDEO_COPYWRITING_OCR_FPS = deps.get("VIDEO_COPYWRITING_OCR_FPS", VIDEO_COPYWRITING_OCR_FPS)
    VIDEO_COPYWRITING_OCR_MIN_SUBTITLE_MS = deps.get("VIDEO_COPYWRITING_OCR_MIN_SUBTITLE_MS", VIDEO_COPYWRITING_OCR_MIN_SUBTITLE_MS)
    VIDEO_COPYWRITING_OCR_TARGET_LANGUAGE = deps.get("VIDEO_COPYWRITING_OCR_TARGET_LANGUAGE", VIDEO_COPYWRITING_OCR_TARGET_LANGUAGE)
    VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS = deps.get("VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS", VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS)
    VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_GAP_SECONDS = deps.get("VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_GAP_SECONDS", VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_GAP_SECONDS)
    VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MIN_LINES = deps.get("VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MIN_LINES", VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MIN_LINES)
    VIDEO_COPYWRITING_ORIGINAL_SEGMENT_PREFERRED_MIN_LINES = deps.get("VIDEO_COPYWRITING_ORIGINAL_SEGMENT_PREFERRED_MIN_LINES", VIDEO_COPYWRITING_ORIGINAL_SEGMENT_PREFERRED_MIN_LINES)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting media evidence dependency not configured: {name}")
    return value


def append_subocr_acceleration_args(*args, **kwargs):
    return _dep("append_subocr_acceleration_args")(*args, **kwargs)


def asr_output_has_content(*args, **kwargs):
    return _dep("asr_output_has_content")(*args, **kwargs)


def build_subocr_runner_command(*args, **kwargs):
    return _dep("build_subocr_runner_command")(*args, **kwargs)


def build_whisper_cpp_transcribe_command(*args, **kwargs):
    return _dep("build_whisper_cpp_transcribe_command")(*args, **kwargs)


def cleanup_asr_outputs(*args, **kwargs):
    return _dep("cleanup_asr_outputs")(*args, **kwargs)


def describe_asr_command_backend(*args, **kwargs):
    return _dep("describe_asr_command_backend")(*args, **kwargs)


def format_subocr_acceleration_diagnostic(*args, **kwargs):
    return _dep("format_subocr_acceleration_diagnostic")(*args, **kwargs)


def get_asr_model_identity(*args, **kwargs):
    return _dep("get_asr_model_identity")(*args, **kwargs)


def get_asr_model_label(*args, **kwargs):
    return _dep("get_asr_model_label")(*args, **kwargs)


def get_faster_whisper_model_path(*args, **kwargs):
    return _dep("get_faster_whisper_model_path")(*args, **kwargs)


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_ffmpeg_worker_threads(*args, **kwargs):
    return _dep("get_ffmpeg_worker_threads")(*args, **kwargs)


def get_ort_directml_capi_dir(*args, **kwargs):
    return _dep("get_ort_directml_capi_dir")(*args, **kwargs)


def get_subocr_dir(*args, **kwargs):
    return _dep("get_subocr_dir")(*args, **kwargs)


def get_subocr_runner_path(*args, **kwargs):
    return _dep("get_subocr_runner_path")(*args, **kwargs)


def get_whisper_cpp_executable(*args, **kwargs):
    return _dep("get_whisper_cpp_executable")(*args, **kwargs)


def get_whisper_model_path(*args, **kwargs):
    return _dep("get_whisper_model_path")(*args, **kwargs)


def is_fast_asr_command(*args, **kwargs):
    return _dep("is_fast_asr_command")(*args, **kwargs)


def is_funasr_command(*args, **kwargs):
    return _dep("is_funasr_command")(*args, **kwargs)



class VideoCopywritingMediaAudioEvidenceMixin:
    def group_video_copywriting_audio_segments(
        self,
        audio_segments,
        start,
        end,
        max_group_seconds=VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS,
        max_gap_seconds=VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_GAP_SECONDS,
        min_lines=VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MIN_LINES,
        preferred_min_lines=VIDEO_COPYWRITING_ORIGINAL_SEGMENT_PREFERRED_MIN_LINES,
    ):
        normalized = []
        for item in audio_segments or []:
            try:
                item_start = float(item.get("start", 0.0) or 0.0)
                item_end = float(item.get("end", item_start) or item_start)
            except (AttributeError, TypeError, ValueError):
                continue
            if item_end < start - 0.8 or item_start > end + 0.8:
                continue
            text = re.sub(r"\s+", " ", str(item.get("text", "") or "")).strip()
            if isinstance(item, dict) and item.get("verbatim_allowed") is False:
                continue
            filtered = filter_video_copywriting_asr_noise_lines([text])
            if not filtered:
                continue
            text = filtered[0]
            quality = assess_video_copywriting_asr_dialogue_quality(
                text,
                source=(item.get("source") if isinstance(item, dict) else "") or "asr",
                has_subtitle=False,
            )
            if not quality.get("verbatim_allowed"):
                continue
            normalized.append(
                {
                    "start": item_start,
                    "end": max(item_end, item_start),
                    "text": quality.get("text") or text,
                    "asr_quality": quality.get("score", 0.0),
                    "quality_issues": list(quality.get("issues") or []),
                    "verbatim_allowed": True,
                }
            )
        normalized.sort(key=lambda item: (item["start"], item["end"]))
        groups = []
        current = None
        for item in normalized:
            if current is None:
                current = {"start": item["start"], "end": item["end"], "lines": [item["text"]]}
                continue
            gap = item["start"] - current["end"]
            merged_duration = max(item["end"], current["end"]) - current["start"]
            if gap <= max_gap_seconds and merged_duration <= max_group_seconds:
                current["end"] = max(current["end"], item["end"])
                current["lines"].append(item["text"])
            else:
                groups.append(current)
                current = {"start": item["start"], "end": item["end"], "lines": [item["text"]]}
        if current is not None:
            groups.append(current)
        return self.merge_short_video_copywriting_audio_groups(
            groups,
            max_group_seconds=max_group_seconds,
            max_gap_seconds=max_gap_seconds,
            min_lines=min_lines,
            preferred_min_lines=preferred_min_lines,
        )

    def merge_short_video_copywriting_audio_groups(
        self,
        groups,
        max_group_seconds=VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS,
        max_gap_seconds=VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_GAP_SECONDS,
        min_lines=VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MIN_LINES,
        preferred_min_lines=VIDEO_COPYWRITING_ORIGINAL_SEGMENT_PREFERRED_MIN_LINES,
    ):
        groups = [
            {
                "start": float((group or {}).get("start", 0.0) or 0.0),
                "end": float((group or {}).get("end", 0.0) or 0.0),
                "lines": [str(line or "").strip() for line in (group or {}).get("lines", []) if str(line or "").strip()],
            }
            for group in groups or []
        ]
        groups = [group for group in groups if group["lines"]]
        if len(groups) <= 1:
            return groups

        target_min = max(int(min_lines or 1), 1)
        preferred_min = max(int(preferred_min_lines or target_min), target_min)

        def can_merge(left, right, gap_limit):
            if not left or not right:
                return False
            merged_duration = max(left["end"], right["end"]) - min(left["start"], right["start"])
            gap = float(right["start"] or 0.0) - float(left["end"] or 0.0)
            return merged_duration <= max_group_seconds and gap <= gap_limit

        def merge_pair(left, right):
            return {
                "start": min(left["start"], right["start"]),
                "end": max(left["end"], right["end"]),
                "lines": list(left["lines"]) + list(right["lines"]),
            }

        for target in (preferred_min, target_min):
            changed = True
            while changed:
                changed = False
                merged_groups = []
                index = 0
                while index < len(groups):
                    group = groups[index]
                    if len(group["lines"]) >= target:
                        merged_groups.append(group)
                        index += 1
                        continue
                    next_group = groups[index + 1] if index + 1 < len(groups) else None
                    prev_group = merged_groups[-1] if merged_groups else None
                    if next_group and can_merge(group, next_group, max_gap_seconds * 2):
                        merged_groups.append(merge_pair(group, next_group))
                        index += 2
                        changed = True
                        continue
                    if prev_group and can_merge(prev_group, group, max_gap_seconds * 2):
                        merged_groups[-1] = merge_pair(prev_group, group)
                        index += 1
                        changed = True
                        continue
                    merged_groups.append(group)
                    index += 1
                groups = merged_groups
        return groups

    def format_video_copywriting_audio_evidence(self, audio_segments, start, end, limit=3200):
        lines = []
        groups = self.group_video_copywriting_audio_segments(audio_segments, start, end)
        for index, group in enumerate(groups, 1):
            group_lines = [line for line in group.get("lines", []) if line]
            if group_lines:
                lines.append(
                    f"[原声段{index} {self.format_video_copywriting_time(group['start'])} -> {self.format_video_copywriting_time(group['end'])}]"
                )
                lines.extend(f"  {line}" for line in group_lines)
        output = "\n".join(lines)
        if len(output) > limit:
            output = output[:limit].rsplit("\n", 1)[0].strip()
        return output
