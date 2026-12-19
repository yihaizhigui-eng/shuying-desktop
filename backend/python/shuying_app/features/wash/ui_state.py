# -*- coding: utf-8 -*-
"""Wash editor UI state, progress, and scrollbar helpers."""

from __future__ import annotations

from shuying_app.features.wash.ui_state_editor import (
    WashUIStateEditorMixin,
    configure_wash_ui_state_editor_dependencies,
)
from shuying_app.features.wash.ui_state_output import (
    WashUIStateOutputMixin,
    configure_wash_ui_state_output_dependencies,
)
from shuying_app.features.wash.ui_state_progress import (
    WashUIStateProgressMixin,
    configure_wash_ui_state_progress_dependencies,
)
from shuying_app.features.wash.ui_state_scrollbars import (
    WashUIStateScrollbarsMixin,
    configure_wash_ui_state_scrollbars_dependencies,
)
from shuying_app.features.wash.ui_state_status import (
    WashUIStateStatusMixin,
    configure_wash_ui_state_status_dependencies,
)

_deps = {}


def configure_wash_ui_state_dependencies(**deps):
    _deps.update(deps)
    configure_wash_ui_state_editor_dependencies(**deps)
    configure_wash_ui_state_output_dependencies(**deps)
    configure_wash_ui_state_progress_dependencies(**deps)
    configure_wash_ui_state_scrollbars_dependencies(**deps)
    configure_wash_ui_state_status_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash UI state dependency not configured: {name}")
    return value


def rounded_gradient_rect(*args, **kwargs):
    return _dep("rounded_gradient_rect")(*args, **kwargs)


def rounded_rect(*args, **kwargs):
    return _dep("rounded_rect")(*args, **kwargs)


class WashUIStateMixin(
    WashUIStateEditorMixin,
    WashUIStateStatusMixin,
    WashUIStateOutputMixin,
    WashUIStateScrollbarsMixin,
    WashUIStateProgressMixin,
):
    pass
