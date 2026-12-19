# -*- coding: utf-8 -*-

from .base import CallbackComponentAgent
from ..contracts import AgentComponent


class MergeAgent(CallbackComponentAgent):
    component = AgentComponent.MERGE
    display_name = "二合一主控 Agent"
    dispatch_message = "正在执行主稿控框架与第二参考稿整合任务单"
