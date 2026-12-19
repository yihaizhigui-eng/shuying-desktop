# -*- coding: utf-8 -*-
"""Wash prompts, copy/export actions, and project reset helpers."""

from __future__ import annotations

from shuying_app.features.wash.actions_io import (
    WashIOActionsMixin,
    configure_actions_io_dependencies,
)
from shuying_app.features.wash.actions_prompt import (
    WashPromptActionsMixin,
    configure_actions_prompt_dependencies,
)
from shuying_app.features.wash.actions_reset import (
    WashResetActionsMixin,
    configure_actions_reset_dependencies,
)

_deps = {}
VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = ""
WASH_SIMILARITY_LIMIT = 50
WASH_SIMILARITY_REPAIR_TARGET = 40


def configure_wash_actions_dependencies(**deps):
    global VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER, WASH_SIMILARITY_LIMIT, WASH_SIMILARITY_REPAIR_TARGET
    _deps.update(deps)
    VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER = deps.get(
        "VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER",
        VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER,
    )
    WASH_SIMILARITY_LIMIT = deps.get("WASH_SIMILARITY_LIMIT", WASH_SIMILARITY_LIMIT)
    WASH_SIMILARITY_REPAIR_TARGET = deps.get("WASH_SIMILARITY_REPAIR_TARGET", WASH_SIMILARITY_REPAIR_TARGET)
    configure_actions_io_dependencies(**deps)
    configure_actions_prompt_dependencies(**deps)
    configure_actions_reset_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash action dependency not configured: {name}")
    return value


def format_wash_increment_points(*args, **kwargs):
    return _dep("format_wash_increment_points")(*args, **kwargs)


class WashActionsMixin(
    WashPromptActionsMixin,
    WashIOActionsMixin,
    WashResetActionsMixin,
):
    pass
