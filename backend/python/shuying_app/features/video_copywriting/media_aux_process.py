# -*- coding: utf-8 -*-
"""Video copywriting auxiliary process and ASR command fallback helpers."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from shuying_app.services.process_manager import (
    apply_background_limits_to_process_tree,
    build_background_process_env,
    get_background_process_creationflags,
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



def configure_video_copywriting_media_aux_process_dependencies(**deps):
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


def get_asr_command_model(*args, **kwargs):
    return _dep("get_asr_command_model")(*args, **kwargs)


def get_asr_command_device(*args, **kwargs):
    return _dep("get_asr_command_device")(*args, **kwargs)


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



class VideoCopywritingMediaAuxProcessMixin:
    def run_video_copywriting_aux_process(
        self,
        command,
        task_id,
        timeout=None,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=0,
        progress_callback=None,
        progress_interval=1.0,
        env=None,
    ):
        process = subprocess.Popen(
            command,
            stdout=stdout,
            stderr=stderr,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=get_background_process_creationflags(creationflags),
            env=build_background_process_env(env),
        )
        self.register_child_process(process, "全感知辅助进程")
        started_at = time.monotonic()
        last_progress_at = 0.0
        last_limit_scan = 0.0
        try:
            while True:
                if task_id != self.video_copywriting_task_id:
                    self.terminate_process_quietly(process)
                    raise RuntimeError("全感知识别任务已取消。")
                now = time.monotonic()
                if now - last_limit_scan >= 5.0:
                    last_limit_scan = now
                    try:
                        apply_background_limits_to_process_tree(process)
                    except Exception:
                        pass
                if progress_callback and now - last_progress_at >= progress_interval:
                    try:
                        progress_callback(max(now - started_at, 0.0))
                    except Exception:
                        pass
                    last_progress_at = now
                if timeout is not None and now - started_at > timeout:
                    self.terminate_process_quietly(process)
                    raise subprocess.TimeoutExpired(command, timeout)
                try:
                    stdout_data, stderr_data = process.communicate(timeout=0.25)
                    return subprocess.CompletedProcess(command, process.returncode, stdout_data, stderr_data)
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if process.poll() is None:
                self.terminate_process_quietly(process)
            self.unregister_child_process(process)

    def run_asr_transcribe_command_with_fallback(
        self,
        run_command,
        whisper_exe,
        whisper_model,
        wav_path,
        output_base,
        with_timestamps=True,
        before_fallback=None,
        thread_budget=None,
        prefer_gpu=True,
        allow_cpu_fallback=True,
    ):
        command = build_whisper_cpp_transcribe_command(
            whisper_exe,
            whisper_model,
            wav_path,
            output_base,
            with_timestamps=with_timestamps,
            thread_budget=thread_budget,
            prefer_gpu=prefer_gpu,
        )
        active_backend = describe_asr_command_backend(command)
        used_model = (
            get_asr_model_identity(whisper_model)
            if (is_funasr_command(command) or is_fast_asr_command(command))
            else (get_asr_command_model(command) or whisper_model)
        )
        fallback_used = False
        fallback_notified = False
        attempted_commands = set()

        def notify_before_fallback(failed_result):
            nonlocal fallback_notified
            if before_fallback and not fallback_notified:
                before_fallback(failed_result)
                fallback_notified = True

        def log_asr_attempt(current_command, phase="尝试"):
            try:
                self.append_backend_log(f"音频 ASR {phase}：{describe_asr_command_backend(current_command)}")
            except Exception:
                pass

        def execute_asr_attempt(current_command, phase="尝试"):
            command_key = tuple(str(part) for part in (current_command or []))
            if command_key in attempted_commands:
                try:
                    self.append_backend_log(
                        f"音频 ASR 跳过已失败后端：{describe_asr_command_backend(current_command)}",
                        level="WARN",
                    )
                except Exception:
                    pass
                return subprocess.CompletedProcess(
                    current_command,
                    125,
                    "ASR backend command was already attempted for this chunk",
                    "",
                )
            attempted_commands.add(command_key)
            log_asr_attempt(current_command, phase)
            try:
                return run_command(current_command)
            except subprocess.TimeoutExpired as error:
                try:
                    self.append_backend_log(
                        f"音频 ASR {phase}超时，立即切换后端：{describe_asr_command_backend(current_command)}",
                        level="WARN",
                    )
                except Exception:
                    pass
                return subprocess.CompletedProcess(
                    current_command,
                    124,
                    f"ASR attempt timed out after {getattr(error, 'timeout', 0)} seconds",
                    "",
                )

        result = execute_asr_attempt(command)
        if allow_cpu_fallback and is_funasr_command(command) and result.returncode != 0:
            cleanup_asr_outputs(output_base)
            command = build_whisper_cpp_transcribe_command(
                whisper_exe,
                whisper_model,
                wav_path,
                output_base,
                with_timestamps=with_timestamps,
                prefer_funasr=False,
                prefer_fast=True,
                prefer_gpu=True,
                thread_budget=thread_budget,
            )
            active_backend = describe_asr_command_backend(command)
            result = execute_asr_attempt(command, "回退尝试")
            used_model = (
                get_faster_whisper_model_path()
                if is_fast_asr_command(command)
                else (get_asr_command_model(command) or whisper_model)
            )
            fallback_used = True
        if is_fast_asr_command(command) and result.returncode != 0 and allow_cpu_fallback:
            cleanup_asr_outputs(output_base)
            notify_before_fallback(result)
            if get_asr_command_device(command) != "cpu":
                fast_cpu_command = build_whisper_cpp_transcribe_command(
                    whisper_exe,
                    whisper_model,
                    wav_path,
                    output_base,
                    with_timestamps=with_timestamps,
                    prefer_funasr=False,
                    prefer_fast=True,
                    prefer_gpu=False,
                    force_fast_cpu=True,
                    thread_budget=thread_budget,
                )
                if is_fast_asr_command(fast_cpu_command):
                    active_backend = describe_asr_command_backend(fast_cpu_command)
                    result = execute_asr_attempt(fast_cpu_command, "回退尝试")
                    command = fast_cpu_command
                    used_model = get_faster_whisper_model_path()
                    fallback_used = True
            if result.returncode == 0:
                pass
            else:
                cleanup_asr_outputs(output_base)
                fallback_command = build_whisper_cpp_transcribe_command(
                    whisper_exe,
                    whisper_model,
                    wav_path,
                    output_base,
                    with_timestamps=with_timestamps,
                    prefer_funasr=False,
                    prefer_fast=False,
                    prefer_gpu=True,
                    thread_budget=thread_budget,
                )
                command = fallback_command
                active_backend = describe_asr_command_backend(fallback_command)
                result = execute_asr_attempt(fallback_command, "回退尝试")
                used_model = get_asr_command_model(fallback_command) or whisper_model
                fallback_used = True
        if (
            allow_cpu_fallback
            and
            (not is_fast_asr_command(command))
            and result.returncode != 0
            and "-ng" not in [str(part) for part in command]
        ):
            cleanup_asr_outputs(output_base)
            notify_before_fallback(result)
            fast_cpu_command = build_whisper_cpp_transcribe_command(
                whisper_exe,
                whisper_model,
                wav_path,
                output_base,
                with_timestamps=with_timestamps,
                prefer_funasr=False,
                prefer_fast=True,
                prefer_gpu=False,
                force_fast_cpu=True,
                thread_budget=thread_budget,
            )
            if is_fast_asr_command(fast_cpu_command):
                command = fast_cpu_command
                active_backend = describe_asr_command_backend(fast_cpu_command)
                result = execute_asr_attempt(fast_cpu_command, "回退尝试")
                used_model = get_faster_whisper_model_path() or whisper_model
                fallback_used = True
            if result.returncode != 0:
                cleanup_asr_outputs(output_base)
                fallback_command = build_whisper_cpp_transcribe_command(
                    whisper_exe,
                    whisper_model,
                    wav_path,
                    output_base,
                    with_timestamps=with_timestamps,
                    prefer_funasr=False,
                    prefer_fast=False,
                    prefer_gpu=False,
                    thread_budget=thread_budget,
                )
                command = fallback_command
                active_backend = describe_asr_command_backend(fallback_command)
                result = execute_asr_attempt(fallback_command, "最终兼容尝试")
                used_model = get_asr_command_model(fallback_command) or whisper_model
                fallback_used = True
        try:
            self.append_backend_log(f"音频 ASR 后端：{active_backend}")
        except Exception:
            pass
        return result, used_model, fallback_used
