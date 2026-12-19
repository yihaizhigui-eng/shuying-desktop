# -*- coding: utf-8 -*-
"""Data feedback account selection and account management UI helpers."""

from __future__ import annotations

import shutil
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog

from shuying_app.ui.components.widgets import RoundedTextButton, StyledDropdown

_deps = {}
DATA_FEEDBACK_DEFAULT_ACCOUNT = ""
DATA_FEEDBACK_SCRIPT_PLACEHOLDER = ""



def configure_data_feedback_ui_accounts_dependencies(**deps):
    global DATA_FEEDBACK_DEFAULT_ACCOUNT, DATA_FEEDBACK_SCRIPT_PLACEHOLDER
    _deps.update(deps)
    DATA_FEEDBACK_DEFAULT_ACCOUNT = deps.get("DATA_FEEDBACK_DEFAULT_ACCOUNT", DATA_FEEDBACK_DEFAULT_ACCOUNT)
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


class DataFeedbackUIAccountsMixin:
    def reload_data_feedback_accounts(self):
        self.data_feedback_accounts = load_data_feedback_accounts()
        active = normalize_data_feedback_account_name(self.data_feedback_accounts.get("active_account"))
        account_names = [item.get("name") for item in self.data_feedback_accounts.get("accounts", [])]
        self.data_feedback_account_syncing = True
        try:
            self.data_feedback_account_var.set(active)
        finally:
            self.data_feedback_account_syncing = False
        if hasattr(self, "data_feedback_account_menu") and self.data_feedback_account_menu and self.data_feedback_account_menu.winfo_exists():
            self.data_feedback_account_menu.set_options(account_names, keep_value=True)
        if self.data_feedback_account_trace is not None:
            try:
                self.data_feedback_account_var.trace_remove("write", self.data_feedback_account_trace)
            except Exception:
                pass
            self.data_feedback_account_trace = None
        self.data_feedback_account_trace = self.data_feedback_account_var.trace_add(
            "write",
            lambda *_: self.set_active_data_feedback_account(self.data_feedback_account_var.get()),
        )

    def get_data_feedback_account_names(self):
        accounts = load_data_feedback_accounts()
        names = []
        seen = set()
        for item in accounts.get("accounts", []):
            name = normalize_data_feedback_account_name(item.get("name"))
            if name in seen:
                continue
            seen.add(name)
            names.append(name)
        return names or [DATA_FEEDBACK_DEFAULT_ACCOUNT]

    def refresh_data_feedback_custom_age_visibility(self):
        row = getattr(self, "data_feedback_custom_age_row", None)
        entry = getattr(self, "data_feedback_custom_age_entry", None)
        if not row or not row.winfo_exists():
            return
        if self.get_data_feedback_age_label(self.data_feedback_age_var.get()) == "自定义":
            row.grid()
            if entry and entry.winfo_exists() and not self.data_feedback_custom_age_var.get().strip():
                self.after_idle(lambda: entry.focus_set() if entry.winfo_exists() else None)
        else:
            row.grid_remove()

    def _on_data_feedback_custom_age_focus_in(self, _event=None):
        value = self.data_feedback_custom_age_var.get().strip()
        if value == "请输入时间区间":
            self.data_feedback_custom_age_var.set("")

    def _on_data_feedback_custom_age_focus_out(self, _event=None):
        self.data_feedback_custom_age_var.set(self.data_feedback_custom_age_var.get().strip())

    def get_active_data_feedback_account_name(self):
        accounts = load_data_feedback_accounts()
        selected = ""
        account_var = getattr(self, "data_feedback_account_var", None)
        if account_var is not None:
            try:
                selected = normalize_data_feedback_account_name(account_var.get())
            except Exception:
                selected = ""
        names = {item.get("name") for item in accounts.get("accounts", [])}
        if selected in names:
            return selected
        active = normalize_data_feedback_account_name(accounts.get("active_account"))
        if active in names:
            return active
        if accounts.get("accounts"):
            return accounts["accounts"][0]["name"]
        return active or DATA_FEEDBACK_DEFAULT_ACCOUNT

    def set_active_data_feedback_account(self, account_name):
        if getattr(self, "data_feedback_account_syncing", False):
            return
        account_name = normalize_data_feedback_account_name(account_name)
        accounts = load_data_feedback_accounts()
        names = {item.get("name") for item in accounts.get("accounts", [])}
        if account_name not in names:
            account_name = accounts["accounts"][0]["name"]
        accounts["active_account"] = account_name
        save_data_feedback_accounts(accounts)
        self.data_feedback_accounts = accounts
        self.append_backend_log(f"数据反馈账号已切换：{account_name}，后续保存和创作调用该账号反馈库。")
        self.clear_data_feedback_editing_state()
        self.data_feedback_account_syncing = True
        try:
            self.data_feedback_account_var.set(account_name)
        finally:
            self.data_feedback_account_syncing = False
        self.reload_data_feedback_account_views()

    def reload_data_feedback_account_views(self):
        self.refresh_data_feedback_count()
        self.refresh_data_feedback_profile_view()

    def clear_data_feedback_editing_state(self):
        self.data_feedback_editing_entry_id = ""
        self.data_feedback_editing_account = ""
        self.data_feedback_hidden_script = ""
        self.data_feedback_hidden_source = ""

    def prompt_new_data_feedback_account(self):
        dialog = tk.Toplevel(self)
        dialog.title("添加数据反馈账号")
        dialog.configure(bg=self.colors["app"])
        dialog.transient(self)
        dialog.grab_set()
        dialog.resizable(False, False)
        dialog.geometry("420x180")
        dialog.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - 420) // 2
        y = self.winfo_rooty() + (self.winfo_height() - 180) // 2
        dialog.geometry(f"+{max(x, 40)}+{max(y, 40)}")
        tk.Label(dialog, text="账号名称", bg=self.colors["app"], fg=self.colors["text"], font=("Microsoft YaHei UI", 14, "bold")).pack(anchor="w", padx=20, pady=(18, 8))
        name_var = tk.StringVar()
        entry = self._entry(dialog, name_var)
        entry.pack(fill="x", padx=20, pady=(0, 14))
        result = {"value": None}

        button_row = tk.Frame(dialog, bg=self.colors["app"])
        button_row.pack(fill="x", padx=20, pady=(0, 18))

        def submit():
            raw_value = name_var.get().strip()
            if not raw_value:
                messagebox.showinfo("提示", "账号名称不能为空。")
                return
            value = normalize_data_feedback_account_name(raw_value)
            result["value"] = value
            dialog.destroy()

        def cancel():
            dialog.destroy()

        RoundedTextButton(button_row, "取消", cancel, "#2e3747", width=84, height=36).pack(side=tk.RIGHT, padx=(10, 0))
        RoundedTextButton(button_row, "添加", submit, self.colors["green"], width=84, height=36).pack(side=tk.RIGHT)
        entry.focus_set()
        self.wait_window(dialog)
        return result["value"]

    def add_data_feedback_account(self):
        name = self.prompt_new_data_feedback_account()
        if not name:
            return
        accounts = load_data_feedback_accounts()
        names = {item.get("name") for item in accounts.get("accounts", [])}
        if name in names:
            self.set_active_data_feedback_account(name)
            messagebox.showinfo("提示", "这个账号已经存在，已切换到该账号。")
            return
        account = {"id": get_data_feedback_account_slug(name), "name": name}
        accounts["accounts"].append(account)
        accounts["active_account"] = name
        save_data_feedback_accounts(accounts)
        account_dir = get_data_feedback_account_dir(name)
        account_dir.mkdir(parents=True, exist_ok=True)
        self.reload_data_feedback_accounts()
        self.reload_data_feedback_account_views()
        self.set_data_feedback_status(f"已添加账号：{name}", "#66f2a6")

    def delete_data_feedback_account(self):
        accounts = load_data_feedback_accounts()
        active = self.get_active_data_feedback_account_name()
        active = normalize_data_feedback_account_name(active)
        names = [normalize_data_feedback_account_name(item.get("name")) for item in accounts.get("accounts", [])]
        if len(names) <= 1:
            messagebox.showinfo("提示", "至少保留一个账号。")
            return
        if active == normalize_data_feedback_account_name(DATA_FEEDBACK_DEFAULT_ACCOUNT):
            messagebox.showinfo("提示", "默认账号不能删除。")
            return
        if not messagebox.askyesno("删除账号", f"确定删除当前账号「{active}」吗？该账号下的数据反馈库也会一起删除。"):
            return
        removed_accounts = [
            item
            for item in accounts.get("accounts", [])
            if normalize_data_feedback_account_name(item.get("name")) == active
        ]
        if not removed_accounts:
            self.reload_data_feedback_accounts()
            self.set_data_feedback_status("账号不存在，已刷新账号列表。", "#ffd863")
            return
        accounts["accounts"] = [
            item
            for item in accounts.get("accounts", [])
            if normalize_data_feedback_account_name(item.get("name")) != active
        ]
        if not accounts["accounts"]:
            accounts["accounts"] = [{"id": get_data_feedback_account_slug(DATA_FEEDBACK_DEFAULT_ACCOUNT), "name": DATA_FEEDBACK_DEFAULT_ACCOUNT}]
        default_name = normalize_data_feedback_account_name(DATA_FEEDBACK_DEFAULT_ACCOUNT)
        accounts["active_account"] = next(
            (item.get("name") for item in accounts["accounts"] if normalize_data_feedback_account_name(item.get("name")) == default_name),
            accounts["accounts"][0]["name"],
        )
        save_data_feedback_accounts(accounts)
        base_accounts_dir = ensure_data_feedback_dir() / "accounts"
        for target in removed_accounts:
            account_dir = base_accounts_dir / str(target.get("id") or get_data_feedback_account_slug(active))
            try:
                shutil.rmtree(account_dir, ignore_errors=True)
            except OSError:
                pass
        self.reload_data_feedback_accounts()
        self.reload_data_feedback_account_views()
        self.set_data_feedback_status(f"已删除账号：{active}", "#ffd863")
