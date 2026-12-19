# -*- coding: utf-8 -*-
"""Member center device and order render helpers."""

from __future__ import annotations

import math
import random
import re
import threading
import time
import tkinter as tk
from datetime import date
from tkinter import messagebox
from urllib.parse import quote

from shuying_app.features.auth.device_binding import extract_device_id, mask_device_id
from shuying_app.ui.components.widgets import OcrPillButton, StyledDropdown

_deps = {}
AUTH_SERVER_URL = ""
LICENSE_CARD_LABELS = ()
REGISTER_ACTIVATION_CODE_PLACEHOLDER = ""
REGISTER_EMAIL_CODE_COOLDOWN_SECONDS = 60
AuthServerError = Exception
DEVICE_UNBIND_ENDPOINTS = (
    ("POST", "/devices/unbind", True),
    ("POST", "/devices/release", True),
    ("DELETE", "/devices/{device_id}", False),
)
DEVICE_UNBIND_UNSUPPORTED_MESSAGE = "授权服务器当前还没有开放客户自助设备解绑接口。请先升级授权服务，新增登录用户可调用的设备解绑接口后再重试。"


def configure_auth_member_center_render_dependencies(**deps):
    global AUTH_SERVER_URL, LICENSE_CARD_LABELS, REGISTER_ACTIVATION_CODE_PLACEHOLDER, REGISTER_EMAIL_CODE_COOLDOWN_SECONDS, AuthServerError
    _deps.update(deps)
    AUTH_SERVER_URL = deps.get("AUTH_SERVER_URL", AUTH_SERVER_URL)
    LICENSE_CARD_LABELS = deps.get("LICENSE_CARD_LABELS", LICENSE_CARD_LABELS)
    REGISTER_ACTIVATION_CODE_PLACEHOLDER = deps.get("REGISTER_ACTIVATION_CODE_PLACEHOLDER", REGISTER_ACTIVATION_CODE_PLACEHOLDER)
    REGISTER_EMAIL_CODE_COOLDOWN_SECONDS = deps.get("REGISTER_EMAIL_CODE_COOLDOWN_SECONDS", REGISTER_EMAIL_CODE_COOLDOWN_SECONDS)
    AuthServerError = deps.get("AuthServerError", AuthServerError)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"auth dialog dependency not configured: {name}")
    return value



def build_license_display(*args, **kwargs):
    return _dep("build_license_display")(*args, **kwargs)


def call_auth_server(*args, **kwargs):
    return _dep("call_auth_server")(*args, **kwargs)


def clear_login_credential_cache(*args, **kwargs):
    return _dep("clear_login_credential_cache")(*args, **kwargs)


def format_auth_server_error_message(*args, **kwargs):
    return _dep("format_auth_server_error_message")(*args, **kwargs)


def get_license_card_label(*args, **kwargs):
    return _dep("get_license_card_label")(*args, **kwargs)


def get_license_card_type_from_label(*args, **kwargs):
    return _dep("get_license_card_type_from_label")(*args, **kwargs)


def is_membership_valid_status(*args, **kwargs):
    return _dep("is_membership_valid_status")(*args, **kwargs)


def load_license_status(*args, **kwargs):
    return _dep("load_license_status")(*args, **kwargs)


def load_login_credential_cache(*args, **kwargs):
    return _dep("load_login_credential_cache")(*args, **kwargs)


def merge_auth_subscription_status(*args, **kwargs):
    return _dep("merge_auth_subscription_status")(*args, **kwargs)


def merge_auth_device_status(*args, **kwargs):
    return _dep("merge_auth_device_status")(*args, **kwargs)


def normalize_license_status(*args, **kwargs):
    return _dep("normalize_license_status")(*args, **kwargs)


def parse_license_expiry(*args, **kwargs):
    return _dep("parse_license_expiry")(*args, **kwargs)


def rounded_rect(*args, **kwargs):
    return _dep("rounded_rect")(*args, **kwargs)


def save_license_status(*args, **kwargs):
    return _dep("save_license_status")(*args, **kwargs)


def save_login_credential_cache(*args, **kwargs):
    return _dep("save_login_credential_cache")(*args, **kwargs)


def _clean_member_order_text(value):
    text = str(value or "").strip()
    if not text or text.lower() in {"none", "null", "nan"}:
        return ""
    if "T" in text:
        return text.split("T", 1)[0]
    return text


def _build_member_current_plan_line(status):
    if not status.get("logged_in"):
        return "请先登录后查看套餐/订单"
    if not status.get("signed"):
        return "当前套餐：未开通"

    plan_name = _clean_member_order_text(status.get("plan_name") or status.get("card_label")) or "已开通套餐"
    parts = [f"当前套餐：{plan_name}"]
    activated_at = _clean_member_order_text(status.get("activated_at"))
    expires_at = _clean_member_order_text(status.get("expires_at"))
    if activated_at:
        parts.append(f"开通：{activated_at}")
    if status.get("lifetime"):
        parts.append("到期：永久")
    elif expires_at:
        parts.append(f"到期：{expires_at}")
    return " · ".join(parts)


def _build_member_order_lines(status):
    lines = [_build_member_current_plan_line(status)]
    orders = status.get("orders") if isinstance(status.get("orders"), list) else []
    if not status.get("logged_in"):
        return lines
    if status.get("orders_syncing"):
        lines.append("订单记录：正在从服务器同步...")
        return lines
    if not status.get("orders_live_synced"):
        error_text = _clean_member_order_text(status.get("orders_sync_error"))
        if error_text:
            lines.append("订单记录：服务器暂未返回历史记录")
        else:
            lines.append("订单记录：正在从服务器同步...")
        return lines
    if not orders:
        lines.append("订单记录：暂无历史订单")
        return lines

    lines.append("订单记录：")
    for item in orders[:4]:
        if isinstance(item, dict):
            title = _clean_member_order_text(
                item.get("title")
                or item.get("plan_name")
                or item.get("plan")
                or item.get("card_label")
                or status.get("plan_name")
            ) or "套餐订单"
            paid_at = _clean_member_order_text(item.get("paid_at") or item.get("created_at") or item.get("activated_at"))
            order_status = _clean_member_order_text(item.get("status") or item.get("state"))
            line_parts = [title]
            if paid_at:
                line_parts.append(paid_at)
            if order_status:
                line_parts.append(order_status)
            lines.append(" · ".join(line_parts))
        else:
            line = _clean_member_order_text(item)
            if line:
                lines.append(line)
    return lines[:6]


def _format_device_state(value) -> str:
    text = str(value or "").strip().lower()
    return {
        "bound": "已绑定",
        "online": "在线",
        "active": "已绑定",
        "offline": "离线",
        "disabled": "已停用",
    }.get(text, str(value or "已绑定").strip() or "已绑定")


def _format_device_time(value) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return text.replace("T", " ").replace("+00:00", "")[:19]


def _call_device_unbind(token: str, device_id: str):
    last_error = ""
    errors = []
    encoded_device_id = quote(str(device_id or "").strip(), safe="")
    for method, path_template, send_body in DEVICE_UNBIND_ENDPOINTS:
        path = path_template.format(device_id=encoded_device_id)
        data = {"device_id": device_id} if send_body else None
        try:
            return call_auth_server(method, path, data=data, token=token, timeout=8)
        except (AuthServerError, OSError) as error:
            last_error = format_auth_server_error_message(error)
            errors.append(last_error)
            continue
    if errors and all(_device_unbind_error_is_endpoint_missing(error) for error in errors):
        raise AuthServerError(DEVICE_UNBIND_UNSUPPORTED_MESSAGE)
    detail = f"\n\n最后返回：{last_error}" if last_error else ""
    raise AuthServerError(f"授权服务器暂未开放设备解绑接口，请先升级授权服务。{detail}")


def _device_unbind_error_is_endpoint_missing(error) -> bool:
    text = str(error or "").strip().lower()
    return bool(
        text
        and (
            "没有找到对应内容" in text
            or "not found" in text
            or "404" in text
            or "no route" in text
        )
    )


class AuthMemberCenterRenderMixin:
    def unbind_member_device(self, device_id, device_name="", is_current=False, button=None):
        status = normalize_license_status(load_license_status())
        token = status.get("access_token")
        device_id = str(device_id or "").strip()
        device_name = str(device_name or "").strip() or "该设备"
        if not status.get("logged_in") or not token:
            messagebox.showinfo("设备解绑", "请先登录账号后再解绑设备。")
            return
        if not device_id:
            messagebox.showinfo("设备解绑", "这台设备没有机器码记录，无法解绑。")
            return
        confirm_text = f"确定解绑「{device_name}」吗？"
        if is_current:
            confirm_text += "\n\n这是当前电脑，解绑后本机将暂时失去授权。"
        if not messagebox.askyesno("设备解绑", confirm_text):
            return

        if button and button.winfo_exists():
            button.configure(state=tk.DISABLED, text="解绑中")

        def worker():
            error = ""
            refreshed_status = None
            try:
                _call_device_unbind(token, device_id)
                list_payload = call_auth_server("GET", "/devices/list", token=token, timeout=8)
                refreshed_status = merge_auth_device_status(status, bind_payload={}, list_payload=list_payload)
            except (AuthServerError, OSError) as caught:
                error = format_auth_server_error_message(caught)
            try:
                self.after(0, lambda: self.finish_member_device_unbind(refreshed_status, error, button))
            except (RuntimeError, tk.TclError):
                pass

        threading.Thread(target=worker, daemon=True).start()

    def finish_member_device_unbind(self, refreshed_status, error="", button=None):
        if button and button.winfo_exists():
            button.configure(state=tk.NORMAL, text="解绑")
        if error:
            messagebox.showerror("设备解绑失败", error)
            return
        try:
            self.license_status = save_license_status(refreshed_status or load_license_status())
        except OSError as save_error:
            messagebox.showerror("设备解绑失败", f"本地授权状态保存失败：\n{save_error}")
            return
        self.update_license_status_ui(enforce_lock=True)
        messagebox.showinfo("设备解绑", "设备已解绑。")

    def render_member_devices(self, parent, status):
        if not status.get("logged_in"):
            empty = tk.Frame(parent, bg="#fbfcfe", highlightthickness=1, highlightbackground="#e7edf5")
            empty.grid(row=3, column=0, sticky="ew", padx=16, pady=(0, 14), ipady=12)
            tk.Label(empty, text="请先登录", bg="#fbfcfe", fg="#94a3b8", font=("Microsoft YaHei UI", 10), anchor="w").pack(
                fill=tk.X, padx=14
            )
            return

        devices = status.get("devices") or []
        current_device_id = str(status.get("device_id") or "").strip()
        if not devices:
            empty = tk.Frame(parent, bg="#fbfcfe", highlightthickness=1, highlightbackground="#e7edf5")
            empty.grid(row=3, column=0, sticky="ew", padx=16, pady=(0, 14), ipady=12)
            empty_text = "本机机器码尚未绑定" if status.get("device_error") else "暂无绑定设备"
            tk.Label(empty, text=empty_text, bg="#fbfcfe", fg="#94a3b8", font=("Microsoft YaHei UI", 10), anchor="w").pack(
                fill=tk.X, padx=14
            )
            return

        list_box = tk.Frame(parent, bg="#fbfcfe", highlightthickness=1, highlightbackground="#e7edf5")
        list_box.grid(row=3, column=0, sticky="ew", padx=16, pady=(0, 14))
        list_box.columnconfigure(0, weight=1)
        for index, item in enumerate(devices):
            if isinstance(item, dict):
                name = str(item.get("name") or item.get("device_name") or "未命名设备")
                state = str(item.get("status") or item.get("state") or "离线")
                last_seen = str(item.get("last_seen") or item.get("last_seen_at") or item.get("last_active") or "")
                item_device_id = extract_device_id(item)
            else:
                name = str(item)
                state = "离线"
                last_seen = ""
                item_device_id = ""
            is_current = bool(item_device_id and item_device_id == current_device_id)
            row = tk.Frame(list_box, bg="#fbfcfe")
            row.grid(row=index, column=0, sticky="ew", padx=14, pady=(10 if index == 0 else 0, 10))
            row.columnconfigure(0, weight=1)
            tk.Label(row, text=name, bg="#fbfcfe", fg="#0f172a", font=("Microsoft YaHei UI", 10, "bold"), anchor="w").grid(row=0, column=0, sticky="w")
            if is_current:
                tk.Label(
                    row,
                    text="当前设备",
                    bg="#fef3c7",
                    fg="#a16207",
                    font=("Microsoft YaHei UI", 9, "bold"),
                    padx=10,
                    pady=3,
                ).grid(row=0, column=1, sticky="e", padx=(12, 0))
            if item_device_id:
                unbind_button = tk.Button(
                    row,
                    text="解绑",
                    bd=0,
                    bg="#fee2e2",
                    fg="#b91c1c",
                    activebackground="#fecaca",
                    activeforeground="#991b1b",
                    cursor="hand2",
                    font=("Microsoft YaHei UI", 9, "bold"),
                    padx=12,
                    pady=4,
                )
                unbind_button.configure(
                    command=lambda device_id=item_device_id, device_name=name, current=is_current, btn=unbind_button: self.unbind_member_device(
                        device_id,
                        device_name=device_name,
                        is_current=current,
                        button=btn,
                    )
                )
                unbind_button.grid(row=0, column=2, sticky="e", padx=(10, 0))
            meta_parts = [_format_device_state(state), f"机器码 {mask_device_id(item_device_id)}"]
            formatted_last_seen = _format_device_time(last_seen)
            if formatted_last_seen:
                meta_parts.append(f"最近使用 {formatted_last_seen}")
            tk.Label(
                row,
                text=" · ".join(meta_parts),
                bg="#fbfcfe",
                fg="#64748b",
                font=("Microsoft YaHei UI", 9),
                anchor="w",
            ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 0))

    def render_member_orders(self, parent, status):
        text = "\n".join(_build_member_order_lines(status))
        box = tk.Frame(parent, bg="#fbfcfe", highlightthickness=1, highlightbackground="#e7edf5")
        box.grid(row=2, column=0, sticky="ew", padx=16, pady=(14, 16), ipady=12)
        tk.Label(box, text=text, bg="#fbfcfe", fg="#64748b", font=("Microsoft YaHei UI", 10), anchor="w", justify=tk.LEFT).pack(
            fill=tk.X, padx=14
        )
