# -*- coding: utf-8 -*-
"""Single source of truth for movie and TV ending length contracts."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

from shuying_app.services.output_length_control import build_output_length_contract


@dataclass(frozen=True)
class EndingContract:
    component: str
    ending_type: str
    label: str
    target_chars: int
    min_chars: int
    max_chars: int
    range_text: str
    task_kind: str = ""


class GeneratedEndingRejectedError(RuntimeError):
    """A one-shot ending response that exists but did not pass local audit.

    The task still fails and the candidate is never treated as an approved
    delivery.  Keeping the exact cleaned response on the exception lets the
    caller persist and display what the model actually generated instead of
    replacing it with an empty component.  No retry, repair or substitute text
    is performed here.
    """

    def __init__(
        self,
        message: str,
        *,
        generated_text: Any,
        ending_type: str,
        validation_error: str = "",
    ) -> None:
        super().__init__(str(message or "").strip())
        self.generated_text = str(generated_text or "").strip()
        self.ending_type = str(ending_type or "").strip().lower()
        self.validation_error = str(validation_error or "").strip()


_ENDING_CONTRACTS = {
    ("wash", "movie"): EndingContract(
        component="wash",
        ending_type="movie",
        label="爆款电影专用结尾",
        target_chars=400,
        min_chars=320,
        max_chars=460,
        range_text="三百二十至四百六十个汉字",
    ),
    ("selected", "movie"): EndingContract(
        component="selected",
        ending_type="movie",
        label="精选电影专用结尾",
        target_chars=400,
        min_chars=320,
        max_chars=460,
        range_text="三百二十至四百六十个汉字",
    ),
    ("merge", "movie"): EndingContract(
        component="merge",
        ending_type="movie",
        label="二合一电影专用结尾",
        target_chars=400,
        min_chars=320,
        max_chars=460,
        range_text="三百二十至四百六十个汉字",
    ),
    ("wash", "tv"): EndingContract(
        component="wash",
        ending_type="tv",
        label="爆款电视剧专用结尾",
        target_chars=100,
        min_chars=90,
        max_chars=110,
        range_text="九十至一百一十个汉字",
        task_kind="wash_tv_ending",
    ),
    ("selected", "tv"): EndingContract(
        component="selected",
        ending_type="tv",
        label="精选电视剧专用结尾",
        target_chars=300,
        min_chars=280,
        max_chars=320,
        range_text="二百八十至三百二十个汉字",
        task_kind="selected_tv_ending",
    ),
}


def _component_value(component: Any) -> str:
    value = getattr(component, "value", component)
    return str(value or "").strip().lower()


def get_ending_contract(component: Any, ending_type: str) -> EndingContract:
    key = (_component_value(component), str(ending_type or "").strip().lower())
    try:
        return _ENDING_CONTRACTS[key]
    except KeyError as error:
        raise ValueError(f"unsupported ending contract: {key[0]}/{key[1]}") from error


def resolve_ending_contract(
    component: Any,
    *,
    supplement_ending: bool = False,
    tv_ending: bool = False,
) -> EndingContract | None:
    if bool(tv_ending):
        return get_ending_contract(component, "tv")
    if bool(supplement_ending):
        return get_ending_contract(component, "movie")
    return None


def count_ending_chars(text: Any) -> int:
    return len(re.sub(r"\s+", "", str(text or "")))


def build_ending_output_length_contract(
    contract: EndingContract,
    *,
    task_kind: str = "",
    source: str = "script_workspace_ending",
) -> dict[str, Any]:
    """Expose the existing character contract to the shared budget planner."""

    length_contract = build_output_length_contract(
        target_chars=max(int(contract.target_chars or 0), 1),
        min_chars=max(int(contract.min_chars or 0), 1),
        max_chars=max(int(contract.max_chars or 0), 1),
        task_kind=str(task_kind or contract.task_kind or ""),
        source=source,
        # Ending length is a model-owned writing preference.  Keep the range
        # for prompt guidance and post-delivery metrics, but never turn it
        # into a client-side stream cutoff or hidden stop sentinel.
        hard_stop=False,
        suppress_length_stop_sentinel=True,
    )
    return length_contract.to_dict() if length_contract else {}
