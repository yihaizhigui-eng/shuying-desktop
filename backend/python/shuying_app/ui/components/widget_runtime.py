# -*- coding: utf-8 -*-
"""Shared runtime helpers for reusable Tk canvas widgets."""

from __future__ import annotations

import math
import tkinter as tk

from . import drawing as modular_ui_drawing

DIALOGUE_MODEL_PLACEHOLDER = "自动"
_get_icon = None
_get_brand_icon_image = None
_build_license_display = None
_SOFT_DOT_CACHE = {}


def configure_widget_dependencies(
    *,
    get_icon_func=None,
    get_brand_icon_image_func=None,
    build_license_display_func=None,
    dialogue_model_placeholder=None,
):
    global DIALOGUE_MODEL_PLACEHOLDER, _get_icon, _get_brand_icon_image, _build_license_display
    if dialogue_model_placeholder is not None:
        DIALOGUE_MODEL_PLACEHOLDER = dialogue_model_placeholder
    if get_icon_func is not None:
        _get_icon = get_icon_func
    if get_brand_icon_image_func is not None:
        _get_brand_icon_image = get_brand_icon_image_func
    if build_license_display_func is not None:
        _build_license_display = build_license_display_func


def get_icon(name, color_name="white", size=22):
    if _get_icon is None:
        return None
    return _get_icon(name, color_name, size)


def get_brand_icon_image(size=36):
    if _get_brand_icon_image is None:
        return None
    return _get_brand_icon_image(size)


def build_license_display(status, today=None):
    if _build_license_display is None:
        return {"state": "unsigned", "label": "", "compact_label": ""}
    return _build_license_display(status, today=today)


color_asset_name = modular_ui_drawing.color_asset_name
hex_to_rgb = modular_ui_drawing.hex_to_rgb
rgb_to_hex = modular_ui_drawing.rgb_to_hex
blend = modular_ui_drawing.blend
png_chunk = modular_ui_drawing.png_chunk
rounded_rect = modular_ui_drawing.rounded_rect
rounded_gradient_rect = modular_ui_drawing.rounded_gradient_rect
draw_icon = modular_ui_drawing.draw_icon


def make_soft_glow(color, size, opacity):
    return modular_ui_drawing.make_soft_glow(color, size, opacity, _SOFT_DOT_CACHE)


def draw_breathing_dot(
    canvas,
    x,
    y,
    pulse,
    glow_color,
    dot_color,
    dot_outline="",
    min_glow=13,
    max_glow=20,
    min_dot=4.8,
    max_dot=6.0,
):
    return modular_ui_drawing.draw_breathing_dot(
        canvas,
        x,
        y,
        pulse,
        glow_color,
        dot_color,
        make_soft_glow,
        dot_outline,
        min_glow,
        max_glow,
        min_dot,
        max_dot,
    )
