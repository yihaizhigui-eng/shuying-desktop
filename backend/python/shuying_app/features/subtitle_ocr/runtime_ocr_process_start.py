# -*- coding: utf-8 -*-
"""Subtitle OCR process startup."""

from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path
from tkinter import messagebox

from . import runtime_ocr_process_config as ocr_config
from .runtime_ocr_process_config import append_subocr_acceleration_args, build_subocr_runner_command, create_subocr_temp_directory, get_subocr_dir, get_subocr_runner_path
from .runtime_ocr_compat import append_subocr_backend_arg, normalize_subocr_backend


def default_subocr_backend():
    value = (os.environ.get("SHUYING_SUBOCR_BACKEND", "").strip().lower() or "auto")
    if value in {"auto", "directml", "dml", "gpu"}:
        return "auto"
    return "cpu"


class SubtitleRuntimeOcrProcessStartMixin:
    def start_subocr_direct(
        self,
        anchors_only=False,
        video_path=None,
        from_batch=False,
        auto_anchor=False,
        auto_dialogue=False,
        compatibility_retry=False,
        backend=None,
        omit_backend_arg=False,
    ):
        if not auto_anchor:
            self.current_ocr_auto_dialogue = False
            self.current_ocr_dialogue_marking_requested = False
        video_path = (video_path or self.video_path.get()).strip()
        if not video_path:
            if auto_anchor:
                return
            messagebox.showinfo("提示", "请先选择要识别字幕的视频文件。")
            return
        if not Path(video_path).exists():
            if auto_anchor:
                return
            messagebox.showerror("视频不存在", "当前选择的视频文件找不到了，请重新选择。")
            return
        if self.subtitle_ocr_process and self.subtitle_ocr_process.poll() is None:
            if auto_anchor:
                return
            messagebox.showinfo("提示", "OCR 正在运行，请等当前任务完成。")
            return
        if self.subtitle_dialogue_export_running:
            if auto_anchor:
                return
            messagebox.showinfo("提示", "AI 正在标注对白，请等当前任务完成。")
            return
        if self.subtitle_auto_correction_running:
            if auto_anchor:
                return
            messagebox.showinfo("提示", "大模型正在听原声定稿，请等当前任务完成。")
            return

        subocr_dir = get_subocr_dir()
        if not subocr_dir:
            if auto_anchor:
                return
            messagebox.showerror("OCR 资源缺失", "没有找到望言 OCR 资源，请确认 extra_resources/subocr 文件夹还在。")
            self.set_subtitle_ocr_status("未找到望言 OCR 资源", failed=True)
            return
        if not get_subocr_runner_path():
            if auto_anchor:
                return
            messagebox.showerror("OCR 启动失败", "缺少后台识别文件 subocr_runner.py。")
            return

        self.cancel_auto_anchor_job()
        self.subtitle_cancel_requested = False
        self.cancel_subtitle_list_refresh()
        self.subtitle_ocr_failed = False
        requested_backend = normalize_subocr_backend(backend or default_subocr_backend())
        self.subtitle_ocr_backend = requested_backend
        self.subtitle_ocr_backend_arg_omitted = bool(omit_backend_arg)
        self.subtitle_ocr_retry_pending = False
        self.subtitle_ocr_last_error_payload = {}
        if not compatibility_retry:
            self.subtitle_ocr_retry_count = 0
            self.subtitle_ocr_backend_arg_compat_retry_used = False
        self.subtitle_ocr_launch_context = {
            "anchors_only": bool(anchors_only),
            "video_path": video_path,
            "from_batch": bool(from_batch),
            "auto_anchor": bool(auto_anchor),
            "auto_dialogue": bool(auto_dialogue),
            "omit_backend_arg": bool(omit_backend_arg),
        }
        self.subtitle_ocr_lines = []
        self.subtitle_ocr_line_set = set()
        self.subtitle_segments = []
        self.subtitle_segment_keys = set()
        self.subtitle_segment_text_count = 0
        self.subtitle_dialogue_marked_text = ""
        self.subtitle_dialogue_marked_path = ""
        self.subtitle_dialogue_marked_source = ""
        self.subtitle_audio_fusion_result_active = False
        self.clear_subtitle_anchor_boxes()
        self.subtitle_progress_ratio = 0.0
        self.subtitle_progress_target_ratio = 0.0
        self.subtitle_progress_cap_ratio = 0.0
        self.subtitle_progress_running = False
        self.subtitle_progress_display_text = ""
        self.subtitle_ocr_preview_last_at = 0.0
        self.subtitle_ocr_preview_last_seconds = -1.0
        self.reset_subtitle_line_progress()
        self.subtitle_batch_status_text = "分析中"
        self.subtitle_batch_status_color = "#746cff"
        self.current_ocr_video = video_path
        self.current_ocr_mode = "anchors" if anchors_only else "pipeline"
        self.current_ocr_auto_anchor = bool(auto_anchor)
        self.current_ocr_from_batch = bool(from_batch)
        self.batch_waiting_for_ocr_exit = False
        auto_dialogue_requested = bool(auto_dialogue and not anchors_only and not auto_anchor)
        self.current_ocr_auto_dialogue = auto_dialogue_requested
        self.current_ocr_dialogue_marking_requested = auto_dialogue_requested
        self.current_ocr_started_at = time.time()
        self.current_ocr_output_path = ""
        self.subtitle_completion_notified = False
        if not from_batch:
            self.batch_total = 1
            self.batch_index = 1
            self.batch_queue = []
        if self.video_path.get() != video_path:
            self.reset_video_player_state(clear_duration=True, clear_frame=True)
            self.video_path.set(video_path)
            self.subtitle_preview_image = None
            self.subtitle_preview_source = ""
            self.subtitle_preview_size = (0, 0)
            self.refresh_subtitle_status()
            self.schedule_video_duration_probe()
            self.schedule_subtitle_preview()
        elif self.video_source_width <= 0 or self.video_source_height <= 0:
            self.schedule_video_duration_probe()
        if not anchors_only:
            self.pending_subtitle_text = ""
            self.refresh_subtitle_list()
        if compatibility_retry and self.subtitle_ocr_backend == "cpu":
            start_status = "硬件加速未能完成，正在自动切换 CPU 继续识别"
        elif anchors_only:
            start_status = "正在启动锚点分析"
        elif auto_dialogue_requested:
            start_status = "正在启动字幕提取与对白标注"
        else:
            start_status = "正在启动字幕提取"
        self.set_subtitle_ocr_status(start_status, 0.0)
        if not auto_anchor:
            self.show_batch_progress_card(running=True)

        mode = "anchors" if anchors_only else "pipeline"
        fps = self.get_subtitle_ocr_fps()
        min_subtitle_ms = self.get_subtitle_min_ms()
        command = build_subocr_runner_command() + [
            "--video",
            video_path,
            "--subocr-dir",
            str(subocr_dir),
            "--mode",
            mode,
            "--fps",
            str(fps),
            "--min-subtitle-ms",
            str(min_subtitle_ms),
        ]
        append_subocr_backend_arg(command, self.subtitle_ocr_backend, omit_backend_arg=omit_backend_arg)
        append_subocr_acceleration_args(command)
        process_env = os.environ.copy()
        video_width = max(int(getattr(self, "video_source_width", 0) or 0), 0)
        video_height = max(int(getattr(self, "video_source_height", 0) or 0), 0)
        if video_width > 0 and video_height > 0:
            process_env["SHUYING_OCR_VIDEO_WIDTH"] = str(video_width)
            process_env["SHUYING_OCR_VIDEO_HEIGHT"] = str(video_height)
        process_env.setdefault("SHUYING_OCR_ANCHOR_MAX_SEC", "24")
        process_env.setdefault("SHUYING_OCR_ANCHOR_TIMEOUT_SEC", "18")
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        if os.name == "nt" and hasattr(subprocess, "ABOVE_NORMAL_PRIORITY_CLASS"):
            creationflags |= subprocess.ABOVE_NORMAL_PRIORITY_CLASS
        temporary_directory = create_subocr_temp_directory("shuying-subocr-task-")
        process_env["SHUYING_OCR_TEMP_PARENT"] = temporary_directory.name
        try:
            self.subtitle_ocr_process = subprocess.Popen(
                command,
                cwd=str(ocr_config.BASE_DIR),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creationflags,
                env=process_env,
            )
            self.subtitle_ocr_active_pid = getattr(self.subtitle_ocr_process, "pid", 0) or 0
            self.register_child_process(self.subtitle_ocr_process, "字幕提取OCR")
            self.append_backend_log(
                f"OCR 后台进程已启动 pid={self.subtitle_ocr_process.pid} "
                f"backend={self.subtitle_ocr_backend} backend_arg={'omitted' if omit_backend_arg else 'passed'}"
            )
        except OSError as error:
            temporary_directory.cleanup()
            self.subtitle_ocr_process = None
            self.current_ocr_auto_dialogue = False
            self.current_ocr_dialogue_marking_requested = False
            self.append_backend_log(f"OCR 后台进程启动失败：{error}", level="ERROR")
            self.set_subtitle_ocr_status("OCR 启动失败", failed=True)
            if not auto_anchor:
                self.show_batch_progress_card(running=False)
            messagebox.showerror("OCR 启动失败", f"后台识别无法启动：\n{error}")
            return False

        threading.Thread(target=self._read_subocr_output, args=(self.subtitle_ocr_process, temporary_directory), daemon=True).start()
        self.after(120, self._drain_subocr_queue)
        return True
