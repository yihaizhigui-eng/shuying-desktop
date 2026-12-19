# -*- coding: utf-8 -*-
"""Subtitle dialogue marker chunking and concurrent execution helpers."""

from __future__ import annotations

import concurrent.futures
import difflib
import json
import math
import re
import threading
import tkinter as tk
import urllib.parse
import urllib.request
from pathlib import Path
from tkinter import filedialog, messagebox

BASE_DIR = Path(".")
AI_SETTINGS_PATH = None
_deps = {}



def configure_subtitle_dialogue_marker_batch_dependencies(**deps):
    global BASE_DIR, AI_SETTINGS_PATH
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    AI_SETTINGS_PATH = deps.get("AI_SETTINGS_PATH", AI_SETTINGS_PATH)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle dialogue export dependency not configured: {name}")
    return value


def AggregateAIAPI(*args, **kwargs):
    return _dep("AggregateAIAPI")(*args, **kwargs)


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class SubtitleDialogueMarkerBatchMixin:
    def build_subtitle_dialogue_marked_text(self, text, selected_model, source_path=None, audio_text="", audio_info=None, role_context=None):
        lines = [self.clean_subtitle_ocr_text(line) for line in str(text or "").splitlines()]
        lines = [line for line in lines if line]
        if not lines:
            return ""
        audio_info = audio_info or {"enabled": False, "status": "未启用音频 ASR 对照"}
        api = AggregateAIAPI(AI_SETTINGS_PATH)
        ai = AIManager(api)
        chunks = self.split_subtitle_dialogue_marker_lines(lines)
        audio_evidence_chunks = self.build_subtitle_dialogue_audio_evidence_chunks(chunks, audio_text, audio_info)
        role_context = role_context or self.build_subtitle_dialogue_role_context(ai, selected_model, lines, source_path=source_path)
        total = len(chunks)
        self.schedule_subtitle_dialogue_marker_status(0, total)
        marked_chunks = self.mark_subtitle_dialogue_chunks_concurrently(api, chunks, selected_model, role_context, audio_evidence_chunks)
        marked_lines = []
        for chunk in marked_chunks:
            marked_lines.extend(chunk)
        return "\n".join(marked_lines).strip()

    def schedule_subtitle_dialogue_marker_status(self, completed, total):
        try:
            ratio = 0.94 + 0.05 * (completed / max(total, 1))
            stage_percent = max(0, min(99, int(math.floor((completed / max(total, 1)) * 100))))
            self.after(
                0,
                lambda completed=completed, total=total, ratio=ratio, stage_percent=stage_percent: self.set_subtitle_stage_progress(
                    f"AI 正在标记对白 {completed}/{total}",
                    ratio,
                    status_text=f"标注 {completed}/{total}",
                    display_text=f"{stage_percent}%",
                ),
            )
        except tk.TclError:
            pass

    def get_subtitle_dialogue_marker_workers(self, total_chunks):
        return max(1, min(3, int(total_chunks or 1)))

    def mark_subtitle_dialogue_chunks_concurrently(self, api, chunks, selected_model, role_context, audio_evidence_chunks=None):
        total = len(chunks)
        if total <= 0:
            return []
        audio_evidence_chunks = audio_evidence_chunks or [{} for _ in chunks]
        workers = self.get_subtitle_dialogue_marker_workers(total)
        if workers <= 1 or total == 1:
            results = []
            for index, chunk in enumerate(chunks, 1):
                audio_evidence = audio_evidence_chunks[index - 1] if index - 1 < len(audio_evidence_chunks) else {}
                results.append(self.call_subtitle_dialogue_marker_ai_resilient(api, chunk, selected_model, role_context, audio_evidence))
                self.schedule_subtitle_dialogue_marker_status(index, total)
            return results

        results = [None] * total
        completed = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
            future_map = {
                executor.submit(
                    self.call_subtitle_dialogue_marker_ai_resilient,
                    api,
                    chunk,
                    selected_model,
                    role_context,
                    audio_evidence_chunks[index] if index < len(audio_evidence_chunks) else {},
                ): index
                for index, chunk in enumerate(chunks)
            }
            for future in concurrent.futures.as_completed(future_map):
                index = future_map[future]
                try:
                    results[index] = future.result()
                except Exception as error:
                    raise RuntimeError(
                        f"对白分块 {index + 1}/{total} 标注失败，已停止本地猜标以保护准确度：{redact_ai_secret(str(error))[:160]}"
                    ) from error
                completed += 1
                self.schedule_subtitle_dialogue_marker_status(completed, total)
        return [item if item is not None else list(chunks[index]) for index, item in enumerate(results)]

    def call_subtitle_dialogue_marker_ai_resilient(self, api, lines, selected_model, role_context=None, audio_evidence=None, depth=0):
        lines = [self.clean_subtitle_ocr_text(line) for line in lines or []]
        lines = [line for line in lines if line]
        if not lines:
            return []
        try:
            return self.call_subtitle_dialogue_marker_ai(AIManager(api), lines, selected_model, role_context, audio_evidence)
        except Exception as error:
            if len(lines) > 24 and depth < 2:
                middle = max(1, len(lines) // 2)
                self.append_backend_log(f"对白分块标注失败，自动拆小块重试：{len(lines)} 行 -> {middle}/{len(lines) - middle} 行", level="WARN")
                left = self.call_subtitle_dialogue_marker_ai_resilient(api, lines[:middle], selected_model, role_context, audio_evidence, depth + 1)
                right = self.call_subtitle_dialogue_marker_ai_resilient(api, lines[middle:], selected_model, role_context, audio_evidence, depth + 1)
                return left + right
            raise RuntimeError(f"对白分块标注失败，已停止本地猜标以保护准确度：{redact_ai_secret(str(error))[:160]}") from error

    def build_subtitle_dialogue_local_fallback_text(self, lines, role_context=None, audio_text="", audio_info=None):
        lines = [self.clean_subtitle_ocr_text(line) for line in lines or []]
        lines = [line for line in lines if line]
        if not lines:
            return ""
        chunks = self.split_subtitle_dialogue_marker_lines(lines)
        audio_evidence_chunks = self.build_subtitle_dialogue_audio_evidence_chunks(chunks, audio_text, audio_info)
        marked_lines = []
        for index, chunk in enumerate(chunks):
            audio_evidence = audio_evidence_chunks[index] if index < len(audio_evidence_chunks) else {}
            marked_lines.extend(self.enforce_subtitle_dialogue_markers(chunk, chunk, role_context, audio_evidence))
        return "\n".join(marked_lines).strip()

    def build_subtitle_dialogue_role_context_for_lines(self, selected_model, lines, source_path=None):
        lines = [self.clean_subtitle_ocr_text(line) for line in lines or []]
        lines = [line for line in lines if line]
        if not lines:
            return None
        api = AggregateAIAPI(AI_SETTINGS_PATH)
        return self.build_subtitle_dialogue_role_context(AIManager(api), selected_model, lines, source_path=source_path)

    def split_subtitle_dialogue_marker_lines(self, lines, max_lines=120, max_chars=3600):
        chunks = []
        current = []
        current_chars = 0
        for line in lines:
            line_chars = len(line) + 8
            if current and (len(current) >= max_lines or current_chars + line_chars > max_chars):
                chunks.append(current)
                current = []
                current_chars = 0
            current.append(line)
            current_chars += line_chars
        if current:
            chunks.append(current)
        return chunks

    def build_subtitle_dialogue_audio_evidence_chunks(self, chunks, audio_text="", audio_info=None):
        audio_info = audio_info or {"enabled": False, "status": "未启用音频核对证据"}
        audio_lines = self.clean_subtitle_lines(audio_text)
        total_audio = len(audio_lines)
        total_subtitle = max(sum(len(chunk) for chunk in chunks), 1)
        if not chunks:
            return []
        if not total_audio:
            return [
                {
                    "enabled": False,
                    "status": audio_info.get("status", "未启用音频核对证据"),
                    "text": "",
                    "start": 0,
                    "end": 0,
                    "line_count": 0,
                }
                for _ in chunks
            ]

        evidence_chunks = []
        cursor = 0
        for chunk in chunks:
            chunk_len = max(len(chunk), 1)
            start_ratio = cursor / total_subtitle
            end_ratio = (cursor + chunk_len) / total_subtitle
            start = max(0, int(start_ratio * total_audio) - 3)
            end = min(total_audio, int(math.ceil(end_ratio * total_audio)) + 3)
            selected_lines = audio_lines[start:end] or audio_lines[max(0, start - 1) : min(total_audio, end + 1)]
            numbered = "\n".join(f"{line_index:03d}\t{line}" for line_index, line in enumerate(selected_lines, start + 1))
            if len(numbered) > 2600:
                numbered = numbered[:2600].rstrip() + "\n..."
            evidence_chunks.append(
                {
                    "enabled": bool(audio_info.get("enabled")),
                    "status": audio_info.get("status", "已启用音频核对证据"),
                    "text": numbered,
                    "plain_text": "\n".join(selected_lines),
                    "start": start + 1,
                    "end": start + len(selected_lines),
                    "line_count": total_audio,
                }
            )
            cursor += chunk_len
        return evidence_chunks
