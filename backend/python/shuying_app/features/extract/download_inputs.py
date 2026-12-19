# -*- coding: utf-8 -*-
"""Video extract input, quality, status, and navigation helpers."""

from __future__ import annotations

import os
import re
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox

from shuying_app.config.export_locations import default_export_directory, try_remember_export_path
from shuying_app.config.paths import user_desktop_dir
from shuying_app.ui.components.widgets import (
    IconActionButton,
    InstallButton,
    MiniCopyButton,
    OcrPillButton,
    PillNextButton,
    RoundedPanel,
    Stamp,
    StatusPill,
    StepLineBadge,
    WideCopyButton,
    get_icon,
    rounded_rect,
)

_deps = {}
EXTENSION_STORE_URL = ""
VIDEO_EXTRACT_DOWNLOAD_DIR = user_desktop_dir()



def configure_extract_download_inputs_dependencies(**deps):
    global EXTENSION_STORE_URL, VIDEO_EXTRACT_DOWNLOAD_DIR
    _deps.update(deps)
    EXTENSION_STORE_URL = deps.get("EXTENSION_STORE_URL", EXTENSION_STORE_URL)
    VIDEO_EXTRACT_DOWNLOAD_DIR = deps.get("VIDEO_EXTRACT_DOWNLOAD_DIR", VIDEO_EXTRACT_DOWNLOAD_DIR)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"extract workflow dependency not configured: {name}")
    return value


def get_extension_dir(*args, **kwargs):
    return _dep("get_extension_dir")(*args, **kwargs)


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


class ExtractDownloadInputsMixin:
    def prepare_extract_url_placeholder(self):
        if not hasattr(self, "extract_url_entry"):
            return
        value = self.extract_url_var.get().strip()
        if value:
            self.extract_url_entry.configure(fg="#d9e8f5")
            return
        self.extract_url_var.set(self.extract_url_placeholder)
        self.extract_url_entry.configure(fg="#7f94aa")

    def clear_extract_url_placeholder(self, _event=None):
        if self.extract_url_var.get() == getattr(self, "extract_url_placeholder", ""):
            self.extract_url_var.set("")
            self.extract_url_entry.configure(fg="#d9e8f5")

    def restore_extract_url_placeholder(self, _event=None):
        if not self.extract_url_var.get().strip():
            self.prepare_extract_url_placeholder()

    def handle_extract_url_focus_out(self, _event=None):
        self.normalize_extract_url_input(silent=True)
        self.restore_extract_url_placeholder()

    def get_extract_url_input(self):
        value = self.extract_url_var.get().strip()
        if value == getattr(self, "extract_url_placeholder", ""):
            return ""
        return value

    def schedule_extract_url_normalize(self, _event=None):
        try:
            self.after(60, lambda: self.normalize_extract_url_input(silent=False))
        except tk.TclError:
            pass

    def normalize_extract_url_input(self, silent=False):
        input_text = self.get_extract_url_input()
        if not input_text:
            return False
        urls = self.extract_urls_from_text(input_text)
        if len(urls) != 1:
            return False
        cleaned_url = urls[0]
        if input_text.strip() == cleaned_url:
            return False
        self.extract_batch_urls = []
        self.extract_batch_file_path = ""
        self.extract_url_var.set(cleaned_url)
        if hasattr(self, "extract_url_entry") and self.extract_url_entry.winfo_exists():
            self.extract_url_entry.configure(fg="#d9e8f5")
        if not silent:
            self.set_extract_status("已自动清理分享口令，只保留视频链接", color="#66f2a6")
        return True

    def set_extract_quality(self, value):
        self.extract_quality_var.set(value)
        self.refresh_extract_quality_buttons()

    def refresh_extract_quality_buttons(self):
        selected = self.extract_quality_var.get()
        state = tk.DISABLED if getattr(self, "extract_download_running", False) else tk.NORMAL
        for value, button in getattr(self, "extract_quality_buttons", {}).items():
            if value == selected:
                button.fill = "#0d3c36"
                button.active_fill = "#105246"
            else:
                button.fill = "#102238"
                button.active_fill = "#17314e"
            button.configure(state=state)

    def set_extract_status(self, text, color="#9fb3c9", progress=None):
        self.extract_status_var.set(text)
        if hasattr(self, "extract_status_label") and self.extract_status_label.winfo_exists():
            self.extract_status_label.configure(fg=color)
        if progress is not None:
            self.set_extract_progress(progress)

    def schedule_extract_status(self, text, color="#9fb3c9", progress=None):
        try:
            self.after(0, lambda: self.set_extract_status(text, color=color, progress=progress))
        except tk.TclError:
            pass

    def set_extract_progress(self, ratio):
        ratio = max(0.0, min(float(ratio or 0), 1.0))
        if not hasattr(self, "extract_progress_canvas") or not self.extract_progress_canvas.winfo_exists():
            return
        canvas = self.extract_progress_canvas
        canvas.delete("all")
        width = max(int(canvas.winfo_width() or 180), 120)
        height = max(int(canvas.winfo_height() or 12), 10)
        rounded_rect(canvas, 0, 1, width - 1, height - 1, height // 2, "#14263a", None)
        if ratio > 0:
            rounded_rect(canvas, 0, 1, max(8, int((width - 1) * ratio)), height - 1, height // 2, "#20d6a0", None)

    def refresh_extract_output_label(self):
        if hasattr(self, "extract_output_label") and self.extract_output_label.winfo_exists():
            self.extract_output_label.configure(
                text=f"下载目录：{self.get_extract_output_display_name(self.extract_output_dir_var.get())}"
            )

    def get_extract_output_display_name(self, path_text):
        path = Path(path_text or default_export_directory(VIDEO_EXTRACT_DOWNLOAD_DIR))
        try:
            if path.resolve() == Path(VIDEO_EXTRACT_DOWNLOAD_DIR).resolve():
                return "桌面"
        except OSError:
            pass
        return path.name or "默认"

    def choose_extract_output_dir(self):
        initialdir = str(default_export_directory())
        path = filedialog.askdirectory(title="选择视频保存位置", initialdir=initialdir)
        if not path:
            return
        try_remember_export_path(path, is_directory=True)
        self.extract_output_dir_var.set(path)
        self.refresh_extract_output_label()
        self.set_extract_status("保存位置已更新", color="#66f2a6")

    def extract_urls_from_text(self, text):
        text = str(text or "")
        candidates = []
        candidates.extend(re.findall(r"https?://v\.douyin\.com/[A-Za-z0-9_-]+/?", text, flags=re.IGNORECASE))
        candidates.extend(re.findall(r"https?://[A-Za-z0-9._~:/?#\[\]@!$&()*+,;=%-]+", text))
        cleaned = []
        seen = set()
        for item in candidates:
            url = item.strip().rstrip(".,;:!?，。；：！？)")
            short_match = re.match(r"(https?://v\.douyin\.com/[A-Za-z0-9_-]+/?)", url, re.IGNORECASE)
            if short_match:
                url = short_match.group(1)
            if re.match(r"https?://v\.douyin\.com/", url, re.IGNORECASE) and not url.endswith("/"):
                url += "/"
            if url and url not in seen:
                cleaned.append(url)
                seen.add(url)
        return cleaned

    def read_clipboard_to_extract_url(self):
        try:
            text = self.clipboard_get()
        except tk.TclError:
            text = ""
        urls = self.extract_urls_from_text(text)
        if not urls:
            messagebox.showinfo("视频提取", "剪贴板里没有识别到视频链接。")
            return
        if len(urls) > 1:
            messagebox.showinfo("视频提取", "输入框只支持一个链接；批量下载请上传 TXT 文件。")
            return
        self.extract_batch_urls = []
        self.extract_batch_file_path = ""
        self.extract_url_var.set(urls[0])
        if hasattr(self, "extract_url_entry"):
            self.extract_url_entry.configure(fg="#d9e8f5")
        self.set_extract_status("已读取剪贴板链接，选择清晰度后点击开始下载", color="#66f2a6")

    def choose_extract_batch_txt(self):
        path = filedialog.askopenfilename(
            title="选择批量链接 TXT",
            filetypes=[("文本文件", "*.txt"), ("所有文件", "*.*")],
        )
        if not path:
            return
        if Path(path).suffix.lower() != ".txt":
            messagebox.showinfo("视频提取", "批量下载只支持上传 TXT 文件。")
            return
        try:
            text = Path(path).read_text(encoding="utf-8-sig", errors="ignore")
        except OSError as error:
            messagebox.showerror("视频提取", f"读取 TXT 失败：{error}")
            return
        urls = self.extract_urls_from_text(text)
        if not urls:
            messagebox.showinfo("视频提取", "这个 TXT 里没有识别到视频链接。")
            return
        self.extract_batch_urls = urls
        self.extract_batch_file_path = path
        self.extract_url_var.set("")
        self.prepare_extract_url_placeholder()
        self.set_extract_status(f"已加载 TXT：{len(urls)} 条链接，选择清晰度后点击开始下载", color="#66f2a6")

    def get_extract_download_targets(self):
        self.extract_forced_referer_url = ""
        input_text = self.get_extract_url_input()
        if input_text:
            urls = self.extract_urls_from_text(input_text)
            if len(urls) != 1 or urls[0] != input_text.strip():
                package_url = self.pick_extract_media_url_from_text(input_text, urls)
                if package_url:
                    self.extract_forced_referer_url = self.pick_extract_referer_url(urls, package_url)
                    self.extract_url_var.set(package_url)
                    return [package_url], ""
                if len(urls) == 1:
                    self.extract_batch_urls = []
                    self.extract_batch_file_path = ""
                    self.extract_url_var.set(urls[0])
                    if hasattr(self, "extract_url_entry") and self.extract_url_entry.winfo_exists():
                        self.extract_url_entry.configure(fg="#d9e8f5")
                    return [urls[0]], ""
                return [], "输入框只支持一个链接；批量下载请上传 TXT 文件。"
            return urls, ""
        if self.extract_batch_urls:
            return list(self.extract_batch_urls), ""
        return [], "请先粘贴一个视频链接，或上传批量 TXT。"

    def pick_extract_media_url_from_text(self, text, urls):
        if not urls or len(urls) < 2:
            return ""
        media_pattern = re.compile(r"\.(mp4|m4v|mov|webm|m3u8|mpd|flv|ts)(\?|#|$)", re.IGNORECASE)
        scored = []
        for index, url in enumerate(urls):
            score = 0
            if media_pattern.search(url):
                score += 100
            lower = url.lower()
            if ".mp4" in lower or ".m4v" in lower or ".webm" in lower or ".mov" in lower:
                score += 20
            if ".m3u8" in lower or ".mpd" in lower:
                score += 15
            if "video" in lower or "play" in lower or "stream" in lower:
                score += 8
            if score:
                scored.append((score, -index, url))
        if not scored:
            return ""
        scored.sort(reverse=True)
        return scored[0][2]

    def pick_extract_referer_url(self, urls, media_url):
        media_pattern = re.compile(r"\.(mp4|m4v|mov|webm|m3u8|mpd|flv|ts|jpg|jpeg|png|webp)(\?|#|$)", re.IGNORECASE)
        for url in urls:
            if url == media_url:
                continue
            if not media_pattern.search(url):
                return url
        return ""

    def set_extract_download_running(self, running):
        self.extract_download_running = bool(running)
        for button in getattr(self, "extract_action_buttons", []):
            try:
                button.configure(state=tk.DISABLED if running else tk.NORMAL)
            except tk.TclError:
                pass
        if hasattr(self, "extract_start_button"):
            self.extract_start_button.configure(text="下载中..." if running else "开始下载")
        self.refresh_extract_quality_buttons()

    def refresh_extract_next_button(self):
        button = getattr(self, "extract_next_button", None)
        if not button:
            return
        try:
            button.configure(state=tk.NORMAL)
        except tk.TclError:
            pass

    def go_to_subtitle_after_extract(self):
        path = str(getattr(self, "extract_last_downloaded_path", "") or "").strip()
        if path and Path(path).exists():
            self.video_path.set(path)
        self.show_subtitle_placeholder()

    def extract_next_placeholder(self):
        messagebox.showinfo("功能预留", "下一步会继续接入视频文件检测和字幕提取。")
