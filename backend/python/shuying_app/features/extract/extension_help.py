# -*- coding: utf-8 -*-
"""Browser extension installation and copy helpers."""

from __future__ import annotations

import os
import re
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox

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



def configure_extract_extension_help_dependencies(**deps):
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


class ExtractExtensionHelpMixin:
    def show_extension_steps(self, browser):
        self.apply_extension_install_text(browser)
        if hasattr(self, "extract_manual_panel"):
            self.extract_manual_panel.grid()
        if hasattr(self, "extract_install_panel"):
            self.extract_install_panel.configure(height=520)
        self.schedule_responsive_layout()
        self.after(90, lambda: self._scroll_body_to_widget(self.extract_features_panel, margin=22))

    def open_extension_store(self, browser):
        self.apply_extension_install_text(browser)
        confirmed = messagebox.askokcancel(
            "打开提示",
            "打开梯子才可以进入。\n\n确认已经打开后，将跳转到插件安装页面。",
        )
        if confirmed:
            self.open_url(EXTENSION_STORE_URL)

    def apply_extension_install_text(self, browser):
        self.extract_extension_address = "edge://extensions/" if browser == "Edge" else "chrome://extensions/"
        if hasattr(self, "extract_address_hint"):
            self.extract_address_hint.configure(text=f"在 {browser} 地址栏输入：")
        if hasattr(self, "extract_address_code"):
            self.extract_address_code.configure(text=self.extract_extension_address)
        if hasattr(self, "extract_path_code"):
            self.extract_path_code.configure(text=self.get_extension_path_text())
        if hasattr(self, "extract_step_labels"):
            if browser == "Edge":
                steps = (
                    '1. 开启左下角的“开发者模式”',
                    '2. 点击“加载解压缩的扩展”按钮',
                    "3. 选择以下目录：",
                )
            else:
                steps = (
                    '1. 开启右上角的“开发者模式”',
                    '2. 点击左侧菜单“加载未打包的扩展程序”',
                    "3. 选择以下目录：",
                )
            for label, text in zip(self.extract_step_labels, steps):
                label.configure(text=text)

    def get_extension_path_text(self):
        return str(get_extension_dir())

    def flash_copy_label(self, label, original_bg="#11140f"):
        if not label.winfo_exists():
            return
        label.configure(bg="#173323", fg="#66f2a6")
        self.after(320, lambda: label.winfo_exists() and label.configure(bg=original_bg, fg="#ffd863"))

    def show_copy_status(self, text="已复制"):
        if not hasattr(self, "extract_copy_status") or not self.extract_copy_status.winfo_exists():
            return
        if hasattr(self, "_copy_status_job") and self._copy_status_job:
            self.after_cancel(self._copy_status_job)
        self.extract_copy_status.configure(text=text)
        self._copy_status_job = self.after(1300, lambda: self.extract_copy_status.winfo_exists() and self.extract_copy_status.configure(text=""))

    def copy_extension_address(self, silent=False):
        self.copy_to_clipboard(self.extract_extension_address, "扩展地址", notify=not silent)
        if silent and hasattr(self, "extract_address_code"):
            self.flash_copy_label(self.extract_address_code)
            self.show_copy_status("地址已复制")

    def copy_extension_path(self, silent=False):
        path_text = self.get_extension_path_text()
        if hasattr(self, "extract_path_code"):
            self.extract_path_code.configure(text=path_text)
        self.copy_to_clipboard(path_text, "扩展目录", notify=not silent)
        if silent and hasattr(self, "extract_path_code"):
            self.flash_copy_label(self.extract_path_code)
            self.show_copy_status("路径已复制")

    def open_extension_folder(self):
        try:
            os.startfile(self.get_extension_path_text())
        except OSError as error:
            messagebox.showerror("打开失败", f"扩展目录无法打开：\n{error}")
