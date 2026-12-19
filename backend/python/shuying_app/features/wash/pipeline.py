# -*- coding: utf-8 -*-
"""Wash generation pipeline, AI calls, repair passes, and export actions."""

from __future__ import annotations

from shuying_app.features.wash.pipeline_repairs import (
    WashPipelineRepairsMixin,
    configure_wash_pipeline_repairs_dependencies,
)
from shuying_app.features.wash.pipeline_lifecycle import (
    WashPipelineLifecycleMixin,
    configure_wash_pipeline_lifecycle_dependencies,
)
from shuying_app.features.wash.pipeline_layout import (
    WashPipelineLayoutMixin,
    configure_wash_pipeline_layout_dependencies,
)
from shuying_app.features.wash.pipeline_full_style import (
    WashPipelineFullStyleMixin,
    configure_wash_pipeline_full_style_dependencies,
)
from shuying_app.features.wash.pipeline_generation import (
    WashPipelineGenerationMixin,
    configure_wash_pipeline_generation_dependencies,
)
from shuying_app.features.wash.pipeline_finish import (
    WashPipelineFinishMixin,
    configure_wash_pipeline_finish_dependencies,
)

_deps = {}
AI_SETTINGS_PATH = None
WASH_SIMILARITY_LIMIT = 0.50
WASH_SIMILARITY_REPAIR_TARGET = 0.40
AITransientError = RuntimeError


def configure_wash_pipeline_dependencies(**deps):
    global AI_SETTINGS_PATH, WASH_SIMILARITY_LIMIT, WASH_SIMILARITY_REPAIR_TARGET, AITransientError
    _deps.update(deps)
    AI_SETTINGS_PATH = deps.get("AI_SETTINGS_PATH", AI_SETTINGS_PATH)
    WASH_SIMILARITY_LIMIT = deps.get("WASH_SIMILARITY_LIMIT", WASH_SIMILARITY_LIMIT)
    WASH_SIMILARITY_REPAIR_TARGET = deps.get("WASH_SIMILARITY_REPAIR_TARGET", WASH_SIMILARITY_REPAIR_TARGET)
    AITransientError = deps.get("AITransientError", AITransientError)
    configure_wash_pipeline_repairs_dependencies(**deps)
    configure_wash_pipeline_lifecycle_dependencies(**deps)
    configure_wash_pipeline_layout_dependencies(**deps)
    configure_wash_pipeline_full_style_dependencies(**deps)
    configure_wash_pipeline_generation_dependencies(**deps)
    configure_wash_pipeline_finish_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash pipeline dependency not configured: {name}")
    return value


def AggregateAIAPI(*args, **kwargs):
    return _dep("AggregateAIAPI")(*args, **kwargs)


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class WashPipelineMixin(
    WashPipelineFinishMixin,
    WashPipelineGenerationMixin,
    WashPipelineFullStyleMixin,
    WashPipelineLayoutMixin,
    WashPipelineLifecycleMixin,
    WashPipelineRepairsMixin,
):
    pass
