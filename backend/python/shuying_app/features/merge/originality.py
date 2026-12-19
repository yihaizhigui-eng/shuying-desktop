# -*- coding: utf-8 -*-
"""Deterministic originality checks for the two-in-one copywriting flow."""

from __future__ import annotations

import re
import unicodedata
from typing import Any


MAIN_VERBATIM_MIN_CHARS = 18
SECONDARY_VERBATIM_MIN_CHARS = 16
MAX_ORIGINALITY_ISSUES = 6
_PROTECTED_DIALOGUE_LINE_RE = re.compile(r"^\s*[\[【][^\]】\r\n]{1,40}[\]】]\s*\S+")


def strip_merge_protected_dialogue_lines(text: str) -> str:
    """Dialogue is evidence that must remain verbatim, not narration plagiarism."""

    return "\n".join(
        line
        for line in re.sub(r"\r\n?", "\n", str(text or "")).splitlines()
        if not _PROTECTED_DIALOGUE_LINE_RE.match(line)
    )


def normalize_merge_originality_text(text: str) -> str:
    value = unicodedata.normalize("NFKC", str(text or "")).lower()
    value = re.sub(
        r"<<<SHUYING_METRICS_JSON>>>[\s\S]*?<<<END_SHUYING_METRICS_JSON>>>",
        "",
        value,
    )
    value = re.sub(r"```(?:txt|text|markdown|json)?|```", "", value, flags=re.I)
    value = re.sub(r"[ \t\r\n\u00a0\u1680\u180e\u2000-\u200f\u2028\u2029\u202f\u205f\u2060\ufeff\u3000]+", "", value)
    value = re.sub(r"[^\w\u4e00-\u9fff]+", "", value)
    return value.replace("_", "")


def _is_low_signal(value: str) -> bool:
    if not value:
        return True
    unique_chars = set(value)
    if len(unique_chars) <= 3:
        return True
    digits = sum(1 for char in value if char.isdigit())
    return digits >= max(10, int(len(value) * 0.72))


def _extend_match(source: str, result: str, source_at: int, result_at: int, size: int) -> tuple[int, str]:
    left = 0
    while source_at - left - 1 >= 0 and result_at - left - 1 >= 0:
        if source[source_at - left - 1] != result[result_at - left - 1]:
            break
        left += 1
    right = 0
    while source_at + size + right < len(source) and result_at + size + right < len(result):
        if source[source_at + size + right] != result[result_at + size + right]:
            break
        right += 1
    span = source[source_at - left: source_at + size + right]
    return source_at + size + right, span


def repeated_merge_spans(source_text: str, result_text: str, *, min_chars: int, limit: int = 3) -> list[dict[str, Any]]:
    source = normalize_merge_originality_text(strip_merge_protected_dialogue_lines(source_text))
    result = normalize_merge_originality_text(strip_merge_protected_dialogue_lines(result_text))
    if len(source) < min_chars or len(result) < min_chars:
        return []

    hits: list[dict[str, Any]] = []
    seen: set[str] = set()
    position = 0
    step = 3
    while position <= len(source) - min_chars and len(hits) < limit:
        needle = source[position: position + min_chars]
        if _is_low_signal(needle):
            position += step
            continue
        result_at = result.find(needle)
        if result_at < 0:
            position += step
            continue
        next_position, span = _extend_match(source, result, position, result_at, min_chars)
        if len(span) >= min_chars and not _is_low_signal(span):
            signature = span[: min(48, len(span))]
            if signature not in seen:
                seen.add(signature)
                hits.append(
                    {
                        "chars": len(span),
                        "snippet": span[:90],
                    }
                )
        position = max(position + step, next_position)
    return hits


def audit_merge_originality(
    *,
    main_text: str,
    secondary_text: str,
    result_text: str,
    main_min_chars: int = MAIN_VERBATIM_MIN_CHARS,
    secondary_min_chars: int = SECONDARY_VERBATIM_MIN_CHARS,
) -> dict[str, Any]:
    """Block exact source sentence spans while allowing main-draft structure control.

    二合一可以继承主文案的叙事顺序和信息骨架，原片对白则必须逐字保留。
    本检查只检查普通旁白的确定性短句/长片段照搬，不尝试判断对白或语义相似。
    """
    issues: list[dict[str, Any]] = []
    main_hits = repeated_merge_spans(main_text, result_text, min_chars=main_min_chars, limit=3)
    secondary_hits = repeated_merge_spans(secondary_text, result_text, min_chars=secondary_min_chars, limit=3)

    if main_hits:
        longest = max(int(item.get("chars") or 0) for item in main_hits)
        issues.append(
            {
                "code": "main_verbatim_overlap",
                "message": "检测到成稿连续照搬主文案原句",
                "severity": "error",
                "location": "二合一原创重组检查",
                "expected": f"主文案只控框架和顺序，不出现连续 {main_min_chars} 字以上原句照搬",
                "actual": f"最长重复 {longest} 字：{main_hits[0].get('snippet', '')}",
                "repair_action": "保留主文案事实链和段落顺序，按新的叙述视角、句式和停顿重讲。",
                "matches": main_hits,
            }
        )
    if secondary_hits:
        longest = max(int(item.get("chars") or 0) for item in secondary_hits)
        issues.append(
            {
                "code": "secondary_verbatim_overlap",
                "message": "检测到成稿连续照搬辅文案原句",
                "severity": "error",
                "location": "二合一原创重组检查",
                "expected": f"辅文案只取一段素材和角度，不出现连续 {secondary_min_chars} 字以上原句照搬",
                "actual": f"最长重复 {longest} 字：{secondary_hits[0].get('snippet', '')}",
                "repair_action": "只保留辅文案那一段素材的信息点，改成新的口播表达、节奏和转场，不能搬运原句。",
                "matches": secondary_hits,
            }
        )

    metrics = {
        "mainVerbatimOverlapCount": len(main_hits),
        "main_verbatim_overlap_count": len(main_hits),
        "secondaryVerbatimOverlapCount": len(secondary_hits),
        "secondary_verbatim_overlap_count": len(secondary_hits),
        "mainVerbatimOverlapMaxChars": max([int(item.get("chars") or 0) for item in main_hits] or [0]),
        "main_verbatim_overlap_max_chars": max([int(item.get("chars") or 0) for item in main_hits] or [0]),
        "secondaryVerbatimOverlapMaxChars": max([int(item.get("chars") or 0) for item in secondary_hits] or [0]),
        "secondary_verbatim_overlap_max_chars": max([int(item.get("chars") or 0) for item in secondary_hits] or [0]),
    }
    return {
        "blocking": bool(issues),
        "issues": issues[:MAX_ORIGINALITY_ISSUES],
        "metrics": metrics,
    }
