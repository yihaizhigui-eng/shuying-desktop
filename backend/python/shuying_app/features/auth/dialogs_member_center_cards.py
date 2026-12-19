# -*- coding: utf-8 -*-
"""Member center card render helpers."""

from __future__ import annotations

import tkinter as tk


def render_member_center_account_card(self, account_card, status, display, logged_in):
    tk.Label(account_card, text="账号信息", bg="#ffffff", fg="#64748b", font=("Microsoft YaHei UI", 10, "bold")).grid(
        row=0, column=0, columnspan=3, sticky="w", padx=14, pady=(14, 12)
    )
    if logged_in:
        member_text = "已开通"
        if display["state"] == "expired":
            member_text = "已过期"
        elif not status.get("signed"):
            member_text = "未开通"
        expire_text = "永久" if status.get("lifetime") else display.get("expires_on") or "-"
        account_rows = [
            ("登录状态", "已登录"),
            ("账号", status.get("account") or "-"),
            ("用户名", status.get("username") or "-"),
            ("会员", member_text),
            ("到期", expire_text),
        ]
    else:
        account_rows = [
            ("登录状态", "未登录"),
            ("账号", "-"),
            ("会员", "未开通"),
            ("到期", "-"),
        ]
    self.member_username_value_label = None
    for index, (label, value) in enumerate(account_rows, start=1):
        tk.Label(account_card, text=label, bg="#ffffff", fg="#64748b", font=("Microsoft YaHei UI", 10, "bold"), anchor="w").grid(
            row=index, column=0, sticky="w", padx=(14, 24), pady=(0, 10)
        )
        value_label = tk.Label(account_card, text=value, bg="#ffffff", fg="#0f172a", font=("Microsoft YaHei UI", 10), anchor="w")
        value_label.grid(row=index, column=1, sticky="w", pady=(0, 10))
        if label == "用户名":
            self.member_username_value_label = value_label
            tk.Button(
                account_card,
                text="编辑",
                command=self.open_member_name_dialog,
                bd=0,
                bg="#eef2f7",
                fg="#334155",
                activebackground="#e2e8f0",
                activeforeground="#111827",
                cursor="hand2",
                font=("Microsoft YaHei UI", 8, "bold"),
                padx=8,
                pady=2,
            ).grid(row=index, column=2, sticky="w", padx=(8, 14), pady=(0, 10))

    if logged_in:
        tk.Label(
            account_card,
            text="仅用于展示名称，不影响登录邮箱。",
            bg="#ffffff",
            fg="#94a3b8",
            font=("Microsoft YaHei UI", 9),
            anchor="w",
        ).grid(row=6, column=1, columnspan=2, sticky="w", pady=(0, 18))


def render_member_center_quota_card(self, quota_card, status, logged_in, dialog):
    tk.Label(quota_card, text="额度与限制", bg="#ffffff", fg="#64748b", font=("Microsoft YaHei UI", 10, "bold")).grid(
        row=0, column=0, columnspan=2, sticky="w", padx=14, pady=(14, 12)
    )
    if logged_in:
        quota_items = [
            ("最多绑定机器码", status.get("max_bind_devices", 2)),
            ("已绑定机器码", status.get("bound_devices", 0)),
            ("剩余可绑定", status.get("remaining_binds", 0)),
            ("本机状态", "已授权" if status.get("device_authorized") else "未授权"),
        ]
    else:
        quota_items = [
            ("最多绑定机器码", "-"),
            ("已绑定机器码", "-"),
            ("剩余可绑定", "-"),
            ("本机状态", "-"),
        ]
    for index, (label, value) in enumerate(quota_items):
        row = index // 2 + 1
        col = index % 2
        tile = tk.Frame(quota_card, bg="#fbfcfe", highlightthickness=1, highlightbackground="#e7edf5")
        tile.grid(row=row, column=col, sticky="ew", padx=(14 if col == 0 else 6, 14 if col == 1 else 6), pady=(0, 12), ipady=8)
        tile.columnconfigure(0, weight=1)
        tk.Label(tile, text=label, bg="#fbfcfe", fg="#64748b", font=("Microsoft YaHei UI", 9)).grid(row=0, column=0, sticky="w", padx=12)
        tk.Label(tile, text=str(value), bg="#fbfcfe", fg="#0f172a", font=("Consolas", 18, "bold")).grid(row=1, column=0, sticky="w", padx=12, pady=(6, 0))

    tk.Label(
        quota_card,
        text="每个账号最多绑定两台电脑。电脑名称仅用于展示，授权只识别本机机器码。",
        bg="#ffffff",
        fg="#94a3b8",
        font=("Microsoft YaHei UI", 9),
        anchor="w",
    ).grid(row=3, column=0, columnspan=2, sticky="ew", padx=14, pady=(2, 12))

    button_bar = tk.Frame(quota_card, bg="#ffffff")
    button_bar.grid(row=4, column=0, columnspan=2, sticky="e", padx=14, pady=(0, 14))
    if logged_in:
        tk.Button(
            button_bar,
            text="兑换激活码",
            command=self.open_activation_code_dialog,
            bd=0,
            bg="#1e9bff",
            fg="#ffffff",
            activebackground="#1488e6",
            activeforeground="#ffffff",
            cursor="hand2",
            font=("Microsoft YaHei UI", 9, "bold"),
            padx=18,
            pady=8,
        ).pack(side=tk.LEFT, padx=(0, 12))
        tk.Button(
            button_bar,
            text="修改密码",
            command=self.open_change_password_dialog,
            bd=0,
            bg="#14b8a6",
            fg="#ffffff",
            activebackground="#0f9f92",
            activeforeground="#ffffff",
            cursor="hand2",
            font=("Microsoft YaHei UI", 9, "bold"),
            padx=18,
            pady=8,
        ).pack(side=tk.LEFT, padx=(0, 12))
        tk.Button(
            button_bar,
            text="退出登录",
            command=lambda dialog=dialog: self.logout_member_account(dialog),
            bd=0,
            bg="#ff6b35",
            fg="#ffffff",
            activebackground="#ef5b27",
            activeforeground="#ffffff",
            cursor="hand2",
            font=("Microsoft YaHei UI", 9, "bold"),
            padx=18,
            pady=8,
        ).pack(side=tk.LEFT)
    else:
        tk.Button(
            button_bar,
            text="账号登录",
            command=self.open_account_login_placeholder,
            bd=0,
            bg="#1e9bff",
            fg="#ffffff",
            activebackground="#1488e6",
            activeforeground="#ffffff",
            cursor="hand2",
            font=("Microsoft YaHei UI", 9, "bold"),
            padx=18,
            pady=8,
        ).pack(side=tk.LEFT, padx=(0, 12))
        tk.Button(
            button_bar,
            text="注册",
            command=self.open_account_register_placeholder,
            bd=0,
            bg="#14b8a6",
            fg="#ffffff",
            activebackground="#0f9f92",
            activeforeground="#ffffff",
            cursor="hand2",
            font=("Microsoft YaHei UI", 9, "bold"),
            padx=18,
            pady=8,
        ).pack(side=tk.LEFT)


def render_member_center_device_card(self, root, status):
    device_card = tk.Frame(root, bg="#ffffff", highlightthickness=1, highlightbackground="#e2e8f0")
    device_card.grid(row=2, column=0, sticky="ew", pady=(0, 14))
    device_card.columnconfigure(0, weight=1)
    tk.Label(device_card, text="设备管理", bg="#ffffff", fg="#111827", font=("Microsoft YaHei UI", 12, "bold")).grid(
        row=0, column=0, sticky="w", padx=16, pady=(14, 12)
    )
    tk.Frame(device_card, bg="#edf2f7", height=1).grid(row=1, column=0, sticky="ew")
    tk.Label(
        device_card,
        text="系统会自动绑定当前电脑的机器码，并在本机和授权服务器同时保存绑定记录。",
        bg="#ffffff",
        fg="#64748b",
        font=("Microsoft YaHei UI", 9),
        anchor="w",
    ).grid(row=2, column=0, sticky="ew", padx=16, pady=(14, 8))
    self.render_member_devices(device_card, status)


def render_member_center_order_card(self, root, status):
    order_card = tk.Frame(root, bg="#ffffff", highlightthickness=1, highlightbackground="#e2e8f0")
    order_card.grid(row=3, column=0, sticky="ew")
    order_card.columnconfigure(0, weight=1)
    tk.Label(order_card, text="套餐/订单", bg="#ffffff", fg="#111827", font=("Microsoft YaHei UI", 12, "bold")).grid(
        row=0, column=0, sticky="w", padx=16, pady=(14, 12)
    )
    tk.Frame(order_card, bg="#edf2f7", height=1).grid(row=1, column=0, sticky="ew")
    self.render_member_orders(order_card, status)


def render_member_center_sections(self, root, status, dialog, display, logged_in):
    top = tk.Frame(root, bg="#f5f7fb")
    top.grid(row=1, column=0, sticky="ew", pady=(0, 14))
    top.columnconfigure(0, weight=1)
    top.columnconfigure(1, weight=0)

    account_card = tk.Frame(top, bg="#ffffff", highlightthickness=1, highlightbackground="#e2e8f0")
    account_card.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
    account_card.columnconfigure(1, weight=1)

    quota_card = tk.Frame(top, bg="#ffffff", highlightthickness=1, highlightbackground="#e2e8f0")
    quota_card.grid(row=0, column=1, sticky="nsew")
    quota_card.columnconfigure(0, weight=1)
    quota_card.columnconfigure(1, weight=1)

    render_member_center_account_card(self, account_card, status, display, logged_in)
    render_member_center_quota_card(self, quota_card, status, logged_in, dialog)
    render_member_center_device_card(self, root, status)
    render_member_center_order_card(self, root, status)
