# -*- coding: utf-8 -*-
"""Deterministic over-length compaction for one-shot merge copywriting.

This module never authors replacement prose.  It only removes complete,
non-dialogue sentence groups from the middle of an already completed response,
preserving the opening band, protected dialogue and the dedicated ending band.
"""

from __future__ import annotations

import re
from typing import Any


_TERMINAL_RE = re.compile(r"[。！？!?；;]$")
_DIALOGUE_RE = re.compile(r"^\[[^\]\r\n]{1,32}\]")
_ABSTRACT_EXPLANATION_RE = re.compile(
    r"这(?:也|就|才)?(?:意味着|说明|表明)|换句话说|说到底|归根结底|真正.{0,10}(?:是|在于)|"
    r"最.{0,10}的地方|问题(?:在于|来了)|看似|其实|本质上|他(?:也)?明白|心里清楚|"
    r"不是.{0,24}而是|之所以.{0,24}是因为"
)
_KEY_EVENT_RE = re.compile(
    r"随后|紧接着|没过多久|第二天|当天|回到|来到|赶到|发现|看见|听见|决定|命令|"
    r"开始|停止|拒绝|答应|抓住|放走|扣下|开枪|撤退|见面|谈判|最终|最后|结局|真相"
)


def _visible_chars(text: Any) -> int:
    return len(re.sub(r"\s+", "", str(text or "")))


def _normalize_for_overlap(text: str) -> str:
    return re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", str(text or "")).lower()


def _sentence_units(text: str) -> list[str]:
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    units: list[str] = []
    pending: list[str] = []
    for line in lines:
        if pending and _DIALOGUE_RE.match(line):
            units.append("\n".join(pending))
            pending = []
        pending.append(line)
        if _DIALOGUE_RE.match(line) or _TERMINAL_RE.search(line):
            units.append("\n".join(pending))
            pending = []
    if pending:
        units.append("\n".join(pending))
    return units


def _source_overlap_ratio(unit: str, source_normalized: str, width: int = 4) -> float:
    current = _normalize_for_overlap(unit)
    if not current or not source_normalized:
        return 0.0
    if len(current) < width:
        return 1.0 if current in source_normalized else 0.0
    chunks = [current[index:index + width] for index in range(0, len(current) - width + 1, width)]
    if not chunks:
        return 0.0
    return sum(1 for chunk in chunks if chunk in source_normalized) / len(chunks)


def compact_merge_to_length_contract(
    text: str,
    *,
    source_text: str = "",
    min_chars: int = 0,
    max_chars: int = 0,
) -> tuple[str, dict[str, Any]]:
    """Remove complete middle narration units until the result fits max_chars."""
    original = str(text or "").strip()
    original_chars = _visible_chars(original)
    report: dict[str, Any] = {
        "applied": False,
        "originalChars": original_chars,
        "resultChars": original_chars,
        "removedChars": 0,
        "removedUnitCount": 0,
        "removedUnits": [],
        "withinRange": not max_chars or original_chars <= max_chars,
    }
    if not original or max_chars <= 0 or original_chars <= max_chars:
        return original, report

    units = _sentence_units(original)
    if len(units) < 6:
        return original, report
    unit_chars = [_visible_chars(unit) for unit in units]
    prefix_protect_chars = max(240, min(520, int(max(min_chars, 1) * 0.18)))
    ending_protect_chars = max(300, min(560, int(max(max_chars, 1) * 0.18)))

    starts: list[int] = []
    cursor = 0
    for count in unit_chars:
        starts.append(cursor)
        cursor += count
    ending_floor = max(0, original_chars - ending_protect_chars)
    source_normalized = _normalize_for_overlap(source_text)
    candidates: list[tuple[float, int]] = []
    for index, unit in enumerate(units):
        start = starts[index]
        end = start + unit_chars[index]
        if start < prefix_protect_chars or end > ending_floor:
            continue
        if _DIALOGUE_RE.search(unit):
            continue
        overlap = _source_overlap_ratio(unit, source_normalized)
        score = (1.0 - overlap) * 35.0
        if _ABSTRACT_EXPLANATION_RE.search(unit):
            score += 55.0
        if _KEY_EVENT_RE.search(unit):
            score -= 30.0
        score += min(unit_chars[index], 80) / 8.0
        # Prefer the middle third, keeping entry and ending continuity intact.
        position = (start + end) / 2.0 / max(original_chars, 1)
        score += max(0.0, 1.0 - abs(position - 0.52) * 2.0) * 12.0
        candidates.append((score, index))

    removed: set[int] = set()
    remaining_chars = original_chars
    lower_bound = max(0, int(min_chars or 0))
    for _score, index in sorted(candidates, reverse=True):
        if remaining_chars <= max_chars:
            break
        count = unit_chars[index]
        if remaining_chars - count < lower_bound:
            continue
        removed.add(index)
        remaining_chars -= count

    if not removed or remaining_chars > max_chars:
        return original, report
    compacted = "\n".join(unit for index, unit in enumerate(units) if index not in removed).strip()
    compacted_chars = _visible_chars(compacted)
    if compacted_chars < lower_bound or compacted_chars > max_chars:
        return original, report

    removed_units = [units[index] for index in sorted(removed)]
    report.update(
        {
            "applied": True,
            "resultChars": compacted_chars,
            "removedChars": original_chars - compacted_chars,
            "removedUnitCount": len(removed_units),
            "removedUnits": removed_units,
            "withinRange": True,
        }
    )
    return compacted, report

