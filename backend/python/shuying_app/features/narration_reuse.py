# -*- coding: utf-8 -*-
"""Deterministic guard against copying complete narration lines."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from shuying_app.features.selected.dialogue_blocks import parse_protected_dialogue_line


MIN_REUSED_NARRATION_CHARS = 12
_EFFECTIVE_CHAR_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fffA-Za-z0-9]")


def normalize_narration_reuse_line(text: str) -> str:
    """Return only comparable Chinese, Latin and numeric characters.

    NFKC folds full-width Latin letters and digits.  Whitespace and punctuation
    are presentation details, so they cannot hide an otherwise exact line copy.
    """

    normalized = unicodedata.normalize("NFKC", str(text or ""))
    return "".join(_EFFECTIVE_CHAR_RE.findall(normalized)).lower()


def find_reused_narration_lines(
    source_text: str,
    result_text: str,
    *,
    min_effective_chars: int = MIN_REUSED_NARRATION_CHARS,
) -> list[str]:
    """Find source narration lines copied whole into a generated body.

    Protected ``[角色名]对白``/``【角色名】对白`` lines are deliberately
    excluded on both sides.  The complete normalized source line must survive
    contiguously in one generated narration line.  Adding a short prefix or
    suffix around a copied source line therefore cannot bypass the guard.
    """

    threshold = max(1, int(min_effective_chars or MIN_REUSED_NARRATION_CHARS))
    source_lines: dict[str, str] = {}
    for raw_line in str(source_text or "").splitlines():
        if parse_protected_dialogue_line(raw_line) is not None:
            continue
        key = normalize_narration_reuse_line(raw_line)
        if len(key) < threshold or key in source_lines:
            continue
        source_lines[key] = str(raw_line or "").strip()

    if not source_lines:
        return []

    result_keys = [
        key
        for raw_line in str(result_text or "").splitlines()
        if parse_protected_dialogue_line(raw_line) is None
        if len(key := normalize_narration_reuse_line(raw_line)) >= threshold
    ]
    return [
        line
        for key, line in source_lines.items()
        if any(key in result_key for result_key in result_keys)
    ]


def audit_narration_line_reuse(
    source_text: str,
    result_text: str,
    *,
    min_effective_chars: int = MIN_REUSED_NARRATION_CHARS,
) -> dict[str, Any]:
    """Build a small report suitable for both wash and selected quality gates."""

    reused_lines = find_reused_narration_lines(
        source_text,
        result_text,
        min_effective_chars=min_effective_chars,
    )
    issues: list[str] = []
    if reused_lines:
        preview = " / ".join(line[:48] for line in reused_lines[:3])
        issues.append(
            f"普通旁白整行照抄原稿 {len(reused_lines)} 行，必须重构叙述角度、句式和承接"
            + (f"（示例：{preview}）" if preview else "")
        )
    return {
        "passed": not reused_lines,
        "issues": issues,
        "reused_line_count": len(reused_lines),
        "reused_lines": reused_lines,
        "min_effective_chars": max(1, int(min_effective_chars or MIN_REUSED_NARRATION_CHARS)),
    }
