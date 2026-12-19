# -*- coding: utf-8 -*-
"""Video copywriting clip recognition prompt message helpers."""

from __future__ import annotations

class VideoCopywritingFrameMessagesMixin:

    def format_video_copywriting_scene_ranges(self, scenes, limit=2600):
        lines = []
        for index, scene in enumerate(scenes or [], 1):
            try:
                start = float(scene.get("start_time", 0.0) or 0.0)
                end = float(scene.get("end_time", start) or start)
            except (AttributeError, TypeError, ValueError):
                continue
            lines.append(
                f"镜头{index:03d} [{self.format_video_copywriting_time(start)} -> {self.format_video_copywriting_time(end)}]"
                f" 时长{max(end - start, 0.0):.1f}s"
            )
        text = "\n".join(lines)
        if len(text) > limit:
            text = text[:limit].rsplit("\n", 1)[0].strip()
        return text
