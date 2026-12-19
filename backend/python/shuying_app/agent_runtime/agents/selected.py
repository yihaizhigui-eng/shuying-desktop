# -*- coding: utf-8 -*-

from .base import CallbackComponentAgent
from ..contracts import AgentComponent


class SelectedAgent(CallbackComponentAgent):
    component = AgentComponent.SELECTED
    display_name = "精选 Agent"
    dispatch_message = "正在执行精选作品任务单"
