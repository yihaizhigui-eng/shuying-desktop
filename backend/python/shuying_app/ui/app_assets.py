# -*- coding: utf-8 -*-
"""Window icons and lightweight drawing asset helpers."""

from __future__ import annotations

import ctypes
import os
import tkinter as tk

from shuying_app.app.app_config import APP_ICON_ICO, APP_ICON_PNG, APP_USER_MODEL_ID, ICON_DIR
from shuying_app.ui.components import drawing as modular_ui_drawing

ICON_CACHE = {}
BRAND_ICON_IMAGE_CACHE = {}
APP_ICON_IMAGE = None
SOFT_DOT_CACHE = {}


def _empty_icon_image(size):
    """Return a safe transparent placeholder when a packaged icon is missing."""

    dimension = max(1, int(size or 1))
    return tk.PhotoImage(width=dimension, height=dimension)


def configure_windows_taskbar_identity():
    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass


def apply_app_icon(window):
    global APP_ICON_IMAGE
    if os.name == "nt" and APP_ICON_ICO.exists():
        try:
            window.iconbitmap(default=str(APP_ICON_ICO))
        except tk.TclError:
            try:
                window.iconbitmap(str(APP_ICON_ICO))
            except tk.TclError:
                pass
    if APP_ICON_PNG.exists():
        try:
            APP_ICON_IMAGE = tk.PhotoImage(file=str(APP_ICON_PNG))
            window.iconphoto(True, APP_ICON_IMAGE)
        except tk.TclError:
            pass


def get_brand_icon_image(size=36):
    key = int(size)
    if key in BRAND_ICON_IMAGE_CACHE:
        return BRAND_ICON_IMAGE_CACHE[key]
    if not APP_ICON_PNG.exists():
        return None
    try:
        image = tk.PhotoImage(file=str(APP_ICON_PNG))
        max_dimension = max(image.width(), image.height())
        if max_dimension > key:
            factor = max(1, round(max_dimension / key))
            image = image.subsample(factor, factor)
    except tk.TclError:
        return None
    BRAND_ICON_IMAGE_CACHE[key] = image
    return image


def get_icon(name, color_name="white", size=22):
    key = (name, color_name, size)
    if key not in ICON_CACHE:
        candidates = [
            ICON_DIR / f"{name}-{color_name}-{size}.png",
            ICON_DIR / f"{name}-white-{size}.png",
        ]
        image = None
        seen = set()
        for path in candidates:
            path_key = str(path).casefold()
            if path_key in seen or not path.exists():
                continue
            seen.add(path_key)
            try:
                image = tk.PhotoImage(file=str(path))
                break
            except (OSError, tk.TclError):
                continue
        ICON_CACHE[key] = image if image is not None else _empty_icon_image(size)
    return ICON_CACHE[key]


def color_asset_name(color):
    return modular_ui_drawing.color_asset_name(color)


def hex_to_rgb(color):
    return modular_ui_drawing.hex_to_rgb(color)


def rgb_to_hex(rgb):
    return modular_ui_drawing.rgb_to_hex(rgb)


def blend(color, other="#ffffff", amount=0.18):
    return modular_ui_drawing.blend(color, other, amount)


def png_chunk(kind, data):
    return modular_ui_drawing.png_chunk(kind, data)


def make_soft_glow(color, size, opacity):
    return modular_ui_drawing.make_soft_glow(color, size, opacity, SOFT_DOT_CACHE)


def draw_breathing_dot(canvas, x, y, pulse, glow_color, dot_color, dot_outline="", min_glow=13, max_glow=20, min_dot=4.8, max_dot=6.0):
    return modular_ui_drawing.draw_breathing_dot(
        canvas,
        x,
        y,
        pulse,
        glow_color,
        dot_color,
        make_soft_glow,
        dot_outline=dot_outline,
        min_glow=min_glow,
        max_glow=max_glow,
        min_dot=min_dot,
        max_dot=max_dot,
    )


def rounded_rect(canvas, x1, y1, x2, y2, radius, fill, outline=None, width=1):
    return modular_ui_drawing.rounded_rect(canvas, x1, y1, x2, y2, radius, fill, outline, width)


def rounded_gradient_rect(canvas, x1, y1, x2, y2, radius, left_color, right_color, outline=None, width=1):
    return modular_ui_drawing.rounded_gradient_rect(canvas, x1, y1, x2, y2, radius, left_color, right_color, outline, width)


def draw_icon(canvas, icon, x, y, size, color, width=2):
    return modular_ui_drawing.draw_icon(canvas, icon, x, y, size, color, width)
