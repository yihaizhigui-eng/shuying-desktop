# -*- coding: utf-8 -*-

from .base import CallbackComponentAgent
from ..contracts import AgentComponent


class VideoCopywritingAgent(CallbackComponentAgent):
    component = AgentComponent.VIDEO_COPYWRITING
    display_name = "视频文案 Agent"
    dispatch_message = "正在根据完整剧情证据生成电影解说"
