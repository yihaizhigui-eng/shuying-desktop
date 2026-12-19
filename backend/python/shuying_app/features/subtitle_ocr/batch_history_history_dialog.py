# -*- coding: utf-8 -*-
"""Subtitle OCR history dialog and table."""

from __future__ import annotations

import json
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from shuying_app.config.paths import base_dir
from shuying_app.ui.components.widgets import OcrPillButton

OCR_HISTORY_LIMIT = 100
OCR_HISTORY_PATH = base_dir() / "ocr_history.json"


class SubtitleHistoryDialogMixin:
        def load_ocr_history(self):
            try:
                with open(OCR_HISTORY_PATH, "r", encoding="utf-8") as file:
                    payload = json.load(file)
            except (OSError, json.JSONDecodeError):
                self.ocr_history = []
                return
            self.ocr_history = self.normalize_ocr_history(payload)

        def save_ocr_history(self):
            entries = self.normalize_ocr_history(self.ocr_history)
            OCR_HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
            temp_path = OCR_HISTORY_PATH.with_suffix(".json.tmp")
            with open(temp_path, "w", encoding="utf-8") as file:
                json.dump(entries, file, ensure_ascii=False, indent=2)
            temp_path.replace(OCR_HISTORY_PATH)
            self.ocr_history = entries

        def normalize_ocr_history(self, payload):
            raw_entries = payload.get("items", []) if isinstance(payload, dict) else payload
            if not isinstance(raw_entries, list):
                return []
            entries = []
            for item in raw_entries:
                if not isinstance(item, dict):
                    continue
                source = str(item.get("source") or "")
                output = str(item.get("output") or "")
                text = str(item.get("text") or "")
                segments = item.get("segments", [])
                if not isinstance(segments, list):
                    segments = []
                try:
                    count = int(item.get("count") or 0)
                except (TypeError, ValueError):
                    count = 0
                entry = {
                    "name": str(item.get("name") or Path(source).name or "未命名视频"),
                    "source": source,
                    "output": output,
                    "text": text,
                    "segments": json.loads(json.dumps(segments, ensure_ascii=False)),
                    "count": max(count, 0),
                    "time": str(item.get("time") or ""),
                }
                if item.get("is_dialogue_marked"):
                    entry["is_dialogue_marked"] = True
                dialogue_output = str(item.get("dialogue_output") or item.get("dialogue_txt") or "")
                if dialogue_output:
                    entry["dialogue_output"] = dialogue_output
                dialogue_text = str(item.get("dialogue_text") or "")
                if dialogue_text:
                    entry["dialogue_text"] = dialogue_text
                if not entry["count"]:
                    entry["count"] = len(self.get_subtitle_display_items_from_history(entry))
                entries.append(entry)
                if len(entries) >= OCR_HISTORY_LIMIT:
                    break
            return entries

        def get_subtitle_display_items_from_history(self, entry):
            segments = entry.get("segments", [])
            if isinstance(segments, list) and segments:
                return [
                    text
                    for segment in segments
                    if isinstance(segment, dict)
                    for text in segment.get("texts", [])
                    if str(text or "").strip()
                ]
            return [line for line in str(entry.get("text") or "").splitlines() if line.strip()]

        def show_ocr_history_dialog(self):
            history_count = len(self.ocr_history)
            screen_limit = max(360, self.winfo_screenheight() - 120)
            dialog_height = min(screen_limit, max(340, 235 + history_count * 66))
            dialog = self.make_ocr_dialog("历史记录", 900, dialog_height)
            dialog.columnconfigure(0, weight=1)
            dialog.rowconfigure(2, weight=1)
            head = tk.Frame(dialog, bg="#28273a")
            head.grid(row=0, column=0, sticky="ew", padx=24, pady=(18, 14))
            head.columnconfigure(0, weight=1)
            tk.Label(head, text="历史记录", bg="#28273a", fg="#ffffff", font=("Microsoft YaHei UI", 16, "bold")).grid(row=0, column=0, sticky="w")
            OcrPillButton(head, "批量SRT", lambda: self.batch_export_history_entries("srt"), "#13af7a", "#18c98c", width=94, icon="download").grid(
                row=0, column=1, sticky="e", padx=(0, 8)
            )
            OcrPillButton(head, "批量TXT", lambda: self.batch_export_history_entries("txt"), "#162838", "#1c3548", width=94, icon="download").grid(
                row=0, column=2, sticky="e", padx=(0, 8)
            )
            OcrPillButton(
                head,
                "批量对白",
                lambda: self.batch_export_history_entries("dialogue_txt"),
                "#6d4cff",
                "#7c5cff",
                width=104,
                icon="download",
            ).grid(row=0, column=3, sticky="e", padx=(0, 10))
            OcrPillButton(head, "清空历史", self.clear_ocr_history, "#28273a", "#342f45", width=104).grid(row=0, column=4, sticky="e")
            tk.Frame(dialog, bg="#3b394d", height=1).grid(row=1, column=0, sticky="ew")

            content = tk.Frame(dialog, bg="#1a1929")
            content.columnconfigure(0, weight=1)
            content.rowconfigure(0, weight=1)
            content.grid(row=2, column=0, sticky="nsew", padx=24, pady=(18, 12))

            history_canvas = tk.Canvas(content, bg="#1a1929", highlightthickness=0, bd=0)
            history_canvas.grid(row=0, column=0, sticky="nsew")
            history_inner = tk.Frame(history_canvas, bg="#1a1929")
            history_window = history_canvas.create_window(0, 0, anchor="nw", window=history_inner)
            self.history_canvas = history_canvas
            self.history_table = history_inner

            def sync_history_region(_event=None):
                canvas_width = max(history_canvas.winfo_width(), 1)
                canvas_height = max(history_canvas.winfo_height(), 1)
                inner_height = max(canvas_height, history_inner.winfo_reqheight())
                history_canvas.itemconfigure(history_window, width=canvas_width, height=inner_height)
                history_canvas.configure(scrollregion=history_canvas.bbox("all"))

            def sync_history_width(event):
                history_canvas.itemconfigure(history_window, width=event.width)
                sync_history_region()

            def scroll_history(event):
                bbox = history_canvas.bbox("all")
                if not bbox or bbox[3] <= history_canvas.winfo_height():
                    return None
                history_canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
                return "break"

            history_inner.bind("<Configure>", sync_history_region)
            history_canvas.bind("<Configure>", sync_history_width)
            history_canvas.bind("<MouseWheel>", scroll_history)
            history_inner.bind("<MouseWheel>", scroll_history)
            if history_count > 4:
                history_scroll = tk.Scrollbar(
                    content,
                    orient="vertical",
                    command=history_canvas.yview,
                    bg="#1a1929",
                    troughcolor="#28273a",
                    activebackground="#746cff",
                    highlightthickness=0,
                    bd=0,
                )
                history_scroll.grid(row=0, column=1, sticky="ns", padx=(6, 0))
                history_canvas.configure(yscrollcommand=history_scroll.set)

            self.render_history_table()

            bottom = tk.Frame(dialog, bg="#28273a")
            bottom.grid(row=3, column=0, sticky="ew", padx=24, pady=(10, 24))
            bottom.columnconfigure(0, weight=1)
            OcrPillButton(bottom, "关闭", dialog.destroy, "#3a394b", "#464459", width=74).grid(row=0, column=1)

        def render_history_table(self):
            if not hasattr(self, "history_table") or not self.history_table.winfo_exists():
                return
            for child in self.history_table.winfo_children():
                child.destroy()
            self.history_table.columnconfigure(0, weight=1)
            self.history_table.rowconfigure(0, weight=0)
            if not self.ocr_history:
                self.history_table.rowconfigure(0, weight=1)
                tk.Label(self.history_table, text="暂无历史记录", bg="#1a1929", fg="#74738a", font=("Microsoft YaHei UI", 11)).grid(
                    row=0, column=0, sticky="nsew", ipady=48
                )
                if hasattr(self, "history_canvas") and self.history_canvas.winfo_exists():
                    self.after_idle(lambda: self.history_canvas.configure(scrollregion=self.history_canvas.bbox("all")))
                return
            for row, item in enumerate(self.ocr_history):
                info = tk.Frame(self.history_table, bg="#1a1929")
                info.grid(row=row * 2, column=0, sticky="ew", pady=(0, 12))
                info.columnconfigure(0, weight=1)
                tk.Label(info, text=item["name"], bg="#1a1929", fg="#ffffff", font=("Microsoft YaHei UI", 10, "bold"), anchor="w").grid(row=0, column=0, sticky="ew")
                tk.Label(
                    info,
                    text=f"{item['count']} 条字幕 · {item['time']} · {item['source']}",
                    bg="#1a1929",
                    fg="#aaa7bb",
                    font=("Microsoft YaHei UI", 9),
                    anchor="w",
                    wraplength=520,
                ).grid(row=1, column=0, sticky="ew", pady=(5, 0))
                OcrPillButton(info, "SRT", lambda entry=item: self.export_history_entry(entry, "srt"), "#13af7a", "#18c98c", width=84, icon="download").grid(row=0, column=1, rowspan=2, padx=(18, 8))
                OcrPillButton(info, "TXT", lambda entry=item: self.export_history_entry(entry, "txt"), "#162838", "#1c3548", width=84, icon="download").grid(row=0, column=2, rowspan=2, padx=(0, 8))
                OcrPillButton(info, "对白TXT", lambda entry=item: self.export_history_dialogue_txt(entry), "#6d4cff", "#7c5cff", width=108, icon="download").grid(row=0, column=3, rowspan=2)
                tk.Frame(self.history_table, bg="#333145", height=1).grid(row=row * 2 + 1, column=0, sticky="ew", pady=(0, 12))
            if hasattr(self, "history_canvas") and self.history_canvas.winfo_exists():
                self.after_idle(lambda: self.history_canvas.configure(scrollregion=self.history_canvas.bbox("all")))

        def clear_ocr_history(self):
            self.ocr_history = []
            try:
                self.save_ocr_history()
            except OSError as error:
                messagebox.showerror("清空失败", f"历史记录文件无法更新：\n{error}")
                return
            self.render_history_table()

        def add_ocr_history_entry(self, video_path, output_path, text):
            source = str(video_path or "")
            output_text = str(text or "")
            output_path_text = str(output_path or "")
            current_dialogue_path = str(getattr(self, "subtitle_dialogue_marked_path", "") or "")
            output_stem = Path(output_path_text).stem if output_path_text else ""
            is_dialogue_marked = bool(
                output_path_text
                and (
                    output_path_text == current_dialogue_path
                    or "对白标注" in output_stem
                    or "对白字幕" in output_stem
                )
            )
            entry = {
                "name": Path(source).name or "未命名视频",
                "source": source,
                "output": output_path_text,
                "text": output_text,
                "segments": json.loads(json.dumps(self.subtitle_segments, ensure_ascii=False)),
                "count": len(self.get_subtitle_display_items()),
                "time": time.strftime("%Y-%m-%d %H:%M"),
            }
            if is_dialogue_marked:
                entry.update(
                    {
                        "is_dialogue_marked": True,
                        "dialogue_output": output_path_text,
                        "dialogue_text": output_text,
                    }
                )
            self.ocr_history = [item for item in self.ocr_history if item.get("source") != source]
            self.ocr_history.insert(0, entry)
            self.ocr_history = self.ocr_history[:OCR_HISTORY_LIMIT]
            try:
                self.save_ocr_history()
            except OSError as error:
                self.append_backend_log(f"OCR 历史记录保存失败：{error}", level="ERROR")
            self.batch_task_status[source] = "已完成"
            self.render_batch_table()
