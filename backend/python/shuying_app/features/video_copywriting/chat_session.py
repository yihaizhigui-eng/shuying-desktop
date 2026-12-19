# -*- coding: utf-8 -*-
"""Video copywriting recognition completion and chat input session flow."""

from __future__ import annotations

from shuying_app.features.video_copywriting.chat_session_completion import (
    VideoCopywritingChatSessionCompletionMixin,
    configure_video_copywriting_chat_session_completion_dependencies,
)
from shuying_app.features.video_copywriting.chat_session_input import (
    VideoCopywritingChatSessionInputMixin,
    configure_video_copywriting_chat_session_input_dependencies,
)
from shuying_app.features.video_copywriting.chat_session_send import (
    VideoCopywritingChatSessionSendMixin,
    configure_video_copywriting_chat_session_send_dependencies,
)
from shuying_app.features.video_copywriting.chat_session_worker import (
    VideoCopywritingChatSessionWorkerMixin,
    configure_video_copywriting_chat_session_worker_dependencies,
)

def configure_video_copywriting_chat_session_dependencies(**deps):
    configure_video_copywriting_chat_session_completion_dependencies(**deps)
    configure_video_copywriting_chat_session_input_dependencies(**deps)
    configure_video_copywriting_chat_session_send_dependencies(**deps)
    configure_video_copywriting_chat_session_worker_dependencies(**deps)

class VideoCopywritingChatSessionMixin(
    VideoCopywritingChatSessionWorkerMixin,
    VideoCopywritingChatSessionSendMixin,
    VideoCopywritingChatSessionInputMixin,
    VideoCopywritingChatSessionCompletionMixin,
):
    pass
