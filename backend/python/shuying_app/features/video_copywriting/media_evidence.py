# -*- coding: utf-8 -*-
"""Video copywriting OCR subtitle, ASR transcript, and media evidence helpers."""

from __future__ import annotations

from pathlib import Path

from shuying_app.features.video_copywriting.media_subtitles import (
    VideoCopywritingMediaSubtitlesMixin,
    configure_video_copywriting_media_subtitles_dependencies,
)
from shuying_app.features.video_copywriting.media_aux_process import (
    VideoCopywritingMediaAuxProcessMixin,
    configure_video_copywriting_media_aux_process_dependencies,
)
from shuying_app.features.video_copywriting.media_audio_transcript import (
    VideoCopywritingMediaAudioTranscriptMixin,
    configure_video_copywriting_media_audio_transcript_dependencies,
)
from shuying_app.features.video_copywriting.media_audio_evidence import (
    VideoCopywritingMediaAudioEvidenceMixin,
    configure_video_copywriting_media_audio_evidence_dependencies,
)
from shuying_app.features.video_copywriting.media_audio_ai_calibration import (
    VideoCopywritingMediaAudioAICalibrationMixin,
    configure_video_copywriting_media_audio_ai_calibration_dependencies,
)
from shuying_app.features.video_copywriting.media_speaker_tracks import (
    VideoCopywritingMediaSpeakerTracksMixin,
    configure_video_copywriting_media_speaker_tracks_dependencies,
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


def configure_video_copywriting_media_evidence_dependencies(**deps):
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
    configure_video_copywriting_media_subtitles_dependencies(**deps)
    configure_video_copywriting_media_aux_process_dependencies(**deps)
    configure_video_copywriting_media_audio_transcript_dependencies(**deps)
    configure_video_copywriting_media_audio_evidence_dependencies(**deps)
    configure_video_copywriting_media_audio_ai_calibration_dependencies(**deps)
    configure_video_copywriting_media_speaker_tracks_dependencies(**deps)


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


class VideoCopywritingMediaEvidenceMixin(
    VideoCopywritingMediaSpeakerTracksMixin,
    VideoCopywritingMediaAudioAICalibrationMixin,
    VideoCopywritingMediaAudioEvidenceMixin,
    VideoCopywritingMediaAudioTranscriptMixin,
    VideoCopywritingMediaAuxProcessMixin,
    VideoCopywritingMediaSubtitlesMixin,
):
    pass
