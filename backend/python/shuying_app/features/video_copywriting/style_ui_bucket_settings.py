# -*- coding: utf-8 -*-
"""Video copywriting bucket proxy settings dialog."""

from __future__ import annotations

import re
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox

from shuying_app.ui.components.drawing import rounded_rect
from shuying_app.ui.components.widgets import RoundedTextButton, StyledDropdown

_deps = {}
BUCKET_PROXY_REGION_OPTIONS = ()
JIYING_COMMENTARY_STYLES = ()
JIYING_DEFAULT_STYLE_ID = ""
JIYING_STYLE_ASSET_ROOT = Path(".")
JIYING_STYLE_IMAGE_DIR = Path(".")
VOLCENGINE_STORAGE_CONSOLE_URL = ""
BUCKET_PROXY_TUTORIAL_URL = ""


def configure_style_ui_bucket_settings_dependencies(**deps):
    global BUCKET_PROXY_REGION_OPTIONS, JIYING_COMMENTARY_STYLES, JIYING_DEFAULT_STYLE_ID, JIYING_STYLE_ASSET_ROOT, JIYING_STYLE_IMAGE_DIR, VOLCENGINE_STORAGE_CONSOLE_URL
    _deps.update(deps)
    BUCKET_PROXY_REGION_OPTIONS = deps.get("BUCKET_PROXY_REGION_OPTIONS", BUCKET_PROXY_REGION_OPTIONS)
    JIYING_COMMENTARY_STYLES = deps.get("JIYING_COMMENTARY_STYLES", JIYING_COMMENTARY_STYLES)
    JIYING_DEFAULT_STYLE_ID = deps.get("JIYING_DEFAULT_STYLE_ID", JIYING_DEFAULT_STYLE_ID)
    JIYING_STYLE_ASSET_ROOT = deps.get("JIYING_STYLE_ASSET_ROOT", JIYING_STYLE_ASSET_ROOT)
    JIYING_STYLE_IMAGE_DIR = deps.get("JIYING_STYLE_IMAGE_DIR", JIYING_STYLE_IMAGE_DIR)
    VOLCENGINE_STORAGE_CONSOLE_URL = deps.get("VOLCENGINE_STORAGE_CONSOLE_URL", VOLCENGINE_STORAGE_CONSOLE_URL)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting style UI dependency not configured: {name}")
    return value



def load_bucket_proxy_settings(*args, **kwargs):
    return _dep("load_bucket_proxy_settings")(*args, **kwargs)


def normalize_bucket_proxy_settings(*args, **kwargs):
    return _dep("normalize_bucket_proxy_settings")(*args, **kwargs)


def save_bucket_proxy_settings(*args, **kwargs):
    return _dep("save_bucket_proxy_settings")(*args, **kwargs)


class VideoCopywritingStyleUIBucketSettingsMixin:
    def open_bucket_proxy_settings(self):
        if getattr(self, "bucket_proxy_dialog", None) and self.bucket_proxy_dialog.winfo_exists():
            self.bucket_proxy_dialog.lift()
            self.bucket_proxy_dialog.focus_force()
            return

        settings = normalize_bucket_proxy_settings(getattr(self, "bucket_proxy_settings", {}) or load_bucket_proxy_settings())
        region_labels = [label for label, _region_id in BUCKET_PROXY_REGION_OPTIONS]
        dialog = tk.Toplevel(self)
        self.bucket_proxy_dialog = dialog
        dialog.title("桶代理设置")
        dialog.configure(bg="#08101d")
        dialog.transient(self)
        dialog.grab_set()
        dialog.resizable(False, False)
        self.center_dialog(dialog, 720, 430)
        self.install_window_manager_app_close(dialog, self.close_bucket_proxy_settings)
        dialog.bind("<Escape>", lambda _event: self.close_bucket_proxy_settings())

        access_key_var = tk.StringVar(value=settings.get("access_key", ""))
        secret_key_var = tk.StringVar(value=settings.get("secret_key", ""))
        bucket_name_var = tk.StringVar(value=settings.get("bucket_name", ""))
        region_var = tk.StringVar(value=settings.get("region") if settings.get("region") in region_labels else region_labels[0])

        shell = tk.Frame(dialog, bg="#08101d", highlightthickness=1, highlightbackground="#22304a")
        shell.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
        header = tk.Frame(shell, bg="#08101d")
        header.pack(fill=tk.X, padx=18, pady=(14, 8))
        tk.Label(
            header,
            text="桶代理设置",
            bg="#08101d",
            fg=self.colors["text"],
            font=("Microsoft YaHei UI", 16, "bold"),
            anchor="w",
        ).pack(side=tk.LEFT)
        tk.Label(
            header,
            text="识别太慢时建议设置桶代理，后续长视频识别可读取这组配置。",
            bg="#08101d",
            fg="#8194ad",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        ).pack(side=tk.LEFT, padx=(12, 0))

        fields = tk.Frame(shell, bg="#0d1424", highlightthickness=1, highlightbackground="#22304a")
        fields.pack(fill=tk.X, padx=18, pady=(8, 10))
        fields.columnconfigure(0, weight=1)
        fields.columnconfigure(1, weight=1)

        def make_entry_field(row, column, label, variable, show="", columnspan=1):
            field = tk.Frame(fields, bg="#0d1424")
            padx = (14, 14) if columnspan > 1 else (14 if column == 0 else 8, 14 if column == 1 else 8)
            field.grid(row=row, column=column, columnspan=columnspan, sticky="ew", padx=padx, pady=(14, 10))
            field.columnconfigure(0, weight=1)
            tk.Label(
                field,
                text=label,
                bg="#0d1424",
                fg="#c6d2e2",
                font=("Microsoft YaHei UI", 10, "bold"),
                anchor="w",
            ).grid(row=0, column=0, sticky="ew", pady=(0, 6))
            wrap = tk.Frame(field, bg="#08101d", highlightthickness=1, highlightbackground="#24364f")
            wrap.grid(row=1, column=0, sticky="ew")
            entry = tk.Entry(
                wrap,
                textvariable=variable,
                show=show,
                bg="#08101d",
                fg="#f4f7fb",
                insertbackground="#43d5ff",
                selectbackground="#1c6080",
                relief=tk.FLAT,
                bd=0,
                font=("Microsoft YaHei UI", 10),
            )
            entry.pack(fill=tk.X, padx=10, pady=8)
            return entry

        access_entry = make_entry_field(0, 0, "火山云密钥 AccessKey", access_key_var)
        make_entry_field(0, 1, "Secret", secret_key_var, show="*")
        make_entry_field(1, 0, "存储桶名称", bucket_name_var)

        region_field = tk.Frame(fields, bg="#0d1424")
        region_field.grid(row=1, column=1, sticky="ew", padx=(8, 14), pady=(14, 10))
        region_field.columnconfigure(0, weight=1)
        tk.Label(
            region_field,
            text="Region",
            bg="#0d1424",
            fg="#c6d2e2",
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", pady=(0, 6))
        region_menu = StyledDropdown(
            region_field,
            region_var,
            region_labels,
            width=292,
            fill="#08101d",
            active_fill="#182945",
            outline="#24364f",
            active_outline="#43d5ff",
            accent="#43d5ff",
        )
        region_menu.grid(row=1, column=0, sticky="w")

        status_label = tk.Label(
            shell,
            text="填写后点击“存储桶检测”，会先检查必填项并保存配置。",
            bg="#08101d",
            fg="#ffd863",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify=tk.LEFT,
            wraplength=650,
        )
        status_label.pack(fill=tk.X, padx=18, pady=(0, 12))

        def collect_settings():
            return normalize_bucket_proxy_settings(
                {
                    "access_key": access_key_var.get(),
                    "secret_key": secret_key_var.get(),
                    "bucket_name": bucket_name_var.get(),
                    "region": region_var.get(),
                }
            )

        def missing_fields(current):
            checks = [
                ("火山云密钥 AccessKey", current.get("access_key")),
                ("Secret", current.get("secret_key")),
                ("存储桶名称", current.get("bucket_name")),
                ("Region", current.get("region")),
            ]
            return [label for label, value in checks if not str(value or "").strip()]

        def save_current(show_message=True):
            current = collect_settings()
            try:
                self.bucket_proxy_settings = save_bucket_proxy_settings(current)
            except OSError as error:
                status_label.configure(text=f"保存失败：{error}", fg=self.colors["red"])
                messagebox.showerror("保存失败", f"桶代理设置无法保存：\n{error}")
                return False
            if show_message:
                if current.get("enabled"):
                    status_label.configure(text="配置已保存，后续桶代理识别会使用这组信息。", fg="#66f2a6")
                else:
                    status_label.configure(text="配置已保存，但信息未填写完整。", fg="#ffd863")
                messagebox.showinfo("桶代理设置", "配置已保存。")
            return True

        def test_current():
            current = collect_settings()
            missing = missing_fields(current)
            if missing:
                status_label.configure(text=f"请先补全：{'、'.join(missing)}", fg=self.colors["red"])
                return
            if not save_current(show_message=False):
                return
            status_label.configure(text="配置检测通过：信息完整，已保存。", fg="#66f2a6")
            messagebox.showinfo("存储桶检测", "配置完整，已保存。后续桶代理识别会读取这组配置。")

        actions = tk.Frame(shell, bg="#08101d")
        actions.pack(fill=tk.X, padx=18, pady=(0, 18))
        RoundedTextButton(actions, "进入火山云存储", lambda: webbrowser.open(VOLCENGINE_STORAGE_CONSOLE_URL), "#273149", width=142, height=34).pack(
            side=tk.LEFT, padx=(0, 10)
        )
        RoundedTextButton(actions, "桶配置教程", lambda: webbrowser.open(BUCKET_PROXY_TUTORIAL_URL), "#1f3b4d", width=112, height=34).pack(
            side=tk.LEFT, padx=(0, 10)
        )
        RoundedTextButton(actions, "存储桶检测", test_current, self.colors["blue"], width=112, height=34).pack(side=tk.LEFT, padx=(0, 10))
        RoundedTextButton(actions, "保存设置", save_current, self.colors["green"], width=104, height=34).pack(side=tk.RIGHT, padx=(10, 0))
        RoundedTextButton(actions, "关闭", self.close_bucket_proxy_settings, "#273149", width=82, height=34).pack(side=tk.RIGHT)

        access_entry.focus_set()

    def close_bucket_proxy_settings(self):
        dialog = getattr(self, "bucket_proxy_dialog", None)
        if dialog and dialog.winfo_exists():
            try:
                dialog.grab_release()
            except tk.TclError:
                pass
            dialog.destroy()
        self.bucket_proxy_dialog = None
        settings_dialog = getattr(self, "settings_dialog", None)
        if settings_dialog and settings_dialog.winfo_exists():
            try:
                settings_dialog.grab_set()
                settings_dialog.lift()
                settings_dialog.focus_force()
            except tk.TclError:
                pass
