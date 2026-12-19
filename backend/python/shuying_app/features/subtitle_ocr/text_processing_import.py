# -*- coding: utf-8 -*-
"""Subtitle OCR external app and import helpers."""

from __future__ import annotations

import html
import os
import re
import subprocess
import threading
import tkinter as tk
import unicodedata
from pathlib import Path
from tkinter import filedialog, messagebox

BASE_DIR = Path(".")


def configure_subtitle_text_processing_import_dependencies(**deps):
    global BASE_DIR
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)


class SubtitleTextProcessingImportMixin:
        def launch_ocr_app(self):
            path = self.ocr_app_path.get().strip()
            if not path:
                messagebox.showinfo("提示", "请先选择望言OCR程序。")
                return
            try:
                process = subprocess.Popen([path], cwd=str(Path(path).resolve().parent))
                self.register_child_process(process, "外部望言OCR")
            except OSError as error:
                messagebox.showerror("启动失败", f"OCR 程序无法启动：\n{error}")

        def import_ocr_result(self):
            path = filedialog.askopenfilename(
                title="导入望言OCR识别结果",
                filetypes=(("字幕文本", "*.txt *.srt"), ("TXT 文档", "*.txt"), ("SRT 字幕", "*.srt"), ("所有文件", "*.*")),
            )
            if not path:
                return
            text = self._read_text_file(path)
            if text is None:
                return
            self.subtitle_segments = []
            self.load_subtitle_text(path, text)
            self.refresh_subtitle_list()
            learner = getattr(self, "learn_style_memory_from_user_upload", None)
            if callable(learner):
                try:
                    learner(
                        "用户上传字幕",
                        text,
                        context={"movie_name": Path(path).stem, "mode": "subtitle_ocr_import"},
                    )
                except Exception as error:
                    if hasattr(self, "append_backend_log"):
                        self.append_backend_log(f"用户上传字幕学习失败：{error}", level="WARN")
            messagebox.showinfo("导入完成", "OCR 字幕已导入。点击“字幕已导入，下一步”进入字幕核对。")

        def _read_text_file(self, path):
            for encoding in ("utf-8-sig", "utf-8", "gbk", "gb18030"):
                try:
                    with open(path, "r", encoding=encoding) as file:
                        return file.read().replace("\r\n", "\n").replace("\r", "\n")
                except UnicodeDecodeError:
                    continue
                except OSError as error:
                    messagebox.showerror("导入失败", f"字幕文件无法读取：\n{error}")
                    return None

            messagebox.showerror("导入失败", "字幕文件编码暂时无法识别，请另存为 UTF-8 后再导入。")
            return None
