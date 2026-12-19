# -*- coding: utf-8 -*-
"""Video copywriting style picker UI."""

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


def configure_style_ui_picker_dependencies(**deps):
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


class VideoCopywritingStyleUIPickerMixin:
    def get_video_copywriting_style(self, style_id=None):
        requested_style_id = str(
            style_id if style_id is not None else getattr(self, "video_copywriting_style_id", "")
        ).strip()
        if not requested_style_id:
            return None
        for item in JIYING_COMMENTARY_STYLES:
            if str(item.get("id") or "").strip() == requested_style_id:
                return item
        self.video_copywriting_style_id = ""
        return None

    def get_video_copywriting_style_button_text(self):
        style = self.get_video_copywriting_style()
        if not style:
            return "风格 · 可选"
        title = re.sub(r"[（(].*?[）)]", "", str(style.get("title", "") or "")).strip() or style["title"]
        if len(title) > 9:
            title = title[:8] + "…"
        return f"风格 · {title}"

    def build_video_copywriting_style_match_info(self, style):
        types = [part.strip() for part in str(style.get("type", "")).split(",") if part.strip()]
        return {
            "id": style.get("id", ""),
            "title": style.get("title", ""),
            "type": types,
            "description": style.get("description", ""),
            "image": style.get("image", ""),
        }

    def collect_video_copywriting_auto_style_source_text(self, user_text="", chat_context=None):
        context = chat_context if isinstance(chat_context, dict) else {}
        parts = [str(user_text or "")]
        for key in (
            "movie_name",
            "video_title",
            "task_title",
            "recognized_text",
            "writing_evidence_reference",
            "video_content_reference",
        ):
            value = context.get(key)
            if value:
                parts.append(str(value))
        for attr in (
            "video_copywriting_last_result_video_path",
            "video_copywriting_last_result",
        ):
            value = getattr(self, attr, "")
            if value:
                if attr.endswith("_path"):
                    try:
                        parts.append(Path(str(value)).stem)
                    except Exception:
                        parts.append(str(value))
                else:
                    parts.append(str(value))
        text = "\n".join(part.strip() for part in parts if str(part or "").strip())
        return text[:18000]

    def video_copywriting_prompt_has_explicit_style(self, user_text=""):
        text = str(user_text or "").strip()
        if not text:
            return False
        return bool(
            re.search(
                r"(风格|口吻|语气|人设|IP|口癖|口头禅|东北|接地气|真人感|去\s*AI|AI味|唯美|诗意|严肃|深度|影评|白话|口语|搞笑|幽默|高能|爆款|悬疑|治愈|温情|反思|解析|第三人称|第一人称)",
                text,
                re.I,
            )
        )

    def video_copywriting_prompt_requests_mouthfeel(self, user_text=""):
        text = str(user_text or "").strip()
        if not text:
            return False
        return bool(
            re.search(
                r"(口癖|口头禅|个人\s*IP|IP\s*特色|人设语气|我的口吻|我的语气|东北|贼拉|懵圈|好家伙|完犊子|这小子|龟龟口吻|固定词)",
                text,
                re.I,
            )
        )

    def choose_video_copywriting_auto_style(self, user_text="", chat_context=None):
        context = chat_context if isinstance(chat_context, dict) else {}
        cached = context.get("video_copywriting_auto_style")
        if isinstance(cached, dict) and (not str(user_text or "").strip() or cached.get("user_text") == str(user_text or "")):
            return cached

        user_only = str(user_text or "")
        explicit_style = self.video_copywriting_prompt_has_explicit_style(user_only)
        explicit_mouthfeel = self.video_copywriting_prompt_requests_mouthfeel(user_only)

        user_rules = (
            ("tcgxf_mod", "用户提示词明确要求白话/口语/IP口吻表达", r"(东北|口癖|口头禅|人设|IP|贼拉|懵圈|好家伙|完犊子|这小子|白话|口语|接地气|真人感|去\s*AI|AI味)"),
            ("ymgx_mod", "用户提示词明确要求幽默/吐槽表达", r"(搞笑|幽默|吐槽|好笑|轻松)"),
            ("wqgm_mod", "用户提示词明确要求温情/治愈/共鸣表达", r"(温情|治愈|共鸣|亲情|家庭|父亲|母亲|爱情|感人)"),
            ("xylz_mod", "用户提示词明确要求悬疑推理表达", r"(悬疑|推理|烧脑|反转|谜案|真凶|凶手|破案|线索)"),
            ("gfys_mod", "用户提示词指向犯罪/动作商业解说表达", r"(犯罪|警匪|缉毒|扫毒|黑帮|卧底|动作|爽片|追凶|复仇)"),
            ("srfs_mod", "用户提示词明确要求深度影评/现实反思表达", r"(深度|影评|解析|反思|人性|社会|现实|内核|主题)"),
        )
        default_style_id = JIYING_DEFAULT_STYLE_ID or "cjbkkt2_mod"
        style_id = default_style_id
        reason = "用户未指定风格，默认使用超级爆款2影视剧商业解说口播"
        for candidate_id, candidate_reason, pattern in user_rules:
            if re.search(pattern, user_only, re.I):
                style_id = candidate_id
                reason = candidate_reason
                break

        style = self.get_video_copywriting_style(style_id)
        if not style:
            style_id = default_style_id
            style = self.get_video_copywriting_style(style_id)
        info = {
            "style_id": style.get("id", style_id) if style else style_id,
            "style_title": style.get("title", "通用电影解说") if style else "通用电影解说",
            "reason": reason,
            "explicit_style": bool(explicit_style),
            "explicit_mouthfeel": bool(explicit_mouthfeel),
            "user_text": str(user_text or ""),
        }
        if isinstance(chat_context, dict):
            chat_context["video_copywriting_auto_style"] = dict(info)
        setattr(self, "video_copywriting_auto_style_info", dict(info))
        return info

    def open_video_copywriting_style_picker(self):
        if not self.is_video_copywriting_recognition_ready():
            messagebox.showinfo("提示", "请先完成视频识别，再选择解说风格。")
            self.refresh_video_copywriting_video_state()
            return
        if getattr(self, "video_copywriting_style_picker", None) and self.video_copywriting_style_picker.winfo_exists():
            self.video_copywriting_style_picker.lift()
            return
        dialog = tk.Toplevel(self)
        self.video_copywriting_style_picker = dialog
        dialog.title("解说风格")
        dialog.configure(bg="#08101d")
        dialog.transient(self)
        dialog.grab_set()
        dialog.resizable(True, True)
        screen_w = max(int(self.winfo_screenwidth() or 1500), 1024)
        screen_h = max(int(self.winfo_screenheight() or 860), 640)
        dialog_w = min(1500, max(980, int(screen_w * 0.92)))
        dialog_h = min(860, max(660, int(screen_h * 0.86)))
        self.center_dialog(dialog, dialog_w, dialog_h)
        min_w = min(dialog_w, max(900, int(screen_w * 0.78)))
        min_h = min(dialog_h, max(560, int(screen_h * 0.72)))
        dialog.minsize(min_w, min_h)
        self.install_window_manager_app_close(dialog, self.close_video_copywriting_style_picker)

        shell = tk.Frame(dialog, bg="#08101d", highlightthickness=1, highlightbackground="#22304a")
        shell.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
        header = tk.Frame(shell, bg="#08101d")
        header.pack(fill=tk.X, padx=18, pady=(14, 10))
        tk.Label(header, text="解说风格", bg="#08101d", fg=self.colors["text"], font=("Microsoft YaHei UI", 16, "bold")).pack(side=tk.LEFT)
        tk.Label(
            header,
            text="选择后会直接影响后续文案生成",
            bg="#08101d",
            fg="#8194ad",
            font=("Microsoft YaHei UI", 9),
        ).pack(side=tk.LEFT, padx=(12, 0))
        RoundedTextButton(header, "关闭", self.close_video_copywriting_style_picker, "#273149", width=88, height=32).pack(side=tk.RIGHT)

        body = tk.Frame(shell, bg="#08101d")
        body.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 12))

        canvas = tk.Canvas(body, bg="#08101d", highlightthickness=0, bd=0)
        scrollbar = tk.Scrollbar(body, orient=tk.VERTICAL, command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        grid = tk.Frame(canvas, bg="#08101d")
        window = canvas.create_window((0, 0), window=grid, anchor="nw")

        def _sync_scroll_region(_event=None):
            canvas.configure(scrollregion=canvas.bbox("all"))
            try:
                canvas.itemconfigure(window, width=max(canvas.winfo_width(), 1))
            except tk.TclError:
                pass

        def _on_canvas_configure(event):
            try:
                canvas.itemconfigure(window, width=max(int(event.width), 1))
            except tk.TclError:
                pass
            _sync_scroll_region()

        def _bind_mousewheel_recursive(widget):
            try:
                widget.bind("<MouseWheel>", lambda event: canvas.yview_scroll(int(-1 * (event.delta / 120)), "units"))
                widget.bind("<Button-4>", lambda _event: canvas.yview_scroll(-1, "units"))
                widget.bind("<Button-5>", lambda _event: canvas.yview_scroll(1, "units"))
            except tk.TclError:
                return
            for child in widget.winfo_children():
                _bind_mousewheel_recursive(child)

        grid.bind("<Configure>", _sync_scroll_region)
        canvas.bind("<Configure>", _on_canvas_configure)
        canvas.bind("<MouseWheel>", lambda event: canvas.yview_scroll(int(-1 * (event.delta / 120)), "units"))
        canvas.bind("<Button-4>", lambda _event: canvas.yview_scroll(-1, "units"))
        canvas.bind("<Button-5>", lambda _event: canvas.yview_scroll(1, "units"))

        self.video_copywriting_style_card_columns = 4
        for index, style in enumerate(JIYING_COMMENTARY_STYLES):
            row = index // self.video_copywriting_style_card_columns
            col = index % self.video_copywriting_style_card_columns
            card = self.make_video_copywriting_style_card(grid, style)
            card.grid(row=row, column=col, sticky="nsew", padx=8, pady=8)
            grid.columnconfigure(col, weight=1, uniform="style_cards")

        for row in range((len(JIYING_COMMENTARY_STYLES) + self.video_copywriting_style_card_columns - 1) // self.video_copywriting_style_card_columns):
            grid.rowconfigure(row, weight=0)
        _bind_mousewheel_recursive(grid)
        _sync_scroll_region()

    def close_video_copywriting_style_picker(self):
        dialog = getattr(self, "video_copywriting_style_picker", None)
        if dialog and dialog.winfo_exists():
            try:
                dialog.grab_release()
            except tk.TclError:
                pass
            dialog.destroy()
        self.video_copywriting_style_picker = None

    def make_video_copywriting_style_card(self, parent, style):
        style_id = style["id"]
        selected = style_id == self.video_copywriting_style_id
        card = tk.Frame(parent, bg="#f5f7fb" if selected else "#ffffff", highlightthickness=2 if selected else 1,
                        highlightbackground="#31d08b" if selected else "#d8e0eb")
        card.configure(width=344, height=118)
        card.grid_propagate(False)
        card.columnconfigure(1, weight=1)
        card.bind("<Button-1>", lambda _event, sid=style_id: self.select_video_copywriting_style(sid))

        thumb = tk.Frame(card, bg="#edf2f7", width=74, height=74, highlightthickness=1, highlightbackground="#d7e0ea")
        thumb.grid(row=0, column=0, rowspan=3, sticky="w", padx=10, pady=14)
        thumb.grid_propagate(False)
        image_path = self.resolve_video_copywriting_style_image(style)
        if image_path and image_path.exists():
            try:
                photo = tk.PhotoImage(file=str(image_path))
                self.video_copywriting_style_photos[style_id] = photo
                tk.Label(thumb, image=photo, bg="#edf2f7").pack(fill=tk.BOTH, expand=True)
            except tk.TclError:
                tk.Label(thumb, text="", bg="#edf2f7").pack(fill=tk.BOTH, expand=True)
        else:
            tk.Label(thumb, text="", bg="#edf2f7").pack(fill=tk.BOTH, expand=True)

        title_row = tk.Frame(card, bg=card["bg"])
        title_row.grid(row=0, column=1, sticky="ew", padx=(0, 10), pady=(11, 0))
        title_row.columnconfigure(0, weight=1)
        tk.Label(title_row, text=style["title"], bg=card["bg"], fg="#1a2434", font=("Microsoft YaHei UI", 11, "bold"), anchor="w",
                 justify=tk.LEFT, wraplength=224).grid(row=0, column=0, sticky="w")
        if selected:
            tk.Label(title_row, text="✓", bg=card["bg"], fg="#31d08b", font=("Microsoft YaHei UI", 12, "bold")).grid(row=0, column=1, sticky="e")

        desc = style["description"]
        tk.Label(
            card,
            text=desc,
            bg=card["bg"],
            fg="#6a7688",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
            justify=tk.LEFT,
            wraplength=224,
        ).grid(row=1, column=1, sticky="nw", padx=(0, 10), pady=(3, 0))
        tk.Label(
            card,
            text=style["type"],
            bg=card["bg"],
            fg="#8d9aad",
            font=("Microsoft YaHei UI", 8),
            anchor="w",
            justify=tk.LEFT,
        ).grid(row=2, column=1, sticky="sw", padx=(0, 10), pady=(4, 10))

        def _bind_all(widget):
            widget.bind("<Button-1>", lambda _event, sid=style_id: self.select_video_copywriting_style(sid))

        def _bind_recursive(widget):
            _bind_all(widget)
            for child in widget.winfo_children():
                _bind_recursive(child)

        _bind_recursive(card)
        return card

    def resolve_video_copywriting_style_image(self, style):
        image = str(style.get("image", "")).strip()
        if not image:
            return None
        local_candidate = JIYING_STYLE_IMAGE_DIR / f"{Path(image).stem}.png"
        if local_candidate.exists():
            return local_candidate
        if image.startswith("/static/"):
            candidate = JIYING_STYLE_ASSET_ROOT / image.lstrip("/")
            if candidate.exists():
                return candidate
        candidate = JIYING_STYLE_ASSET_ROOT / image.lstrip("/\\")
        if candidate.exists():
            return candidate
        return None

    def select_video_copywriting_style(self, style_id):
        style = self.get_video_copywriting_style(style_id)
        self.video_copywriting_style_id = str(style.get("id") or "").strip() if style else ""
        if hasattr(self, "video_copywriting_style_button") and self.video_copywriting_style_button.winfo_exists():
            self.video_copywriting_style_button.configure(text=self.get_video_copywriting_style_button_text())
        self.close_video_copywriting_style_picker()
        self.refresh_video_copywriting_video_state()

    def rebuild_video_copywriting_style_picker(self):
        dialog = getattr(self, "video_copywriting_style_picker", None)
        if dialog and dialog.winfo_exists():
            self.close_video_copywriting_style_picker()
            self.open_video_copywriting_style_picker()
