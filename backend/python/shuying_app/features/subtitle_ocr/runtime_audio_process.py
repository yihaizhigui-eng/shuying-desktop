# -*- coding: utf-8 -*-
"""Subtitle OCR audio helper process and progress utilities."""

from __future__ import annotations

import math
import subprocess
import time
import tkinter as tk


def schedule_subtitle_status_from_worker(self, text, percent=None, failed=False, display_text=None):
    try:
        if percent is not None and not failed:
            self.after(0, lambda: self.set_subtitle_stage_progress(text, percent, status_text=text, display_text=display_text))
        else:
            self.after(0, lambda: self.set_subtitle_ocr_status(text, percent, failed=failed))
    except tk.TclError:
        pass


def run_subtitle_aux_process(
    self,
    command,
    timeout=None,
    stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT,
    creationflags=0,
    progress_callback=None,
    progress_interval=1.0,
):
    process = subprocess.Popen(
        command,
        stdout=stdout,
        stderr=stderr,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=creationflags,
    )
    self.register_child_process(process, "字幕辅助进程")
    lock = getattr(self, "subtitle_aux_process_lock", None)
    if lock is not None:
        with lock:
            processes = getattr(self, "subtitle_aux_processes", None)
            if not isinstance(processes, set):
                processes = set()
                self.subtitle_aux_processes = processes
            processes.add(process)
            self.subtitle_aux_process = process
    else:
        self.subtitle_aux_process = process
    started_at = time.monotonic()
    last_progress_at = 0.0
    try:
        while True:
            if getattr(self, "subtitle_cancel_requested", False):
                self.terminate_dialogue_process(process)
                raise RuntimeError("用户已终止字幕任务。")
            now = time.monotonic()
            if progress_callback and now - last_progress_at >= progress_interval:
                try:
                    progress_callback(max(now - started_at, 0.0))
                except Exception:
                    pass
                last_progress_at = now
            if timeout is not None and time.monotonic() - started_at > timeout:
                self.terminate_dialogue_process(process)
                raise subprocess.TimeoutExpired(command, timeout)
            try:
                stdout_data, stderr_data = process.communicate(timeout=0.25)
                return subprocess.CompletedProcess(command, process.returncode, stdout_data, stderr_data)
            except subprocess.TimeoutExpired:
                continue
    finally:
        if lock is not None:
            with lock:
                processes = getattr(self, "subtitle_aux_processes", set())
                processes.discard(process)
                if self.subtitle_aux_process is process:
                    self.subtitle_aux_process = next(iter(processes), None)
        elif self.subtitle_aux_process is process:
            self.subtitle_aux_process = None
        self.unregister_child_process(process)


def schedule_subtitle_audio_realtime_progress(self, label, elapsed, expected_seconds, overall_base, overall_span):
    expected_seconds = max(float(expected_seconds or 0.0), 1.0)
    raw_ratio = max(0.0, float(elapsed or 0.0) / expected_seconds)
    local_ratio = max(0.0, min(raw_ratio, 0.95))
    local_percent = max(1, min(95, int(math.floor(local_ratio * 100))))
    overall_ratio = overall_base + overall_span * local_ratio
    status_text = f"{label} {local_percent}%"
    if raw_ratio >= 0.95:
        status_text = f"{label} {local_percent}%（仍在处理）"
    self.schedule_subtitle_status_from_worker(
        status_text,
        overall_ratio,
        display_text=f"{local_percent}%",
    )
