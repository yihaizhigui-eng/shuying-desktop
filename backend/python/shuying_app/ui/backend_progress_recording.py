# -*- coding: utf-8 -*-
"""Backend progress recording and AI total progress helpers."""

from __future__ import annotations

import re
import threading
import time
import tkinter as tk
from datetime import datetime

from shuying_app.ui.components.widgets import AvatarIcon, NavCard, ProviderChoiceButton, TopFlowItem

_deps = {}


def configure_backend_progress_recording_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"backend console dependency not configured: {name}")
    return value


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class BackendProgressRecordingMixin:
        def append_video_copywriting_backend_progress(self, stage, ratio=None, detail="", task_id=None, force=False, level="INFO", task_key=None):
            if task_id is not None and task_id != getattr(self, "video_copywriting_task_id", None):
                return
            stage = str(stage or "全感知").strip()
            stage = {"\u5997\u60f0\u7609\u93b9\ue1bc\u5bd8": "桶证据包"}.get(stage, stage)
            detail = str(detail or "").strip()
            active_task_id = task_id or getattr(self, "video_copywriting_task_id", 0)
            unique_part = str(task_key or stage).strip() or stage
            stage_rollup_task_keys = {"frame-total", "visual-total", "bucket-total", "ai-total", "ai-fallback-queue"}
            display_task_key = stage if unique_part in stage_rollup_task_keys else unique_part
            cache_key = f"{active_task_id}:{stage}:{unique_part}"
            cache = getattr(self, "video_copywriting_backend_progress_cache", {}) or {}
            now = time.monotonic()
            if ratio is None:
                bucket = -1
                ratio_value = getattr(self, "backend_live_progress_target_ratio", 0.0)
            else:
                try:
                    ratio = max(0.0, min(float(ratio), 1.0))
                except (TypeError, ValueError):
                    ratio = 0.0
                ratio_value = ratio
                bucket = int(ratio * 1000)
            last = cache.get(cache_key)
            if not force and last:
                same_bucket = bucket == last.get("bucket")
                too_soon = now - float(last.get("time", 0.0) or 0.0) < 0.25
                if same_bucket and too_soon:
                    return
            cache[cache_key] = {"bucket": bucket, "time": now, "detail": detail}
            self.video_copywriting_backend_progress_cache = cache
            with getattr(self, "backend_log_lock", threading.Lock()):
                tasks = getattr(self, "backend_live_progress_tasks", {}) or {}
                event = {
                    "id": cache_key,
                    "task_id": active_task_id,
                    "stage": stage,
                    "task_key": display_task_key,
                    "ratio": ratio_value,
                    "detail": detail,
                    "level": str(level or "INFO"),
                    "time": now,
                    "clock": datetime.now().strftime("%H:%M:%S"),
                }
                tasks[cache_key] = {
                    **event,
                }
                events = list(getattr(self, "backend_live_progress_events", []) or [])
                events.append(event)
                if len(events) > 260:
                    events = events[-260:]
                self.backend_live_progress_events = events
                if len(tasks) > 160:
                    important_tasks = [
                        pair
                        for pair in tasks.items()
                        if str(pair[1].get("stage") or "") in {"AI批次识别", "AI批次校验修复", "AI单片段识别", "AI漏段补齐", "AI单片段补跑"}
                        or str(pair[1].get("level") or "").upper() == "ERROR"
                        or "失败" in str(pair[1].get("detail") or "")
                    ]
                    recent_tasks = sorted(tasks.items(), key=lambda pair: float(pair[1].get("time", 0.0) or 0.0))[-96:]
                    merged_tasks = {}
                    for key, item in important_tasks + recent_tasks:
                        merged_tasks[key] = item
                    tasks = dict(sorted(merged_tasks.items(), key=lambda pair: float(pair[1].get("time", 0.0) or 0.0))[-160:])
                self.backend_live_progress_tasks = tasks
                stage_history = getattr(self, "backend_live_progress_stage_history", {}) or {}
                should_update_stage_history = (
                    not task_key
                    or unique_part == stage
                    or unique_part in stage_rollup_task_keys
                )
                if should_update_stage_history:
                    stage_history[f"{active_task_id}:{stage}"] = {
                        **event,
                        "task_key": stage,
                    }
                    if len(stage_history) > 80:
                        stage_history = dict(sorted(stage_history.items(), key=lambda pair: float(pair[1].get("time", 0.0) or 0.0))[-80:])
                    self.backend_live_progress_stage_history = stage_history
                current_ratio = max(0.0, min(float(getattr(self, "backend_live_progress_ratio", 0.0) or 0.0), 1.0))
                try:
                    current_target_ratio = max(0.0, min(float(getattr(self, "backend_live_progress_target_ratio", current_ratio) or 0.0), 1.0))
                except (TypeError, ValueError):
                    current_target_ratio = current_ratio
                try:
                    current_cap_ratio = max(0.0, min(float(getattr(self, "backend_live_progress_cap_ratio", current_target_ratio) or 0.0), 1.0))
                except (TypeError, ValueError):
                    current_cap_ratio = current_target_ratio
                previous_progress_task_id = getattr(self, "backend_live_progress_task_id", None)
                is_new_progress_task = previous_progress_task_id is not None and previous_progress_task_id != active_task_id
                if previous_progress_task_id is None:
                    self.backend_live_progress_task_id = active_task_id
                elif is_new_progress_task:
                    current_ratio = 0.0
                    current_target_ratio = 0.0
                    current_cap_ratio = 0.0
                    self.backend_live_progress_ratio = 0.0
                    self.backend_live_progress_target_ratio = 0.0
                    self.backend_live_progress_cap_ratio = 0.0
                    self.backend_live_progress_last_animation_at = 0.0
                    self.backend_live_progress_task_id = active_task_id
                reset_total_progress = force and ratio_value <= 0 and stage in {"准备"}
                stage_cap_value = self.get_backend_total_progress_cap(stage, ratio_value, detail)
                previous_stage = str(getattr(self, "backend_live_progress_stage", "") or "").strip()
                late_non_final_stage = (
                    previous_stage == "完成"
                    and stage not in {"完成", "失败"}
                    and stage_cap_value < 0.999
                )
                if late_non_final_stage:
                    current_ratio = min(current_ratio, max(stage_cap_value - 0.006, 0.0))
                    current_target_ratio = min(current_target_ratio, stage_cap_value)
                    current_cap_ratio = min(current_cap_ratio, stage_cap_value)
                if reset_total_progress:
                    current_ratio = 0.0
                    self.backend_live_progress_ratio = 0.0
                    self.backend_live_progress_last_animation_at = 0.0
                    total_target_ratio = 0.0
                    total_cap_ratio = stage_cap_value
                elif stage == "完成":
                    total_target_ratio = 1.0
                    total_cap_ratio = 1.0
                elif stage == "失败":
                    total_target_ratio = max(current_ratio, current_target_ratio)
                    total_cap_ratio = total_target_ratio
                else:
                    total_target_ratio = max(current_ratio, current_target_ratio, ratio_value)
                    if late_non_final_stage:
                        total_target_ratio = min(total_target_ratio, stage_cap_value)
                    total_cap_ratio = max(current_cap_ratio, total_target_ratio, stage_cap_value)
                self.backend_live_progress_ratio = min(current_ratio, total_target_ratio)
                self.backend_live_progress_target_ratio = total_target_ratio
                self.backend_live_progress_cap_ratio = total_cap_ratio
                self.backend_live_progress_stage = stage
                self.backend_live_progress_detail = detail
                self.backend_live_progress_level = str(level or "INFO")
                self.backend_live_progress_text_dirty = True
                if (
                    force
                    or stage in {"完成", "失败"}
                    or not str(getattr(self, "backend_live_progress_text", "") or "").strip()
                    or now - float(getattr(self, "backend_live_progress_text_built_at", 0.0) or 0.0) >= 0.65
                ):
                    if hasattr(self, "rebuild_backend_live_progress_text_if_needed"):
                        self.rebuild_backend_live_progress_text_if_needed(force=True)
                    else:
                        self.backend_live_progress_text = self.build_backend_live_progress_text()
                        self.backend_live_progress_text_dirty = False
                        self.backend_live_progress_text_built_at = now
            self.sync_video_copywriting_progress_card_from_backend(
                stage,
                detail,
                active_task_id,
                level=level,
                force=force,
            )
            try:
                def schedule_backend_ui():
                    self.backend_progress_ui_schedule_job = None
                    self.schedule_backend_live_progress_animation()
                    if hasattr(self, "request_backend_console_refresh"):
                        self.request_backend_console_refresh(650)
                    elif hasattr(self, "schedule_backend_console_refresh"):
                        self.schedule_backend_console_refresh(650)
                    else:
                        self.refresh_backend_console_text()

                if not getattr(self, "backend_progress_ui_schedule_job", None):
                    self.backend_progress_ui_schedule_job = self.after(150, schedule_backend_ui)
            except tk.TclError:
                self.backend_progress_ui_schedule_job = None
                pass

        def format_video_copywriting_frontend_percent(self, value):
            try:
                value = max(0.0, min(float(value), 1.0)) * 100.0
            except (TypeError, ValueError):
                value = 0.0
            if abs(value - round(value)) < 0.05:
                return f"{int(round(value))}%"
            return f"{value:.1f}%"

        def build_video_copywriting_frontend_progress_text(self, stage, detail):
            stage = str(stage or "").strip()
            detail = str(detail or "").strip()
            if stage == "完成":
                return "识别完成"
            if stage == "失败":
                return "识别失败"
            if hasattr(self, "backend_user_stage_label"):
                user_stage = self.backend_user_stage_label(stage)
            else:
                user_stage = stage or "识别中"
            if stage in {"AI批量全感知识别", "AI批次识别", "AI批次校验修复", "AI缓存复用", "AI单片段识别", "AI漏段补齐", "AI单片段补跑"}:
                for pattern in (
                    r"已完成\s*(\d+)\s*/\s*(\d+)",
                    r"返回\s*(\d+)\s*/\s*(\d+)",
                    r"补齐\s*(\d+)\s*/\s*(\d+)",
                    r"队列\s*(\d+)\s*/\s*(\d+)",
                    r"已复用\s*(\d+)\s*/\s*(\d+)",
                    r"命中断点缓存\s*(\d+)\s*/\s*(\d+)",
                    r"片段\s*(\d+)\s*/\s*(\d+)",
                ):
                    match = re.search(pattern, detail)
                    if match:
                        return f"{user_stage} {match.group(1)}/{match.group(2)}"
            if stage in {"桶证据包", "桶视频证据", "桶同步txt", "本地视频桶", "项目级证据包", "切片处理", "全感知抽帧", "本地视觉特征"}:
                stage_ratio = self.extract_backend_detail_ratio(stage, detail) if hasattr(self, "extract_backend_detail_ratio") else None
                if stage_ratio is not None:
                    return f"{user_stage} {self.format_video_copywriting_frontend_percent(stage_ratio)}"
            return user_stage or "识别中"

        def sync_video_copywriting_progress_card_from_backend(self, stage, detail, task_id, level="INFO", force=False):
            if task_id is not None and task_id != getattr(self, "video_copywriting_task_id", None):
                return
            if not hasattr(self, "set_video_copywriting_progress"):
                return
            stage = str(stage or "").strip()
            frontend_stages = {
                "准备",
                "视频检查",
                "并行证据准备",
                "检测场景切换点",
                "本地模型分镜",
                "画面字幕识别",
                "音频对白识别",
                "对白文字校对",
                "切片处理",
                "全感知抽帧",
                "本地视觉特征",
                "桶证据包",
                "桶视频证据",
                "桶同步txt",
                "本地视频桶",
                "项目级证据包",
                "AI批量全感知识别",
                "AI批次识别",
                "AI批次校验修复",
                "AI缓存复用",
                "AI单片段识别",
                "AI漏段补齐",
                "AI单片段补跑",
                "聚合上下文",
                "完成",
                "失败",
            }
            if stage not in frontend_stages:
                return
            if getattr(self, "video_copywriting_progress_done", False) and stage not in {"完成", "失败"}:
                return
            try:
                total_ratio = max(0.0, min(float(getattr(self, "backend_live_progress_target_ratio", 0.0) or 0.0), 1.0))
            except (TypeError, ValueError):
                total_ratio = 0.0
            try:
                cap_ratio = max(total_ratio, min(float(getattr(self, "backend_live_progress_cap_ratio", total_ratio) or total_ratio), 1.0))
            except (TypeError, ValueError):
                cap_ratio = total_ratio
            detail_text = str(detail or "").replace("\n", " | ").strip()
            if hasattr(self, "backend_user_progress_detail"):
                hint = self.backend_user_progress_detail(stage, detail_text, level)
            else:
                hint = detail_text
            if stage == "完成":
                text = "识别完成"
                color = "#66f2a6"
                running = False
                total_ratio = 1.0
                cap_ratio = 1.0
            elif stage == "失败":
                text = "识别失败"
                color = getattr(self, "colors", {}).get("red", "#ff6b6b") if isinstance(getattr(self, "colors", {}), dict) else "#ff6b6b"
                running = False
            else:
                text = self.build_video_copywriting_frontend_progress_text(stage, detail_text)
                color = "#ffd863" if str(level or "").upper() in {"WARN", "WARNING"} else "#c6d2e2"
                running = True
            payload = {
                "total_ratio": total_ratio,
                "text": text,
                "hint": hint,
                "color": color,
                "cap_ratio": cap_ratio,
                "running": running,
            }
            self.video_copywriting_frontend_progress_pending = payload

            def apply_pending_progress():
                self.video_copywriting_frontend_progress_job = None
                pending = getattr(self, "video_copywriting_frontend_progress_pending", None)
                if not isinstance(pending, dict):
                    return
                self.video_copywriting_frontend_progress_pending = None
                self.set_video_copywriting_progress(
                    pending["total_ratio"],
                    pending["text"],
                    hint=pending["hint"],
                    color=pending["color"],
                    cap=pending["cap_ratio"],
                    running=pending["running"],
                    immediate=True,
                )

            try:
                existing_job = getattr(self, "video_copywriting_frontend_progress_job", None)
                if existing_job and stage in {"完成", "失败"}:
                    try:
                        self.after_cancel(existing_job)
                    except tk.TclError:
                        pass
                    existing_job = None
                    self.video_copywriting_frontend_progress_job = None
                if not existing_job:
                    delay = 20 if stage in {"完成", "失败"} or force else 140
                    self.video_copywriting_frontend_progress_job = self.after(delay, apply_pending_progress)
            except tk.TclError:
                self.video_copywriting_frontend_progress_job = None

        def refresh_video_copywriting_ai_total_progress(
            self,
            clip_results,
            total,
            recognition_start,
            prepare_span,
            ai_span,
            reused_clips,
            task_id,
            detail="",
            force=False,
        ):
            if task_id != getattr(self, "video_copywriting_task_id", None):
                return
            try:
                total = max(int(total or 0), 1)
            except (TypeError, ValueError):
                total = 1
            completed = min(len(clip_results or {}), total)
            reused_clips = max(int(reused_clips or 0), 0)
            pending = max(total - completed, 0)
            done_progress = recognition_start + prepare_span + (completed / max(total, 1)) * ai_span
            detail_text = str(detail or "").strip()
            if detail_text:
                detail_text = f" | {detail_text}"
            unit_label = str(getattr(self, "video_copywriting_ai_unit_label", "") or "片段").strip() or "片段"
            self.append_video_copywriting_backend_progress(
                "AI批量全感知识别",
                done_progress,
                f"已完成 {completed}/{total} 个{unit_label} | 待处理 {pending} | 已复用 {reused_clips}{detail_text}",
                task_id=task_id,
                force=force,
                task_key="ai-total",
            )
            self.video_copywriting_ai_total_frontend_pending = {
                "completed": completed,
                "total": total,
                "done_progress": done_progress,
                "reused_clips": reused_clips,
                "pending": pending,
                "unit_label": unit_label,
            }

            def apply_ai_total_frontend_progress():
                self.video_copywriting_ai_total_frontend_job = None
                pending_payload = getattr(self, "video_copywriting_ai_total_frontend_pending", None)
                if not isinstance(pending_payload, dict):
                    return
                self.video_copywriting_ai_total_frontend_pending = None
                self.set_video_copywriting_progress(
                    pending_payload["done_progress"],
                    f"AI理解剧情 {pending_payload['completed']}/{pending_payload['total']}",
                    hint=(
                        f"实时统计已完成{pending_payload['unit_label']}，"
                        f"待处理 {pending_payload['pending']} 个，已复用 {pending_payload['reused_clips']} 个"
                    ),
                    cap=min(pending_payload["done_progress"] + 0.015, 0.91),
                    running=True,
                    immediate=True,
                )

            try:
                if not getattr(self, "video_copywriting_ai_total_frontend_job", None):
                    self.video_copywriting_ai_total_frontend_job = self.after(
                        80 if force else 260,
                        apply_ai_total_frontend_progress,
                    )
            except tk.TclError:
                self.video_copywriting_ai_total_frontend_job = None
