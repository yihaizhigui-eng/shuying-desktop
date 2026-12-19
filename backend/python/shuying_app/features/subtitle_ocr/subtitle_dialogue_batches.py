"""Preplan row-preserving dialogue classification; never replay failed batches."""
from typing import Any


DIALOGUE_BATCH_ROWS = 256
DIALOGUE_BATCH_CHARS = 12_000


def plan_dialogue_batches(rows: list[dict[str, Any]]) -> list[tuple[int, int]]:
    """Return exclusive row ranges, with each source row classified exactly once.

    A single unusually large row stays intact in its own request: splitting its
    text would create multiple, possibly contradictory decisions for one row.
    The character target limits accumulation, not the accepted source text.
    """
    ranges = []
    start, chars = 0, 0
    for index, row in enumerate(rows):
        size = len(str(row.get("body") or "")) + len(str(row.get("prefix") or "")) + len(str(index + 1)) + 3
        if index > start and (index - start >= DIALOGUE_BATCH_ROWS or chars + size > DIALOGUE_BATCH_CHARS):
            ranges.append((start, index))
            start, chars = index, 0
        chars += size
    if start < len(rows):
        ranges.append((start, len(rows)))
    return ranges
