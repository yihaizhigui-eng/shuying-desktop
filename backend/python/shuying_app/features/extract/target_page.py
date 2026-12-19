# -*- coding: utf-8 -*-
"""Target discovery page helpers."""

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
)

_deps = {}
EXTENSION_STORE_URL = ""
VIDEO_EXTRACT_DOWNLOAD_DIR = user_desktop_dir()



def configure_extract_target_page_dependencies(**deps):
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


class ExtractTargetPageMixin:
    def _build_target_page(self, parent):
        intro = tk.Frame(parent, bg=self.colors["app"], height=190)
        self.target_intro = intro
        intro.grid(row=0, column=0, sticky="ew")
        intro.grid_propagate(False)
        intro.columnconfigure(0, weight=1)

        copy = tk.Frame(intro, bg=self.colors["app"])
        self.target_intro_copy = copy
        copy.grid(row=0, column=0, sticky="nw", pady=(34, 0))
        StepLineBadge(copy, self.colors, "STEP 1 / 4").pack(anchor="w", pady=(0, 6))
        tk.Label(
            copy,
            text="寻找对标",
            bg=self.colors["app"],
            fg=self.colors["text"],
            font=("Microsoft YaHei UI", 30, "bold"),
        ).pack(anchor="w")
        tk.Label(
            copy,
            text="前往平台寻找爆款影视素材，复制链接后回到软件继续下一步。",
            bg=self.colors["app"],
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 12),
        ).pack(anchor="w", pady=(4, 0))

        hero_panel = RoundedPanel(parent, self.colors, "#0c1a2b", "#193456", radius=22, height=200)
        self.target_hero_panel = hero_panel
        hero_panel.grid(row=1, column=0, sticky="ew", pady=(0, 24))
        hero = hero_panel.content
        hero.columnconfigure(0, weight=1)
        hero_copy = tk.Frame(hero, bg="#0c1a2b")
        hero_copy.grid(row=0, column=0, sticky="ew", padx=24, pady=26)
        StatusPill(hero_copy, self.colors, "#0c1a2b").pack(anchor="w")
        row = tk.Frame(hero_copy, bg="#0c1a2b")
        row.pack(anchor="w", pady=(12, 6))
        tk.Label(row, text="你好，", bg="#0c1a2b", fg=self.colors["text"], font=("Microsoft YaHei UI", 31, "bold")).pack(side=tk.LEFT)
        self.target_hero_name_label = tk.Label(
            row,
            text=self.get_target_hero_name_text(),
            bg="#0c1a2b",
            fg=self.colors["cyan"],
            font=("Microsoft YaHei UI", 31, "bold"),
        )
        self.target_hero_name_label.pack(side=tk.LEFT, padx=(12, 0))
        tk.Label(
            hero_copy,
            text="从这里打开素材平台，找到合适的影片或爆款片段后，把链接复制回来。",
            bg="#0c1a2b",
            fg="#a6b5ca",
            font=("Microsoft YaHei UI", 12),
        ).pack(anchor="w")
        self.target_stamp = Stamp(hero, self.colors, self.get_user_stamp_text())
        self.target_stamp.grid(row=0, column=1, sticky="e", padx=(10, 28), pady=24)

        action_panel = RoundedPanel(parent, self.colors, "#0d1424", "#22304a", radius=15, height=154)
        self.target_action_panel = action_panel
        action_panel.grid(row=2, column=0, sticky="ew", padx=(96, 96))
        action_card = action_panel.content
        action_card.columnconfigure(0, weight=1)
        tk.Label(
            action_card,
            text="01. 寻找对标素材",
            bg="#0d1424",
            fg=self.colors["text"],
            font=("Microsoft YaHei UI", 14, "bold"),
        ).grid(row=0, column=0, sticky="w", padx=24, pady=(20, 14))

        actions = tk.Frame(action_card, bg="#0d1424")
        self.target_actions = actions
        actions.grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 24))
        actions.columnconfigure(0, weight=1)
        actions.columnconfigure(1, weight=1)
        actions.columnconfigure(2, weight=1)
        douyin_button = IconActionButton(actions, self.colors, "启动抖音搜索素材", "link", self.colors["blue"], lambda: self.open_url("https://www.douyin.com/"))
        douban_button = IconActionButton(actions, self.colors, "启动豆瓣电影", "film", self.colors["green"], lambda: self.open_url("https://www.douban.com/"))
        next_button = IconActionButton(actions, self.colors, "下一步", "copy", "#273149", self.copied_link_placeholder)
        douyin_button.grid(row=0, column=0, sticky="ew", padx=(0, 10))
        douban_button.grid(row=0, column=1, sticky="ew", padx=(0, 10))
        next_button.grid(row=0, column=2, sticky="ew")
        self.target_action_buttons = [douyin_button, douban_button, next_button]
        self._bind_target_action_hover(action_panel)
        self.schedule_responsive_layout()

    def open_url(self, url):
        webbrowser.open(url)

    def copied_link_placeholder(self):
        messagebox.showinfo("功能预留", "这个入口先保留，后续再接入读取剪贴板链接和进入下一步。")
