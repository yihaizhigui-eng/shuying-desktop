# -*- coding: utf-8 -*-
"""Subtitle OCR batch continuation and process exit watchers."""

from __future__ import annotations

import concurrent.futures
import json
import math
import os
import queue
import re
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

_deps = {}
BASE_DIR = Path.cwd()
WHISPER_CHINESE_PROMPT = ""



def configure_subtitle_runtime_batch_dependencies(**deps):
    global BASE_DIR, WHISPER_CHINESE_PROMPT
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    WHISPER_CHINESE_PROMPT = deps.get("WHISPER_CHINESE_PROMPT", WHISPER_CHINESE_PROMPT)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle OCR runtime dependency not configured: {name}")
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


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)



class SubtitleRuntimeBatchMixin:
    def start_next_batch_extract_if_ready(self):
        if not getattr(self, "batch_queue", None):
            return False
        if getattr(self, "subtitle_cancel_requested", False) or getattr(self, "subtitle_ocr_failed", False):
            return False
        process = getattr(self, "subtitle_ocr_process", None)
        if process is not None:
            try:
                if process.poll() is None:
                    return False
            except Exception:
                return False
            self.subtitle_ocr_process = None
        blockers = []
        if getattr(self, "subtitle_auto_correction_running", False):
            blockers.append("原声定稿中")
        if getattr(self, "subtitle_dialogue_export_running", False):
            blockers.append("对白标注中")
        if getattr(self, "current_ocr_auto_dialogue", False):
            blockers.append("等待自动对白标注")
        if getattr(self, "current_ocr_dialogue_marking_requested", False):
            blockers.append("等待对白标注请求")
        if blockers:
            marker = "|".join(blockers)
            if marker != getattr(self, "_last_batch_continue_blocker_log", ""):
                self._last_batch_continue_blocker_log = marker
                self.append_backend_log(f"批量提取暂未进入下一条：{marker}")
            return False
        self._last_batch_continue_blocker_log = ""
        while self.batch_queue:
            self.batch_index += 1
            next_video = self.batch_queue.pop(0)
            if not Path(next_video).exists():
                self.batch_task_status[next_video] = "文件不存在"
                self.append_backend_log(f"批量提取跳过不存在的视频：{next_video}", level="WARN")
                continue
            self.batch_task_status[next_video] = "处理中"
            self.render_batch_table()
            self.append_backend_log(f"批量提取继续：{self.batch_index}/{self.batch_total} {next_video}")
            self.prepare_subtitle_batch_video_display(next_video)
            try:
                started = self.start_subocr_direct(
                    video_path=next_video,
                    from_batch=True,
                    auto_dialogue=bool(getattr(self, "batch_dialogue_export_enabled", False)),
                )
            except Exception as error:
                self.batch_task_status[next_video] = "启动失败"
                self.append_backend_log(f"批量提取启动下一条失败：{error}", level="ERROR")
                self.render_batch_table()
                continue
            if started:
                return True
            self.batch_task_status[next_video] = "启动失败"
            self.append_backend_log(f"批量提取启动下一条失败：{next_video}", level="ERROR")
            self.render_batch_table()
        self.render_batch_table()
        return False

    def cancel_batch_ocr_exit_watch(self):
        job = getattr(self, "batch_ocr_exit_watch_job", None)
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:
                pass
        self.batch_ocr_exit_watch_job = None

    def watch_batch_ocr_exit_and_continue(self):
        self.batch_ocr_exit_watch_job = None
        if not getattr(self, "batch_waiting_for_ocr_exit", False):
            return
        process = getattr(self, "subtitle_ocr_process", None)
        if process is not None:
            try:
                if process.poll() is None:
                    self.batch_ocr_exit_watch_job = self.after(200, self.watch_batch_ocr_exit_and_continue)
                    return
            except Exception:
                self.batch_ocr_exit_watch_job = self.after(200, self.watch_batch_ocr_exit_and_continue)
                return
        self.subtitle_ocr_process = None
        self.batch_waiting_for_ocr_exit = False
        if not self.subtitle_ocr_failed:
            if self.start_next_batch_extract_if_ready():
                return
        self.show_batch_progress_card(running=False)
