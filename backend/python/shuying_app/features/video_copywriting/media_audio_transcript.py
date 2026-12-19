# -*- coding: utf-8 -*-
"""Video copywriting ASR transcript extraction and parsing helpers."""

from __future__ import annotations

from .media_audio_transcript_config import (
    append_subocr_acceleration_args,
    asr_output_has_content,
    build_subocr_runner_command,
    build_whisper_cpp_transcribe_command,
    cleanup_asr_outputs,
    configure_video_copywriting_media_audio_transcript_dependencies,
    describe_asr_command_backend,
    format_subocr_acceleration_diagnostic,
    get_asr_model_identity,
    get_asr_model_label,
    get_faster_whisper_model_path,
    get_ffmpeg_path,
    get_ffmpeg_worker_threads,
    get_ort_directml_capi_dir,
    get_subocr_dir,
    get_subocr_runner_path,
    get_whisper_cpp_executable,
    get_whisper_model_path,
    is_fast_asr_command,
    is_funasr_command,
)
from .media_audio_transcript_jiying import extract_video_copywriting_audio_transcript_with_jiying_modelapi
from .media_audio_transcript_local import extract_video_copywriting_audio_transcript
from .media_audio_transcript_plain import (
    build_plain_audio_transcript,
    build_video_copywriting_fallback_audio_segments,
)


class VideoCopywritingMediaAudioTranscriptMixin:
    build_video_copywriting_fallback_audio_segments = build_video_copywriting_fallback_audio_segments
    build_plain_audio_transcript = build_plain_audio_transcript
    extract_video_copywriting_audio_transcript_with_jiying_modelapi = extract_video_copywriting_audio_transcript_with_jiying_modelapi
    extract_video_copywriting_audio_transcript = extract_video_copywriting_audio_transcript


__all__ = [
    "VideoCopywritingMediaAudioTranscriptMixin",
    "append_subocr_acceleration_args",
    "asr_output_has_content",
    "build_subocr_runner_command",
    "build_whisper_cpp_transcribe_command",
    "cleanup_asr_outputs",
    "configure_video_copywriting_media_audio_transcript_dependencies",
    "describe_asr_command_backend",
    "format_subocr_acceleration_diagnostic",
    "get_asr_model_identity",
    "get_asr_model_label",
    "get_faster_whisper_model_path",
    "get_ffmpeg_path",
    "get_ffmpeg_worker_threads",
    "get_ort_directml_capi_dir",
    "get_subocr_dir",
    "get_subocr_runner_path",
    "get_whisper_cpp_executable",
    "get_whisper_model_path",
    "is_fast_asr_command",
    "is_funasr_command",
]
