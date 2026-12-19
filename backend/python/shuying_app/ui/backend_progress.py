# -*- coding: utf-8 -*-
"""Backend console progress animation helpers."""

from __future__ import annotations

from shuying_app.ui.backend_progress_animation import (
    BackendProgressAnimationMixin,
    configure_backend_progress_animation_dependencies,
)
from shuying_app.ui.backend_progress_lines import (
    BackendProgressLinesMixin,
    configure_backend_progress_lines_dependencies,
)
from shuying_app.ui.backend_progress_ratio import (
    BackendProgressRatioMixin,
    configure_backend_progress_ratio_dependencies,
)
from shuying_app.ui.backend_progress_recording import (
    BackendProgressRecordingMixin,
    configure_backend_progress_recording_dependencies,
)

_deps = {}


def configure_backend_progress_dependencies(**deps):
    _deps.update(deps)
    configure_backend_progress_animation_dependencies(**deps)
    configure_backend_progress_lines_dependencies(**deps)
    configure_backend_progress_ratio_dependencies(**deps)
    configure_backend_progress_recording_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"backend console dependency not configured: {name}")
    return value


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class BackendProgressMixin(
    BackendProgressRecordingMixin,
    BackendProgressAnimationMixin,
    BackendProgressLinesMixin,
    BackendProgressRatioMixin,
):
    pass
