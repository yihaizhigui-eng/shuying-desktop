# -*- coding: utf-8 -*-
"""Subtitle OCR event handling."""

from __future__ import annotations

import json
import math
from tkinter import messagebox

from .runtime_ocr_process_config import format_subocr_acceleration_diagnostic
from .runtime_ocr_compat import is_subocr_backend_arg_unsupported, normalize_subocr_backend


class SubtitleRuntimeOcrProcessEventsMixin:
    def _can_retry_subocr_with_cpu(self):
        return bool(
            str(getattr(self, "subtitle_ocr_backend", "auto") or "auto") == "auto"
            and int(getattr(self, "subtitle_ocr_retry_count", 0) or 0) < 1
            and not getattr(self, "subtitle_cancel_requested", False)
            and not getattr(self, "app_closing", False)
            and getattr(self, "subtitle_ocr_launch_context", None)
        )

    def _restart_subocr_with_cpu(self, payload=None):
        if not self._can_retry_subocr_with_cpu():
            return False
        context = dict(getattr(self, "subtitle_ocr_launch_context", {}) or {})
        if not context:
            return False
        self.subtitle_ocr_retry_count = int(getattr(self, "subtitle_ocr_retry_count", 0) or 0) + 1
        self.subtitle_ocr_retry_pending = False
        self.subtitle_ocr_last_error_payload = {}
        self.subtitle_ocr_process = None
        self.subtitle_ocr_active_pid = 0
        self.append_backend_log("OCR 硬件加速进程未能完成，正在自动切换 CPU 兼容模式重试", level="WARNING")
        self.set_subtitle_ocr_status("硬件加速未能完成，正在自动切换 CPU 继续识别")
        self.update_batch_progress_card(running=True, status_text="切换 CPU 兼容模式")

        def restart():
            started = self.start_subocr_direct(
                anchors_only=context.get("anchors_only", False),
                video_path=context.get("video_path"),
                from_batch=context.get("from_batch", False),
                auto_anchor=context.get("auto_anchor", False),
                auto_dialogue=context.get("auto_dialogue", False),
                compatibility_retry=True,
                backend="cpu",
            )
            if started is False:
                self.subtitle_ocr_failed = True

        self.after(0, restart)
        return True

    def _can_retry_subocr_without_backend_arg(self, payload=None):
        payload = payload or getattr(self, "subtitle_ocr_last_error_payload", {}) or {}
        return bool(
            self._looks_like_backend_arg_compat_failure(payload)
            and not getattr(self, "subtitle_ocr_backend_arg_compat_retry_used", False)
            and not getattr(self, "subtitle_cancel_requested", False)
            and not getattr(self, "app_closing", False)
            and getattr(self, "subtitle_ocr_launch_context", None)
        )

    def _looks_like_backend_arg_compat_failure(self, payload):
        if is_subocr_backend_arg_unsupported(payload):
            return True
        try:
            return_code = int((payload or {}).get("returncode", 0))
        except (TypeError, ValueError):
            return False
        if return_code not in {1, 2}:
            return False
        if normalize_subocr_backend(getattr(self, "subtitle_ocr_backend", "")) != "cpu":
            return False
        if getattr(self, "subtitle_ocr_backend_arg_omitted", False):
            return False
        tail = (payload or {}).get("output_tail") or []
        if isinstance(tail, str):
            tail = [tail]
        return not any(str(item or "").strip() for item in tail)

    def _restart_subocr_without_backend_arg(self, payload=None):
        if not self._can_retry_subocr_without_backend_arg(payload):
            return False
        context = dict(getattr(self, "subtitle_ocr_launch_context", {}) or {})
        if not context:
            return False
        backend = normalize_subocr_backend(getattr(self, "subtitle_ocr_backend", "cpu") or "cpu")
        self.subtitle_ocr_backend_arg_compat_retry_used = True
        self.subtitle_ocr_retry_pending = False
        self.subtitle_ocr_last_error_payload = {}
        self.subtitle_ocr_process = None
        self.subtitle_ocr_active_pid = 0
        self.append_backend_log(
            "OCR 客户包入口不支持新版 --backend 参数，正在使用旧版兼容命令自动重试",
            level="WARNING",
        )
        self.set_subtitle_ocr_status("OCR 正在切换旧版兼容命令继续识别")
        self.update_batch_progress_card(running=True, status_text="兼容命令重试")

        def restart():
            started = self.start_subocr_direct(
                anchors_only=context.get("anchors_only", False),
                video_path=context.get("video_path"),
                from_batch=context.get("from_batch", False),
                auto_anchor=context.get("auto_anchor", False),
                auto_dialogue=context.get("auto_dialogue", False),
                compatibility_retry=True,
                backend=backend,
                omit_backend_arg=True,
            )
            if started is False:
                self.subtitle_ocr_failed = True

        self.after(0, restart)
        return True

    def _format_subocr_exit_reason(self, return_code):
        unsigned_code = int(return_code) & 0xFFFFFFFF
        if unsigned_code in {1, 2}:
            return f"OCR 后台识别组件没有正常启动（错误码 0x{unsigned_code:08X}）"
        known = {
            0xC0000005: "原生 OCR 或显卡驱动发生访问冲突",
            0xC000001D: "客户 CPU 不支持当前原生库使用的指令集",
            0xC000009A: "系统内存或显存不足",
            0xC00000FD: "原生组件发生栈溢出",
            0xC0000135: "OCR 依赖的 DLL 运行库没有加载成功",
            0xC0000142: "OCR 原生 DLL 初始化失败",
            0xC0000409: "原生组件触发安全检查并被 Windows 终止",
        }
        reason = known.get(unsigned_code, "OCR 原生进程异常退出")
        return f"{reason}（错误码 0x{unsigned_code:08X}）"

    def _format_subocr_failure_details(self, payload):
        return_code = int(payload.get("returncode", 0))
        details = [self._format_subocr_exit_reason(return_code)]
        if is_subocr_backend_arg_unsupported(payload):
            details.append("检测到客户包 OCR 组件版本偏旧，不支持新版运行参数；软件已尝试使用兼容命令。")
        useful_lines = []
        ignored_fragments = (
            '"event": "progress"',
            "start predet",
            "start predet while",
            "subocr deinit",
            "open decoder with cpu cores",
        )
        for raw in reversed(payload.get("output_tail") or []):
            line = str(raw or "").strip()
            if not line or any(fragment in line.casefold() for fragment in ignored_fragments):
                continue
            try:
                item = json.loads(line)
            except (TypeError, json.JSONDecodeError):
                item = None
            if isinstance(item, dict):
                if item.get("event") in {"progress", "diagnostic", "subtitle"}:
                    continue
                line = str(item.get("message") or "").strip()
            if line and line not in useful_lines:
                useful_lines.append(line)
            if len(useful_lines) >= 3:
                break
        if useful_lines:
            details.append("后台最后信息：" + "；".join(reversed(useful_lines)))
        else:
            details.append("后台没有返回更多信息，软件已保存诊断日志。")
        log_path = str(payload.get("log_path") or "").strip()
        if log_path:
            details.append(f"诊断日志：{log_path}")
        return "\n".join(details)

    def _handle_subocr_event(self, payload):
        event = payload.get("event")
        if getattr(self, "subtitle_cancel_requested", False):
            if event == "exit":
                self.subtitle_ocr_process = None
                self.current_ocr_auto_anchor = False
            return
        if event == "status":
            self.set_subtitle_ocr_status(payload.get("message", "OCR 正在处理"))
        elif event == "diagnostic":
            self.append_backend_log(format_subocr_acceleration_diagnostic(payload))
        elif event == "log":
            message = str(payload.get("message") or "").strip()
            if message:
                self.append_backend_log(f"OCR 原生输出：{message}")
        elif event == "progress":
            stage_name = "正在分析字幕区域" if payload.get("stage") == "anchors" else "正在提取字幕"
            stage = payload.get("stage")
            percent = float(payload.get("percent", 0.0))
            total_percent = self.map_subocr_stage_progress(stage, percent)
            speed = float(payload.get("wall_speed_up", payload.get("speed_up", 0.0)))
            speed_text = f" · {speed:.1f}x" if speed > 0 else ""
            self.sync_subocr_preview_from_progress(payload)
            if stage == "pipeline":
                self.subtitle_progress_display_text = f"{max(0, min(99, int(math.floor(percent * 100))))}%"
                if getattr(self, "subtitle_line_progress_video_ratio", 0.0) <= 0 and self.get_subtitle_line_progress_count() <= 0:
                    self.subtitle_progress_ratio = 0.0
                    self.subtitle_progress_target_ratio = 0.0
                    self.subtitle_progress_cap_ratio = 0.0
                    self.update_subtitle_progress_percent_label()
                    self.draw_batch_progress_bar()
                self.subtitle_line_progress_video_ratio = max(
                    getattr(self, "subtitle_line_progress_video_ratio", 0.0),
                    max(0.0, min(percent, 1.0)),
                )
                self.set_subtitle_ocr_status(f"{stage_name}{speed_text}")
            else:
                self.set_subtitle_ocr_status(f"{stage_name}{speed_text}", total_percent)
            status = "分析中" if stage == "anchors" else f"已识别 {self.get_subtitle_line_progress_count()} 条"
            self.update_batch_progress_card(running=True, status_text=status)
        elif event == "anchors":
            count = int(payload.get("count", 0))
            self.append_backend_log(f"OCR 锚点分析完成：找到 {count} 个字幕区域")
            self.set_subtitle_anchor_boxes(payload.get("anchors", []))
            progress = 1.0 if self.current_ocr_mode == "anchors" else self.map_subocr_stage_progress("anchors", 1.0)
            self.set_subtitle_ocr_status(f"锚点分析完成，找到 {count} 个字幕区域", progress)
        elif event == "reset_subtitles":
            self.subtitle_audio_fusion_result_active = False
            self.subtitle_ocr_lines = []
            self.subtitle_ocr_line_set = set()
            self.subtitle_segments = []
            self.subtitle_segment_keys = set()
            self.subtitle_segment_text_count = 0
            self.pending_subtitle_text = ""
            self.reset_subtitle_line_progress()
            self.refresh_subtitle_list()
            self.set_subtitle_ocr_status(payload.get("message", "正在切换字幕区域重试"))
            self.update_batch_progress_card(running=True, status_text="切换字幕区域")
        elif event == "subtitle":
            subtitle = payload.get("subtitle")
            changed = False
            if subtitle:
                subtitle = self.normalize_subtitle_segment(subtitle)
                if subtitle.get("texts"):
                    key = (int(subtitle.get("start_us", 0)), int(subtitle.get("end_us", 0)), tuple(subtitle.get("texts", [])))
                    if not getattr(self, "subtitle_segment_keys", None):
                        self.subtitle_segment_keys = {
                            (int(item.get("start_us", 0)), int(item.get("end_us", 0)), tuple(item.get("texts", [])))
                            for item in self.subtitle_segments
                        }
                    if key not in self.subtitle_segment_keys:
                        self.subtitle_segments.append(subtitle)
                        self.subtitle_segment_keys.add(key)
                        self.subtitle_segment_text_count += len(self.prune_subtitle_noise_texts(subtitle.get("texts", [])))
                        changed = True
            if not getattr(self, "subtitle_ocr_line_set", None):
                self.subtitle_ocr_line_set = set(self.subtitle_ocr_lines)
            for line in payload.get("lines", []):
                line = self.clean_subtitle_payload_line(line)
                if line and line not in self.subtitle_ocr_line_set:
                    self.subtitle_ocr_lines.append(line)
                    self.subtitle_ocr_line_set.add(line)
                    changed = True
            if changed:
                self.pending_subtitle_text = "\n".join(self.subtitle_ocr_lines)
                self.schedule_subtitle_list_refresh()
            self.update_subtitle_progress_from_lines(running=True)
        elif event == "done":
            message = payload.get("message", "OCR 已完成")
            self.append_backend_log(f"OCR 处理完成：{message}")
            text = payload.get("text", "").strip()
            if text:
                self.finish_subocr_text(text, message)
            else:
                self.set_subtitle_ocr_status(message, 1.0)
                if self.current_ocr_mode == "anchors" and not self.current_ocr_auto_anchor:
                    self.show_batch_progress_card(running=False)
        elif event == "error":
            self.subtitle_ocr_last_error_payload = dict(payload or {})
            if self._restart_subocr_without_backend_arg(payload):
                return
            if payload.get("retryable") and self._can_retry_subocr_with_cpu():
                self.subtitle_ocr_retry_pending = True
                message = payload.get("message", "OCR 硬件后端未能完成")
                self.append_backend_log(f"OCR 将自动切换 CPU：{message}", level="WARNING")
                self.set_subtitle_ocr_status("硬件后端异常，准备切换 CPU 兼容模式")
                return
            self.subtitle_ocr_failed = True
            self.current_ocr_auto_dialogue = False
            self.current_ocr_dialogue_marking_requested = False
            if self.current_ocr_from_batch:
                self.batch_dialogue_export_enabled = False
            message = payload.get("message", "OCR 识别失败")
            self.append_backend_log(f"OCR 识别失败：{message}", level="ERROR")
            self.set_subtitle_ocr_status(message, failed=True)
            if not self.current_ocr_auto_anchor:
                messagebox.showwarning("OCR 未完成", message)
        elif event == "exit":
            return_code = int(payload.get("returncode", 0))
            self.append_backend_log(
                f"OCR 后台进程退出 returncode={return_code} backend={payload.get('backend') or self.subtitle_ocr_backend}"
            )
            if return_code != 0 and (
                getattr(self, "subtitle_ocr_retry_pending", False)
                or (not self.subtitle_ocr_failed and self._can_retry_subocr_with_cpu())
            ):
                if self._restart_subocr_with_cpu(payload):
                    return
            if return_code != 0 and self._restart_subocr_without_backend_arg(payload):
                return
            if return_code != 0 and not self.subtitle_ocr_failed:
                self.subtitle_ocr_failed = True
                self.current_ocr_auto_dialogue = False
                self.current_ocr_dialogue_marking_requested = False
                details = self._format_subocr_failure_details(payload)
                self.append_backend_log(f"OCR 识别中断：{details}", level="ERROR")
                self.set_subtitle_ocr_status("OCR 识别中断，已生成诊断信息", failed=True)
                if not self.current_ocr_auto_anchor:
                    prefix = (
                        "这次 OCR 没有识别完成。软件已自动尝试 CPU 兼容模式，并保存了诊断信息。\n\n"
                        if self.subtitle_ocr_backend == "cpu"
                        else "这次 OCR 没有识别完成，软件已保存诊断信息。\n\n"
                    )
                    suffix = "\n\n请重新点击“开始提取”；如果仍然失败，把上面的诊断日志路径发给客服。"
                    messagebox.showwarning("OCR 未完成", prefix + details + suffix)
            self.subtitle_ocr_process = None
            self.subtitle_ocr_active_pid = 0
            self.current_ocr_auto_anchor = False
            self.cancel_batch_ocr_exit_watch()
            waiting_for_exit = bool(getattr(self, "batch_waiting_for_ocr_exit", False))
            if waiting_for_exit:
                self.batch_waiting_for_ocr_exit = False
            if return_code == 0 and not self.subtitle_ocr_failed:
                if waiting_for_exit and self.start_next_batch_extract_if_ready():
                    return
                if self.start_next_batch_extract_if_ready():
                    return
                elif self.is_subtitle_worker_running():
                    self.show_batch_progress_card(running=True)
                else:
                    self.subtitle_progress_display_text = ""
                    self.set_subtitle_ocr_status(self.subtitle_run_status_text or "字幕提取完成", 1.0)
                    self.show_batch_progress_card(running=False)
