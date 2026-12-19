# -*- coding: utf-8 -*-
"""Deterministic budgets for line-local excess-increment repairs.

The semantic audit remains responsible for identifying what counts as an
increment.  Once it has done so, this module freezes its result for one repair
turn.  A repair model therefore cannot reclassify the whole document while it
is only permitted to replace a handful of ordinary narration lines.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil
from typing import Iterable, Mapping


AUTHOR_PERSONAL_INSIGHT = "author_personal_insight"


@dataclass(frozen=True, slots=True)
class HotRewriteIncrementLedger:
    """A frozen, whole-document increment budget for one local patch turn."""

    current_chars: int
    audited_increment_ratio: float
    accepted_increment_range: tuple[float, float]
    minimum_after_chars: int
    maximum_after_chars: int
    required_release_chars: int
    protected_line_ids: frozenset[str]
    eligible_line_ids: tuple[str, ...]
    selected_line_ids: tuple[str, ...]
    ready: bool
    reason: str


def _clean_line_ids(values: Iterable[object] | object | None) -> tuple[str, ...]:
    if values is None or isinstance(values, (str, bytes)):
        items: Iterable[object] = () if values is None else (values,)
    else:
        items = values
    return tuple(
        dict.fromkeys(
            line_id
            for item in items
            if (line_id := str(item or "").strip())
        )
    )


def _type_evidence_lines(
    coverage: Iterable[Mapping[str, object]] | object | None,
) -> dict[str, list[tuple[str, ...]]]:
    if coverage is None or isinstance(coverage, (str, bytes, Mapping)):
        entries: Iterable[object] = () if coverage is None else (coverage,)
    else:
        entries = coverage
    by_type: dict[str, list[tuple[str, ...]]] = {}
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        type_key = str(entry.get("type") or "").strip()
        line_ids = _clean_line_ids(entry.get("line_ids"))
        if type_key and line_ids:
            by_type.setdefault(type_key, []).append(line_ids)
    return by_type


def _protected_evidence_line_ids(
    coverage: Iterable[Mapping[str, object]] | object | None,
) -> frozenset[str]:
    """Keep sole proof lines immutable, including the author insight proof."""

    protected: set[str] = set()
    for type_key, records in _type_evidence_lines(coverage).items():
        # A type represented by one audit record has no alternate proof.
        # Keeping all of that record's anchors is conservative and means a
        # local reduction cannot silently take the delivery below four types.
        if len(records) == 1 or type_key == AUTHOR_PERSONAL_INSIGHT:
            for line_ids in records:
                protected.update(line_ids)
    return frozenset(protected)


def _normalise_range(
    value: tuple[float, float] | list[float] | object,
    *,
    label: str,
) -> tuple[float, float]:
    try:
        lower, upper = value  # type: ignore[misc]
        lower_value = float(lower)
        upper_value = float(upper)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must contain two numeric bounds") from None
    if lower_value > upper_value:
        raise ValueError(f"{label} lower bound must not exceed upper bound")
    return lower_value, upper_value


def build_hot_rewrite_increment_ledger(
    *,
    current_chars: int,
    audited_increment_ratio: float,
    accepted_increment_range: tuple[float, float] | list[float],
    accepted_char_range: tuple[int, int] | list[int],
    line_char_counts: Mapping[str, int],
    weak_line_ids: Iterable[object] | object | None,
    increment_type_coverage: Iterable[Mapping[str, object]] | object | None,
    safe_line_ids: Iterable[object] | object | None = None,
) -> HotRewriteIncrementLedger:
    """Freeze a bounded decrement budget without assigning section quotas.

    ``required_release_chars`` is an equivalence budget derived from the
    document-wide audited percentage, never a prescribed amount for any
    narrative region.  The selected rows are only the auditor-named ordinary
    narration rows that are not the sole proof of a required increment type.
    """

    try:
        current = int(current_chars)
    except (TypeError, ValueError):
        raise ValueError("current_chars must be an integer") from None
    if current <= 0:
        raise ValueError("current_chars must be positive")
    try:
        ratio = float(audited_increment_ratio)
    except (TypeError, ValueError):
        raise ValueError("audited_increment_ratio must be numeric") from None
    increment_low, increment_high = _normalise_range(
        accepted_increment_range,
        label="accepted_increment_range",
    )
    char_low_float, char_high_float = _normalise_range(
        accepted_char_range,
        label="accepted_char_range",
    )
    char_low = int(char_low_float)
    char_high = int(char_high_float)
    if char_low <= 0:
        raise ValueError("accepted_char_range must be positive")

    normalized_counts = {
        str(line_id).strip(): max(0, int(count))
        for line_id, count in line_char_counts.items()
        if str(line_id).strip()
    }
    protected = _protected_evidence_line_ids(increment_type_coverage)
    weak = _clean_line_ids(weak_line_ids)
    safe = _clean_line_ids(safe_line_ids)
    weak_eligible = tuple(
        line_id
        for line_id in weak
        if line_id in normalized_counts
        and normalized_counts[line_id] > 1
        and line_id not in protected
    )
    fallback_eligible = tuple(
        line_id
        for line_id in safe
        if line_id not in weak_eligible
        and line_id in normalized_counts
        and normalized_counts[line_id] > 1
        and line_id not in protected
    )
    eligible = weak_eligible + fallback_eligible
    # One local patch queue has to satisfy the whole-delivery boundary as
    # well as the audited increment ceiling.  Calibrating only the percentage
    # release can leave an overlong document outside its accepted character
    # range despite every selected row being locally valid.
    increment_release = max(
        0,
        ceil(current * max(0.0, ratio - increment_high) / 100.0),
    )
    length_release = max(0, current - char_high)
    required_release = max(increment_release, length_release)
    maximum_after = min(current, char_high)
    minimum_after = char_low

    if required_release == 0:
        return HotRewriteIncrementLedger(
            current,
            ratio,
            (increment_low, increment_high),
            minimum_after,
            maximum_after,
            0,
            protected,
            eligible,
            (),
            True,
            "",
        )
    if current - minimum_after < required_release:
        return HotRewriteIncrementLedger(
            current,
            ratio,
            (increment_low, increment_high),
            minimum_after,
            maximum_after,
            required_release,
            protected,
            eligible,
            (),
            False,
            "increment_release_exceeds_length_budget",
        )
    if not eligible:
        return HotRewriteIncrementLedger(
            current,
            ratio,
            (increment_low, increment_high),
            minimum_after,
            maximum_after,
            required_release,
            protected,
            eligible,
            (),
            False,
            "increment_release_has_no_editable_weak_lines",
        )

    selected: list[str] = []
    capacity = 0
    # Auditor-named weak rows remain the first choice.  When their physical
    # capacity cannot meet the *whole-document* release budget, safely expand
    # to ordinary narration only; sole proof rows and dialogue were excluded
    # above.  This prevents a local repair from needlessly falling back to a
    # broad rewrite just because the audit listed too few weak rows.
    ordered_candidates = (
        tuple(sorted(weak_eligible, key=lambda item: (-normalized_counts[item], item)))
        + tuple(sorted(fallback_eligible, key=lambda item: (-normalized_counts[item], item)))
    )
    for line_id in ordered_candidates[:36]:
        selected.append(line_id)
        capacity += normalized_counts[line_id] - 1
        if capacity >= required_release:
            break
    if capacity < required_release:
        return HotRewriteIncrementLedger(
            current,
            ratio,
            (increment_low, increment_high),
            minimum_after,
            maximum_after,
            required_release,
            protected,
            eligible,
            (),
            False,
            "increment_release_insufficient_editable_capacity",
        )

    selected_ids = tuple(selected)
    return HotRewriteIncrementLedger(
        current,
        ratio,
        (increment_low, increment_high),
        minimum_after,
        maximum_after,
        required_release,
        protected,
        eligible,
        selected_ids,
        True,
        "",
    )


__all__ = [
    "HotRewriteIncrementLedger",
    "build_hot_rewrite_increment_ledger",
]
