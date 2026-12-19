# -*- coding: utf-8 -*-
"""Dialogue check audio ASR extraction."""

from __future__ import annotations

import concurrent.futures
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from shuying_app.workers.asr_runtime import estimate_asr_expected_seconds, get_asr_model_speed_tier
from shuying_app.workers.media_runtime_asr import (
    build_whisper_cpp_transcribe_command,
    describe_asr_command_backend,
    get_asr_command_model,
    is_fast_asr_command,
    is_funasr_command,
)

_deps = {}
BASE_DIR = Path.cwd()


def _dialogue_env_enabled(name, default=False):
    fallback = "1" if default else "0"
    value = os.environ.get(name, fallback).strip().lower()
    return value in {"1", "true", "yes", "on", "force", "always"}


def _plan_dialogue_asr_command(whisper_exe, whisper_model):
    try:
        command = build_whisper_cpp_transcribe_command(
            whisper_exe,
            whisper_model,
            Path(tempfile.gettempdir()) / "dialogue_audio_probe.wav",
            Path(tempfile.gettempdir()) / "dialogue_audio_probe",
            with_timestamps=True,
        )
        model = get_asr_command_model(command) or whisper_model
        return command, model, describe_asr_command_backend(command)
    except Exception:
        return None, whisper_model, ""


def should_skip_slow_dialogue_audio_asr(command, model_path):
    if _dialogue_env_enabled("SHUYING_DIALOGUE_FORCE_AUDIO_ASR"):
        return False
    parts = [str(part) for part in (command or [])]
    if command and (is_fast_asr_command(parts) or is_funasr_command(parts)):
        return False
    tier = get_asr_model_speed_tier(model_path)
    return tier == "large" and ("-ng" in parts or "--no-gpu" in parts or not command)


def configure_dialogue_workflow_audio_asr_dependencies(**deps):
    global BASE_DIR
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"dialogue check workflow dependency not configured: {name}")
    return value


def append_subocr_acceleration_args(*args, **kwargs):
    return _dep("append_subocr_acceleration_args")(*args, **kwargs)


def build_subocr_runner_command(*args, **kwargs):
    return _dep("build_subocr_runner_command")(*args, **kwargs)


def format_subocr_acceleration_diagnostic(*args, **kwargs):
    return _dep("format_subocr_acceleration_diagnostic")(*args, **kwargs)


def get_asr_model_identity(*args, **kwargs):
    return _dep("get_asr_model_identity")(*args, **kwargs)


def get_asr_model_label(*args, **kwargs):
    return _dep("get_asr_model_label")(*args, **kwargs)


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_ffmpeg_worker_threads(*args, **kwargs):
    return _dep("get_ffmpeg_worker_threads")(*args, **kwargs)


def get_subocr_dir(*args, **kwargs):
    return _dep("get_subocr_dir")(*args, **kwargs)


def get_subocr_runner_path(*args, **kwargs):
    return _dep("get_subocr_runner_path")(*args, **kwargs)


def get_whisper_cpp_executable(*args, **kwargs):
    return _dep("get_whisper_cpp_executable")(*args, **kwargs)


def get_whisper_model_path(*args, **kwargs):
    return _dep("get_whisper_model_path")(*args, **kwargs)


class DialogueCheckWorkflowAudioAsrMixin:
    def extract_dialogue_audio_transcript(self, video_path, task_id=None):
        whisper_exe = get_whisper_cpp_executable()
        whisper_model = get_whisper_model_path()
        ffmpeg = get_ffmpeg_path()
        if self.is_dialogue_task_cancelled(task_id):
            raise RuntimeError("用户已终止核对。")
        if self.is_dialogue_audio_asr_aborted(task_id):
            return "", {"enabled": False, "status": "音频 ASR 较慢，已跳过音频转写，直接用 OCR/TXT 核对", "skipped": True}
        if not whisper_exe or not whisper_model:
            return "", {"enabled": False, "status": "未配置 Whisper 语音识别资源"}
        if not ffmpeg:
            return "", {"enabled": False, "status": "未找到 ffmpeg，无法提取音频"}

        duration = max(float(self.probe_video_copywriting_duration(video_path) or 0.0), 0.0)
        asr_model = get_asr_model_identity(whisper_model)
        asr_model_name = get_asr_model_label(asr_model)
        cached = self.load_video_copywriting_audio_cache(video_path, duration, asr_model)
        if cached:
            segments, _cached_info, _cache_path = cached
            transcript = self.build_plain_audio_transcript(segments)
            line_count = len(self.clean_subtitle_lines(transcript))
            if transcript:
                return transcript, {
                    "enabled": True,
                    "status": f"已启用 Whisper 音频转写（缓存：{asr_model_name}），共 {line_count} 行",
                    "line_count": line_count,
                    "model": asr_model_name,
                    "cache": True,
                    "segments": segments[:2000],
                }

        planned_command, planned_model, planned_backend = _plan_dialogue_asr_command(whisper_exe, whisper_model)
        if should_skip_slow_dialogue_audio_asr(planned_command, planned_model):
            planned_model_name = get_asr_model_label(planned_model)
            status = f"音频 ASR 检测到本地大模型较慢（{planned_model_name}），已跳过音频转写，直接用 OCR/TXT 核对"
            try:
                self.append_backend_log(f"对白核对跳过慢速音频 ASR：{planned_backend or planned_model_name}", level="WARN")
            except Exception:
                pass
            return "", {
                "enabled": False,
                "status": status,
                "model": planned_model_name,
                "backend": planned_backend,
                "skipped": True,
            }

        self.after(
            0,
            lambda task_id=task_id: None
            if self.is_dialogue_task_cancelled(task_id) or self.is_dialogue_audio_asr_aborted(task_id)
            else (
                self.set_dialogue_status("正在听取视频音频，补充语音证据", "#ffd863"),
                self.set_dialogue_task_step(2, "音频转写", "正在提取音频并识别对白证据。"),
                self.set_dialogue_progress(0.64, "音频转写", indeterminate=True, running=True),
            ),
        )

        audio_dir = Path(tempfile.gettempdir()) / "cineflow_dialogue_audio"
        audio_dir.mkdir(exist_ok=True)
        stem = f"dialogue_audio_{int(time.time() * 1000)}_{os.getpid()}"
        wav_path = audio_dir / f"{stem}.wav"
        output_base = audio_dir / f"{stem}_whisper"
        output_srt = output_base.with_suffix(".srt")
        output_txt = output_base.with_suffix(".txt")
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        extract_expected = max(8.0, min(240.0, duration / 25.0 if duration else 20.0))
        whisper_expected = estimate_asr_expected_seconds(duration, asr_model)

        def publish_dialogue_audio_progress(label, elapsed, base, span, expected):
            raw_ratio = max(0.0, float(elapsed or 0.0) / max(float(expected or 1.0), 1.0))
            local_ratio = max(0.0, min(raw_ratio, 0.95))
            ratio = base + span * local_ratio
            percent = int(local_ratio * 100)
            detail = f"{label} {percent}% · {asr_model_name}"
            if raw_ratio >= 0.95:
                detail = f"{label} {percent}% · 仍在处理 · {asr_model_name}"
            self.after(
                0,
                lambda detail=detail, ratio=ratio, task_id=task_id: None
                if self.is_dialogue_task_cancelled(task_id) or self.is_dialogue_audio_asr_aborted(task_id)
                else (
                    self.set_dialogue_status(detail, "#ffd863"),
                    self.set_dialogue_task_step(2, "音频转写", detail),
                    self.set_dialogue_progress(ratio, "音频转写", running=True),
                ),
            )

        try:
            if self.is_dialogue_audio_asr_aborted(task_id):
                return "", {"enabled": False, "status": "音频 ASR 较慢，已跳过音频转写，直接用 OCR/TXT 核对", "skipped": True}
            audio_result = self.run_dialogue_cancellable_command(
                [
                    str(ffmpeg),
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-threads",
                    str(get_ffmpeg_worker_threads()),
                    "-i",
                    video_path,
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    str(wav_path),
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
                timeout=max(180, min(3600, duration * 0.45 + 180 if duration else 300)),
                progress_callback=lambda elapsed: publish_dialogue_audio_progress("正在提取音频", elapsed, 0.64, 0.02, extract_expected),
                task_id=task_id,
            )
            if self.is_dialogue_task_cancelled(task_id):
                raise RuntimeError("用户已终止核对。")
            if self.is_dialogue_audio_asr_aborted(task_id):
                return "", {"enabled": False, "status": "音频 ASR 较慢，已跳过音频转写，直接用 OCR/TXT 核对", "skipped": True}
            if audio_result.returncode != 0 or not wav_path.exists() or wav_path.stat().st_size <= 0:
                return "", {"enabled": False, "status": "音频提取失败"}

            def run_dialogue_asr(command):
                nonlocal asr_model, asr_model_name, whisper_expected
                command_model = get_asr_command_model(command) or asr_model
                asr_model = command_model
                asr_model_name = get_asr_model_label(command_model)
                whisper_expected = estimate_asr_expected_seconds(duration, command_model, describe_asr_command_backend(command))
                return self.run_dialogue_cancellable_command(
                    command,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    creationflags=creationflags,
                    timeout=max(900, min(21600, duration * 3.0 + 900 if duration else 3600)),
                    progress_callback=lambda elapsed: publish_dialogue_audio_progress("正在转写音频对白", elapsed, 0.66, 0.06, whisper_expected),
                    progress_interval=2.0,
                    task_id=task_id,
                )

            command = build_whisper_cpp_transcribe_command(
                whisper_exe,
                whisper_model,
                wav_path,
                output_base,
                with_timestamps=True,
            )
            result = run_dialogue_asr(command)
            asr_model = get_asr_command_model(command) or whisper_model
            asr_model_name = get_asr_model_label(asr_model)
            if self.is_dialogue_task_cancelled(task_id):
                raise RuntimeError("用户已终止核对。")
            transcript = ""
            srt_text = output_srt.read_text(encoding="utf-8", errors="replace") if output_srt.exists() else ""
            segments = self.parse_video_copywriting_srt_segments(srt_text)
            if segments:
                transcript = self.build_plain_audio_transcript(segments)
            else:
                if output_txt.exists():
                    transcript = output_txt.read_text(encoding="utf-8", errors="replace").strip()
                if transcript:
                    transcript = "\n".join(self.clean_subtitle_lines(transcript))
            if not transcript:
                transcript = self.clean_whisper_stdout(result.stdout)
            if result.returncode != 0 and not transcript:
                return "", {"enabled": False, "status": "Whisper 转写失败"}
            if segments:
                self.save_video_copywriting_audio_cache(
                    video_path,
                    duration,
                    asr_model,
                    segments,
                    {"enabled": True, "status": f"已启用 Whisper 音频转写，共 {len(segments)} 行", "line_count": len(segments)},
                )
            line_count = len(self.clean_subtitle_lines(transcript))
            return transcript, {
                "enabled": True,
                "status": f"已启用 Whisper 音频转写（{asr_model_name}），共 {line_count} 行",
                "line_count": line_count,
                "model": asr_model_name,
                "segments": segments[:2000],
            }
        except subprocess.TimeoutExpired:
            return "", {"enabled": False, "status": "Whisper 音频转写超时"}
        except RuntimeError as error:
            if self.is_dialogue_task_cancelled(task_id) or str(error) == "用户已终止核对。":
                raise
            if self.is_dialogue_audio_asr_aborted(task_id) or str(error) == "音频 ASR 已跳过。":
                return "", {"enabled": False, "status": "音频 ASR 较慢，已跳过音频转写，直接用 OCR/TXT 核对", "skipped": True}
            return "", {"enabled": False, "status": f"Whisper 音频转写失败：{error}"}
        except Exception as error:
            return "", {"enabled": False, "status": f"Whisper 音频转写失败：{error}"}
        finally:
            for path in (wav_path, output_srt, output_txt):
                try:
                    if path.exists():
                        path.unlink()
                except OSError:
                    pass

    def clean_whisper_stdout(self, text):
        lines = []
        for raw in str(text or "").splitlines():
            line = raw.strip()
            if not line:
                continue
            if line.startswith("whisper_") or line.startswith("main:") or line.startswith("system_info:"):
                continue
            if re.match(r"^\[?\d{2}:\d{2}:\d{2}", line):
                line = re.sub(r"^\[?[\d:.,\s\-\>]+\]?\s*", "", line).strip()
            if line:
                lines.append(line)
        return "\n".join(lines).strip()
