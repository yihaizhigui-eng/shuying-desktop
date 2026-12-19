# -*- coding: utf-8 -*-
"""Subtitle evidence cleanup helpers."""

from __future__ import annotations

import re
from difflib import SequenceMatcher


def _subtitle_equivalence_key(text):
    return re.sub(r"[^0-9A-Za-z\u3400-\u9fff]+", "", str(text or "")).casefold()


def _subtitle_text_score(text):
    value = str(text or "").strip()
    punctuation_count = len(re.sub(r"[0-9A-Za-z\u3400-\u9fff]", "", value))
    return punctuation_count, len(value)


def _subtitle_similarity(left_key, right_key):
    if not left_key or not right_key:
        return 0.0
    if left_key == right_key:
        return 1.0
    if min(len(left_key), len(right_key)) < 4:
        return 0.0
    return SequenceMatcher(None, left_key, right_key).ratio()


def _subtitle_rows_are_near_duplicate(left, right):
    left_key = _subtitle_equivalence_key(left.get("text", ""))
    right_key = _subtitle_equivalence_key(right.get("text", ""))
    if not left_key or not right_key:
        return False

    try:
        left_start = float(left.get("start", 0.0) or 0.0)
        left_end = float(left.get("end", left_start) or left_start)
        right_start = float(right.get("start", 0.0) or 0.0)
        right_end = float(right.get("end", right_start) or right_start)
    except (TypeError, ValueError):
        return False

    gap = right_start - left_end
    overlap = min(left_end, right_end) - max(left_start, right_start)
    start_drift = abs(right_start - left_start)
    if left_key == right_key:
        return overlap >= -0.05 or (-0.25 <= gap <= 0.65 and start_drift <= 2.0)
    if _subtitle_similarity(left_key, right_key) < 0.92:
        return False
    return overlap > 0 or (-0.1 <= gap <= 0.35 and start_drift <= 1.0)


def _merge_subtitle_rows(left, right):
    merged = dict(left)
    merged["start"] = min(float(left.get("start", 0.0) or 0.0), float(right.get("start", 0.0) or 0.0))
    merged["end"] = max(float(left.get("end", merged["start"]) or merged["start"]), float(right.get("end", merged["start"]) or merged["start"]))
    if _subtitle_text_score(right.get("text", "")) > _subtitle_text_score(left.get("text", "")):
        merged["text"] = str(right.get("text", "") or "").strip()
    for meta_key in ("source", "subtitle_source"):
        current = str(merged.get(meta_key) or "").strip()
        incoming = str(right.get(meta_key) or "").strip()
        if not current and incoming:
            merged[meta_key] = incoming
    return merged


class VideoCopywritingMediaSubtitlesCleaningMixin:
    def dedupe_video_copywriting_subtitles(self, subtitles):
        cleaned = []
        seen = set()
        for item in subtitles or []:
            try:
                start = max(float(item.get("start", 0.0) or 0.0), 0.0)
                end = max(float(item.get("end", start) or start), start)
                text = re.sub(r"\s+", " ", str(item.get("text", "") or "")).strip()
            except (AttributeError, TypeError, ValueError):
                continue
            if not text:
                continue
            key = (int(round(start * 1000)), int(round(end * 1000)), _subtitle_equivalence_key(text))
            if key in seen:
                continue
            seen.add(key)
            row = {"start": start, "end": end, "text": text}
            for meta_key in ("source", "subtitle_source"):
                value = item.get(meta_key) if isinstance(item, dict) else None
                if str(value or "").strip():
                    row[meta_key] = str(value).strip()
            cleaned.append(row)
        cleaned.sort(key=lambda row: (float(row.get("start", 0.0) or 0.0), float(row.get("end", 0.0) or 0.0)))
        unique = []
        for row in cleaned:
            duplicate_index = None
            for index in range(max(0, len(unique) - 4), len(unique)):
                if _subtitle_rows_are_near_duplicate(unique[index], row):
                    duplicate_index = index
                    break
            if duplicate_index is None:
                unique.append(row)
            else:
                unique[duplicate_index] = _merge_subtitle_rows(unique[duplicate_index], row)
        return unique
