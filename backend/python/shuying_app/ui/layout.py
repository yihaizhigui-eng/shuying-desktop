# -*- coding: utf-8 -*-
"""Main window layout mixin."""

from __future__ import annotations

from shuying_app.ui.layout_window import LayoutWindowMixin
from shuying_app.ui.layout_sidebar import LayoutSidebarMixin
from shuying_app.ui.layout_body import LayoutBodyMixin
from shuying_app.ui.layout_topbar import LayoutTopbarMixin


class LayoutMixin(
    LayoutTopbarMixin,
    LayoutBodyMixin,
    LayoutSidebarMixin,
    LayoutWindowMixin,
):
    pass
