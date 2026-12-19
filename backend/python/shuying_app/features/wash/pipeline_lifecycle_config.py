# -*- coding: utf-8 -*-
"""Dependency bridge for wash pipeline lifecycle."""

from __future__ import annotations

_deps = {}
AI_SETTINGS_PATH = None
WASH_SIMILARITY_LIMIT = 0.50
WASH_SIMILARITY_REPAIR_TARGET = 0.40
AITransientError = RuntimeError


def configure_wash_pipeline_lifecycle_dependencies(**deps):
    global AI_SETTINGS_PATH, WASH_SIMILARITY_LIMIT, WASH_SIMILARITY_REPAIR_TARGET, AITransientError
    _deps.update(deps)
    AI_SETTINGS_PATH = deps.get("AI_SETTINGS_PATH", AI_SETTINGS_PATH)
    WASH_SIMILARITY_LIMIT = deps.get("WASH_SIMILARITY_LIMIT", WASH_SIMILARITY_LIMIT)
    WASH_SIMILARITY_REPAIR_TARGET = deps.get("WASH_SIMILARITY_REPAIR_TARGET", WASH_SIMILARITY_REPAIR_TARGET)
    AITransientError = deps.get("AITransientError", AITransientError)


def dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash pipeline dependency not configured: {name}")
    return value


def AggregateAIAPI(*args, **kwargs):
    return dep("AggregateAIAPI")(*args, **kwargs)


def AIManager(*args, **kwargs):
    return dep("AIManager")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return dep("is_retryable_ai_error")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return dep("redact_ai_secret")(*args, **kwargs)
