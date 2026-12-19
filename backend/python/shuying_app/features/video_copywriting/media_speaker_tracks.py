# -*- coding: utf-8 -*-
"""Video copywriting speaker track enrichment helpers."""

from __future__ import annotations

import os
from pathlib import Path

from shuying_app.config import paths as modular_paths
from shuying_app.features.video_copywriting.media_speaker_tracks_local_runtime import (
    LocalSpeakerDiarizationEngine,
    SpeakerDiarizationContractError,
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



def configure_video_copywriting_media_speaker_tracks_dependencies(**deps):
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


def _segments_are_sidecar_srt_audio_primary(segments):
    source_markers = {
        "sidecar_srt",
        "sidecar_srt_audio_primary",
    }
    checked = 0
    for item in segments or []:
        if not isinstance(item, dict):
            return False
        values = {
            str(item.get("source") or "").strip(),
            str(item.get("subtitle_source") or "").strip(),
            str(item.get("text_source") or "").strip(),
            str(item.get("timing_source") or "").strip(),
        }
        calibration = item.get("asr_ai_calibration")
        if isinstance(calibration, dict):
            values.add(str(calibration.get("source") or "").strip())
        if not any(value in source_markers for value in values):
            return False
        checked += 1
    return checked > 0


def _segments_have_structured_word_timestamps(segments):
    checked = 0
    for item in segments or []:
        if not isinstance(item, dict):
            return False
        words = item.get("words")
        if not isinstance(words, list) or not words:
            return False
        for word in words:
            if not isinstance(word, dict):
                return False
            if word.get("start") is None or word.get("end") is None:
                return False
        checked += 1
    return checked > 0



class VideoCopywritingMediaSpeakerTracksMixin:
    def enrich_video_copywriting_audio_with_speaker_tracks(self, audio_segments, task_id=None, audio_path=None):
        segments = list(audio_segments or [])
        if not segments:
            self.video_copywriting_speaker_track_meta = {
                "version": SPEAKER_TRACK_VERSION,
                "enabled": False,
                "reason": "no speech segments",
            }
            return segments
        if _segments_are_sidecar_srt_audio_primary(segments):
            self.video_copywriting_speaker_track_meta = {
                "version": SPEAKER_TRACK_VERSION,
                "enabled": False,
                "speaker_track_skipped": True,
                "reason": "sidecar_srt_has_segment_timestamps_only",
                "source": "sidecar_srt_audio_primary",
                "source_segments": len(segments),
                "word_timestamps_required": False,
                "segment_preservation_ratio": 1.0,
            }
            if task_id is None or task_id == self.video_copywriting_task_id:
                self.append_video_copywriting_backend_progress(
                    "声纹轨迹整理",
                    getattr(self, "backend_live_progress_target_ratio", 0.0),
                    f"同名 SRT 主轨无逐词时间戳，已保留片段级对白证据 | 字幕行 {len(segments)}",
                    task_id=task_id,
                    force=True,
                    task_key="speaker-track-sidecar-srt-skip",
                )
            return segments
        if not _segments_have_structured_word_timestamps(segments):
            self.video_copywriting_speaker_track_meta = {
                "version": SPEAKER_TRACK_VERSION,
                "enabled": False,
                "speaker_track_skipped": True,
                "reason": "audio_segments_have_no_word_timestamps",
                "source": "segment_level_audio_transcript",
                "source_segments": len(segments),
                "word_timestamps_required": False,
                "segment_preservation_ratio": 1.0,
            }
            if task_id is None or task_id == self.video_copywriting_task_id:
                self.append_video_copywriting_backend_progress(
                    "声纹轨迹整理",
                    getattr(self, "backend_live_progress_target_ratio", 0.0),
                    f"ASR 只有片段级时间轴，已保留 {len(segments)} 行音频证据并跳过逐词声纹",
                    task_id=task_id,
                    force=True,
                    task_key="speaker-track-segment-level-skip",
                )
            return segments
        if os.environ.get("SHUYING_DISABLE_SPEAKER_TRACKS", "").strip().lower() in {"1", "true", "yes", "on"}:
            raise SpeakerDiarizationContractError(
                "本地说话人分离被禁用，无法生成完整的无桶音频证据。"
            )
        source_path = self._resolve_video_copywriting_speaker_audio_path(audio_path)
        try:
            if self.video_copywriting_speaker_track_engine is None:
                self.video_copywriting_speaker_track_engine = LocalSpeakerDiarizationEngine(
                    cache_dir=modular_paths.runtime_state_dir() / "cache" / "speaker_tracks",
                    ffmpeg_path=get_ffmpeg_path(),
                )
            enriched, meta = self.video_copywriting_speaker_track_engine.annotate_segments(
                segments,
                audio_path=source_path,
            )
        except Exception as error:
            self.video_copywriting_speaker_track_meta = {
                "version": SPEAKER_TRACK_VERSION,
                "enabled": False,
                "reason": str(error)[:160],
            }
            if isinstance(error, SpeakerDiarizationContractError):
                raise
            raise SpeakerDiarizationContractError(
                f"本地说话人分离失败：{str(error)[:180]}"
            ) from error
        self.video_copywriting_speaker_track_meta = meta if isinstance(meta, dict) else {}
        if not self.video_copywriting_speaker_track_meta.get("enabled"):
            raise SpeakerDiarizationContractError("本地说话人分离未返回可用证据。")
        if task_id is None or task_id == self.video_copywriting_task_id:
            speaker_count = int((self.video_copywriting_speaker_track_meta or {}).get("speaker_count", 0) or 0)
            untagged_count = int((self.video_copywriting_speaker_track_meta or {}).get("untagged_segments", 0) or 0)
            mode = str((self.video_copywriting_speaker_track_meta or {}).get("mode") or "")
            self.append_video_copywriting_backend_progress(
                "声纹轨迹整理",
                getattr(self, "backend_live_progress_target_ratio", 0.0),
                f"ASR 说话人轨迹完成 | 稳定声纹 {speaker_count} | 无声纹交集字幕 {untagged_count} | {mode or 'sherpa_onnx'}",
                task_id=task_id,
                force=True,
                task_key="speaker-track",
            )
        return enriched

    def _resolve_video_copywriting_speaker_audio_path(self, audio_path=None):
        explicit = str(audio_path or "").strip()
        if explicit:
            return explicit
        candidate = str(getattr(self, "video_copywriting_current_video_path", "") or "").strip()
        if candidate:
            return candidate
        getter = getattr(getattr(self, "video_copywriting_video_path", None), "get", None)
        if callable(getter):
            candidate = str(getter() or "").strip()
            if candidate:
                return candidate
        for name in ("video_copywriting_active_video_path", "video_copywriting_last_result_video_path"):
            candidate = str(getattr(self, name, "") or "").strip()
            if candidate:
                return candidate
        raise SpeakerDiarizationContractError(
            "缺少本地音频/视频路径，无法执行真实说话人分离。"
        )
