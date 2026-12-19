# -*- coding: utf-8 -*-

from .base import CallbackComponentAgent
from ..contracts import AgentComponent


class DataFeedbackAgent(CallbackComponentAgent):
    component = AgentComponent.DATA_FEEDBACK
    display_name = "数据反馈 Agent"
    dispatch_message = "正在分析账号作品表现并整理创作经验"
