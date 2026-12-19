# -*- coding: utf-8 -*-
"""Backend console log append and formatting helpers."""

from __future__ import annotations

import re
import threading
import time
import tkinter as tk
from datetime import datetime

from shuying_app.ui.components.widgets import AvatarIcon, NavCard, ProviderChoiceButton, TopFlowItem

_deps = {}


def configure_backend_logs_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"backend console dependency not configured: {name}")
    return value


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class BackendLogsMixin:
    def sanitize_backend_user_text(self, text):
        text = str(text or "").strip()
        if not text:
            return ""
        replacements = {
            "述影": "述影",
            "modelApi": "AI服务",
            "modelapi": "AI服务",
            "scene-cut": "智能分镜",
            "scene_cut": "智能分镜",
            "ASR": "音频识别",
            "OCR/COR": "字幕校对",
            "OCR": "字幕识别",
            "COR": "字幕校对",
            "TransNetV2": "智能分镜",
            "ONNXRuntime": "加速引擎",
            "OpenCV": "本地解码",
            "Decord": "视频解码",
            "ASCII 工作副本": "临时工作文件",
            "CPU": "本地处理",
            "GPU": "显卡加速",
        }
        for source, target in replacements.items():
            text = text.replace(source, target)
        text = re.sub(r"\s*\|\s*(?:model_type|backend|engine|provider|device|线程|批量|内存压力|总内存|可用|显存|工作副本)[^|，。；\n]*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\b(?:RTX|NVIDIA|CUDA|DirectML|D3D12|NVDEC|PyNvVideoCodec|ffmpeg|subocr|funasr|faster-whisper)\b[^，。；|\n]*", "加速组件", text, flags=re.IGNORECASE)
        text = re.sub(r"\s{2,}", " ", text)
        text = re.sub(r"\s*\|\s*$", "", text)
        return text.strip()

    def append_backend_log(self, message, level="INFO"):
        text = str(message or "").strip()
        if not text:
            return
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            return
        formatted = [f"[{timestamp}][{level}] {line}" for line in lines]
        with getattr(self, "backend_log_lock", threading.Lock()):
            self.backend_log_lines.extend(formatted)
            overflow = len(self.backend_log_lines) - int(getattr(self, "backend_log_max_lines", 900) or 900)
            if overflow > 0:
                del self.backend_log_lines[:overflow]
        try:
            def schedule_backend_log_ui():
                self.backend_log_ui_schedule_job = None
                if hasattr(self, "request_backend_console_refresh"):
                    self.request_backend_console_refresh(350)
                elif hasattr(self, "schedule_backend_console_refresh"):
                    self.schedule_backend_console_refresh(350)
                else:
                    self.refresh_backend_console_text()

            if not getattr(self, "backend_log_ui_schedule_job", None):
                self.backend_log_ui_schedule_job = self.after(120, schedule_backend_log_ui)
        except tk.TclError:
            self.backend_log_ui_schedule_job = None
            pass

    def append_backend_status_log(self, source, message, level="INFO"):
        text = str(message or "").strip()
        if not text:
            return
        key = str(source or "status")
        cache = getattr(self, "backend_log_status_cache", {})
        if cache.get(key) == text:
            return
        cache[key] = text
        self.backend_log_status_cache = cache
        self.append_backend_log(text, level=level)

    def is_backend_console_summary_line(self, line):
        text = str(line or "")
        if not text:
            return False
        transient_patterns = (
            "已加入任务队列",
            "画面识别初始化中",
            "结果已保存至",
            "成功完成",
            " 使用 ",
            "第 1 次",
            "第 2 次",
            "捕获异常",
            "后重试",
        )
        if any(pattern in text for pattern in transient_patterns):
            return False
        if "[ERROR]" in text:
            return True
        summary_patterns = (
            "全感知任务启动",
            "视频源(video)",
            "识别模型(model)",
            "文案对话模型不稳定",
            "切换备用模型",
            "视频(video)",
            "分辨率",
            "帧率",
            "编码",
            "文件大小",
            "视频识别加速",
            "视频解码插件",
            "视频插件资源档",
            "场景检测引擎",
            "场景检测缓存命中",
            "分镜来源",
            "TransNetV2 模型接口",
            "TransNetV2 ONNXRuntime",
            "TransNetV2 解码",
            "TransNetV2 深度分镜完成",
            "TransNetV2 模型化分镜不可用",
            "场景切换点检测完成",
            "显卡",
            "驱动",
            "符合要求",
            "所有视频处理任务已完成",
            "OCR 处理完成",
            "字幕读取完成",
            "AI 请求失败",
        )
        return any(pattern in text for pattern in summary_patterns)

    def shorten_backend_console_line(self, line, limit=180):
        text = str(line or "").strip()
        if len(text) <= limit:
            return text
        return text[: max(int(limit) - 3, 1)].rstrip() + "..."

    def format_backend_progress_line(self, ratio, width=24):
        try:
            ratio = float(ratio)
        except (TypeError, ValueError):
            ratio = 0.0
        ratio = max(0.0, min(ratio, 1.0))
        width = max(int(width or 24), 8)
        filled = int(round(width * ratio))
        return "[" + "#" * filled + "-" * max(width - filled, 0) + f"] {ratio * 100:5.1f}%"

    def build_backend_live_progress_text(self):
        stage = str(getattr(self, "backend_live_progress_stage", "") or "全感知").strip()
        detail = str(getattr(self, "backend_live_progress_detail", "") or "").strip()
        level = str(getattr(self, "backend_live_progress_level", "") or "INFO").strip()
        ratio = max(0.0, min(float(getattr(self, "backend_live_progress_ratio", 0.0) or 0.0), 1.0))
        started_at = float(getattr(self, "video_copywriting_backend_started_at", 0.0) or 0.0)
        task_lines = self.build_backend_parallel_task_lines(current_stage=stage)
        is_full_sensing_live = started_at > 0 or bool(task_lines)
        stage_label = "全感知识别" if is_full_sensing_live else (stage if stage.startswith("全感知") else f"全感知·{stage}")
        stage_label = self.sanitize_backend_user_text(stage_label)
        lines = [
            f"[实时进度] {stage_label}",
            f"总进度：{self.format_backend_progress_line(ratio, width=30)}" if is_full_sensing_live else f"进度：{self.format_backend_progress_line(ratio, width=30)}",
        ]
        if started_at > 0:
            lines.append(f"耗时：已运行 {self.format_seconds(time.monotonic() - started_at)}")
        if is_full_sensing_live:
            if stage == "完成":
                lines.append("当前：全感知识别已完成" if ratio >= 0.999 else "当前：正在完成最后整理")
            elif stage == "失败":
                lines.append("当前：识别失败，请查看提示")
            else:
                if hasattr(self, "backend_user_progress_detail"):
                    current_text = self.backend_user_progress_detail(stage, detail, level)
                else:
                    current_text = self.sanitize_backend_user_text(detail) or self.sanitize_backend_user_text(stage)
                if str(level or "").upper() not in {"ERROR", "WARN", "WARNING"} and re.search(r"(?:已完成|返回|队列|补齐|片段)?\s*\d+\s*/\s*\d+", current_text):
                    current_text = "正在处理，请稍候"
                current_lines = [line.strip() for line in str(current_text or "").splitlines() if line.strip()]
                if current_lines:
                    lines.append(f"当前：{current_lines[0]}")
                    lines.extend(current_lines[1:])
            if task_lines:
                lines.append("")
                lines.append("步骤明细：")
                lines.extend(task_lines)
        elif detail:
            parts = [part.strip() for part in re.split(r"\s*\|\s*", detail) if part.strip()]
            if parts:
                lines.append(f"当前：{self.sanitize_backend_user_text(parts[0])}")
                if len(parts) > 1:
                    extra = self.sanitize_backend_user_text(" | ".join(parts[1:]))
                    if len(extra) > 150:
                        extra = extra[:147].rstrip() + "..."
                    if extra:
                        lines.append(f"进展：{extra}")
            else:
                detail_preview = self.sanitize_backend_user_text(detail)
                detail_preview = detail_preview[:150].rstrip() + "..." if len(detail_preview) > 150 else detail_preview
                lines.append(f"当前：{detail_preview}")
        return "\n".join(lines)
