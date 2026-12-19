# -*- coding: utf-8 -*-
"""Brand, avatar, navigation, and sidebar widgets."""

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

_lazy_pinyin = None
_lazy_pinyin_loaded = False


def get_lazy_pinyin(load=True):
    global _lazy_pinyin, _lazy_pinyin_loaded
    if not load and not _lazy_pinyin_loaded:
        return None
    if _lazy_pinyin_loaded:
        return _lazy_pinyin
    _lazy_pinyin_loaded = True
    try:
        from pypinyin import lazy_pinyin as converter
    except Exception:
        converter = None
    _lazy_pinyin = converter
    return _lazy_pinyin


def build_stamp_identity(username):
    compact = "".join(char for char in str(username or "").strip() if not char.isspace())
    compact = compact or "稳"
    visible = compact[:2]
    converter = get_lazy_pinyin(load=False)
    if converter is not None:
        syllables = [str(item or "").strip().upper() for item in converter(visible)]
        subtitle = " ".join(item for item in syllables[:2] if item) or visible.upper()
    else:
        subtitle = visible.upper()
    return visible[:1], subtitle


class BrandLogo(tk.Canvas):
    def __init__(self, parent, colors):
        super().__init__(parent, width=36, height=36, bg=colors["sidebar"], highlightthickness=0)
        self.logo_image = get_brand_icon_image(36)
        if self.logo_image is not None:
            self.create_image(18, 18, image=self.logo_image)
            return
        rounded_rect(self, 4, 4, 32, 32, 9, blend(colors["blue"], colors["cyan"], 0.55), None)
        rounded_rect(self, 7, 7, 29, 29, 7, "#118ce7", None)
        self.create_image(18, 18, image=get_icon("grid", "white", 20))

class AvatarIcon(tk.Canvas):
    def __init__(self, parent, colors, command=None):
        super().__init__(parent, width=38, height=38, bg="#06111d", highlightthickness=0, cursor="hand2")
        self.colors = colors
        self.command = command
        self.hover = False
        self.pulse = 0
        self.running = True
        self.bind("<Destroy>", self._destroyed)
        self.bind("<Button-1>", self._clicked)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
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

    def _clicked(self, _event=None):
        if callable(self.command):
            self.command()

    def _enter(self, _event=None):
        self.hover = True
        self.draw()

    def _leave(self, _event=None):
        self.hover = False
        self.draw()

    def draw(self):
        self.delete("all")
        fill = "#203653" if self.hover else "#1b2940"
        outline = "#5e8fc0" if self.hover else "#38506f"
        self.create_oval(3, 3, 35, 35, fill=fill, outline=outline, width=1)
        self.create_image(19, 18, image=get_icon("user", "white" if self.hover else "muted", 22))
        draw_breathing_dot(self, 32, 32, self.pulse, "#2af0a2", "#27e39a", min_glow=12, max_glow=18, min_dot=4.8, max_dot=5.8)

class Stamp(tk.Canvas):
    def __init__(self, parent, colors, text="稳"):
        super().__init__(parent, width=112, height=112, bg="#0c1a2b", highlightthickness=0)
        self.colors = colors
        self.text, self.subtitle = build_stamp_identity(text)
        self.angle = 0
        self.pulse = 0
        self.running = True
        self.bind("<Destroy>", self._destroyed)
        self.draw()
        self.after(40, self.animate)

    @staticmethod
    def normalize_text(text):
        return build_stamp_identity(text)[0]

    def set_text(self, text):
        self.text, self.subtitle = build_stamp_identity(text)
        self.draw()

    def _destroyed(self, _event=None):
        self.running = False

    def animate(self):
        if not self.running:
            return
        self.angle = (self.angle + 1) % 360
        self.pulse = (self.pulse + 1) % 80
        self.draw()
        self.after(70, self.animate)

    def draw(self):
        self.delete("all")
        pulse_value = (math.sin(self.pulse / 80 * math.tau) + 1) / 2
        glow = int(24 + pulse_value * 24)
        self.create_oval(18 - glow / 8, 18 - glow / 8, 94 + glow / 8, 94 + glow / 8, outline="#3d3317", width=1)
        self.create_oval(22, 22, 90, 90, fill="#111c25", outline="#493914", width=1)

        center_x = 56
        center_y = 56
        radius = 49
        for index in range(28):
            angle = math.radians(self.angle + index * (360 / 28))
            dot_r = 1.3 if index % 2 else 1.9
            x = center_x + math.cos(angle) * radius
            y = center_y + math.sin(angle) * radius
            color = "#f1bc24" if index % 2 == 0 else "#7a5a16"
            self.create_oval(x - dot_r, y - dot_r, x + dot_r, y + dot_r, fill=color, outline="")

        for index in range(8):
            angle = math.radians(-self.angle * 0.7 + index * 45)
            x1 = center_x + math.cos(angle) * 37
            y1 = center_y + math.sin(angle) * 37
            x2 = center_x + math.cos(angle) * 41
            y2 = center_y + math.sin(angle) * 41
            self.create_line(x1, y1, x2, y2, fill="#6b5118", width=1)

        main_y = 56 if not self.subtitle else 51
        self.create_text(56, main_y, text=self.text or "稳", fill=self.colors["gold"], font=("Microsoft YaHei UI", 28, "bold"))
        if self.subtitle:
            subtitle_size = 8 if len(self.subtitle) <= 9 else 7 if len(self.subtitle) <= 12 else 6
            self.create_text(56, 78, text=self.subtitle, fill="#8a6d22", font=("Consolas", subtitle_size, "bold"))

class NavCard(tk.Canvas):
    def __init__(self, parent, colors, title, subtitle, accent, icon, command, active=False, variant="tool", width=222):
        self.variant = variant
        self.card_width = width
        self.card_height = 58 if variant == "source" else 44
        parent_bg = parent.cget("bg") if hasattr(parent, "cget") else colors["sidebar"]
        super().__init__(parent, width=self.card_width, height=self.card_height, bg=parent_bg, highlightthickness=0, cursor="hand2")
        self.colors = colors
        self.title = title
        self.subtitle = subtitle
        self.accent = accent
        self.accent_name = color_asset_name(accent)
        self.icon = icon
        self.command = command
        self.active = active
        self.hover = False
        self.bind("<Button-1>", self._clicked)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.draw()

    def _clicked(self, _event=None):
        self.command()

    def _enter(self, _event=None):
        self.hover = True
        self.draw()

    def _leave(self, _event=None):
        self.hover = False
        self.draw()

    def set_active(self, active):
        self.active = active
        self.draw()

    def draw(self):
        self.delete("all")
        if self.variant == "source":
            self._draw_source()
        else:
            self._draw_tool()

    def _draw_source(self):
        width = max(self.winfo_width(), self.card_width)
        if self.active:
            rounded_gradient_rect(self, 0, 2, width - 1, 56, 16, "#303843", "#262d37")
            rounded_rect(self, 0, 15, 5, 43, 2, self.accent, None)
            rounded_rect(self, 20, 13, 48, 41, 8, blend(self.accent, "#ffffff", 0.08), None)
            self.create_image(34, 27, image=get_icon(self.icon, "white", 20))
            meta_color = self.accent
            title_color = "#ffffff"
            text_x = 60
        elif self.hover:
            rounded_gradient_rect(self, 0, 2, width - 1, 56, 16, "#202b38", "#17202b")
            self.create_image(34, 27, image=get_icon(self.icon, "white", 20))
            meta_color = "#8f9bad"
            title_color = "#ffffff"
            text_x = 60
        else:
            self.create_image(34, 25, image=get_icon(self.icon, "muted", 20))
            meta_color = "#6d798c"
            title_color = "#d3dce8"
            text_x = 60

        self.create_text(text_x, 19, text=self.subtitle.upper(), anchor="w", fill=meta_color, font=("Consolas", 8, "bold"))
        self.create_text(text_x, 35, text=self.title, anchor="w", fill=title_color, font=("Microsoft YaHei UI", 10, "bold"))

    def _draw_tool(self):
        width = max(self.winfo_width(), self.card_width)
        selected = self.active or self.hover
        left_bg = blend("#101823", self.accent, 0.50 if selected else 0.22)
        right_bg = blend("#101823", self.accent, 0.28 if selected else 0.12)
        outline = blend("#24364b", self.accent, 0.68 if selected else 0.52)
        title_color = "#ffffff" if selected else blend(self.accent, "#ffffff", 0.10)
        rounded_gradient_rect(self, 0, 0, width - 1, 43, 10, left_bg, right_bg, outline, 1)
        self.create_image(28, 22, image=get_icon(self.icon, "white" if selected else self.accent_name, 20))
        self.create_text(64, 22, text=self.title, anchor="w", fill=title_color, font=("Microsoft YaHei UI", 10, "bold"))

class SidebarGroup(tk.Canvas):
    def __init__(self, parent, colors, height, width=222):
        super().__init__(parent, width=width, height=height, bg=colors["sidebar"], highlightthickness=0)
        self.colors = colors
        self.panel_bg = "#101823"
        self.outline = "#1d2a3c"
        self.content = tk.Frame(self, bg=self.panel_bg)
        self.content.columnconfigure(0, weight=1)
        self.pad = 6
        self.window = self.create_window(self.pad, self.pad, anchor="nw", window=self.content)
        self.bind("<Configure>", self._draw)

    def _draw(self, _event=None):
        self.delete("panel")
        width = max(self.winfo_width(), 20)
        height = max(self.winfo_height(), 20)
        items = rounded_rect(self, 0, 0, width - 1, height - 1, 13, self.panel_bg, self.outline, 1)
        for item in items:
            self.addtag_withtag("panel", item)
            self.tag_lower(item, self.window)
        self.tag_lower("panel", self.window)
        pad = self.pad
        self.coords(self.window, pad, pad)
        self.itemconfigure(self.window, width=max(width - pad * 2, 1), height=max(height - pad * 2, 1))
