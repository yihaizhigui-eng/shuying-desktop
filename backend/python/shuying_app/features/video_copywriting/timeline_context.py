# -*- coding: utf-8 -*-
"""Video copywriting context text and time formatting helpers."""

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



def configure_video_copywriting_timeline_context_dependencies(**deps):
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


class VideoCopywritingTimelineContextMixin:
    def build_video_copywriting_context_text(
        self,
        video_path,
        duration,
        scenes,
        clips,
        subtitles,
        timeline,
        scene_source,
        frame_total=0,
        acceleration_label=None,
        audio_segments=None,
        audio_info=None,
        project_evidence_path="",
        source_clip_count=0,
        story_bucket_count=0,
        source_frame_total=0,
    ):
        source_clip_count = int(source_clip_count or len(clips or []) or 0)
        story_bucket_count = int(story_bucket_count or source_clip_count or 0)
        acceleration_label = acceleration_label or getattr(self, "video_copywriting_acceleration_label", "") or get_video_copywriting_acceleration_label()
        audio_status = audio_info.get("status", "未启用音频 ASR") if isinstance(audio_info, dict) else "未启用音频 ASR"
        self.video_copywriting_last_local_story_index_text = ""
        header = (
            "视频全感知识别结果\n"
            f"视频文件：{Path(video_path).name}\n"
            f"视频时长：{self.format_video_copywriting_time(duration)}\n"
            f"识别模式：述影式智能解说链路（{VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION}，videoBucket 小视频 + 同桶 txt）\n"
            f"硬件加速：{acceleration_label}\n"
            f"分镜来源：{scene_source}\n"
            f"分镜数量：{len(scenes or [])}\n"
            f"原始细片段：{source_clip_count}\n"
            f"剧情桶：{story_bucket_count}\n"
            f"视频桶证据：剧情桶小视频 {story_bucket_count} 个 + 同桶 txt\n"
            f"音频证据：{len(audio_segments or [])} 条（{audio_status}）\n"
            f"项目证据包：{project_evidence_path or '未生成'}\n"
            "完整写作证据（写文案只以电影解说剧情骨架和画面细节轨为准）："
        )
        body_parts = [header]
        body_parts.append(str(timeline or "").strip())
        return self.clean_video_copywriting_ai_text("\n".join(part for part in body_parts if str(part or "").strip()))

    def format_video_copywriting_time(self, seconds):
        try:
            seconds = max(float(seconds or 0.0), 0.0)
        except (TypeError, ValueError):
            seconds = 0.0
        total = int(seconds)
        ms = int(round((seconds - total) * 1000))
        if ms >= 1000:
            total += 1
            ms -= 1000
        sec = total % 60
        minute_total = total // 60
        minute = minute_total % 60
        hour = minute_total // 60
        if hour:
            return f"{hour:02d}:{minute:02d}:{sec:02d}.{ms:03d}"
        return f"{minute:02d}:{sec:02d}.{ms:03d}"
