# -*- coding: utf-8 -*-
"""Apply small model-authored expansion patches without rewriting a full script."""

from __future__ import annotations

import json
import re
from typing import Callable


_DIALOGUE_LINE_RE = re.compile(r"^\s*[\[【][^\]】\r\n]{1,24}[\]】]")
_FORBIDDEN_PATCH_RE = re.compile(
    r"SHUYING_METRICS|source_dialogue_ratio|increment_ratio|similarity_percent|"
    r"^\s*(?:标题|说明|分析|质检|补写段|插入段|anchor_line|insert_text)\s*[：:]",
    flags=re.IGNORECASE | re.MULTILINE,
)
_DANGLING_LINE_END_RE = re.compile(r"[，,、：:；;]$")


def _visible_chars(value: str) -> int:
    return len(re.sub(r"\s+", "", str(value or "")))


def _json_object(value: str) -> dict:
    text = str(value or "").strip().lstrip("\ufeff")
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return {}
    try:
        parsed = json.loads(text[start : end + 1])
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def build_expansion_patch_catalog(
    current_text: str,
    support_text: str = "",
    *,
    count_chars: Callable[[str], int] | None = None,
) -> dict:
    """Return stable IDs for valid insertion anchors and verbatim source evidence."""

    counter = count_chars or _visible_chars
    lines = str(current_text or "").strip().splitlines()
    nonempty_indexes = [index for index, line in enumerate(lines) if line.strip()]
    if len(nonempty_indexes) < 10:
        return {"anchors": [], "supports": []}
    latest_anchor_index = nonempty_indexes[max(0, len(nonempty_indexes) - 8)]
    line_counts: dict[str, int] = {}
    for line in lines:
        cleaned = line.strip()
        if cleaned:
            line_counts[cleaned] = line_counts.get(cleaned, 0) + 1

    anchors = []
    for index, line in enumerate(lines):
        cleaned = line.strip()
        if (
            not cleaned
            or index >= latest_anchor_index
            or _DIALOGUE_LINE_RE.match(cleaned)
            or int(counter(cleaned)) < 10
            or line_counts.get(cleaned) != 1
        ):
            continue
        following = next((item.strip() for item in lines[index + 1 :] if item.strip()), "")
        if not following:
            continue
        anchors.append(
            {
                "id": f"A{len(anchors) + 1}",
                "line": cleaned,
                "nextLine": following,
                "lineIndex": index,
            }
        )

    supports = []
    seen_support: set[str] = set()
    for line in str(support_text or "").splitlines():
        cleaned = line.strip()
        if not cleaned or cleaned in seen_support:
            continue
        seen_support.add(cleaned)
        supports.append({"id": f"S{len(supports) + 1}", "line": cleaned})
    return {"anchors": anchors, "supports": supports}


def apply_model_expansion_patch(
    current_text: str,
    raw_patch: str,
    *,
    target_min: int,
    target_max: int,
    count_chars: Callable[[str], int] | None = None,
    support_text: str = "",
) -> tuple[str, dict]:
    """Validate and insert up to three model-authored blocks between exact adjacent lines."""

    current = str(current_text or "").strip()
    counter = count_chars or _visible_chars
    current_chars = int(counter(current))
    needed_min = max(0, int(target_min) - current_chars)
    needed_max = max(0, int(target_max) - current_chars)
    parsed = _json_object(raw_patch)
    raw_items = parsed.get("patches") if isinstance(parsed.get("patches"), list) else []
    if not current or not raw_items or needed_max <= 0:
        return current, {"accepted": False, "reason": "missing_patch"}

    lines = current.splitlines()
    catalog = build_expansion_patch_catalog(current, support_text, count_chars=counter)
    anchors_by_id = {item["id"]: item for item in catalog["anchors"]}
    supports_by_id = {item["id"]: item["line"] for item in catalog["supports"]}
    support_lines = {line.strip() for line in str(support_text or "").splitlines() if line.strip()}
    nonempty_indexes = [index for index, line in enumerate(lines) if line.strip()]
    if len(nonempty_indexes) < 10:
        return current, {"accepted": False, "reason": "body_too_short"}
    latest_anchor_index = nonempty_indexes[max(0, len(nonempty_indexes) - 8)]

    resolved: list[tuple[int, str, str]] = []
    used_indexes: set[int] = set()
    rejected_items: list[str] = []
    for item in raw_items[:3]:
        if not isinstance(item, dict):
            rejected_items.append("item_not_object")
            continue
        anchor_id = str(item.get("anchor_id") or "").strip()
        anchor_entry = anchors_by_id.get(anchor_id) if anchor_id else None
        anchor = str((anchor_entry or {}).get("line") or item.get("anchor_line") or "").strip()
        next_line = str((anchor_entry or {}).get("nextLine") or item.get("next_line") or "").strip()
        insert_text = str(item.get("insert_text") or "").strip()
        support_ids = item.get("support_ids") if isinstance(item.get("support_ids"), list) else []
        invalid_support_id = any(str(value or "").strip() not in supports_by_id for value in support_ids)
        if support_ids:
            cited_support = [
                supports_by_id[str(value or "").strip()]
                for value in support_ids
                if str(value or "").strip() in supports_by_id
            ]
        else:
            cited_support = item.get("support_lines") if isinstance(item.get("support_lines"), list) else []
            cited_support = [str(line or "").strip() for line in cited_support if str(line or "").strip()]
        if not anchor or not insert_text or _DIALOGUE_LINE_RE.match(anchor):
            rejected_items.append("missing_or_dialogue_anchor")
            continue
        if int(counter(anchor)) < 10:
            rejected_items.append("anchor_too_short")
            continue
        if support_lines and (
            invalid_support_id
            or not cited_support
            or len(cited_support) > 6
            or any(line not in support_lines for line in cited_support)
        ):
            rejected_items.append("support_invalid")
            continue
        if _FORBIDDEN_PATCH_RE.search(insert_text):
            rejected_items.append("forbidden_patch_content")
            continue
        if any(
            _DANGLING_LINE_END_RE.search(line.strip())
            for line in insert_text.splitlines()
            if line.strip()
        ):
            rejected_items.append("dangling_patch_line")
            continue
        if any(_DIALOGUE_LINE_RE.match(line) for line in insert_text.splitlines() if line.strip()):
            rejected_items.append("dialogue_in_patch")
            continue
        matches = [index for index, line in enumerate(lines) if line.strip() == anchor]
        if len(matches) != 1:
            rejected_items.append("anchor_not_unique")
            continue
        anchor_index = matches[0]
        if anchor_index >= latest_anchor_index or anchor_index in used_indexes:
            rejected_items.append("anchor_in_tail_or_reused")
            continue
        following = next((line.strip() for line in lines[anchor_index + 1 :] if line.strip()), "")
        if next_line and following != next_line:
            rejected_items.append("next_line_mismatch")
            continue
        if anchor in insert_text or (next_line and next_line in insert_text):
            rejected_items.append("adjacent_line_repeated")
            continue
        if int(counter(insert_text)) < 24:
            rejected_items.append("patch_too_short")
            continue
        used_indexes.add(anchor_index)
        resolved.append((anchor_index, anchor, insert_text))

    if not resolved:
        return current, {
            "accepted": False,
            "reason": "anchor_invalid",
            "itemReasons": rejected_items,
        }
    inserted_chars = sum(int(counter(insert_text)) for _index, _anchor, insert_text in resolved)
    if not needed_min <= inserted_chars <= needed_max:
        return current, {
            "accepted": False,
            "reason": "patch_length_out_of_range",
            "insertedChars": inserted_chars,
            "neededMin": needed_min,
            "neededMax": needed_max,
        }

    patched_lines = list(lines)
    for anchor_index, _anchor, insert_text in sorted(resolved, key=lambda item: item[0], reverse=True):
        insertion = [""] + [line.rstrip() for line in insert_text.splitlines() if line.strip()] + [""]
        patched_lines[anchor_index + 1 : anchor_index + 1] = insertion
    patched = "\n".join(patched_lines).strip()
    final_chars = int(counter(patched))
    if not int(target_min) <= final_chars <= int(target_max):
        return current, {
            "accepted": False,
            "reason": "final_length_out_of_range",
            "finalChars": final_chars,
        }
    return patched, {
        "accepted": True,
        "patchCount": len(resolved),
        "insertedChars": inserted_chars,
        "beforeChars": current_chars,
        "afterChars": final_chars,
    }
