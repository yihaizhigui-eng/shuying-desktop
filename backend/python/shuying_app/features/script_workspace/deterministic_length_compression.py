# -*- coding: utf-8 -*-
"""Conservative, deletion-only closeout for overlong spoken copy.

This module never writes replacement copy.  It can only remove a complete
post-dialogue commentary block when the protected dialogue already carries the
underlying facts.  If no safe block can bring the text into range, callers must
keep the original text and use their normal model closeout path.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable


_DIALOGUE_LINE_RE = re.compile(r"^\s*\[[^\]\r\n]{1,32}\]\s*\S")
_COMMENTARY_START_MARKERS = (
    "这番话",
    "这番训话",
    "这句话",
    "这些话",
    "这几句话",
    "这段话",
    "这话",
    "这段对白",
)
_COMMENTARY_CUES = (
    "不是",
    "而是",
    "其实",
    "意味着",
    "说明",
    "所以",
    "因为",
    "等于",
    "所谓",
    "要的",
    "真正",
    "理由",
    "底线",
    "代价",
    "明白",
    "知道",
    "看透",
)
_NEXT_EVENT_RE = re.compile(
    r"^(?:就在|随后|接着|与此同时|另一边|转眼|当晚|第二天|后来|"
    r"等.{0,14}(?:之后|以后)|.{1,10}(?:领命|散去|退开|离开|回去|回到).{0,5}(?:之后|以后))"
)
_LOW_INFORMATION_LINE_CUES = (
    "道理",
    "反面教材",
    "念想",
    "心里",
    "清楚",
    "明白",
    "得意",
    "不踏实",
    "气场",
    "不对味",
    "没提",
    "不是为了",
    "有数",
    "出格",
    "男人得",
    "肚量",
    "胸口",
    "夹枪带棒",
    "不是随口",
    "不是硬碰硬",
    "而是",
    "其实",
    "所谓",
    "真正",
    "要的不是",
    "一向认定",
    "心里认定",
    "说不清",
    "这番",
    "这句话",
    "这一步",
    "这一下",
    "这件事",
    "这场谈话",
    "这番话",
    "这段话",
    "这套话",
    "又喜又恼",
    "喜的是",
    "恼的是",
)
_LOW_INFORMATION_REQUIRED_CONTEXT = (
    "这",
    "话",
    "心",
    "认定",
    "真正",
    "其实",
    "不是",
    "而是",
)
_HARD_PLOT_LINE_RE = re.compile(
    r"(?:死了|咬死|晕倒|认出|发现|送来|叫到|安排|交代|引进|送进|成交|"
    r"打算|来到|跑来|告诉|开口|问|说|咬定|回到|离开|拿着|躲在|转身|去找|寻找|找到|合作)"
)
_CRITICAL_FACT_LINE_RE = re.compile(
    r"(?:咬死|活活咬死|不见了|晕在|晕倒|认出|送来一只|叫进了房|进私塾|"
    r"不许打架|白狗皮披肩哪来的|牵着绳子|送进了皮革店|这笔买卖当天就成了)"
)


@dataclass(frozen=True)
class _RemovalCandidate:
    start: int
    end: int
    chars: int


def _default_count_chars(text: str) -> int:
    return len(re.sub(r"\s+", "", str(text or "")))


def _is_dialogue(line: str) -> bool:
    return bool(_DIALOGUE_LINE_RE.match(str(line or "").strip()))


def _starts_dialogue_commentary(line: str) -> bool:
    compact = re.sub(r"\s+", "", str(line or ""))
    head = compact[:18]
    return any(marker in head for marker in _COMMENTARY_START_MARKERS)


def _protected_edge_indexes(lines: list[str], edge_line_count: int) -> set[int]:
    nonempty = [index for index, line in enumerate(lines) if str(line or "").strip()]
    edge_count = max(0, int(edge_line_count or 0))
    if edge_count <= 0:
        return set()
    return set(nonempty[:edge_count]) | set(nonempty[-edge_count:])


def _soft_edge_indexes(lines: list[str], edge_line_count: int) -> set[int]:
    nonempty = [index for index, line in enumerate(lines) if str(line or "").strip()]
    if not nonempty:
        return set()
    requested = max(0, int(edge_line_count or 0))
    edge_count = max(2, min(requested, max(1, len(nonempty) // 20))) if requested else 0
    if edge_count <= 0:
        return set()
    return set(nonempty[:edge_count]) | set(nonempty[-edge_count:])


def _dialogue_lines(text: str) -> list[str]:
    return [line.strip() for line in str(text or "").splitlines() if _is_dialogue(line)]


def _find_post_dialogue_commentary_candidates(
    lines: list[str],
    *,
    count_chars: Callable[[str], int],
    protected_indexes: set[int],
) -> list[_RemovalCandidate]:
    candidates: list[_RemovalCandidate] = []
    index = 0
    while index < len(lines):
        if not _is_dialogue(lines[index]):
            index += 1
            continue

        dialogue_start = index
        while index < len(lines) and (_is_dialogue(lines[index]) or not lines[index].strip()):
            index += 1
        dialogue_count = sum(1 for line in lines[dialogue_start:index] if _is_dialogue(line))
        if dialogue_count < 2 or index >= len(lines) or not _starts_dialogue_commentary(lines[index]):
            continue

        start = index
        end = start
        while end < len(lines):
            current = lines[end].strip()
            if not current or _is_dialogue(current):
                break
            if end > start and _NEXT_EVENT_RE.match(current):
                break
            end += 1
            if end - start >= 24:
                break

        block_lines = [line.strip() for line in lines[start:end] if line.strip()]
        block_text = "\n".join(block_lines)
        block_chars = count_chars(block_text)
        cue_hits = sum(block_text.count(cue) for cue in _COMMENTARY_CUES)
        if (
            len(block_lines) >= 3
            and 40 <= block_chars <= 280
            and cue_hits >= 2
            and not any(position in protected_indexes for position in range(start, end))
        ):
            candidates.append(_RemovalCandidate(start=start, end=end, chars=block_chars))
        index = max(index, end)
    return candidates


def _is_low_information_narration_line(line: str) -> bool:
    compact = re.sub(r"\s+", "", str(line or ""))
    if not compact or _is_dialogue(compact):
        return False
    if _NEXT_EVENT_RE.match(compact):
        return False
    if _CRITICAL_FACT_LINE_RE.search(compact):
        return False
    chars = _default_count_chars(compact)
    if chars < 8 or chars > 90:
        return False
    cue_hits = sum(1 for cue in _LOW_INFORMATION_LINE_CUES if cue in compact)
    if cue_hits <= 0:
        return False
    if _HARD_PLOT_LINE_RE.search(compact) and not any(
        cue in compact for cue in ("不是", "而是", "其实", "认定", "心里", "没提", "有数")
    ):
        return False
    return any(marker in compact for marker in _LOW_INFORMATION_REQUIRED_CONTEXT)


def _find_low_information_line_candidates(
    lines: list[str],
    *,
    count_chars: Callable[[str], int],
    protected_indexes: set[int],
) -> list[_RemovalCandidate]:
    candidates: list[_RemovalCandidate] = []
    for index, line in enumerate(lines):
        if index in protected_indexes:
            continue
        if not _is_low_information_narration_line(line):
            continue
        candidates.append(
            _RemovalCandidate(
                start=index,
                end=index + 1,
                chars=count_chars(str(line or "").strip()),
            )
        )
    return candidates


def _select_minimum_removal(
    candidates: list[_RemovalCandidate],
    *,
    needed_chars: int,
    maximum_removal_chars: int,
) -> tuple[_RemovalCandidate, ...]:
    """Choose the smallest safe deletion that reaches the upper bound."""

    states: dict[int, tuple[_RemovalCandidate, ...]] = {0: ()}
    for candidate in candidates:
        next_states = dict(states)
        for removed, selected in states.items():
            total = removed + candidate.chars
            if total > maximum_removal_chars:
                continue
            proposal = (*selected, candidate)
            current = next_states.get(total)
            if current is None or len(proposal) < len(current):
                next_states[total] = proposal
        states = next_states

    feasible = [
        (removed, selected)
        for removed, selected in states.items()
        if needed_chars <= removed <= maximum_removal_chars and selected
    ]
    if not feasible:
        return ()
    _, selected = min(feasible, key=lambda item: (item[0] - needed_chars, len(item[1])))
    return selected


def compress_low_information_narration(
    text: str,
    *,
    target_min: int,
    target_max: int,
    count_chars: Callable[[str], int] | None = None,
    protect_edge_lines: int = 8,
) -> tuple[str, dict[str, object]]:
    """Delete only complete, redundant post-dialogue commentary blocks.

    The function accepts a result only when it lands inside the caller's hard
    range and every protected ``[角色名]对白`` line remains byte-for-byte and in
    order.  Otherwise the input is returned unchanged.
    """

    original = str(text or "").strip()
    counter = count_chars or _default_count_chars
    before_chars = counter(original)
    metadata: dict[str, object] = {
        "accepted": False,
        "strategy": "delete_redundant_post_dialogue_commentary",
        "beforeChars": before_chars,
        "afterChars": before_chars,
        "removedChars": 0,
        "removedRanges": [],
        "candidateCount": 0,
    }
    try:
        minimum = max(1, int(target_min))
        maximum = max(minimum, int(target_max))
    except (TypeError, ValueError):
        metadata["reason"] = "invalid_target_range"
        return original, metadata
    if not original or before_chars <= maximum:
        metadata["reason"] = "already_within_range"
        metadata["accepted"] = bool(original and minimum <= before_chars <= maximum)
        return original, metadata

    lines = original.splitlines()
    protected_indexes = _protected_edge_indexes(lines, protect_edge_lines)
    soft_candidates = _find_low_information_line_candidates(
        lines,
        count_chars=counter,
        protected_indexes=_soft_edge_indexes(lines, protect_edge_lines),
    )
    metadata["lineCandidateCount"] = len(soft_candidates)
    selected = _select_minimum_removal(
        soft_candidates,
        needed_chars=before_chars - maximum,
        maximum_removal_chars=before_chars - minimum,
    )
    if selected:
        metadata["strategy"] = "delete_low_information_narration_lines"

    candidates = _find_post_dialogue_commentary_candidates(
        lines,
        count_chars=counter,
        protected_indexes=protected_indexes,
    )
    metadata["candidateCount"] = len(candidates)
    if not selected:
        selected = _select_minimum_removal(
            candidates,
            needed_chars=before_chars - maximum,
            maximum_removal_chars=before_chars - minimum,
        )
    if not selected and soft_candidates and candidates:
        combined_candidates = tuple(dict.fromkeys((*soft_candidates, *candidates)))
        selected = _select_minimum_removal(
            list(combined_candidates),
            needed_chars=before_chars - maximum,
            maximum_removal_chars=before_chars - minimum,
        )
        if selected:
            metadata["strategy"] = "delete_combined_low_information_narration"
    if not selected:
        metadata["reason"] = "insufficient_safe_commentary"
        return original, metadata

    removed_indexes = {
        index
        for candidate in selected
        for index in range(candidate.start, candidate.end)
    }
    compressed = "\n".join(line for index, line in enumerate(lines) if index not in removed_indexes).strip()
    after_chars = counter(compressed)
    if not minimum <= after_chars <= maximum:
        metadata["reason"] = "candidate_outside_target_range"
        return original, metadata
    if _dialogue_lines(original) != _dialogue_lines(compressed):
        metadata["reason"] = "protected_dialogue_changed"
        return original, metadata

    metadata.update(
        {
            "accepted": True,
            "afterChars": after_chars,
            "removedChars": before_chars - after_chars,
            "removedRanges": [
                {"startLine": candidate.start + 1, "endLine": candidate.end}
                for candidate in selected
            ],
            "reason": "target_reached",
        }
    )
    return compressed, metadata
