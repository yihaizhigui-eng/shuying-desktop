# -*- coding: utf-8 -*-
"""Dialogue check product extraction and saving."""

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

from shuying_app.config.export_locations import default_export_directory, try_remember_export_path

_deps = {}
BASE_DIR = Path.cwd()


def configure_dialogue_workflow_product_dependencies(**deps):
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


class DialogueCheckWorkflowProductMixin:
    def extract_dialogue_product_text(self, result_text=None):
        text = (result_text if result_text is not None else self.dialogue_product_result) or ""
        patterns = [
            r"修正后的完整\s*TXT\s*[:：][\s\S]*?```(?:txt|text)?\s*([\s\S]*?)```",
            r"```(?:txt|text)\s*([\s\S]*?)```",
            r"```\s*([\s\S]*?)```",
        ]
        for pattern in patterns:
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if match:
                return self.normalize_dialogue_marker_format(match.group(1).strip())
        marker = re.search(r"修正后的完整\s*TXT\s*[:：]\s*([\s\S]+)", text)
        if marker:
            cleaned = marker.group(1).strip()
            cleaned = re.sub(r"^```(?:txt|text)?\s*", "", cleaned, flags=re.IGNORECASE)
            cleaned = re.sub(r"\s*```$", "", cleaned)
            return self.normalize_dialogue_marker_format(cleaned.strip())
        return self.normalize_dialogue_marker_format(text.strip())

    def save_dialogue_product(self):
        product_text = self.extract_dialogue_product_text()
        if not product_text:
            messagebox.showinfo("提示", "还没有可保存的成品，请先完成核对。")
            return
        if product_text.startswith("等待选择") or product_text.startswith("正在") or product_text.startswith("核对失败"):
            messagebox.showinfo("提示", "当前还没有生成修正后的成品。")
            return
        source_name = Path(self.dialogue_txt_path.get() or self.dialogue_video_path.get() or "字幕").stem or "字幕"
        safe_name = re.sub(r'[\\/:*?"<>|]', "", source_name).strip() or "字幕"
        path = filedialog.asksaveasfilename(
            title="保存修正后的 TXT 成品",
            defaultextension=".txt",
            initialdir=str(default_export_directory()),
            initialfile=f"{safe_name}-修正版.txt",
            filetypes=(("TXT 文档", "*.txt"), ("所有文件", "*.*")),
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as file:
                file.write(product_text)
        except OSError as error:
            messagebox.showerror("保存失败", f"成品无法保存：\n{error}")
            return
        try_remember_export_path(path)
        self.set_dialogue_status(f"成品已保存：{path}", "#66f2a6")
        messagebox.showinfo("完成", "修正后的 TXT 成品已保存。")
