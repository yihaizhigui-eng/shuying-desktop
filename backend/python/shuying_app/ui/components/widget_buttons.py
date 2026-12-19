# -*- coding: utf-8 -*-
"""Reusable canvas button widgets compatibility facade."""

from __future__ import annotations

from .widget_buttons_action import IconActionButton, InstallButton
from .widget_buttons_copy import MiniCopyButton, WideCopyButton
from .widget_buttons_provider import ProviderChoiceButton
from .widget_buttons_text import OcrPillButton, PillNextButton, RoundedTextButton

__all__ = [
    "IconActionButton",
    "InstallButton",
    "MiniCopyButton",
    "OcrPillButton",
    "PillNextButton",
    "ProviderChoiceButton",
    "RoundedTextButton",
    "WideCopyButton",
]
