# -*- coding: utf-8 -*-
"""Request-shaped output budgets for subtitle utility calls.

Subtitle calls are compact transformations rather than open-ended writing.
Their output allowance must therefore come from the current line/JSON shape,
not from a task-wide token constant or a client-side reasoning quota.
"""

from __future__ import annotations

import json
from typing import Any, Iterable

from shuying_app.services.output_length_control import (
    build_output_length_contract,
    estimate_visible_text_output_token_budget,
)


def _text(value: Any) -> str:
    return str(value or "").strip()


def subtitle_line_output_length_contract(
    lines: Iterable[Any],
    *,
    task_kind: str,
    source: str,
    role_names: Iterable[Any] | None = None,
    include_role_marker: bool = False,
) -> dict[str, Any]:
    """Return a normal-text contract for one numbered subtitle response.

    The expected output preserves every current input line.  Role prefixes are
    sized from the live role candidates (with a small concrete identity label
    only when no candidates are available), rather than a token floor.
    """

    current_lines = [_text(line) for line in lines or []]
    candidates = [_text(item) for item in role_names or [] if _text(item)]
    role_chars = max([len(item) for item in candidates] or [len("具体身份")])
    output_chars = 0
    for index, line in enumerate(current_lines, 1):
        prefix_chars = len(str(index)) + 1  # number + tab
        marker_chars = role_chars + 2 if include_role_marker else 0
        output_chars += prefix_chars + len(line) + marker_chars + 1  # newline
    output_chars = max(output_chars, 1)
    contract = build_output_length_contract(
        target_chars=output_chars,
        min_chars=output_chars,
        max_chars=output_chars,
        task_kind=task_kind,
        source=source,
        hard_stop=False,
        suppress_length_stop_sentinel=True,
    )
    return contract.to_dict() if contract else {}


def subtitle_compact_json_output_plan(
    output_shape: Any,
    *,
    model: str,
    task_kind: str,
    source: str,
) -> tuple[dict[str, Any], int]:
    """Plan a compact JSON response from its concrete live shape.

    Compact JSON task kinds deliberately bypass generic gateway cap injection.
    Supplying this request-shaped cap keeps that path dynamic while still
    allowing the gateway to remove stale provider/task output and thinking
    overrides.
    """

    try:
        shape_text = json.dumps(output_shape, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError):
        shape_text = "{}"
    output_chars = max(len(shape_text), 1)
    contract = build_output_length_contract(
        target_chars=output_chars,
        min_chars=output_chars,
        max_chars=output_chars,
        task_kind=task_kind,
        source=source,
        hard_stop=False,
        suppress_length_stop_sentinel=True,
        structured_json=True,
    )
    max_tokens = estimate_visible_text_output_token_budget(
        output_chars,
        model=str(model or ""),
        task_kind=task_kind,
        output_shape_only=True,
    )
    return (contract.to_dict() if contract else {}), max(max_tokens, 1)
