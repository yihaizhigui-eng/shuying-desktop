# -*- coding: utf-8 -*-
"""Atomic, source-checked single-line patches for hot-rewrite narration.

The contract is intentionally narrower than JSON Patch: a repair may replace
one approved physical line only after proving it still has the exact source
text the model audited.  It cannot add, remove, move, or split lines.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from shuying_app.features.selected.dialogue_blocks import parse_protected_dialogue_line


@dataclass(frozen=True, slots=True)
class HotRewritePatchLine:
    """One immutable physical source line and its stable local identifier."""

    line_id: str
    index: int
    text: str
    ending: str
    protected_dialogue: bool


@dataclass(frozen=True, slots=True)
class HotRewritePatchRejection:
    """A precise reason why one submitted patch was refused."""

    patch_index: int
    line_id: str
    reason: str


@dataclass(frozen=True, slots=True)
class HotRewriteLocalPatchResult:
    """The complete new document or the untouched original on any rejection."""

    text: str
    applied: bool
    applied_line_ids: tuple[str, ...]
    rejections: tuple[HotRewritePatchRejection, ...]


def _split_physical_line(raw_line: str) -> tuple[str, str]:
    if raw_line.endswith("\r\n"):
        return raw_line[:-2], "\r\n"
    if raw_line.endswith("\n") or raw_line.endswith("\r"):
        return raw_line[:-1], raw_line[-1:]
    return raw_line, ""


def catalog_hot_rewrite_lines(text: object) -> tuple[HotRewritePatchLine, ...]:
    """Assign deterministic ``L1``… ids without changing any source bytes."""

    source = "" if text is None else str(text)
    lines: list[HotRewritePatchLine] = []
    for index, raw_line in enumerate(source.splitlines(keepends=True)):
        line, ending = _split_physical_line(raw_line)
        lines.append(
            HotRewritePatchLine(
                line_id=f"L{index + 1}",
                index=index,
                text=line,
                ending=ending,
                protected_dialogue=parse_protected_dialogue_line(line) is not None,
            )
        )
    return tuple(lines)


def _normalize_approved_line_ids(approved_line_ids: Iterable[object] | None) -> set[str]:
    if isinstance(approved_line_ids, str):
        candidates: Iterable[object] = (approved_line_ids,)
    else:
        candidates = approved_line_ids or ()
    return {
        line_id
        for item in candidates
        if (line_id := str(item or "").strip())
    }


def _invalid_document_result(source: str) -> HotRewriteLocalPatchResult:
    return HotRewriteLocalPatchResult(
        text=source,
        applied=False,
        applied_line_ids=(),
        rejections=(
            HotRewritePatchRejection(
                patch_index=-1,
                line_id="",
                reason="invalid_patch_document",
            ),
        ),
    )


def apply_approved_line_replacements(
    text: object,
    patches: Iterable[Mapping[str, object]] | None,
    *,
    approved_line_ids: Iterable[object] | None,
) -> HotRewriteLocalPatchResult:
    """Atomically apply approved, exact-match, one-line ``replace`` patches.

    Every patch must use ``op='replace'``, one known approved ``line_id``, an
    exact ``expected_original`` precondition, and a non-empty single-line
    ``value``.  Protected source dialogue and new bracketed dialogue are both
    forbidden.  If any patch is invalid, no patch is applied and the original
    complete text is returned with per-patch rejection reasons.
    """

    source = "" if text is None else str(text)
    if patches is None:
        patch_items: tuple[Mapping[str, object], ...] = ()
    elif isinstance(patches, (str, bytes, Mapping)):
        return _invalid_document_result(source)
    else:
        try:
            patch_items = tuple(patches)
        except TypeError:
            return _invalid_document_result(source)

    catalog = catalog_hot_rewrite_lines(source)
    lines_by_id = {line.line_id: line for line in catalog}
    allowed_line_ids = _normalize_approved_line_ids(approved_line_ids)
    replacements: dict[int, str] = {}
    seen_line_ids: set[str] = set()
    rejections: list[HotRewritePatchRejection] = []

    for patch_index, patch in enumerate(patch_items):
        if not isinstance(patch, Mapping):
            rejections.append(HotRewritePatchRejection(patch_index, "", "invalid_patch_object"))
            continue

        if patch.get("op") != "replace":
            rejections.append(
                HotRewritePatchRejection(
                    patch_index,
                    str(patch.get("line_id") or "").strip(),
                    "unsupported_operation",
                )
            )
            continue

        line_id = str(patch.get("line_id") or "").strip()
        if not line_id:
            rejections.append(HotRewritePatchRejection(patch_index, "", "missing_line_id"))
            continue
        if line_id in seen_line_ids:
            rejections.append(HotRewritePatchRejection(patch_index, line_id, "duplicate_line_id"))
            continue
        seen_line_ids.add(line_id)

        target_line = lines_by_id.get(line_id)
        if target_line is None:
            rejections.append(HotRewritePatchRejection(patch_index, line_id, "unknown_line_id"))
            continue
        if line_id not in allowed_line_ids:
            rejections.append(HotRewritePatchRejection(patch_index, line_id, "line_not_approved"))
            continue

        if "expected_original" not in patch:
            rejections.append(HotRewritePatchRejection(patch_index, line_id, "missing_expected_original"))
            continue
        expected_original = patch.get("expected_original")
        if not isinstance(expected_original, str) or expected_original != target_line.text:
            rejections.append(HotRewritePatchRejection(patch_index, line_id, "expected_original_mismatch"))
            continue
        if target_line.protected_dialogue:
            rejections.append(HotRewritePatchRejection(patch_index, line_id, "protected_dialogue_edit_forbidden"))
            continue

        if "value" not in patch or not isinstance(patch.get("value"), str):
            rejections.append(HotRewritePatchRejection(patch_index, line_id, "invalid_replacement_value"))
            continue
        replacement = str(patch["value"])
        if not replacement.strip():
            rejections.append(HotRewritePatchRejection(patch_index, line_id, "empty_replacement"))
            continue
        if "\n" in replacement or "\r" in replacement:
            rejections.append(HotRewritePatchRejection(patch_index, line_id, "multiline_replacement"))
            continue
        if parse_protected_dialogue_line(replacement) is not None:
            rejections.append(
                HotRewritePatchRejection(
                    patch_index,
                    line_id,
                    "unexpected_protected_dialogue_replacement",
                )
            )
            continue
        replacements[target_line.index] = replacement

    if rejections:
        return HotRewriteLocalPatchResult(
            text=source,
            applied=False,
            applied_line_ids=(),
            rejections=tuple(rejections),
        )

    if not replacements:
        return HotRewriteLocalPatchResult(
            text=source,
            applied=False,
            applied_line_ids=(),
            rejections=(),
        )

    patched = "".join(
        f"{replacements.get(line.index, line.text)}{line.ending}"
        for line in catalog
    )
    return HotRewriteLocalPatchResult(
        text=patched,
        applied=True,
        applied_line_ids=tuple(line.line_id for line in catalog if line.index in replacements),
        rejections=(),
    )


__all__ = [
    "HotRewriteLocalPatchResult",
    "HotRewritePatchLine",
    "HotRewritePatchRejection",
    "apply_approved_line_replacements",
    "catalog_hot_rewrite_lines",
]
