# -*- coding: utf-8 -*-
"""Display-only recovery rules for backend progress transport events."""

from __future__ import annotations

import re


RECOVERABLE_TRANSPORT_STAGES = {
    "桶证据包",
    "桶视频证据",
    "桶同步txt",
    "本地视频桶",
    "项目级证据包",
}

ACCURACY_CRITICAL_STAGES = {
    "AI批量全感知识别",
    "AI批次识别",
    "AI批次校验修复",
    "AI单片段识别",
    "AI漏段补齐",
    "AI单片段补跑",
    "聚合上下文",
    "失败",
}

ACCURACY_CRITICAL_MARKERS = (
    "质量",
    "低质量",
    "缺少",
    "缺失",
    "漏段",
    "时间线",
    "覆盖率",
    "未返回有效内容",
    "未写入同桶txt",
    "未写入",
    "不可读",
    "无效内容",
    "串片",
    "串段",
    "污染",
    "identity",
    "timeline",
    "coverage",
    "contamination",
    "low_quality",
)

TRANSPORT_MARKERS = (
    "上传",
    "秒传",
    "复用",
    "桶",
    "bucket",
    "url",
    "URL",
    "签名",
    "网络",
    "回退",
    "自动恢复",
    "继续",
    "准备视频证据",
    "小视频",
)

RECOVERY_MARKERS = (
    "自动恢复",
    "正在恢复",
    "回退",
    "继续",
    "稍后复用",
    "秒传复用",
    "失败 0",
    "失败0",
)

SUCCESS_MARKERS = (
    "完成",
    "已完成",
    "成功",
    "准备视频证据",
    "小视频",
    "已启用",
    "跳过",
)

FAMILY_MARKERS = (
    "bucket-story-video",
    "bucket-ai-video",
    "bucket-video",
    "story-video",
    "ai-video",
    "local-video-bucket",
    "bucket-sync-txt",
    "bucket-evidence",
    "project-evidence",
)


def _text(value):
    return str(value or "").replace("\r", " ").replace("\n", " | ").strip()


def _item_text(item):
    return " ".join(
        part
        for part in (
            _text(item.get("stage")),
            _text(item.get("task_key")),
            _text(item.get("id")),
            _text(item.get("detail")),
        )
        if part
    )


def _item_time(item):
    try:
        return float(item.get("time", 0.0) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def is_accuracy_critical_backend_progress_item(item):
    stage = _text(item.get("stage"))
    detail = _text(item.get("detail"))
    if stage in ACCURACY_CRITICAL_STAGES:
        return True
    lowered = detail.lower()
    return any(marker in detail or marker in lowered for marker in ACCURACY_CRITICAL_MARKERS)


def backend_transport_family(item):
    stage = _text(item.get("stage"))
    task_key = _text(item.get("task_key"))
    item_id = _text(item.get("id"))
    haystack = f"{task_key} {item_id}".lower()
    for marker in FAMILY_MARKERS:
        if marker in haystack:
            return marker
    if stage in RECOVERABLE_TRANSPORT_STAGES and any(marker in _item_text(item) for marker in TRANSPORT_MARKERS):
        return stage
    return ""


def is_recoverable_backend_transport_issue(item):
    if is_accuracy_critical_backend_progress_item(item):
        return False
    stage = _text(item.get("stage"))
    if stage not in RECOVERABLE_TRANSPORT_STAGES:
        return False
    family = backend_transport_family(item)
    if not family:
        return False
    detail = _text(item.get("detail"))
    level = _text(item.get("level")).upper()
    text = _item_text(item)
    has_issue = level == "ERROR" or "失败" in detail or "重试" in detail or "遇到问题" in detail
    has_transport_context = any(marker in text for marker in TRANSPORT_MARKERS)
    return has_issue and has_transport_context


def is_backend_transport_recovering_notice(item):
    if not is_recoverable_backend_transport_issue(item):
        return False
    detail = _text(item.get("detail"))
    return any(marker in detail for marker in RECOVERY_MARKERS)


def is_backend_transport_success(item):
    if is_accuracy_critical_backend_progress_item(item):
        return False
    stage = _text(item.get("stage"))
    if stage not in RECOVERABLE_TRANSPORT_STAGES:
        return False
    family = backend_transport_family(item)
    if not family:
        return False
    detail = _text(item.get("detail"))
    task_key = _text(item.get("task_key")).lower()
    level = _text(item.get("level")).upper()
    if level == "ERROR":
        return False
    if "失败" in detail and "失败 0" not in detail and "失败0" not in detail:
        return False
    try:
        ratio = float(item.get("ratio", 0.0) or 0.0)
    except (TypeError, ValueError):
        ratio = 0.0
    has_success_word = any(marker in detail for marker in SUCCESS_MARKERS)
    has_ready_key = any(marker in task_key for marker in ("ready", "done", "complete", "success"))
    has_count = re.search(r"(\d+)\s*/\s*\1", detail) is not None
    return ratio >= 0.999 or has_ready_key or (has_success_word and has_count)


def has_later_backend_transport_success(item, items):
    if not is_recoverable_backend_transport_issue(item):
        return False
    family = backend_transport_family(item)
    if not family:
        return False
    item_time = _item_time(item)
    item_id = _text(item.get("id"))
    for other in items:
        if other is item:
            continue
        if item_id and _text(other.get("id")) == item_id:
            continue
        if backend_transport_family(other) != family:
            continue
        if _item_time(other) + 0.001 < item_time:
            continue
        if is_backend_transport_success(other):
            return True
    return False


def filter_recovered_backend_transport_issues(items):
    source = [dict(item) for item in list(items or [])]
    return [
        item
        for item in source
        if not (
            is_recoverable_backend_transport_issue(item)
            and has_later_backend_transport_success(item, source)
        )
    ]
