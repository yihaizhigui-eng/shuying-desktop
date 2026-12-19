# -*- coding: utf-8 -*-
"""Plain transcript helpers for video-copywriting audio evidence."""

from __future__ import annotations


def build_video_copywriting_fallback_audio_segments(self, transcript, duration):
    lines = self.clean_subtitle_lines(transcript)
    if not lines:
        return []
    duration = max(float(duration or 0.0), 0.0)
    if duration <= 0:
        duration = max(len(lines) * 3.0, 1.0)
    step = duration / max(len(lines), 1)
    segments = []
    for index, line in enumerate(lines):
        start = index * step
        end = min(duration, start + max(step, 0.5))
        segments.append({"start": start, "end": end, "text": line})
    return segments


def build_plain_audio_transcript(self, segments):
    lines = []
    for item in segments or []:
        try:
            text = str(item.get("text", "") or "").strip()
        except AttributeError:
            text = str(item or "").strip()
        if text:
            lines.append(text)
    return "\n".join(lines).strip()
