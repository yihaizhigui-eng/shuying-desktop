# -*- coding: utf-8 -*-
"""Backend progress console and profile menu mixin."""

from __future__ import annotations

from shuying_app.ui.backend_logs import BackendLogsMixin, configure_backend_logs_dependencies
from shuying_app.ui.backend_clicks import BackendClicksMixin, configure_backend_clicks_dependencies
from shuying_app.ui.backend_progress import BackendProgressMixin, configure_backend_progress_dependencies
from shuying_app.ui.backend_window import BackendWindowMixin, configure_backend_window_dependencies
from shuying_app.ui.profile_menu import ProfileMenuMixin, configure_profile_menu_dependencies

_deps = {}


def configure_backend_console_dependencies(**deps):
    _deps.update(deps)
    configure_backend_logs_dependencies(**deps)
    configure_backend_clicks_dependencies(**deps)
    configure_backend_progress_dependencies(**deps)
    configure_backend_window_dependencies(**deps)
    configure_profile_menu_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"backend console dependency not configured: {name}")
    return value


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class BackendConsoleMixin(
    ProfileMenuMixin,
    BackendWindowMixin,
    BackendProgressMixin,
    BackendClicksMixin,
    BackendLogsMixin,
):
    pass
