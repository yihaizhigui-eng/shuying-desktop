# -*- coding: utf-8 -*-

from .base import CallbackComponentAgent
from ..contracts import AgentComponent


class DialogueReviewAgent(CallbackComponentAgent):
    component = AgentComponent.DIALOGUE_REVIEW
    display_name = "角色对白 Agent"
    dispatch_message = "正在核对角色、对白和上下文"
