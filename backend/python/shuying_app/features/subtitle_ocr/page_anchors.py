# -*- coding: utf-8 -*-
"""Subtitle OCR anchor overlay helpers."""

from __future__ import annotations

import math
import os
import re
import time
import tkinter as tk

from shuying_app.ui.components.widgets import OcrPillButton, PillNextButton, get_icon, rounded_rect

_deps = {}


def configure_subtitle_page_anchors_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle OCR page UI dependency not configured: {name}")
    return value


def get_subocr_dir(*args, **kwargs):
    return _dep("get_subocr_dir")(*args, **kwargs)


class SubtitlePageAnchorsMixin:
    def draw_subtitle_anchor_boxes(self, canvas, canvas_width, canvas_height):
        boxes = self.get_visible_subtitle_anchor_boxes()
        if not boxes:
            return
        if self.subtitle_anchor_source and self.subtitle_anchor_source != self.video_path.get():
            return
        video_width = max(int(getattr(self, "video_source_width", 0) or 0), 0)
        video_height = max(int(getattr(self, "video_source_height", 0) or 0), 0)
        if video_width <= 0 or video_height <= 0:
            return

        image_width = max(canvas_width - 4, 160)
        image_height = max(canvas_height - 4, 120)
        scale = min(image_width / video_width, image_height / video_height)
        display_width = video_width * scale
        display_height = video_height * scale
        origin_x = (canvas_width - image_width) / 2 + (image_width - display_width) / 2
        origin_y = (canvas_height - image_height) / 2 + (image_height - display_height) / 2

        for anchor in boxes:
            cx = origin_x + float(anchor["center_x"]) * scale
            cy = origin_y + float(anchor["center_y"]) * scale
            box_width = float(anchor["width"]) * scale
            box_height = float(anchor["height"]) * scale
            x1 = max(origin_x, cx - box_width / 2)
            x2 = min(origin_x + display_width, cx + box_width / 2)
            y1 = max(origin_y, cy - box_height / 2)
            y2 = min(origin_y + display_height, cy + box_height / 2)
            if x2 - x1 < 8 or y2 - y1 < 8:
                continue
            canvas.create_rectangle(x1, y1, x2, y2, outline="#ffffff", width=2)

    def clear_subtitle_anchor_boxes(self):
        self.subtitle_anchor_boxes = []
        self.subtitle_anchor_source = ""

    def get_primary_subtitle_anchor_box(self):
        if not self.subtitle_anchor_boxes:
            return None
        primary = [item for item in self.subtitle_anchor_boxes if item.get("is_primary")]
        if primary:
            return primary[0]
        return max(self.subtitle_anchor_boxes, key=lambda item: item.get("center_y", 0))

    def get_active_subtitle_segment(self):
        if not self.subtitle_segments:
            return None
        current_us = int(max(self.video_current_seconds, 0.0) * 1000000)
        tolerance_us = 180000
        for segment in self.subtitle_segments:
            start_us = int(segment.get("start_us", 0))
            end_us = int(segment.get("end_us", 0))
            if start_us - tolerance_us <= current_us <= end_us + tolerance_us:
                return segment
        return None

    def get_visible_subtitle_anchor_boxes(self):
        base = self.get_primary_subtitle_anchor_box()
        if not base:
            return []
        if self.subtitle_segments:
            segment = self.get_active_subtitle_segment()
            if not segment:
                return []
            text = " / ".join(segment.get("texts", [])).strip()
            box = dict(base)
            video_width = max(int(getattr(self, "video_source_width", 0) or 0), 0)
            if text and video_width > 0:
                text_height = max(float(base.get("text_height", base.get("height", 24) * 0.72)), 12.0)
                estimated_text_width = 0.0
                for char in text:
                    if "\u4e00" <= char <= "\u9fff":
                        estimated_text_width += text_height * 0.92
                    elif char.isspace():
                        estimated_text_width += text_height * 0.28
                    else:
                        estimated_text_width += text_height * 0.52
                estimated = estimated_text_width + max(18.0, text_height * 0.9)
                minimum = max(text_height * 4.4, 92.0)
                box["width"] = min(max(estimated, minimum), video_width * 0.92)
                box["height"] = text_height * 1.28 + 8
            return [box]
        return [base]

    def set_subtitle_anchor_boxes(self, anchors):
        source = self.current_ocr_video or self.video_path.get()
        boxes = []
        video_width = max(int(getattr(self, "video_source_width", 0) or 0), 0)
        for anchor in anchors or []:
            try:
                center_x = float(anchor.get("center_x", 0))
                center_y = float(anchor.get("center_y", 0))
                text_height = max(float(anchor.get("height", 0)), 10.0)
                width_values = [
                    float(anchor.get("max_width", 0) or 0),
                    float(anchor.get("mid_width", 0) or 0),
                    float(anchor.get("avg_width", 0) or 0),
                    float(anchor.get("min_width", 0) or 0),
                ]
            except (TypeError, ValueError):
                continue
            text_width = max(width_values)
            if text_width <= 0:
                text_width = max(video_width * 0.72, text_height * 12)
            box_width = text_width + max(18.0, text_height * 0.9)
            box_height = text_height * 1.28 + 8
            boxes.append(
                {
                    "center_x": center_x,
                    "center_y": center_y,
                    "width": box_width,
                    "height": box_height,
                    "text_height": text_height,
                    "is_primary": int(anchor.get("is_primary", 0) or 0),
                }
            )
        boxes.sort(key=lambda item: (0 if item["is_primary"] else 1, -item["center_y"]))
        self.subtitle_anchor_boxes = boxes
        self.subtitle_anchor_source = source
        if hasattr(self, "subtitle_drop_area") and self.subtitle_drop_area.winfo_exists():
            self.draw_subtitle_drop_area()
