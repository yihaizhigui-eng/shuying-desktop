# -*- coding: utf-8 -*-
"""Subtitle OCR stdout queue draining."""

from __future__ import annotations

import json
import os
import queue
import tempfile
from datetime import datetime
from pathlib import Path


SUBOCR_OUTPUT_TAIL_LINES = 80


def write_subocr_failure_log(return_code, output_tail, video_path="", backend="", backend_arg_omitted=False):
    try:
        log_root = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "ShuYingAI" / "logs"
        log_root.mkdir(parents=True, exist_ok=True)
        log_path = log_root / f"ocr_failure_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.log"
        lines = [
            "application: ShuYingAI",
            "component: subtitle_ocr",
            f"returncode: {return_code}",
            f"backend: {backend or 'unknown'}",
            f"backend_arg: {'omitted' if backend_arg_omitted else 'passed'}",
            f"video: {video_path}",
            "",
            "output_tail:",
            *(output_tail or []),
        ]
        log_path.write_text("\n".join(lines), encoding="utf-8", errors="replace")
        return str(log_path)
    except OSError:
        return ""


class SubtitleRuntimeOcrProcessQueueMixin:
    def _read_subocr_output(self, process, temporary_directory=None):
        process_pid = getattr(process, "pid", 0) or 0
        output_tail = []
        try:
            if process.stdout:
                for line in process.stdout:
                    clean_line = line.rstrip("\r\n")
                    if clean_line:
                        output_tail.append(clean_line)
                        if len(output_tail) > SUBOCR_OUTPUT_TAIL_LINES:
                            del output_tail[: len(output_tail) - SUBOCR_OUTPUT_TAIL_LINES]
                    self.subtitle_ocr_queue.put((process_pid, clean_line))
            return_code = process.wait()
        except Exception as error:
            message = str(error)
            output_tail.append(message)
            self.subtitle_ocr_queue.put(
                (
                    process_pid,
                    json.dumps(
                        {
                            "event": "error",
                            "message": message,
                            "category": "output_reader",
                            "retryable": True,
                        },
                        ensure_ascii=False,
                    ),
                )
            )
            return_code = -1
        finally:
            if temporary_directory is not None:
                if process.poll() is None:
                    self.terminate_dialogue_process(process)
                temporary_directory.cleanup()
            self.unregister_child_process(process)
        backend = str(getattr(self, "subtitle_ocr_backend", "") or "")
        backend_arg_omitted = bool(getattr(self, "subtitle_ocr_backend_arg_omitted", False))
        log_path = ""
        if return_code != 0:
            log_path = write_subocr_failure_log(
                return_code,
                output_tail,
                video_path=str(getattr(self, "current_ocr_video", "") or ""),
                backend=backend,
                backend_arg_omitted=backend_arg_omitted,
            )
        self.subtitle_ocr_queue.put(
            (
                process_pid,
                json.dumps(
                    {
                        "event": "exit",
                        "returncode": return_code,
                        "backend": backend,
                        "backend_arg_omitted": backend_arg_omitted,
                        "output_tail": output_tail,
                        "log_path": log_path,
                    },
                    ensure_ascii=False,
                ),
            )
        )


    def _drain_subocr_queue(self):
        while True:
            try:
                item = self.subtitle_ocr_queue.get_nowait()
            except queue.Empty:
                break
            if isinstance(item, tuple) and len(item) == 2:
                process_pid, raw = item
            else:
                process_pid, raw = 0, item
            active_pid = getattr(self, "subtitle_ocr_active_pid", 0) or 0
            if active_pid and process_pid and process_pid != active_pid:
                continue
            if not raw:
                continue
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                payload = {"event": "log", "message": raw}
            self._handle_subocr_event(payload)

        if self.subtitle_ocr_process:
            self.after(120, self._drain_subocr_queue)
