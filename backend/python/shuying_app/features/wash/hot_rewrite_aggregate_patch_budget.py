# -*- coding: utf-8 -*-
"""Whole-document character accounting for guarded line-local replacements.

This module deliberately has no per-line, section, or narrative-region
limits.  A caller supplies one batch of exact physical-line replacements and
one document-wide character range.  The batch is projected in memory, then
accepted only when its aggregate result reaches the required release while
remaining inside the complete document range.

The result exposes only stable reason codes and numeric counters, so it is
safe to pass to retry and telemetry paths without leaking source text.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Final

from shuying_app.features.copywriting_quality_floor import count_copywriting_visible_chars
from shuying_app.features.wash.hot_rewrite_local_patch import catalog_hot_rewrite_lines


AGGREGATE_BUDGET_SATISFIED: Final = "aggregate_budget_satisfied"
INVALID_AGGREGATE_CHAR_BUDGET: Final = "invalid_aggregate_char_budget"
INVALID_REPLACEMENT_BATCH: Final = "invalid_replacement_batch"
INVALID_REPLACEMENT_OBJECT: Final = "invalid_replacement_object"
MISSING_LINE_ID: Final = "missing_line_id"
DUPLICATE_LINE_ID: Final = "duplicate_line_id"
UNKNOWN_LINE_ID: Final = "unknown_line_id"
MISSING_EXPECTED_ORIGINAL: Final = "missing_expected_original"
EXPECTED_ORIGINAL_MISMATCH: Final = "expected_original_mismatch"
INVALID_REPLACEMENT_VALUE: Final = "invalid_replacement_value"
EMPTY_REPLACEMENT: Final = "empty_replacement"
MULTILINE_REPLACEMENT: Final = "multiline_replacement"
AGGREGATE_RELEASE_SHORTFALL: Final = "aggregate_release_shortfall"
AGGREGATE_AFTER_BELOW_MINIMUM: Final = "aggregate_after_below_minimum"
AGGREGATE_AFTER_ABOVE_MAXIMUM: Final = "aggregate_after_above_maximum"


@dataclass(frozen=True, slots=True)
class HotRewriteAggregatePatchBudgetResult:
    """Numeric outcome of projecting one local replacement batch in memory."""

    before_chars: int
    after_chars: int
    required_release_chars: int
    effective_required_release_chars: int
    released_chars: int
    remaining_release_chars: int
    minimum_after_chars: int
    maximum_after_chars: int
    accepted: bool
    reason_code: str


_MISSING: Final = object()


def _nonnegative_integer(value: object) -> int | None:
    """Return an exact non-negative integer without accepting booleans/floats."""

    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str):
        text = value.strip()
        if text.isdecimal():
            return int(text)
    return None


def _budget_result(
    *,
    before_chars: int,
    after_chars: int,
    required_release_chars: int,
    effective_required_release_chars: int,
    minimum_after_chars: int,
    maximum_after_chars: int,
    accepted: bool,
    reason_code: str,
) -> HotRewriteAggregatePatchBudgetResult:
    released_chars = max(0, before_chars - after_chars)
    remaining_release_chars = max(
        0,
        effective_required_release_chars - released_chars,
    )
    return HotRewriteAggregatePatchBudgetResult(
        before_chars=before_chars,
        after_chars=after_chars,
        required_release_chars=required_release_chars,
        effective_required_release_chars=effective_required_release_chars,
        released_chars=released_chars,
        remaining_release_chars=remaining_release_chars,
        minimum_after_chars=minimum_after_chars,
        maximum_after_chars=maximum_after_chars,
        accepted=accepted,
        reason_code=reason_code,
    )


def _patch_field(patch: object, name: str) -> object:
    if isinstance(patch, Mapping):
        return patch.get(name, _MISSING)
    return getattr(patch, name, _MISSING)


def _normalize_patch_batch(
    replacements: Iterable[object] | None,
) -> tuple[object, ...] | None:
    if replacements is None:
        return ()
    if isinstance(replacements, (str, bytes, Mapping)):
        return None
    try:
        return tuple(replacements)
    except TypeError:
        return None


def validate_hot_rewrite_aggregate_patch_budget(
    text: object,
    replacements: Iterable[object] | None,
    *,
    minimum_after_chars: object,
    maximum_after_chars: object,
    required_release_chars: object,
) -> HotRewriteAggregatePatchBudgetResult:
    """Validate one exact-match replacement batch against the total document.

    ``required_release_chars`` is the release calculated by the caller's
    semantic/length ledger.  The physical document ceiling is folded into the
    same aggregate requirement, ensuring this helper never assigns an amount
    to an individual line.  All replacements are validated and projected on
    an in-memory copy; a malformed or stale batch reports an unchanged
    ``after_chars`` value.
    """

    source = "" if text is None else str(text)
    before_chars = count_copywriting_visible_chars(source)
    minimum = _nonnegative_integer(minimum_after_chars)
    maximum = _nonnegative_integer(maximum_after_chars)
    requested_release = _nonnegative_integer(required_release_chars)
    if (
        minimum is None
        or maximum is None
        or requested_release is None
        or minimum > maximum
    ):
        return _budget_result(
            before_chars=before_chars,
            after_chars=before_chars,
            required_release_chars=0,
            effective_required_release_chars=0,
            minimum_after_chars=0,
            maximum_after_chars=0,
            accepted=False,
            reason_code=INVALID_AGGREGATE_CHAR_BUDGET,
        )

    effective_release = max(requested_release, before_chars - maximum, 0)
    patch_items = _normalize_patch_batch(replacements)
    if patch_items is None:
        return _budget_result(
            before_chars=before_chars,
            after_chars=before_chars,
            required_release_chars=requested_release,
            effective_required_release_chars=effective_release,
            minimum_after_chars=minimum,
            maximum_after_chars=maximum,
            accepted=False,
            reason_code=INVALID_REPLACEMENT_BATCH,
        )

    catalog = catalog_hot_rewrite_lines(source)
    lines_by_id = {line.line_id: line for line in catalog}
    replacements_by_index: dict[int, str] = {}
    seen_line_ids: set[str] = set()

    for patch in patch_items:
        line_id_value = _patch_field(patch, "line_id")
        expected_original = _patch_field(patch, "expected_original")
        replacement = _patch_field(patch, "replacement")
        if (
            not isinstance(patch, Mapping)
            and line_id_value is _MISSING
            and expected_original is _MISSING
            and replacement is _MISSING
        ):
            return _budget_result(
                before_chars=before_chars,
                after_chars=before_chars,
                required_release_chars=requested_release,
                effective_required_release_chars=effective_release,
                minimum_after_chars=minimum,
                maximum_after_chars=maximum,
                accepted=False,
                reason_code=INVALID_REPLACEMENT_OBJECT,
            )
        if not isinstance(line_id_value, str) or not line_id_value.strip():
            return _budget_result(
                before_chars=before_chars,
                after_chars=before_chars,
                required_release_chars=requested_release,
                effective_required_release_chars=effective_release,
                minimum_after_chars=minimum,
                maximum_after_chars=maximum,
                accepted=False,
                reason_code=MISSING_LINE_ID,
            )
        line_id = line_id_value.strip()
        if line_id in seen_line_ids:
            return _budget_result(
                before_chars=before_chars,
                after_chars=before_chars,
                required_release_chars=requested_release,
                effective_required_release_chars=effective_release,
                minimum_after_chars=minimum,
                maximum_after_chars=maximum,
                accepted=False,
                reason_code=DUPLICATE_LINE_ID,
            )
        seen_line_ids.add(line_id)
        target_line = lines_by_id.get(line_id)
        if target_line is None:
            return _budget_result(
                before_chars=before_chars,
                after_chars=before_chars,
                required_release_chars=requested_release,
                effective_required_release_chars=effective_release,
                minimum_after_chars=minimum,
                maximum_after_chars=maximum,
                accepted=False,
                reason_code=UNKNOWN_LINE_ID,
            )
        if expected_original is _MISSING:
            return _budget_result(
                before_chars=before_chars,
                after_chars=before_chars,
                required_release_chars=requested_release,
                effective_required_release_chars=effective_release,
                minimum_after_chars=minimum,
                maximum_after_chars=maximum,
                accepted=False,
                reason_code=MISSING_EXPECTED_ORIGINAL,
            )
        if not isinstance(expected_original, str) or expected_original != target_line.text:
            return _budget_result(
                before_chars=before_chars,
                after_chars=before_chars,
                required_release_chars=requested_release,
                effective_required_release_chars=effective_release,
                minimum_after_chars=minimum,
                maximum_after_chars=maximum,
                accepted=False,
                reason_code=EXPECTED_ORIGINAL_MISMATCH,
            )
        if not isinstance(replacement, str):
            return _budget_result(
                before_chars=before_chars,
                after_chars=before_chars,
                required_release_chars=requested_release,
                effective_required_release_chars=effective_release,
                minimum_after_chars=minimum,
                maximum_after_chars=maximum,
                accepted=False,
                reason_code=INVALID_REPLACEMENT_VALUE,
            )
        if not replacement.strip():
            return _budget_result(
                before_chars=before_chars,
                after_chars=before_chars,
                required_release_chars=requested_release,
                effective_required_release_chars=effective_release,
                minimum_after_chars=minimum,
                maximum_after_chars=maximum,
                accepted=False,
                reason_code=EMPTY_REPLACEMENT,
            )
        if "\n" in replacement or "\r" in replacement:
            return _budget_result(
                before_chars=before_chars,
                after_chars=before_chars,
                required_release_chars=requested_release,
                effective_required_release_chars=effective_release,
                minimum_after_chars=minimum,
                maximum_after_chars=maximum,
                accepted=False,
                reason_code=MULTILINE_REPLACEMENT,
            )
        replacements_by_index[target_line.index] = replacement

    patched = "".join(
        f"{replacements_by_index.get(line.index, line.text)}{line.ending}"
        for line in catalog
    )
    after_chars = count_copywriting_visible_chars(patched)
    partial = _budget_result(
        before_chars=before_chars,
        after_chars=after_chars,
        required_release_chars=requested_release,
        effective_required_release_chars=effective_release,
        minimum_after_chars=minimum,
        maximum_after_chars=maximum,
        accepted=False,
        reason_code=AGGREGATE_RELEASE_SHORTFALL,
    )
    if partial.remaining_release_chars:
        return partial
    if after_chars < minimum:
        return _budget_result(
            before_chars=before_chars,
            after_chars=after_chars,
            required_release_chars=requested_release,
            effective_required_release_chars=effective_release,
            minimum_after_chars=minimum,
            maximum_after_chars=maximum,
            accepted=False,
            reason_code=AGGREGATE_AFTER_BELOW_MINIMUM,
        )
    if after_chars > maximum:
        return _budget_result(
            before_chars=before_chars,
            after_chars=after_chars,
            required_release_chars=requested_release,
            effective_required_release_chars=effective_release,
            minimum_after_chars=minimum,
            maximum_after_chars=maximum,
            accepted=False,
            reason_code=AGGREGATE_AFTER_ABOVE_MAXIMUM,
        )
    return _budget_result(
        before_chars=before_chars,
        after_chars=after_chars,
        required_release_chars=requested_release,
        effective_required_release_chars=effective_release,
        minimum_after_chars=minimum,
        maximum_after_chars=maximum,
        accepted=True,
        reason_code=AGGREGATE_BUDGET_SATISFIED,
    )


__all__ = [
    "AGGREGATE_AFTER_ABOVE_MAXIMUM",
    "AGGREGATE_AFTER_BELOW_MINIMUM",
    "AGGREGATE_BUDGET_SATISFIED",
    "AGGREGATE_RELEASE_SHORTFALL",
    "DUPLICATE_LINE_ID",
    "EMPTY_REPLACEMENT",
    "EXPECTED_ORIGINAL_MISMATCH",
    "HotRewriteAggregatePatchBudgetResult",
    "INVALID_AGGREGATE_CHAR_BUDGET",
    "INVALID_REPLACEMENT_BATCH",
    "INVALID_REPLACEMENT_OBJECT",
    "INVALID_REPLACEMENT_VALUE",
    "MISSING_EXPECTED_ORIGINAL",
    "MISSING_LINE_ID",
    "MULTILINE_REPLACEMENT",
    "UNKNOWN_LINE_ID",
    "validate_hot_rewrite_aggregate_patch_budget",
]
