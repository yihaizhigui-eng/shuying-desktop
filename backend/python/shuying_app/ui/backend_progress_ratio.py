# -*- coding: utf-8 -*-
"""Backend progress ratio calculation helpers."""

from __future__ import annotations

import re
import threading
import time
import tkinter as tk
from datetime import datetime

from shuying_app.ui.components.widgets import AvatarIcon, NavCard, ProviderChoiceButton, TopFlowItem

_deps = {}


def configure_backend_progress_ratio_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"backend console dependency not configured: {name}")
    return value


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class BackendProgressRatioMixin:
        def get_backend_task_display_ratio(self, stage, global_ratio, detail="", level="INFO"):
            stage = str(stage or "").strip()
            detail = str(detail or "").strip()
            if stage == "失败":
                return 1.0
            if stage == "完成":
                return 1.0
            if stage in {"AI单片段识别", "AI漏段补齐", "AI单片段补跑"}:
                explicit_ratio = self.extract_backend_detail_ratio(stage, detail)
                if explicit_ratio is not None:
                    return explicit_ratio
                if any(word in detail for word in ("完成", "失败")):
                    return 1.0
                return 0.0
            explicit_ratio = self.extract_backend_detail_ratio(stage, detail)
            if explicit_ratio is not None:
                return explicit_ratio
            done_words = ("完成", "已完成", "已就绪", "成功", "符合要求", "已启用", "未启用", "跳过")
            if any(word in detail for word in done_words):
                return 1.0
            try:
                global_ratio = max(0.0, min(float(global_ratio), 1.0))
            except (TypeError, ValueError):
                global_ratio = 0.0
            ranges = {
                "准备": (0.0, 0.06),
                "视频检查": (0.02, 0.05),
                "并行证据准备": (0.06, 0.06),
                "检测场景切换点": (0.06, 0.18),
                "本地模型分镜": (0.06, 0.18),
                "画面字幕识别": (0.22, 0.34),
                "音频对白识别": (0.36, 0.39),
                "切片处理": (0.18, 0.22),
                "全感知抽帧": (0.39, 0.59),
                "本地视觉特征": (0.39, 0.59),
                "桶证据包": (0.54, 0.66),
                "桶视频证据": (0.54, 0.66),
                "桶同步txt": (0.91, 0.965),
                "项目级证据包": (0.94, 0.985),
                "AI批量全感知识别": (0.59, 0.90),
                "聚合上下文": (0.94, 0.985),
            }
            start, end = ranges.get(stage, (0.0, 1.0))
            if end <= start:
                return 1.0 if global_ratio >= end else 0.0
            return max(0.0, min((global_ratio - start) / (end - start), 1.0))

        def extract_backend_detail_ratio(self, stage, detail):
            text = str(detail or "")
            if str(stage or "").strip() == "全感知抽帧":
                clip_match = re.search(r"片段\s*(\d+)\s*/\s*(\d+)", text)
                frame_match = re.search(r"抽帧\s*(\d+)\s*/\s*(\d+)", text)
                if clip_match and frame_match:
                    try:
                        clip_index = max(float(clip_match.group(1)), 1.0)
                        clip_total = max(float(clip_match.group(2)), 1.0)
                        frame_done = max(float(frame_match.group(1)), 0.0)
                        frame_total = max(float(frame_match.group(2)), 1.0)
                        frame_ratio = max(0.0, min(frame_done / frame_total, 1.0))
                        return max(0.0, min(((clip_index - 1.0) + frame_ratio) / clip_total, 1.0))
                    except (TypeError, ValueError):
                        pass
            percent_matches = re.findall(r"(\d+(?:\.\d+)?)\s*[%%％]", text)
            if percent_matches:
                try:
                    return max(0.0, min(float(percent_matches[-1]) / 100.0, 1.0))
                except (TypeError, ValueError):
                    pass
            keyword_patterns = {
                "切片处理": (r"切割视频片段\s*(\d+)\s*/\s*(\d+)", r"本地切片完成\s*(\d+)\s*/\s*(\d+)"),
                "全感知抽帧": (r"抽帧\s*(\d+)\s*/\s*(\d+)",),
                "本地视觉特征": (r"特征帧\s*(\d+)\s*/\s*(\d+)", r"片段\s*(\d+)\s*/\s*(\d+)"),
                "桶证据包": (r"小视频\s*(\d+)\s*/\s*(\d+)", r"视频\s*(\d+)\s*/\s*(\d+)", r"txt\s*(\d+)\s*/\s*(\d+)"),
                "桶视频证据": (r"小视频\s*(\d+)\s*/\s*(\d+)", r"剧情桶视频\s*(\d+)\s*/\s*(\d+)", r"视频\s*(\d+)\s*/\s*(\d+)"),
                "桶同步txt": (r"同名txt\s*(?:同步完成\s*)?(\d+)\s*/\s*(\d+)", r"txt\s*(\d+)\s*/\s*(\d+)"),
                "本地视频桶": (r"小视频\s*(\d+)\s*/\s*(\d+)", r"txt\s*(\d+)\s*/\s*(\d+)"),
                "AI批量全感知识别": (r"已完成\s*(\d+)\s*/\s*(\d+)",),
                "AI细分视频识别": (r"已完成\s*(\d+)\s*/\s*(\d+)", r"命中断点缓存\s*(\d+)\s*/\s*(\d+)"),
                "AI剧情桶断点重跑": (r"剧情桶\s*(\d+)\s*/\s*(\d+)",),
                "AI批次识别": (r"返回\s*(\d+)\s*/\s*(\d+)",),
                "AI批次校验修复": (r"补齐\s*(\d+)\s*/\s*(\d+)",),
                "AI缓存复用": (r"片段\s*(\d+)\s*/\s*(\d+)",),
                "AI单片段识别": (r"队列\s*(\d+)\s*/\s*(\d+)",),
                "AI漏段补齐": (r"队列\s*(\d+)\s*/\s*(\d+)",),
                "AI单片段补跑": (r"队列\s*(\d+)\s*/\s*(\d+)",),
            }
            patterns = keyword_patterns.get(stage, ())
            for pattern in patterns:
                match = re.search(pattern, text, flags=re.IGNORECASE)
                if match:
                    try:
                        done = max(float(match.group(1)), 0.0)
                        total = max(float(match.group(2)), 1.0)
                        return max(0.0, min(done / total, 1.0))
                    except (TypeError, ValueError):
                        continue
            return None

        def get_backend_total_progress_cap(self, stage, ratio_value, detail=""):
            stage = str(stage or "").strip()
            try:
                ratio_value = max(0.0, min(float(ratio_value), 1.0))
            except (TypeError, ValueError):
                ratio_value = 0.0
            if stage == "完成":
                return 1.0
            if stage == "失败":
                return ratio_value
            caps = {
                "准备": 0.055,
                "视频检查": 0.06,
                "并行证据准备": 0.18,
                "检测场景切换点": 0.18,
                "本地模型分镜": 0.18,
                "画面字幕识别": 0.34,
                "音频对白识别": 0.39,
                "切片处理": 0.22,
                "全感知抽帧": 0.59,
                "本地视觉特征": 0.59,
                "桶证据包": 0.59,
                "桶视频证据": 0.66,
                "桶同步txt": 0.965,
                "AI批量全感知识别": 0.91,
                "AI批次识别": 0.91,
                "AI批次校验修复": 0.91,
                "AI缓存复用": 0.91,
                "AI单片段识别": 0.91,
                "AI漏段补齐": 0.91,
                "AI单片段补跑": 0.91,
                "聚合上下文": 0.985,
                "项目级证据包": 0.985,
            }
            return max(ratio_value, caps.get(stage, ratio_value))
