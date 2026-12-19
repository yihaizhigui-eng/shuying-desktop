# -*- coding: utf-8 -*-
"""Wash clipboard and export actions."""

from __future__ import annotations

import re
from tkinter import filedialog, messagebox

from shuying_app.config.export_locations import default_export_directory, try_remember_export_path

_deps = {}
VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = ""
WASH_SIMILARITY_LIMIT = 50
WASH_SIMILARITY_REPAIR_TARGET = 40


def configure_actions_io_dependencies(**deps):
    global VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER, WASH_SIMILARITY_LIMIT, WASH_SIMILARITY_REPAIR_TARGET
    _deps.update(deps)
    VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = deps.get(
        "VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER",
        VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER,
    )
    WASH_SIMILARITY_LIMIT = deps.get("WASH_SIMILARITY_LIMIT", WASH_SIMILARITY_LIMIT)
    WASH_SIMILARITY_REPAIR_TARGET = deps.get("WASH_SIMILARITY_REPAIR_TARGET", WASH_SIMILARITY_REPAIR_TARGET)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash action dependency not configured: {name}")
    return value


def format_wash_increment_points(*args, **kwargs):
    return _dep("format_wash_increment_points")(*args, **kwargs)


def normalize_for_mode_compare(text):
    return re.sub(r"\s+", "", str(text or "")).strip()


class WashIOActionsMixin:
    def infer_style_memory_result_mode(self, text=""):
        text = str(text or "").strip()
        label_text = ""
        try:
            label = getattr(self, "subtitle_label", None)
            if label is not None and label.winfo_exists():
                label_text = str(label.cget("text") or "")
        except Exception:
            label_text = ""
        if "精选成稿" in label_text:
            return "selected"
        if "修改后" in label_text:
            return "wash"
        active = str(getattr(self, "active_module", "") or "").strip()
        if active == "selected":
            return "selected"
        selected_text = str(getattr(self, "selected_last_result", "") or "").strip()
        wash_text = str(getattr(self, "wash_last_result", "") or "").strip()
        if selected_text and normalize_for_mode_compare(text) == normalize_for_mode_compare(selected_text):
            return "selected"
        if wash_text and normalize_for_mode_compare(text) == normalize_for_mode_compare(wash_text):
            return "wash"
        return "selected" if active == "selected" else "wash"

    def get_style_memory_generated_text_for_mode(self, mode):
        if mode == "selected":
            return getattr(self, "selected_last_result", "")
        return getattr(self, "wash_last_result", "")

    def record_style_memory_adoption_from_action(self, action, text):
        if not hasattr(self, "record_style_memory_positive_adoption"):
            return
        mode = self.infer_style_memory_result_mode(text)
        label = "精选" if mode == "selected" else "爆款"
        try:
            self.record_style_memory_positive_adoption(
                f"{label}{action}采用稿",
                text,
                context={
                    "movie_name": self.get_movie_name(),
                    "presenter_name": self.get_presenter_name(),
                    "mode": mode,
                },
                generated_text=self.get_style_memory_generated_text_for_mode(mode),
            )
        except Exception as error:
            if hasattr(self, "append_backend_log"):
                self.append_backend_log(f"学习库{action}采用记录失败：{error}", level="WARN")

    def copy_to_clipboard(self, text, title, notify=True):
        if not text.strip():
            messagebox.showinfo("提示", "没有可复制的内容。")
            return
        self.clipboard_clear()
        self.clipboard_append(text)
        self.update()
        if hasattr(self, "record_style_memory_positive_adoption") and re.search(r"(AI|生成|成稿|结果)", str(title or "")):
            self.record_style_memory_adoption_from_action("复制", text)
        if notify:
            messagebox.showinfo("完成", f"{title}已复制。")

    def copy_prompt(self):
        messagebox.showinfo("提示", "底层指令已内置并隐藏，当前功能不提供复制提示词。")

    def copy_script(self):
        self.copy_to_clipboard(self.get_script(), "文案")

    def export_script(self):
        script = self.get_wash_output_text() if self.has_exportable_wash_result() else ""
        if not script:
            messagebox.showinfo("提示", "AI 生成完成后才能导出 TXT。")
            return

        safe_name = re.sub(r'[\\/:*?"<>|]', "", self.get_movie_name()).strip("[]") or "电影文案"
        path = filedialog.asksaveasfilename(
            title="导出 TXT",
            defaultextension=".txt",
            initialdir=str(default_export_directory()),
            initialfile=f"{safe_name}-文案.txt",
            filetypes=(("TXT 文档", "*.txt"), ("所有文件", "*.*")),
        )
        if not path:
            return

        try:
            with open(path, "w", encoding="utf-8") as file:
                file.write(script)
        except OSError as error:
            messagebox.showerror("导出失败", f"文件无法保存：\n{error}")
            return
        try_remember_export_path(path)
        if hasattr(self, "record_style_memory_positive_adoption"):
            self.record_style_memory_adoption_from_action("导出", script)

        messagebox.showinfo("完成", "TXT 已导出。")
