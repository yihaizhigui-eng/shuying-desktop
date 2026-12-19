# -*- coding: utf-8 -*-
"""Conversion worker and output-opening helpers for video transcode UI."""

from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path
from tkinter import messagebox

from shuying_app.config.export_locations import default_export_directory
from shuying_app.features.video_transcode import runtime as transcode_runtime

class VideoTranscodeWorkerMixin:
    def start_single_transcode(self, item_id):
        if self.video_transcode_running:
            return
        item = self.get_transcode_item(item_id)
        if not item or item.get("status") != "pending":
            return
        self.start_video_transcode_items([item_id])
    def start_video_transcode_batch(self):
        if self.video_transcode_running:
            return
        pending_ids = [item["id"] for item in self.video_transcode_items if item.get("status") in {"pending", "error"}]
        if not pending_ids:
            messagebox.showinfo("视频转码", "请先添加需要转换的视频文件。")
            return
        self.start_video_transcode_items(pending_ids)
    def start_video_transcode_items(self, item_ids):
        custom_mode = self.video_transcode_output_mode_var.get() == "custom"
        selected_custom_dir = self.video_transcode_output_dir_var.get().strip() if custom_mode else ""
        if custom_mode and not selected_custom_dir:
            messagebox.showinfo("视频转码", "请选择自定义输出目录。")
            return
        custom_dir = str(default_export_directory()) if custom_mode else ""
        if custom_dir:
            self.video_transcode_output_dir_var.set(custom_dir)
            self.refresh_video_transcode_output_controls()
        self.video_transcode_running = True
        self.video_transcode_cancel_requested = False
        self.video_transcode_view_var.set("converting")
        self.refresh_video_transcode_list()
        threading.Thread(target=self.video_transcode_worker, args=(list(item_ids), custom_dir), daemon=True).start()
    def video_transcode_worker(self, item_ids, custom_dir):
        for item_id in item_ids:
            if self.video_transcode_cancel_requested:
                break
            item = self.get_transcode_item(item_id)
            if not item:
                continue
            self.after(0, lambda item_id=item_id: self.mark_transcode_item_converting(item_id))
            try:
                duration = float(item.get("duration_seconds") or 0)
                result = transcode_runtime.convert_to_mp4(
                    item["path"],
                    output_dir=custom_dir or None,
                    duration_seconds=duration,
                    progress_callback=lambda progress, item_id=item_id: self.schedule_transcode_item_progress_update(item_id, progress),
                    should_cancel=lambda: bool(getattr(self, "video_transcode_cancel_requested", False)),
                    process_started=lambda process: self.after(0, lambda: self.set_active_transcode_process(process)),
                    process_finished=lambda process: self.after(0, lambda: self.clear_active_transcode_process(process)),
                )
                self.after(0, lambda item_id=item_id, result=result: self.mark_transcode_item_done(item_id, result))
            except Exception as error:
                self.after(0, lambda item_id=item_id, error=error: self.mark_transcode_item_error(item_id, error))
        self.after(0, self.finish_video_transcode_worker)

    def schedule_transcode_item_progress_update(self, item_id, progress):
        pending = getattr(self, "video_transcode_pending_progress", None)
        if not isinstance(pending, dict):
            pending = {}
            self.video_transcode_pending_progress = pending
        pending[item_id] = progress
        now = time.monotonic()
        last_at = float(getattr(self, "video_transcode_last_progress_ui_at", 0.0) or 0.0)
        if getattr(self, "video_transcode_progress_ui_job", None):
            return
        delay = 0 if now - last_at >= 0.12 else int(max(0.03, 0.12 - (now - last_at)) * 1000)
        self.video_transcode_progress_ui_job = self.after(delay, self.flush_transcode_item_progress_updates)

    def flush_transcode_item_progress_updates(self):
        self.video_transcode_progress_ui_job = None
        self.video_transcode_last_progress_ui_at = time.monotonic()
        pending = getattr(self, "video_transcode_pending_progress", None)
        if not isinstance(pending, dict) or not pending:
            return
        updates = dict(pending)
        pending.clear()
        for item_id, progress in updates.items():
            self.update_transcode_item_progress(item_id, progress)
    def mark_transcode_item_converting(self, item_id):
        item = self.get_transcode_item(item_id)
        if not item:
            return
        item["status"] = "converting"
        item["progress"] = 0
        item.pop("error", None)
        self.refresh_video_transcode_list()
    def update_transcode_item_progress(self, item_id, progress):
        item = self.get_transcode_item(item_id)
        if not item:
            return
        item["progress"] = max(0, min(int(progress or 0), 100))
        card = self.video_transcode_cards.get(item_id)
        if card:
            card.draw()
        self.refresh_video_transcode_status()
    def mark_transcode_item_done(self, item_id, result):
        item = self.get_transcode_item(item_id)
        if not item:
            return
        item["status"] = "done"
        item["progress"] = 100
        item["output_path"] = result.get("output_path", "")
        item["method"] = result.get("method", "MP4")
        if result.get("fallback_reason"):
            item["fallback_reason"] = result["fallback_reason"]
        item.pop("error", None)
        self.refresh_video_transcode_list()
    def mark_transcode_item_error(self, item_id, error):
        item = self.get_transcode_item(item_id)
        if not item:
            return
        item["status"] = "error"
        item["progress"] = 0
        item["error"] = transcode_runtime.summarize_process_error(error)
        self.refresh_video_transcode_list()
    def finish_video_transcode_worker(self):
        self.video_transcode_running = False
        self.video_transcode_active_process = None
        if self.video_transcode_cancel_requested:
            self.video_transcode_status_var.set("已停止")
        else:
            self.video_transcode_view_var.set("completed")
            self.video_transcode_status_var.set(f"{self.get_transcode_done_count()} 项转换完成")
        self.refresh_video_transcode_list()
    def set_active_transcode_process(self, process):
        self.video_transcode_active_process = process
        try:
            self.register_child_process(process, "视频转码 FFmpeg")
        except Exception:
            pass
    def clear_active_transcode_process(self, process):
        try:
            self.unregister_child_process(process)
        except Exception:
            pass
        if getattr(self, "video_transcode_active_process", None) is process:
            self.video_transcode_active_process = None
    def stop_video_transcode(self):
        self.video_transcode_cancel_requested = True
        process = getattr(self, "video_transcode_active_process", None)
        if process and process.poll() is None:
            try:
                self.terminate_process_tree(process, timeout=1.0)
            except Exception:
                try:
                    process.terminate()
                except OSError:
                    pass
        self.video_transcode_status_var.set("正在停止...")
    def open_transcode_output_dir(self, item):
        path = item.get("output_path") or item.get("path")
        if not path:
            return
        target = Path(path)
        if target.exists():
            if os.name == "nt":
                subprocess.Popen(["explorer", "/select,", str(target)])
            else:
                subprocess.Popen(["xdg-open", str(target.parent)])
    def open_transcode_video(self, item):
        path = item.get("output_path") or item.get("path")
        if not path or not Path(path).exists():
            messagebox.showinfo("视频转码", "输出文件不存在。")
            return
        try:
            if os.name == "nt":
                os.startfile(path)  # noqa: S606
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as error:
            messagebox.showerror("视频转码", f"打开视频失败：{error}")
