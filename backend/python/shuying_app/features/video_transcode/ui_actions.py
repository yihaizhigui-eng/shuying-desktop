# -*- coding: utf-8 -*-
"""File selection and probing actions for video transcode UI."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from tkinter import filedialog, messagebox

from shuying_app.features.video_transcode import runtime as transcode_runtime

class VideoTranscodeActionsMixin:
    def choose_video_transcode_files(self):
        self.ensure_video_transcode_state()
        paths = filedialog.askopenfilenames(
            title="选择视频文件",
            filetypes=[
                ("视频文件", "*.mkv *.avi *.mov *.wmv *.flv *.webm *.mp4 *.m4v"),
                ("所有文件", "*.*"),
            ],
        )
        if paths:
            self.add_video_transcode_files(paths)
    def add_video_transcode_files(self, paths):
        self.ensure_video_transcode_state()
        existing = {str(Path(item.get("path", "")).resolve()).lower() for item in self.video_transcode_items if item.get("path")}
        added = []
        for raw_path in paths:
            path = Path(raw_path)
            if not path.exists() or path.suffix.lower() not in transcode_runtime.VIDEO_TRANSCODE_EXTENSIONS:
                continue
            key = str(path.resolve()).lower()
            if key in existing:
                continue
            self.video_transcode_item_seq += 1
            item = {
                "id": f"video-transcode-{self.video_transcode_item_seq}-{int(time.time() * 1000)}",
                "path": str(path),
                "name": path.name,
                "status": "analyzing",
                "progress": 0,
            }
            self.video_transcode_items.append(item)
            added.append(item)
            existing.add(key)
        if not added:
            messagebox.showinfo("视频转码", "请选择 MKV、AVI、MOV、WMV、FLV、WEBM、MP4 等视频文件。")
            return
        self.video_transcode_status_var.set(f"已添加 {len(added)} 个文件，正在分析...")
        self.refresh_video_transcode_list()
        for item in added:
            threading.Thread(target=self.analyze_video_transcode_item, args=(item["id"],), daemon=True).start()
    def analyze_video_transcode_item(self, item_id):
        item = self.get_transcode_item(item_id)
        if not item:
            return
        try:
            info = transcode_runtime.probe_video(item["path"])
            self.after(0, lambda: self.finish_transcode_item_analysis(item_id, info, None))
        except Exception as error:
            self.after(0, lambda error=error: self.finish_transcode_item_analysis(item_id, None, error))
    def finish_transcode_item_analysis(self, item_id, info, error):
        item = self.get_transcode_item(item_id)
        if not item:
            return
        if error:
            item["status"] = "error"
            item["error"] = transcode_runtime.summarize_process_error(error)
            item["progress"] = 0
        else:
            item.update(info or {})
            item["status"] = "pending"
            item["progress"] = 0
            item.pop("error", None)
        self.refresh_video_transcode_status()
        self.refresh_video_transcode_list()
    def get_transcode_item(self, item_id):
        self.ensure_video_transcode_state()
        for item in self.video_transcode_items:
            if item.get("id") == item_id:
                return item
        return None
    def remove_transcode_item(self, item_id):
        if self.video_transcode_running:
            messagebox.showinfo("视频转码", "转换进行中，请先停止或等待完成。")
            return
        self.video_transcode_items = [item for item in self.video_transcode_items if item.get("id") != item_id]
        self.refresh_video_transcode_status()
        self.refresh_video_transcode_list()
