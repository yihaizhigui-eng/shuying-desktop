# -*- coding: utf-8 -*-
"""Video copywriting chat display and pending reply state helpers."""

from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog

from shuying_app.ui.components.drawing import rounded_gradient_rect, rounded_rect
from shuying_app.ui.components.widgets import RoundedTextButton, StyledDropdown

_deps = {}
VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = 20
VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER = ""
VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS = ()
VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = ""



def configure_video_copywriting_ui_chat_state_dependencies(**deps):
    global VIDEO_COPYWRITING_CHAT_MEMORY_TURNS, VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER, VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS, VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER
    _deps.update(deps)
    VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = deps.get("VIDEO_COPYWRITING_CHAT_MEMORY_TURNS", VIDEO_COPYWRITING_CHAT_MEMORY_TURNS)
    VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER = deps.get("VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER", VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER)
    VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS = deps.get("VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS", VIDEO_COPYWRITING_ORIGINAL_RATIO_DROPDOWN_OPTIONS)
    VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = deps.get("VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER", VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting UI dependency not configured: {name}")
    return value


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_icon(*args, **kwargs):
    return _dep("get_icon")(*args, **kwargs)


def iter_ffmpeg_video_input_commands(*args, **kwargs):
    return _dep("iter_ffmpeg_video_input_commands")(*args, **kwargs)


class VideoCopywritingUIChatStateMixin:
    def build_video_copywriting_display_message_content(self, role, content):
        text = str(content or "").strip()
        if role != "user" or len(text) <= 900:
            return text
        line_count = len([line for line in text.splitlines() if str(line or "").strip()])
        char_count = len(text)
        head = text[:420].rstrip()
        tail = text[-220:].lstrip()
        return (
            f"已提交用户提示词（约 {char_count} 字，{line_count} 行，后台按完整原文执行）。\n\n"
            f"{head}\n……\n{tail}"
        )

    def reset_video_copywriting_session(self):
        self.video_copywriting_chat_task_id += 1
        self.video_copywriting_chat_running = False
        self.cancel_video_copywriting_stream_delta_flush()
        recognized_text = self.video_copywriting_last_result.strip()
        self.video_copywriting_messages = []
        self.video_copywriting_conversation_memory = []
        self.video_copywriting_turns = 0
        if hasattr(self, "video_copywriting_input") and self.video_copywriting_input.winfo_exists():
            self.video_copywriting_input.delete("1.0", tk.END)
        self.set_video_copywriting_status("新对话已创建" if recognized_text else "等待视频识别")
        if not recognized_text:
            if self.video_copywriting_video_path.get().strip() == getattr(self, "video_copywriting_failed_video_path", ""):
                self.video_copywriting_progress_done = True
                self.set_video_copywriting_progress(0.0, "识别失败", hint="已自动重试 2 次仍未完成，请检查模型、网络或视频文件后重新开始", color=self.colors["red"], running=False)
            else:
                self.video_copywriting_progress_done = False
                self.set_video_copywriting_progress(0.0, "等待开始", hint="点击“开始识别”后显示实时进度", running=False)
        self.render_video_copywriting_messages()
        self.refresh_video_copywriting_video_state()

    def append_video_copywriting_message(self, role, content, display_content=None, render=True):
        raw_content = str(content or "").strip()
        message = {"role": role, "content": raw_content}
        if display_content is not None:
            message["display_content"] = str(display_content or "").strip()
        else:
            display = self.build_video_copywriting_display_message_content(role, raw_content)
            if display != raw_content:
                message["display_content"] = display
        self.video_copywriting_messages.append(message)
        if render:
            self.render_video_copywriting_messages()

    def set_video_copywriting_pending_reply(self, text=None):
        self.cancel_video_copywriting_stream_delta_flush()
        content = "正在回复..." if text is None else str(text or "").strip()
        messages = list(getattr(self, "video_copywriting_messages", []) or [])
        if messages and messages[-1].get("role") == "assistant_pending":
            messages[-1]["content"] = content
        else:
            messages.append({"role": "assistant_pending", "content": content})
        self.video_copywriting_messages = messages
        self.render_video_copywriting_messages()

    def set_video_copywriting_pending_stage(self, stage_text, detail_text="", tail_text="完成后会自动展示正文。", preserve_draft=False):
        current = self.get_video_copywriting_pending_reply_text()
        if current and not self.is_video_copywriting_pending_placeholder(current):
            if preserve_draft or getattr(self, "video_copywriting_chat_running", False):
                return
        stage_text = str(stage_text or "").strip()
        detail_text = str(detail_text or "").strip()
        tail_text = str(tail_text or "").strip()
        if not stage_text:
            stage_text = "正在回复"
        if not stage_text.startswith("正在"):
            stage_text = f"正在{stage_text}"
        lines = [stage_text]
        if detail_text:
            lines.extend(["", detail_text])
        if tail_text:
            lines.extend(["", tail_text])
        self.set_video_copywriting_pending_reply("\n".join(lines))

    def set_video_copywriting_streaming_reply(self, text):
        content = str(text or "").strip()
        if not content:
            return
        messages = list(getattr(self, "video_copywriting_messages", []) or [])
        old_content = ""
        append_delta = ""
        if messages and messages[-1].get("role") == "assistant_pending":
            old_content = str(messages[-1].get("content") or "").strip()
            messages[-1]["content"] = content
            if old_content and content.startswith(old_content) and len(content) > len(old_content):
                append_delta = content[len(old_content):]
        else:
            messages.append({"role": "assistant_pending", "content": content})
        self.video_copywriting_messages = messages
        if append_delta and self.queue_video_copywriting_stream_delta_to_box(append_delta):
            return
        self.render_video_copywriting_messages()

    def cancel_video_copywriting_stream_delta_flush(self):
        job = getattr(self, "video_copywriting_stream_delta_job", None)
        if job:
            try:
                self.after_cancel(job)
            except Exception:
                pass
        self.video_copywriting_stream_delta_job = None
        self.video_copywriting_stream_delta_buffer = []

    def queue_video_copywriting_stream_delta_to_box(self, delta):
        delta = str(delta or "")
        if not delta:
            return True
        if not hasattr(self, "video_copywriting_chat_box") or not self.video_copywriting_chat_box.winfo_exists():
            return False
        buffer = getattr(self, "video_copywriting_stream_delta_buffer", None)
        if not isinstance(buffer, list):
            buffer = []
        buffer.append(delta)
        self.video_copywriting_stream_delta_buffer = buffer
        if getattr(self, "video_copywriting_stream_delta_job", None):
            return True
        delay = 70 if sum(len(item) for item in buffer) >= 420 else 120
        try:
            self.video_copywriting_stream_delta_job = self.after(delay, self.flush_video_copywriting_stream_delta_to_box)
            return True
        except Exception:
            self.video_copywriting_stream_delta_job = None
            self.video_copywriting_stream_delta_buffer = []
            return self.append_video_copywriting_stream_delta_to_box("".join(buffer))

    def flush_video_copywriting_stream_delta_to_box(self):
        self.video_copywriting_stream_delta_job = None
        buffer = getattr(self, "video_copywriting_stream_delta_buffer", None)
        self.video_copywriting_stream_delta_buffer = []
        if not buffer:
            return
        self.append_video_copywriting_stream_delta_to_box("".join(str(item or "") for item in buffer))

    def append_video_copywriting_stream_delta_to_box(self, delta):
        delta = str(delta or "")
        if not delta:
            return True
        if not hasattr(self, "video_copywriting_chat_box") or not self.video_copywriting_chat_box.winfo_exists():
            return False
        try:
            box = self.video_copywriting_chat_box
            try:
                _first, last = box.yview()
                was_at_bottom = float(last or 0.0) >= 0.985
            except Exception:
                was_at_bottom = True
            box.configure(state=tk.NORMAL)
            box.tag_configure("pending", foreground="#ffd863")
            box.insert("end-1c", delta, ("pending",))
            box.configure(state=tk.DISABLED)
            if was_at_bottom:
                box.see(tk.END)
            if hasattr(self, "schedule_video_copywriting_chat_scrollbar_draw"):
                self.schedule_video_copywriting_chat_scrollbar_draw(delay=160)
            else:
                self.after_idle(self.draw_video_copywriting_chat_scrollbar)
            return True
        except Exception:
            try:
                self.video_copywriting_chat_box.configure(state=tk.DISABLED)
            except Exception:
                pass
            return False

    def clear_video_copywriting_pending_reply(self):
        self.cancel_video_copywriting_stream_delta_flush()
        messages = [
            message
            for message in (getattr(self, "video_copywriting_messages", []) or [])
            if message.get("role") != "assistant_pending"
        ]
        if len(messages) != len(getattr(self, "video_copywriting_messages", []) or []):
            self.video_copywriting_messages = messages
            self.render_video_copywriting_messages()

    def get_video_copywriting_pending_reply_text(self):
        for message in reversed(getattr(self, "video_copywriting_messages", []) or []):
            if message.get("role") == "assistant_pending":
                return str(message.get("content") or "").strip()
        return ""

    def is_video_copywriting_pending_placeholder(self, text):
        content = str(text or "").strip()
        if not content:
            return False
        prefix_markers = (
            "正在回复",
            "正在生成",
            "正在按智能解说生成中",
            "正在确认片源身份",
            "正在让当前模型判断",
            "正在拼装提示词",
            "正在提交模型请求",
            "正在等待模型首字返回",
            "正在连续生成文案",
            "正在实时生成文案",
            "正在读取",
            "正在核对",
            "正在校准",
            "正在修正",
            "正在规划",
            "正在补齐",
            "正在压缩",
            "正在合并",
            "正在整理文案",
            "正在整理文案终稿",
            "长文案生成中",
            "正在审查AI味",
            "正在补增量",
            "正在增加增量",
            "正在减少增量",
            "正在分段增加增量",
            "正在分段减少增量",
            "正在二次增加增量",
            "正在二次减少增量",
            "正在分析全篇增加增量",
            "正在分析全篇减少增量",
            "正在增量调整",
            "正在带上下文切换备用模型",
            "模型已开始返回结构化内容",
            "正在等待 script 正文段",
        )
        contained_markers = (
            "当前模型不稳定",
            "确认失败时不会用文件名兜底",
            "本轮不会用本地正文兜底",
        )
        if any(marker in content for marker in contained_markers):
            return True
        lines = [line.strip() for line in content.splitlines() if line.strip()]
        return any(any(line.startswith(marker) for marker in prefix_markers) for line in lines[:2])

    def stop_video_copywriting_chat_generation(self):
        if not getattr(self, "video_copywriting_chat_running", False):
            return
        runtime = getattr(self, "agent_runtime", None)
        if runtime is not None:
            try:
                runtime.cancel_component_task("video_copywriting", self.video_copywriting_chat_task_id)
            except Exception:
                pass
        self.cancel_video_copywriting_stream_delta_flush()
        self.video_copywriting_chat_cancel_requested = True
        self.video_copywriting_chat_task_id += 1
        self.video_copywriting_chat_running = False
        pending_text = self.get_video_copywriting_pending_reply_text()
        if pending_text and not self.is_video_copywriting_pending_placeholder(pending_text):
            if self.video_copywriting_messages and self.video_copywriting_messages[-1].get("role") == "assistant_pending":
                self.video_copywriting_messages[-1] = {
                    "role": "assistant",
                    "content": pending_text.rstrip() + "\n\n（已终止生成）",
                }
                self.render_video_copywriting_messages()
            else:
                self.clear_video_copywriting_pending_reply()
        else:
            self.clear_video_copywriting_pending_reply()
            self.append_video_copywriting_message("assistant", "已终止生成。")
        self.set_video_copywriting_status("已终止生成", "#ffd863")
        self.append_backend_log("用户终止视频识别文案生成任务", level="WARN")
        self.refresh_video_copywriting_video_state()

    def is_video_copywriting_chat_cancelled(self, task_id):
        runtime = getattr(self, "agent_runtime", None)
        agent_cancelled = bool(
            runtime is not None
            and runtime.is_component_task_cancelled("video_copywriting", task_id)
        )
        return (
            bool(getattr(self, "video_copywriting_chat_cancel_requested", False))
            or task_id != self.video_copywriting_chat_task_id
            or agent_cancelled
        )

    def after_video_copywriting_chat_task(self, task_id, callback):
        self.after(
            0,
            lambda task_id=task_id, callback=callback: (
                None if self.is_video_copywriting_chat_cancelled(task_id) else callback()
            ),
        )
