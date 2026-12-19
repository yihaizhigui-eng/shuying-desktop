# -*- coding: utf-8 -*-
"""Canvas drawing helpers used by the desktop UI."""

from __future__ import annotations

import base64
import math
import struct
import tkinter as tk
import zlib


def color_asset_name(color):
    mapping = {
        "#21d7f3": "cyan",
        "#2b8cff": "blue",
        "#17b86a": "green",
        "#f1bc24": "gold",
        "#9c6cff": "purple",
        "#f05270": "red",
        "#8391a6": "muted",
        "#ffffff": "white",
    }
    return mapping.get(color.lower(), "white")


def hex_to_rgb(color):
    color = color.lstrip("#")
    return tuple(int(color[i : i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(rgb):
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def blend(color, other="#ffffff", amount=0.18):
    r1, g1, b1 = hex_to_rgb(color)
    r2, g2, b2 = hex_to_rgb(other)
    return rgb_to_hex(
        (
            int(r1 + (r2 - r1) * amount),
            int(g1 + (g2 - g1) * amount),
            int(b1 + (b2 - b1) * amount),
        )
    )


def png_chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def make_soft_glow(color, size, opacity, cache):
    size = max(8, int(size))
    opacity_key = int(opacity * 100)
    key = (color, size, opacity_key)
    if key in cache:
        return cache[key]

    r, g, b = hex_to_rgb(color)
    center = (size - 1) / 2
    radius = max(size / 2 - 1, 1)
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            distance = math.hypot(x - center, y - center)
            falloff = max(0.0, 1.0 - distance / radius)
            alpha = int(255 * opacity * (falloff ** 2.35))
            rows.extend((r, g, b, alpha))

    header = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    png = header + png_chunk(b"IHDR", ihdr) + png_chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + png_chunk(b"IEND", b"")
    image = tk.PhotoImage(data=base64.b64encode(png).decode("ascii"), format="png")
    cache[key] = image
    return image


def draw_breathing_dot(canvas, x, y, pulse, glow_color, dot_color, glow_factory, dot_outline="", min_glow=13, max_glow=20, min_dot=4.8, max_dot=6.0):
    value = (math.sin(pulse / 72 * math.tau) + 1) / 2
    glow_size = min_glow + value * (max_glow - min_glow)
    glow_opacity = 0.30 + value * 0.22
    glow = glow_factory(glow_color, round(glow_size), glow_opacity)
    canvas.create_image(x, y, image=glow)

    dot_radius = (min_dot + value * (max_dot - min_dot)) / 2
    canvas.create_oval(
        x - dot_radius,
        y - dot_radius,
        x + dot_radius,
        y + dot_radius,
        fill=dot_color,
        outline=dot_outline,
        width=1 if dot_outline else 0,
    )


def rounded_rect(canvas, x1, y1, x2, y2, radius, fill, outline=None, width=1):
    radius = min(radius, int((x2 - x1) / 2), int((y2 - y1) / 2))
    items = [
        canvas.create_rectangle(x1 + radius, y1, x2 - radius, y2, fill=fill, outline=fill),
        canvas.create_rectangle(x1, y1 + radius, x2, y2 - radius, fill=fill, outline=fill),
        canvas.create_oval(x1, y1, x1 + radius * 2, y1 + radius * 2, fill=fill, outline=fill),
        canvas.create_oval(x2 - radius * 2, y1, x2, y1 + radius * 2, fill=fill, outline=fill),
        canvas.create_oval(x1, y2 - radius * 2, x1 + radius * 2, y2, fill=fill, outline=fill),
        canvas.create_oval(x2 - radius * 2, y2 - radius * 2, x2, y2, fill=fill, outline=fill),
    ]

    if outline:
        items.extend(
            [
                canvas.create_line(x1 + radius, y1, x2 - radius, y1, fill=outline, width=width),
                canvas.create_line(x1 + radius, y2, x2 - radius, y2, fill=outline, width=width),
                canvas.create_line(x1, y1 + radius, x1, y2 - radius, fill=outline, width=width),
                canvas.create_line(x2, y1 + radius, x2, y2 - radius, fill=outline, width=width),
                canvas.create_arc(x1, y1, x1 + radius * 2, y1 + radius * 2, start=90, extent=90, style=tk.ARC, outline=outline, width=width),
                canvas.create_arc(x2 - radius * 2, y1, x2, y1 + radius * 2, start=0, extent=90, style=tk.ARC, outline=outline, width=width),
                canvas.create_arc(x1, y2 - radius * 2, x1 + radius * 2, y2, start=180, extent=90, style=tk.ARC, outline=outline, width=width),
                canvas.create_arc(x2 - radius * 2, y2 - radius * 2, x2, y2, start=270, extent=90, style=tk.ARC, outline=outline, width=width),
            ]
        )
    return items


def rounded_gradient_rect(canvas, x1, y1, x2, y2, radius, left_color, right_color, outline=None, width=1):
    radius = min(radius, int((x2 - x1) / 2), int((y2 - y1) / 2))
    left_rgb = hex_to_rgb(left_color)
    right_rgb = hex_to_rgb(right_color)
    span = max(int(x2 - x1), 1)
    items = []
    for x in range(int(x1), int(x2) + 1):
        t = (x - x1) / span
        color = rgb_to_hex(
            (
                int(left_rgb[0] + (right_rgb[0] - left_rgb[0]) * t),
                int(left_rgb[1] + (right_rgb[1] - left_rgb[1]) * t),
                int(left_rgb[2] + (right_rgb[2] - left_rgb[2]) * t),
            )
        )
        top = y1
        bottom = y2
        if x < x1 + radius:
            dx = x1 + radius - x
            offset = radius - math.sqrt(max(radius * radius - dx * dx, 0))
            top = y1 + offset
            bottom = y2 - offset
        elif x > x2 - radius:
            dx = x - (x2 - radius)
            offset = radius - math.sqrt(max(radius * radius - dx * dx, 0))
            top = y1 + offset
            bottom = y2 - offset
        items.append(canvas.create_line(x, top, x, bottom, fill=color))
    if outline:
        items.extend(rounded_rect(canvas, x1, y1, x2, y2, radius, "", outline, width))
    return items


def draw_icon(canvas, icon, x, y, size, color, width=2):
    left = x - size / 2
    top = y - size / 2
    right = x + size / 2
    bottom = y + size / 2
    w = width

    if icon == "grid":
        rounded_rect(canvas, left + 2, top + 2, right - 2, bottom - 2, 4, "", color, w)
        for i in (1, 2):
            xx = left + 2 + i * (size - 4) / 3
            yy = top + 2 + i * (size - 4) / 3
            canvas.create_line(xx, top + 4, xx, bottom - 4, fill=color, width=1)
            canvas.create_line(left + 4, yy, right - 4, yy, fill=color, width=1)
    elif icon == "link":
        canvas.create_arc(left + 1, top + 5, x + 3, bottom - 3, start=115, extent=220, outline=color, width=w)
        canvas.create_arc(x - 3, top + 3, right - 1, bottom - 5, start=-65, extent=220, outline=color, width=w)
        canvas.create_line(x - 4, y + 4, x + 4, y - 4, fill=color, width=w)
    elif icon == "download":
        canvas.create_line(x, top + 3, x, y + 4, fill=color, width=w, arrow=tk.LAST, arrowshape=(7, 8, 3))
        canvas.create_line(left + 4, bottom - 5, right - 4, bottom - 5, fill=color, width=w)
        canvas.create_line(left + 6, bottom - 9, left + 6, bottom - 5, fill=color, width=w)
        canvas.create_line(right - 6, bottom - 9, right - 6, bottom - 5, fill=color, width=w)
    elif icon == "cut":
        rounded_rect(canvas, left + 3, top + 3, right - 3, bottom - 3, 3, "", color, w)
        canvas.create_line(x, top + 4, x, bottom - 4, fill=color, width=1)
        canvas.create_line(left + 4, y, right - 4, y, fill=color, width=1)
    elif icon == "edit":
        canvas.create_line(left + 5, bottom - 5, right - 5, top + 5, fill=color, width=w + 1)
        canvas.create_line(left + 4, bottom - 4, left + 9, bottom - 2, fill=color, width=w)
        canvas.create_line(right - 8, top + 4, right - 3, top + 9, fill=color, width=w)
    elif icon == "image":
        rounded_rect(canvas, left + 3, top + 4, right - 3, bottom - 4, 3, "", color, w)
        canvas.create_oval(left + 7, top + 8, left + 12, top + 13, outline=color, width=w)
        canvas.create_line(left + 5, bottom - 6, x - 2, y, x + 3, bottom - 6, right - 5, y - 5, fill=color, width=w)
    elif icon == "film":
        rounded_rect(canvas, left + 3, top + 3, right - 3, bottom - 3, 3, "", color, w)
        for yy in (top + 7, y, bottom - 7):
            canvas.create_rectangle(left + 5, yy - 1, left + 8, yy + 1, fill=color, outline=color)
            canvas.create_rectangle(right - 8, yy - 1, right - 5, yy + 1, fill=color, outline=color)
        canvas.create_line(x - 3, top + 5, x - 3, bottom - 5, fill=color, width=1)
    elif icon == "subtitle":
        canvas.create_polygon(left + 5, top + 3, right - 7, top + 3, right - 3, top + 7, right - 3, bottom - 3, left + 5, bottom - 3, fill="", outline=color, width=w)
        canvas.create_line(left + 8, y - 1, right - 7, y - 1, fill=color, width=w)
        canvas.create_line(left + 8, y + 5, right - 10, y + 5, fill=color, width=w)
    elif icon == "box":
        canvas.create_polygon(x, top + 3, right - 4, y - 3, x, y + 2, left + 4, y - 3, fill="", outline=color, width=w)
        canvas.create_polygon(left + 4, y - 3, x, y + 2, x, bottom - 4, left + 4, bottom - 9, fill="", outline=color, width=w)
        canvas.create_polygon(right - 4, y - 3, x, y + 2, x, bottom - 4, right - 4, bottom - 9, fill="", outline=color, width=w)
    elif icon == "book":
        rounded_rect(canvas, left + 4, top + 3, x, bottom - 3, 3, "", color, w)
        rounded_rect(canvas, x, top + 3, right - 4, bottom - 3, 3, "", color, w)
        canvas.create_line(x, top + 5, x, bottom - 4, fill=color, width=w)
    elif icon == "copy":
        rounded_rect(canvas, left + 7, top + 4, right - 3, bottom - 6, 3, "", color, w)
        rounded_rect(canvas, left + 3, top + 8, right - 7, bottom - 2, 3, "", color, w)
    elif icon == "video":
        rounded_rect(canvas, left + 3, top + 4, right - 3, bottom - 4, 4, "", color, w)
        canvas.create_polygon(x - 3, y - 5, x - 3, y + 5, x + 6, y, fill=color, outline=color)
    elif icon == "user":
        canvas.create_oval(x - 5, top + 4, x + 5, top + 14, outline=color, width=w)
        canvas.create_arc(left + 4, y - 1, right - 4, bottom + 4, start=20, extent=140, outline=color, width=w)
    elif icon == "bulb":
        canvas.create_oval(x - 6, top + 3, x + 6, y + 5, outline=color, width=w)
        canvas.create_line(x - 4, y + 7, x + 4, y + 7, fill=color, width=w)
        canvas.create_line(x - 3, y + 11, x + 3, y + 11, fill=color, width=w)
    elif icon == "spark":
        canvas.create_line(x, top + 3, x, bottom - 3, fill=color, width=w)
        canvas.create_line(left + 3, y, right - 3, y, fill=color, width=w)
        canvas.create_line(x - 6, y - 6, x + 6, y + 6, fill=color, width=1)
        canvas.create_line(x + 6, y - 6, x - 6, y + 6, fill=color, width=1)
    else:
        canvas.create_oval(left + 4, top + 4, right - 4, bottom - 4, outline=color, width=w)
