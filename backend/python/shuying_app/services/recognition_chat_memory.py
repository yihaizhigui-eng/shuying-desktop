# -*- coding: utf-8 -*-
"""Durable context helpers for the PC video-recognition chat bridge."""

from __future__ import annotations

import re
from typing import Any


RECOGNITION_CHAT_CONTEXT_POLICY = "fixed_full_evidence_plus_compressed_history_plus_recent_turns_v1"
MAX_CONTEXT_SUMMARY_CHARS = 6000
RECENT_TURN_COUNT = 4
RECENT_MESSAGE_COUNT = RECENT_TURN_COUNT * 2


_METRICS_RE = re.compile(
    r"<<<SHUYING_METRICS_JSON>>>.*?<<<END_SHUYING_METRICS_JSON>>>",
    re.DOTALL,
)


def compact_text_middle(text: str, limit: int) -> str:
    text = str(text or "").strip()
    limit = max(int(limit or 0), 80)
    if len(text) <= limit:
        return text
    marker = "\n……\n"
    budget = max(limit - len(marker), 40)
    head_len = max(int(budget * 0.64), 32)
    tail_len = max(budget - head_len, 24)
    return f"{text[:head_len].rstrip()}{marker}{text[-tail_len:].lstrip()}"


def strip_internal_metrics(text: str) -> str:
    return _METRICS_RE.sub("", str(text or "")).strip()


def normalize_recognition_chat_messages(messages: Any) -> list[dict[str, Any]]:
    if not isinstance(messages, list):
        return []
    normalized: list[dict[str, Any]] = []
    previous_key: tuple[str, str] | None = None
    for item in messages:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "").strip()
        if role not in {"user", "assistant"}:
            continue
        content = strip_internal_metrics(str(item.get("content") or "")).strip()
        if not content:
            continue
        key = (role, content)
        if key == previous_key:
            continue
        previous_key = key
        normalized.append(
            {
                "role": role,
                "content": content,
                "script": bool(item.get("script")),
                "time": str(item.get("time") or ""),
            }
        )
    return normalized


def _assistant_digest(text: str, limit: int = 560) -> str:
    text = strip_internal_metrics(text)
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    if not lines:
        return ""
    if len(text) <= limit:
        return compact_text_middle(" / ".join(lines), limit)
    head = " / ".join(lines[:3])
    tail = " / ".join(lines[-2:]) if len(lines) > 3 else ""
    digest = head if not tail else f"{head} …… {tail}"
    return compact_text_middle(digest, limit)


def _message_turns(messages: list[dict[str, Any]]) -> list[dict[str, str]]:
    turns: list[dict[str, str]] = []
    current_user = ""
    assistant_parts: list[str] = []
    for item in messages:
        role = item.get("role")
        content = str(item.get("content") or "").strip()
        if not content:
            continue
        if role == "user":
            if current_user or assistant_parts:
                turns.append({"user": current_user, "assistant": "\n".join(assistant_parts).strip()})
            current_user = content
            assistant_parts = []
        elif role == "assistant":
            assistant_parts.append(content)
    if current_user or assistant_parts:
        turns.append({"user": current_user, "assistant": "\n".join(assistant_parts).strip()})
    return turns


def build_recognition_chat_context_summary(
    messages: Any,
    existing_summary: str = "",
    *,
    max_chars: int = MAX_CONTEXT_SUMMARY_CHARS,
    recent_turns: int = RECENT_TURN_COUNT,
) -> str:
    normalized = normalize_recognition_chat_messages(messages)
    existing_summary = str(existing_summary or "").strip()
    max_chars = max(int(max_chars or MAX_CONTEXT_SUMMARY_CHARS), 600)
    turns = _message_turns(normalized)
    if recent_turns > 0 and len(turns) > recent_turns:
        turns = turns[: -recent_turns]
    elif recent_turns > 0:
        turns = []

    if not turns:
        return compact_text_middle(existing_summary, max_chars) if existing_summary else ""

    lines = [
        "【右侧识别对话压缩记忆】",
        "用途：继承用户已经确认的改法、禁忌和连续修改方向；电影事实仍以完整识别资料为准。",
    ]
    start_index = max(len(turns) - 24, 0)
    for offset, turn in enumerate(turns[start_index:], start=start_index + 1):
        user_text = compact_text_middle(turn.get("user", ""), 520)
        assistant_text = _assistant_digest(turn.get("assistant", ""), 520)
        if user_text:
            lines.append(f"- 第{offset}轮用户要求：{user_text}")
        if assistant_text:
            lines.append(f"  助手结果摘要：{assistant_text}")
    return compact_text_middle("\n".join(lines), max_chars)


def build_recognition_chat_history_messages(
    messages: Any,
    *,
    recent_message_count: int = RECENT_MESSAGE_COUNT,
) -> list[dict[str, Any]]:
    normalized = normalize_recognition_chat_messages(messages)
    recent_message_count = max(int(recent_message_count or RECENT_MESSAGE_COUNT), 2)
    recent = normalized[-recent_message_count:]
    history: list[dict[str, Any]] = []
    for item in recent:
        role = str(item.get("role") or "")
        limit = 1400 if role == "user" else 1800
        history.append(
            {
                "role": role,
                "content": compact_text_middle(str(item.get("content") or ""), limit),
                "contextLimit": limit,
            }
        )
    return history


def build_recognition_evidence_reference(
    recognized_text: str,
    *,
    max_chars: int | None = None,
    threshold_chars: int | None = None,
) -> tuple[str, bool]:
    _ = (max_chars, threshold_chars)
    text = str(recognized_text or "")
    if not text.strip():
        return "", False
    return text, False


def build_recognition_chat_context_fields(
    messages: Any,
    existing_summary: str = "",
) -> dict[str, Any]:
    summary = build_recognition_chat_context_summary(messages, existing_summary)
    history = build_recognition_chat_history_messages(messages)
    return {
        "contextSummary": summary,
        "contextSummaryChars": len(summary),
        "contextPolicy": RECOGNITION_CHAT_CONTEXT_POLICY,
        "historyMessageCount": len(history),
    }
