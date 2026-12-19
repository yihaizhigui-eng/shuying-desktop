# -*- coding: utf-8 -*-
"""Backend progress task line formatting."""

from __future__ import annotations

import re
import threading
import time
import tkinter as tk
from datetime import datetime

from shuying_app.ui.components.widgets import AvatarIcon, NavCard, ProviderChoiceButton, TopFlowItem
from shuying_app.ui.backend_progress_recovery import (
    filter_recovered_backend_transport_issues,
    is_backend_transport_recovering_notice,
)

_deps = {}


def configure_backend_progress_lines_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"backend console dependency not configured: {name}")
    return value


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class BackendProgressLinesMixin:
        def rebuild_backend_live_progress_text_if_needed(self, force=False, min_interval=0.65):
            now = time.monotonic()
            last_at = float(getattr(self, "backend_live_progress_text_built_at", 0.0) or 0.0)
            dirty = bool(getattr(self, "backend_live_progress_text_dirty", True))
            if not force and not dirty and now - last_at < float(min_interval or 0.65):
                return str(getattr(self, "backend_live_progress_text", "") or "")
            text = self.build_backend_live_progress_text()
            self.backend_live_progress_text = text
            self.backend_live_progress_text_dirty = False
            self.backend_live_progress_text_built_at = now
            return text

        def backend_user_stage_label(self, stage):
            stage = str(stage or "任务").strip()
            stage_map = {
                "准备": "准备素材",
                "视频检查": "检查视频",
                "并行证据准备": "准备素材",
                "检测场景切换点": "分析画面",
                "本地模型分镜": "分析画面",
                "画面字幕识别": "读取字幕",
                "音频对白识别": "识别对白",
                "对白文字校对": "核对对白",
                "99%质量自检": "质量检查",
                "切片处理": "整理片段",
                "全感知抽帧": "提取画面",
                "本地视觉特征": "分析画面",
                "桶证据包": "准备证据包",
                "桶视频证据": "准备视频证据",
                "桶同步txt": "同步文本证据",
                "本地视频桶": "准备本地证据",
                "项目级证据包": "整理证据包",
                "AI批量全感知识别": "AI理解剧情",
                "AI批次识别": "AI理解剧情",
                "AI批次校验修复": "校验结果",
                "AI缓存复用": "复用进度",
                "AI单片段识别": "补充识别",
                "AI漏段补齐": "补齐内容",
                "AI单片段补跑": "补充识别",
                "聚合上下文": "整理结果",
                "完成": "完成",
                "失败": "失败",
            }
            return stage_map.get(stage, stage)

        def backend_user_progress_detail(self, stage, detail, level="INFO"):
            stage = str(stage or "")
            detail = str(detail or "").strip()
            level_text = str(level or "").upper()
            if is_backend_transport_recovering_notice({"stage": stage, "detail": detail, "level": level_text}):
                reason = self.sanitize_backend_user_text(detail) if hasattr(self, "sanitize_backend_user_text") else detail
                return f"视频证据传输正在自动恢复，等待后续完成确认 | {reason}".strip(" |")
            if level_text in {"ERROR", "WARN", "WARNING"} or "失败" in detail:
                return self.backend_user_problem_detail(stage, detail, level_text)
            if any(word in detail for word in ("缓存命中", "已复用", "已跳过", "已完成", "直接生成文案")):
                return self.sanitize_backend_user_text(detail) if hasattr(self, "sanitize_backend_user_text") else detail
            if stage in {"准备", "视频检查", "并行证据准备"}:
                return "正在准备识别所需素材"
            if stage in {"检测场景切换点", "本地模型分镜", "全感知抽帧", "本地视觉特征"}:
                return "正在分析画面变化"
            if stage == "画面字幕识别":
                return "正在读取画面字幕"
            if stage in {"音频对白识别", "对白文字校对"}:
                return "正在核对原声对白"
            if stage in {"桶证据包", "桶视频证据", "本地视频桶"}:
                match = re.search(r"(?:小视频|视频|剧情桶视频)\s*(\d+)\s*/\s*(\d+)", detail)
                if match:
                    return f"正在准备视频证据 {match.group(1)}/{match.group(2)}"
                match = re.search(r"txt\s*(\d+)\s*/\s*(\d+)", detail, flags=re.IGNORECASE)
                if match:
                    return f"正在准备文本证据 {match.group(1)}/{match.group(2)}"
                return "正在准备识别证据包"
            if stage == "桶同步txt":
                match = re.search(r"(?:同名txt|txt)\s*(?:同步完成\s*)?(\d+)\s*/\s*(\d+)", detail, flags=re.IGNORECASE)
                if match:
                    return f"正在同步文本证据 {match.group(1)}/{match.group(2)}"
                return "正在同步文本证据"
            if stage == "项目级证据包":
                return "正在整理全片证据包"
            if stage in {"AI批量全感知识别", "AI批次识别"}:
                match = re.search(r"(?:已完成\s*)?(\d+)\s*/\s*(\d+)", detail)
                if match:
                    return f"AI正在理解剧情 {match.group(1)}/{match.group(2)}"
                return "AI正在理解剧情"
            if stage in {"AI批次校验修复", "AI漏段补齐", "AI单片段补跑", "AI单片段识别"}:
                return "正在补齐和校验结果"
            if stage == "AI缓存复用":
                return "正在复用已完成进度"
            if stage == "聚合上下文":
                return "正在整理识别结果"
            if stage == "完成":
                return "识别已完成"
            if stage == "失败":
                return "识别失败，请查看提示"
            if hasattr(self, "sanitize_backend_user_text"):
                return self.sanitize_backend_user_text(detail)
            return detail

        def backend_user_problem_detail(self, stage, detail, level="ERROR"):
            stage_label = self.backend_user_stage_label(stage)
            reason = str(detail or "").replace("\r", " ").replace("\n", " | ").strip()
            if hasattr(self, "sanitize_backend_user_text"):
                reason = self.sanitize_backend_user_text(reason)
            try:
                reason = redact_ai_secret(reason)
            except Exception:
                pass
            reason = re.sub(r"(sk-[A-Za-z0-9_-]{5})[A-Za-z0-9_-]{8,}", r"\1***", reason)
            reason = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._-]{12,}", r"\1***", reason)
            reason = re.sub(r"https?://\S+", "[链接已隐藏]", reason)
            reason = re.sub(r"(?i)(api[-_ ]?key|token|secret|authorization)\s*[:=]\s*[^|，。；\s]+", r"\1=***", reason)
            reason = re.sub(r"\s{2,}", " ", reason).strip(" |")
            if not reason:
                reason = "没有返回具体错误信息"
            if len(reason) > 220:
                reason = reason[:217].rstrip() + "..."
            severity = "警告" if str(level or "").upper() in {"WARN", "WARNING"} else "问题"
            return "\n".join(
                [
                    f"处理遇到{severity}，正在自动恢复",
                    f"阶段：{stage_label}",
                    f"原因：{reason}",
                    "建议：若连续失败，请检查 API 令牌、模型权限、网络或聚合平台 URL",
                ]
            )

        def build_backend_parallel_task_lines(self, current_stage=""):
            tasks = getattr(self, "backend_live_progress_tasks", {}) or {}
            stage_history = getattr(self, "backend_live_progress_stage_history", {}) or {}
            if not tasks and not stage_history:
                return []
            current_task_id = getattr(self, "video_copywriting_task_id", 0)
            now = time.monotonic()
            candidate_items = []
            for item in tasks.values():
                if int(item.get("task_id", 0) or 0) != current_task_id:
                    continue
                stage = str(item.get("stage") or "").strip()
                if not stage:
                    continue
                age = now - float(item.get("time", 0.0) or 0.0)
                if age > 900 and stage != current_stage:
                    continue
                candidate_items.append(dict(item))
            for item in stage_history.values():
                if int(item.get("task_id", 0) or 0) != current_task_id:
                    continue
                stage = str(item.get("stage") or "").strip()
                if not stage:
                    continue
                candidate_items.append(dict(item))
            stage_items = {}
            ordered_extra_items = []
            for item in filter_recovered_backend_transport_issues(candidate_items):
                stage = str(item.get("stage") or "").strip()
                current = stage_items.get(stage)
                if str(item.get("task_key") or stage) == stage:
                    if current is None or float(item.get("time", 0.0) or 0.0) >= float(current.get("time", 0.0) or 0.0):
                        stage_items[stage] = item
                else:
                    ordered_extra_items.append(item)
            priority = {
                "准备": 1,
                "视频检查": 2,
                "并行证据准备": 10,
                "检测场景切换点": 20,
                "本地模型分镜": 21,
                "画面字幕识别": 30,
                "音频对白识别": 40,
                "切片处理": 50,
                "全感知抽帧": 60,
                "本地视觉特征": 61,
                "AI批量全感知识别": 70,
                "AI批次识别": 72,
                "AI批次校验修复": 73,
                "AI缓存复用": 71,
                "AI单片段识别": 74,
                "AI漏段补齐": 75,
                "AI单片段补跑": 76,
                "聚合上下文": 80,
                "完成": 90,
                "失败": 90,
            }
            items = sorted(stage_items.values(), key=lambda item: (priority.get(str(item.get("stage") or ""), 500), float(item.get("time", 0.0) or 0.0)))
            if ordered_extra_items:
                sticky_extra_items = []
                normal_extra_items = []
                for item in ordered_extra_items:
                    stage = str(item.get("stage") or "").strip()
                    level = str(item.get("level") or "").strip().upper()
                    detail = str(item.get("detail") or "")
                    if stage in {"AI批次识别", "AI批次校验修复", "AI单片段识别", "AI漏段补齐", "AI单片段补跑"} or level == "ERROR" or "失败" in detail:
                        sticky_extra_items.append(item)
                    else:
                        normal_extra_items.append(item)

                def extra_sort_key(item):
                    detail = str(item.get("detail") or "")
                    match = re.search(r"批次\s*(\d+)(?:\s*-\s*(\d+))?", detail)
                    if match:
                        return (priority.get(str(item.get("stage") or ""), 500), int(match.group(1)), float(item.get("time", 0.0) or 0.0))
                    return (priority.get(str(item.get("stage") or ""), 500), 10**9, float(item.get("time", 0.0) or 0.0))

                normal_extra_items.sort(key=lambda item: float(item.get("time", 0.0) or 0.0))
                sticky_extra_items.sort(key=lambda item: float(item.get("time", 0.0) or 0.0))
                sticky_error_items = [
                    item
                    for item in sticky_extra_items
                    if str(item.get("level") or "").strip().upper() == "ERROR"
                    or "失败" in str(item.get("detail") or "")
                    or "重试" in str(item.get("detail") or "")
                ]
                sticky_active_items = [
                    item
                    for item in sticky_extra_items
                    if item not in sticky_error_items
                    and not any(word in str(item.get("detail") or "") for word in ("已完成", "命中缓存", "返回"))
                ]
                sticky_done_items = [
                    item
                    for item in sticky_extra_items
                    if item not in sticky_error_items and item not in sticky_active_items
                ]
                selected_sticky_items = {}
                for item in sticky_done_items[-3:] + sticky_active_items[-4:] + sticky_error_items[-6:]:
                    selected_sticky_items[id(item)] = item
                sticky_extra_items = sorted(selected_sticky_items.values(), key=extra_sort_key)
                items.extend(normal_extra_items[-2:])
                items.extend(sticky_extra_items)
            if not items:
                return []
            output = []
            compact_by_stage = {}
            for item in items:
                stage = str(item.get("stage") or "任务").strip()
                detail = str(item.get("detail") or "").strip()
                level = str(item.get("level") or "INFO").strip()
                ratio = max(0.0, min(float(item.get("ratio", 0.0) or 0.0), 1.0))
                display_ratio = self.get_backend_task_display_ratio(stage, ratio, detail, level)
                user_stage = self.backend_user_stage_label(stage)
                user_detail = self.backend_user_progress_detail(stage, detail.replace("\n", " | "), level)
                user_detail = " | ".join(line.strip() for line in str(user_detail or "").splitlines() if line.strip())
                raw_detail = detail.replace("\n", " | ")
                try:
                    raw_detail = redact_ai_secret(raw_detail)
                except Exception:
                    pass
                if hasattr(self, "sanitize_backend_user_text"):
                    raw_detail = self.sanitize_backend_user_text(raw_detail)
                raw_detail = re.sub(r"\s{2,}", " ", raw_detail).strip(" |")
                if raw_detail and raw_detail not in user_detail:
                    user_detail = f"{user_detail} | {raw_detail}".strip(" |")
                if len(user_detail) > 150:
                    user_detail = user_detail[:147].rstrip() + "..."
                current = compact_by_stage.get(user_stage)
                if current is None or display_ratio >= current[0]:
                    compact_by_stage[user_stage] = (display_ratio, user_detail)
            ordered_labels = [
                "准备素材",
                "检查视频",
                "分析画面",
                "读取字幕",
                "识别对白",
                "核对对白",
                "提取画面",
                "AI理解剧情",
                "补充识别",
                "校验结果",
                "整理结果",
                "完成",
                "失败",
            ]
            ordered_items = []
            for label in ordered_labels:
                if label in compact_by_stage:
                    ordered_items.append((label, *compact_by_stage.pop(label)))
            for label, value in compact_by_stage.items():
                ordered_items.append((label, *value))
            for label, display_ratio, user_detail in ordered_items:
                prefix = f"- {label} {display_ratio * 100:5.1f}%"
                output.append(f"{prefix} {user_detail}".rstrip())
            return output
