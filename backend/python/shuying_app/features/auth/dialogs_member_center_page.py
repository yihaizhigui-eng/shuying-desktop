# -*- coding: utf-8 -*-
"""Member center dialog page construction."""

from __future__ import annotations

import tkinter as tk

from shuying_app.features.auth.dialogs_member_center_cards import render_member_center_sections
from shuying_app.ui.components.widgets import OcrPillButton

_deps = {}
AUTH_SERVER_URL = ""
LICENSE_CARD_LABELS = ()
REGISTER_ACTIVATION_CODE_PLACEHOLDER = ""
REGISTER_EMAIL_CODE_COOLDOWN_SECONDS = 60
AuthServerError = Exception


def configure_auth_member_center_page_dependencies(**deps):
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


class AuthMemberCenterPageMixin:
    def open_member_center(self):
        self.license_status = normalize_license_status(load_license_status())
        status = normalize_license_status(self.license_status)

        if self.member_center_dialog and self.member_center_dialog.winfo_exists():
            self.member_center_order_refresh_requested = True
            self.request_license_status_refresh(force=True)
            self.member_center_dialog.lift()
            self.member_center_dialog.focus_force()
            return

        dialog = tk.Toplevel(self)
        dialog.title("会员中心")
        dialog.configure(bg="#f5f7fb")
        dialog.resizable(False, False)
        self.center_dialog(dialog, 1040, 680)
        self.member_center_dialog = dialog

        def close_dialog():
            self.member_center_dialog = None
            self.member_center_content_frame = None
            self.member_center_bind_mousewheel_tree = None
            self.member_center_sync_scrollregion = None
            dialog.destroy()

        self.install_window_manager_app_close(dialog, close_dialog)

        root = tk.Frame(dialog, bg="#f5f7fb")
        root.pack(fill=tk.BOTH, expand=True, padx=16, pady=14)
        root.rowconfigure(1, weight=1)
        root.columnconfigure(0, weight=1)

        head = tk.Frame(root, bg="#ffffff", highlightthickness=1, highlightbackground="#e8edf4")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        head.columnconfigure(0, weight=1)
        tk.Label(head, text="账号与会员", bg="#ffffff", fg="#111827", font=("Microsoft YaHei UI", 13, "bold")).grid(
            row=0, column=0, sticky="w", padx=16, pady=16
        )
        OcrPillButton(head, "关闭", close_dialog, "#64748b", "#475569", width=74).grid(row=0, column=1, padx=16)

        display = build_license_display(status)
        logged_in = bool(status.get("logged_in"))
        if logged_in and status.get("access_token") and not status.get("orders_live_synced"):
            status = dict(status)
            status["orders_syncing"] = True
            status["orders_sync_error"] = ""

        scroll_shell = tk.Frame(root, bg="#f5f7fb")
        scroll_shell.grid(row=1, column=0, sticky="nsew")
        scroll_shell.rowconfigure(0, weight=1)
        scroll_shell.columnconfigure(0, weight=1)

        content_canvas = tk.Canvas(scroll_shell, bg="#f5f7fb", highlightthickness=0, bd=0, yscrollincrement=28)
        content_canvas.grid(row=0, column=0, sticky="nsew")
        thumb_canvas = tk.Canvas(
            scroll_shell,
            width=8,
            bg="#f5f7fb",
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        thumb_canvas.grid(row=0, column=1, sticky="ns", padx=(4, 0))

        content = tk.Frame(content_canvas, bg="#f5f7fb")
        content.columnconfigure(0, weight=1)
        content_window = content_canvas.create_window(0, 0, anchor="nw", window=content)
        scroll_state = {"first": 0.0, "last": 1.0, "drag_offset": 0}

        def get_thumb_geometry():
            height = max(thumb_canvas.winfo_height(), 1)
            track_top = 8
            track_height = max(height - track_top * 2, 1)
            first, last = content_canvas.yview()
            first = max(0.0, min(float(first), 1.0))
            last = max(first, min(float(last), 1.0))
            visible = max(last - first, 0.03)
            thumb_h = max(int(track_height * visible), 44)
            thumb_h = min(thumb_h, track_height)
            if thumb_h >= track_height:
                y1 = track_top
            else:
                y1 = track_top + int(first / max(1.0 - visible, 0.001) * (track_height - thumb_h))
            y1 = max(track_top, min(y1, track_top + track_height - thumb_h))
            return y1, y1 + thumb_h, thumb_h, track_top, track_height, visible

        def draw_thumb(*_args):
            thumb_canvas.delete("all")
            first, last = content_canvas.yview()
            scroll_state["first"] = float(first)
            scroll_state["last"] = float(last)
            if float(last) - float(first) >= 0.999:
                return
            width = max(thumb_canvas.winfo_width(), 8)
            y1, y2, _thumb_h, _track_top, _track_height, _visible = get_thumb_geometry()
            rounded_rect(thumb_canvas, width - 5, y1, width - 1, y2, 3, "#94a3b8", None)

        def sync_scrollregion(_event=None):
            content_canvas.configure(scrollregion=content_canvas.bbox("all"))
            draw_thumb()

        def sync_content_width(event):
            content_canvas.itemconfigure(content_window, width=max(event.width, 1))
            draw_thumb()

        def scroll_by_units(units):
            first, last = content_canvas.yview()
            if last - first >= 0.999:
                return "break"
            content_canvas.yview_scroll(units, "units")
            draw_thumb()
            return "break"

        def on_mousewheel(event):
            if getattr(event, "num", None) == 4:
                return scroll_by_units(-3)
            if getattr(event, "num", None) == 5:
                return scroll_by_units(3)
            delta = getattr(event, "delta", 0)
            if not delta:
                return "break"
            return scroll_by_units(-3 if delta > 0 else 3)

        def move_thumb(thumb_top):
            _y1, _y2, thumb_h, track_top, track_height, visible = get_thumb_geometry()
            travel = max(track_height - thumb_h, 1)
            fraction = max(0.0, min((thumb_top - track_top) / travel, 1.0)) * max(1.0 - visible, 0.0)
            content_canvas.yview_moveto(fraction)
            draw_thumb()

        def on_thumb_click(event):
            y1, y2, thumb_h, _track_top, _track_height, _visible = get_thumb_geometry()
            if y1 <= event.y <= y2:
                scroll_state["drag_offset"] = max(0, min(event.y - y1, thumb_h))
            else:
                scroll_state["drag_offset"] = thumb_h // 2
            move_thumb(event.y - scroll_state["drag_offset"])
            return "break"

        def on_thumb_drag(event):
            move_thumb(event.y - scroll_state.get("drag_offset", 0))
            return "break"

        def bind_mousewheel_tree(widget):
            widget.bind("<MouseWheel>", on_mousewheel)
            widget.bind("<Button-4>", on_mousewheel)
            widget.bind("<Button-5>", on_mousewheel)
            for child in widget.winfo_children():
                bind_mousewheel_tree(child)

        content.bind("<Configure>", sync_scrollregion)
        content_canvas.bind("<Configure>", sync_content_width)
        content_canvas.bind("<MouseWheel>", on_mousewheel)
        content_canvas.bind("<Button-4>", on_mousewheel)
        content_canvas.bind("<Button-5>", on_mousewheel)
        thumb_canvas.bind("<Configure>", lambda _event: draw_thumb())
        thumb_canvas.bind("<Button-1>", on_thumb_click)
        thumb_canvas.bind("<B1-Motion>", on_thumb_drag)
        thumb_canvas.bind("<MouseWheel>", on_mousewheel)
        thumb_canvas.bind("<Button-4>", on_mousewheel)
        thumb_canvas.bind("<Button-5>", on_mousewheel)

        self.member_center_content_frame = content
        self.member_center_bind_mousewheel_tree = bind_mousewheel_tree
        self.member_center_sync_scrollregion = sync_scrollregion
        render_member_center_sections(self, content, status, dialog, display, logged_in)
        bind_mousewheel_tree(content)
        dialog.after_idle(sync_scrollregion)
        self.member_center_order_refresh_requested = True
        self.request_license_status_refresh(force=True)

    def refresh_member_center_view(self):
        dialog = getattr(self, "member_center_dialog", None)
        content = getattr(self, "member_center_content_frame", None)
        if not dialog or not content:
            return
        try:
            if not dialog.winfo_exists() or not content.winfo_exists():
                return
        except tk.TclError:
            return

        status = normalize_license_status(getattr(self, "license_status", None) or load_license_status())
        display = build_license_display(status)
        logged_in = bool(status.get("logged_in"))
        try:
            for child in content.winfo_children():
                child.destroy()
            render_member_center_sections(self, content, status, dialog, display, logged_in)
            binder = getattr(self, "member_center_bind_mousewheel_tree", None)
            if callable(binder):
                binder(content)
            sync_scrollregion = getattr(self, "member_center_sync_scrollregion", None)
            if callable(sync_scrollregion):
                dialog.after_idle(sync_scrollregion)
        except tk.TclError:
            return
