"""Plan complete, bounded directory inputs before any model request."""
from typing import Any

DIRECTORY_SOURCE_CHARS = 12_000
DIRECTORY_NAME_CONTEXT = 12


def plan_directory_batches(
    rows: list[dict[str, Any]], *, max_chars: int = DIRECTORY_SOURCE_CHARS,
) -> list[dict[str, Any]]:
    if max_chars <= DIRECTORY_NAME_CONTEXT:
        raise ValueError("角色目录分批容量必须大于人物称呼长度")
    batches: list[dict[str, Any]] = []
    current: dict[str, Any] = {"rows": [], "spans": [], "chars": 0}

    def flush() -> None:
        nonlocal current
        if current["rows"]:
            batches.append(current)
            current = {"rows": [], "spans": [], "chars": 0}

    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        text = str(row.get("body") or "").strip()
        if not text:
            continue
        start = 0
        while start < len(text):
            end = min(len(text), start + max_chars)
            piece = text[start:end]
            separator = int(bool(current["rows"]))
            if current["chars"] + separator + len(piece) > max_chars:
                flush()
                separator = 0
            current["rows"].append({**row, "body": piece})
            current["spans"].append({"row": index + 1, "start": start, "end": end})
            current["chars"] += separator + len(piece)
            if end == len(text):
                break
            # An unusually long single OCR row must not cut a permitted
            # 12-character name out of both requests. Normal rows never split.
            flush()
            start = end - DIRECTORY_NAME_CONTEXT
    flush()
    return batches
