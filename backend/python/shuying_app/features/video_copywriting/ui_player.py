# -*- coding: utf-8 -*-
"""Secondary VLC player window for the video copywriting page."""

from __future__ import annotations

import os
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox


_deps = {}


def configure_video_copywriting_ui_player_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting player dependency not configured: {name}")
    return value


def load_vlc_module(*args, **kwargs):
    return _dep("load_vlc_module")(*args, **kwargs)


def get_vlc_import_error():
    getter = _deps.get("get_vlc_import_error")
    if getter is None:
        return ""
    return getter()


class VideoCopywritingUIPlayerMixin:
    def open_video_copywriting_player(self):
        source = str(self.video_copywriting_video_path.get() or "").strip()
        if not source:
            self.choose_video_copywriting_video()
            return
        if not Path(source).exists():
            messagebox.showerror("视频不存在", "当前视频文件找不到了，请重新选择。")
            return

        window = getattr(self, "video_copywriting_player_window", None)
        if window is not None and window.winfo_exists():
            window.lift()
            window.focus_force()
            if getattr(self, "video_copywriting_player_source", "") != source:
                if hasattr(self, "video_copywriting_player_title_label") and self.video_copywriting_player_title_label.winfo_exists():
                    self.video_copywriting_player_title_label.configure(text=Path(source).name)
                self.start_video_copywriting_player(source)
            return

        vlc_module = load_vlc_module()
        if vlc_module is None:
            reason = get_vlc_import_error() or "内置 VLC 运行时未就绪"
            messagebox.showerror("播放器未就绪", f"内置播放器启动失败：\n{reason}")
            return

        self.video_copywriting_player_window = tk.Toplevel(self)
        self.video_copywriting_player_window.title("视频预览")
        self.video_copywriting_player_window.configure(bg="#07101c")
        self.video_copywriting_player_window.geometry("960x620")
        self.video_copywriting_player_window.minsize(720, 460)
        self.video_copywriting_player_window.protocol("WM_DELETE_WINDOW", self.close_video_copywriting_player)

        shell = tk.Frame(self.video_copywriting_player_window, bg="#07101c")
        shell.pack(fill=tk.BOTH, expand=True)
        shell.rowconfigure(1, weight=1)
        shell.columnconfigure(0, weight=1)

        header = tk.Frame(shell, bg="#0d1424", height=52)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_propagate(False)
        header.columnconfigure(0, weight=1)
        self.video_copywriting_player_title_label = tk.Label(
            header,
            text=Path(source).name,
            bg="#0d1424",
            fg="#dbe8f7",
            font=("Microsoft YaHei UI", 11, "bold"),
            anchor="w",
        )
        self.video_copywriting_player_title_label.grid(row=0, column=0, sticky="ew", padx=(18, 12), pady=14)
        tk.Button(
            header,
            text="关闭",
            command=self.close_video_copywriting_player,
            bg="#273149",
            fg="#dbe8f7",
            activebackground="#35415d",
            activeforeground="#ffffff",
            relief=tk.FLAT,
            bd=0,
            padx=18,
            pady=6,
            cursor="hand2",
        ).grid(row=0, column=1, sticky="e", padx=(0, 16), pady=10)

        self.video_copywriting_player_surface = tk.Frame(shell, bg="#000000")
        self.video_copywriting_player_surface.grid(row=1, column=0, sticky="nsew", padx=14, pady=(14, 0))

        progress_bar = tk.Frame(shell, bg="#000000", height=40)
        progress_bar.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 8))
        progress_bar.grid_propagate(False)
        progress_bar.columnconfigure(0, weight=1)
        self.video_copywriting_player_progress_canvas = tk.Canvas(
            progress_bar,
            height=40,
            bg="#000000",
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        self.video_copywriting_player_progress_canvas.grid(row=0, column=0, sticky="ew", padx=14, pady=(0, 0))
        self.video_copywriting_player_progress_canvas.bind("<Configure>", self.on_video_copywriting_player_progress_configure)
        self.video_copywriting_player_progress_canvas.bind("<ButtonPress-1>", self.on_video_copywriting_player_seek_start)
        self.video_copywriting_player_progress_canvas.bind("<B1-Motion>", self.on_video_copywriting_player_seek_drag)
        self.video_copywriting_player_progress_canvas.bind("<ButtonRelease-1>", self.on_video_copywriting_player_seek_commit)

        controls = tk.Frame(shell, bg="#07101c")
        controls.grid(row=3, column=0, sticky="ew", padx=14, pady=(0, 14))
        controls.columnconfigure(4, weight=1)

        self.video_copywriting_player_back_button = self._build_video_copywriting_player_button(controls, "快退10秒", lambda: self.seek_video_copywriting_player_delta(-10))
        self.video_copywriting_player_back_button.grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.video_copywriting_player_play_button = self._build_video_copywriting_player_button(controls, "暂停", self.toggle_video_copywriting_player)
        self.video_copywriting_player_play_button.grid(row=0, column=1, sticky="w", padx=(0, 8))
        self.video_copywriting_player_forward_button = self._build_video_copywriting_player_button(controls, "快进10秒", lambda: self.seek_video_copywriting_player_delta(10))
        self.video_copywriting_player_forward_button.grid(row=0, column=2, sticky="w", padx=(0, 12))
        self.video_copywriting_player_time_label = tk.Label(
            controls,
            text="00:00 / 00:00",
            bg="#07101c",
            fg="#8fa4bf",
            font=("Consolas", 10),
            width=17,
            anchor="w",
        )
        self.video_copywriting_player_time_label.grid(row=0, column=3, sticky="w", padx=(0, 10))
        tk.Frame(controls, bg="#07101c").grid(row=0, column=4, sticky="ew")

        self.video_copywriting_player_window.bind("<space>", lambda _event: self.toggle_video_copywriting_player())
        self.video_copywriting_player_window.bind("<Left>", lambda _event: self.seek_video_copywriting_player_delta(-10))
        self.video_copywriting_player_window.bind("<Right>", lambda _event: self.seek_video_copywriting_player_delta(10))

        self.video_copywriting_player_window.update_idletasks()
        self.start_video_copywriting_player(source)

    def _build_video_copywriting_player_button(self, parent, text, command):
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg="#16243a",
            fg="#dbe8f7",
            activebackground="#1f3658",
            activeforeground="#ffffff",
            relief=tk.FLAT,
            bd=0,
            padx=14,
            pady=7,
            cursor="hand2",
        )

    def ensure_video_copywriting_vlc_player(self):
        vlc_module = load_vlc_module()
        if vlc_module is None:
            self.video_copywriting_player_last_error = get_vlc_import_error() or "VLC runtime not available"
            return False
        self.video_copywriting_player_vlc_module = vlc_module
        try:
            if getattr(self, "video_copywriting_player_vlc_instance", None) is None:
                self.video_copywriting_player_vlc_instance = vlc_module.Instance(
                    "--no-video-title-show",
                    "--no-sub-autodetect-file",
                    "--no-spu",
                    "--quiet",
                    "--avcodec-hw=any",
                    "--input-fast-seek",
                )
            if getattr(self, "video_copywriting_player_vlc_player", None) is None:
                self.video_copywriting_player_vlc_player = self.video_copywriting_player_vlc_instance.media_player_new()
            return self.video_copywriting_player_vlc_player is not None
        except Exception as error:
            self.video_copywriting_player_last_error = str(error)
            self.video_copywriting_player_vlc_player = None
            return False

    def bind_video_copywriting_player_window(self):
        player = getattr(self, "video_copywriting_player_vlc_player", None)
        surface = getattr(self, "video_copywriting_player_surface", None)
        if player is None or surface is None or not surface.winfo_exists():
            return False
        try:
            surface.update_idletasks()
            handle = surface.winfo_id()
            if os.name == "nt" and hasattr(player, "set_hwnd"):
                player.set_hwnd(handle)
            elif sys.platform == "darwin" and hasattr(player, "set_nsobject"):
                player.set_nsobject(handle)
            elif hasattr(player, "set_xwindow"):
                player.set_xwindow(handle)
            else:
                self.video_copywriting_player_last_error = "当前系统不支持内嵌视频窗口"
                return False
            return True
        except Exception as error:
            self.video_copywriting_player_last_error = str(error)
            return False

    def build_video_copywriting_player_media(self, instance, source):
        source = str(source or "").strip()
        if not source:
            self.video_copywriting_player_last_error = "视频路径为空"
            return None

        path = Path(source)
        candidates = [("原始路径", source)]
        try:
            resolved = str(path.resolve())
            if resolved not in {item[1] for item in candidates}:
                candidates.append(("绝对路径", resolved))
        except Exception:
            pass
        try:
            uri = path.resolve().as_uri()
            if uri not in {item[1] for item in candidates}:
                candidates.append(("文件 URI", uri))
        except Exception:
            uri = ""

        errors = []
        for label, candidate in candidates:
            try:
                if label == "文件 URI":
                    media = instance.media_new(candidate)
                else:
                    media = instance.media_new_path(candidate)
            except Exception as error:
                errors.append(f"{label}: {error}")
                media = None
            if media is not None:
                self.video_copywriting_player_last_error = ""
                return media

        if uri:
            try:
                media = instance.media_new(uri)
            except Exception as error:
                errors.append(f"URI 兜底: {error}")
                media = None
            if media is not None:
                self.video_copywriting_player_last_error = ""
                return media

        self.video_copywriting_player_last_error = "；".join(errors) or "VLC 无法创建媒体对象"
        return None

    def start_video_copywriting_player(self, source):
        if not self.ensure_video_copywriting_vlc_player() or not self.bind_video_copywriting_player_window():
            reason = getattr(self, "video_copywriting_player_last_error", "") or "播放器初始化失败"
            messagebox.showerror("播放失败", f"内置播放器无法启动：\n{reason}")
            return False
        player = self.video_copywriting_player_vlc_player
        instance = self.video_copywriting_player_vlc_instance
        try:
            player.stop()
        except Exception:
            pass
        media = self.build_video_copywriting_player_media(instance, source)
        if media is None:
            reason = getattr(self, "video_copywriting_player_last_error", "") or "未知原因"
            messagebox.showerror("播放失败", f"无法读取当前视频文件。\n\n{reason}")
            return False
        try:
            media.add_option(":no-video-title-show")
            media.add_option(":no-sub-autodetect-file")
            media.add_option(":no-spu")
            media.add_option(":input-fast-seek")
        except Exception:
            pass
        player.set_media(media)
        self.video_copywriting_player_media = media
        self.video_copywriting_player_source = source
        self.video_copywriting_player_duration_ms = 0
        self.video_copywriting_player_current_ms = 0
        self.video_copywriting_player_seek_preview_ms = 0
        self.video_copywriting_player_user_seeking = False
        self.video_copywriting_player_resume_after_seek = False
        self.video_copywriting_player_last_live_seek_at = 0.0
        self.video_copywriting_player_last_live_seek_ms = 0
        self.redraw_video_copywriting_player_progress(0, 0, show_tip=False)
        result = player.play()
        if result == -1:
            messagebox.showerror("播放失败", "VLC 返回播放失败，请检查视频文件是否损坏。")
            return False
        self.disable_video_copywriting_player_subtitles()
        self.after(220, self.disable_video_copywriting_player_subtitles)
        self.after(650, self.disable_video_copywriting_player_subtitles)
        self.video_copywriting_player_started_at = time.time()
        self.video_copywriting_player_playing = True
        self.after(250, self.refresh_video_copywriting_player_clock)
        return True

    def disable_video_copywriting_player_subtitles(self):
        player = getattr(self, "video_copywriting_player_vlc_player", None)
        if player is None:
            return
        for method_name in ("video_set_spu", "set_spu"):
            method = getattr(player, method_name, None)
            if method is None:
                continue
            try:
                method(-1)
            except Exception:
                pass

    def toggle_video_copywriting_player(self):
        player = getattr(self, "video_copywriting_player_vlc_player", None)
        if player is None:
            return
        try:
            if player.is_playing():
                player.pause()
                self.video_copywriting_player_playing = False
            else:
                player.play()
                self.video_copywriting_player_playing = True
        except Exception:
            return
        self.update_video_copywriting_player_play_button()

    def seek_video_copywriting_player_delta(self, seconds):
        player = getattr(self, "video_copywriting_player_vlc_player", None)
        if player is None:
            return
        try:
            current = max(int(player.get_time() or 0), 0)
            duration = max(int(getattr(self, "video_copywriting_player_duration_ms", 0) or player.get_length() or 0), 0)
            target = current + int(seconds * 1000)
            if duration > 0:
                target = max(0, min(target, duration))
            else:
                target = max(0, target)
            player.set_time(target)
            self.video_copywriting_player_current_ms = target
            self.redraw_video_copywriting_player_progress(target, duration, show_tip=False)
        except Exception:
            pass

    def on_video_copywriting_player_progress_configure(self, _event=None):
        current = int(getattr(self, "video_copywriting_player_current_ms", 0) or 0)
        duration = int(getattr(self, "video_copywriting_player_duration_ms", 0) or 0)
        preview = int(getattr(self, "video_copywriting_player_seek_preview_ms", current) or current)
        self.redraw_video_copywriting_player_progress(
            preview if getattr(self, "video_copywriting_player_user_seeking", False) else current,
            duration,
            show_tip=bool(getattr(self, "video_copywriting_player_user_seeking", False)),
        )

    def get_video_copywriting_player_seek_ms_from_event(self, event):
        duration = int(getattr(self, "video_copywriting_player_duration_ms", 0) or 0)
        player = getattr(self, "video_copywriting_player_vlc_player", None)
        if duration <= 0 and player is not None:
            try:
                duration = int(player.get_length() or 0)
            except Exception:
                duration = 0
        if duration > 0:
            self.video_copywriting_player_duration_ms = duration
        if duration <= 0:
            return 0
        canvas = getattr(self, "video_copywriting_player_progress_canvas", None)
        if canvas is None or not canvas.winfo_exists():
            return 0
        width = max(int(canvas.winfo_width() or 0), 1)
        left = 12
        right = max(left + 1, width - 12)
        x = max(left, min(int(getattr(event, "x", left) or left), right))
        ratio = (x - left) / max(right - left, 1)
        return int(duration * ratio)

    def preview_video_copywriting_player_seek(self, event):
        target = self.get_video_copywriting_player_seek_ms_from_event(event)
        duration = int(getattr(self, "video_copywriting_player_duration_ms", 0) or 0)
        self.video_copywriting_player_seek_preview_ms = target
        self.redraw_video_copywriting_player_progress(target, duration, show_tip=True)
        label = getattr(self, "video_copywriting_player_time_label", None)
        if label is not None and label.winfo_exists():
            label.configure(
                text=f"{self.format_video_copywriting_player_time(target)} / {self.format_video_copywriting_player_time(duration)}"
            )
        return target

    def on_video_copywriting_player_seek_start(self, event=None):
        player = getattr(self, "video_copywriting_player_vlc_player", None)
        self.video_copywriting_player_user_seeking = True
        self.video_copywriting_player_last_live_seek_at = 0.0
        self.video_copywriting_player_resume_after_seek = False
        if player is not None:
            try:
                self.video_copywriting_player_resume_after_seek = bool(player.is_playing())
                if self.video_copywriting_player_resume_after_seek:
                    player.pause()
                    self.video_copywriting_player_playing = False
            except Exception:
                self.video_copywriting_player_resume_after_seek = False
        if event is not None:
            target = self.preview_video_copywriting_player_seek(event)
            duration = int(getattr(self, "video_copywriting_player_duration_ms", 0) or 0)
            self.apply_video_copywriting_player_live_seek(target, duration, force=True)

    def on_video_copywriting_player_seek_drag(self, event=None):
        if event is not None:
            target = self.preview_video_copywriting_player_seek(event)
            duration = int(getattr(self, "video_copywriting_player_duration_ms", 0) or 0)
            self.apply_video_copywriting_player_live_seek(target, duration, force=False)

    def on_video_copywriting_player_seek_commit(self, event=None):
        player = getattr(self, "video_copywriting_player_vlc_player", None)
        if player is None:
            self.video_copywriting_player_user_seeking = False
            return
        duration = max(int(getattr(self, "video_copywriting_player_duration_ms", 0) or player.get_length() or 0), 0)
        if duration > 0:
            try:
                target = self.preview_video_copywriting_player_seek(event) if event is not None else int(
                    getattr(self, "video_copywriting_player_seek_preview_ms", 0) or 0
                )
                target = max(0, min(target, duration))
                self.apply_video_copywriting_player_live_seek(target, duration, force=True)
            except Exception:
                pass
        self.video_copywriting_player_user_seeking = False
        current = int(getattr(self, "video_copywriting_player_current_ms", 0) or 0)
        self.redraw_video_copywriting_player_progress(current, duration, show_tip=False)
        if getattr(self, "video_copywriting_player_resume_after_seek", False):
            try:
                player.play()
                self.video_copywriting_player_playing = True
            except Exception:
                pass
        self.video_copywriting_player_resume_after_seek = False
        self.update_video_copywriting_player_play_button()

    def apply_video_copywriting_player_live_seek(self, target_ms, duration_ms, force=False):
        player = getattr(self, "video_copywriting_player_vlc_player", None)
        if player is None:
            return False
        try:
            duration_ms = max(int(duration_ms or 0), 0)
            target_ms = max(int(target_ms or 0), 0)
        except (TypeError, ValueError):
            return False
        if duration_ms > 0:
            target_ms = max(0, min(target_ms, duration_ms))
        now = time.monotonic()
        last_at = float(getattr(self, "video_copywriting_player_last_live_seek_at", 0.0) or 0.0)
        last_ms = int(getattr(self, "video_copywriting_player_last_live_seek_ms", -1) or -1)
        if not force and now - last_at < 0.08 and abs(target_ms - last_ms) < 550:
            return False
        try:
            player.set_time(target_ms)
        except Exception:
            return False
        self.video_copywriting_player_current_ms = target_ms
        self.video_copywriting_player_seek_preview_ms = target_ms
        self.video_copywriting_player_last_live_seek_at = now
        self.video_copywriting_player_last_live_seek_ms = target_ms
        return True

    def refresh_video_copywriting_player_clock(self):
        window = getattr(self, "video_copywriting_player_window", None)
        if window is None or not window.winfo_exists():
            return
        player = getattr(self, "video_copywriting_player_vlc_player", None)
        if player is None:
            return
        try:
            duration = int(player.get_length() or 0)
            current = int(player.get_time() or 0)
        except Exception:
            duration = 0
            current = 0
        if duration > 0:
            self.video_copywriting_player_duration_ms = duration
        else:
            duration = int(getattr(self, "video_copywriting_player_duration_ms", 0) or 0)
        if getattr(self, "video_copywriting_player_user_seeking", False):
            self.video_copywriting_player_clock_job = self.after(400, self.refresh_video_copywriting_player_clock)
            return
        self.video_copywriting_player_current_ms = max(current, 0)
        self.update_video_copywriting_player_time(current, duration)
        self.update_video_copywriting_player_play_button()
        self.video_copywriting_player_clock_job = self.after(400, self.refresh_video_copywriting_player_clock)

    def update_video_copywriting_player_time(self, current_ms, duration_ms):
        label = getattr(self, "video_copywriting_player_time_label", None)
        if label is not None and label.winfo_exists():
            label.configure(text=f"{self.format_video_copywriting_player_time(current_ms)} / {self.format_video_copywriting_player_time(duration_ms)}")
        if not getattr(self, "video_copywriting_player_user_seeking", False):
            self.redraw_video_copywriting_player_progress(current_ms, duration_ms, show_tip=False)

    def redraw_video_copywriting_player_progress(self, current_ms, duration_ms, show_tip=False):
        canvas = getattr(self, "video_copywriting_player_progress_canvas", None)
        if canvas is None or not canvas.winfo_exists():
            return
        try:
            canvas.delete("all")
            width = max(int(canvas.winfo_width() or 0), 1)
            height = max(int(canvas.winfo_height() or 0), 40)
            left = 12
            right = max(left + 1, width - 12)
            track_y = height - 15
            duration_ms = max(int(duration_ms or 0), 0)
            current_ms = max(int(current_ms or 0), 0)
            ratio = 0.0 if duration_ms <= 0 else max(0.0, min(current_ms / float(duration_ms), 1.0))
            thumb_x = int(left + (right - left) * ratio)
            canvas.create_line(left, track_y, right, track_y, fill="#18243a", width=8)
            canvas.create_line(left, track_y, thumb_x, track_y, fill="#43d5ff", width=8)
            canvas.create_oval(thumb_x - 7, track_y - 7, thumb_x + 7, track_y + 7, fill="#ffd863", outline="#0b1220", width=2)
            if show_tip and duration_ms > 0:
                text = f"{self.format_video_copywriting_player_time(current_ms)} / {self.format_video_copywriting_player_time(duration_ms)}"
                text_id = canvas.create_text(thumb_x, 11, text=text, fill="#ffffff", font=("Consolas", 10, "bold"))
                bbox = canvas.bbox(text_id)
                if bbox:
                    pad_x = 10
                    pad_y = 5
                    bubble_left = max(2, min(bbox[0] - pad_x, width - (bbox[2] - bbox[0]) - pad_x * 2 - 2))
                    bubble_right = bubble_left + (bbox[2] - bbox[0]) + pad_x * 2
                    bubble_top = max(1, bbox[1] - pad_y)
                    bubble_bottom = min(track_y - 9, bbox[3] + pad_y)
                    center_x = (bubble_left + bubble_right) / 2
                    canvas.coords(text_id, center_x, (bubble_top + bubble_bottom) / 2)
                    rect_id = canvas.create_rectangle(
                        bubble_left,
                        bubble_top,
                        bubble_right,
                        bubble_bottom,
                        fill="#0d1424",
                        outline="#43d5ff",
                        width=1,
                    )
                    canvas.tag_lower(rect_id, text_id)
        except tk.TclError:
            pass

    def update_video_copywriting_player_play_button(self):
        button = getattr(self, "video_copywriting_player_play_button", None)
        player = getattr(self, "video_copywriting_player_vlc_player", None)
        if button is None or not button.winfo_exists() or player is None:
            return
        try:
            playing = bool(player.is_playing())
        except Exception:
            playing = bool(getattr(self, "video_copywriting_player_playing", False))
        button.configure(text="暂停" if playing else "播放")

    def format_video_copywriting_player_time(self, milliseconds):
        seconds = max(int((milliseconds or 0) / 1000), 0)
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        if hours:
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return f"{minutes:02d}:{seconds:02d}"

    def close_video_copywriting_player(self):
        job = getattr(self, "video_copywriting_player_clock_job", None)
        if job:
            try:
                self.after_cancel(job)
            except tk.TclError:
                pass
        self.video_copywriting_player_clock_job = None
        player = getattr(self, "video_copywriting_player_vlc_player", None)
        self.video_copywriting_player_vlc_player = None
        self.video_copywriting_player_media = None
        self.video_copywriting_player_source = ""
        if player is not None:
            try:
                player.stop()
            except Exception:
                pass
            try:
                player.release()
            except Exception:
                pass
        instance = getattr(self, "video_copywriting_player_vlc_instance", None)
        self.video_copywriting_player_vlc_instance = None
        if instance is not None:
            try:
                instance.release()
            except Exception:
                pass
        window = getattr(self, "video_copywriting_player_window", None)
        self.video_copywriting_player_window = None
        if window is not None and window.winfo_exists():
            try:
                window.destroy()
            except tk.TclError:
                pass
