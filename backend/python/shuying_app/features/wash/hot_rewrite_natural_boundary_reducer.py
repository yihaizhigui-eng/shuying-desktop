# -*- coding: utf-8 -*-
"""Aggregate-only suffix reduction at natural Chinese/English sentence ends.

The reducer is intentionally a post-processor for an already guarded local
replacement batch.  It never edits the current source document, never assigns
per-line quotas, and never cuts arbitrary characters.  Instead it projects
the complete batch, then selects the least-loss combination of sentence-end
prefixes whose *document-wide* final character total reaches one supplied
maximum.

Callers pass role-dialogue and any other immutable rows through
``excluded_line_ids``.  A batch targeting one of those rows is refused rather
than silently modified.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Final

from shuying_app.features.copywriting_quality_floor import count_copywriting_visible_chars
from shuying_app.features.wash.hot_rewrite_local_patch import catalog_hot_rewrite_lines


NATURAL_BOUNDARY_REDUCTION_APPLIED: Final = "natural_boundary_reduction_applied"
NATURAL_BOUNDARY_REDUCTION_NOT_REQUIRED: Final = "natural_boundary_reduction_not_required"
INVALID_TOTAL_MAXIMUM_FINAL_CHARS: Final = "invalid_total_maximum_final_chars"
INVALID_REPLACEMENT_BATCH: Final = "invalid_replacement_batch"
INVALID_REPLACEMENT_OBJECT: Final = "invalid_replacement_object"
MISSING_LINE_ID: Final = "missing_line_id"
DUPLICATE_LINE_ID: Final = "duplicate_line_id"
UNKNOWN_LINE_ID: Final = "unknown_line_id"
EXCLUDED_LINE_ID: Final = "excluded_line_id"
MISSING_EXPECTED_ORIGINAL: Final = "missing_expected_original"
EXPECTED_ORIGINAL_MISMATCH: Final = "expected_original_mismatch"
INVALID_REPLACEMENT_VALUE: Final = "invalid_replacement_value"
EMPTY_REPLACEMENT: Final = "empty_replacement"
MULTILINE_REPLACEMENT: Final = "multiline_replacement"
NO_NATURAL_BOUNDARY_CAPACITY: Final = "no_natural_boundary_capacity"

_MISSING: Final = object()
_SENTENCE_TERMINATORS: Final = frozenset("。！？!?…")
_CLOSING_PUNCTUATION: Final = frozenset("”’\"'）)]】〉》")


@dataclass(frozen=True, slots=True)
class HotRewriteNaturalBoundaryReductionResult:
    """A source-safe aggregate reduction decision and its replacement batch."""

    replacements: tuple[dict[str, object], ...]
    before_chars: int
    proposed_after_chars: int
    after_chars: int
    maximum_final_chars: int
    required_release_chars: int
    released_chars: int
    remaining_release_chars: int
    reduced_line_ids: tuple[str, ...]
    accepted: bool
    reason_code: str


@dataclass(frozen=True, slots=True)
class _SuffixOption:
    replacement: str
    release_chars: int


def _positive_integer(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str) and value.strip().isdecimal():
        parsed = int(value.strip())
        return parsed if parsed > 0 else None
    return None


def _clean_line_ids(values: Iterable[object] | object | None) -> frozenset[str]:
    if values is None:
        return frozenset()
    if isinstance(values, (str, bytes)):
        candidates: Iterable[object] = (values,)
    else:
        try:
            candidates = values
            iter(candidates)
        except TypeError:
            return frozenset()
    return frozenset(
        line_id
        for value in candidates
        if (line_id := str(value or "").strip())
    )


def _patch_mapping(value: object) -> dict[str, object] | None:
    """Copy mappings verbatim; tolerate the existing repair-patch dataclass."""

    if isinstance(value, Mapping):
        return dict(value)
    required = ("line_id", "expected_original", "replacement")
    if any(not hasattr(value, key) for key in required):
        return None
    result = {key: getattr(value, key) for key in required}
    if hasattr(value, "reason"):
        result["reason"] = getattr(value, "reason")
    return result


def _normalize_replacements(replacements: Iterable[object] | None) -> tuple[object, ...] | None:
    if replacements is None:
        return ()
    if isinstance(replacements, (str, bytes, Mapping)):
        return None
    try:
        return tuple(replacements)
    except TypeError:
        return None


def _result(
    *,
    replacements: tuple[dict[str, object], ...] = (),
    before_chars: int,
    proposed_after_chars: int,
    after_chars: int,
    maximum_final_chars: int,
    required_release_chars: int,
    reduced_line_ids: tuple[str, ...] = (),
    accepted: bool,
    reason_code: str,
) -> HotRewriteNaturalBoundaryReductionResult:
    released_chars = max(0, proposed_after_chars - after_chars)
    return HotRewriteNaturalBoundaryReductionResult(
        replacements=replacements,
        before_chars=before_chars,
        proposed_after_chars=proposed_after_chars,
        after_chars=after_chars,
        maximum_final_chars=maximum_final_chars,
        required_release_chars=required_release_chars,
        released_chars=released_chars,
        remaining_release_chars=max(0, after_chars - maximum_final_chars),
        reduced_line_ids=reduced_line_ids,
        accepted=accepted,
        reason_code=reason_code,
    )


def _render(catalog: tuple[object, ...], replacements_by_index: Mapping[int, str]) -> str:
    return "".join(
        f"{replacements_by_index.get(line.index, line.text)}{line.ending}"
        for line in catalog
    )


def _english_full_stop_is_sentence_end(text: str, index: int) -> bool:
    """Use a conservative internal-period rule while keeping end periods."""

    if index + 1 >= len(text):
        return True
    next_index = index + 1
    while next_index < len(text) and text[next_index] in _CLOSING_PUNCTUATION:
        next_index += 1
    if next_index >= len(text):
        return True
    if not text[next_index].isspace():
        return False
    while next_index < len(text) and text[next_index].isspace():
        next_index += 1
    return next_index >= len(text) or text[next_index].isupper()


def _sentence_prefix_options(replacement: str) -> tuple[_SuffixOption, ...]:
    """Return only strict suffix removals that leave a sentence-ended prefix."""

    original_chars = count_copywriting_visible_chars(replacement)
    options: dict[str, _SuffixOption] = {replacement: _SuffixOption(replacement, 0)}
    index = 0
    while index < len(replacement):
        char = replacement[index]
        is_terminator = char in _SENTENCE_TERMINATORS or (
            char == "." and _english_full_stop_is_sentence_end(replacement, index)
        )
        if not is_terminator:
            index += 1
            continue
        end = index + 1
        while end < len(replacement) and replacement[end] in _SENTENCE_TERMINATORS:
            end += 1
        while end < len(replacement) and replacement[end] in _CLOSING_PUNCTUATION:
            end += 1
        prefix = replacement[:end]
        prefix_chars = count_copywriting_visible_chars(prefix)
        release = original_chars - prefix_chars
        if prefix.strip() and release > 0:
            options[prefix] = _SuffixOption(prefix, release)
        index = end
    return tuple(sorted(options.values(), key=lambda item: (item.release_chars, item.replacement)))


def reduce_hot_rewrite_replacements_to_natural_boundaries(
    text: object,
    replacements: Iterable[object] | None,
    *,
    maximum_final_chars: object,
    excluded_line_ids: Iterable[object] | object | None = None,
) -> HotRewriteNaturalBoundaryReductionResult:
    """Reduce only replacement suffixes until the full projected text fits.

    Every valid input mapping is copied to the output.  On success the only
    changed field is ``replacement``; ``line_id``, ``expected_original`` and
    any caller metadata remain byte-for-byte the same Python values.  The
    caller owns ``excluded_line_ids`` and should pass protected dialogue line
    IDs there.
    """

    source = "" if text is None else str(text)
    before_chars = count_copywriting_visible_chars(source)
    maximum = _positive_integer(maximum_final_chars)
    if maximum is None:
        return _result(
            before_chars=before_chars,
            proposed_after_chars=before_chars,
            after_chars=before_chars,
            maximum_final_chars=0,
            required_release_chars=0,
            accepted=False,
            reason_code=INVALID_TOTAL_MAXIMUM_FINAL_CHARS,
        )
    patch_items = _normalize_replacements(replacements)
    if patch_items is None:
        return _result(
            before_chars=before_chars,
            proposed_after_chars=before_chars,
            after_chars=before_chars,
            maximum_final_chars=maximum,
            required_release_chars=max(0, before_chars - maximum),
            accepted=False,
            reason_code=INVALID_REPLACEMENT_BATCH,
        )

    catalog = catalog_hot_rewrite_lines(source)
    lines_by_id = {line.line_id: line for line in catalog}
    excluded = _clean_line_ids(excluded_line_ids)
    normalized: list[dict[str, object]] = []
    replacement_indexes: list[int] = []
    seen_line_ids: set[str] = set()

    for item in patch_items:
        patch = _patch_mapping(item)
        if patch is None:
            return _result(
                before_chars=before_chars,
                proposed_after_chars=before_chars,
                after_chars=before_chars,
                maximum_final_chars=maximum,
                required_release_chars=max(0, before_chars - maximum),
                accepted=False,
                reason_code=INVALID_REPLACEMENT_OBJECT,
            )
        line_id_value = patch.get("line_id", _MISSING)
        if not isinstance(line_id_value, str) or not line_id_value.strip():
            return _result(
                before_chars=before_chars,
                proposed_after_chars=before_chars,
                after_chars=before_chars,
                maximum_final_chars=maximum,
                required_release_chars=max(0, before_chars - maximum),
                accepted=False,
                reason_code=MISSING_LINE_ID,
            )
        line_id = line_id_value.strip()
        if line_id in seen_line_ids:
            return _result(
                before_chars=before_chars,
                proposed_after_chars=before_chars,
                after_chars=before_chars,
                maximum_final_chars=maximum,
                required_release_chars=max(0, before_chars - maximum),
                accepted=False,
                reason_code=DUPLICATE_LINE_ID,
            )
        seen_line_ids.add(line_id)
        target_line = lines_by_id.get(line_id)
        if target_line is None:
            return _result(
                before_chars=before_chars,
                proposed_after_chars=before_chars,
                after_chars=before_chars,
                maximum_final_chars=maximum,
                required_release_chars=max(0, before_chars - maximum),
                accepted=False,
                reason_code=UNKNOWN_LINE_ID,
            )
        if line_id in excluded:
            return _result(
                before_chars=before_chars,
                proposed_after_chars=before_chars,
                after_chars=before_chars,
                maximum_final_chars=maximum,
                required_release_chars=max(0, before_chars - maximum),
                accepted=False,
                reason_code=EXCLUDED_LINE_ID,
            )
        expected_original = patch.get("expected_original", _MISSING)
        if expected_original is _MISSING:
            return _result(
                before_chars=before_chars,
                proposed_after_chars=before_chars,
                after_chars=before_chars,
                maximum_final_chars=maximum,
                required_release_chars=max(0, before_chars - maximum),
                accepted=False,
                reason_code=MISSING_EXPECTED_ORIGINAL,
            )
        if not isinstance(expected_original, str) or expected_original != target_line.text:
            return _result(
                before_chars=before_chars,
                proposed_after_chars=before_chars,
                after_chars=before_chars,
                maximum_final_chars=maximum,
                required_release_chars=max(0, before_chars - maximum),
                accepted=False,
                reason_code=EXPECTED_ORIGINAL_MISMATCH,
            )
        replacement = patch.get("replacement", _MISSING)
        if not isinstance(replacement, str):
            return _result(
                before_chars=before_chars,
                proposed_after_chars=before_chars,
                after_chars=before_chars,
                maximum_final_chars=maximum,
                required_release_chars=max(0, before_chars - maximum),
                accepted=False,
                reason_code=INVALID_REPLACEMENT_VALUE,
            )
        if not replacement.strip():
            return _result(
                before_chars=before_chars,
                proposed_after_chars=before_chars,
                after_chars=before_chars,
                maximum_final_chars=maximum,
                required_release_chars=max(0, before_chars - maximum),
                accepted=False,
                reason_code=EMPTY_REPLACEMENT,
            )
        if "\n" in replacement or "\r" in replacement:
            return _result(
                before_chars=before_chars,
                proposed_after_chars=before_chars,
                after_chars=before_chars,
                maximum_final_chars=maximum,
                required_release_chars=max(0, before_chars - maximum),
                accepted=False,
                reason_code=MULTILINE_REPLACEMENT,
            )
        normalized.append(patch)
        replacement_indexes.append(target_line.index)

    proposed_by_index = {
        index: str(patch["replacement"])
        for patch, index in zip(normalized, replacement_indexes, strict=True)
    }
    proposed_text = _render(catalog, proposed_by_index)
    proposed_after_chars = count_copywriting_visible_chars(proposed_text)
    required_release = max(0, proposed_after_chars - maximum)
    immutable_output = tuple(dict(patch) for patch in normalized)
    if required_release == 0:
        return _result(
            replacements=immutable_output,
            before_chars=before_chars,
            proposed_after_chars=proposed_after_chars,
            after_chars=proposed_after_chars,
            maximum_final_chars=maximum,
            required_release_chars=0,
            accepted=True,
            reason_code=NATURAL_BOUNDARY_REDUCTION_NOT_REQUIRED,
        )

    options_by_patch = [
        _sentence_prefix_options(str(patch["replacement"]))
        for patch in normalized
    ]
    # State key is capped at the required document-wide release.  The value
    # retains the actual release so the capped target always keeps the
    # least-destructive candidate.  This is a bounded deterministic dynamic
    # program, not a per-line allocation scheme.
    states: dict[int, tuple[int, tuple[int, ...]]] = {0: (0, ())}
    for options in options_by_patch:
        next_states: dict[int, tuple[int, tuple[int, ...]]] = {}
        for actual_release, selected_options in states.values():
            for option_index, option in enumerate(options):
                next_release = actual_release + option.release_chars
                state_key = min(required_release, next_release)
                candidate = (next_release, selected_options + (option_index,))
                existing = next_states.get(state_key)
                if (
                    existing is None
                    or candidate[0] < existing[0]
                    or (candidate[0] == existing[0] and candidate[1] < existing[1])
                ):
                    next_states[state_key] = candidate
        states = next_states

    final_state = states.get(required_release)
    if final_state is None:
        return _result(
            before_chars=before_chars,
            proposed_after_chars=proposed_after_chars,
            after_chars=proposed_after_chars,
            maximum_final_chars=maximum,
            required_release_chars=required_release,
            accepted=False,
            reason_code=NO_NATURAL_BOUNDARY_CAPACITY,
        )

    _actual_release, selected_options = final_state
    output = [dict(patch) for patch in normalized]
    reduced_line_ids: list[str] = []
    final_by_index: dict[int, str] = {}
    for output_patch, line_index, options, option_index in zip(
        output,
        replacement_indexes,
        options_by_patch,
        selected_options,
        strict=True,
    ):
        selected = options[option_index]
        original_replacement = str(output_patch["replacement"])
        if selected.replacement != original_replacement:
            output_patch["replacement"] = selected.replacement
            reduced_line_ids.append(str(output_patch["line_id"]))
        final_by_index[line_index] = selected.replacement
    final_text = _render(catalog, final_by_index)
    after_chars = count_copywriting_visible_chars(final_text)
    if after_chars > maximum:
        # The dynamic program computes the same visible-character metric as
        # final rendering.  Keeping this guard makes a future counter change
        # fail closed rather than allowing a non-natural retry.
        return _result(
            before_chars=before_chars,
            proposed_after_chars=proposed_after_chars,
            after_chars=after_chars,
            maximum_final_chars=maximum,
            required_release_chars=required_release,
            accepted=False,
            reason_code=NO_NATURAL_BOUNDARY_CAPACITY,
        )
    return _result(
        replacements=tuple(output),
        before_chars=before_chars,
        proposed_after_chars=proposed_after_chars,
        after_chars=after_chars,
        maximum_final_chars=maximum,
        required_release_chars=required_release,
        reduced_line_ids=tuple(reduced_line_ids),
        accepted=True,
        reason_code=NATURAL_BOUNDARY_REDUCTION_APPLIED,
    )


__all__ = [
    "DUPLICATE_LINE_ID",
    "EMPTY_REPLACEMENT",
    "EXCLUDED_LINE_ID",
    "EXPECTED_ORIGINAL_MISMATCH",
    "HotRewriteNaturalBoundaryReductionResult",
    "INVALID_REPLACEMENT_BATCH",
    "INVALID_REPLACEMENT_OBJECT",
    "INVALID_REPLACEMENT_VALUE",
    "INVALID_TOTAL_MAXIMUM_FINAL_CHARS",
    "MISSING_EXPECTED_ORIGINAL",
    "MISSING_LINE_ID",
    "MULTILINE_REPLACEMENT",
    "NATURAL_BOUNDARY_REDUCTION_APPLIED",
    "NATURAL_BOUNDARY_REDUCTION_NOT_REQUIRED",
    "NO_NATURAL_BOUNDARY_CAPACITY",
    "UNKNOWN_LINE_ID",
    "reduce_hot_rewrite_replacements_to_natural_boundaries",
]
