# -*- coding: utf-8 -*-
"""Client skill manager page."""

from __future__ import annotations

from shuying_app.features.skill_manager.logic import SkillManagerLogicMixin, configure_skill_manager_logic_dependencies
from shuying_app.features.skill_manager.ui_card import SkillManagerCard
from shuying_app.features.skill_manager.ui_list import SkillManagerListMixin
from shuying_app.features.skill_manager.ui_page import SkillManagerPageBuildMixin


def configure_skill_manager_ui_dependencies(**deps):
    configure_skill_manager_logic_dependencies(**deps)


class SkillManagerUIMixin(
    SkillManagerPageBuildMixin,
    SkillManagerListMixin,
    SkillManagerLogicMixin,
):
    pass


__all__ = [
    "SkillManagerCard",
    "SkillManagerUIMixin",
    "configure_skill_manager_ui_dependencies",
]
