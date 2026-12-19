# -*- coding: utf-8 -*-
"""Quality gate helpers for ASR audio-model calibration."""

from __future__ import annotations


VIDEO_COPYWRITING_ASR_UNVERIFIED_WARNING_RATIO = 0.05
VIDEO_COPYWRITING_ASR_UNVERIFIED_HARD_RATIO = 0.40
_LOW_CONFIDENCE_CONTINUE_MESSAGE = "已确认对白不足，已按低置信音频继续使用画面/OCR/videoBucket 证据"


def _as_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _minimum_confirmed_lines(checked_lines):
    checked_lines = max(_as_int(checked_lines, 0), 0)
    if checked_lines <= 0:
        return 0
    if checked_lines <= 8:
        return max(1, checked_lines - 1)
    return max(6, min(24, int(checked_lines * 0.60 + 0.999)))


def evaluate_video_copywriting_audio_calibration_gate(confirmed_lines, unverified_lines):
    confirmed_lines = max(_as_int(confirmed_lines, 0), 0)
    unverified_lines = max(_as_int(unverified_lines, 0), 0)
    checked_lines = confirmed_lines + unverified_lines
    result = {
        "checked_lines": checked_lines,
        "confirmed_lines": confirmed_lines,
        "unverified_lines": unverified_lines,
        "unverified_ratio": 0.0,
        "confirmed_ratio": 0.0,
        "minimum_confirmed_lines": _minimum_confirmed_lines(checked_lines),
        "warning": "",
        "issue": "",
        "ok": True,
    }
    if checked_lines <= 0:
        return result
    unverified_ratio = unverified_lines / checked_lines
    confirmed_ratio = confirmed_lines / checked_lines
    result["unverified_ratio"] = unverified_ratio
    result["confirmed_ratio"] = confirmed_ratio
    if unverified_ratio <= VIDEO_COPYWRITING_ASR_UNVERIFIED_WARNING_RATIO:
        return result

    detail = (
        f"ASR 大模型对白校准未确认行超过 5%：{unverified_lines}/{checked_lines}"
        f"（{unverified_ratio * 100:.1f}%）"
    )
    enough_confirmed = confirmed_lines >= result["minimum_confirmed_lines"] and confirmed_ratio >= 0.60
    too_many_unverified = unverified_ratio >= VIDEO_COPYWRITING_ASR_UNVERIFIED_HARD_RATIO
    if enough_confirmed and not too_many_unverified:
        result["warning"] = f"{detail}，但已确认对白 {confirmed_lines} 行，已按低置信音频继续使用画面/OCR/videoBucket 证据"
        return result
    result["ok"] = False
    result["issue"] = f"{detail}，{_LOW_CONFIDENCE_CONTINUE_MESSAGE}"
    return result


def normalize_video_copywriting_audio_calibration_warning(value):
    text = str(value or "").strip()
    if not text:
        return ""
    stale_fragments = (
        "已确认对白不足，已停止进入剧情桶；已按低置信音频继续使用画面/OCR/videoBucket 证据",
        "已确认对白不足，已停止进入剧情桶；已按低置信音频继续进入剧情桶",
        "已确认对白不足，已停止进入剧情桶",
        "已按低置信音频继续进入剧情桶",
        "按低置信证据继续进入剧情桶",
    )
    for fragment in stale_fragments:
        text = text.replace(fragment, _LOW_CONFIDENCE_CONTINUE_MESSAGE)
    duplicated_continue = (
        _LOW_CONFIDENCE_CONTINUE_MESSAGE
        + "；已按低置信音频继续使用画面/OCR/videoBucket 证据"
    )
    while duplicated_continue in text:
        text = text.replace(duplicated_continue, _LOW_CONFIDENCE_CONTINUE_MESSAGE)
    return text
