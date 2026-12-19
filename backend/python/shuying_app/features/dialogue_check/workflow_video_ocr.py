# -*- coding: utf-8 -*-
"""Dialogue check video OCR extraction."""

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

from shuying_app.features.subtitle_ocr.runtime_ocr_compat import (
    append_subocr_backend_arg,
    normalize_subocr_backend,
)

_deps = {}
BASE_DIR = Path.cwd()


def configure_dialogue_workflow_video_ocr_dependencies(**deps):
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


def default_subocr_backend():
    value = (os.environ.get("SHUYING_SUBOCR_BACKEND", "").strip().lower() or "auto")
    if value in {"auto", "directml", "dml", "gpu"}:
        return "auto"
    return "cpu"


class DialogueCheckWorkflowVideoOcrMixin:
    def extract_dialogue_video_subtitles(self, video_path, subocr_dir, task_id=None):
        return self._extract_dialogue_video_subtitles_attempt(
            video_path,
            subocr_dir,
            task_id=task_id,
            backend=default_subocr_backend(),
        )

    def _extract_dialogue_video_subtitles_attempt(
        self,
        video_path,
        subocr_dir,
        task_id=None,
        backend="auto",
        omit_backend_arg=False,
    ):
        lines = []
        segments = []
        done_text = ""
        error_payload = {}
        output_tail = []
        command = build_subocr_runner_command() + [
            "--video",
            video_path,
            "--subocr-dir",
            subocr_dir,
            "--mode",
            "pipeline",
        ]
        backend = normalize_subocr_backend(backend)
        append_subocr_backend_arg(command, backend, omit_backend_arg=omit_backend_arg)
        append_subocr_acceleration_args(command)
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        process = subprocess.Popen(
            command,
            cwd=str(BASE_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=creationflags,
        )
        self.register_child_process(process, "字幕核对视频字幕识别")
        self.dialogue_ocr_process = process
        try:
            if process.stdout:
                for raw in process.stdout:
                    clean_raw = str(raw or "").strip()
                    if clean_raw:
                        output_tail.append(clean_raw)
                        if len(output_tail) > 60:
                            del output_tail[: len(output_tail) - 60]
                    if self.is_dialogue_task_cancelled(task_id):
                        self.terminate_dialogue_process(process)
                        raise RuntimeError("用户已终止核对。")
                    payload = self.parse_subocr_payload(raw)
                    event = payload.get("event")
                    if event == "diagnostic":
                        diagnostic_text = format_subocr_acceleration_diagnostic(payload)
                        self.append_backend_log(diagnostic_text)
                        self.after(
                            0,
                            lambda text=diagnostic_text, task_id=task_id: None
                            if self.is_dialogue_task_cancelled(task_id)
                            else self.set_dialogue_task_step(1, "读取视频字幕", text.replace("OCR 硬件自检：", "")),
                        )
                    elif event == "progress":
                        percent = max(0.0, min(float(payload.get("percent", 0.0)), 1.0))
                        speed = float(payload.get("speed_up", 0.0))
                        status = f"正在从视频读取字幕 {int(percent * 100)}%"
                        if speed > 0:
                            status += f" · {speed:.1f}x"
                        progress_ratio = 0.06 + percent * 0.56
                        self.after(
                            0,
                            lambda text=status, ratio=progress_ratio, task_id=task_id: None
                            if self.is_dialogue_task_cancelled(task_id)
                            else (
                                self.set_dialogue_status(text, "#ffd863"),
                                self.set_dialogue_task_step(1, "读取视频字幕", text),
                                self.set_dialogue_progress(ratio, text, running=True),
                            ),
                        )
                    elif event == "subtitle":
                        subtitle = payload.get("subtitle")
                        if subtitle:
                            subtitle = self.normalize_subtitle_segment(subtitle)
                            if subtitle.get("texts"):
                                segments.append(subtitle)
                        for line in payload.get("lines", []):
                            line = self.clean_subtitle_payload_line(line)
                            if line and line not in lines:
                                lines.append(line)
                    elif event == "done":
                        done_text = str(payload.get("text", "") or "").strip()
                    elif event == "error":
                        error_payload = dict(payload or {})

            return_code = process.wait()
            if self.is_dialogue_task_cancelled(task_id):
                raise RuntimeError("用户已终止核对。")
            if error_payload:
                error = RuntimeError(error_payload.get("message", "OCR 识别失败"))
                error.subocr_payload = {
                    **error_payload,
                    "backend": backend,
                    "backend_arg_omitted": bool(omit_backend_arg),
                    "output_tail": output_tail,
                }
                error.subocr_retryable = bool(error_payload.get("retryable") and backend == "auto")
                raise error
            if return_code != 0:
                unsigned_code = int(return_code) & 0xFFFFFFFF
                tail_text = ""
                for raw in reversed(output_tail):
                    payload = self.parse_subocr_payload(raw)
                    if payload.get("event") in {"progress", "diagnostic", "subtitle"}:
                        continue
                    tail_text = str(payload.get("message") or raw or "").strip()
                    if tail_text:
                        break
                message = f"OCR 原生进程异常退出（错误码 0x{unsigned_code:08X}）"
                if tail_text:
                    message += f"：{tail_text}"
                error = RuntimeError(message)
                error.subocr_payload = {
                    "returncode": return_code,
                    "backend": backend,
                    "backend_arg_omitted": bool(omit_backend_arg),
                    "output_tail": output_tail,
                }
                error.subocr_retryable = backend == "auto"
                raise error
        finally:
            if self.dialogue_ocr_process is process:
                self.dialogue_ocr_process = None
            self.unregister_child_process(process)

        fallback = done_text or "\n".join(lines)
        text = self.build_plain_subtitle_text(segments, fallback)
        return text, {
            "video_line_count": len(self.clean_subtitle_lines(text)),
            "raw_ocr_line_count": len(lines),
            "segment_count": len(segments),
        }

    def parse_subocr_payload(self, raw):
        raw = str(raw or "").strip()
        if not raw:
            return {"event": "log", "message": ""}
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"event": "log", "message": raw}
