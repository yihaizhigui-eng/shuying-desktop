# -*- coding: utf-8 -*-
"""Subtitle OCR drag and drop helpers."""

from __future__ import annotations

import os
import re
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from shuying_app.ui.components.widgets import OcrPillButton, StyledDropdown

_deps = {}


def configure_subtitle_input_dragdrop_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle OCR input/settings dependency not configured: {name}")
    return value


def get_tkinterdnd_module(*args, **kwargs):
    return _dep("get_tkinterdnd_module")(*args, **kwargs)


class SubtitleInputDragDropMixin:
        def enable_subtitle_drop_support(self):
            dnd_files, tkinter_dnd = get_tkinterdnd_module()
            if dnd_files is None or tkinter_dnd is None:
                return
            if not hasattr(self, "subtitle_drop_area") or not self.subtitle_drop_area.winfo_exists():
                return
            try:
                if not self.tkdnd_loaded:
                    tkinter_dnd.require(self)
                    self.tkdnd_loaded = True
                self.subtitle_drop_area.drop_target_register(dnd_files)
                self.subtitle_drop_area.dnd_bind("<<Drop>>", self.on_subtitle_files_dropped)
            except Exception:
                self.tkdnd_loaded = False
                return

        def on_subtitle_files_dropped(self, event):
            try:
                paths = list(self.tk.splitlist(event.data))
            except tk.TclError:
                paths = [event.data]
            self.handle_dropped_video_files(paths)
            return "break"

        def normalize_dialog_file_paths(self, raw_paths):
            if not raw_paths:
                return []
            if isinstance(raw_paths, (list, tuple)):
                raw_parts = list(raw_paths)
            else:
                try:
                    raw_parts = list(self.tk.splitlist(raw_paths))
                except tk.TclError:
                    raw_parts = [raw_paths]
            parts = []
            for raw_part in raw_parts:
                value = str(raw_part or "").strip()
                if not value:
                    continue
                clean_value = value.strip("{}")
                if clean_value and Path(clean_value).exists():
                    parts.append(clean_value)
                    continue
                try:
                    nested_parts = list(self.tk.splitlist(value))
                except tk.TclError:
                    nested_parts = [value]
                if len(nested_parts) > 1:
                    parts.extend(nested_parts)
                elif len(nested_parts) == 1 and self.looks_like_multiple_video_paths(value):
                    parts.extend(self.split_multiple_video_path_string(value))
                else:
                    parts.append(value)
            paths = []
            seen = set()
            for raw_path in parts:
                path = str(raw_path or "").strip().strip("{}")
                if not path:
                    continue
                key = os.path.normcase(os.path.abspath(path))
                if key in seen:
                    continue
                seen.add(key)
                paths.append(path)
            return paths

        def looks_like_multiple_video_paths(self, value):
            video_exts = r"\.(?:mp4|mov|mkv|avi|wmv|flv|webm|m4v)"
            return len(re.findall(video_exts, str(value or ""), flags=re.IGNORECASE)) > 1

        def split_multiple_video_path_string(self, value):
            text = str(value or "").strip()
            if not text:
                return []
            matches = list(re.finditer(r"[\"'{]?(.+?\.(?:mp4|mov|mkv|avi|wmv|flv|webm|m4v))[\"'}]?(?=\s+[\"'{]?|$)", text, flags=re.IGNORECASE))
            if len(matches) <= 1:
                return [text]
            return [match.group(1).strip().strip("\"'{}") for match in matches if match.group(1).strip()]

        def handle_dropped_video_files(self, paths):
            video_exts = {".mp4", ".mov", ".mkv", ".avi", ".wmv", ".flv", ".webm", ".m4v"}
            for clean_path in self.normalize_dialog_file_paths(paths):
                if Path(clean_path).suffix.lower() in video_exts and Path(clean_path).exists():
                    self.load_video_for_ocr(clean_path, auto_anchor=self.subtitle_auto_anchor_var.get())
                    return
            messagebox.showinfo("提示", "请拖入 MP4、MKV、AVI 等视频文件。")

        def disable_native_file_drop_support(self):
            return
