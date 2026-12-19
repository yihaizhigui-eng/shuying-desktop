# -*- coding: utf-8 -*-
"""Video copywriting frame extraction helpers."""

from __future__ import annotations

class VideoCopywritingRuntimeFramesMixin:

    def parse_video_copywriting_frame_rate(self, value):
        value = str(value or "").strip()
        if not value or value == "0/0":
            return 0.0
        if "/" in value:
            left, right = value.split("/", 1)
            try:
                denominator = float(right or 0)
                if denominator:
                    return float(left or 0) / denominator
            except (TypeError, ValueError):
                return 0.0
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0
