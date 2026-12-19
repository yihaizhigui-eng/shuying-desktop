# -*- coding: utf-8 -*-
"""Voice clone workbench UI."""

from __future__ import annotations

import json
import os
import math
import shutil
import threading
import time
import tkinter as tk
import uuid
import wave
from pathlib import Path
from tkinter import filedialog, messagebox

from shuying_app.app.runtime_state import get_tkinterdnd_module
from shuying_app.config.export_locations import default_export_directory, try_remember_export_path
from shuying_app.features.voice_clone import backend as voice_clone_backend
from shuying_app.ui.components.widgets import OcrPillButton, RoundedPanel, RoundedTextButton, get_icon, rounded_gradient_rect, rounded_rect
from shuying_app.workers.media_runtime import load_vlc_module


VOICE_CLONE_DEFAULT_SPEED = 50
VOICE_CLONE_SCRIPT_PLACEHOLDER = "请输入或粘贴解说文案..."
VOICE_CLONE_AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac"}


def _safe_icon(name, color_name="white", size=22):
    try:
        return get_icon(name, color_name, size)
    except tk.TclError:
        return None


class VoiceCloneActionCard(tk.Canvas):
    def __init__(self, parent, title, subtitle, icon, command, fill, active_fill, width=220):
        super().__init__(parent, width=width, height=76, bg=parent["bg"], highlightthickness=0, cursor="hand2")
        self.title = title
        self.subtitle = subtitle
        self.icon = icon
        self.command = command
        self.fill = fill
        self.active_fill = active_fill
        self.hover = False
        self.disabled = False
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<Configure>", lambda _event: self.draw())
        self.draw()

    def _click(self, _event=None):
        if not self.disabled and self.command:
            self.command()

    def _enter(self, _event=None):
        if self.disabled:
            return
        self.hover = True
        self.draw()

    def _leave(self, _event=None):
        self.hover = False
        self.draw()

    def configure(self, cnf=None, **kwargs):
        if cnf:
            kwargs.update(cnf)
        if "title" in kwargs:
            self.title = kwargs.pop("title")
        if "subtitle" in kwargs:
            self.subtitle = kwargs.pop("subtitle")
        if "command" in kwargs:
            self.command = kwargs.pop("command")
        if "state" in kwargs:
            self.disabled = kwargs.pop("state") == tk.DISABLED
            if self.disabled:
                self.hover = False
            super().configure(cursor="arrow" if self.disabled else "hand2")
        result = super().configure(**kwargs) if kwargs else None
        self.draw()
        return result

    config = configure

    def draw(self):
        self.delete("all")
        width = max(self.winfo_width(), 180)
        fill = "#1b2433" if self.disabled else self.active_fill if self.hover else self.fill
        outline = "#2d3d56" if not self.hover else "#38e6b0"
        title_color = "#7c8798" if self.disabled else "#ffffff"
        subtitle_color = "#65758a" if self.disabled else "#93a4ba"
        rounded_rect(self, 0, 0, width - 1, 75, 9, fill, outline, 1)
        icon = _safe_icon(self.icon, "muted" if self.disabled else "white", 24)
        if icon:
            self.create_image(38, 38, image=icon)
        self.create_text(72, 29, text=self.title, anchor="w", fill=title_color, font=("Microsoft YaHei UI", 12, "bold"))
        self.create_text(72, 51, text=self.subtitle, anchor="w", fill=subtitle_color, font=("Microsoft YaHei UI", 9))


class VoiceCloneUploadBox(tk.Canvas):
    def __init__(
        self,
        parent,
        variable,
        command,
        preview_command,
        accent="#34d399",
        height=108,
        empty_title="拖入或上传参考音频（建议 5-15 秒）",
        empty_subtitle="支持 MP3 / WAV / M4A，文件 ≤ 20MB",
        selected_subtitle="已选择，点击可重新上传",
    ):
        super().__init__(parent, height=height, bg=parent["bg"], highlightthickness=0, cursor="hand2")
        self.variable = variable
        self.command = command
        self.preview_command = preview_command
        self.accent = accent
        self.height = height
        self.empty_title = empty_title
        self.empty_subtitle = empty_subtitle
        self.selected_subtitle = selected_subtitle
        self.hover = False
        self.preview_hover = False
        self.drag_hover = False
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", self._leave)
        self.bind("<Configure>", lambda _event: self.draw())
        self._trace_id = self.variable.trace_add("write", lambda *_args: self.draw())
        self.bind("<Destroy>", self._destroy)
        self.draw()

    def _destroy(self, event):
        if event.widget is not self:
            return
        try:
            self.variable.trace_remove("write", self._trace_id)
        except tk.TclError:
            pass

    def _preview_bounds(self):
        return (24, self.height - 36, 76, self.height - 10)

    def _is_preview_hit(self, event):
        x1, y1, x2, y2 = self._preview_bounds()
        return x1 <= event.x <= x2 and y1 <= event.y <= y2

    def _click(self, event):
        if self._is_preview_hit(event):
            self.preview_command()
        else:
            self.command()

    def _motion(self, event):
        self.preview_hover = self._is_preview_hit(event)
        self.configure(cursor="hand2")
        self.draw()

    def _leave(self, _event=None):
        self.preview_hover = False
        self.drag_hover = False
        self.draw()

    def set_drag_hover(self, active):
        self.drag_hover = bool(active)
        self.draw()

    def draw(self):
        self.delete("all")
        width = max(self.winfo_width(), 260)
        height = max(self.winfo_height(), self.height)
        outline = "#34f5bc" if self.drag_hover else "#a6adbb"
        bg_fill = "#0d1b2a" if self.drag_hover else ""
        if bg_fill:
            self.create_rectangle(1, 1, width - 2, height - 2, fill=bg_fill, outline="")
        self.create_rectangle(1, 1, width - 2, height - 2, outline=outline, width=1, dash=(4, 4))
        icon = _safe_icon("upload", "green", 42)
        if icon:
            self.create_image(56, 43, image=icon)
        selected = self.variable.get()
        has_file = selected and not selected.startswith("未选择")
        title = selected if has_file else self.empty_title
        subtitle = self.selected_subtitle if has_file else self.empty_subtitle
        if self.drag_hover:
            title = "松开鼠标保存到声音库"
            subtitle = "会自动加入列表并选中"
        self.create_text(112, 37, text=title, anchor="w", fill="#e5edf8", font=("Microsoft YaHei UI", 10, "bold"))
        self.create_text(112, 59, text=subtitle, anchor="w", fill="#8fa1b8", font=("Microsoft YaHei UI", 9))
        x1, y1, x2, y2 = self._preview_bounds()
        fill = "#263246" if self.preview_hover else "#111827"
        rounded_rect(self, x1, y1, x2, y2, 7, fill, "#334155", 1)
        self.create_text((x1 + x2) / 2, (y1 + y2) / 2, text="试听", fill="#dbeafe", font=("Microsoft YaHei UI", 9, "bold"))


class VoiceCloneSlider(tk.Canvas):
    def __init__(self, parent, variable, command=None):
        super().__init__(parent, width=104, height=30, bg=parent["bg"], highlightthickness=0, cursor="hand2")
        self.variable = variable
        self.command = command
        self._trace_id = self.variable.trace_add("write", lambda *_args: self.draw())
        self.bind("<Configure>", lambda _event: self.draw())
        self.bind("<Button-1>", self._set_from_event)
        self.bind("<B1-Motion>", self._set_from_event)
        self.bind("<Destroy>", self._destroy)
        self.draw()

    def _destroy(self, event):
        if event.widget is not self:
            return
        try:
            self.variable.trace_remove("write", self._trace_id)
        except tk.TclError:
            pass

    def _set_from_event(self, event):
        x0, x1 = 8, max(self.winfo_width() - 10, 9)
        value = round((event.x - x0) / max(x1 - x0, 1) * 100)
        value = max(0, min(100, value))
        if value != self.variable.get():
            self.variable.set(value)
            if self.command:
                self.command()

    def draw(self):
        if not self.winfo_exists():
            return
        self.delete("all")
        width = max(self.winfo_width(), 96)
        y = 15
        x0 = 8
        x1 = width - 10
        value = max(0, min(100, int(self.variable.get())))
        knob_x = x0 + (x1 - x0) * value / 100
        self.create_line(x0, y, x1, y, fill="#26364d", width=3, capstyle=tk.ROUND)
        self.create_line(x0, y, knob_x, y, fill="#24e6aa", width=3, capstyle=tk.ROUND)
        for tick in (0.25, 0.5, 0.75):
            tx = x0 + (x1 - x0) * tick
            self.create_oval(tx - 2, y - 2, tx + 2, y + 2, fill="#65f2ca", outline="")
        self.create_oval(knob_x - 6, y - 6, knob_x + 6, y + 6, fill="#e5e7eb", outline="#cbd5e1")


class VoiceCloneTimelineBar(tk.Canvas):
    def __init__(self, parent, seek_command=None):
        super().__init__(parent, height=54, bg=parent["bg"], highlightthickness=0, cursor="arrow")
        self.seek_command = seek_command
        self.title = "生成完成后可在这里试听"
        self.left_text = "00:00"
        self.right_text = "--:--"
        self.ratio = 0.0
        self.pulse = 0
        self.active = False
        self.complete = False
        self.seekable = False
        self.kind = "idle"
        self.bind("<Configure>", lambda _event: self.draw())
        self.bind("<Button-1>", self._seek)
        self.bind("<B1-Motion>", self._seek)
        self.draw()

    def set_state(self, *, kind=None, title=None, left_text=None, right_text=None, ratio=None, active=None, complete=None, seekable=None):
        if kind is not None:
            self.kind = kind
        if title is not None:
            self.title = title
        if left_text is not None:
            self.left_text = left_text
        if right_text is not None:
            self.right_text = right_text
        if ratio is not None:
            self.ratio = max(0.0, min(float(ratio or 0.0), 1.0))
        if active is not None:
            self.active = bool(active)
        if complete is not None:
            self.complete = bool(complete)
        if seekable is not None:
            self.seekable = bool(seekable)
            self.configure(cursor="hand2" if self.seekable else "arrow")
        self.draw()

    def tick(self):
        self.pulse = (self.pulse + 1) % 120
        self.draw()

    def _track_bounds(self):
        width = max(self.winfo_width(), 160)
        return 2, 32, width - 2, 43

    def _seek(self, event):
        if not self.seekable or not self.seek_command:
            return
        x1, _y1, x2, _y2 = self._track_bounds()
        ratio = (event.x - x1) / max(x2 - x1, 1)
        self.seek_command(max(0.0, min(ratio, 1.0)))

    def draw(self):
        if not self.winfo_exists():
            return
        self.delete("all")
        width = max(self.winfo_width(), 160)
        title_color = "#f4f8ff" if self.kind != "idle" else "#8fa4bf"
        meta_color = "#7f8da3" if self.kind != "generation" else "#c8d5e6"
        accent = "#29e6ae" if self.kind != "generation" else "#37d7ff"
        self.create_text(2, 15, text=self.title, anchor="w", fill=title_color, font=("Microsoft YaHei UI", 10, "bold"))
        self.create_text(width - 2, 15, text=self.right_text, anchor="e", fill=accent, font=("Consolas", 10, "bold"))
        self.create_text(2, 50, text=self.left_text, anchor="w", fill=meta_color, font=("Consolas", 9))
        x1, y1, x2, y2 = self._track_bounds()
        rounded_rect(self, x1, y1, x2, y2, 6, "#111b2b", "#26384f", 1)
        fill_width = int((x2 - x1) * max(0.0, min(self.ratio, 1.0)))
        if fill_width > 2:
            fx2 = x1 + fill_width
            if self.kind == "generation":
                rounded_gradient_rect(self, x1, y1, fx2, y2, 6, "#1f9bff", "#29e6ae", None, 1)
            else:
                rounded_gradient_rect(self, x1, y1, fx2, y2, 6, "#11b981", "#35f0be", None, 1)
        if self.complete:
            rounded_rect(self, x2 - 20, y1 - 2, x2 + 1, y2 + 2, 7, "#17b86a", None)
            self.create_text(x2 - 9, (y1 + y2) / 2, text="✓", fill="#04101a", font=("Microsoft YaHei UI", 9, "bold"))


class VoiceCloneMixin:
    def ensure_voice_clone_state(self):
        if hasattr(self, "voice_clone_engine_var"):
            return
        self.voice_clone_engine_var = tk.StringVar(value="声音克隆")
        self.voice_clone_voice_path_var = tk.StringVar(value="未选择声音")
        self.voice_clone_selected_voice_id_var = tk.StringVar(value="")
        self.voice_clone_current_voice_var = tk.StringVar(value="未选择声音")
        self.voice_clone_voice_file_path = ""
        self.voice_clone_output_var = tk.StringVar(value="WAV 22.05kHz（模型原生）")
        self.voice_clone_status_var = tk.StringVar(value="未检测")
        self.voice_clone_speed_var = tk.IntVar(value=VOICE_CLONE_DEFAULT_SPEED)
        self.voice_clone_library = []
        self.voice_clone_slider_value_labels = []
        self.voice_clone_running = False
        self.voice_clone_tts_ready = False
        self.voice_clone_tts_starting = False
        self.voice_clone_preload_started = False
        self.voice_clone_tts_start_token = 0
        self.voice_clone_release_when_idle = False
        self.voice_clone_tts_stop_failed = False
        self.voice_clone_cancel_requested = False
        self.voice_clone_active_process = None
        self.voice_clone_daemon_process = None
        self.voice_clone_last_output_path = ""
        self.voice_clone_last_preview_path = ""
        self.voice_clone_generation_progress_job = None
        self.voice_clone_generation_started_at = 0.0
        self.voice_clone_generation_estimate_seconds = 0.0
        self.voice_clone_generation_ratio = 0.0
        self.voice_clone_generation_pulse = 0
        self.voice_clone_player_path = ""
        self.voice_clone_player_duration_ms = 0
        self.voice_clone_player_pending_seek_ms = None
        self.voice_clone_player_update_job = None
        self.voice_clone_vlc_module = None
        self.voice_clone_vlc_instance = None
        self.voice_clone_vlc_player = None
        self.voice_clone_vlc_media = None

    def _build_voice_clone_page(self, parent):
        self.ensure_voice_clone_state()
        self.load_voice_clone_library()
        parent.columnconfigure(0, weight=1)
        for row in range(3):
            parent.rowconfigure(row, weight=0)
        parent.rowconfigure(0, weight=1)

        main = tk.Frame(parent, bg=self.colors["app"])
        main.grid(row=0, column=0, sticky="nsew", padx=(24, 24), pady=(16, 0))
        main.columnconfigure(0, weight=1, minsize=286)
        main.columnconfigure(1, weight=2, minsize=338)
        main.columnconfigure(2, weight=1, minsize=276)
        main.rowconfigure(0, weight=1)

        self._build_voice_clone_library_panel(main)
        self._build_voice_clone_script_panel(main)
        self._build_voice_clone_control_panel(main)

        footer_panel = RoundedPanel(parent, self.colors, "#0b1020", "#24364f", radius=12, height=184)
        footer_panel.grid(row=1, column=0, sticky="ew", padx=(24, 24), pady=(14, 14))
        self._build_voice_clone_footer(footer_panel.content)
        self.refresh_voice_clone_summary()
        self.set_voice_clone_buttons_state(False)
        if not self.voice_clone_tts_backend_is_ready():
            self.voice_clone_status_var.set("声音克隆未启动，请先点击底部“启动声音克隆”。")
        self._bind_body_mousewheel_tree(parent)

    def _build_voice_clone_library_panel(self, parent):
        left = tk.Frame(parent, bg="#101827", highlightthickness=1, highlightbackground="#24364f")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=0)
        left.columnconfigure(0, weight=1)
        left.rowconfigure(4, weight=1)

        self._section_title(left, "声音库", subtitle="保存常用克隆声音，生成时直接选择", info=True)

        tk.Label(left, text="上传声音", bg="#101827", fg="#dce7f5", font=("Microsoft YaHei UI", 10, "bold")).grid(
            row=1, column=0, sticky="w", padx=14, pady=(0, 8)
        )
        voice_upload = VoiceCloneUploadBox(
            left,
            self.voice_clone_voice_path_var,
            self.choose_voice_clone_voice_reference,
            self.preview_voice_clone_voice_reference,
            "#34d399",
            empty_title="拖入或上传声音样本",
            empty_subtitle="可一次选择多个音频，自动保存到声音库",
            selected_subtitle="当前声音已选中，点击可继续上传",
        )
        voice_upload.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 14))
        self.voice_clone_voice_upload_box = voice_upload
        self.after_idle(lambda widget=voice_upload: self.enable_voice_clone_audio_drop(widget, "voice"))

        library_box = tk.Frame(left, bg="#0b1220", highlightthickness=1, highlightbackground="#26384f")
        library_box.grid(row=4, column=0, sticky="nsew", padx=14, pady=(0, 12))
        library_box.columnconfigure(0, weight=1)
        library_box.rowconfigure(1, weight=1)
        tk.Label(library_box, text="已保存声音", bg="#0b1220", fg="#dce7f5", font=("Microsoft YaHei UI", 10, "bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 2)
        )
        list_wrap = tk.Frame(library_box, bg="#08101d", highlightthickness=1, highlightbackground="#20324b")
        list_wrap.grid(row=1, column=0, sticky="nsew", padx=12, pady=(8, 8))
        list_wrap.columnconfigure(0, weight=1)
        list_wrap.rowconfigure(0, weight=1)
        self.voice_clone_voice_listbox = tk.Listbox(
            list_wrap,
            height=8,
            activestyle="none",
            bg="#08101d",
            fg="#dbe8f7",
            selectbackground="#0f766e",
            selectforeground="#ffffff",
            relief=tk.FLAT,
            highlightthickness=0,
            bd=0,
            font=("Microsoft YaHei UI", 10),
        )
        self.voice_clone_voice_listbox.grid(row=0, column=0, sticky="nsew", padx=(8, 0), pady=8)
        self.voice_clone_voice_listbox.bind("<<ListboxSelect>>", self.on_voice_clone_library_selected)
        list_scroll = tk.Scrollbar(list_wrap, orient=tk.VERTICAL, command=self.voice_clone_voice_listbox.yview)
        list_scroll.grid(row=0, column=1, sticky="ns", pady=8)
        self.voice_clone_voice_listbox.configure(yscrollcommand=list_scroll.set)

        library_actions = tk.Frame(library_box, bg="#0b1220")
        library_actions.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 10))
        library_actions.columnconfigure(0, weight=1)
        library_actions.columnconfigure(1, weight=1)
        library_actions.columnconfigure(2, weight=1)
        OcrPillButton(library_actions, "上传", self.choose_voice_clone_voice_reference, "#1f2937", "#334155", width=86, icon="upload").grid(row=0, column=0, sticky="ew", padx=(0, 6))
        OcrPillButton(library_actions, "试听", self.preview_voice_clone_voice_reference, "#1f2937", "#334155", width=86, icon="play").grid(row=0, column=1, sticky="ew", padx=(0, 6))
        OcrPillButton(library_actions, "删除", self.delete_selected_voice_clone_library_voice, "#2a1720", "#7f1d1d", width=86, icon="trash").grid(row=0, column=2, sticky="ew")

        self.voice_clone_current_voice_label = tk.Label(
            left,
            textvariable=self.voice_clone_current_voice_var,
            bg="#101827",
            fg="#9fb1c8",
            font=("Microsoft YaHei UI", 9),
            wraplength=260,
            justify="left",
            anchor="w",
        )
        self.voice_clone_current_voice_label.grid(row=5, column=0, sticky="ew", padx=14, pady=(0, 10))

        self.voice_clone_check_btn = OcrPillButton(left, "检测当前声音", self.voice_clone_check_reference, "#0b3153", "#0b5f99", width=280, icon="wave")
        self.voice_clone_check_btn.grid(row=6, column=0, sticky="ew", padx=14, pady=(0, 12))
        status = tk.Frame(left, bg="#101827")
        status.grid(row=7, column=0, sticky="w", padx=14, pady=(0, 12))
        dot = tk.Canvas(status, width=10, height=10, bg="#101827", highlightthickness=0)
        dot.grid(row=0, column=0, padx=(0, 6))
        dot.create_oval(1, 1, 9, 9, fill="#6b7280", outline="")
        tk.Label(status, textvariable=self.voice_clone_status_var, bg="#101827", fg="#8fa4bf", font=("Microsoft YaHei UI", 9)).grid(row=0, column=1, sticky="w")
        self.refresh_voice_clone_library_ui()

    def _build_voice_clone_script_panel(self, parent):
        center = tk.Frame(parent, bg="#101827", highlightthickness=1, highlightbackground="#24364f")
        center.grid(row=0, column=1, sticky="nsew", padx=8, pady=0)
        center.columnconfigure(0, weight=1)
        center.rowconfigure(1, weight=1)

        self._section_title(center, "解说文案", right_text="0 字")

        text_wrap = tk.Frame(center, bg="#08101d", highlightthickness=1, highlightbackground="#20324b")
        text_wrap.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 0))
        text_wrap.columnconfigure(0, weight=1)
        text_wrap.rowconfigure(0, weight=1)
        self.voice_clone_script_text = tk.Text(
            text_wrap,
            width=1,
            height=10,
            wrap=tk.WORD,
            bg="#08101d",
            fg="#dbe8f7",
            insertbackground="#34f5bc",
            selectbackground="#176e5b",
            relief=tk.FLAT,
            font=("Microsoft YaHei UI", 11),
            padx=14,
            pady=12,
            bd=0,
        )
        self.voice_clone_script_text.grid(row=0, column=0, sticky="nsew")
        self.voice_clone_script_text.insert("1.0", VOICE_CLONE_SCRIPT_PLACEHOLDER)
        self._install_voice_clone_text_placeholder(
            self.voice_clone_script_text,
            VOICE_CLONE_SCRIPT_PLACEHOLDER,
            self.refresh_voice_clone_summary,
        )

        meta = tk.Frame(center, bg="#0b1220", highlightthickness=1, highlightbackground="#20324b")
        meta.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 10))
        meta.columnconfigure(2, weight=1)
        self.voice_clone_duration_label = tk.Label(meta, text="预计时长:  00:00", bg="#0b1220", fg="#7f8da3", font=("Microsoft YaHei UI", 9))
        self.voice_clone_duration_label.grid(row=0, column=0, padx=(12, 24), pady=9, sticky="w")
        self.voice_clone_words_label = tk.Label(meta, text="预计字数:  0", bg="#0b1220", fg="#7f8da3", font=("Microsoft YaHei UI", 9))
        self.voice_clone_words_label.grid(row=0, column=1, pady=9, sticky="w")

        action_row = tk.Frame(center, bg="#101827")
        action_row.grid(row=3, column=0, sticky="ew", padx=14, pady=(0, 14))
        action_row.columnconfigure(0, weight=1)
        action_row.columnconfigure(1, weight=1)
        action_row.columnconfigure(2, weight=1)
        OcrPillButton(action_row, "粘贴", self.paste_voice_clone_script, "#1f2937", "#334155", width=104, icon="paste").grid(row=0, column=0, sticky="ew", padx=(0, 8))
        OcrPillButton(action_row, "清空", self.clear_voice_clone_script, "#1f2937", "#334155", width=104, icon="trash").grid(row=0, column=1, sticky="ew", padx=(0, 8))
        OcrPillButton(action_row, "停顿优化", self.optimize_voice_clone_pauses, "#1f2937", "#334155", width=112, icon="wave").grid(row=0, column=2, sticky="ew")

    def _build_voice_clone_control_panel(self, parent):
        right = tk.Frame(parent, bg="#101827", highlightthickness=1, highlightbackground="#24364f")
        right.grid(row=0, column=2, sticky="nsew", padx=(8, 0), pady=0)
        right.columnconfigure(0, weight=1)
        right.rowconfigure(4, weight=1)

        self._section_title(right, "生成设置", info=True)
        engine_box = tk.Frame(right, bg="#0b1220", highlightthickness=1, highlightbackground="#26384f")
        engine_box.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 12))
        engine_box.columnconfigure(0, weight=1)
        tk.Label(engine_box, text="声音克隆", bg="#0b1220", fg="#ffffff", font=("Microsoft YaHei UI", 13, "bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 2)
        )
        tk.Label(engine_box, text="单声音快速克隆", bg="#0b1220", fg="#8fa4bf", font=("Microsoft YaHei UI", 9)).grid(
            row=1, column=0, sticky="w", padx=12, pady=(0, 10)
        )

        current_box = tk.Frame(right, bg="#0b1220", highlightthickness=1, highlightbackground="#26384f")
        current_box.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 12))
        current_box.columnconfigure(0, weight=1)
        tk.Label(current_box, text="当前声音", bg="#0b1220", fg="#dce7f5", font=("Microsoft YaHei UI", 10, "bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(10, 2)
        )
        tk.Label(current_box, textvariable=self.voice_clone_current_voice_var, bg="#0b1220", fg="#9fb1c8", font=("Microsoft YaHei UI", 9), wraplength=230, justify="left").grid(
            row=1, column=0, sticky="ew", padx=12, pady=(0, 10)
        )

        sliders = tk.Frame(right, bg="#101827")
        sliders.grid(row=3, column=0, sticky="ew", padx=14, pady=(0, 12))
        sliders.columnconfigure(1, weight=1)
        self.voice_clone_slider_value_labels = []
        self._voice_clone_slider(sliders, 0, "语速", self.voice_clone_speed_var, "x")

        reset_row = tk.Frame(right, bg="#101827")
        reset_row.grid(row=4, column=0, sticky="ew", padx=14, pady=(0, 12))
        reset_row.columnconfigure(0, weight=1)
        OcrPillButton(reset_row, "恢复默认", self.reset_voice_clone_controls, "#111827", "#253246", width=110, icon="reset").grid(row=0, column=0, sticky="e")

    def _build_voice_clone_footer(self, parent):
        parent.columnconfigure(0, weight=1)
        footer = tk.Frame(parent, bg="#0b1020")
        footer.grid(row=0, column=0, sticky="ew", padx=42, pady=8)
        footer.columnconfigure(0, weight=1)
        footer.columnconfigure(1, weight=1)
        footer.columnconfigure(2, weight=1, minsize=250)
        footer.columnconfigure(3, weight=1)
        footer.rowconfigure(0, weight=0)
        footer.rowconfigure(1, weight=0)

        timeline = tk.Frame(footer, bg="#0b1020", highlightthickness=1, highlightbackground="#24364f")
        timeline.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 8))
        timeline.columnconfigure(1, weight=1)
        self.voice_clone_player_btn = RoundedTextButton(
            timeline,
            "待生成",
            self.toggle_voice_clone_player,
            "#142034",
            width=92,
            height=46,
        )
        self.voice_clone_player_btn.grid(row=0, column=0, sticky="w", padx=(10, 12), pady=8)
        self.voice_clone_timeline_bar = VoiceCloneTimelineBar(timeline, self.seek_voice_clone_player)
        self.voice_clone_timeline_bar.grid(row=0, column=1, sticky="ew", padx=(0, 12), pady=4)
        self.voice_clone_player_btn.configure(state=tk.DISABLED)
        self.set_voice_clone_timeline_idle()

        self.voice_clone_start_tts_btn = VoiceCloneActionCard(
            footer,
            "启动声音克隆",
            "先加载声音克隆，成功后使用",
            "play",
            self.start_voice_clone_tts_backend,
            "#12304a",
            "#0d5f8f",
            width=220,
        )
        self.voice_clone_preview_btn = VoiceCloneActionCard(
            footer,
            "试听10秒",
            "生成预览，试听效果",
            "play",
            self.preview_voice_clone,
            "#121d2c",
            "#17283b",
            width=220,
        )
        self.voice_clone_generate_btn = VoiceCloneActionCard(
            footer,
            "生成克隆配音",
            "开始生成完整配音",
            "wave",
            self.generate_voice_clone_audio,
            "#0f7f55",
            "#16a34a",
            width=300,
        )
        self.voice_clone_export_btn = VoiceCloneActionCard(
            footer,
            "导出音频",
            "导出 MP3 / WAV",
            "download",
            self.export_voice_clone_audio,
            "#0f172a",
            "#172133",
            width=220,
        )
        self.voice_clone_start_tts_btn.grid(row=1, column=0, sticky="ew", padx=(0, 10))
        self.voice_clone_preview_btn.grid(row=1, column=1, sticky="ew", padx=(0, 10))
        self.voice_clone_generate_btn.grid(row=1, column=2, sticky="ew", padx=(0, 10))
        self.voice_clone_export_btn.grid(row=1, column=3, sticky="ew")

    def _section_title(self, parent, title, subtitle="", right_text="", info=False):
        frame = tk.Frame(parent, bg=parent["bg"])
        frame.grid(row=0, column=0, sticky="ew", padx=14, pady=(14, 12))
        frame.columnconfigure(0, weight=1)
        title_row = tk.Frame(frame, bg=parent["bg"])
        title_row.grid(row=0, column=0, sticky="w")
        tk.Label(title_row, text=title, bg=parent["bg"], fg="#ffffff", font=("Microsoft YaHei UI", 14, "bold")).grid(row=0, column=0, sticky="w")
        if info:
            tk.Label(title_row, text="ⓘ", bg=parent["bg"], fg="#94a3b8", font=("Microsoft YaHei UI", 12, "bold")).grid(row=0, column=1, sticky="w", padx=(8, 0))
        if right_text:
            self.voice_clone_script_count_label = tk.Label(
                frame,
                text=right_text,
                bg=parent["bg"],
                fg="#a6b4c8",
                font=("Microsoft YaHei UI", 9),
                anchor="e",
            )
            self.voice_clone_script_count_label.grid(row=0, column=1, sticky="e")
        if subtitle:
            tk.Label(frame, text=subtitle, bg=parent["bg"], fg="#8fa4bf", font=("Microsoft YaHei UI", 9)).grid(row=1, column=0, sticky="w", pady=(3, 0))

    def _voice_clone_slider(self, parent, row, label, variable, suffix="%"):
        tk.Label(parent, text=label, bg="#101827", fg="#cbd5e1", font=("Microsoft YaHei UI", 9, "bold"), width=7, anchor="w").grid(
            row=row, column=0, sticky="w", pady=7
        )
        scale = VoiceCloneSlider(parent, variable, self._on_voice_clone_slider_change)
        scale.grid(row=row, column=1, sticky="ew", pady=7, padx=(8, 8))
        value_label = tk.Label(parent, text="", bg="#101827", fg="#34f5bc", font=("Consolas", 9, "bold"), width=5, anchor="e")
        value_label.grid(
            row=row, column=2, sticky="e", pady=7
        )
        self.voice_clone_slider_value_labels.append((value_label, variable, suffix))
        self._refresh_voice_clone_slider_values()

    def _on_voice_clone_slider_change(self):
        self._refresh_voice_clone_slider_values()
        self.refresh_voice_clone_summary()

    def _refresh_voice_clone_slider_values(self):
        for label, variable, suffix in getattr(self, "voice_clone_slider_value_labels", []):
            value = variable.get()
            text = f"{0.75 + value / 100 * 0.5:.2f}x" if suffix == "x" else f"{value}%"
            label.configure(text=text)

    def reset_voice_clone_controls(self):
        self.voice_clone_speed_var.set(VOICE_CLONE_DEFAULT_SPEED)
        self._refresh_voice_clone_slider_values()
        self.voice_clone_status_var.set("生成设置已恢复默认")
        self.refresh_voice_clone_summary()

    def set_voice_clone_timeline_idle(self):
        if hasattr(self, "voice_clone_player_btn") and self.voice_clone_player_btn.winfo_exists():
            self.voice_clone_player_btn.configure(text="待生成", state=tk.DISABLED)
        if hasattr(self, "voice_clone_timeline_bar") and self.voice_clone_timeline_bar.winfo_exists():
            self.voice_clone_timeline_bar.set_state(
                kind="idle",
                title="生成完成后可在这里试听",
                left_text="00:00",
                right_text="--:--",
                ratio=0,
                active=False,
                complete=False,
                seekable=False,
            )

    def format_voice_clone_timecode(self, seconds):
        seconds = max(0, int(math.ceil(float(seconds or 0))))
        minutes, remain = divmod(seconds, 60)
        if minutes < 60:
            return f"{minutes:02d}:{remain:02d}"
        hours, minutes = divmod(minutes, 60)
        return f"{hours:d}:{minutes:02d}:{remain:02d}"

    def estimate_voice_clone_generation_seconds(self, text, mode):
        char_count = len(str(text or "").strip())
        audio_seconds = max(4.0, char_count / 4.2)
        base = 8.0 if mode == "preview" else 14.0
        estimate = base + audio_seconds * (0.55 if mode == "preview" else 0.9)
        return max(10.0, min(estimate, 420.0))

    def start_voice_clone_generation_progress(self, mode, text):
        self.stop_voice_clone_player(reset_ui=False)
        self.cancel_voice_clone_player_update()
        self.voice_clone_player_path = ""
        self.voice_clone_generation_started_at = time.monotonic()
        self.voice_clone_generation_estimate_seconds = self.estimate_voice_clone_generation_seconds(text, mode)
        self.voice_clone_generation_ratio = 0.02
        self.voice_clone_generation_pulse = 0
        if hasattr(self, "voice_clone_player_btn") and self.voice_clone_player_btn.winfo_exists():
            self.voice_clone_player_btn.configure(text="生成中", state=tk.DISABLED)
        self.update_voice_clone_generation_progress(mode)
        self.schedule_voice_clone_generation_progress(mode)

    def schedule_voice_clone_generation_progress(self, mode):
        self.cancel_voice_clone_generation_progress()
        self.voice_clone_generation_progress_job = self.after(90, lambda mode=mode: self.animate_voice_clone_generation_progress(mode))

    def cancel_voice_clone_generation_progress(self):
        job = getattr(self, "voice_clone_generation_progress_job", None)
        if job:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        self.voice_clone_generation_progress_job = None

    def animate_voice_clone_generation_progress(self, mode):
        self.voice_clone_generation_progress_job = None
        if not getattr(self, "voice_clone_running", False):
            return
        elapsed = max(0.0, time.monotonic() - self.voice_clone_generation_started_at)
        estimate = max(float(self.voice_clone_generation_estimate_seconds or 1), 1.0)
        target = min(0.94, max(0.02, elapsed / estimate))
        gap = target - self.voice_clone_generation_ratio
        if gap > 0:
            self.voice_clone_generation_ratio += max(0.002, gap * 0.18)
        self.voice_clone_generation_pulse = (self.voice_clone_generation_pulse + 1) % 120
        self.update_voice_clone_generation_progress(mode)
        self.schedule_voice_clone_generation_progress(mode)

    def update_voice_clone_generation_progress(self, mode):
        if not hasattr(self, "voice_clone_timeline_bar") or not self.voice_clone_timeline_bar.winfo_exists():
            return
        elapsed = max(0.0, time.monotonic() - self.voice_clone_generation_started_at)
        estimate = max(float(self.voice_clone_generation_estimate_seconds or 1), 1.0)
        percent = int(max(0.0, min(self.voice_clone_generation_ratio, 0.99)) * 100)
        left = f"已用 {self.format_voice_clone_timecode(elapsed)} / 预计 {self.format_voice_clone_timecode(estimate)}"
        title = "正在生成试听音频" if mode == "preview" else "正在生成完整克隆配音"
        self.voice_clone_timeline_bar.pulse = self.voice_clone_generation_pulse
        self.voice_clone_timeline_bar.set_state(
            kind="generation",
            title=title,
            left_text=left,
            right_text=f"{percent}%",
            ratio=self.voice_clone_generation_ratio,
            active=True,
            complete=False,
            seekable=False,
        )

    def finish_voice_clone_generation_progress(self, output_path, mode):
        self.cancel_voice_clone_generation_progress()
        elapsed = max(0.0, time.monotonic() - self.voice_clone_generation_started_at)
        if hasattr(self, "voice_clone_timeline_bar") and self.voice_clone_timeline_bar.winfo_exists():
            self.voice_clone_timeline_bar.set_state(
                kind="generation",
                title="生成完成，已载入播放器",
                left_text=f"用时 {self.format_voice_clone_timecode(elapsed)}",
                right_text="100%",
                ratio=1,
                active=False,
                complete=True,
                seekable=False,
            )
        self.load_voice_clone_player(output_path, mode)

    def fail_voice_clone_generation_progress(self, message):
        self.cancel_voice_clone_generation_progress()
        if hasattr(self, "voice_clone_player_btn") and self.voice_clone_player_btn.winfo_exists():
            self.voice_clone_player_btn.configure(text="待生成", state=tk.DISABLED)
        if hasattr(self, "voice_clone_timeline_bar") and self.voice_clone_timeline_bar.winfo_exists():
            self.voice_clone_timeline_bar.set_state(
                kind="idle",
                title="生成失败，请调整文案或参考音频后重试",
                left_text=str(message or "")[:42],
                right_text="失败",
                ratio=0,
                active=False,
                complete=False,
                seekable=False,
            )

    def probe_voice_clone_player_duration_ms(self, path):
        audio = Path(path)
        if not audio.exists():
            return 0
        if audio.suffix.lower() == ".wav":
            try:
                with wave.open(str(audio), "rb") as source:
                    rate = source.getframerate() or 1
                    return int(source.getnframes() / rate * 1000)
            except (wave.Error, OSError, EOFError):
                pass
        try:
            probe = voice_clone_backend.probe_audio(str(audio))
            return int(float(probe.get("duration") or 0) * 1000)
        except Exception:
            return 0

    def load_voice_clone_player(self, output_path, mode):
        path = str(output_path or "")
        if not path or not Path(path).exists():
            self.set_voice_clone_timeline_idle()
            return
        self.voice_clone_player_path = path
        self.voice_clone_player_duration_ms = self.probe_voice_clone_player_duration_ms(path)
        self.voice_clone_player_pending_seek_ms = None
        self.voice_clone_vlc_media = None
        if hasattr(self, "voice_clone_player_btn") and self.voice_clone_player_btn.winfo_exists():
            self.voice_clone_player_btn.configure(text="播放", state=tk.NORMAL)
        self.update_voice_clone_player_timeline(0)

    def ensure_voice_clone_audio_player(self):
        if self.voice_clone_vlc_player is not None:
            return True
        self.voice_clone_vlc_module = load_vlc_module()
        if self.voice_clone_vlc_module is None:
            self.voice_clone_status_var.set("内置播放器不可用，请检查 VLC 运行库")
            return False
        try:
            self.voice_clone_vlc_instance = self.voice_clone_vlc_module.Instance("--no-video", "--quiet")
            self.voice_clone_vlc_player = self.voice_clone_vlc_instance.media_player_new()
            return self.voice_clone_vlc_player is not None
        except Exception as error:
            self.voice_clone_status_var.set(f"播放器启动失败：{str(error)[:40]}")
            self.voice_clone_vlc_player = None
            return False

    def configure_voice_clone_player_media(self):
        if not self.voice_clone_player_path or not Path(self.voice_clone_player_path).exists():
            return False
        if not self.ensure_voice_clone_audio_player():
            return False
        if self.voice_clone_vlc_media is not None:
            return True
        try:
            media = self.voice_clone_vlc_instance.media_new_path(self.voice_clone_player_path)
            media.add_option(":no-video")
            self.voice_clone_vlc_player.set_media(media)
            self.voice_clone_vlc_media = media
            return True
        except Exception as error:
            self.voice_clone_status_var.set(f"播放器载入失败：{str(error)[:40]}")
            return False

    def toggle_voice_clone_player(self):
        if not self.voice_clone_player_path:
            return
        if not self.configure_voice_clone_player_media():
            return
        player = self.voice_clone_vlc_player
        try:
            state = player.get_state()
            ended = self.voice_clone_vlc_module is not None and state == self.voice_clone_vlc_module.State.Ended
        except Exception:
            ended = False
        try:
            if player.is_playing():
                player.pause()
                self.voice_clone_player_btn.configure(text="播放")
                self.schedule_voice_clone_player_update()
                return
            if ended:
                player.stop()
                self.voice_clone_vlc_media = None
                if not self.configure_voice_clone_player_media():
                    return
            player.play()
            if self.voice_clone_player_pending_seek_ms is not None:
                self.after(180, self.apply_voice_clone_pending_seek)
            self.voice_clone_player_btn.configure(text="暂停")
            self.schedule_voice_clone_player_update()
        except Exception as error:
            self.voice_clone_status_var.set(f"播放失败：{str(error)[:40]}")

    def apply_voice_clone_pending_seek(self):
        player = self.voice_clone_vlc_player
        if player is None or self.voice_clone_player_pending_seek_ms is None:
            return
        try:
            player.set_time(int(self.voice_clone_player_pending_seek_ms))
            self.voice_clone_player_pending_seek_ms = None
        except Exception:
            pass

    def seek_voice_clone_player(self, ratio):
        if not self.voice_clone_player_path:
            return
        duration = max(int(self.voice_clone_player_duration_ms or 0), 0)
        if duration <= 0:
            return
        target_ms = int(duration * max(0.0, min(float(ratio or 0.0), 1.0)))
        self.voice_clone_player_pending_seek_ms = target_ms
        if self.voice_clone_vlc_player is not None:
            try:
                self.voice_clone_vlc_player.set_time(target_ms)
                self.voice_clone_player_pending_seek_ms = None
            except Exception:
                pass
        self.update_voice_clone_player_timeline(target_ms)

    def schedule_voice_clone_player_update(self):
        self.cancel_voice_clone_player_update()
        self.voice_clone_player_update_job = self.after(180, self.update_voice_clone_player_position)

    def cancel_voice_clone_player_update(self):
        job = getattr(self, "voice_clone_player_update_job", None)
        if job:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        self.voice_clone_player_update_job = None

    def update_voice_clone_player_position(self):
        self.voice_clone_player_update_job = None
        player = self.voice_clone_vlc_player
        current_ms = int(self.voice_clone_player_pending_seek_ms or 0)
        is_playing = False
        ended = False
        if player is not None:
            try:
                current_ms = max(0, int(player.get_time()))
                length = int(player.get_length())
                if length > 0:
                    self.voice_clone_player_duration_ms = length
                is_playing = bool(player.is_playing())
                state = player.get_state()
                ended = self.voice_clone_vlc_module is not None and state == self.voice_clone_vlc_module.State.Ended
            except Exception:
                pass
        self.update_voice_clone_player_timeline(current_ms)
        if ended:
            if hasattr(self, "voice_clone_player_btn") and self.voice_clone_player_btn.winfo_exists():
                self.voice_clone_player_btn.configure(text="播放")
            return
        if is_playing:
            if hasattr(self, "voice_clone_player_btn") and self.voice_clone_player_btn.winfo_exists():
                self.voice_clone_player_btn.configure(text="暂停")
            self.schedule_voice_clone_player_update()
        else:
            if hasattr(self, "voice_clone_player_btn") and self.voice_clone_player_btn.winfo_exists():
                self.voice_clone_player_btn.configure(text="播放")

    def update_voice_clone_player_timeline(self, current_ms):
        if not hasattr(self, "voice_clone_timeline_bar") or not self.voice_clone_timeline_bar.winfo_exists():
            return
        duration_ms = max(int(self.voice_clone_player_duration_ms or 0), 0)
        current_ms = max(0, min(int(current_ms or 0), duration_ms if duration_ms > 0 else int(current_ms or 0)))
        ratio = current_ms / duration_ms if duration_ms > 0 else 0
        filename = Path(self.voice_clone_player_path).name if self.voice_clone_player_path else "生成音频"
        self.voice_clone_timeline_bar.set_state(
            kind="player",
            title=f"已生成：{filename}",
            left_text=f"{self.format_voice_clone_timecode(current_ms / 1000)} / {self.format_voice_clone_timecode(duration_ms / 1000)}",
            right_text="可直接试听",
            ratio=ratio,
            active=False,
            complete=False,
            seekable=duration_ms > 0,
        )

    def stop_voice_clone_player(self, reset_ui=True):
        self.cancel_voice_clone_player_update()
        player = getattr(self, "voice_clone_vlc_player", None)
        if player is not None:
            try:
                player.stop()
            except Exception:
                pass
        self.voice_clone_vlc_media = None
        self.voice_clone_player_pending_seek_ms = None
        if reset_ui:
            self.set_voice_clone_timeline_idle()

    def _install_voice_clone_text_placeholder(self, widget, placeholder, refresh_callback=None):
        widget._voice_clone_placeholder = placeholder
        widget._voice_clone_normal_fg = "#dbe8f7"
        widget._voice_clone_placeholder_fg = "#8fa4bf"
        widget.configure(fg=widget._voice_clone_placeholder_fg)

        def on_focus_in(_event=None):
            self._clear_voice_clone_text_placeholder(widget, placeholder)

        def on_focus_out(_event=None):
            self._restore_voice_clone_text_placeholder(widget, placeholder)
            if refresh_callback:
                refresh_callback()

        def on_key_press(event=None):
            if event and event.keysym in {"Tab", "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R"}:
                return
            self._clear_voice_clone_text_placeholder(widget, placeholder)

        def on_key_release(_event=None):
            self._remove_voice_clone_placeholder_prefix(widget, placeholder)
            if refresh_callback:
                refresh_callback()

        widget.bind("<FocusIn>", on_focus_in, add="+")
        widget.bind("<Button-1>", on_focus_in, add="+")
        widget.bind("<KeyPress>", on_key_press, add="+")
        widget.bind("<KeyRelease>", on_key_release, add="+")
        widget.bind("<FocusOut>", on_focus_out, add="+")

    def _clear_voice_clone_text_placeholder(self, widget, placeholder):
        if widget.get("1.0", tk.END).strip() == placeholder:
            widget.delete("1.0", tk.END)
        widget.configure(fg=getattr(widget, "_voice_clone_normal_fg", "#dbe8f7"))

    def _restore_voice_clone_text_placeholder(self, widget, placeholder):
        if widget.get("1.0", tk.END).strip():
            widget.configure(fg=getattr(widget, "_voice_clone_normal_fg", "#dbe8f7"))
            return
        widget.insert("1.0", placeholder)
        widget.configure(fg=getattr(widget, "_voice_clone_placeholder_fg", "#8fa4bf"))

    def _remove_voice_clone_placeholder_prefix(self, widget, placeholder):
        text = widget.get("1.0", tk.END)
        if not text.startswith(placeholder) or text.strip() == placeholder:
            return
        widget.delete("1.0", f"1.0+{len(placeholder)}c")
        widget.configure(fg=getattr(widget, "_voice_clone_normal_fg", "#dbe8f7"))

    def voice_clone_library_dir(self) -> Path:
        root = voice_clone_backend.voice_clone_work_root() / "voice_library"
        root.mkdir(parents=True, exist_ok=True)
        return root

    def voice_clone_library_manifest_path(self) -> Path:
        return self.voice_clone_library_dir() / "voices.json"

    def load_voice_clone_library(self):
        try:
            payload = json.loads(self.voice_clone_library_manifest_path().read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            payload = {}
        raw_voices = payload.get("voices") if isinstance(payload, dict) else []
        cleaned = []
        seen_ids = set()
        for item in raw_voices if isinstance(raw_voices, list) else []:
            if not isinstance(item, dict):
                continue
            path = Path(str(item.get("path") or ""))
            if not path.is_file() or path.suffix.lower() not in VOICE_CLONE_AUDIO_EXTS:
                continue
            voice_id = str(item.get("id") or "").strip() or f"voice_{uuid.uuid4().hex}"
            if voice_id in seen_ids:
                voice_id = f"voice_{uuid.uuid4().hex}"
            seen_ids.add(voice_id)
            name = str(item.get("name") or path.stem).strip() or path.stem
            cleaned.append(
                {
                    "id": voice_id,
                    "name": name[:64],
                    "path": str(path),
                    "duration": float(item.get("duration") or 0),
                    "created_at": float(item.get("created_at") or time.time()),
                }
            )
        self.voice_clone_library = cleaned
        selected_id = str(payload.get("selected_id") or "") if isinstance(payload, dict) else ""
        if selected_id and any(item["id"] == selected_id for item in cleaned):
            self.select_voice_clone_library_voice(selected_id, update_list=False, save=False)
        elif cleaned and not getattr(self, "voice_clone_voice_file_path", ""):
            self.select_voice_clone_library_voice(cleaned[0]["id"], update_list=False, save=False)
        else:
            self.update_voice_clone_current_voice_label()

    def save_voice_clone_library(self):
        payload = {
            "selected_id": self.voice_clone_selected_voice_id_var.get(),
            "voices": getattr(self, "voice_clone_library", []),
        }
        path = self.voice_clone_library_manifest_path()
        temporary = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)

    def voice_clone_library_display_text(self, item):
        name = str(item.get("name") or "未命名声音")
        duration = float(item.get("duration") or 0)
        suffix = f"  {duration:.1f}s" if duration > 0 else ""
        return f"{name}{suffix}"

    def refresh_voice_clone_library_ui(self):
        listbox = getattr(self, "voice_clone_voice_listbox", None)
        voices = getattr(self, "voice_clone_library", [])
        if listbox and listbox.winfo_exists():
            listbox.delete(0, tk.END)
            if voices:
                for item in voices:
                    listbox.insert(tk.END, self.voice_clone_library_display_text(item))
                selected_id = self.voice_clone_selected_voice_id_var.get()
                for index, item in enumerate(voices):
                    if item["id"] == selected_id:
                        listbox.selection_set(index)
                        listbox.see(index)
                        break
            else:
                listbox.insert(tk.END, "还没有保存声音")
        self.update_voice_clone_current_voice_label()

    def update_voice_clone_current_voice_label(self):
        current = self.current_voice_clone_library_item()
        if current:
            self.voice_clone_current_voice_var.set(self.voice_clone_library_display_text(current))
        else:
            self.voice_clone_current_voice_var.set("未选择声音")

    def current_voice_clone_library_item(self):
        selected_id = self.voice_clone_selected_voice_id_var.get()
        for item in getattr(self, "voice_clone_library", []):
            if item.get("id") == selected_id:
                return item
        return None

    def on_voice_clone_library_selected(self, _event=None):
        listbox = getattr(self, "voice_clone_voice_listbox", None)
        if not listbox:
            return
        selection = listbox.curselection()
        if not selection:
            return
        index = int(selection[0])
        voices = getattr(self, "voice_clone_library", [])
        if index < 0 or index >= len(voices):
            return
        self.select_voice_clone_library_voice(voices[index]["id"])

    def select_voice_clone_library_voice(self, voice_id, update_list=True, save=True):
        selected = None
        for item in getattr(self, "voice_clone_library", []):
            if item.get("id") == voice_id:
                selected = item
                break
        if not selected:
            self.voice_clone_selected_voice_id_var.set("")
            self.voice_clone_voice_file_path = ""
            self.voice_clone_voice_path_var.set("未选择声音")
            self.update_voice_clone_current_voice_label()
            return False
        self.voice_clone_selected_voice_id_var.set(selected["id"])
        self.voice_clone_voice_file_path = selected["path"]
        self.voice_clone_voice_path_var.set(selected["name"])
        self.update_voice_clone_current_voice_label()
        if update_list:
            self.refresh_voice_clone_library_ui()
        if save:
            self.save_voice_clone_library()
        self.voice_clone_status_var.set(f"已选择声音：{selected['name']}")
        return True

    def add_voice_clone_library_voice(self, path):
        audio_path = Path(path)
        if not audio_path.exists() or not audio_path.is_file():
            messagebox.showinfo("文件不存在", "音频文件不存在，请重新选择。")
            return None
        if audio_path.suffix.lower() not in VOICE_CLONE_AUDIO_EXTS:
            messagebox.showinfo("音频格式不支持", "请使用 MP3、WAV、M4A、FLAC、OGG 或 AAC 音频文件。")
            return None
        try:
            if audio_path.stat().st_size > 20 * 1024 * 1024:
                messagebox.showinfo("音频文件过大", "声音样本不能超过 20MB。")
                return None
        except OSError:
            messagebox.showinfo("无法读取音频", "音频文件无法读取，请重新选择。")
            return None
        library_dir = self.voice_clone_library_dir()
        audio_dir = library_dir / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        safe_stem = "".join(ch if ch.isalnum() or ch in {" ", "-", "_"} else "_" for ch in audio_path.stem).strip()
        safe_stem = (safe_stem or "voice")[:48]
        voice_id = f"voice_{uuid.uuid4().hex}"
        target = audio_dir / f"{time.strftime('%Y%m%d_%H%M%S')}_{voice_id}_{safe_stem}{audio_path.suffix.lower()}"
        shutil.copy2(audio_path, target)
        try:
            duration = self.probe_voice_clone_player_duration_ms(target) / 1000.0
        except Exception:
            duration = 0.0
        entry = {
            "id": voice_id,
            "name": audio_path.stem[:64] or safe_stem,
            "path": str(target),
            "duration": round(float(duration or 0), 2),
            "created_at": time.time(),
        }
        self.voice_clone_library.insert(0, entry)
        self.select_voice_clone_library_voice(voice_id, update_list=False, save=False)
        return entry

    def add_voice_clone_library_voices(self, paths):
        added = []
        for path in paths:
            entry = self.add_voice_clone_library_voice(path)
            if entry:
                added.append(entry)
        if added:
            self.save_voice_clone_library()
            self.refresh_voice_clone_library_ui()
            self.voice_clone_status_var.set(f"已保存 {len(added)} 个声音")
        return added

    def delete_selected_voice_clone_library_voice(self):
        current = self.current_voice_clone_library_item()
        if not current:
            messagebox.showinfo("没有选择声音", "请先在声音库里选择一个声音。")
            return
        self.voice_clone_library = [
            item for item in getattr(self, "voice_clone_library", [])
            if item.get("id") != current.get("id")
        ]
        try:
            path = Path(current.get("path") or "")
            path.resolve().relative_to(self.voice_clone_library_dir().resolve())
            if path.exists():
                path.unlink()
        except (OSError, ValueError):
            pass
        if self.voice_clone_library:
            self.select_voice_clone_library_voice(self.voice_clone_library[0]["id"], update_list=False, save=False)
        else:
            self.select_voice_clone_library_voice("", update_list=False, save=False)
        self.save_voice_clone_library()
        self.refresh_voice_clone_library_ui()
        self.voice_clone_status_var.set("声音已删除")

    def enable_voice_clone_audio_drop(self, widget, target):
        if not widget.winfo_exists():
            return
        dnd_files, tkinter_dnd = get_tkinterdnd_module()
        if dnd_files is None or tkinter_dnd is None:
            return
        try:
            if not getattr(self, "tkdnd_loaded", False):
                tkinter_dnd.require(self)
                self.tkdnd_loaded = True
            widget.drop_target_register(dnd_files)
            widget.dnd_bind("<<Drop>>", lambda event, drop_target=target, drop_widget=widget: self.on_voice_clone_audio_dropped(event, drop_target, drop_widget))
            widget.dnd_bind("<<DropEnter>>", lambda event, drop_widget=widget: self.on_voice_clone_drop_hover(event, drop_widget, True))
            widget.dnd_bind("<<DropLeave>>", lambda event, drop_widget=widget: self.on_voice_clone_drop_hover(event, drop_widget, False))
        except Exception:
            return

    def on_voice_clone_drop_hover(self, _event, widget, active):
        if widget and widget.winfo_exists() and hasattr(widget, "set_drag_hover"):
            widget.set_drag_hover(active)
        return "copy" if active else "break"

    def on_voice_clone_audio_dropped(self, event, target, widget):
        if widget and widget.winfo_exists() and hasattr(widget, "set_drag_hover"):
            widget.set_drag_hover(False)
        paths = self.normalize_voice_clone_drop_paths(getattr(event, "data", ""))
        audio_paths = self.voice_clone_audio_paths(paths)
        if not audio_paths:
            messagebox.showinfo("音频格式不支持", "请拖入 MP3、WAV、M4A、FLAC、OGG 或 AAC 音频文件。")
            return "break"
        self.add_voice_clone_library_voices(audio_paths)
        return "break"

    def normalize_voice_clone_drop_paths(self, raw_paths):
        if not raw_paths:
            return []
        if isinstance(raw_paths, (list, tuple)):
            raw_parts = list(raw_paths)
        else:
            try:
                raw_parts = list(self.tk.splitlist(raw_paths))
            except tk.TclError:
                raw_parts = [raw_paths]
        paths = []
        seen = set()
        for raw_part in raw_parts:
            path = str(raw_part or "").strip().strip("{}").strip("\"'")
            if not path:
                continue
            key = os.path.normcase(os.path.abspath(path))
            if key in seen:
                continue
            seen.add(key)
            paths.append(path)
        return paths

    def first_voice_clone_audio_path(self, paths):
        for path in paths:
            audio_path = Path(path)
            if audio_path.exists() and audio_path.is_file() and audio_path.suffix.lower() in VOICE_CLONE_AUDIO_EXTS:
                return str(audio_path)
        return ""

    def voice_clone_audio_paths(self, paths):
        return [
            str(Path(path))
            for path in paths
            if Path(path).exists()
            and Path(path).is_file()
            and Path(path).suffix.lower() in VOICE_CLONE_AUDIO_EXTS
        ]

    def set_voice_clone_audio_reference(self, target, path):
        del target
        entry = self.add_voice_clone_library_voice(path)
        if entry:
            self.save_voice_clone_library()
            self.refresh_voice_clone_library_ui()
            self.voice_clone_status_var.set(f"已保存声音：{entry['name']}")
        return bool(entry)

    def choose_voice_clone_voice_reference(self):
        paths = self._ask_voice_clone_audio_files("选择要保存的声音")
        if paths:
            self.add_voice_clone_library_voices(paths)

    def _ask_voice_clone_audio_files(self, title):
        return filedialog.askopenfilenames(
            title=title,
            filetypes=(
                ("音频文件", "*.wav *.mp3 *.m4a *.flac *.ogg *.aac"),
                ("所有文件", "*.*"),
            ),
        )

    def _short_path(self, path):
        name = Path(path).name
        return name if len(name) <= 34 else name[:16] + "..." + name[-14:]

    def preview_voice_clone_voice_reference(self):
        self._open_voice_clone_audio_reference(self.voice_clone_voice_file_path, "当前声音")

    def _open_voice_clone_audio_reference(self, path, label):
        if not path:
            messagebox.showinfo("没有参考音频", f"请先选择{label}音频。")
            return
        try:
            audio_path = Path(path)
        except (TypeError, ValueError):
            audio_path = None
        if not audio_path or not audio_path.exists():
            messagebox.showinfo("参考音频不存在", f"{label}音频文件找不到，请重新选择。")
            return
        try:
            if os.name == "nt":
                os.startfile(str(audio_path))
            else:
                messagebox.showinfo("试听参考音频", str(audio_path))
        except OSError as error:
            messagebox.showerror("无法试听", f"打开音频失败：{error}")

    def paste_voice_clone_script(self):
        try:
            text = self.clipboard_get()
        except tk.TclError:
            text = ""
        if not text.strip():
            messagebox.showinfo("没有可粘贴内容", "剪贴板里没有文案。")
            return
        self.voice_clone_script_text.delete("1.0", tk.END)
        self.voice_clone_script_text.insert("1.0", text.strip())
        self.voice_clone_script_text.configure(
            fg=getattr(self.voice_clone_script_text, "_voice_clone_normal_fg", "#dbe8f7")
        )
        self.voice_clone_status_var.set("已粘贴文案")
        self.refresh_voice_clone_summary()

    def clear_voice_clone_script(self):
        self.voice_clone_script_text.delete("1.0", tk.END)
        self._restore_voice_clone_text_placeholder(self.voice_clone_script_text, VOICE_CLONE_SCRIPT_PLACEHOLDER)
        self.voice_clone_status_var.set("文案已清空")
        self.refresh_voice_clone_summary()

    def optimize_voice_clone_pauses(self):
        text = self.get_voice_clone_script_text()
        if not text:
            messagebox.showinfo("没有文案", "先粘贴电影解说文案，再优化停顿。")
            return
        replacements = {
            "。": "。\n",
            "！": "！\n",
            "？": "？\n",
            "；": "；\n",
        }
        for old, new in replacements.items():
            text = text.replace(old, new)
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        self.voice_clone_script_text.delete("1.0", tk.END)
        self.voice_clone_script_text.insert("1.0", "\n".join(lines))
        self.voice_clone_script_text.configure(
            fg=getattr(self.voice_clone_script_text, "_voice_clone_normal_fg", "#dbe8f7")
        )
        self.voice_clone_status_var.set("已按句子整理停顿")
        self.refresh_voice_clone_summary()

    def refresh_voice_clone_summary(self):
        if not hasattr(self, "voice_clone_script_text"):
            return
        effective = self.get_voice_clone_script_text()
        paragraphs = [line for line in effective.splitlines() if line.strip()]
        char_count = len(effective)
        estimated_seconds = max(0, round(char_count / 4.2))
        if hasattr(self, "voice_clone_script_count_label"):
            self.voice_clone_script_count_label.configure(text=f"{char_count} 字")
        if hasattr(self, "voice_clone_duration_label"):
            self.voice_clone_duration_label.configure(text=f"预计时长:  {self._format_voice_clone_duration(estimated_seconds)}")
        if hasattr(self, "voice_clone_words_label"):
            self.voice_clone_words_label.configure(text=f"预计字数:  {char_count}")
        if hasattr(self, "voice_clone_summary_label"):
            self.voice_clone_summary_label.configure(text=f"段落 {len(paragraphs)} / 字数 {char_count} / 预计 {estimated_seconds} 秒")

    def _format_voice_clone_duration(self, seconds):
        minutes, remain = divmod(max(0, int(seconds)), 60)
        return f"{minutes:02d}:{remain:02d}"

    def voice_clone_tts_backend_is_ready(self):
        if not getattr(self, "voice_clone_tts_ready", False):
            return False
        try:
            daemon = voice_clone_backend.get_indextts1_daemon()
            ready = bool(daemon.is_alive() and daemon.ready_event.is_set())
        except Exception:
            ready = False
        if not ready:
            self.voice_clone_tts_ready = False
        return ready

    def format_voice_clone_tts_error(self, error):
        message = voice_clone_backend.public_voice_clone_text(str(error or "").strip())
        lowered = message.lower()
        if (
            "cuda out of memory" in lowered
            or ("out of memory" in lowered and "cuda" in lowered)
            or ("tried to allocate" in lowered and "gpu" in lowered)
            or "显存不足" in message
        ):
            return (
                "声音克隆启动失败：显卡显存不足。\n\n"
                "软件会先清理显存并用最低显存 CUDA 模式重试；如果仍然装不下模型，才会自动改用 CPU 兼容模式兜底。\n"
                "如果想继续用显卡，请先关闭占用显存的软件后重试。"
            )
        if any(
            token in lowered
            for token in (
                "no nvidia driver",
                "torch not compiled with cuda",
                "cuda driver version is insufficient",
                "cuda is not available",
                "cuda unavailable",
                "not compiled with rocm",
                "hip error",
                "invalid device ordinal",
            )
        ):
            return (
                "声音克隆启动失败：当前显卡或驱动不支持声音克隆硬件加速。\n\n"
                "NVIDIA 大显存显卡会自动使用 CUDA；AMD/Intel 显卡、无独立显卡或驱动不匹配的电脑会使用 CPU 兼容模式。"
            )
        if "1455" in message or "页面文件太小" in message or "page file" in lowered:
            return (
                "声音克隆启动失败：Windows 虚拟内存不足。\n\n"
                "请先关闭占内存的软件，或把系统虚拟内存改成“系统管理的大小”，再重新启动声音克隆。"
            )
        return message or "声音克隆启动失败，请检查声音克隆运行环境。"

    def ensure_voice_clone_tts_ready_for_generation(self):
        if self.voice_clone_tts_backend_is_ready():
            return True
        if getattr(self, "voice_clone_tts_starting", False):
            messagebox.showinfo("声音克隆正在启动", "声音克隆模型还在加载，请等启动成功提示后再生成。")
        else:
            messagebox.showinfo("请先启动声音克隆", "请先点击底部“启动声音克隆”，模型加载成功后才能试音和生成。")
        self.set_voice_clone_buttons_state(False)
        return False

    def voice_clone_check_reference(self):
        voice_ready = bool(getattr(self, "voice_clone_voice_file_path", ""))
        if not voice_ready:
            messagebox.showinfo("缺少声音", "请先在声音库里上传或选择一个声音。")
            return
        current = self.current_voice_clone_library_item()
        detail = f"当前声音已就绪：{current['name']}" if current else "当前声音已就绪"
        try:
            status = voice_clone_backend.indextts1_status()
            probe = voice_clone_backend.probe_audio(self.voice_clone_voice_file_path)
            detail += "，声音克隆已就绪" if status.get("ready") else "，声音克隆尚未完全就绪"
            if probe.get("duration"):
                detail += f"，音频约 {probe['duration']:.1f} 秒"
        except Exception as error:
            detail += f"，检测提示：{error}"
        self.voice_clone_status_var.set(detail)
        messagebox.showinfo("检测完成", f"{detail}。")

    def preview_voice_clone(self):
        if not self.ensure_voice_clone_tts_ready_for_generation():
            return
        if not self._validate_voice_clone_inputs(require_text=True):
            return
        self.start_voice_clone_backend_job("preview")

    def generate_voice_clone_audio(self):
        if not self.ensure_voice_clone_tts_ready_for_generation():
            return
        if not self._validate_voice_clone_inputs(require_text=True):
            return
        self.start_voice_clone_backend_job("generate")

    def _validate_voice_clone_inputs(self, require_text=False):
        if not getattr(self, "voice_clone_voice_file_path", ""):
            messagebox.showinfo("缺少声音", "请先在声音库里上传或选择一个声音。")
            return False
        if require_text:
            text = self.get_voice_clone_script_text()
            if not text or text == VOICE_CLONE_SCRIPT_PLACEHOLDER:
                messagebox.showinfo("缺少文案", "请先粘贴电影解说文案。")
                return False
        return True

    def get_voice_clone_script_text(self):
        text = self.voice_clone_script_text.get("1.0", tk.END).strip()
        return "" if text == VOICE_CLONE_SCRIPT_PLACEHOLDER else text

    def build_voice_clone_output_path(self, mode):
        output_dir = voice_clone_backend.voice_clone_work_root() / "outputs"
        output_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        prefix = "preview" if mode == "preview" else "voice_clone"
        return output_dir / f"{prefix}_{stamp}_{uuid.uuid4().hex[:8]}.wav"

    def trim_voice_clone_preview_text(self, text):
        compact = " ".join(part.strip() for part in text.splitlines() if part.strip())
        if len(compact) <= 80:
            return compact
        for mark in ("。", "！", "？", ".", "!", "?"):
            index = compact.find(mark, 36)
            if 36 <= index <= 100:
                return compact[: index + 1]
        return compact[:80]

    def set_voice_clone_buttons_state(self, disabled):
        busy = bool(disabled)
        starting = bool(getattr(self, "voice_clone_tts_starting", False))
        ready = self.voice_clone_tts_backend_is_ready()
        start_state = tk.DISABLED if busy or starting else tk.NORMAL
        preview_state = tk.DISABLED if busy or starting or not ready else tk.NORMAL
        generate_state = tk.DISABLED if starting or not ready else tk.NORMAL
        export_state = tk.DISABLED if busy else tk.NORMAL
        check_state = tk.DISABLED if busy else tk.NORMAL

        start_button = getattr(self, "voice_clone_start_tts_btn", None)
        if start_button:
            try:
                if starting:
                    start_button.configure(
                        title="启动中...",
                        subtitle="正在加载声音克隆模型",
                        command=self.start_voice_clone_tts_backend,
                        state=start_state,
                    )
                elif ready:
                    start_button.configure(
                        title="释放声音克隆",
                        subtitle="退出本页前释放内存 / 显存",
                        command=self.release_voice_clone_tts_resources,
                        state=start_state,
                    )
                else:
                    start_button.configure(
                        title="启动声音克隆",
                        subtitle="先加载声音克隆，成功后使用",
                        command=self.start_voice_clone_tts_backend,
                        state=start_state,
                    )
            except tk.TclError:
                pass

        for button_name, state in (
            ("voice_clone_preview_btn", preview_state),
            ("voice_clone_export_btn", export_state),
            ("voice_clone_check_btn", check_state),
        ):
            button = getattr(self, button_name, None)
            if button:
                try:
                    button.configure(state=state)
                except tk.TclError:
                    pass

        generate_button = getattr(self, "voice_clone_generate_btn", None)
        if generate_button:
            try:
                if busy:
                    generate_button.configure(
                        title="停止声音克隆生成",
                        subtitle="只停止配音，不影响电影工程",
                        command=self.cancel_voice_clone_job,
                        state=tk.NORMAL,
                    )
                else:
                    generate_button.configure(
                        title="生成克隆配音",
                        subtitle="开始生成完整配音",
                        command=self.generate_voice_clone_audio,
                        state=generate_state,
                    )
            except tk.TclError:
                pass

    def cancel_voice_clone_job(self):
        if not getattr(self, "voice_clone_running", False):
            return
        self.voice_clone_cancel_requested = True
        self.voice_clone_status_var.set("正在安全停止声音克隆；电影工程和已有素材不会被修改。")
        button = getattr(self, "voice_clone_generate_btn", None)
        if button:
            try:
                button.configure(title="正在停止...", subtitle="请稍等", state=tk.DISABLED)
            except tk.TclError:
                pass

    def voice_clone_page_is_visible(self):
        button = getattr(self, "voice_clone_start_tts_btn", None)
        try:
            return bool(button is not None and button.winfo_exists())
        except Exception:
            return False

    def release_voice_clone_tts_if_requested(self):
        if not getattr(self, "voice_clone_release_when_idle", False):
            return False
        return self.release_voice_clone_tts_resources(quiet=True)

    def release_voice_clone_tts_resources(self, quiet=False):
        if getattr(self, "voice_clone_running", False):
            if quiet:
                self.voice_clone_release_when_idle = True
            else:
                messagebox.showinfo("声音克隆正在工作", "请先停止或等待当前声音克隆任务结束。")
            return False
        if getattr(self, "voice_clone_tts_starting", False):
            if not quiet:
                messagebox.showinfo("声音克隆正在启动", "请等待启动完成，或切换页面自动取消预热。")
                return False
            self.voice_clone_tts_start_token += 1
            self.voice_clone_tts_starting = False
            self.voice_clone_tts_ready = False
            self.voice_clone_preload_started = False
        processes = []
        for process in (
            getattr(self, "voice_clone_daemon_process", None),
            getattr(self, "voice_clone_active_process", None),
        ):
            if process is not None and not any(existing is process for existing in processes):
                processes.append(process)
        try:
            stopped = voice_clone_backend.stop_indextts1_daemon()
        except Exception as error:
            stopped = False
            if not quiet:
                messagebox.showerror("释放声音克隆失败", voice_clone_backend.public_voice_clone_text(str(error)))
        if not stopped:
            self.voice_clone_tts_stop_failed = True
            self.voice_clone_status_var.set("声音克隆后台未能安全退出，请关闭述影后再进行电影任务。")
            return False
        for process in processes:
            self.clear_voice_clone_daemon_process(process)
            self.clear_voice_clone_active_process(process)
        self.voice_clone_tts_ready = False
        self.voice_clone_preload_started = False
        self.voice_clone_release_when_idle = False
        self.voice_clone_tts_stop_failed = False
        self.voice_clone_status_var.set("声音克隆已释放，模型内存和显存已归还。")
        self.set_voice_clone_buttons_state(False)
        if not quiet:
            messagebox.showinfo("声音克隆已释放", "模型内存和显存已释放，不会占用后续电影识别任务。")
        return True

    def start_voice_clone_tts_backend(self):
        if getattr(self, "voice_clone_running", False):
            self.voice_clone_status_var.set("声音正在生成中，生成结束后再启动声音克隆。")
            return
        if self.voice_clone_tts_backend_is_ready():
            self.voice_clone_status_var.set("声音克隆已启动，可以直接试音或生成。")
            messagebox.showinfo("声音克隆已启动", "声音克隆模型已经加载成功，可以开始试音或生成配音。")
            self.set_voice_clone_buttons_state(False)
            return
        if getattr(self, "voice_clone_tts_starting", False):
            self.voice_clone_status_var.set("声音克隆正在启动，请稍等。")
            return
        self.voice_clone_preload_started = True
        self.voice_clone_tts_ready = False
        self.voice_clone_tts_starting = True
        self.voice_clone_release_when_idle = False
        self.voice_clone_tts_start_token += 1
        start_token = self.voice_clone_tts_start_token
        warmup_request = {
            "voice_path": getattr(self, "voice_clone_voice_file_path", ""),
            "speed": self.voice_clone_speed_var.get(),
            "use_fp16": True,
        }
        self.voice_clone_status_var.set("正在启动声音克隆，请稍等，首次加载可能需要一会儿。")
        self.set_voice_clone_buttons_state(False)
        threading.Thread(
            target=self.voice_clone_tts_start_worker,
            args=(start_token, warmup_request),
            daemon=True,
        ).start()

    def voice_clone_tts_start_worker(self, start_token, warmup_request=None):
        daemon = None
        started_process = None

        def mark_stale_stop_failure(process):
            self.voice_clone_tts_stop_failed = True

            def show_stop_failure_status():
                self.voice_clone_status_var.set("声音克隆后台未能安全退出，请关闭述影后再进行电影任务。")
                append_log = getattr(self, "append_backend_status_log", None)
                if callable(append_log):
                    try:
                        append_log("tts", "声音克隆后台未能安全退出；已保留进程登记，请关闭述影后再进行电影任务。")
                    except Exception:
                        pass

            try:
                self.after(0, show_stop_failure_status)
            except Exception:
                pass

        def stop_stale_daemon(process):
            if process is None:
                return True
            stopped = False
            try:
                stopped = bool(daemon.stop(force=True, expected_process=process))
            except Exception:
                stopped = False
            try:
                process_exited = process is None or process.poll() is not None
            except Exception:
                process_exited = False
            if stopped or process_exited:
                if process is not None:
                    try:
                        self.unregister_child_process(process)
                    except Exception:
                        pass
                return True
            mark_stale_stop_failure(process)
            return False

        def process_started(process):
            nonlocal started_process
            started_process = process
            if start_token == getattr(self, "voice_clone_tts_start_token", 0):
                self.set_voice_clone_daemon_process(process)
                return
            try:
                self.register_child_process(process, "声音克隆后台", apply_limits=False)
            except Exception:
                pass
            threading.Thread(target=stop_stale_daemon, args=(process,), daemon=True).start()

        try:
            daemon = voice_clone_backend.get_indextts1_daemon()
            if start_token != getattr(self, "voice_clone_tts_start_token", 0):
                return
            daemon.wait_ready(
                progress_callback=lambda line: (
                    self.schedule_voice_clone_preload_status_update(line)
                    if start_token == getattr(self, "voice_clone_tts_start_token", 0)
                    else None
                ),
                process_started=process_started,
            )
            if start_token != getattr(self, "voice_clone_tts_start_token", 0):
                stop_stale_daemon(started_process)
                return
            self.set_voice_clone_daemon_process(daemon.process)
            if warmup_request and warmup_request.get("voice_path"):
                self.schedule_voice_clone_preload_status_update("正在准备参考音色与生成引擎")
                try:
                    voice_clone_backend.warmup_daemon_reference(
                        warmup_request,
                        progress_callback=lambda line: (
                            self.schedule_voice_clone_preload_status_update(line)
                            if start_token == getattr(self, "voice_clone_tts_start_token", 0)
                            else None
                        ),
                        should_cancel=lambda: start_token != getattr(self, "voice_clone_tts_start_token", 0),
                    )
                except Exception as warmup_error:
                    if start_token != getattr(self, "voice_clone_tts_start_token", 0):
                        stop_stale_daemon(started_process)
                        return
                    append_log = getattr(self, "append_backend_status_log", None)
                    if callable(append_log):
                        try:
                            append_log("tts", f"参考音色预热未完成：{voice_clone_backend.public_voice_clone_text(str(warmup_error))[:240]}")
                        except Exception:
                            pass
        except Exception as error:
            if start_token != getattr(self, "voice_clone_tts_start_token", 0):
                return
            self.after(0, lambda error=error, token=start_token: self.finish_voice_clone_tts_start_error(error, token))
            return
        self.after(0, lambda token=start_token: self.finish_voice_clone_tts_start_success(token))

    def finish_voice_clone_tts_start_success(self, start_token=None):
        if start_token is not None and start_token != getattr(self, "voice_clone_tts_start_token", 0):
            return
        self.voice_clone_tts_starting = False
        self.voice_clone_tts_ready = True
        self.voice_clone_status_var.set("声音克隆启动成功，可以开始试音或生成配音。")
        self.set_voice_clone_buttons_state(False)
        messagebox.showinfo("声音克隆启动成功", "声音克隆模型已经加载成功，可以开始试音或生成配音。")

    def finish_voice_clone_tts_start_error(self, error, start_token=None):
        if start_token is not None and start_token != getattr(self, "voice_clone_tts_start_token", 0):
            return
        self.voice_clone_tts_starting = False
        self.voice_clone_tts_ready = False
        self.voice_clone_preload_started = False
        daemon_process = getattr(self, "voice_clone_daemon_process", None)
        if daemon_process is not None and daemon_process.poll() is not None:
            self.clear_voice_clone_daemon_process(daemon_process)
        message = self.format_voice_clone_tts_error(error)
        self.voice_clone_status_var.set(f"声音克隆启动失败：{message[:100]}")
        self.set_voice_clone_buttons_state(False)
        messagebox.showerror("声音克隆启动失败", message)

    def update_voice_clone_preload_status(self, line):
        if getattr(self, "voice_clone_running", False):
            return
        if not line:
            return
        if "已预热" in line:
            self.voice_clone_status_var.set("声音克隆已预热，可直接生成")
        elif "正在" in line or "IndexTTS" in line or "TTS" in line:
            self.voice_clone_status_var.set(voice_clone_backend.public_voice_clone_text(line)[:80])

    def start_voice_clone_backend_job(self, mode):
        if getattr(self, "voice_clone_running", False):
            self.voice_clone_status_var.set("声音克隆正在生成中")
            return
        text = self.get_voice_clone_script_text()
        if mode == "preview":
            text = self.trim_voice_clone_preview_text(text)
        output_path = self.build_voice_clone_output_path(mode)
        request = {
            "mode": mode,
            "voice_path": getattr(self, "voice_clone_voice_file_path", ""),
            "text": text,
            "output_path": str(output_path),
            "speed": self.voice_clone_speed_var.get(),
            "use_fp16": True,
        }
        self.voice_clone_running = True
        self.voice_clone_cancel_requested = False
        self.set_voice_clone_buttons_state(True)
        self.start_voice_clone_generation_progress(mode, text)
        self.voice_clone_status_var.set("正在提交生成任务；如模型仍在预热，会自动排队生成")
        threading.Thread(target=self.voice_clone_backend_worker, args=(request, mode), daemon=True).start()

    def voice_clone_backend_worker(self, request, mode):
        try:
            result = voice_clone_backend.run_voice_clone(
                request,
                progress_callback=self.schedule_voice_clone_backend_status_update,
                process_started=lambda process: self.after(0, lambda process=process: self.set_voice_clone_active_process(process)),
                process_finished=lambda process: self.after(0, lambda process=process: self.clear_voice_clone_active_process(process)),
                should_cancel=lambda: bool(getattr(self, "voice_clone_cancel_requested", False)),
            )
            self.after(0, lambda result=result, mode=mode: self.finish_voice_clone_backend_job(result, mode))
        except Exception as error:
            self.after(0, lambda error=error: self.fail_voice_clone_backend_job(error))

    def update_voice_clone_backend_status(self, line):
        if not line:
            return
        public_line = voice_clone_backend.public_voice_clone_text(line)
        if "正在" in public_line or "声音克隆" in public_line or "生成" in public_line:
            self.voice_clone_status_var.set(public_line[:80])

    def schedule_voice_clone_preload_status_update(self, line):
        self.voice_clone_pending_preload_status = str(line or "")
        if getattr(self, "voice_clone_preload_status_job", None):
            return
        self.voice_clone_preload_status_job = self.after(180, self.flush_voice_clone_preload_status_update)

    def flush_voice_clone_preload_status_update(self):
        self.voice_clone_preload_status_job = None
        line = getattr(self, "voice_clone_pending_preload_status", "")
        self.voice_clone_pending_preload_status = ""
        self.update_voice_clone_preload_status(line)

    def schedule_voice_clone_backend_status_update(self, line):
        self.voice_clone_pending_backend_status = str(line or "")
        if getattr(self, "voice_clone_backend_status_job", None):
            return
        self.voice_clone_backend_status_job = self.after(180, self.flush_voice_clone_backend_status_update)

    def flush_voice_clone_backend_status_update(self):
        self.voice_clone_backend_status_job = None
        line = getattr(self, "voice_clone_pending_backend_status", "")
        self.voice_clone_pending_backend_status = ""
        self.update_voice_clone_backend_status(line)

    def set_voice_clone_active_process(self, process):
        self.voice_clone_active_process = process
        if getattr(self, "voice_clone_daemon_process", None) is process:
            return
        try:
            self.register_child_process(process, "声音克隆后台", apply_limits=False)
        except Exception:
            pass

    def clear_voice_clone_active_process(self, process):
        persistent_daemon = getattr(self, "voice_clone_daemon_process", None) is process
        if not persistent_daemon or process.poll() is not None:
            try:
                self.unregister_child_process(process)
            except Exception:
                pass
        if persistent_daemon and process.poll() is not None:
            self.voice_clone_daemon_process = None
        if getattr(self, "voice_clone_active_process", None) is process:
            self.voice_clone_active_process = None

    def set_voice_clone_daemon_process(self, process):
        if process is None:
            return
        current = getattr(self, "voice_clone_daemon_process", None)
        if current is process:
            return
        if current is not None:
            try:
                self.unregister_child_process(current)
            except Exception:
                pass
        self.voice_clone_daemon_process = process
        try:
            # Voice clone is foreground compute. Keep it registered for guaranteed app
            # shutdown, but never apply the generic two-core background limit.
            self.register_child_process(process, "声音克隆后台", apply_limits=False)
        except Exception:
            pass

    def clear_voice_clone_daemon_process(self, process):
        try:
            self.unregister_child_process(process)
        except Exception:
            pass
        if getattr(self, "voice_clone_daemon_process", None) is process:
            self.voice_clone_daemon_process = None

    def finish_voice_clone_backend_job(self, result, mode):
        release_when_idle = bool(getattr(self, "voice_clone_release_when_idle", False))
        page_visible = self.voice_clone_page_is_visible() and not release_when_idle
        self.voice_clone_running = False
        if page_visible:
            self.set_voice_clone_buttons_state(False)
        output_path = result.get("output_path", "")
        if mode == "preview":
            self.voice_clone_last_preview_path = output_path
        else:
            self.voice_clone_last_output_path = output_path
        elapsed = result.get("elapsed_seconds")
        suffix = f"，用时 {elapsed} 秒" if elapsed else ""
        self.voice_clone_status_var.set(f"声音克隆生成完成{suffix}")
        if page_visible:
            self.finish_voice_clone_generation_progress(output_path, mode)
            if mode == "preview":
                self.voice_clone_status_var.set("试听音频已生成，可在下方播放器直接试听")
            else:
                messagebox.showinfo("生成完成", f"克隆配音已生成：\n{output_path}")
        else:
            self.cancel_voice_clone_generation_progress()
        if release_when_idle:
            self.release_voice_clone_tts_if_requested()

    def fail_voice_clone_backend_job(self, error):
        release_when_idle = bool(getattr(self, "voice_clone_release_when_idle", False))
        page_visible = self.voice_clone_page_is_visible() and not release_when_idle
        self.voice_clone_running = False
        if page_visible:
            self.set_voice_clone_buttons_state(False)
        message = self.format_voice_clone_tts_error(error)
        if "用户已停止声音克隆" in message:
            self.voice_clone_status_var.set("声音克隆已停止；电影工程和已有素材未受影响。")
            if page_visible:
                self.fail_voice_clone_generation_progress("已停止")
            else:
                self.cancel_voice_clone_generation_progress()
        else:
            self.voice_clone_status_var.set(f"生成失败：{message[:120]}")
            if page_visible:
                self.fail_voice_clone_generation_progress(message)
                messagebox.showerror("声音克隆失败", message)
            else:
                self.cancel_voice_clone_generation_progress()
        if release_when_idle:
            self.release_voice_clone_tts_if_requested()

    def open_voice_clone_output(self, output_path):
        if not output_path:
            return
        path = Path(output_path)
        if not path.exists():
            return
        try:
            if os.name == "nt":
                os.startfile(str(path))
        except OSError:
            pass

    def export_voice_clone_audio(self):
        source = getattr(self, "voice_clone_last_output_path", "") or getattr(self, "voice_clone_last_preview_path", "")
        if not source or not Path(source).exists():
            messagebox.showinfo("没有可导出音频", "请先生成克隆配音。")
            return
        target = filedialog.asksaveasfilename(
            title="导出声音克隆音频",
            defaultextension=".wav",
            initialdir=str(default_export_directory()),
            filetypes=(("WAV 音频", "*.wav"), ("MP3 音频", "*.mp3"), ("所有文件", "*.*")),
            initialfile=Path(source).name,
        )
        if not target:
            return
        try:
            exported = voice_clone_backend.export_audio(source, target)
            try_remember_export_path(exported)
            self.voice_clone_status_var.set(f"已导出：{Path(exported).name}")
            messagebox.showinfo("导出完成", f"音频已导出：\n{exported}")
        except Exception as error:
            messagebox.showerror("导出失败", str(error))


__all__ = ["VoiceCloneMixin"]
