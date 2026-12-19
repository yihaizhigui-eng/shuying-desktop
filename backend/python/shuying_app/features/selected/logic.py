# -*- coding: utf-8 -*-
"""Selected-script generation workflow mixin."""

from __future__ import annotations

from shuying_app.features.selected.logic_lifecycle import (
    SelectedLogicLifecycleMixin,
    configure_selected_logic_lifecycle_dependencies,
)
from shuying_app.features.selected.logic_text import (
    SelectedLogicTextMixin,
    configure_selected_logic_text_dependencies,
)
from shuying_app.features.selected.logic_prompts import (
    SelectedLogicPromptsMixin,
    configure_selected_logic_prompts_dependencies,
)
from shuying_app.features.selected.logic_ai import (
    SelectedLogicAIMixin,
    configure_selected_logic_ai_dependencies,
)
from shuying_app.features.selected.logic_worker import (
    SelectedLogicWorkerMixin,
    configure_selected_logic_worker_dependencies,
)

_deps = {}


def configure_selected_logic_dependencies(**deps):
    _deps.update(deps)
    globals().update(deps)
    configure_selected_logic_lifecycle_dependencies(**deps)
    configure_selected_logic_text_dependencies(**deps)
    configure_selected_logic_prompts_dependencies(**deps)
    configure_selected_logic_ai_dependencies(**deps)
    configure_selected_logic_worker_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"selected logic dependency not configured: {name}")
    return value


class SelectedLogicMixin(
    SelectedLogicWorkerMixin,
    SelectedLogicAIMixin,
    SelectedLogicPromptsMixin,
    SelectedLogicTextMixin,
    SelectedLogicLifecycleMixin,
):
    pass
