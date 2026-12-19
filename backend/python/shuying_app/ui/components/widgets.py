# -*- coding: utf-8 -*-
"""Reusable Tk canvas widgets for the desktop UI."""

from __future__ import annotations

from shuying_app.ui.components.widget_runtime import (
    DIALOGUE_MODEL_PLACEHOLDER,
    blend,
    build_license_display,
    color_asset_name,
    configure_widget_dependencies,
    draw_breathing_dot,
    draw_icon,
    get_brand_icon_image,
    get_icon,
    hex_to_rgb,
    make_soft_glow,
    png_chunk,
    rgb_to_hex,
    rounded_gradient_rect,
    rounded_rect,
)
from shuying_app.ui.components.widget_brand import BrandLogo, AvatarIcon, Stamp, NavCard, SidebarGroup
from shuying_app.ui.components.widget_buttons import (
    IconActionButton,
    InstallButton,
    MiniCopyButton,
    WideCopyButton,
    RoundedTextButton,
    PillNextButton,
    OcrPillButton,
    ProviderChoiceButton,
)
from shuying_app.ui.components.widget_dropdown import StyledDropdown
from shuying_app.ui.components.widget_status import TopFlowItem, RemainingDaysPill, StepLineBadge, StatusPill, RoundedPanel

__all__ = [
    "DIALOGUE_MODEL_PLACEHOLDER",
    "configure_widget_dependencies",
    "get_icon",
    "get_brand_icon_image",
    "build_license_display",
    "color_asset_name",
    "hex_to_rgb",
    "rgb_to_hex",
    "blend",
    "png_chunk",
    "rounded_rect",
    "rounded_gradient_rect",
    "draw_icon",
    "make_soft_glow",
    "draw_breathing_dot",
    "BrandLogo",
    "AvatarIcon",
    "Stamp",
    "NavCard",
    "SidebarGroup",
    "IconActionButton",
    "InstallButton",
    "MiniCopyButton",
    "WideCopyButton",
    "RoundedTextButton",
    "PillNextButton",
    "OcrPillButton",
    "ProviderChoiceButton",
    "StyledDropdown",
    "TopFlowItem",
    "RemainingDaysPill",
    "StepLineBadge",
    "StatusPill",
    "RoundedPanel",
]
