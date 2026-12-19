# -*- coding: utf-8 -*-
"""Data feedback page construction and status helpers."""

from __future__ import annotations

import tkinter as tk

from shuying_app.features.data_feedback.ui_scrollbar import DataFeedbackSlimScrollbar
from shuying_app.ui.components.widgets import RoundedTextButton, StyledDropdown

_deps = {}
DATA_FEEDBACK_DEFAULT_ACCOUNT = ""
DATA_FEEDBACK_SOURCE_OPTIONS = ()
DATA_FEEDBACK_AGE_OPTIONS = ()
DATA_FEEDBACK_SCRIPT_PLACEHOLDER = ""



def configure_data_feedback_ui_page_dependencies(**deps):
    global DATA_FEEDBACK_DEFAULT_ACCOUNT, DATA_FEEDBACK_SOURCE_OPTIONS, DATA_FEEDBACK_AGE_OPTIONS, DATA_FEEDBACK_SCRIPT_PLACEHOLDER
    _deps.update(deps)
    DATA_FEEDBACK_DEFAULT_ACCOUNT = deps.get("DATA_FEEDBACK_DEFAULT_ACCOUNT", DATA_FEEDBACK_DEFAULT_ACCOUNT)
    DATA_FEEDBACK_SOURCE_OPTIONS = deps.get("DATA_FEEDBACK_SOURCE_OPTIONS", DATA_FEEDBACK_SOURCE_OPTIONS)
    DATA_FEEDBACK_AGE_OPTIONS = deps.get("DATA_FEEDBACK_AGE_OPTIONS", DATA_FEEDBACK_AGE_OPTIONS)
    DATA_FEEDBACK_SCRIPT_PLACEHOLDER = deps.get("DATA_FEEDBACK_SCRIPT_PLACEHOLDER", DATA_FEEDBACK_SCRIPT_PLACEHOLDER)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"data feedback UI dependency not configured: {name}")
    return value


def ensure_data_feedback_dir(*args, **kwargs):
    return _dep("ensure_data_feedback_dir")(*args, **kwargs)


def get_data_feedback_account_dir(*args, **kwargs):
    return _dep("get_data_feedback_account_dir")(*args, **kwargs)


def get_data_feedback_account_slug(*args, **kwargs):
    return _dep("get_data_feedback_account_slug")(*args, **kwargs)


def load_data_feedback_accounts(*args, **kwargs):
    return _dep("load_data_feedback_accounts")(*args, **kwargs)


def normalize_data_feedback_account_name(*args, **kwargs):
    return _dep("normalize_data_feedback_account_name")(*args, **kwargs)


def save_data_feedback_accounts(*args, **kwargs):
    return _dep("save_data_feedback_accounts")(*args, **kwargs)


class DataFeedbackUIPageMixin:
    def _build_data_feedback_page(self, parent):
        intro = tk.Frame(parent, bg=self.colors["app"], height=170)
        intro.grid(row=0, column=0, sticky="ew")
        intro.grid_propagate(False)
        intro.columnconfigure(0, weight=1)
        tk.Label(
            intro,
            text="数据反馈",
            bg=self.colors["app"],
            fg=self.colors["text"],
            font=("Microsoft YaHei UI", 30, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(30, 4))
        tk.Label(
            intro,
            text=(
                "这个功能是用来记录账号作品发布后的真实数据，比如当前粉丝数、播放量、完播率、2秒/5秒完播率、点赞评论收藏等。"
                "保存后会形成这个账号自己的反馈库，后面视频识别文案、爆款洗稿、精选作品三个创作功能都会自动读取它："
                "系统会按账号体量判断高低数据，避免只看绝对播放量，让下一次生成更贴近这个账号容易涨播放的写法。"
            ),
            bg=self.colors["app"],
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 11),
            anchor="w",
            justify=tk.LEFT,
            wraplength=840,
        ).grid(row=1, column=0, sticky="w")
        self.data_feedback_count_label = tk.Label(
            intro,
            text="已学习 0 条",
            bg=self.colors["app"],
            fg="#66f2a6",
            font=("Microsoft YaHei UI", 11, "bold"),
            anchor="e",
        )
        self.data_feedback_count_label.grid(row=0, column=1, sticky="ne", pady=(34, 0), padx=(20, 0))

        shell = tk.Frame(parent, bg=self.colors["app"])
        self.data_feedback_shell = shell
        shell.grid(row=1, column=0, sticky="nsew", pady=(0, 18))
        shell.columnconfigure(0, weight=1)
        shell.columnconfigure(1, weight=1)
        shell.rowconfigure(0, weight=1)

        left = self._panel(shell)
        self.data_feedback_left_panel = left
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left.columnconfigure(0, weight=1)
        left.rowconfigure(5, weight=1)
        tk.Label(left, text="反馈录入", bg=self.colors["panel"], fg=self.colors["text"], font=("Microsoft YaHei UI", 15, "bold")).grid(row=0, column=0, sticky="w", padx=18, pady=(16, 10))

        account_row = tk.Frame(left, bg=self.colors["panel"])
        self.data_feedback_account_row = account_row
        account_row.grid(row=1, column=0, sticky="ew", padx=18, pady=(0, 12))
        account_row.columnconfigure(1, weight=1)
        tk.Label(account_row, text="账号", bg=self.colors["panel"], fg=self.colors["muted"], font=("Microsoft YaHei UI", 9, "bold")).grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.data_feedback_account_menu = StyledDropdown(
            account_row,
            self.data_feedback_account_var,
            self.get_data_feedback_account_names(),
            width=124,
            fill="#111b2b",
            active_fill="#182945",
            outline="#24364f",
            active_outline="#31d08b",
            accent="#31d08b",
        )
        self.data_feedback_account_menu.grid(row=0, column=1, sticky="w", padx=(0, 8))
        RoundedTextButton(account_row, "历史数据", self.open_data_feedback_history_dialog, "#16435f", width=82, height=36).grid(row=0, column=2, sticky="e", padx=(0, 8))
        RoundedTextButton(account_row, "添加账号", self.add_data_feedback_account, "#16435f", width=82, height=36).grid(row=0, column=3, sticky="e", padx=(0, 8))
        RoundedTextButton(account_row, "删除账号", self.delete_data_feedback_account, "#43233a", width=82, height=36).grid(row=0, column=4, sticky="e")
        self.reload_data_feedback_accounts()

        top_controls = tk.Frame(left, bg=self.colors["panel"])
        self.data_feedback_top_controls = top_controls
        top_controls.grid(row=2, column=0, sticky="ew", padx=18, pady=(0, 12))
        top_controls.columnconfigure(0, weight=0)
        top_controls.columnconfigure(1, weight=1)
        top_controls.columnconfigure(2, weight=0)
        self.data_feedback_age_menu = StyledDropdown(
            top_controls,
            self.data_feedback_age_var,
            DATA_FEEDBACK_AGE_OPTIONS,
            width=120,
            fill="#111b2b",
            active_fill="#182945",
            outline="#24364f",
            active_outline="#43d5ff",
            accent="#43d5ff",
        )
        self.data_feedback_age_menu.grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.data_feedback_status_label = tk.Label(
            top_controls,
            text=self.data_feedback_status_text,
            bg=self.colors["panel"],
            fg=self.data_feedback_status_color,
            font=("Microsoft YaHei UI", 9, "bold"),
            anchor="e",
        )
        self.data_feedback_status_label.grid(row=0, column=1, sticky="ew", padx=(12, 12))
        RoundedTextButton(top_controls, "保存反馈", self.save_data_feedback_from_form, self.colors["green"], width=126, height=36).grid(row=0, column=2, sticky="e")
        self.data_feedback_custom_age_row = tk.Frame(top_controls, bg=self.colors["panel"])
        self.data_feedback_custom_age_row.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        self.data_feedback_custom_age_row.columnconfigure(1, weight=1)
        tk.Label(self.data_feedback_custom_age_row, text="时间区间", bg=self.colors["panel"], fg=self.colors["muted"], font=("Microsoft YaHei UI", 9, "bold")).grid(
            row=0, column=0, sticky="w", padx=(0, 8)
        )
        self.data_feedback_custom_age_entry = self._entry(self.data_feedback_custom_age_row, self.data_feedback_custom_age_var)
        self.data_feedback_custom_age_entry.grid(row=0, column=1, sticky="ew")
        self.data_feedback_custom_age_entry.bind("<FocusIn>", self._on_data_feedback_custom_age_focus_in)
        self.data_feedback_custom_age_entry.bind("<FocusOut>", self._on_data_feedback_custom_age_focus_out)
        tk.Label(self.data_feedback_custom_age_row, text="示例：发布后 0-6 小时 / 第 3 天 / 2026-06-18", bg=self.colors["panel"], fg=self.colors["muted"], font=("Microsoft YaHei UI", 9)).grid(
            row=0, column=2, sticky="w", padx=(10, 0)
        )
        top_controls.columnconfigure(1, weight=1)
        if self.data_feedback_age_trace is not None:
            try:
                self.data_feedback_age_var.trace_remove("write", self.data_feedback_age_trace)
            except Exception:
                pass
            self.data_feedback_age_trace = None
        self.data_feedback_age_trace = self.data_feedback_age_var.trace_add("write", lambda *_: self.refresh_data_feedback_custom_age_visibility())
        self.refresh_data_feedback_custom_age_visibility()

        metrics = tk.Frame(left, bg=self.colors["panel"])
        self.data_feedback_metrics_frame = metrics
        metrics.grid(row=3, column=0, sticky="ew", padx=18, pady=(0, 12))
        metrics.columnconfigure(0, weight=0, minsize=58)
        metrics.columnconfigure(1, weight=1, minsize=138)
        metrics.columnconfigure(2, weight=0, minsize=78)
        metrics.columnconfigure(3, weight=1, minsize=138)
        metric_rows = [
            ("平台", self.data_feedback_platform_var, False),
            ("当前粉丝数", self.data_feedback_follower_count_var, False),
            ("播放量", self.data_feedback_views_var, False),
            ("完播率%", self.data_feedback_completion_var, True),
            ("平均观看时长", self.data_feedback_avg_watch_var, False),
            ("五秒完播率%", self.data_feedback_five_second_completion_var, True),
            ("两秒完播率%", self.data_feedback_two_second_completion_var, True),
            ("点赞", self.data_feedback_likes_var, False),
            ("评论", self.data_feedback_comments_var, False),
            ("分享", self.data_feedback_shares_var, False),
            ("收藏", self.data_feedback_favorites_var, False),
            ("关注", self.data_feedback_follows_var, False),
            ("备注", self.data_feedback_note_var, False),
        ]
        for index, (label, var, percent) in enumerate(metric_rows):
            row = index // 2
            col = (index % 2) * 2
            tk.Label(metrics, text=label, bg=self.colors["panel"], fg=self.colors["muted"], font=("Microsoft YaHei UI", 9, "bold")).grid(row=row, column=col, sticky="w", pady=(0, 7), padx=(0, 6))
            entry = self._entry(metrics, var)
            entry.grid(row=row, column=col + 1, sticky="ew", pady=(0, 7), padx=(0, 12))
            if percent:
                if not var.get().strip():
                    var.set("%")
                entry.bind("<FocusIn>", lambda _event, value_var=var: self._on_data_feedback_percent_focus_in(value_var))
                entry.bind("<FocusOut>", lambda _event, value_var=var: self._on_data_feedback_percent_focus_out(value_var))

        script_label_row = tk.Frame(left, bg=self.colors["panel"])
        script_label_row.grid(row=4, column=0, sticky="ew", padx=18, pady=(0, 8))
        script_label_row.columnconfigure(1, weight=1)
        tk.Label(script_label_row, text="文案内容", bg=self.colors["panel"], fg=self.colors["muted"], font=("Microsoft YaHei UI", 9, "bold")).grid(row=0, column=0, sticky="w")
        tk.Label(script_label_row, text="可选，与上方数据一起保存", bg=self.colors["panel"], fg=self.colors["muted"], font=("Microsoft YaHei UI", 9)).grid(row=0, column=1, sticky="e")

        script_wrap = tk.Frame(left, bg="#08101d", highlightthickness=1, highlightbackground=self.colors["line"])
        self.data_feedback_script_wrap = script_wrap
        script_wrap.grid(row=5, column=0, sticky="nsew", padx=18, pady=(0, 18))
        script_wrap.columnconfigure(0, weight=1)
        script_wrap.rowconfigure(0, weight=1)
        self.data_feedback_script_text = tk.Text(
            script_wrap,
            wrap=tk.WORD,
            bg="#08101d",
            fg=self.colors["text"],
            insertbackground=self.colors["cyan"],
            selectbackground="#1c6080",
            relief=tk.FLAT,
            font=("Microsoft YaHei UI", 10),
            padx=14,
            pady=12,
            height=10,
        )
        script_scroll = DataFeedbackSlimScrollbar(script_wrap, self.data_feedback_script_text)
        self.data_feedback_script_text.configure(yscrollcommand=script_scroll.set)
        self.data_feedback_script_text.grid(row=0, column=0, sticky="nsew")
        script_scroll.grid(row=0, column=1, sticky="ns", padx=(6, 0))
        self.data_feedback_script_text.bind("<FocusIn>", self._on_data_feedback_script_focus_in)
        self.data_feedback_script_text.bind("<FocusOut>", self._on_data_feedback_script_focus_out)
        self.show_data_feedback_script_placeholder()

        right = self._panel(shell)
        self.data_feedback_right_panel = right
        right.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
        right.columnconfigure(0, weight=1)
        right.rowconfigure(2, weight=1)
        tk.Label(right, text="反馈库画像", bg=self.colors["panel"], fg=self.colors["text"], font=("Microsoft YaHei UI", 15, "bold")).grid(row=0, column=0, sticky="w", padx=18, pady=(16, 8))
        tk.Label(
            right,
            text="高播放和低播放都会记录。下次三个创作组件会自动读取这里的经验，避免反复犯同样的写作问题。",
            bg=self.colors["panel"],
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 10),
            wraplength=440,
            justify=tk.LEFT,
        ).grid(row=1, column=0, sticky="ew", padx=18, pady=(0, 12))
        self.data_feedback_profile_box = tk.Text(
            right,
            wrap=tk.WORD,
            bg="#08101d",
            fg="#dbe8f7",
            relief=tk.FLAT,
            font=("Microsoft YaHei UI", 10),
            padx=14,
            pady=14,
            height=20,
            state=tk.DISABLED,
        )
        self.data_feedback_profile_box.grid(row=2, column=0, sticky="nsew", padx=18, pady=(0, 18))
        self.refresh_data_feedback_count()
        self.refresh_data_feedback_profile_view()

    def set_data_feedback_status(self, text, color=None):
        self.data_feedback_status_text = str(text or "").strip()
        self.data_feedback_status_color = color or self.colors["muted"]
        if hasattr(self, "data_feedback_status_label") and self.data_feedback_status_label.winfo_exists():
            self.data_feedback_status_label.configure(text=self.data_feedback_status_text, fg=self.data_feedback_status_color)
