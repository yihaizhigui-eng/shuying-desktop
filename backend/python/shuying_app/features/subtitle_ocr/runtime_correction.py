# -*- coding: utf-8 -*-
"""Subtitle OCR automatic text correction helpers."""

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



def configure_subtitle_runtime_correction_dependencies(**deps):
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



class SubtitleRuntimeCorrectionMixin:
    def finish_subocr_text(self, text, message):
        self.cancel_subtitle_list_refresh()
        self.subtitle_segments = self.apply_local_subtitle_segment_repairs(self.subtitle_segments)
        text = self.build_plain_subtitle_text(self.subtitle_segments, text)
        text = self.apply_local_subtitle_text_repairs(text)
        correction_model = self.get_subtitle_audio_fusion_model()
        video_path = str(self.current_ocr_video or self.video_path.get() or "").strip()
        can_listen = bool(
            correction_model
            and text.strip()
            and self.subtitle_segments
            and video_path
            and Path(video_path).exists()
            and self.is_subtitle_audio_fusion_enabled()
        )
        if not can_listen:
            reasons = []
            if not self.is_subtitle_audio_fusion_enabled():
                reasons.append("原声定稿开关已关闭")
            if not correction_model:
                reasons.append("当前 AI 路由没有可用于音频输入的模型")
            if not text.strip():
                reasons.append("OCR 文本为空")
            if not self.subtitle_segments:
                reasons.append("没有可校准的时间轴字幕段")
            if not video_path:
                reasons.append("视频路径为空")
            elif not Path(video_path).exists():
                reasons.append("视频文件不存在")
            try:
                self.append_backend_log(
                    "字幕原声定稿未启动：" + "；".join(reasons or ["条件未满足"]),
                    level="WARN",
                )
            except Exception:
                pass
        if can_listen:
            self.subtitle_auto_correction_generation += 1
            generation = self.subtitle_auto_correction_generation
            self.subtitle_auto_correction_running = True
            segments_snapshot = json.loads(json.dumps(self.subtitle_segments, ensure_ascii=False))
            mark_dialogue = self.should_start_auto_dialogue_after_ocr()
            dialogue_generation = None
            if mark_dialogue:
                self.subtitle_dialogue_export_running = True
                self.subtitle_dialogue_export_generation += 1
                dialogue_generation = self.subtitle_dialogue_export_generation
                self.set_subtitle_dialogue_export_button_state(True)
                if hasattr(self, "batch_stop_row") and self.batch_stop_row.winfo_exists():
                    self.batch_stop_row.grid()
            self.set_subtitle_stage_progress("大模型正在听原声定稿", 0.80, status_text="原声定稿中")
            threading.Thread(
                target=self._subtitle_audio_fusion_worker,
                args=(
                    generation,
                    text,
                    segments_snapshot,
                    message,
                    correction_model,
                    video_path,
                    mark_dialogue,
                    dialogue_generation,
                ),
                daemon=True,
            ).start()
            return
        self.finish_subocr_text_after_correction(text, self.subtitle_segments, message)

    def _subtitle_audio_fusion_worker(
        self,
        generation,
        text,
        segments,
        message,
        correction_model,
        video_path,
        mark_dialogue,
        dialogue_generation,
    ):
        corrected_text = text
        corrected_segments = segments
        marked_text = text
        stats = {"groups": 0, "failed_groups": 0, "failed_slots": 0}
        try:
            corrected_text, corrected_segments, marked_text, stats = self.fuse_subtitle_segments_with_audio(
                video_path,
                segments,
                correction_model,
                mark_dialogue=mark_dialogue,
                generation=generation,
            )
            if self.is_subtitle_task_cancelled(generation):
                return
            corrected_text = corrected_text or text
            marked_text = marked_text or corrected_text
        except Exception as error:
            self.append_backend_log(
                f"字幕原声定稿异常，未确认的字幕保留 OCR 原文：{redact_ai_secret(str(error))[:260]}",
                level="WARN",
            )
            corrected_text = text
            corrected_segments = segments
            marked_text = text
            stats = {
                "groups": 0,
                "failed_groups": 1,
                "failed_slots": len(self.clean_subtitle_lines(text)),
                "errors": [redact_ai_secret(str(error))[:260]],
            }
        try:
            self.after(
                0,
                lambda: self.finish_subtitle_audio_fusion(
                    generation,
                    corrected_text,
                    corrected_segments,
                    marked_text,
                    message,
                    mark_dialogue,
                    dialogue_generation,
                    stats,
                ),
            )
        except tk.TclError:
            pass

    def is_subtitle_task_cancelled(self, generation=None):
        if getattr(self, "subtitle_cancel_requested", False):
            return True
        if generation is not None:
            return generation != getattr(self, "subtitle_auto_correction_generation", generation)
        return False

    def subtitle_text_has_dialogue_role_markers(self, text):
        return bool(self.get_subtitle_dialogue_marker_quality(text).get("marked_count", 0))

    def get_subtitle_dialogue_marker_quality(self, text):
        marker = getattr(self, "is_subtitle_dialogue_marked_line", None)
        likely_checker = getattr(self, "is_likely_original_dialogue_line", None)
        lines = []
        marked_count = 0
        likely_unmarked = []
        for raw_line in str(text or "").splitlines():
            line = str(raw_line or "").strip()
            if not line:
                continue
            lines.append(line)
            is_marked = False
            if callable(marker):
                try:
                    if marker(line):
                        is_marked = True
                except Exception:
                    pass
            elif re.match(r"^\[[^\]\n]{1,40}\]\s*\S+", line):
                is_marked = True
            if is_marked:
                marked_count += 1
                continue
            likely = False
            if callable(likely_checker):
                try:
                    likely = bool(likely_checker(line, aggressive=True))
                except Exception:
                    likely = False
            elif re.search(r"[?？]$|^(你|我|咱|俺|我们|你们|是不是|怎么|为什么|谁|别|不要|喂|哎|诶)", line):
                likely = True
            if likely:
                likely_unmarked.append(line)
        return {
            "line_count": len(lines),
            "marked_count": marked_count,
            "coverage": (marked_count / max(len(lines), 1)) if lines else 0.0,
            "likely_unmarked_count": len(likely_unmarked),
            "likely_unmarked_samples": likely_unmarked[:5],
        }

    def should_accept_subtitle_audio_dialogue_marking(self, marked_text):
        quality = self.get_subtitle_dialogue_marker_quality(marked_text)
        line_count = int(quality.get("line_count", 0) or 0)
        marked_count = int(quality.get("marked_count", 0) or 0)
        likely_unmarked = int(quality.get("likely_unmarked_count", 0) or 0)
        coverage = float(quality.get("coverage", 0.0) or 0.0)
        enough_coverage = line_count < 12 or coverage >= 0.45
        accepted = bool(marked_count > 0 and likely_unmarked <= 0 and enough_coverage)
        return accepted, quality

    def finish_subtitle_audio_fusion(
        self,
        generation,
        text,
        segments,
        marked_text,
        message,
        mark_dialogue,
        dialogue_generation,
        stats,
    ):
        if generation != getattr(self, "subtitle_auto_correction_generation", 0):
            return
        self.subtitle_auto_correction_running = False
        failed_slots = int((stats or {}).get("failed_slots", 0) or 0)
        confirmed_slots = int((stats or {}).get("confirmed_slots", 0) or 0)
        if mark_dialogue and dialogue_generation is not None:
            if failed_slots and confirmed_slots <= 0:
                self.subtitle_dialogue_export_running = False
                self.set_subtitle_dialogue_export_button_state(False)
                self.append_backend_log(
                    "当前音频模型未完成原声定稿，已保留 OCR 原文并继续执行 AI 对白角色标注。",
                    level="WARN",
                )
                self.finish_subocr_text_after_correction(text, segments, message)
                return
            self.subtitle_segments = list(segments or [])
            marked_text = "\n".join(
                line
                for line in (
                    self.clean_subtitle_audio_fusion_text(raw_line)
                    for raw_line in str(marked_text or text).splitlines()
                )
                if line
            )
            accepted, marker_quality = self.should_accept_subtitle_audio_dialogue_marking(marked_text)
            if not accepted:
                self.subtitle_dialogue_export_running = False
                self.set_subtitle_dialogue_export_button_state(False)
                marked_count = int(marker_quality.get("marked_count", 0) or 0)
                likely_missing = int(marker_quality.get("likely_unmarked_count", 0) or 0)
                coverage = float(marker_quality.get("coverage", 0.0) or 0.0) * 100.0
                self.append_backend_log(
                    f"原声定稿角色标注覆盖不足（已标 {marked_count} 条，覆盖 {coverage:.0f}%，疑似漏标 {likely_missing} 条），继续执行保守 AI 对白标注。",
                    level="WARN",
                )
                self.finish_subocr_text_after_correction(marked_text or text, segments, message, preserve_audio_text=True)
                return
            path = self.get_auto_dialogue_marked_output_path(self.current_ocr_output_path)
            try:
                path.write_text(marked_text, encoding="utf-8")
            except OSError as error:
                self.subtitle_dialogue_export_running = False
                self.current_ocr_auto_dialogue = False
                self.current_ocr_dialogue_marking_requested = False
                self.set_subtitle_dialogue_export_button_state(False)
                self.append_backend_log(f"原声定稿已完成，但对白文件保存失败：{error}", level="WARN")
                self.finish_subocr_text_after_correction(text, segments, message, preserve_audio_text=True)
                return
            self.finish_subtitle_auto_dialogue_after_ocr(
                dialogue_generation,
                path,
                marked_text,
                None,
                preserve_audio_text=True,
            )
            if failed_slots:
                self.set_subtitle_ocr_status(
                    f"字幕原声定稿完成，{failed_slots} 条未确认内容已保留 OCR 原文",
                    1.0,
                )
            return
        self.finish_subocr_text_after_correction(text, segments, message, preserve_audio_text=True)
        if failed_slots:
            self.set_subtitle_ocr_status(
                f"字幕原声定稿完成，{failed_slots} 条未确认内容已保留 OCR 原文",
                1.0,
            )

    def finish_subocr_text_after_correction(self, text, segments, message, preserve_audio_text=False):
        if preserve_audio_text:
            self.subtitle_segments = list(segments or [])
            text = "\n".join(
                line
                for line in (
                    self.clean_subtitle_audio_fusion_text(raw_line)
                    for raw_line in str(text or "").splitlines()
                )
                if line
            )
        else:
            self.subtitle_segments = self.apply_local_subtitle_segment_repairs(segments)
            if self.subtitle_segments:
                text = self.build_plain_subtitle_text(self.subtitle_segments, text)
            text = self.apply_local_subtitle_text_repairs(text)
        auto_dialogue = self.should_start_auto_dialogue_after_ocr()
        if not auto_dialogue:
            self.current_ocr_auto_dialogue = False
            self.current_ocr_dialogue_marking_requested = False
        try:
            output_path = self.save_generated_subtitle_text(text, preserve_audio_text=preserve_audio_text)
        except OSError as error:
            self.pending_subtitle_text = text
            self.refresh_subtitle_list()
            self.current_ocr_auto_dialogue = False
            self.current_ocr_dialogue_marking_requested = False
            self.set_subtitle_ocr_status("字幕已识别，但保存文件失败", 1.0, failed=True)
            self.show_batch_progress_card(running=False)
            messagebox.showerror("保存失败", f"字幕已经识别出来，但文件保存失败：\n{error}")
            return

        batch_export_path = None
        if self.current_ocr_from_batch:
            export_type = self.get_subtitle_export_format()
            if export_type == "txt":
                batch_export_path = output_path
            else:
                export_text = self.build_export_text(
                    export_type,
                    self.subtitle_segments,
                    text,
                    preserve_audio_text=preserve_audio_text,
                )
                if export_text.strip():
                    try:
                        source_name = Path(self.current_ocr_video or self.video_path.get() or "字幕").stem or "字幕"
                        batch_export_path = self.write_auto_export_file(export_type, source_name, export_text)
                    except OSError as error:
                        self.set_subtitle_ocr_status(f"字幕已识别，但批量导出失败：{error}", 1.0, failed=True)

        self.load_subtitle_text(str(output_path), text, preserve_audio_text=preserve_audio_text)
        self.refresh_subtitle_list()
        if batch_export_path:
            self.append_backend_log(f"批量字幕已独立导出：{self.current_ocr_video or self.video_path.get()} -> {batch_export_path}")
            self.set_subtitle_ocr_status(f"{message}，已导出 {batch_export_path.suffix.upper().lstrip('.')}", 1.0)
        elif auto_dialogue:
            self.set_subtitle_stage_progress("OCR 已完成，AI 正在标注对白角色", 0.88, status_text="标注中")
        else:
            self.set_subtitle_ocr_status(message, 1.0)
        self.current_ocr_output_path = str(output_path)
        self.add_ocr_history_entry(self.current_ocr_video or self.video_path.get(), output_path, text)
        if self.current_ocr_mode == "pipeline" and not auto_dialogue:
            source_video = str(self.current_ocr_video or self.video_path.get() or "")
            self.learn_style_memory_from_subtitles(
                "视频提取字幕",
                text,
                context={"movie_name": Path(source_video).stem if source_video else ""},
            )
        if auto_dialogue:
            self.start_subtitle_auto_dialogue_after_ocr(text, output_path)
            return
        if self.current_ocr_from_batch:
            if self.batch_queue:
                self.show_batch_progress_card(running=True)
                if self.start_next_batch_extract_if_ready():
                    return
                self.batch_waiting_for_ocr_exit = True
                self.cancel_batch_ocr_exit_watch()
                self.batch_ocr_exit_watch_job = self.after(200, self.watch_batch_ocr_exit_and_continue)
                self.update_batch_progress_card(running=True, status_text="等待下一条")
                return
            self.batch_waiting_for_ocr_exit = False
            self.cancel_batch_ocr_exit_watch()
            self.batch_dialogue_export_enabled = False
        self.show_batch_progress_card(running=False)
        self.notify_subtitle_extract_complete()
