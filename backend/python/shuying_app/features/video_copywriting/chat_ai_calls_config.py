# -*- coding: utf-8 -*-
"""Dependency wiring for video-copywriting chat AI calls."""

from __future__ import annotations

_deps = {}
AITransientError = RuntimeError


def configure_video_copywriting_chat_ai_calls_dependencies(**deps):
    global AITransientError
    _deps.update(deps)
    AITransientError = deps.get("AITransientError", AITransientError)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting chat workflow dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def is_model_placeholder(*args, **kwargs):
    return _dep("is_model_placeholder")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)
