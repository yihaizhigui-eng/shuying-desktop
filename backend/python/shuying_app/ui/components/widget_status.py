# -*- coding: utf-8 -*-
"""Status, flow, and panel widgets."""

from __future__ import annotations

import math
import tkinter as tk

from shuying_app.ui.components.widget_runtime import (
    DIALOGUE_MODEL_PLACEHOLDER,
    blend,
    build_license_display,
    color_asset_name,
    draw_breathing_dot,
    draw_icon,
    get_brand_icon_image,
    get_icon,
    hex_to_rgb,
    make_soft_glow,
    png_chunk,
    rgb_to_hex,
    rounded_gradient_rect,
    rounded_rect,
)


class TopFlowItem(tk.Canvas):
    def __init__(self, parent, colors, step, label, has_line=True):
        super().__init__(parent, width=126, height=56, bg="#06111d", highlightthickness=0)
        self.colors = colors
        self.step = step
        self.label = label
        self.has_line = has_line
        self.active = False
        self.compact = False
        self.draw()

    def set_active(self, active):
        self.active = active
        self.draw()

    def set_compact(self, compact):
        self.compact = compact
        self.configure(width=106 if compact else 126)
        self.draw()

    def draw(self):
        self.delete("all")
        width = 106 if self.compact else 126
        if self.active:
            rounded_rect(self, 0, 10, width - 8, 46, 4, "#0b1d31", "#1c9cef", 1)
        number_color = self.colors["cyan"] if self.active else "#3d526a"
        text_color = self.colors["text"] if self.active else "#587089"
        font_size = 9 if self.compact else 10
        text_offset = 10 if self.active else 0
        self.create_text(
            text_offset,
            28,
            text=f"{self.step:02d}",
            anchor="w",
            fill=number_color,
            font=("Consolas", font_size, "bold"),
        )
        self.create_text(
            26 + text_offset,
            28,
            text=self.label,
            anchor="w",
            fill=text_color,
            font=("Microsoft YaHei UI", font_size, "bold"),
        )
        if self.has_line and not self.compact:
            self.create_line(104, 28, 126, 28, fill="#1b2a3c", width=1)

class RemainingDaysPill(tk.Canvas):
    def __init__(self, parent, colors, license_display=None, days=None):
        super().__init__(parent, width=124, height=30, bg="#06111d", highlightthickness=0)
        self.colors = colors
        if license_display is None and days is not None:
            license_display = {"state": "active", "label": f"剩余 {days} 天", "compact_label": f"{days} 天"}
        self.license_display = license_display or build_license_display({})
        self.compact = False
        self.pulse = 0
        self.running = True
        self.bind("<Destroy>", self._destroyed)
        self.configure(width=self._pill_width())
        self.draw()
        self.after(90, self.animate)

    def _destroyed(self, _event=None):
        self.running = False

    def animate(self):
        if not self.running:
            return
        self.pulse = (self.pulse + 1) % 72
        self.draw()
        self.after(90, self.animate)

    def set_compact(self, compact):
        self.compact = compact
        self.configure(width=self._pill_width())
        self.draw()

    def set_license_display(self, license_display):
        self.license_display = license_display or build_license_display({})
        self.configure(width=self._pill_width())
        self.draw()

    def _pill_width(self):
        if self.compact:
            return 82
        text = self.license_display.get("label", "未签约")
        text_units = sum(2 if ord(char) > 127 else 1 for char in text)
        return max(98, min(142, 42 + text_units * 5))

    def _palette(self):
        state = self.license_display.get("state", "unsigned")
        palettes = {
            "active": ("#0d302d", "#1a756d", "#35f0be"),
            "lifetime": ("#0d302d", "#1a756d", "#35f0be"),
            "signed": ("#102a3d", "#245d86", "#7fc8ff"),
            "warning": ("#34290a", "#8b6f1b", "#ffd863"),
            "expired": ("#351520", "#8e3047", "#ff6b8a"),
            "unsigned": ("#172034", "#33445f", "#8da0b7"),
        }
        return palettes.get(state, palettes["unsigned"])

    def draw(self):
        self.delete("all")
        width = self._pill_width()
        fill, outline, accent = self._palette()
        rounded_rect(self, 0, 0, width - 1, 29, 7, fill, outline, 1)
        draw_breathing_dot(self, 17.5, 15.5, self.pulse, accent, accent, min_glow=12, max_glow=17, min_dot=4.7, max_dot=5.7)
        text_key = "compact_label" if self.compact else "label"
        text = self.license_display.get(text_key) or self.license_display.get("label", "未签约")
        self.create_text(
            30,
            15,
            text=text,
            anchor="w",
            fill=accent,
            font=("Microsoft YaHei UI", 9, "bold"),
        )

class StepLineBadge(tk.Canvas):
    def __init__(self, parent, colors, text):
        super().__init__(parent, width=154, height=28, bg=colors["app"], highlightthickness=0)
        self.colors = colors
        self.text = text
        self.draw()

    def draw(self):
        rounded_rect(self, 0, 2, 100, 26, 4, "#071321", "#31506e", 1)
        self.create_text(
            50,
            14,
            text=self.text,
            fill="#9facbe",
            font=("Consolas", 10, "bold"),
        )
        self.create_line(112, 14, 154, 14, fill="#31506e", width=1)

class StatusPill(tk.Canvas):
    def __init__(self, parent, colors, bg, text="系统就绪"):
        super().__init__(parent, width=86, height=26, bg=bg, highlightthickness=0)
        self.colors = colors
        self.text = text
        self.pulse = 0
        self.running = True
        self.bind("<Destroy>", self._destroyed)
        self.draw()

        self.after(90, self.animate)

    def _destroyed(self, _event=None):
        self.running = False

    def animate(self):
        if not self.running:
            return
        self.pulse = (self.pulse + 1) % 72
        self.draw()
        self.after(90, self.animate)

    def draw(self):
        self.delete("all")
        rounded_rect(self, 0, 1, 86, 25, 12, "#073044", "#145f79", 1)
        draw_breathing_dot(self, 16.5, 13.5, self.pulse, "#67f6ff", "#67f6ff", min_glow=12, max_glow=17, min_dot=4.8, max_dot=5.8)
        self.create_text(
            31,
            13,
            text=self.text,
            anchor="w",
            fill="#67f6ff",
            font=("Microsoft YaHei UI", 8, "bold"),
        )

class RoundedPanel(tk.Canvas):
    def __init__(self, parent, colors, bg, outline, radius=18, height=120, canvas_bg=None):
        super().__init__(parent, height=height, bg=canvas_bg or colors["app"], highlightthickness=0)
        self.colors = colors
        self.panel_bg = bg
        self.outline = outline
        self.radius = radius
        self.safe_pad = max(8, min(14, radius // 2))
        self.content = tk.Frame(self, bg=bg)
        self.window = self.create_window(0, 0, anchor="nw", window=self.content)
        self.bind("<Configure>", self._draw)

    def set_outline(self, outline):
        self.outline = outline
        self._draw()

    def _draw(self, _event=None):
        self.delete("panel")
        width = max(self.winfo_width(), 10)
        height = max(self.winfo_height(), 10)
        items = rounded_rect(self, 0, 0, width - 1, height - 1, self.radius, self.panel_bg, self.outline, 1)
        for item in items:
            self.addtag_withtag("panel", item)
            self.tag_lower(item, self.window)
        pad = self.safe_pad
        self.coords(self.window, pad, pad)
        self.itemconfigure(self.window, width=max(width - pad * 2, 1), height=max(height - pad * 2, 1))
