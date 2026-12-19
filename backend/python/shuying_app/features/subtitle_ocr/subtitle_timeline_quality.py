# -*- coding: utf-8 -*-
"""Hard quality gates for timed subtitle OCR output.

The OCR engine follows the usual detect-then-recognize pipeline.  These checks
guard the timeline produced by that pipeline: a structurally impossible subtitle
timeline must not be accepted as a successful extraction or silently replaced by
ASR text.
"""

from __future__ import annotations

import re
from statistics import median
from typing import Any

from .subtitle_audio_fusion_core import parse_timed_subtitle_lines


LONG_VIDEO_SECONDS = 15 * 60
WINDOW_SECONDS = 5 * 60
WINDOW_MIN_SECONDS = 3 * 60
MAX_SUBTITLE_SECONDS = 45.0
MAX_UNCONDITIONAL_SUBTITLE_SECONDS = 90.0
MAX_SHORT_SUBTITLE_SECONDS = 12.0
ISOLATED_HOLD_MAX_DURATION_RATIO = 0.08
ISOLATED_HOLD_MAX_LINE_RATIO = 0.05
ISOLATED_HOLD_MIN_HEALTHY_LINES = 30
TAIL_START_MIN_RATIO = 0.72
DENSE_WINDOW_LINES_PER_MINUTE = 8.0
COLLAPSED_WINDOW_LINES_PER_MINUTE = 1.0


def _meaningful_char_count(value: str) -> int:
    return len(re.findall(r"[0-9A-Za-z\u4e00-\u9fff]", str(value or "")))


def _round_seconds(value: float) -> float:
    return round(float(value or 0.0), 3)


def _timed_rows(timed_text: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row in parse_timed_subtitle_lines(timed_text):
        start = row.get("start")
        end = row.get("end")
        if start is None or end is None:
            continue
        start_f = max(0.0, float(start))
        end_f = max(start_f, float(end))
        text = str(row.get("text") or "").strip()
        rows.append(
            {
                "lineIndex": int(row.get("line_index") or 0) + 1,
                "start": start_f,
                "end": end_f,
                "duration": end_f - start_f,
                "text": text,
                "meaningfulChars": _meaningful_char_count(text),
            }
        )
    rows.sort(key=lambda item: (item["start"], item["end"], item["lineIndex"]))
    return rows


def _window_reports(rows: list[dict[str, Any]], duration_seconds: float) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    if duration_seconds < LONG_VIDEO_SECONDS:
        return reports
    start = 0.0
    while start < duration_seconds:
        end = min(start + WINDOW_SECONDS, duration_seconds)
        span = end - start
        if span >= WINDOW_MIN_SECONDS:
            count = sum(1 for row in rows if start <= float(row["start"]) < end)
            reports.append(
                {
                    "start": _round_seconds(start),
                    "end": _round_seconds(end),
                    "seconds": _round_seconds(span),
                    "lineCount": count,
                    "linesPerMinute": round(count * 60.0 / max(span, 1.0), 3),
                }
            )
        start += WINDOW_SECONDS
    return reports


def audit_subtitle_timeline_quality(
    timed_text: str,
    *,
    video_duration_seconds: float | None = None,
) -> dict[str, Any]:
    """Return structural timeline diagnostics for a timed OCR result.

    This is intentionally stricter for long videos because movie-commentary
    subtitle extraction should not accept a single line that covers many
    minutes, nor a dense first half followed by a near-empty second half.
    """

    rows = _timed_rows(timed_text)
    if not rows:
        return {
            "policy": "subtitle-timeline-quality-v1",
            "hardBlock": False,
            "reasons": [],
            "lineCount": 0,
        }

    observed_end = max(float(row["end"]) for row in rows)
    duration_seconds = max(float(video_duration_seconds or 0.0), observed_end)
    line_durations = [float(row["duration"]) for row in rows]
    longest = max(rows, key=lambda item: float(item["duration"]))
    last_start = max(float(row["start"]) for row in rows)
    tail_start_ratio = last_start / max(duration_seconds, 1.0)
    long_rows = [
        row
        for row in rows
        if float(row["duration"]) > MAX_SUBTITLE_SECONDS
    ]
    short_long_rows = [
        row
        for row in rows
        if int(row["meaningfulChars"]) <= 2 and float(row["duration"]) > MAX_SHORT_SUBTITLE_SECONDS
    ]

    tail_gap = duration_seconds >= LONG_VIDEO_SECONDS and tail_start_ratio < TAIL_START_MIN_RATIO
    windows = _window_reports(rows, duration_seconds)
    dense_windows = [
        item
        for item in windows
        if float(item["linesPerMinute"]) >= DENSE_WINDOW_LINES_PER_MINUTE
    ]
    collapsed_windows = [
        item
        for item in windows
        if (
            float(item["start"]) >= WINDOW_SECONDS
            and float(item["end"]) <= duration_seconds * 0.92
            and float(item["linesPerMinute"]) <= COLLAPSED_WINDOW_LINES_PER_MINUTE
        )
    ]
    density_drop = len(dense_windows) >= 1 and bool(collapsed_windows)

    # In long movie-commentary videos, an unspoken 15-50s original film clip
    # often leaves a static 1-2 character watermark or prop sign (e.g. "電影")
    # inside the bottom ROI while the surrounding hundreds of subtitle cues
    # cover the full video densely.  Only treat long/short-text holds as a
    # structural timeline collapse when they exceed the unconditional ceiling,
    # accompany a tail/density collapse, or occupy a meaningful share of lines
    # or video duration.
    extreme_long_rows = [
        row
        for row in long_rows
        if float(row["duration"]) > MAX_UNCONDITIONAL_SUBTITLE_SECONDS
    ]
    long_total_seconds = sum(float(row["duration"]) for row in long_rows)
    long_duration_ratio = long_total_seconds / max(duration_seconds, 1.0)
    long_line_ratio = len(long_rows) / max(len(rows), 1)
    long_is_structural = bool(long_rows) and (
        bool(extreme_long_rows)
        or tail_gap
        or density_drop
        or len(rows) < ISOLATED_HOLD_MIN_HEALTHY_LINES
        or long_duration_ratio >= ISOLATED_HOLD_MAX_DURATION_RATIO
        or long_line_ratio >= ISOLATED_HOLD_MAX_LINE_RATIO
    )

    short_long_total_seconds = sum(float(row["duration"]) for row in short_long_rows)
    short_long_duration_ratio = short_long_total_seconds / max(duration_seconds, 1.0)
    short_long_line_ratio = len(short_long_rows) / max(len(rows), 1)
    short_long_is_structural = bool(short_long_rows) and (
        long_is_structural
        or tail_gap
        or density_drop
        or len(rows) < ISOLATED_HOLD_MIN_HEALTHY_LINES
        or short_long_duration_ratio >= ISOLATED_HOLD_MAX_DURATION_RATIO
        or short_long_line_ratio >= ISOLATED_HOLD_MAX_LINE_RATIO
    )

    reasons: list[str] = []
    if long_is_structural:
        reasons.append("long_subtitle_duration")
    if short_long_is_structural:
        reasons.append("short_text_long_duration")
    if tail_gap:
        reasons.append("tail_subtitle_start_gap")
    if density_drop:
        reasons.append("subtitle_density_drop_window")

    return {
        "policy": "subtitle-timeline-quality-v1",
        "hardBlock": bool(reasons),
        "reasons": reasons,
        "lineCount": len(rows),
        "durationSeconds": _round_seconds(duration_seconds),
        "lastStartSeconds": _round_seconds(last_start),
        "tailStartRatio": round(tail_start_ratio, 4),
        "maxLineDurationSeconds": _round_seconds(float(longest["duration"])),
        "medianLineDurationSeconds": _round_seconds(median(line_durations)),
        "longLineCount": len(long_rows),
        "shortTextLongLineCount": len(short_long_rows),
        "longestLine": {
            "lineIndex": int(longest["lineIndex"]),
            "start": _round_seconds(float(longest["start"])),
            "end": _round_seconds(float(longest["end"])),
            "duration": _round_seconds(float(longest["duration"])),
            "text": str(longest["text"])[:120],
            "meaningfulChars": int(longest["meaningfulChars"]),
        },
        "collapsedWindows": collapsed_windows[:8],
        "windowCount": len(windows),
    }
