# -*- coding: utf-8 -*-
"""Frame-selection helper retained by clip recognition."""

from __future__ import annotations

class VideoCopywritingClipRecognitionFallbackMixin:
    def slim_video_copywriting_frame_infos(self, frame_infos, limit=6):
        frames = sorted(
            list(frame_infos or []),
            key=lambda value: (
                float(value.get("time", 0.0) or 0.0),
                -int(value.get("priority", 1) or 1),
            ),
        )
        if len(frames) <= limit:
            return frames
        selected = []
        seen = set()

        def add_frame(item):
            key = round(float(item.get("time", 0.0) or 0.0), 2)
            if key in seen or len(selected) >= limit:
                return
            seen.add(key)
            selected.append(item)

        add_frame(frames[0])
        add_frame(frames[-1])
        middle = frames[1:-1]
        priority_frames = [
            item for item in middle
            if int(item.get("priority", 1) or 1) >= 4
        ]
        for item in self.evenly_select_video_copywriting_points(priority_frames, max(limit - len(selected), 0)):
            add_frame(item)
        remaining = max(limit - len(selected), 0)
        if remaining:
            rest = [
                item for item in middle
                if round(float(item.get("time", 0.0) or 0.0), 2) not in seen
            ]
            for item in self.evenly_select_video_copywriting_points(rest, remaining):
                add_frame(item)
        unique = []
        final_seen = set()
        for item in sorted(selected, key=lambda value: float(value.get("time", 0.0) or 0.0)):
            key = round(float(item.get("time", 0.0) or 0.0), 2)
            if key in final_seen:
                continue
            final_seen.add(key)
            unique.append(item)
        return unique[:limit]
