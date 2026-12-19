# -*- coding: utf-8 -*-
"""Strict local-repair output contract for the hot-rewrite bridge.

Each patch carries an exact ``expected_original`` value.  The bridge must
compare that value with the current line before applying ``replacement``;
this mirrors RFC 6902's test-then-replace safety semantics without exposing a
general JSON-Patch surface to the model.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any


DEFAULT_MAX_PATCHES = 8
_ROOT_KEYS = frozenset({"patches"})
_PATCH_KEYS = frozenset({"line_id", "expected_original", "replacement", "reason"})
_ROLE_MARKED_DIALOGUE_LINE = re.compile(r"^\s*(?:\[[^\]\r\n]{1,80}\]|【[^】\r\n]{1,80}】)")


class HotRewriteLocalRepairContractError(ValueError):
    """Raised when a model response does not meet the local-repair contract."""


@dataclass(frozen=True)
class HotRewriteLocalRepairPatch:
    """One guarded line replacement awaiting bridge-side application."""

    line_id: str
    expected_original: str
    replacement: str
    reason: str


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise HotRewriteLocalRepairContractError(f"JSON contains duplicate key: {key}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise HotRewriteLocalRepairContractError(f"JSON contains non-standard constant: {value}")


def _require_exact_keys(value: dict[str, Any], expected: frozenset[str], *, location: str) -> None:
    actual = set(value)
    unknown = sorted(actual - expected)
    missing = sorted(expected - actual)
    if unknown:
        raise HotRewriteLocalRepairContractError(
            f"{location} contains unknown field(s): {', '.join(unknown)}"
        )
    if missing:
        raise HotRewriteLocalRepairContractError(
            f"{location} is missing required field(s): {', '.join(missing)}"
        )


def _normalize_max_patches(max_patches: int) -> int:
    if isinstance(max_patches, bool) or not isinstance(max_patches, int):
        raise ValueError("max_patches must be an integer")
    if max_patches < 0:
        raise ValueError("max_patches must be zero or greater")
    return max_patches


def parse_hot_rewrite_local_repair_patches(
    raw: str,
    *,
    max_patches: int = DEFAULT_MAX_PATCHES,
) -> list[HotRewriteLocalRepairPatch]:
    """Parse a model reply into guarded local-repair patches.

    Accepted shape is exactly ``{"patches": [{...}]}``.  The response must
    be raw JSON, not a Markdown fence or an explanatory wrapper.  This parser
    deliberately validates structure only; callers must still enforce the
    test step by confirming ``expected_original`` against the selected line
    before applying the replacement.
    """

    limit = _normalize_max_patches(max_patches)
    if not isinstance(raw, str):
        raise HotRewriteLocalRepairContractError("local repair response must be a JSON string")
    text = raw.strip()
    if not text:
        raise HotRewriteLocalRepairContractError("local repair response is empty")
    if "```" in text:
        raise HotRewriteLocalRepairContractError("local repair response must not use a Markdown code fence")
    try:
        payload = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_json_constant,
        )
    except HotRewriteLocalRepairContractError:
        raise
    except (TypeError, ValueError, json.JSONDecodeError) as error:
        raise HotRewriteLocalRepairContractError("local repair response is not strict JSON") from error
    if not isinstance(payload, dict):
        raise HotRewriteLocalRepairContractError("local repair response must be a JSON object")
    _require_exact_keys(payload, _ROOT_KEYS, location="response")
    patches = payload["patches"]
    if not isinstance(patches, list):
        raise HotRewriteLocalRepairContractError("response.patches must be an array")
    if len(patches) > limit:
        raise HotRewriteLocalRepairContractError(
            f"response.patches exceeds the maximum of {limit}"
        )

    normalized: list[HotRewriteLocalRepairPatch] = []
    for index, patch in enumerate(patches):
        location = f"response.patches[{index}]"
        if not isinstance(patch, dict):
            raise HotRewriteLocalRepairContractError(f"{location} must be an object")
        _require_exact_keys(patch, _PATCH_KEYS, location=location)
        for field in _PATCH_KEYS:
            value = patch[field]
            if not isinstance(value, str):
                raise HotRewriteLocalRepairContractError(f"{location}.{field} must be a string")
            if not value.strip():
                raise HotRewriteLocalRepairContractError(f"{location}.{field} must not be blank")
        if _ROLE_MARKED_DIALOGUE_LINE.match(patch["expected_original"]):
            raise HotRewriteLocalRepairContractError(
                f"{location} must not target role-marked dialogue"
            )
        normalized.append(
            HotRewriteLocalRepairPatch(
                line_id=patch["line_id"],
                expected_original=patch["expected_original"],
                replacement=patch["replacement"],
                reason=patch["reason"],
            )
        )
    return normalized


__all__ = [
    "DEFAULT_MAX_PATCHES",
    "HotRewriteLocalRepairContractError",
    "HotRewriteLocalRepairPatch",
    "parse_hot_rewrite_local_repair_patches",
]
