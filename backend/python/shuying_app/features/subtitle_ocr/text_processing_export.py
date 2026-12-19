# -*- coding: utf-8 -*-
"""Subtitle OCR export formatting helpers."""

from __future__ import annotations

import html
import os
import re
import subprocess
import threading
import time
import tkinter as tk
import unicodedata
from pathlib import Path
from tkinter import filedialog, messagebox

from shuying_app.config.export_locations import default_export_directory, try_remember_export_path

BASE_DIR = Path(".")


def configure_subtitle_text_processing_export_dependencies(**deps):
    global BASE_DIR
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)


class SubtitleTextProcessingExportMixin:
        def export_history_entry(self, entry, file_type):
            text = self.build_export_text(file_type, entry.get("segments", []), entry.get("text", ""))
            source_name = Path(entry.get("source") or entry.get("name") or "字幕").stem or "字幕"
            self.write_export_file(file_type, source_name, text)

        def export_history_dialogue_txt(self, entry):
            dialogue_text, _dialogue_path = self.get_history_dialogue_txt(entry)
            if not dialogue_text.strip():
                messagebox.showinfo("提示", "这条历史记录没有已生成的对白 TXT，请先完成对白标注后再导出。")
                return

            source_path = str(entry.get("source") or "")
            source_name = Path(source_path or entry.get("name") or "字幕").stem or "字幕"
            safe_name = re.sub(r'[\\/:*?"<>|]', "", source_name).strip() or "字幕"
            path = filedialog.asksaveasfilename(
                title="导出历史对白 TXT",
                defaultextension=".txt",
                initialdir=str(default_export_directory()),
                initialfile=f"{safe_name}-对白字幕.txt",
                filetypes=(("TXT 文档", "*.txt"), ("所有文件", "*.*")),
            )
            if not path:
                return

            try:
                with open(path, "w", encoding="utf-8") as file:
                    file.write(dialogue_text)
            except OSError as error:
                messagebox.showerror("导出失败", f"对白 TXT 无法保存：\n{error}")
                return
            try_remember_export_path(path)
            self.set_subtitle_ocr_status(f"已导出历史对白 TXT：{path}", 1.0)
            messagebox.showinfo("完成", "历史对白 TXT 已导出。")

        def get_history_dialogue_txt(self, entry):
            paths = [
                entry.get("dialogue_output"),
                entry.get("dialogue_txt"),
                entry.get("output") if self.is_history_dialogue_output(entry, entry.get("output")) else "",
            ]
            for raw_path in paths:
                text = self.read_existing_history_dialogue_txt(raw_path)
                if text.strip():
                    return text, str(raw_path or "")
            for key in ("dialogue_text", "text"):
                text = str(entry.get(key) or "")
                if text.strip() and self.is_history_dialogue_marked_text(text, entry):
                    return text, ""
            return "", ""

        def read_existing_history_dialogue_txt(self, raw_path):
            if not raw_path:
                return ""
            path = Path(str(raw_path))
            if not path.is_file():
                return ""
            try:
                text = path.read_text(encoding="utf-8-sig")
            except UnicodeError:
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    return ""
            except OSError:
                return ""
            return text if self.is_history_dialogue_marked_text(text, {"is_dialogue_marked": True}) else ""

        def is_history_dialogue_output(self, entry, raw_path):
            if entry.get("is_dialogue_marked") or entry.get("dialogue_output") or entry.get("dialogue_txt"):
                return True
            if not raw_path:
                return False
            stem = Path(str(raw_path)).stem
            return "对白标注" in stem or "对白字幕" in stem

        def is_history_dialogue_marked_text(self, text, entry=None):
            if entry and entry.get("is_dialogue_marked"):
                return bool(str(text or "").strip())
            lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
            if not lines:
                return False
            checker = getattr(self, "is_subtitle_dialogue_marked_line", None)
            if checker:
                marked = sum(1 for line in lines if checker(line))
            else:
                marked = sum(1 for line in lines if re.match(r"^\[[^\]\n]{1,40}\]\s*\S+", line))
            return marked >= 3 or (marked > 0 and marked / max(len(lines), 1) >= 0.15)

        def batch_export_history_entries(self, file_type):
            file_type = str(file_type or "").lower().strip()
            entries = list(getattr(self, "ocr_history", []) or [])
            if not entries:
                messagebox.showinfo("提示", "当前没有可导出的历史记录。")
                return

            target_dir = filedialog.askdirectory(
                title=f"批量导出历史{self.get_history_batch_export_label(file_type)}",
                initialdir=str(default_export_directory()),
            )
            if not target_dir:
                return

            target_dir = Path(target_dir)
            exported = 0
            skipped = 0
            failed = 0
            for entry in entries:
                text = self.get_history_export_text(entry, file_type)
                if not text.strip():
                    skipped += 1
                    continue
                path = self.build_history_batch_export_path(target_dir, entry, file_type)
                try:
                    with open(path, "w", encoding="utf-8-sig" if file_type == "ass" else "utf-8") as file:
                        file.write(text)
                except OSError:
                    failed += 1
                    continue
                exported += 1

            if exported:
                try_remember_export_path(target_dir, is_directory=True)

            label = self.get_history_batch_export_label(file_type)
            detail = f"已导出 {exported} 个{label}文件。"
            if skipped:
                detail += f"\n跳过 {skipped} 条没有可导出内容的记录。"
            if failed:
                detail += f"\n失败 {failed} 个文件，请检查目标文件夹权限。"
            self.set_subtitle_ocr_status(f"历史记录批量导出完成：{target_dir}", 1.0)
            messagebox.showinfo("批量导出完成", detail)

        def get_history_export_text(self, entry, file_type):
            if file_type == "dialogue_txt":
                text, _path = self.get_history_dialogue_txt(entry)
                return text
            return self.build_export_text(file_type, entry.get("segments", []), entry.get("text", ""))

        def get_history_batch_export_label(self, file_type):
            return {
                "srt": " SRT ",
                "txt": " TXT ",
                "ass": " ASS ",
                "dialogue_txt": "对白 TXT ",
            }.get(file_type, "字幕 ")

        def build_history_batch_export_path(self, target_dir, entry, file_type):
            source_name = Path(entry.get("source") or entry.get("name") or "字幕").stem or "字幕"
            safe_name = re.sub(r'[\\/:*?"<>|]', "", source_name).strip() or "字幕"
            if file_type == "dialogue_txt":
                filename = f"{safe_name}-对白字幕.txt"
            else:
                ext = file_type if file_type in {"srt", "txt", "ass"} else "txt"
                filename = f"{safe_name}-字幕.{ext}"
            return self.unique_history_batch_export_path(target_dir / filename)

        def unique_history_batch_export_path(self, path):
            path = Path(path)
            if not path.exists():
                return path
            stem = path.stem
            suffix = path.suffix
            for index in range(2, 1000):
                candidate = path.with_name(f"{stem}-{index}{suffix}")
                if not candidate.exists():
                    return candidate
            return path.with_name(f"{stem}-{int(time.time())}{suffix}")

        def write_export_file(self, file_type, source_name, text):
            ext = file_type.lower()
            safe_name = re.sub(r'[\\/:*?"<>|]', "", source_name).strip() or "字幕"
            path = filedialog.asksaveasfilename(
                title=f"导出 {ext.upper()}",
                defaultextension=f".{ext}",
                initialdir=str(default_export_directory()),
                initialfile=f"{safe_name}-字幕.{ext}",
                filetypes=((f"{ext.upper()} 字幕", f"*.{ext}"), ("所有文件", "*.*")),
            )
            if not path:
                return
            try:
                with open(path, "w", encoding="utf-8-sig" if ext == "ass" else "utf-8") as file:
                    file.write(text)
            except OSError as error:
                messagebox.showerror("导出失败", f"文件无法保存：\n{error}")
                return
            try_remember_export_path(path)
            self.set_subtitle_ocr_status(f"已导出 {ext.upper()}：{path}", 1.0)

        def build_export_text(self, file_type, segments, fallback_text, preserve_audio_text=None):
            if preserve_audio_text is None:
                preserve_audio_text = bool(getattr(self, "subtitle_audio_fusion_result_active", False))

            def clean_texts(values):
                if preserve_audio_text and hasattr(self, "clean_subtitle_audio_fusion_text"):
                    cleaned = [self.clean_subtitle_audio_fusion_text(value) for value in values or []]
                    return [value for value in cleaned if value]
                return self.prune_subtitle_noise_texts(values)

            file_type = file_type.lower()
            if file_type == "txt":
                if preserve_audio_text:
                    lines = []
                    for item in self.sorted_subtitle_segments(segments or []):
                        lines.extend(clean_texts(item.get("texts", [])))
                    if lines:
                        return "\n".join(lines)
                return self.build_plain_subtitle_text(segments, fallback_text)
            items = self.sorted_subtitle_segments(segments or [])
            if not items:
                if preserve_audio_text:
                    return "\n".join(clean_texts(str(fallback_text or "").splitlines()))
                return self.normalize_imported_script_text(fallback_text)
            if file_type == "srt":
                parts = []
                export_index = 1
                for item in items:
                    text = "\n".join(clean_texts(item.get("texts", [])))
                    if not text.strip():
                        continue
                    parts.append(f"{export_index}\n{self.format_us_srt(item['start_us'])} --> {self.format_us_srt(item['end_us'])}\n{text}\n")
                    export_index += 1
                return "\n".join(parts)
            if file_type == "ass":
                lines = [
                    "[Script Info]",
                    "ScriptType: v4.00+",
                    "Collisions: Normal",
                    "",
                    "[V4+ Styles]",
                    "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
                    "Style: Default,Microsoft YaHei,42,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,2,0,2,30,30,36,1",
                    "",
                    "[Events]",
                    "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
                ]
                for item in items:
                    text = r"\N".join(clean_texts(item.get("texts", [])))
                    if not text.strip():
                        continue
                    lines.append(f"Dialogue: 0,{self.format_us_ass(item['start_us'])},{self.format_us_ass(item['end_us'])},Default,,0,0,0,,{text}")
                return "\n".join(lines)
            return fallback_text

        def build_plain_subtitle_text(self, segments, fallback_text):
            lines = []
            for item in self.sorted_subtitle_segments(segments or []):
                for text in self.prune_subtitle_noise_texts(item.get("texts", [])):
                    if text:
                        lines.append(text)
            if lines:
                return "\n".join(lines)

            timed_lines = []
            untimed_lines = []
            for raw_line in (fallback_text or "").splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                if line.isdigit():
                    continue
                timestamp_pattern = r"\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?"
                bracket_match = re.match(rf"^\[({timestamp_pattern})\s*-\s*({timestamp_pattern})\]\s*(.+)$", line)
                arrow_match = re.match(rf"^({timestamp_pattern})\s*-->\s*({timestamp_pattern})\s*(.*)$", line)
                if bracket_match:
                    body = self.clean_subtitle_ocr_text(bracket_match.group(3))
                    if body:
                        timed_lines.append((self.parse_subtitle_stamp_us(bracket_match.group(1)), len(timed_lines), body))
                    continue
                if arrow_match:
                    body = self.clean_subtitle_ocr_text(arrow_match.group(3))
                    if body:
                        timed_lines.append((self.parse_subtitle_stamp_us(arrow_match.group(1)), len(timed_lines), body))
                    continue
                line = self.clean_subtitle_ocr_text(line)
                if line:
                    untimed_lines.append(line)
            if timed_lines and len(timed_lines) >= len(untimed_lines):
                lines.extend(body for _start, _index, body in sorted(timed_lines, key=lambda item: (item[0], item[1])))
                lines.extend(untimed_lines)
                return "\n".join(lines)
            return "\n".join(untimed_lines)

        def parse_subtitle_stamp_us(self, stamp):
            raw = str(stamp or "").strip().replace(",", ".")
            parts = raw.split(":")
            try:
                if len(parts) == 3:
                    hours = int(parts[0])
                    minutes = int(parts[1])
                    seconds = float(parts[2])
                elif len(parts) == 2:
                    hours = 0
                    minutes = int(parts[0])
                    seconds = float(parts[1])
                else:
                    return 0
                return int((hours * 3600 + minutes * 60 + seconds) * 1_000_000)
            except (TypeError, ValueError):
                return 0

        def sorted_subtitle_segments(self, segments):
            def key(item):
                try:
                    return (int(item.get("start_us", 0)), int(item.get("end_us", 0)))
                except (TypeError, ValueError, AttributeError):
                    return (0, 0)

            return sorted((item for item in (segments or []) if isinstance(item, dict)), key=key)

        def format_us_srt(self, us):
            total_ms = max(int(us / 1000), 0)
            ms = total_ms % 1000
            total_seconds = total_ms // 1000
            seconds = total_seconds % 60
            total_minutes = total_seconds // 60
            minutes = total_minutes % 60
            hours = total_minutes // 60
            return f"{hours:02d}:{minutes:02d}:{seconds:02d},{ms:03d}"

        def format_us_ass(self, us):
            total_cs = max(int(us / 10000), 0)
            cs = total_cs % 100
            total_seconds = total_cs // 100
            seconds = total_seconds % 60
            total_minutes = total_seconds // 60
            minutes = total_minutes % 60
            hours = total_minutes // 60
            return f"{hours}:{minutes:02d}:{seconds:02d}.{cs:02d}"
