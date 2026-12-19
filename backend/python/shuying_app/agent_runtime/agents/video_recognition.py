# -*- coding: utf-8 -*-

from .base import CallbackComponentAgent
from ..contracts import AgentComponent


class VideoRecognitionAgent(CallbackComponentAgent):
    component = AgentComponent.VIDEO_RECOGNITION
    display_name = "视频识别 Agent"
    dispatch_message = "正在组织视频识别工具和完整剧情证据"
