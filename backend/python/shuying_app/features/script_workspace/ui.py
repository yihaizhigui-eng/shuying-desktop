# -*- coding: utf-8 -*-
"""Script workspace page and editor UI builders."""

from __future__ import annotations

from shuying_app.features.script_workspace.ui_wash import ScriptWorkspaceWashUIMixin
from shuying_app.features.script_workspace.ui_selected import ScriptWorkspaceSelectedUIMixin
from shuying_app.features.script_workspace.ui_prompt import ScriptWorkspacePromptUIMixin
from shuying_app.features.script_workspace.ui_controls import ScriptWorkspaceControlsUIMixin


class ScriptWorkspaceUIMixin(
    ScriptWorkspaceControlsUIMixin,
    ScriptWorkspacePromptUIMixin,
    ScriptWorkspaceSelectedUIMixin,
    ScriptWorkspaceWashUIMixin,
):
    pass
