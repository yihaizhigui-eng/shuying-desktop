# -*- coding: utf-8 -*-
"""Backend console window and refresh helpers."""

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


def configure_backend_window_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"backend console dependency not configured: {name}")
    return value


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class BackendWindowMixin:
    def has_backend_console_surface(self):
        text_widget = getattr(self, "backend_console_text", None)
        if text_widget is not None and text_widget.winfo_exists():
            return True
        canvas = getattr(self, "backend_console_canvas", None)
        return bool(canvas is not None and canvas.winfo_exists())

    def format_backend_console_display_line(self, line, limit=180):
        text = str(line or "").strip()
        text = re.sub(r"^\[[^\]]+\]\[(?:INFO|DEBUG|WARNING)\]\s*", "", text)
        if hasattr(self, "sanitize_backend_user_text"):
            text = self.sanitize_backend_user_text(text)
        return self.shorten_backend_console_line(text, limit)

    def is_backend_console_benign_fallback_line(self, line):
        raw = str(line or "").strip()
        if not raw:
            return True
        match = re.match(r"^\[([^\]]+)\]\[([^\]]+)\]\s*(.*)$", raw)
        level = ""
        body = raw
        if match:
            _occurred_at, level, body = match.groups()
        level = level.upper()
        if level in {"ERROR", "WARNING", "WARN"}:
            return False
        normalized = body
        if hasattr(self, "sanitize_backend_user_text"):
            normalized = self.sanitize_backend_user_text(normalized)
        benign_markers = (
            "视频识别加速",
            "视频解码插件",
            "场景检测引擎",
            "硬件解码优先",
            "必要时使用",
            "自动回退",
            "兼容解码",
            "继续尝试其他通道",
        )
        if "当前 AI 通道账号级不可用" in normalized or "已停止" in normalized:
            return False
        return any(marker in normalized for marker in benign_markers) and (
            "自动回退" in normalized
            or "兼容解码" in normalized
            or "必要时使用" in normalized
            or "继续尝试其他通道" in normalized
        )

    def parse_backend_console_issue_line(self, line):
        raw = str(line or "").strip()
        if not raw or not ("[ERROR]" in raw or "失败" in raw or "重试" in raw or "不可用" in raw):
            return None
        if self.is_backend_console_benign_fallback_line(raw):
            return None
        match = re.match(r"^\[([^\]]+)\]\[([^\]]+)\]\s*(.*)$", raw)
        occurred_at = ""
        level = ""
        body = raw
        if match:
            occurred_at, level, body = match.groups()
        if level and level.upper() not in {"ERROR", "WARNING", "WARN", "INFO"}:
            return None
        body = body.replace("\r", " ").replace("\n", " | ").strip()
        try:
            body = redact_ai_secret(body)
        except Exception:
            pass
        if hasattr(self, "sanitize_backend_user_text"):
            body = self.sanitize_backend_user_text(body)
        body = re.sub(r"\s{2,}", " ", body).strip(" |")
        if not body:
            return None
        title = body
        reason = ""
        if "：" in body:
            title, reason = body.split("：", 1)
        elif ": " in body:
            title, reason = body.split(": ", 1)
        title = self.shorten_backend_console_line(title.strip(), 120)
        reason = self.shorten_backend_console_line(reason.strip(), 260)
        action = "已记录问题，等待当前流程继续处理"
        if "自动重试" in body or "重试" in body:
            action = "正在自动重试；若连续出现，请检查网络、API令牌、模型权限或聚合平台地址"
        elif "切换备用" in body or "备用模型" in body:
            action = "正在切换备用模型或备用通道"
        elif "不可用" in body or "已停止" in body:
            action = "当前通道已停止，请检查账号/API令牌/模型权限后再继续"
        elif "失败" in body:
            action = "流程已捕获失败原因，请按原因排查后重试"
        return {
            "time": occurred_at,
            "title": title or "后台捕获到问题",
            "reason": reason or "后台没有返回更具体的错误原因",
            "action": action,
            "signature": body,
        }

    def build_backend_console_alert_lines(self, lines):
        recent_lines = [str(line or "") for line in list(lines or [])[-80:]]
        has_error = any(("[ERROR]" in line or "失败" in line) and not self.is_backend_console_benign_fallback_line(line) for line in recent_lines)
        if not has_error:
            return []
        issues = []
        seen = set()
        for line in reversed(recent_lines):
            issue = self.parse_backend_console_issue_line(line)
            if not issue or issue["signature"] in seen:
                continue
            seen.add(issue["signature"])
            issues.append(issue)
            if len(issues) >= 3:
                break
        if not issues:
            return ["提示：后台检测到问题，但当前错误没有返回详细文本"]
        issues.reverse()
        stage = str(getattr(self, "backend_live_progress_stage", "") or "").strip()
        if stage and hasattr(self, "backend_user_stage_label"):
            stage = self.backend_user_stage_label(stage)
        output = ["提示：后台捕获到问题，下面是最近错误明细"]
        if stage:
            output.append(f"当前阶段：{stage}")
        for index, issue in enumerate(issues, 1):
            output.append(f"错误{index}：{issue['title']}")
            if issue["time"]:
                output.append(f"时间：{issue['time']}")
            output.append(f"原因：{issue['reason']}")
            output.append(f"处理：{issue['action']}")
        return output

    def schedule_backend_console_refresh(self, delay=900):
        delay_ms = max(int(delay or 900), 250)
        due_at = time.monotonic() + delay_ms / 1000.0
        existing_job = getattr(self, "backend_console_refresh_job", None)
        if existing_job:
            existing_due_at = float(getattr(self, "backend_console_refresh_due_at", 0.0) or 0.0)
            if existing_due_at and existing_due_at <= due_at:
                return
            try:
                self.after_cancel(existing_job)
            except tk.TclError:
                pass
            self.backend_console_refresh_job = None
        try:
            self.backend_console_refresh_job = self.after(delay_ms, self.refresh_backend_console_tick)
            self.backend_console_refresh_due_at = due_at
        except tk.TclError:
            self.backend_console_refresh_job = None
            self.backend_console_refresh_due_at = 0.0

    def request_backend_console_refresh(self, delay=160):
        if not self.has_backend_console_surface():
            return
        self.schedule_backend_console_refresh(delay)

    def cancel_backend_console_refresh(self):
        job = getattr(self, "backend_console_refresh_job", None)
        if job:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        self.backend_console_refresh_job = None
        self.backend_console_refresh_due_at = 0.0

    def refresh_backend_console_tick(self):
        self.backend_console_refresh_job = None
        self.backend_console_refresh_due_at = 0.0
        if not self.has_backend_console_surface():
            return
        with getattr(self, "backend_log_lock", threading.Lock()):
            has_stage = bool(str(getattr(self, "backend_live_progress_stage", "") or "").strip())
            if has_stage:
                if hasattr(self, "rebuild_backend_live_progress_text_if_needed"):
                    self.rebuild_backend_live_progress_text_if_needed(force=True)
                else:
                    self.backend_live_progress_text = self.build_backend_live_progress_text()
        self.refresh_backend_console_text()
        self.schedule_backend_console_refresh(900)

    def refresh_backend_console_text(self):
        canvas = getattr(self, "backend_console_canvas", None)
        if canvas is not None and canvas.winfo_exists():
            self.refresh_backend_console_waterfall()
            return
        text_widget = getattr(self, "backend_console_text", None)
        if not text_widget or not text_widget.winfo_exists():
            return
        try:
            previous_yview = text_widget.yview()
            previous_top_index = text_widget.index("@0,0")
            was_at_bottom = float(previous_yview[1]) >= 0.995
        except tk.TclError:
            previous_yview = (0.0, 1.0)
            previous_top_index = "1.0"
            was_at_bottom = True
        with getattr(self, "backend_log_lock", threading.Lock()):
            lines = list(getattr(self, "backend_log_lines", []))
            if str(getattr(self, "backend_live_progress_stage", "") or "").strip():
                if hasattr(self, "rebuild_backend_live_progress_text_if_needed"):
                    self.rebuild_backend_live_progress_text_if_needed(min_interval=0.65)
                else:
                    self.backend_live_progress_text = self.build_backend_live_progress_text()
            live_progress = str(getattr(self, "backend_live_progress_text", "") or "").strip()
        display_lines = []
        if live_progress:
            display_lines.extend(
                self.format_backend_console_display_line(line, 220)
                for line in live_progress.splitlines()
                if str(line or "").strip()
            )
            alert_lines = self.build_backend_console_alert_lines(lines)
            if alert_lines:
                display_lines.append("")
                display_lines.extend(alert_lines)
        else:
            visible_limit = 24
            display_lines = [self.format_backend_console_display_line(line, 140) for line in lines[-visible_limit:]]
        content = "\n".join(display_lines).rstrip()
        rendered_text = f"{content}\n" if content else ""
        if rendered_text == getattr(self, "backend_console_rendered_text", ""):
            return
        text_widget.configure(state=tk.NORMAL)
        text_widget.delete("1.0", tk.END)
        if rendered_text:
            text_widget.insert("1.0", rendered_text)
        text_widget.configure(state=tk.DISABLED)
        self.backend_console_rendered_text = rendered_text
        try:
            if was_at_bottom:
                text_widget.yview_moveto(1.0)
            else:
                try:
                    text_widget.yview(previous_top_index)
                except tk.TclError:
                    text_widget.yview_moveto(max(0.0, min(float(previous_yview[0]), 1.0)))
        except (tk.TclError, TypeError, ValueError):
            pass

    def build_backend_console_waterfall_items(self):
        with getattr(self, "backend_log_lock", threading.Lock()):
            lines = list(getattr(self, "backend_log_lines", []) or [])
            task_id = getattr(self, "video_copywriting_task_id", 0)
            events = [
                dict(item)
                for item in list(getattr(self, "backend_live_progress_events", []) or [])
                if int(item.get("task_id", 0) or 0) == int(task_id or 0)
            ]
            tasks = [
                dict(item)
                for item in (getattr(self, "backend_live_progress_tasks", {}) or {}).values()
                if int(item.get("task_id", 0) or 0) == int(task_id or 0)
            ]
            stage = str(getattr(self, "backend_live_progress_stage", "") or "").strip()
            detail = str(getattr(self, "backend_live_progress_detail", "") or "").strip()
            level = str(getattr(self, "backend_live_progress_level", "") or "INFO").strip()
            ratio = max(0.0, min(float(getattr(self, "backend_live_progress_ratio", 0.0) or 0.0), 1.0))
            started_at = float(getattr(self, "video_copywriting_backend_started_at", 0.0) or 0.0)

        task_source_items = sorted(
            filter_recovered_backend_transport_issues(tasks),
            key=lambda item: float(item.get("time", 0.0) or 0.0),
        )[-90:]
        stage_priority = {
            "准备": 1,
            "视频检查": 2,
            "并行证据准备": 10,
            "检测场景切换点": 20,
            "本地模型分镜": 21,
            "画面字幕识别": 30,
            "音频对白识别": 40,
            "对白文字校对": 41,
            "切片处理": 50,
            "全感知抽帧": 60,
            "本地视觉特征": 61,
            "桶证据包": 62,
            "桶视频证据": 63,
            "桶同步txt": 64,
            "本地视频桶": 65,
            "项目级证据包": 66,
            "AI缓存复用": 70,
            "AI批量全感知识别": 71,
            "AI批次识别": 72,
            "AI批次校验修复": 73,
            "AI单片段识别": 74,
            "AI漏段补齐": 75,
            "AI单片段补跑": 76,
            "聚合上下文": 80,
            "完成": 90,
            "失败": 91,
        }
        source_items = sorted(
            task_source_items,
            key=lambda item: (
                stage_priority.get(str(item.get("stage") or ""), 500),
                str(item.get("stage") or ""),
                str(item.get("task_key") or ""),
                str(item.get("id") or ""),
            ),
        )
        if not source_items:
            source_items = filter_recovered_backend_transport_issues(events[-60:])
        source_items = self.compact_backend_waterfall_source_items(source_items)
        items = []
        for index, item in enumerate(source_items):
            stage_name = str(item.get("stage") or "任务").strip()
            raw_detail = str(item.get("detail") or "").replace("\r", " ").replace("\n", " | ").strip()
            item_level = str(item.get("level") or "INFO").upper()
            try:
                raw_detail = redact_ai_secret(raw_detail)
            except Exception:
                pass
            clean_detail = self.sanitize_backend_user_text(raw_detail) if hasattr(self, "sanitize_backend_user_text") else raw_detail
            clean_detail = re.sub(r"\s{2,}", " ", clean_detail).strip(" |")
            user_detail = self.backend_user_progress_detail(stage_name, raw_detail, item_level) if hasattr(self, "backend_user_progress_detail") else clean_detail
            user_detail = " | ".join(line.strip() for line in str(user_detail or "").splitlines() if line.strip())
            detail_lines = []
            if user_detail:
                detail_lines.append(f"说明：{user_detail}")
            if clean_detail and clean_detail not in user_detail:
                detail_lines.append(f"执行：{clean_detail}")
            if not detail_lines:
                detail_lines.append("执行：等待后台返回更具体的执行信息")
            item_ratio = max(0.0, min(float(item.get("ratio", 0.0) or 0.0), 1.0))
            display_ratio = self.get_backend_task_display_ratio(stage_name, item_ratio, raw_detail, item_level) if hasattr(self, "get_backend_task_display_ratio") else item_ratio
            status = "running"
            if is_backend_transport_recovering_notice(item):
                status = "warn"
            elif item_level in {"ERROR"} or "失败" in raw_detail:
                status = "error"
            elif item_level in {"WARN", "WARNING"}:
                status = "warn"
            elif display_ratio >= 0.999 or any(word in raw_detail for word in ("已完成", "完成", "成功", "符合要求", "已启用", "跳过")):
                status = "done"
            clock = str(item.get("clock") or "").strip()
            elapsed = ""
            if started_at > 0 and float(item.get("time", 0.0) or 0.0) > 0:
                elapsed = f"+{self.format_seconds(max(0.0, float(item.get('time', 0.0) or 0.0) - started_at))}"
            task_key = str(item.get("task_key") or "").strip()
            label = self.backend_user_stage_label(stage_name) if hasattr(self, "backend_user_stage_label") else stage_name
            subtitle = stage_name if not task_key or task_key == stage_name else f"{stage_name} / {task_key}"
            stable_id = str(item.get("id") or "").strip()
            if not stable_id:
                stable_id = f"{int(item.get('task_id', 0) or 0)}:{stage_name}:{task_key or stage_name}"
            items.append(
                {
                    "id": stable_id,
                    "title": label,
                    "subtitle": subtitle,
                    "detail": "\n".join(detail_lines),
                    "ratio": display_ratio,
                    "clock": clock,
                    "elapsed": elapsed,
                    "status": status,
                    "level": item_level,
                }
            )

        if not items:
            recent_lines = [line for line in lines[-80:] if str(line or "").strip()]
            for index, line in enumerate(recent_lines[-40:]):
                match = re.match(r"^\[([^\]]+)\]\[([^\]]+)\]\s*(.*)$", str(line or "").strip())
                if match:
                    occurred_at, item_level, body = match.groups()
                    clock = occurred_at[-8:]
                else:
                    item_level, body, clock = "INFO", str(line or "").strip(), ""
                clean_body = self.sanitize_backend_user_text(body) if hasattr(self, "sanitize_backend_user_text") else body
                clean_body = self.shorten_backend_console_line(clean_body, 360)
                items.append(
                    {
                        "id": f"log-{index}-{clock}-{clean_body[:40]}",
                        "title": "后台事件",
                        "subtitle": item_level.upper(),
                        "detail": clean_body or "等待后台输出",
                        "ratio": None,
                        "clock": clock,
                        "elapsed": "",
                        "status": "error" if item_level.upper() == "ERROR" else "warn" if item_level.upper() in {"WARN", "WARNING"} else "log",
                        "level": item_level.upper(),
                    }
                )

        current_text = ""
        if stage:
            current_text = self.backend_user_progress_detail(stage, detail, level) if hasattr(self, "backend_user_progress_detail") else detail
            current_text = " | ".join(line.strip() for line in str(current_text or "").splitlines() if line.strip())
        summary = {
            "stage": self.backend_user_stage_label(stage) if stage and hasattr(self, "backend_user_stage_label") else (stage or "后台运行"),
            "detail": self.sanitize_backend_user_text(current_text or detail) if hasattr(self, "sanitize_backend_user_text") else (current_text or detail),
            "ratio": ratio,
            "elapsed": self.format_seconds(time.monotonic() - started_at) if started_at > 0 else "--:--",
            "count": len(items),
        }
        return items, summary

    def compact_backend_waterfall_source_items(self, source_items):
        compact_items = {}
        sticky_items = []

        def is_sticky_failure_item(item):
            stage_name = str(item.get("stage") or "").strip()
            detail = str(item.get("detail") or "")
            level = str(item.get("level") or "INFO").strip().upper()
            return (
                stage_name == "失败"
                or level == "ERROR"
                or "失败" in detail
                or "重试" in detail
            )

        for item in source_items or []:
            current = dict(item)
            if is_sticky_failure_item(current):
                sticky_items.append(current)
                continue
            stage_name = str(current.get("stage") or "任务").strip()
            task_id = int(current.get("task_id", 0) or 0)
            compact_key = f"{task_id}:{stage_name}"
            current["id"] = compact_key
            previous = compact_items.get(compact_key)
            if previous is None or float(current.get("time", 0.0) or 0.0) >= float(previous.get("time", 0.0) or 0.0):
                compact_items[compact_key] = current
        sticky_items = sorted(sticky_items, key=lambda item: float(item.get("time", 0.0) or 0.0))[-12:]
        return list(compact_items.values()) + sticky_items

    def refresh_backend_console_waterfall(self):
        canvas = getattr(self, "backend_console_canvas", None)
        flow = getattr(self, "backend_console_flow_frame", None)
        if canvas is None or flow is None or not canvas.winfo_exists() or not flow.winfo_exists():
            return
        try:
            previous_yview = canvas.yview()
            was_at_bottom = float(previous_yview[1]) >= 0.995
        except tk.TclError:
            previous_yview = (0.0, 1.0)
            was_at_bottom = True

        items, summary = self.build_backend_console_waterfall_items()
        self.update_backend_console_waterfall_summary(summary)
        canvas_width = max(int(canvas.winfo_width() or 1120), 720)
        column_count = 2
        if canvas_width >= 1320:
            column_count = 3
        layout_signature = repr(
            (
                int(canvas_width / 20),
                column_count,
                [
                    (
                        item["id"],
                        item.get("ratio") is not None,
                        item.get("title"),
                        item.get("subtitle"),
                    )
                    for item in items
                ],
            )
        )
        cards = getattr(self, "backend_console_waterfall_cards", {}) or {}
        if layout_signature == getattr(self, "backend_console_waterfall_layout_signature", "") and cards:
            for item in items:
                self.update_backend_waterfall_card(cards.get(item.get("id")), item)
            try:
                canvas.configure(scrollregion=canvas.bbox("all"))
            except tk.TclError:
                pass
            return
        self.backend_console_waterfall_layout_signature = layout_signature
        self.backend_console_waterfall_signature = layout_signature

        for child in flow.winfo_children():
            child.destroy()
        self.backend_console_waterfall_cards = {}

        header = tk.Frame(flow, bg="#07101c")
        header.pack(fill=tk.X, padx=14, pady=(12, 8))
        tk.Label(
            header,
            text=f"瀑布流明细 · 最新 {summary.get('count', 0)} 条执行事件",
            bg="#07101c",
            fg="#dbe8f7",
            font=("Microsoft YaHei UI", 11, "bold"),
            anchor="w",
        ).pack(side=tk.LEFT)
        tk.Label(
            header,
            text="自动记录每次推进、批次、缓存复用、失败重试",
            bg="#07101c",
            fg="#73859c",
            font=("Microsoft YaHei UI", 9),
            anchor="e",
        ).pack(side=tk.RIGHT)

        columns_wrap = tk.Frame(flow, bg="#07101c")
        columns_wrap.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 14))
        columns = []
        column_heights = []
        for index in range(column_count):
            columns_wrap.columnconfigure(index, weight=1, uniform="backend_waterfall")
            column = tk.Frame(columns_wrap, bg="#07101c")
            column.grid(row=0, column=index, sticky="nsew", padx=6)
            columns.append(column)
            column_heights.append(0)

        for item in items:
            column_index = min(range(column_count), key=lambda idx: column_heights[idx])
            card_bundle = self.create_backend_waterfall_card(columns[column_index], item)
            if card_bundle:
                self.backend_console_waterfall_cards[item["id"]] = card_bundle
            column_heights[column_index] += self.estimate_backend_waterfall_card_height(item)

        flow.update_idletasks()
        canvas.configure(scrollregion=canvas.bbox("all"))
        try:
            if was_at_bottom:
                canvas.yview_moveto(1.0)
            else:
                canvas.yview_moveto(max(0.0, min(float(previous_yview[0]), 1.0)))
        except (tk.TclError, TypeError, ValueError):
            pass

    def update_backend_console_waterfall_summary(self, summary):
        title = getattr(self, "backend_console_summary_title", None)
        detail = getattr(self, "backend_console_summary_detail", None)
        percent = getattr(self, "backend_console_summary_percent", None)
        elapsed = getattr(self, "backend_console_summary_elapsed", None)
        bar = getattr(self, "backend_console_summary_bar", None)
        ratio = max(0.0, min(float(summary.get("ratio", 0.0) or 0.0), 1.0))
        if title is not None and title.winfo_exists():
            title.configure(text=f"[实时进度] {summary.get('stage') or '后台运行'}")
        if detail is not None and detail.winfo_exists():
            detail.configure(text=summary.get("detail") or "等待后台返回执行信息")
        if percent is not None and percent.winfo_exists():
            percent.configure(text=f"{ratio * 100:.1f}%")
        if elapsed is not None and elapsed.winfo_exists():
            elapsed.configure(text=f"已运行 {summary.get('elapsed') or '--:--'}")
        if bar is not None and bar.winfo_exists():
            self.draw_backend_console_progress_bar(bar, ratio, "#23d7f3")

    def draw_backend_console_progress_bar(self, canvas, ratio, color):
        canvas.delete("all")
        width = max(canvas.winfo_width(), 120)
        height = max(canvas.winfo_height(), 8)
        ratio = max(0.0, min(float(ratio or 0.0), 1.0))
        canvas.create_rectangle(0, 0, width, height, fill="#111b2b", outline="#24364f")
        if ratio > 0:
            canvas.create_rectangle(0, 0, max(3, int(width * ratio)), height, fill=color, outline="")

    def estimate_backend_waterfall_card_height(self, item):
        detail = str(item.get("detail") or "")
        line_count = max(1, detail.count("\n") + 1)
        char_lines = max(1, int(len(detail) / 38) + 1)
        return 92 + max(line_count, char_lines) * 18

    def update_backend_waterfall_card(self, bundle, item):
        if not isinstance(bundle, dict):
            return
        card = bundle.get("card")
        if card is None or not card.winfo_exists():
            return
        status = item.get("status") or "log"
        palettes = {
            "running": ("#0d1d31", "#43d5ff", "进行中"),
            "done": ("#0d261e", "#66f2a6", "完成"),
            "warn": ("#2a2512", "#ffd863", "警告"),
            "error": ("#321923", "#ff6b8a", "失败"),
            "log": ("#111b2b", "#8fa4bf", "记录"),
        }
        bg, accent, status_text = palettes.get(status, palettes["log"])
        try:
            if bundle.get("status_name") != status:
                for widget in bundle.get("bg_widgets") or []:
                    if widget is not None and widget.winfo_exists():
                        widget.configure(bg=bg)
                bundle["status"].configure(
                    text=status_text,
                    bg=accent,
                    fg="#06111d" if status in {"running", "done", "warn"} else "#ffffff",
                )
                bundle["accent"] = accent
                bundle["status_name"] = status
            bundle["title"].configure(text=str(item.get("title") or "执行事件"))
            meta_parts = [part for part in (item.get("clock"), item.get("elapsed"), item.get("subtitle")) if part]
            bundle["meta"].configure(text="  ·  ".join(meta_parts))
            bundle["detail"].configure(text=str(item.get("detail") or ""))
            ratio = item.get("ratio")
            if ratio is not None and bundle.get("bar") is not None:
                accent = bundle.get("accent") or "#43d5ff"
                self.draw_backend_console_progress_bar(bundle["bar"], ratio, accent)
                bundle["ratio"].configure(text=f"{float(ratio) * 100:.1f}%")
        except tk.TclError:
            return

    def create_backend_waterfall_card(self, parent, item):
        status = item.get("status") or "log"
        palettes = {
            "running": ("#0d1d31", "#43d5ff", "进行中"),
            "done": ("#0d261e", "#66f2a6", "完成"),
            "warn": ("#2a2512", "#ffd863", "警告"),
            "error": ("#321923", "#ff6b8a", "失败"),
            "log": ("#111b2b", "#8fa4bf", "记录"),
        }
        bg, accent, status_text = palettes.get(status, palettes["log"])
        card = tk.Frame(parent, bg=bg, highlightthickness=1, highlightbackground="#22304a")
        card.pack(fill=tk.X, pady=(0, 12))
        card.columnconfigure(0, weight=1)

        top = tk.Frame(card, bg=bg)
        top.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 3))
        top.columnconfigure(0, weight=1)
        title_label = tk.Label(
            top,
            text=str(item.get("title") or "执行事件"),
            bg=bg,
            fg="#dbe8f7",
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
        )
        title_label.grid(row=0, column=0, sticky="ew")
        status_label = tk.Label(
            top,
            text=status_text,
            bg=accent,
            fg="#06111d" if status in {"running", "done", "warn"} else "#ffffff",
            font=("Microsoft YaHei UI", 8, "bold"),
            padx=8,
            pady=2,
        )
        status_label.grid(row=0, column=1, sticky="e", padx=(8, 0))

        meta_parts = [part for part in (item.get("clock"), item.get("elapsed"), item.get("subtitle")) if part]
        meta_label = tk.Label(
            card,
            text="  ·  ".join(meta_parts),
            bg=bg,
            fg="#73859c",
            font=("Microsoft YaHei UI", 8),
            anchor="w",
            justify=tk.LEFT,
            wraplength=430,
        )
        meta_label.grid(row=1, column=0, sticky="ew", padx=12)

        ratio = item.get("ratio")
        bar = None
        ratio_label = None
        if ratio is not None:
            bar = tk.Canvas(card, height=8, bg=bg, highlightthickness=0, bd=0)
            bar.grid(row=2, column=0, sticky="ew", padx=12, pady=(8, 4))
            bar.bind("<Configure>", lambda _event, c=bar, r=ratio, a=accent: self.draw_backend_console_progress_bar(c, r, a))
            self.draw_backend_console_progress_bar(bar, ratio, accent)
            ratio_label = tk.Label(
                card,
                text=f"{float(ratio) * 100:.1f}%",
                bg=bg,
                fg=accent,
                font=("Consolas", 9, "bold"),
                anchor="e",
            )
            ratio_label.grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 2))

        detail_label = tk.Label(
            card,
            text=str(item.get("detail") or ""),
            bg=bg,
            fg="#c6d2e2",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify=tk.LEFT,
            wraplength=430,
        )
        detail_label.grid(row=4, column=0, sticky="ew", padx=12, pady=(2, 12))
        self.bind_backend_waterfall_mousewheel(card)
        return {
            "card": card,
            "title": title_label,
            "status": status_label,
            "meta": meta_label,
            "bar": bar,
            "ratio": ratio_label,
            "detail": detail_label,
            "accent": accent,
            "status_name": status,
            "bg_widgets": [card, top, title_label, meta_label, bar, ratio_label, detail_label],
        }

    def bind_backend_waterfall_mousewheel(self, widget):
        canvas = getattr(self, "backend_console_canvas", None)
        if canvas is None or not canvas.winfo_exists():
            return

        def on_mousewheel(event):
            try:
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            except tk.TclError:
                pass

        try:
            widget.bind("<MouseWheel>", on_mousewheel)
        except tk.TclError:
            return
        for child in widget.winfo_children():
            self.bind_backend_waterfall_mousewheel(child)

    def open_backend_console_from_profile_menu(self):
        self.close_profile_menu()
        self.open_backend_console()

    def open_backend_console(self):
        if self.backend_console_dialog and self.backend_console_dialog.winfo_exists():
            self.append_backend_log("后台窗口已在运行，正在置顶显示")
            self.backend_console_dialog.lift()
            self.backend_console_dialog.focus_force()
            self.refresh_backend_console_text()
            self.schedule_backend_console_refresh(700)
            return

        self.append_backend_log("打开后台运行日志窗口")
        dialog = tk.Toplevel(self)
        dialog.title("述影AI后台")
        dialog.configure(bg="#07101c")
        dialog.resizable(True, True)
        self.center_dialog(dialog, 1120, 640)
        self.backend_console_dialog = dialog

        def close_dialog():
            self.append_backend_log("关闭后台运行日志窗口")
            self.cancel_backend_console_refresh()
            self.backend_console_text = None
            self.backend_console_canvas = None
            self.backend_console_flow_frame = None
            self.backend_console_flow_window = None
            self.backend_console_dialog = None
            self.backend_console_rendered_text = ""
            self.backend_console_waterfall_signature = ""
            self.backend_console_waterfall_layout_signature = ""
            self.backend_console_waterfall_cards = {}
            dialog.destroy()

        self.install_window_manager_app_close(dialog, close_dialog)

        root = tk.Frame(dialog, bg="#07101c")
        root.pack(fill=tk.BOTH, expand=True)
        root.rowconfigure(1, weight=1)
        root.columnconfigure(0, weight=1)

        summary = tk.Frame(root, bg="#0d1424", highlightthickness=1, highlightbackground="#22304a")
        summary.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 8))
        summary.columnconfigure(0, weight=1)
        self.backend_console_summary_title = tk.Label(
            summary,
            text="[实时进度] 后台运行",
            bg="#0d1424",
            fg="#dbe8f7",
            font=("Microsoft YaHei UI", 12, "bold"),
            anchor="w",
        )
        self.backend_console_summary_title.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 2))
        self.backend_console_summary_percent = tk.Label(
            summary,
            text="0.0%",
            bg="#0d1424",
            fg="#23d7f3",
            font=("Consolas", 15, "bold"),
            anchor="e",
        )
        self.backend_console_summary_percent.grid(row=0, column=1, sticky="e", padx=14, pady=(9, 0))
        self.backend_console_summary_detail = tk.Label(
            summary,
            text="等待后台返回执行信息",
            bg="#0d1424",
            fg="#8fa4bf",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify=tk.LEFT,
        )
        self.backend_console_summary_detail.grid(row=1, column=0, columnspan=2, sticky="ew", padx=14, pady=(0, 8))
        self.backend_console_summary_bar = tk.Canvas(summary, height=10, bg="#0d1424", highlightthickness=0, bd=0)
        self.backend_console_summary_bar.grid(row=2, column=0, sticky="ew", padx=(14, 8), pady=(0, 12))
        self.backend_console_summary_bar.bind(
            "<Configure>",
            lambda _event: self.draw_backend_console_progress_bar(
                self.backend_console_summary_bar,
                max(0.0, min(float(getattr(self, "backend_live_progress_ratio", 0.0) or 0.0), 1.0)),
                "#23d7f3",
            ),
        )
        self.backend_console_summary_elapsed = tk.Label(
            summary,
            text="已运行 --:--",
            bg="#0d1424",
            fg="#73859c",
            font=("Microsoft YaHei UI", 9),
            anchor="e",
        )
        self.backend_console_summary_elapsed.grid(row=2, column=1, sticky="e", padx=(0, 14), pady=(0, 12))

        body = tk.Frame(root, bg="#07101c")
        body.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))
        body.rowconfigure(0, weight=1)
        body.columnconfigure(0, weight=1)
        canvas = tk.Canvas(
            body,
            bg="#07101c",
            bd=0,
            highlightthickness=0,
        )
        canvas.grid(row=0, column=0, sticky="nsew")
        scrollbar = tk.Scrollbar(
            body,
            orient=tk.VERTICAL,
            command=canvas.yview,
            bg="#101a2a",
            troughcolor="#07101c",
            activebackground="#22304a",
            relief=tk.FLAT,
            bd=0,
            highlightthickness=0,
            width=14,
        )
        scrollbar.grid(row=0, column=1, sticky="ns")
        canvas.configure(yscrollcommand=scrollbar.set)
        flow = tk.Frame(canvas, bg="#07101c")
        window = canvas.create_window((0, 0), window=flow, anchor="nw")

        def sync_scroll_region(_event=None):
            try:
                canvas.configure(scrollregion=canvas.bbox("all"))
            except tk.TclError:
                pass

        def sync_flow_width(event):
            try:
                canvas.itemconfigure(window, width=max(int(event.width), 1))
            except tk.TclError:
                pass
            sync_scroll_region()

        def on_mousewheel(event):
            try:
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
            except tk.TclError:
                pass

        flow.bind("<Configure>", sync_scroll_region)
        canvas.bind("<Configure>", sync_flow_width)
        canvas.bind("<MouseWheel>", on_mousewheel)
        flow.bind("<MouseWheel>", on_mousewheel)
        self.backend_console_text = None
        self.backend_console_canvas = canvas
        self.backend_console_flow_frame = flow
        self.backend_console_flow_window = window
        self.backend_console_rendered_text = ""
        self.backend_console_waterfall_signature = ""
        self.backend_console_waterfall_layout_signature = ""
        self.backend_console_waterfall_cards = {}
        self.refresh_backend_console_text()
        self.schedule_backend_console_refresh(700)

    def clear_backend_console(self):
        self.cancel_backend_live_progress_animation()
        self.cancel_backend_console_refresh()
        with getattr(self, "backend_log_lock", threading.Lock()):
            self.backend_log_lines.clear()
            self.backend_log_status_cache.clear()
            self.backend_live_progress_text = ""
            self.backend_live_progress_ratio = 0.0
            self.backend_live_progress_target_ratio = 0.0
            self.backend_live_progress_cap_ratio = 0.0
            self.backend_live_progress_task_id = None
            self.backend_live_progress_last_animation_at = 0.0
            self.backend_live_progress_stage = ""
            self.backend_live_progress_detail = ""
            self.backend_live_progress_level = "INFO"
            self.backend_live_progress_tasks = {}
            self.backend_live_progress_events = []
            self.backend_live_progress_stage_history = {}
            self.backend_console_rendered_text = ""
            self.backend_console_waterfall_signature = ""
            self.backend_console_waterfall_layout_signature = ""
            self.backend_console_waterfall_cards = {}
        self.append_backend_log("用户清空后台运行日志，后台已重新开始记录")
        self.schedule_backend_console_refresh(700)
