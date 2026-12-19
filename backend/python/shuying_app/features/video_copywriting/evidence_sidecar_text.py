# -*- coding: utf-8 -*-
"""Video copywriting video bucket text evidence builder facade."""

from __future__ import annotations

from shuying_app.features.video_copywriting import evidence_sidecar_config as _config
from shuying_app.features.video_copywriting.evidence_sidecar_config import (
    configure_video_copywriting_evidence_sidecar_text_dependencies,
    format_bucket_proxy_error_summary,
    get_ffmpeg_path,
    get_ffprobe_path,
    get_tos_module,
    get_video_copywriting_bucket_upload_workers,
    redact_ai_secret,
    save_bucket_proxy_settings,
)
from shuying_app.features.video_copywriting.evidence_sidecar_layers import (
    VIDEO_COPYWRITING_BUCKET_CORRECTED_END,
    VIDEO_COPYWRITING_BUCKET_CORRECTED_START,
    VIDEO_COPYWRITING_BUCKET_RAW_END,
    VIDEO_COPYWRITING_BUCKET_RAW_START,
    VIDEO_COPYWRITING_BUCKET_WRITING_END,
    VIDEO_COPYWRITING_BUCKET_WRITING_START,
    VIDEO_COPYWRITING_RECOGNITION_PROMPT_CONTRACT_MARKER,
    VIDEO_COPYWRITING_RECOGNITION_PROMPT_CONTRACT_VERSION,
    VideoCopywritingEvidenceSidecarLayersMixin,
)
from shuying_app.features.video_copywriting.evidence_sidecar_raw import VideoCopywritingEvidenceSidecarRawMixin


def _dep(name):
    return _config.dep(name)


def __getattr__(name):
    if name in {
        "BUCKET_PROXY_RETRY_ATTEMPTS",
        "VIDEO_COPYWRITING_AI_LOCAL_IMAGE_HARD_BYTES",
        "VIDEO_COPYWRITING_AI_LOCAL_IMAGE_MAX_DIM",
        "VIDEO_COPYWRITING_AI_LOCAL_IMAGE_TARGET_BYTES",
        "VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT",
        "VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_COUNT",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_SECONDS",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_TARGET_BYTES",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_COUNT",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_SECONDS",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES",
        "VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO",
    }:
        return getattr(_config, name)
    raise AttributeError(name)


class VideoCopywritingEvidenceSidecarTextMixin(
    VideoCopywritingEvidenceSidecarRawMixin,
    VideoCopywritingEvidenceSidecarLayersMixin,
):
    def build_video_copywriting_video_bucket_text_evidence(self, item):
        item = item or {}
        raw_source = (
            item.get("video_bucket_raw_text")
            or item.get("video_bucket_recognition_text")
            or ""
        )
        if self.is_video_copywriting_standard_video_bucket_text(raw_source):
            raw_source = self.extract_video_copywriting_video_bucket_text_layer(raw_source, "raw")
        raw_text = self.clean_video_copywriting_recognition_result_text(raw_source)
        if not raw_text:
            existing_text = str(item.get("video_bucket_text") or "")
            if self.is_video_copywriting_standard_video_bucket_text(existing_text):
                raw_text = self.extract_video_copywriting_video_bucket_text_layer(existing_text, "raw")
            elif existing_text:
                raw_text = self.clean_video_copywriting_recognition_result_text(existing_text)
        if not raw_text:
            raw_text = self.build_video_copywriting_video_bucket_raw_text_evidence(item)

        corrected_entries = list(item.get("video_bucket_corrected_entries") or [])
        if not corrected_entries:
            corrected_entries = self.filter_video_copywriting_bucket_entries_for_item(
                getattr(self, "video_copywriting_last_final_story_track_entries", []) or [],
                item,
            )
        writing_entries = list(item.get("video_bucket_writing_entries") or [])
        if not writing_entries:
            writing_entries = self.filter_video_copywriting_bucket_entries_for_item(
                getattr(self, "video_copywriting_last_writing_event_track_entries", []) or [],
                item,
            )
        corrected_text = self.format_video_copywriting_bucket_corrected_layer(corrected_entries)
        writing_text = self.format_video_copywriting_bucket_writing_layer(writing_entries)
        if not corrected_text:
            corrected_text = raw_text
        if not writing_text:
            writing_text = corrected_text or raw_text

        clip = item.get("clip") or {}
        try:
            start = float(clip.get("start_time", 0.0) or 0.0)
            end = float(clip.get("end_time", start) or start)
        except (TypeError, ValueError):
            start, end = 0.0, 0.0
        header = [
            "视频桶标准证据 v2",
            VIDEO_COPYWRITING_RECOGNITION_PROMPT_CONTRACT_MARKER,
            f"片段：{int(item.get('index', 0) or 0)}",
            f"全片范围：{self.format_video_copywriting_time(start)} -> {self.format_video_copywriting_time(max(end, start))}",
            "证据优先级：画面 > ASR音频 > 字幕OCR/COR校对",
            "",
            "【原始识别层】",
            VIDEO_COPYWRITING_BUCKET_RAW_START,
            raw_text.strip(),
            VIDEO_COPYWRITING_BUCKET_RAW_END,
            "",
            "【校正层】",
            VIDEO_COPYWRITING_BUCKET_CORRECTED_START,
            corrected_text.strip(),
            VIDEO_COPYWRITING_BUCKET_CORRECTED_END,
            "",
            "【写作轨层】",
            VIDEO_COPYWRITING_BUCKET_WRITING_START,
            writing_text.strip(),
            VIDEO_COPYWRITING_BUCKET_WRITING_END,
        ]
        return "\n".join(part for part in header if part is not None).strip() + "\n"


__all__ = [
    "VideoCopywritingEvidenceSidecarTextMixin",
    "configure_video_copywriting_evidence_sidecar_text_dependencies",
    "_dep",
    "format_bucket_proxy_error_summary",
    "get_ffmpeg_path",
    "get_ffprobe_path",
    "get_tos_module",
    "get_video_copywriting_bucket_upload_workers",
    "redact_ai_secret",
    "save_bucket_proxy_settings",
    "VIDEO_COPYWRITING_BUCKET_RAW_START",
    "VIDEO_COPYWRITING_BUCKET_RAW_END",
    "VIDEO_COPYWRITING_BUCKET_CORRECTED_START",
    "VIDEO_COPYWRITING_BUCKET_CORRECTED_END",
    "VIDEO_COPYWRITING_BUCKET_WRITING_START",
    "VIDEO_COPYWRITING_BUCKET_WRITING_END",
    "VIDEO_COPYWRITING_RECOGNITION_PROMPT_CONTRACT_VERSION",
    "VIDEO_COPYWRITING_RECOGNITION_PROMPT_CONTRACT_MARKER",
]
