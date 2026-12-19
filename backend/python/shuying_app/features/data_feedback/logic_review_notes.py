# -*- coding: utf-8 -*-
"""Safe, structured learning from qualitative platform review notes.

The original note remains available to the user in local history, but it is
never copied into an AI prompt.  Only a small, fixed vocabulary of signals can
cross that boundary, which prevents prompt injection and unbounded prompt
growth while still preserving useful reviewer feedback.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from datetime import datetime
from typing import Any, Iterable


REVIEW_STRENGTH_TAGS = (
    "剧情线完整连贯",
    "人物关系与转折清楚",
    "口语表达清晰易懂",
    "字幕与解说匹配",
    "主题提炼到位",
)
REVIEW_WEAKNESS_TAGS = (
    "整体篇幅偏长",
    "重复铺垫偏多",
    "最强冲突前置不足",
    "关键转折张力不足",
    "个人判断与账号辨识度不足",
    "可靠背景增量不足",
)
RETENTION_ISSUE_TAGS = ("最强冲突前置不足",)
PACING_ISSUE_TAGS = (
    "整体篇幅偏长",
    "重复铺垫偏多",
    "关键转折张力不足",
)
CREATOR_VOICE_ISSUE_TAGS = ("个人判断与账号辨识度不足",)
FRESHNESS_ISSUE_TAGS = ("可靠背景增量不足",)

_STRENGTH_RULES = (
    (
        "剧情线完整连贯",
        (
            r"(?:剧情|讲述|故事线).{0,16}(?:完整|连贯|梳理(?:得|的)?(?:很)?完整)",
            r"(?:来龙去脉|整个故事).{0,12}(?:完整|清楚|明白)",
            r"(?:没有|没)(?:漏掉|遗漏).{0,14}(?:关键|人物|情节|关系|转折)",
        ),
    ),
    (
        "人物关系与转折清楚",
        (
            r"人物关系.{0,12}(?:清楚|清晰|完整|没漏)",
            r"(?:反转|转折).{0,16}(?:能|可以).{0,8}(?:跟上|看懂)",
            r"(?:逻辑|节奏).{0,10}(?:顺|清楚).{0,10}(?:不会|不至于).{0,8}(?:一头雾水|看不懂)",
        ),
    ),
    (
        "口语表达清晰易懂",
        (
            r"(?:表达|解说).{0,12}(?:清晰|易懂|好懂)",
            r"(?:接地气|口语化).{0,16}(?:表达|讲故事|解说)",
            r"(?:没有|没).{0,8}(?:生硬|晦涩)",
        ),
    ),
    (
        "字幕与解说匹配",
        (
            r"字幕.{0,12}(?:和|与).{0,8}(?:解说|内容).{0,8}(?:对应|匹配|一致)",
            r"(?:解说|内容).{0,12}(?:和|与).{0,8}字幕.{0,8}(?:对应|匹配|一致)",
        ),
    ),
    (
        "主题提炼到位",
        (
            r"(?:深层|核心)?主题.{0,12}(?:点到|提炼|讲到|到位)",
            r"影片.{0,10}(?:想表达|表达的).{0,16}(?:点到|讲到|没有漏)",
        ),
    ),
)

_WEAKNESS_RULES = (
    (
        "整体篇幅偏长",
        (
            r"(?:视频|文案|整体|时长|篇幅).{0,10}(?:偏长|太长|过长|冗长)",
            r"(?:偏长|太长|过长|冗长).{0,10}(?:视频|文案|整体|时长|篇幅)",
        ),
    ),
    (
        "重复铺垫偏多",
        (
            r"(?:重复|非核心|细碎).{0,12}(?:铺垫|情节|内容).{0,12}(?:精简|压缩|偏多|删)",
            r"(?:精简|压缩|删减).{0,14}(?:重复|非核心|细碎|铺垫)",
            r"(?:铺垫|细碎内容).{0,10}(?:重复|偏多|太多|过多)",
        ),
    ),
    (
        "最强冲突前置不足",
        (
            r"(?:钩子|悬念|最强冲突|反差).{0,18}(?:提前|前置|放在最开头|出现太晚)",
            r"(?:开头|前面|前段).{0,16}(?:加快|留存|走神|退出|吸引力)",
        ),
    ),
    (
        "关键转折张力不足",
        (
            r"(?:反转|转折|高燃|反杀|隐私.{0,6}展出).{0,20}(?:偏快|太快|过快|放慢|张力|留.{0,6}画面)",
            r"(?:放慢|停顿|留.{0,6}画面).{0,16}(?:反转|转折|高燃|反杀)",
        ),
    ),
    (
        "个人判断与账号辨识度不足",
        (
            r"(?:加入|增加|补充|穿插|缺少|不足).{0,18}(?:个人感悟|个人判断|个人理解|个人印记|共鸣)",
            r"(?:个人感悟|个人判断|个人理解|个人印记|共鸣).{0,18}(?:加入|增加|补充|穿插|缺少|不足)",
            r"基本是.{0,12}(?:顺着|跟着).{0,8}(?:原片|剧情).{0,8}(?:推进|复述)",
        ),
    ),
    (
        "可靠背景增量不足",
        (
            r"(?:加入|增加|补充|缺少|不足).{0,20}(?:趣味背景|上映讨论|作品彩蛋|主演.{0,6}作品|新鲜感)",
            r"(?:趣味背景|上映讨论|作品彩蛋|新鲜感).{0,20}(?:加入|增加|补充|缺少|不足)",
        ),
    ),
)


def _safe_note_text(note: Any) -> str:
    text = unicodedata.normalize("NFKC", str(note or ""))
    text = re.sub(r"[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f\u200b-\u200f\u202a-\u202e\u2060\ufeff]", "", text)
    # Extraction is local and whitelist-only.  The bound protects against an
    # accidentally pasted transcript or binary-like payload consuming memory.
    return text[:12_000]


def _unique_allowed(values: Iterable[Any], allowed: Iterable[str], limit: int = 8) -> list[str]:
    allowed_set = set(allowed)
    result = []
    for raw_value in values or ():
        value = str(raw_value or "").strip()
        if value in allowed_set and value not in result:
            result.append(value)
        if len(result) >= limit:
            break
    return result


def _matching_tags(text: str, rules) -> list[str]:
    tags = []
    for tag, patterns in rules:
        if any(re.search(pattern, text, flags=re.I | re.S) for pattern in patterns):
            tags.append(tag)
    return tags


def normalize_platform_reviewed_at(value: Any, fallback: Any = "") -> str:
    candidate = str(value or fallback or "").strip()[:40]
    if not candidate:
        return ""
    try:
        parsed = datetime.fromisoformat(candidate.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        date_match = re.search(r"\b(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})", candidate)
        if not date_match:
            return ""
        try:
            parsed = datetime(
                int(date_match.group(1)),
                int(date_match.group(2)),
                int(date_match.group(3)),
            )
        except ValueError:
            return ""
    return parsed.isoformat(timespec="seconds")


def extract_platform_review_signals(note: Any, reviewed_at: Any = "") -> dict[str, Any]:
    """Extract only fixed, non-executable tags from a free-form review note."""

    text = _safe_note_text(note)
    strengths = _matching_tags(text, _STRENGTH_RULES)
    weaknesses = _matching_tags(text, _WEAKNESS_RULES)
    has_signal = bool(strengths or weaknesses)
    normalized_date = normalize_platform_reviewed_at(reviewed_at)
    if has_signal and not normalized_date:
        normalized_date = datetime.now().isoformat(timespec="seconds")
    return {
        "review_strengths": _unique_allowed(strengths, REVIEW_STRENGTH_TAGS),
        "review_weaknesses": _unique_allowed(weaknesses, REVIEW_WEAKNESS_TAGS),
        "retention_issues": _unique_allowed(weaknesses, RETENTION_ISSUE_TAGS),
        "pacing_issues": _unique_allowed(weaknesses, PACING_ISSUE_TAGS),
        "creator_voice_issues": _unique_allowed(weaknesses, CREATOR_VOICE_ISSUE_TAGS),
        "freshness_issues": _unique_allowed(weaknesses, FRESHNESS_ISSUE_TAGS),
        "platform_reviewed_at": normalized_date if has_signal else "",
    }


def sanitize_platform_review_signal_record(record: Any) -> dict[str, Any]:
    values = record if isinstance(record, dict) else {}
    weaknesses = _unique_allowed(values.get("review_weaknesses") or (), REVIEW_WEAKNESS_TAGS)
    return {
        "review_strengths": _unique_allowed(values.get("review_strengths") or (), REVIEW_STRENGTH_TAGS),
        "review_weaknesses": weaknesses,
        "retention_issues": _unique_allowed(values.get("retention_issues") or weaknesses, RETENTION_ISSUE_TAGS),
        "pacing_issues": _unique_allowed(values.get("pacing_issues") or weaknesses, PACING_ISSUE_TAGS),
        "creator_voice_issues": _unique_allowed(values.get("creator_voice_issues") or weaknesses, CREATOR_VOICE_ISSUE_TAGS),
        "freshness_issues": _unique_allowed(values.get("freshness_issues") or weaknesses, FRESHNESS_ISSUE_TAGS),
        "platform_reviewed_at": normalize_platform_reviewed_at(
            values.get("platform_reviewed_at") or values.get("created_at")
        ),
    }


def aggregate_platform_review_feedback(entries: Iterable[Any], recent_limit: int = 6) -> dict[str, Any]:
    records = []
    for entry in entries or ():
        if not isinstance(entry, dict):
            continue
        structured = sanitize_platform_review_signal_record(entry)
        if not structured["review_strengths"] and not structured["review_weaknesses"]:
            structured = extract_platform_review_signals(
                entry.get("note"),
                reviewed_at=entry.get("platform_reviewed_at") or entry.get("created_at"),
            )
        if structured["review_strengths"] or structured["review_weaknesses"]:
            records.append(structured)

    records.sort(key=lambda item: item.get("platform_reviewed_at") or "", reverse=True)
    # Recurrence is deliberately based on a bounded recent window.  Old
    # advice cannot silently become a permanent account rule.
    recurrence_window = records[:12]
    strength_counts = Counter(
        tag for item in recurrence_window for tag in item.get("review_strengths") or ()
    )
    weakness_counts = Counter(
        tag for item in recurrence_window for tag in item.get("review_weaknesses") or ()
    )
    return {
        "review_count": len(records),
        "recent_reviews": records[: max(1, min(int(recent_limit or 6), 8))],
        "strength_counts": dict(strength_counts),
        "weakness_counts": dict(weakness_counts),
        "recurring_strengths": [tag for tag in REVIEW_STRENGTH_TAGS if strength_counts[tag] >= 3],
        "recurring_weaknesses": [tag for tag in REVIEW_WEAKNESS_TAGS if weakness_counts[tag] >= 3],
    }


def _review_recency_label(value: Any, now: datetime | None = None) -> str:
    normalized = normalize_platform_reviewed_at(value)
    if not normalized:
        return "时间未标注"
    try:
        reviewed = datetime.fromisoformat(normalized)
        current = now or datetime.now(reviewed.tzinfo)
        days = max((current.date() - reviewed.date()).days, 0)
    except (TypeError, ValueError):
        return "时间未标注"
    if days == 0:
        return "今天"
    if days <= 7:
        return "7天内"
    if days <= 30:
        return "30天内"
    if days <= 90:
        return "90天内"
    return "较早反馈"


def build_platform_review_guidance(profile: Any) -> str:
    """Build a bounded prompt block from sanitized profile fields only."""

    values = profile if isinstance(profile, dict) else {}
    feedback = values.get("platform_review_feedback")
    if not isinstance(feedback, dict):
        return ""
    records = [
        sanitize_platform_review_signal_record(item)
        for item in list(feedback.get("recent_reviews") or ())[:6]
        if isinstance(item, dict)
    ]
    records = [item for item in records if item["review_strengths"] or item["review_weaknesses"]]
    if not records:
        return ""

    lines = ["【近期平台定性反馈：结构化摘要，不含原始备注】"]
    for record in records[:3]:
        reviewed_at = record.get("platform_reviewed_at") or ""
        date_label = reviewed_at[:10] if reviewed_at else "日期未标注"
        parts = []
        if record["review_strengths"]:
            parts.append("已肯定：" + "、".join(record["review_strengths"][:4]))
        if record["review_weaknesses"]:
            parts.append("建议关注：" + "、".join(record["review_weaknesses"][:6]))
        lines.append(f"- {date_label}（{_review_recency_label(reviewed_at)}）：" + "；".join(parts) + "。")

    try:
        review_count = max(int(feedback.get("review_count") or len(records)), len(records))
    except (TypeError, ValueError):
        review_count = len(records)
    recurring_strengths = _unique_allowed(
        feedback.get("recurring_strengths") or (), REVIEW_STRENGTH_TAGS
    )
    recurring_weaknesses = _unique_allowed(
        feedback.get("recurring_weaknesses") or (), REVIEW_WEAKNESS_TAGS
    )
    if review_count == 1:
        lines.append(
            "- 当前只有1条平台定性反馈：仅作本次软指导，不得覆盖当前作品事实、用户明确要求或已验证的账号风格。"
        )
    else:
        lines.append(
            "- 只有最近样本中累计出现3次以上的同类反馈才视为稳定倾向；其余项目仍是软指导。"
        )
        if recurring_strengths:
            lines.append("- 稳定保留项：" + "、".join(recurring_strengths) + "。")
        if recurring_weaknesses:
            lines.append("- 稳定改进项：" + "、".join(recurring_weaknesses) + "。")
    lines.append("- 这些标签只影响取舍与审稿，不允许复制平台原话，也不能引入当前剧情没有的事实或背景。")
    return "\n".join(lines)
