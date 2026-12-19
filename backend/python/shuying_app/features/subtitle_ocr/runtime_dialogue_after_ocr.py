# -*- coding: utf-8 -*-
"""Subtitle OCR automatic dialogue marking after extraction."""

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



def configure_subtitle_runtime_dialogue_after_ocr_dependencies(**deps):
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


def _local_asr_fallback_enabled():
    value = os.environ.get("SHUYING_SUBTITLE_LOCAL_ASR_FALLBACK")
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "on"}



class SubtitleRuntimeDialogueAfterOcrMixin:
    def should_start_auto_dialogue_after_ocr(self):
        requested = bool(
            getattr(self, "current_ocr_dialogue_marking_requested", False)
            or getattr(self, "current_ocr_auto_dialogue", False)
        )
        if not requested or getattr(self, "current_ocr_mode", "") == "anchors":
            return False
        if getattr(self, "current_ocr_from_batch", False):
            return bool(getattr(self, "batch_dialogue_export_enabled", False))
        return True

    def start_subtitle_auto_dialogue_after_ocr(self, text, ocr_output_path):
        selected_model, message = self.validate_subtitle_dialogue_export_ai_config()
        if message:
            self.current_ocr_auto_dialogue = False
            self.current_ocr_dialogue_marking_requested = False
            self.set_subtitle_ocr_status(f"OCR 已完成，但对白标注未启动：{message}", 1.0, failed=True)
            self.show_batch_progress_card(running=False)
            return
        path = self.get_auto_dialogue_marked_output_path(ocr_output_path)
        self.current_ocr_auto_dialogue = True
        self.subtitle_dialogue_export_running = True
        self.subtitle_dialogue_export_generation += 1
        generation = self.subtitle_dialogue_export_generation
        self.set_subtitle_dialogue_export_button_state(True)
        if hasattr(self, "batch_stop_row") and self.batch_stop_row.winfo_exists():
            self.batch_stop_row.grid()
        self.show_batch_progress_card(running=True)
        self.set_subtitle_stage_progress("AI 正在准备对白标注", 0.88, status_text="准备标注")
        threading.Thread(
            target=self._subtitle_auto_dialogue_after_ocr_worker,
            args=(generation, text, selected_model, path, self.current_ocr_video or self.video_path.get()),
            daemon=True,
        ).start()

    def get_auto_dialogue_marked_output_path(self, ocr_output_path):
        output_dir = BASE_DIR / "ocr_results"
        output_dir.mkdir(exist_ok=True)
        source_name = Path(self.current_ocr_video or self.video_path.get() or ocr_output_path or "字幕").stem or "字幕"
        safe_name = re.sub(r'[\\/:*?"<>|]', "", source_name).strip() or "字幕"
        timestamp = time.strftime("%Y%m%d-%H%M%S")
        output_path = output_dir / f"{safe_name}-对白标注-{timestamp}.txt"
        suffix = 2
        while output_path.exists():
            output_path = output_dir / f"{safe_name}-对白标注-{timestamp}-{suffix}.txt"
            suffix += 1
        return output_path

    def _subtitle_auto_dialogue_after_ocr_worker(self, generation, text, selected_model, path, source_path=None):
        result_text = ""
        error = None
        lines = []
        audio_text = ""
        audio_info = {"enabled": False, "status": "未启用音频 ASR 对照"}
        role_context = None
        try:
            if self.subtitle_cancel_requested or generation != self.subtitle_dialogue_export_generation:
                return
            lines = [self.clean_subtitle_ocr_text(line) for line in str(text or "").splitlines()]
            lines = [line for line in lines if line]
            if _local_asr_fallback_enabled():
                with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
                    audio_future = executor.submit(self.extract_subtitle_audio_transcript, source_path)
                    role_future = executor.submit(
                        self.build_subtitle_dialogue_role_context_for_lines,
                        selected_model,
                        lines,
                        source_path,
                    )
                    try:
                        audio_text, audio_info = audio_future.result()
                    except Exception as audio_error:
                        audio_text, audio_info = "", {"enabled": False, "status": f"音频 ASR 失败，已仅用 OCR 标注：{audio_error}"}
                    if self.subtitle_cancel_requested or generation != self.subtitle_dialogue_export_generation:
                        return
                    try:
                        role_context = role_future.result()
                    except Exception:
                        role_context = None
            else:
                if getattr(self, "subtitle_audio_fusion_result_active", False):
                    audio_text = text
                    audio_info = {
                        "enabled": True,
                        "status": "已使用大模型原声定稿作为音频核对证据",
                    }
                else:
                    audio_text = ""
                    audio_info = {"enabled": False, "status": "未取得原声定稿证据，仅使用 OCR 证据标注"}
                self.append_backend_log("字幕自动对白标注跳过本地 ASR，避免走慢速 Whisper 转写。")
                try:
                    role_context = self.build_subtitle_dialogue_role_context_for_lines(selected_model, lines, source_path)
                except Exception:
                    role_context = None
            if self.subtitle_cancel_requested or generation != self.subtitle_dialogue_export_generation:
                return
            result_text = self.build_subtitle_dialogue_marked_text(
                text,
                selected_model,
                source_path=source_path,
                audio_text=audio_text,
                audio_info=audio_info,
                role_context=role_context,
            )
            if self.subtitle_cancel_requested or generation != self.subtitle_dialogue_export_generation:
                return
            with open(path, "w", encoding="utf-8") as file:
                file.write(result_text)
        except Exception as caught:
            error = str(caught)
            self.append_backend_log(
                f"自动对白标注异常，已停止本地猜标以保护准确度：{redact_ai_secret(error)[:180]}",
                level="WARN",
            )
        try:
            self.after(0, lambda: self.finish_subtitle_auto_dialogue_after_ocr(generation, path, result_text, error))
        except tk.TclError:
            pass

    def finish_subtitle_auto_dialogue_after_ocr(
        self,
        generation,
        path,
        result_text="",
        error=None,
        preserve_audio_text=False,
    ):
        if generation != self.subtitle_dialogue_export_generation:
            return
        self.subtitle_dialogue_export_running = False
        self.current_ocr_auto_dialogue = False
        self.current_ocr_dialogue_marking_requested = False
        self.set_subtitle_dialogue_export_button_state(False)
        if error or not str(result_text or "").strip():
            message = error or "AI 没有返回可用的对白标注内容"
            self.set_subtitle_ocr_status(f"对白标注失败：{message}", 1.0, failed=True)
            if self.current_ocr_from_batch:
                source = str(self.current_ocr_video or self.video_path.get() or "")
                if source:
                    self.batch_task_status[source] = "标注失败"
                    self.render_batch_table()
                if self.start_next_batch_extract_if_ready():
                    return
                self.batch_dialogue_export_enabled = False
            self.show_batch_progress_card(running=False)
            return
        result_text = self.normalize_dialogue_marker_format(result_text)
        self.subtitle_segments = self.apply_dialogue_marked_text_to_subtitle_segments(
            self.subtitle_segments,
            result_text,
            preserve_audio_text=preserve_audio_text,
        )
        self.load_subtitle_text(str(path), result_text, preserve_audio_text=preserve_audio_text)
        self.refresh_subtitle_list()
        self.current_ocr_output_path = str(path)
        self.subtitle_dialogue_marked_text = result_text
        self.subtitle_dialogue_marked_path = str(path)
        self.subtitle_dialogue_marked_source = str(self.current_ocr_video or self.video_path.get() or "")
        self.add_ocr_history_entry(self.current_ocr_video or self.video_path.get(), path, result_text)
        if self.current_ocr_from_batch:
            self.append_backend_log(f"批量对白已独立导出：{self.current_ocr_video or self.video_path.get()} -> {path}")
        if self.current_ocr_from_batch:
            source = str(self.current_ocr_video or self.video_path.get() or "")
            if source:
                self.batch_task_status[source] = "已标注"
                self.render_batch_table()
        source_video = str(self.current_ocr_video or self.video_path.get() or "")
        self.learn_style_memory_from_subtitles(
            "视频提取字幕+对白标注",
            result_text,
            context={"movie_name": Path(source_video).stem if source_video else ""},
        )
        self.refresh_style_memory_count()
        self.subtitle_progress_ratio = 1.0
        self.subtitle_progress_target_ratio = 1.0
        self.subtitle_progress_cap_ratio = 1.0
        self.update_subtitle_progress_percent_label()
        self.set_subtitle_ocr_status(f"字幕识别和对白标注已完成：{path}", 1.0)
        if self.current_ocr_from_batch:
            if self.start_next_batch_extract_if_ready():
                return
            self.batch_dialogue_export_enabled = False
        self.show_batch_progress_card(running=False)
        self.update_batch_progress_card(running=False, status_text="已标注")
        self.notify_subtitle_dialogue_marking_complete()

    def notify_subtitle_dialogue_marking_complete(self):
        if self.current_ocr_mode != "pipeline" or self.batch_queue or self.subtitle_completion_notified:
            return
        self.subtitle_completion_notified = True
        total = len(self.get_subtitle_display_items())
        messagebox.showinfo("完成", f"字幕识别和对白标注已完成，共 {total} 条。")
