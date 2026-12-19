# -*- coding: utf-8 -*-
"""Role-name normalization for OCR-confusable subtitle labels."""

from __future__ import annotations

import itertools
import re
from collections import Counter


_ROLE_CONFUSABLE_GROUPS = (
    "莹盈瑩萤荧",
    "齐奇祁琪琦",
    "琳林霖",
)
_ROLE_INTERNAL_PUNCTUATION_RE = r"[ \t\u3000，,、]{1,3}"


def clean_role_name(value):
    text = str(value or "").strip()
    text = re.sub(r"^\[|\]$", "", text)
    text = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9·・]", "", text)
    return text.strip()


def _confusable_alternatives(char):
    alternatives = []
    for group in _ROLE_CONFUSABLE_GROUPS:
        if char not in group:
            continue
        alternatives.extend(item for item in group if item != char and item not in alternatives)
    return alternatives


def _is_confusable_pair(left, right):
    if left == right:
        return True
    return right in _confusable_alternatives(left)


def role_names_confusable_match(left, right):
    left = clean_role_name(left)
    right = clean_role_name(right)
    if left == right:
        return True
    if not left or not right or len(left) != len(right):
        return False
    if len(left) < 2 or len(left) > 6:
        return False
    changed = 0
    for left_char, right_char in zip(left, right):
        if left_char == right_char:
            continue
        if not _is_confusable_pair(left_char, right_char):
            return False
        changed += 1
    return 0 < changed <= 2


def dedupe_role_candidates(roles):
    result = []
    for role in roles or []:
        clean = clean_role_name(role)
        if not clean:
            continue
        if any(role_names_confusable_match(clean, existing) for existing in result):
            continue
        result.append(clean)
    return result


def canonicalize_role_name(role, role_candidates):
    clean = clean_role_name(role)
    if not clean:
        return ""
    candidates = dedupe_role_candidates(role_candidates)
    for candidate in candidates:
        if clean == candidate:
            return candidate
    for candidate in candidates:
        if role_names_confusable_match(clean, candidate):
            return candidate
    return clean


def _iter_confusable_variants(role):
    role = clean_role_name(role)
    if len(role) < 2 or len(role) > 6:
        return
    positions = [
        (index, _confusable_alternatives(char))
        for index, char in enumerate(role)
        if _confusable_alternatives(char)
    ]
    for size in range(1, min(2, len(positions)) + 1):
        for selected in itertools.combinations(positions, size):
            indexes = [index for index, _alts in selected]
            alt_groups = [alts for _index, alts in selected]
            for replacements in itertools.product(*alt_groups):
                chars = list(role)
                for index, replacement in zip(indexes, replacements):
                    chars[index] = replacement
                variant = "".join(chars)
                if variant != role:
                    yield variant


def _has_confusable_char(value):
    return any(_confusable_alternatives(char) for char in str(value or ""))


def infer_confusable_role_candidates_from_text(text):
    """Infer stable role spellings from repeated OCR-confusable name variants."""

    groups = []
    for match in re.finditer(r"[\u4e00-\u9fffA-Za-z0-9·・]{2,12}", str(text or "")):
        token = match.group(0)
        max_size = min(6, len(token))
        for size in range(max_size, 1, -1):
            for offset in range(0, len(token) - size + 1):
                candidate = token[offset : offset + size]
                if not _has_confusable_char(candidate):
                    continue
                clean = clean_role_name(candidate)
                if len(clean) < 2 or len(clean) > 6:
                    continue
                group = next(
                    (
                        item
                        for item in groups
                        if any(role_names_confusable_match(clean, existing) for existing in item["members"])
                    ),
                    None,
                )
                if group is None:
                    group = {"members": Counter(), "first_seen": {}}
                    groups.append(group)
                group["members"][clean] += 1
                group["first_seen"].setdefault(clean, match.start() + offset)

    candidates = []
    for group in groups:
        members = group["members"]
        if not members:
            continue
        if len(members) < 2 and sum(members.values()) < 2:
            continue
        canonical = sorted(
            members,
            key=lambda value: (-members[value], group["first_seen"].get(value, 10**9), -len(value), value),
        )[0]
        if canonical and canonical not in candidates:
            candidates.append(canonical)
    return dedupe_role_candidates(candidates)


def canonicalize_text_role_names(text, role_candidates):
    result = str(text or "")
    candidates = dedupe_role_candidates(role_candidates)
    candidate_set = set(candidates)
    for role in sorted(candidates, key=len, reverse=True):
        for variant in _iter_confusable_variants(role) or ():
            if variant in candidate_set:
                continue
            result = result.replace(variant, role)
    return result


def canonicalize_confusable_role_mentions(text, role_candidates=None):
    candidates = [
        *dedupe_role_candidates(role_candidates or []),
        *infer_confusable_role_candidates_from_text(text),
    ]
    return canonicalize_text_role_names(text, candidates)


def repair_role_name_internal_punctuation(text, role_candidates=None):
    """Remove model-added punctuation inside source-backed role names."""

    result = str(text or "")
    if not result:
        return ""
    candidates = []
    candidates.extend(dedupe_role_candidates(role_candidates or []))
    for match in re.finditer(r"[\[【]\s*([^\]】\r\n]{2,16})\s*[\]】]", result):
        candidate = clean_role_name(match.group(1))
        if candidate:
            candidates.append(candidate)
    compact_text = re.sub(_ROLE_INTERNAL_PUNCTUATION_RE, "", result)
    candidates.extend(infer_confusable_role_candidates_from_text(compact_text))
    for role in sorted(dedupe_role_candidates(candidates), key=len, reverse=True):
        if len(role) < 2 or len(role) > 8:
            continue
        pattern = _ROLE_INTERNAL_PUNCTUATION_RE.join(re.escape(char) for char in role)
        result = re.sub(pattern, role, result)
    return result


__all__ = [
    "canonicalize_confusable_role_mentions",
    "canonicalize_role_name",
    "canonicalize_text_role_names",
    "clean_role_name",
    "dedupe_role_candidates",
    "infer_confusable_role_candidates_from_text",
    "repair_role_name_internal_punctuation",
    "role_names_confusable_match",
]
