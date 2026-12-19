# -*- coding: utf-8 -*-
"""Backend console UI click recording helpers."""

from __future__ import annotations

import re
import threading
import time
import tkinter as tk
from datetime import datetime

from shuying_app.ui.components.widgets import AvatarIcon, NavCard, ProviderChoiceButton, TopFlowItem

_deps = {}


def configure_backend_clicks_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"backend console dependency not configured: {name}")
    return value


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class BackendClicksMixin:
    def is_backend_click_widget(self, widget):
        return widget is not None and hasattr(widget, "winfo_exists")

    def sanitize_backend_click_text(self, text, limit=64):
        text = re.sub(r"\s+", " ", str(text or "")).strip()
        if not text:
            return ""
        text = redact_ai_secret(text)
        try:
            limit = max(8, int(limit or 64))
        except (TypeError, ValueError):
            limit = 64
        return text[:limit].rstrip()

    def get_backend_click_context_text(self, widget=None):
        try:
            top = widget.winfo_toplevel() if self.is_backend_click_widget(widget) and widget.winfo_exists() else self
        except (AttributeError, tk.TclError):
            top = self
        if top is not self:
            try:
                title = self.sanitize_backend_click_text(top.title(), limit=36)
            except tk.TclError:
                title = ""
            if title:
                return f"弹窗：{title}"
        current = ""
        try:
            if hasattr(self, "current_task_label") and self.current_task_label.winfo_exists():
                current = self.sanitize_backend_click_text(self.current_task_label.cget("text"), limit=36)
        except tk.TclError:
            current = ""
        active = self.sanitize_backend_click_text(getattr(self, "active_nav_title", ""), limit=36)
        if active and active not in current:
            return f"{current or '主界面'} / {active}"
        return current or active or "主界面"

    def get_backend_canvas_text_at_event(self, widget, event=None):
        if event is None or not isinstance(widget, tk.Canvas):
            return ""
        try:
            items = widget.find_overlapping(event.x - 4, event.y - 4, event.x + 4, event.y + 4)
        except tk.TclError:
            return ""
        for item in reversed(items or ()):
            try:
                if widget.type(item) != "text":
                    continue
                text = self.sanitize_backend_click_text(widget.itemcget(item, "text"))
                if text:
                    return text
            except tk.TclError:
                continue
        return ""

    def describe_backend_click_widget_once(self, widget, event=None):
        if not self.is_backend_click_widget(widget):
            return ""
        try:
            if not widget.winfo_exists():
                return ""
        except (AttributeError, tk.TclError):
            return ""
        if widget is self:
            return "主窗口"
        if isinstance(widget, NavCard):
            return f"导航组件：{self.sanitize_backend_click_text(widget.title)}"
        if isinstance(widget, AvatarIcon):
            return "头像菜单"
        if isinstance(widget, TopFlowItem):
            return f"流程指示：{self.sanitize_backend_click_text(widget.label)}"
        if isinstance(widget, ProviderChoiceButton):
            return f"选项按钮：{self.sanitize_backend_click_text(widget.text)}"
        for attr in ("title", "text", "label"):
            value = self.sanitize_backend_click_text(getattr(widget, attr, ""))
            if value:
                kind = "按钮" if hasattr(widget, "command") else "组件"
                return f"{kind}：{value}"
        if isinstance(widget, tk.Button):
            text = self.sanitize_backend_click_text(widget.cget("text"))
            return f"按钮：{text or '未命名'}"
        if isinstance(widget, (tk.Checkbutton, tk.Radiobutton)):
            text = self.sanitize_backend_click_text(widget.cget("text"))
            return f"选择控件：{text or '未命名'}"
        if isinstance(widget, tk.Entry):
            try:
                return "密码输入框" if str(widget.cget("show") or "") else "输入框"
            except tk.TclError:
                return "输入框"
        if isinstance(widget, tk.Text):
            if widget is getattr(self, "backend_console_text", None):
                return "后台日志窗口"
            return "文本编辑区"
        if isinstance(widget, tk.Listbox):
            return "列表组件"
        if isinstance(widget, tk.Scrollbar):
            return "滚动条"
        if isinstance(widget, tk.Canvas):
            text = self.get_backend_canvas_text_at_event(widget, event)
            if text:
                return f"画布组件：{text}"
            try:
                cursor = str(widget.cget("cursor") or "")
            except tk.TclError:
                cursor = ""
            if cursor in {"hand2", "hand1", "pointinghand"}:
                return "图形按钮"
        if isinstance(widget, tk.Label):
            text = self.sanitize_backend_click_text(widget.cget("text"))
            if not text:
                return ""
            try:
                cursor = str(widget.cget("cursor") or "")
            except tk.TclError:
                cursor = ""
            if cursor in {"hand2", "hand1", "pointinghand"} or widget.bind("<Button-1>"):
                return f"文字按钮：{text}"
        return ""

    def describe_backend_click_widget(self, widget, event=None):
        current = widget
        for depth in range(6):
            description = self.describe_backend_click_widget_once(current, event if depth == 0 else None)
            if description:
                return description
            if not self.is_backend_click_widget(current):
                break
            current = getattr(current, "master", None)
            if current is None:
                break
        return ""

    def record_backend_ui_click(self, event=None):
        if getattr(self, "app_closing", False):
            return
        widget = getattr(event, "widget", None)
        description = self.describe_backend_click_widget(widget, event)
        if not description:
            return
        context = self.get_backend_click_context_text(widget)
        key = f"{context}|{description}"
        now = time.monotonic()
        try:
            last_at = float(getattr(self, "backend_ui_click_last_at", 0.0) or 0.0)
        except (TypeError, ValueError):
            last_at = 0.0
        if key == getattr(self, "backend_ui_click_last_key", "") and now - last_at < 0.8:
            return
        self.backend_ui_click_last_key = key
        self.backend_ui_click_last_at = now
        self.append_backend_log(f"用户点击：{description} | 当前界面：{context}")
