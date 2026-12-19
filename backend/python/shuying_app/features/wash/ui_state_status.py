# -*- coding: utf-8 -*-
"""Wash status and stage label helpers."""

from __future__ import annotations

import re
import tkinter as tk

_deps = {}


def configure_wash_ui_state_status_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash UI state dependency not configured: {name}")
    return value


def rounded_gradient_rect(*args, **kwargs):
    return _dep("rounded_gradient_rect")(*args, **kwargs)


def rounded_rect(*args, **kwargs):
    return _dep("rounded_rect")(*args, **kwargs)

class WashUIStateStatusMixin:
    def sanitize_wash_status_text(self, text):
        raw = str(text or "").strip()
        if "定点修复" in raw or "硬项" in raw:
            return "正在整理质检提醒，成稿会保留为可用稿。"
        return raw

    def format_wash_stage_status_for_user(self, detail):
        raw = self.sanitize_wash_status_text(detail)
        if not raw:
            return "生成中。"
        text = raw.replace("·", " ").replace("路", " ")
        text = " ".join(text.split())
        text = re.sub(r"^\d+\s*/\s*\d+\s*", "", text).strip()
        if not text:
            return "生成中。"
        if "瀑布流生成爆款成稿" in text:
            return "正在生成爆款成稿，结果会实时显示。"
        if "识别电影信息" in text:
            return "正在识别电影信息。"
        if "建立剧情护栏" in text:
            return "正在建立剧情护栏。"
        if "相似度质检" in text:
            return "正在检查旁白相似度，必要时会自动优化。"
        if "结尾质检" in text:
            return "正在检查结尾结构。"
        if "统计增量占比" in text:
            return "正在统计增量占比。"
        if "增量偏高" in text and "压缩" in text:
            return "增量偏高，正在压缩正文分析。"
        if "增量偏低" in text and "补足" in text:
            return "增量偏低，正在补足正文短增量。"
        if not text.endswith(("。", "！", "？", ".", "!", "?")):
            text += "。"
        return text

    def get_wash_live_result_label_text(self):
        return "修改后：实时生成中" if getattr(self, "wash_running", False) else "修改后：生成中"

    def set_wash_status(self, text, color=None, preserve_completion=True):
        completion_text = str(getattr(self, "wash_completion_status_text", "") or "").strip()
        if (
            preserve_completion
            and completion_text
            and not self.wash_running
            and not self.selected_running
            and not str(text or "").strip().startswith("处理完成")
        ):
            text = completion_text
            color = getattr(self, "wash_completion_status_color", "#66f2a6")
        text = self.sanitize_wash_status_text(text)
        if hasattr(self, "wash_status_label") and self.wash_status_label.winfo_exists():
            self._set_wash_status_widget_text(text, color or self.colors["muted"])
            self.update_wash_status_wrap()

    def _set_wash_status_widget_text(self, text, color):
        widget = getattr(self, "wash_status_label", None)
        if widget is None or not widget.winfo_exists():
            return
        if isinstance(widget, tk.Text):
            widget.configure(state=tk.NORMAL, fg=color)
            widget.delete("1.0", tk.END)
            widget.insert("1.0", str(text or ""))
            widget.see("1.0")
            widget.configure(state=tk.DISABLED)
            return
        widget.configure(text=text, fg=color)

    def clear_wash_completion_status(self):
        self.wash_completion_status_text = ""
        self.wash_completion_status_color = "#66f2a6"

    def set_wash_completion_status(self, text, color="#66f2a6"):
        text = str(text or "").strip()
        self.wash_completion_status_text = text
        self.wash_completion_status_color = color or "#66f2a6"
        if text:
            self.set_wash_status(text, self.wash_completion_status_color, preserve_completion=False)

    def restore_wash_completion_status(self):
        text = str(getattr(self, "wash_completion_status_text", "") or "").strip()
        if text:
            self.set_wash_status(text, getattr(self, "wash_completion_status_color", "#66f2a6"))
            return True
        return False

    def set_wash_result_label(self, text="修改后：等待生成", color=None):
        if hasattr(self, "subtitle_label") and self.subtitle_label.winfo_exists():
            self.subtitle_label.configure(text=text, fg=color or self.colors["muted"])

    def set_wash_state_status(self, state, detail=""):
        if state == "start":
            self.wash_current_stage_status = "开始生成"
            self.append_backend_status_log("wash_status", "文案创作：开始生成")
            self.clear_wash_completion_status()
            self.set_wash_status("开始生成。", "#ffd863")
            self.set_wash_result_label("修改后：开始生成", "#ffd863")
        elif state == "running":
            if not self.wash_running and self.restore_wash_completion_status():
                return
            message = str(detail or "生成中。").strip()
            self.wash_current_stage_status = message
            self.append_backend_status_log("wash_status", f"文案创作：{message}")
            self.set_wash_status(self.format_wash_stage_status_for_user(message), "#ffd863")
            self.set_wash_result_label(self.get_wash_live_result_label_text(), "#ffd863")
        elif state == "done":
            self.wash_current_stage_status = ""
            message = str(detail or "").strip()
            self.append_backend_status_log("wash_status", f"文案创作：处理完成{('：' + message) if message else ''}")
            self.set_wash_completion_status(f"处理完成：{message}" if message else "处理完成。", "#66f2a6")
            self.set_wash_result_label(self.format_wash_result_label(self.get_wash_output_text()), "#66f2a6")
        elif state == "error":
            self.wash_current_stage_status = ""
            self.clear_wash_completion_status()
            message = str(detail or "请稍后重试。").strip()
            self.append_backend_status_log("wash_status", f"文案创作：生成失败：{message[:120]}", "ERROR")
            self.set_wash_status(f"生成失败：{message[:120]}", self.colors["red"])
            self.set_wash_result_label("修改后：生成失败", self.colors["red"])
            if hasattr(self, "update_wash_generated_stats"):
                self.update_wash_generated_stats(state="error")
        else:
            self.append_backend_status_log("wash_status", f"文案创作：{str(detail or '生成中。')}")
            self.set_wash_status(str(detail or "生成中。"), self.colors["muted"])

    def set_wash_progress_status(self, *_args):
        self.set_wash_state_status("running", getattr(self, "wash_current_stage_status", "") or "生成中。")

    def schedule_wash_stage_status(self, task_id, detail):
        try:
            self.after(
                0,
                lambda task_id=task_id, detail=detail: None
                if self.is_wash_task_cancelled(task_id)
                else self.set_wash_state_status("running", detail),
            )
        except tk.TclError:
            pass

    def update_wash_status_wrap(self, event=None):
        if not hasattr(self, "wash_status_label") or not self.wash_status_label.winfo_exists():
            return
        if isinstance(self.wash_status_label, tk.Text):
            return
        width = event.width if event is not None else self.wash_status_label.master.winfo_width()
        self.wash_status_label.configure(wraplength=max(width - 8, 180))
