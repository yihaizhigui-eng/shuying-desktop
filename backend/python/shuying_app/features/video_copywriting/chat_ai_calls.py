# -*- coding: utf-8 -*-
"""Video copywriting AI call helpers."""

from __future__ import annotations

from . import chat_ai_calls_config as _cfg
from .chat_ai_calls_config import (
    AIManager,
    is_model_placeholder,
    is_retryable_ai_error,
    redact_ai_secret,
)
from .chat_ai_calls_transport import (
    call_video_copywriting_ai_with_deadline,
    call_video_copywriting_chat_with_candidates,
    call_video_copywriting_stream_with_deadline,
)

AITransientError = _cfg.AITransientError


def configure_video_copywriting_chat_ai_calls_dependencies(**deps):
    global AITransientError
    _cfg.configure_video_copywriting_chat_ai_calls_dependencies(**deps)
    AITransientError = _cfg.AITransientError


class VideoCopywritingChatAICallsMixin:
    call_video_copywriting_ai_with_deadline = call_video_copywriting_ai_with_deadline
    call_video_copywriting_stream_with_deadline = call_video_copywriting_stream_with_deadline
    call_video_copywriting_chat_with_candidates = call_video_copywriting_chat_with_candidates


__all__ = [
    "AIManager",
    "AITransientError",
    "VideoCopywritingChatAICallsMixin",
    "call_video_copywriting_stream_with_deadline",
    "configure_video_copywriting_chat_ai_calls_dependencies",
    "is_model_placeholder",
    "is_retryable_ai_error",
    "redact_ai_secret",
]
