# -*- coding: utf-8 -*-
"""Subtitle dialogue TXT export lifecycle helpers."""

from __future__ import annotations

import concurrent.futures
import difflib
import json
import math
import os
import re
import threading
import tkinter as tk
import urllib.parse
import urllib.request
from pathlib import Path
from tkinter import filedialog, messagebox

from shuying_app.config.export_locations import default_export_directory, try_remember_export_path

BASE_DIR = Path(".")
AI_SETTINGS_PATH = None
_deps = {}



def configure_subtitle_dialogue_export_lifecycle_dependencies(**deps):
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


def _local_asr_fallback_enabled():
    value = os.environ.get("SHUYING_SUBTITLE_LOCAL_ASR_FALLBACK")
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


class SubtitleDialogueExportLifecycleMixin:
    def validate_subtitle_dialogue_export_ai_config(self):
        self.ai_api_settings = self.ai_api.load()
        provider = self.get_active_ai_provider_settings()
        selected_model = self.dialogue_model_var.get().strip()
        if not provider.get("api_key"):
            return None, "请先在右上角设置里填写 AI API 令牌。"
        if provider.get("api_type") != "litellm" and not provider.get("base_url"):
            return None, "当前 API 平台尚未接入，请先在设置里选择可用平台。"
        runtime_model = self.resolve_ai_runtime_model(selected_model, provider)
        if not runtime_model:
            return None, "当前 API 平台尚未配置可用模型，请换一个平台或联系管理员更新预设。"
        return runtime_model, ""

    def export_subtitle_dialogue_txt(self):
        if self.subtitle_dialogue_export_running:
            return
        text = self.build_plain_subtitle_text(self.subtitle_segments, self.pending_subtitle_text)
        if not text.strip():
            messagebox.showinfo("提示", "当前没有可导出的字幕。")
            return
        cached_marked_text = self.get_cached_subtitle_dialogue_marked_text(text)

        source_name = Path(self.current_ocr_video or self.video_path.get() or "字幕").stem or "字幕"
        safe_name = re.sub(r'[\\/:*?"<>|]', "", source_name).strip() or "字幕"
        path = filedialog.asksaveasfilename(
            title="导出对白 TXT",
            defaultextension=".txt",
            initialdir=str(default_export_directory()),
            initialfile=f"{safe_name}-对白字幕.txt",
            filetypes=(("TXT 文档", "*.txt"), ("所有文件", "*.*")),
        )
        if not path:
            return

        if cached_marked_text:
            try:
                with open(path, "w", encoding="utf-8") as file:
                    file.write(cached_marked_text)
            except OSError as error:
                self.set_subtitle_ocr_status("对白 TXT 导出失败", 1.0, failed=True)
                messagebox.showerror("导出失败", f"对白 TXT 无法保存：\n{error}")
                return
            try_remember_export_path(path)
            self.set_subtitle_ocr_status(f"已导出对白 TXT：{path}", 1.0)
            messagebox.showinfo("完成", "对白 TXT 已导出。")
            return

        selected_model, message = self.validate_subtitle_dialogue_export_ai_config()
        if message:
            messagebox.showinfo("提示", message)
            return

        self.subtitle_cancel_requested = False
        self.subtitle_dialogue_export_running = True
        self.subtitle_dialogue_export_generation += 1
        generation = self.subtitle_dialogue_export_generation
        self.set_subtitle_dialogue_export_button_state(True)
        self.show_batch_progress_card(running=True)
        self.set_subtitle_stage_progress("AI 正在准备对白标注", 0.88, status_text="准备标注")
        threading.Thread(
            target=self._subtitle_dialogue_export_worker,
            args=(generation, text, selected_model, path, self.current_ocr_video or self.video_path.get()),
            daemon=True,
        ).start()

    def get_cached_subtitle_dialogue_marked_text(self, current_text):
        marked_text = str(getattr(self, "subtitle_dialogue_marked_text", "") or "").strip()
        if not marked_text:
            return ""
        marked_path = str(getattr(self, "subtitle_dialogue_marked_path", "") or "")
        current_path = ""
        try:
            current_path = str(self.subtitle_path.get() or "")
        except Exception:
            current_path = ""
        output_path = str(getattr(self, "current_ocr_output_path", "") or "")
        if marked_path and marked_path in (current_path, output_path):
            return marked_text
        normalized_current = self.normalize_dialogue_marker_format(current_text)
        normalized_marked = self.normalize_dialogue_marker_format(marked_text)
        if normalized_current and normalized_current == normalized_marked:
            return marked_text
        return ""

    def set_subtitle_dialogue_export_button_state(self, running):
        if hasattr(self, "subtitle_dialogue_export_button") and self.subtitle_dialogue_export_button.winfo_exists():
            self.subtitle_dialogue_export_button.configure(state=tk.DISABLED if running else tk.NORMAL, text="标记中..." if running else "导出对白 TXT")

    def _subtitle_dialogue_export_worker(self, generation, text, selected_model, path, source_path=None):
        result_text = ""
        error = None
        try:
            if self.subtitle_cancel_requested or generation != self.subtitle_dialogue_export_generation:
                return
            lines = [self.clean_subtitle_ocr_text(line) for line in str(text or "").splitlines()]
            lines = [line for line in lines if line]
            role_context = None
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
                self.append_backend_log("对白 TXT 导出跳过本地 ASR，避免走慢速 Whisper 转写。")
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
        try:
            self.after(0, lambda: self.finish_subtitle_dialogue_export(generation, path, result_text, error))
        except tk.TclError:
            pass

    def finish_subtitle_dialogue_export(self, generation, path, result_text="", error=None):
        if generation != self.subtitle_dialogue_export_generation:
            return
        self.subtitle_dialogue_export_running = False
        self.set_subtitle_dialogue_export_button_state(False)
        if error:
            self.set_subtitle_ocr_status("对白 TXT 导出失败", 1.0, failed=True)
            self.show_batch_progress_card(running=False)
            messagebox.showerror("导出失败", f"对白 TXT 无法生成：\n{error}")
            return
        if result_text.strip():
            try_remember_export_path(path)
            self.set_subtitle_ocr_status(f"已导出对白 TXT：{path}", 1.0)
        self.show_batch_progress_card(running=False)
        messagebox.showinfo("完成", "对白 TXT 已导出。")
