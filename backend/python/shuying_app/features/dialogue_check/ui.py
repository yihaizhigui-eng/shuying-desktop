# -*- coding: utf-8 -*-
"""Dialogue check page UI, progress, and scrollbar helpers."""

from __future__ import annotations

from shuying_app.features.dialogue_check.ui_responsive import DialogueCheckUIResponsiveMixin
from shuying_app.features.dialogue_check.ui_page import DialogueCheckUIPageMixin
from shuying_app.features.dialogue_check.ui_files import DialogueCheckUIFilesMixin
from shuying_app.features.dialogue_check.ui_result import DialogueCheckUIResultMixin
from shuying_app.features.dialogue_check.ui_progress import DialogueCheckUIProgressMixin


class DialogueCheckUIMixin(
    DialogueCheckUIProgressMixin,
    DialogueCheckUIResultMixin,
    DialogueCheckUIFilesMixin,
    DialogueCheckUIPageMixin,
    DialogueCheckUIResponsiveMixin,
):
    pass
