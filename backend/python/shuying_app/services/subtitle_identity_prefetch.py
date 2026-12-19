# -*- coding: utf-8 -*-
"""Safety contract for reusing early subtitle-identity visual work.

Identity visual resolution can run while a focused ASR pass is still running.
The early result is evidence for the OCR rows it saw, not a general result for
the video.  A clip can be reused only when every one of its source rows maps
unambiguously to a final row with an explicit 1-based row index, exactly equal
start/end timestamps, and the exactly equal body.  The projected copy rewrites
only that clip's output ``subtitleRows[*].rowIndex``.  Any incomplete or
ambiguous clip asks the caller's resolver to process the final rows instead.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, TypeVar


IdentityResolution = TypeVar("IdentityResolution")


def _normalise_seconds(value: Any) -> Decimal | None:
    """Return an exact comparable timestamp or ``None`` for an unsafe value."""

    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        try:
            parsed = Decimal(str(value))
        except (InvalidOperation, ValueError):
            return None
        return parsed if parsed.is_finite() and parsed >= 0 else None

    text = str(value or "").strip().replace(",", ".")
    if not text:
        return None
    parts = text.split(":")
    try:
        if len(parts) == 1:
            parsed = Decimal(parts[0])
        elif len(parts) == 2:
            parsed = Decimal(parts[0]) * Decimal(60) + Decimal(parts[1])
        elif len(parts) == 3:
            parsed = Decimal(parts[0]) * Decimal(3600) + Decimal(parts[1]) * Decimal(60) + Decimal(parts[2])
        else:
            return None
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() and parsed >= 0 else None


def _row_value(row: Mapping[str, Any], aliases: tuple[str, ...]) -> Any:
    """Read one compatible alias, rejecting records that contradict themselves."""

    values = [row[key] for key in aliases if key in row]
    if not values:
        return None
    first = values[0]
    if any(value != first for value in values[1:]):
        return None
    return first


def _row_seconds(row: Mapping[str, Any], aliases: tuple[str, ...]) -> Decimal | None:
    """Read compatible timestamp aliases without rejecting equivalent formats."""

    values = [_normalise_seconds(row[key]) for key in aliases if key in row]
    if not values or any(value is None for value in values):
        return None
    first = values[0]
    return first if all(value == first for value in values[1:]) else None


def _normalise_row(row: Any, position: int) -> tuple[Any, Decimal, Decimal, str] | None:
    if not isinstance(row, Mapping):
        return None
    explicit_index = _row_value(row, ("rowIndex", "index"))
    index = position if explicit_index is None else explicit_index
    start = _row_seconds(row, ("startSeconds", "start"))
    end = _row_seconds(row, ("endSeconds", "end"))
    body = row.get("body")
    if start is None or end is None or end < start or not isinstance(body, str):
        return None
    return index, start, end, body


def _normalise_row_index(value: Any) -> int | None:
    """Return a positive integer subtitle row index without fuzzy coercion."""

    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str):
        text = value.strip()
        if not text or not text.isdecimal():
            return None
        parsed = int(text)
        return parsed if parsed > 0 else None
    return None


def _normalise_row_index_aliases(
    row: Mapping[str, Any],
    aliases: tuple[str, ...],
    *,
    fallback: int | None,
) -> int | None:
    """Read a row index only when every supplied alias agrees exactly."""

    values = [_normalise_row_index(row[key]) for key in aliases if key in row]
    if not values:
        return fallback
    if any(value is None for value in values):
        return None
    first = values[0]
    return first if all(value == first for value in values[1:]) else None


def _normalise_contract_row(
    row: Any,
    position: int,
    *,
    require_index: bool = False,
    body_keys: tuple[str, ...] = ("body",),
) -> tuple[int, Decimal, Decimal, str] | None:
    """Normalize a contract row while preserving exact text equality."""

    if not isinstance(row, Mapping):
        return None
    row_index = _normalise_row_index_aliases(
        row,
        ("rowIndex", "index"),
        fallback=None if require_index else position,
    )
    start = _row_seconds(row, ("startSeconds", "start"))
    end = _row_seconds(row, ("endSeconds", "end"))
    body_values = [row[key] for key in body_keys if key in row]
    if (
        row_index is None
        or start is None
        or end is None
        or end < start
        or not body_values
        or any(not isinstance(value, str) for value in body_values)
    ):
        return None
    body = body_values[0]
    if any(value != body for value in body_values[1:]):
        return None
    return row_index, start, end, body


@dataclass(frozen=True)
class SubtitleIdentityVisualPrefetchManifestProjection:
    """The clip-level result of safely projecting prefetch evidence forward.

    A manifest in ``reused_manifests`` has every subtitle row rewritten to its
    final output row index.  A manifest in ``unmatched_manifests`` must be
    parsed against final rows afresh; it is intentionally never partially
    reused.  All manifest records are independent deep copies.
    """

    reused_manifests: list[dict[str, Any]]
    unmatched_manifests: list[dict[str, Any]]
    unmatched_clip_ids: list[str]
    row_index_map: dict[int, int]


def _build_subtitle_identity_prefetch_row_index_map(
    source_contract_rows: Sequence[Mapping[str, Any]] | None,
    final_contract_rows: Sequence[Mapping[str, Any]] | None,
) -> tuple[dict[int, int], dict[int, tuple[int, Decimal, Decimal, str]]]:
    """Map an original row index to one, and only one, final output index.

    The original index identifies which OCR row a manifest refers to.  The
    final lookup deliberately uses no proximity or text similarity: normalized
    timestamps and the body must match exactly, and duplicate final candidates
    make the row unavailable for reuse.
    """

    if (
        isinstance(source_contract_rows, (str, bytes))
        or isinstance(final_contract_rows, (str, bytes))
        or not isinstance(source_contract_rows, Sequence)
        or not isinstance(final_contract_rows, Sequence)
    ):
        return {}, {}

    source_by_index: dict[int, tuple[int, Decimal, Decimal, str]] = {}
    duplicate_source_indexes: set[int] = set()
    for position, source_row in enumerate(source_contract_rows, start=1):
        # Production snapshots are explicitly 1-based.  Never infer source
        # identity from list position: an omitted index could otherwise shift
        # a manifest's evidence onto a different final subtitle row.
        normalized = _normalise_contract_row(source_row, position, require_index=True)
        if normalized is None:
            continue
        source_index = normalized[0]
        if source_index in source_by_index:
            duplicate_source_indexes.add(source_index)
            continue
        source_by_index[source_index] = normalized
    for source_index in duplicate_source_indexes:
        source_by_index.pop(source_index, None)

    final_candidates: dict[tuple[Decimal, Decimal, str], list[int]] = {}
    final_index_counts: dict[int, int] = {}
    for position, final_row in enumerate(final_contract_rows, start=1):
        normalized = _normalise_contract_row(final_row, position, require_index=True)
        if normalized is None:
            continue
        final_index, start, end, body = normalized
        final_candidates.setdefault((start, end, body), []).append(final_index)
        final_index_counts[final_index] = final_index_counts.get(final_index, 0) + 1

    row_index_map: dict[int, int] = {}
    for source_index, (_index, start, end, body) in source_by_index.items():
        candidates = final_candidates.get((start, end, body), [])
        if len(candidates) != 1:
            continue
        final_index = candidates[0]
        if final_index_counts.get(final_index) != 1:
            continue
        row_index_map[source_index] = final_index
    return row_index_map, source_by_index


def project_subtitle_identity_visual_prefetch_manifests(
    source_contract_rows: Sequence[Mapping[str, Any]] | None,
    final_contract_rows: Sequence[Mapping[str, Any]] | None,
    manifests: Sequence[Mapping[str, Any]] | None,
) -> SubtitleIdentityVisualPrefetchManifestProjection:
    """Project reusable prefetch manifests onto final subtitle row indexes.

    An earlier ASR merge can shift a later row's final index even when that
    later row itself is unchanged.  This function preserves that clip's visual
    evidence by mapping its original row through the exact source contract.
    A clip falls back as a whole when *any* of its source rows cannot be
    uniquely mapped, so stale or mixed evidence can never reach dialogue
    annotation.
    """

    row_index_map, source_by_index = _build_subtitle_identity_prefetch_row_index_map(
        source_contract_rows,
        final_contract_rows,
    )
    reused_manifests: list[dict[str, Any]] = []
    unmatched_manifests: list[dict[str, Any]] = []
    unmatched_clip_ids: list[str] = []
    if isinstance(manifests, (str, bytes)) or not isinstance(manifests, Sequence):
        return SubtitleIdentityVisualPrefetchManifestProjection(
            reused_manifests,
            unmatched_manifests,
            unmatched_clip_ids,
            row_index_map,
        )

    for raw_manifest in manifests:
        if not isinstance(raw_manifest, Mapping):
            continue
        manifest = copy.deepcopy(dict(raw_manifest))
        subtitle_rows = raw_manifest.get("subtitleRows")
        rewritten_rows: list[dict[str, Any]] = []
        reusable = (
            isinstance(subtitle_rows, Sequence)
            and not isinstance(subtitle_rows, (str, bytes))
            and bool(subtitle_rows)
        )
        if reusable:
            for position, subtitle_row in enumerate(subtitle_rows, start=1):
                # Evidence manifests call the source text ``text``.  If a
                # caller supplies both text and body, they must be identical.
                manifest_row = _normalise_contract_row(
                    subtitle_row,
                    position,
                    require_index=True,
                    body_keys=("body", "text"),
                )
                if manifest_row is None:
                    reusable = False
                    break
                source_index, start, end, body = manifest_row
                source_row = source_by_index.get(source_index)
                final_index = row_index_map.get(source_index)
                if (
                    source_row is None
                    or source_row[1:] != (start, end, body)
                    or final_index is None
                    or not isinstance(subtitle_row, Mapping)
                ):
                    reusable = False
                    break
                rewritten_row = copy.deepcopy(dict(subtitle_row))
                rewritten_row["rowIndex"] = final_index
                rewritten_rows.append(rewritten_row)
        if reusable:
            manifest["subtitleRows"] = rewritten_rows
            reused_manifests.append(manifest)
            continue

        unmatched_manifests.append(manifest)
        clip_id = str(raw_manifest.get("clipId") or "").strip()
        if clip_id and clip_id not in unmatched_clip_ids:
            unmatched_clip_ids.append(clip_id)

    return SubtitleIdentityVisualPrefetchManifestProjection(
        reused_manifests,
        unmatched_manifests,
        unmatched_clip_ids,
        row_index_map,
    )


def can_reuse_subtitle_identity_visual_prefetch(
    prefetch_rows: Sequence[Mapping[str, Any]] | None,
    final_rows: Sequence[Mapping[str, Any]] | None,
) -> bool:
    """Whether visual identity evidence still belongs to the final subtitle rows.

    The sequence position is the row index when an explicit ``rowIndex``/
    ``index`` is absent.  Explicit indexes, timestamps and body strings remain
    exact values; there is deliberately no fuzzy text or timing alignment.
    """

    if isinstance(prefetch_rows, (str, bytes)) or isinstance(final_rows, (str, bytes)):
        return False
    if not isinstance(prefetch_rows, Sequence) or not isinstance(final_rows, Sequence):
        return False
    if len(prefetch_rows) != len(final_rows):
        return False
    for position, (prefetch_row, final_row) in enumerate(zip(prefetch_rows, final_rows), start=1):
        expected = _normalise_row(prefetch_row, position)
        actual = _normalise_row(final_row, position)
        if expected is None or actual is None or expected != actual:
            return False
    return True


@dataclass(frozen=True)
class SubtitleIdentityVisualPrefetch:
    """Completed visual work paired permanently with the rows it inspected."""

    rows: Sequence[Mapping[str, Any]]
    result: Any


def consume_subtitle_identity_visual_prefetch(
    prefetch: SubtitleIdentityVisualPrefetch | None,
    final_rows: Sequence[Mapping[str, Any]],
    resolver: Callable[[list[dict[str, Any]]], IdentityResolution],
) -> tuple[IdentityResolution | Any, bool]:
    """Return a compatible early result, or resolve a deep copy of final rows.

    ``False`` means the caller must treat the returned value as a fresh result;
    mismatch never permits a stale visual decision to reach user-visible text.
    """

    if isinstance(prefetch, SubtitleIdentityVisualPrefetch) and can_reuse_subtitle_identity_visual_prefetch(
        prefetch.rows,
        final_rows,
    ):
        return prefetch.result, True
    return resolver(copy.deepcopy(list(final_rows))), False


__all__ = [
    "SubtitleIdentityVisualPrefetch",
    "SubtitleIdentityVisualPrefetchManifestProjection",
    "can_reuse_subtitle_identity_visual_prefetch",
    "consume_subtitle_identity_visual_prefetch",
    "project_subtitle_identity_visual_prefetch_manifests",
]
