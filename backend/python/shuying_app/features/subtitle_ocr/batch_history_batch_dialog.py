# -*- coding: utf-8 -*-
"""Subtitle OCR batch extraction dialog and table."""

from __future__ import annotations

import json
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from shuying_app.ui.components.widgets import OcrPillButton


class SubtitleBatchDialogMixin:
        def show_batch_extract_dialog(self):
            dialog = self.make_ocr_dialog("批量提取任务", 900, 480)
            self.batch_dialog = dialog
            dialog.columnconfigure(0, weight=1)
            dialog.rowconfigure(3, weight=1)
            tk.Label(dialog, text="批量提取任务", bg="#28273a", fg="#ffffff", font=("Microsoft YaHei UI", 16, "bold")).grid(
                row=0, column=0, sticky="w", padx=24, pady=(18, 14)
            )
            line = tk.Frame(dialog, bg="#3b394d", height=1)
            line.grid(row=1, column=0, sticky="ew")

            top = tk.Frame(dialog, bg="#1a1929")
            top.grid(row=2, column=0, sticky="ew", padx=24, pady=(16, 12))
            OcrPillButton(top, "添加视频", self.add_batch_videos, "#746cff", "#8278ff", width=116, icon="video").pack(
                side=tk.LEFT, padx=(12, 14), pady=8
            )
            OcrPillButton(top, "清空列表", self.clear_batch_videos, "#1f1d2f", "#2a273a", width=112).pack(
                side=tk.LEFT, pady=8
            )
            self.batch_count_label = tk.Label(
                top,
                text="已添加 0 个视频",
                bg="#1a1929",
                fg="#aaa7bb",
                font=("Microsoft YaHei UI", 10, "bold"),
            )
            self.batch_count_label.pack(side=tk.RIGHT, padx=(0, 14), pady=8)

            table_wrap = tk.Frame(dialog, bg="#1a1929")
            table_wrap.columnconfigure(0, weight=1)
            table_wrap.rowconfigure(0, weight=1)
            table_wrap.grid(row=3, column=0, sticky="nsew", padx=24, pady=(0, 14))
            table_canvas = tk.Canvas(table_wrap, bg="#1a1929", highlightthickness=0, bd=0)
            table_canvas.grid(row=0, column=0, sticky="nsew")
            table = tk.Frame(table_canvas, bg="#1a1929")
            table_window = table_canvas.create_window(0, 0, anchor="nw", window=table)
            table_scrollbar = tk.Scrollbar(
                table_wrap,
                orient="vertical",
                command=table_canvas.yview,
                bg="#1a1929",
                troughcolor="#28273a",
                activebackground="#746cff",
                highlightthickness=0,
                bd=0,
            )
            table_scrollbar.grid(row=0, column=1, sticky="ns", padx=(6, 0))
            table_canvas.configure(yscrollcommand=table_scrollbar.set)
            self.batch_table_canvas = table_canvas
            self.batch_table_window = table_window
            self.batch_table_scrollbar = table_scrollbar
            self.batch_table = table
            table.bind("<Configure>", self.sync_batch_table_region)
            table_canvas.bind("<Configure>", self.sync_batch_table_region)
            table.bind("<MouseWheel>", self.on_batch_table_mousewheel)
            table_canvas.bind("<MouseWheel>", self.on_batch_table_mousewheel)
            self.render_batch_table()

            bottom = tk.Frame(dialog, bg="#28273a")
            bottom.grid(row=4, column=0, sticky="ew", padx=24, pady=(12, 24))
            bottom.columnconfigure(0, weight=1)
            OcrPillButton(bottom, "关闭", dialog.destroy, "#3a394b", "#464459", width=74).grid(row=0, column=1, padx=(0, 12))
            OcrPillButton(bottom, "批量导出对白", self.start_batch_dialogue_export, "#13af7a", "#18c98c", width=136, icon="download").grid(row=0, column=2, padx=(0, 12))
            OcrPillButton(bottom, "开始提取", self.start_batch_extract, "#746cff", "#8278ff", width=124, icon="download").grid(row=0, column=3)

        def sync_batch_table_region(self, _event=None):
            if not hasattr(self, "batch_table_canvas") or not self.batch_table_canvas.winfo_exists():
                return
            if not hasattr(self, "batch_table") or not self.batch_table.winfo_exists():
                return
            canvas = self.batch_table_canvas
            canvas_width = max(canvas.winfo_width(), 1)
            canvas_height = max(canvas.winfo_height(), 1)
            inner_height = max(canvas_height, self.batch_table.winfo_reqheight())
            canvas.itemconfigure(self.batch_table_window, width=canvas_width, height=inner_height)
            canvas.configure(scrollregion=canvas.bbox("all"))

        def on_batch_table_mousewheel(self, event):
            if not hasattr(self, "batch_table_canvas") or not self.batch_table_canvas.winfo_exists():
                return None
            canvas = self.batch_table_canvas
            bbox = canvas.bbox("all")
            if not bbox or bbox[3] <= canvas.winfo_height():
                return None
            canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
            return "break"

        def render_batch_table(self):
            if not hasattr(self, "batch_table") or not self.batch_table.winfo_exists():
                return
            if hasattr(self, "batch_count_label") and self.batch_count_label.winfo_exists():
                self.batch_count_label.configure(text=f"已添加 {len(self.batch_video_paths)} 个视频")
            for child in self.batch_table.winfo_children():
                child.destroy()
            self.batch_table.columnconfigure(0, weight=1, minsize=0)
            self.batch_table.columnconfigure(1, minsize=120, weight=0)
            self.batch_table.columnconfigure(2, minsize=110, weight=0)
            header_bg = "#2b2a3c"
            for col, text in enumerate(("文件名", "状态", "操作")):
                tk.Label(self.batch_table, text=text, bg=header_bg, fg="#aaa7bb", font=("Microsoft YaHei UI", 10, "bold"), anchor="w").grid(
                    row=0, column=col, sticky="ew", padx=(0, 1), ipady=8
                )
            if not self.batch_video_paths:
                tk.Label(
                    self.batch_table,
                    text="暂无任务，请添加视频文件",
                    bg="#1a1929",
                    fg="#d7d4e6",
                    font=("Microsoft YaHei UI", 10, "bold"),
                ).grid(row=1, column=0, columnspan=3, sticky="ew", ipady=18)
                self.after_idle(self.sync_batch_table_region)
                return
            for row, path in enumerate(self.batch_video_paths, start=1):
                status = self.batch_task_status.get(path, "等待中")
                status_color = "#16c784" if status == "已完成" else "#ffb000" if status == "处理中" else "#aaa7bb"
                file_name = Path(path).name or path
                file_label = tk.Label(
                    self.batch_table,
                    text=file_name,
                    bg="#1a1929",
                    fg="#f1efff",
                    font=("Microsoft YaHei UI", 9, "bold"),
                    anchor="w",
                    justify=tk.LEFT,
                )
                file_label.grid(
                    row=row, column=0, sticky="ew", padx=(0, 1), pady=(0, 1), ipady=9
                )
                file_label.bind(
                    "<Configure>",
                    lambda event, label=file_label, value=file_name: label.configure(
                        wraplength=max(int(event.width) - 18, 120)
                    ),
                )
                tk.Label(self.batch_table, text=status, bg="#1a1929", fg=status_color, font=("Microsoft YaHei UI", 10), anchor="w").grid(
                    row=row, column=1, sticky="ew", padx=(0, 1), pady=(0, 1), ipady=9
                )
                tk.Button(
                    self.batch_table,
                    text="删除",
                    command=lambda value=path: self.remove_batch_video(value),
                    bd=0,
                    bg="#1a1929",
                    fg="#aaa7bb",
                    activebackground="#242338",
                    activeforeground="#ffffff",
                    cursor="hand2",
                    font=("Microsoft YaHei UI", 9, "bold"),
                ).grid(row=row, column=2, sticky="ew", pady=(0, 1), ipady=6)
            self.after_idle(self.sync_batch_table_region)
