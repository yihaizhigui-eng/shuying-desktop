# -*- coding: utf-8 -*-

from .base import CallbackComponentAgent
from ..contracts import AgentComponent


class WashAgent(CallbackComponentAgent):
    component = AgentComponent.WASH
    display_name = "爆款洗稿 Agent"
    dispatch_message = "正在执行爆款洗稿任务单"
