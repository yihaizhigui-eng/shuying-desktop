# -*- coding: utf-8 -*-
"""Data feedback history dialog helpers."""

from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog

from shuying_app.features.data_feedback.ui_scrollbar import DataFeedbackSlimScrollbar
from shuying_app.ui.components.widgets import RoundedTextButton, StyledDropdown

_deps = {}
DATA_FEEDBACK_DEFAULT_ACCOUNT = ""
DATA_FEEDBACK_SOURCE_OPTIONS = ()
DATA_FEEDBACK_AGE_OPTIONS = ()
DATA_FEEDBACK_SCRIPT_PLACEHOLDER = ""



def configure_data_feedback_ui_history_dependencies(**deps):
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


class DataFeedbackUIHistoryMixin:
    def open_data_feedback_history_dialog(self):
        account_name = self.get_active_data_feedback_account_name()
        index = self.load_data_feedback_index(account_name)
        entries = [item for item in index.get("entries", []) if isinstance(item, dict)]
        if not entries:
            messagebox.showinfo("历史数据", f"当前账号「{account_name}」还没有保存过反馈数据。")
            return
        existing = getattr(self, "data_feedback_history_dialog", None)
        if existing and existing.winfo_exists():
            existing.lift()
            return
        dialog = tk.Toplevel(self)
        self.data_feedback_history_dialog = dialog
        dialog.title("历史反馈数据")
        dialog.configure(bg="#08101d")
        dialog.transient(self)
        dialog.grab_set()
        dialog.resizable(True, True)
        self.center_dialog(dialog, 980, 640)
        dialog.minsize(820, 520)
        dialog.columnconfigure(0, weight=1)
        dialog.rowconfigure(1, weight=1)

        def close_dialog():
            self.data_feedback_history_dialog = None
            dialog.destroy()

        self.install_window_manager_app_close(dialog, close_dialog)
        dialog.bind("<Escape>", lambda _event: close_dialog())

        header = tk.Frame(dialog, bg="#08101d")
        header.grid(row=0, column=0, sticky="ew", padx=18, pady=(16, 10))
        header.columnconfigure(0, weight=1)
        tk.Label(
            header,
            text=f"历史反馈数据 - {account_name}",
            bg="#08101d",
            fg=self.colors["text"],
            font=("Microsoft YaHei UI", 16, "bold"),
        ).grid(row=0, column=0, sticky="w")
        RoundedTextButton(header, "关闭", close_dialog, "#273149", width=82, height=34).grid(row=0, column=1, sticky="e")

        body = tk.Frame(dialog, bg="#08101d")
        body.grid(row=1, column=0, sticky="nsew", padx=18, pady=(0, 12))
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=2)
        body.rowconfigure(0, weight=1)

        list_frame = tk.Frame(body, bg="#0b1422", highlightthickness=1, highlightbackground=self.colors["line"])
        list_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        list_frame.columnconfigure(0, weight=1)
        list_frame.rowconfigure(1, weight=1)
        tk.Label(list_frame, text="已保存数据", bg="#0b1422", fg=self.colors["text"], font=("Microsoft YaHei UI", 12, "bold")).grid(row=0, column=0, sticky="w", padx=12, pady=(10, 8))
        list_wrap = tk.Frame(list_frame, bg="#08101d")
        list_wrap.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))
        list_wrap.columnconfigure(0, weight=1)
        list_wrap.rowconfigure(0, weight=1)
        listbox = tk.Listbox(
            list_wrap,
            bg="#08101d",
            fg=self.colors["text"],
            selectbackground="#1c6080",
            selectforeground="#ffffff",
            relief=tk.FLAT,
            highlightthickness=0,
            activestyle="none",
            font=("Microsoft YaHei UI", 10),
        )
        scrollbar = DataFeedbackSlimScrollbar(list_wrap, listbox)
        listbox.configure(yscrollcommand=scrollbar.set)
        listbox.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns", padx=(6, 0))
        for item in entries:
            listbox.insert(tk.END, self.get_data_feedback_entry_title(item))

        editor = tk.Frame(body, bg="#0b1422", highlightthickness=1, highlightbackground=self.colors["line"])
        editor.grid(row=0, column=1, sticky="nsew")
        editor.columnconfigure(0, weight=1)
        editor.rowconfigure(2, weight=1)
        tk.Label(editor, text="修改数据", bg="#0b1422", fg=self.colors["text"], font=("Microsoft YaHei UI", 12, "bold")).grid(row=0, column=0, sticky="w", padx=12, pady=(10, 8))
        form = tk.Frame(editor, bg="#0b1422")
        form.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 8))
        for col in range(4):
            form.columnconfigure(col, weight=1)
        vars_map = {
            "source": tk.StringVar(),
            "data_age": tk.StringVar(),
            "data_age_detail": tk.StringVar(),
            "platform": tk.StringVar(),
            "follower_count": tk.StringVar(),
            "views": tk.StringVar(),
            "completion_rate": tk.StringVar(value="%"),
            "five_second_completion_rate": tk.StringVar(value="%"),
            "two_second_completion_rate": tk.StringVar(value="%"),
            "avg_watch_seconds": tk.StringVar(),
            "likes": tk.StringVar(),
            "comments": tk.StringVar(),
            "shares": tk.StringVar(),
            "favorites": tk.StringVar(),
            "follows": tk.StringVar(),
            "note": tk.StringVar(),
        }
        percent_keys = {"completion_rate", "five_second_completion_rate", "two_second_completion_rate"}
        fields = [
            ("来源", "source"),
            ("数据时间", "data_age"),
            ("时间区间", "data_age_detail"),
            ("平台", "platform"),
            ("当前粉丝数", "follower_count"),
            ("播放量", "views"),
            ("完播率%", "completion_rate"),
            ("平均观看时长", "avg_watch_seconds"),
            ("五秒完播率%", "five_second_completion_rate"),
            ("两秒完播率%", "two_second_completion_rate"),
            ("点赞", "likes"),
            ("评论", "comments"),
            ("分享", "shares"),
            ("收藏", "favorites"),
            ("关注", "follows"),
            ("备注", "note"),
        ]
        for index, (label, key) in enumerate(fields):
            row = index // 2
            col = (index % 2) * 2
            tk.Label(form, text=label, bg="#0b1422", fg=self.colors["muted"], font=("Microsoft YaHei UI", 9, "bold")).grid(row=row, column=col, sticky="w", pady=(0, 6), padx=(0, 6))
            if key == "source":
                entry = StyledDropdown(
                    form,
                    vars_map[key],
                    DATA_FEEDBACK_SOURCE_OPTIONS,
                    width=210,
                    fill="#111b2b",
                    active_fill="#182945",
                    outline="#24364f",
                    active_outline="#31d08b",
                    accent="#31d08b",
                )
            elif key == "data_age":
                entry = StyledDropdown(
                    form,
                    vars_map[key],
                    DATA_FEEDBACK_AGE_OPTIONS,
                    width=210,
                    fill="#111b2b",
                    active_fill="#182945",
                    outline="#24364f",
                    active_outline="#43d5ff",
                    accent="#43d5ff",
                )
            else:
                entry = self._entry(form, vars_map[key])
            entry.grid(row=row, column=col + 1, sticky="ew", pady=(0, 6), padx=(0, 10))
            if key in percent_keys:
                entry.bind("<FocusIn>", lambda _event, value_var=vars_map[key]: self._on_data_feedback_percent_focus_in(value_var))
                entry.bind("<FocusOut>", lambda _event, value_var=vars_map[key]: self._on_data_feedback_percent_focus_out(value_var))

        text_wrap = tk.Frame(editor, bg="#08101d", highlightthickness=1, highlightbackground=self.colors["line"])
        text_wrap.grid(row=2, column=0, sticky="nsew", padx=12, pady=(0, 10))
        text_wrap.columnconfigure(0, weight=1)
        text_wrap.rowconfigure(0, weight=1)
        script_text = tk.Text(
            text_wrap,
            wrap=tk.WORD,
            bg="#08101d",
            fg=self.colors["text"],
            insertbackground=self.colors["cyan"],
            selectbackground="#1c6080",
            relief=tk.FLAT,
            font=("Microsoft YaHei UI", 10),
            padx=12,
            pady=12,
        )
        script_scroll = DataFeedbackSlimScrollbar(text_wrap, script_text)
        script_text.configure(yscrollcommand=script_scroll.set)
        script_text.grid(row=0, column=0, sticky="nsew")
        script_scroll.grid(row=0, column=1, sticky="ns", padx=(6, 0))
        status_var = tk.StringVar(value="选择左侧一条数据后可以修改。")
        status_label = tk.Label(editor, textvariable=status_var, bg="#0b1422", fg=self.colors["muted"], font=("Microsoft YaHei UI", 9), anchor="w")
        status_label.grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 8))

        selected_id = {"value": ""}

        def find_selected_entry():
            entry_id = selected_id.get("value")
            return next((item for item in entries if str(item.get("id") or "") == entry_id), None)

        def fill_editor(entry):
            if not entry:
                return
            selected_id["value"] = str(entry.get("id") or "")
            vars_map["source"].set(self.get_data_feedback_source_label(entry.get("source")))
            vars_map["data_age"].set(self.get_data_feedback_age_label(entry.get("data_age")))
            vars_map["data_age_detail"].set(str(entry.get("data_age_detail") or ""))
            vars_map["platform"].set(str(entry.get("platform") or ""))
            vars_map["follower_count"].set(self.format_data_feedback_metric_for_form(entry.get("follower_count")))
            vars_map["views"].set(self.format_data_feedback_metric_for_form(entry.get("views")))
            vars_map["completion_rate"].set(self.format_data_feedback_metric_for_form(entry.get("completion_rate"), "%") or "%")
            vars_map["five_second_completion_rate"].set(self.format_data_feedback_metric_for_form(entry.get("five_second_completion_rate"), "%") or "%")
            vars_map["two_second_completion_rate"].set(self.format_data_feedback_metric_for_form(entry.get("two_second_completion_rate"), "%") or "%")
            vars_map["avg_watch_seconds"].set(self.format_data_feedback_metric_for_form(entry.get("avg_watch_seconds")))
            vars_map["likes"].set(self.format_data_feedback_metric_for_form(entry.get("likes")))
            vars_map["comments"].set(self.format_data_feedback_metric_for_form(entry.get("comments")))
            vars_map["shares"].set(self.format_data_feedback_metric_for_form(entry.get("shares")))
            vars_map["favorites"].set(self.format_data_feedback_metric_for_form(entry.get("favorites")))
            vars_map["follows"].set(self.format_data_feedback_metric_for_form(entry.get("follows")))
            vars_map["note"].set(str(entry.get("note") or ""))
            script_text.delete("1.0", tk.END)
            script_text.insert("1.0", str(entry.get("script") or ""))
            status_var.set(f"当前记录：{self.get_data_feedback_entry_title(entry)}")

        def on_select(_event=None):
            selection = listbox.curselection()
            if not selection:
                return
            entry = entries[int(selection[0])]
            fill_editor(entry)

        def save_selected():
            old_entry = find_selected_entry()
            if not old_entry:
                messagebox.showinfo("提示", "请先选择一条历史数据。")
                return
            script = script_text.get("1.0", tk.END).strip()
            metrics = {
                key: self.get_data_feedback_metric_value_for_save(var, percent=key in percent_keys)
                for key, var in vars_map.items()
                if key not in {"note", "source", "data_age", "data_age_detail", "platform"}
            }
            context = {
                "movie_name": old_entry.get("movie_name", ""),
                "presenter_name": old_entry.get("presenter_name", ""),
                "data_age": vars_map["data_age"].get().strip() or old_entry.get("data_age", ""),
                "data_age_detail": vars_map["data_age_detail"].get().strip(),
                "note": vars_map["note"].get().strip(),
                "source": vars_map["source"].get().strip() or old_entry.get("source", ""),
                "platform": vars_map["platform"].get().strip(),
                "account_name": account_name,
                "published_at": old_entry.get("published_at", ""),
            }
            if not script:
                if not self.has_data_feedback_metrics(metrics, context["note"]):
                    messagebox.showinfo("提示", "请至少填写一项发布后的真实数据，或粘贴完整文案。")
                    return
                script = self.build_data_feedback_metric_summary_script(context["source"], metrics, context)
                context["script_is_metric_summary"] = True
                context["metric_summary"] = script
            else:
                context["script_is_metric_summary"] = self.is_data_feedback_metric_summary_script(script)
                if context["script_is_metric_summary"]:
                    context["metric_summary"] = script
            updated = self.update_data_feedback_entry(account_name, str(old_entry.get("id") or ""), script, metrics, context)
            if not updated:
                status_var.set("保存失败，请检查这条记录是否还存在。")
                return
            old_entry.clear()
            old_entry.update(updated)
            selected_index = listbox.curselection()[0] if listbox.curselection() else 0
            listbox.delete(selected_index)
            listbox.insert(selected_index, self.get_data_feedback_entry_title(updated))
            listbox.selection_clear(0, tk.END)
            listbox.selection_set(selected_index)
            listbox.activate(selected_index)
            fill_editor(updated)
            self.refresh_data_feedback_count()
            self.refresh_data_feedback_profile_view()
            status_var.set("已保存修改，并已更新反馈库画像。")

        def delete_selected():
            old_entry = find_selected_entry()
            if not old_entry:
                messagebox.showinfo("提示", "请先选择一条历史数据。")
                return
            title = self.get_data_feedback_entry_title(old_entry)
            if not messagebox.askyesno("删除历史数据", f"确定删除这条反馈数据吗？\n\n{title}"):
                return
            deleted = self.delete_data_feedback_entry(account_name, str(old_entry.get("id") or ""))
            if not deleted:
                status_var.set("删除失败，请检查这条记录是否还存在。")
                return
            if str(getattr(self, "data_feedback_editing_entry_id", "") or "") == str(old_entry.get("id") or ""):
                self.reset_data_feedback_form_after_save()
            selected_index = listbox.curselection()[0] if listbox.curselection() else 0
            entries[:] = [item for item in entries if str(item.get("id") or "") != str(old_entry.get("id") or "")]
            listbox.delete(selected_index)
            self.clear_data_feedback_editing_state()
            self.refresh_data_feedback_count()
            self.refresh_data_feedback_profile_view()
            if not entries:
                close_dialog()
                messagebox.showinfo("历史数据", "这条反馈数据已删除，当前账号暂无历史反馈。")
                return
            next_index = min(selected_index, len(entries) - 1)
            listbox.selection_clear(0, tk.END)
            listbox.selection_set(next_index)
            listbox.activate(next_index)
            fill_editor(entries[next_index])
            status_var.set("已删除这条反馈数据，并已更新反馈库画像。")

        def use_selected():
            entry = find_selected_entry()
            if not entry:
                messagebox.showinfo("提示", "请先选择一条历史数据。")
                return
            self.set_data_feedback_form_from_entry(entry, account_name=account_name, editing=True)
            close_dialog()

        action_row = tk.Frame(editor, bg="#0b1422")
        action_row.grid(row=4, column=0, sticky="e", padx=12, pady=(0, 12))
        RoundedTextButton(action_row, "删除记录", delete_selected, "#43233a", width=94, height=34).pack(side=tk.LEFT, padx=(0, 10))
        RoundedTextButton(action_row, "带入表单", use_selected, "#16435f", width=94, height=34).pack(side=tk.LEFT, padx=(0, 10))
        RoundedTextButton(action_row, "保存修改", save_selected, self.colors["green"], width=94, height=34).pack(side=tk.LEFT)

        listbox.bind("<<ListboxSelect>>", on_select)
        listbox.bind("<Double-Button-1>", lambda _event: use_selected())
        listbox.selection_set(0)
        listbox.activate(0)
        fill_editor(entries[0])
