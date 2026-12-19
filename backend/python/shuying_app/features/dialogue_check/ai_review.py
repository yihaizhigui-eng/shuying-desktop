# -*- coding: utf-8 -*-
"""Dialogue check AI review, chunking, and text normalization."""

from __future__ import annotations

from pathlib import Path

from shuying_app.features.dialogue_check.ai_review_text import (
    DialogueCheckAIReviewTextMixin,
    configure_dialogue_ai_review_text_dependencies,
)
from shuying_app.features.dialogue_check.ai_review_chunks import (
    DialogueCheckAIReviewChunksMixin,
    configure_dialogue_ai_review_chunks_dependencies,
)
from shuying_app.features.dialogue_check.ai_review_markers import (
    DialogueCheckAIReviewMarkersMixin,
    configure_dialogue_ai_review_markers_dependencies,
)
from shuying_app.features.dialogue_check.ai_review_runner import (
    DialogueCheckAIReviewRunnerMixin,
    configure_dialogue_ai_review_runner_dependencies,
    probe_dialogue_model_access,
)
from shuying_app.features.dialogue_check.ai_review_prompts import (
    DialogueCheckAIReviewPromptsMixin,
    configure_dialogue_ai_review_prompts_dependencies,
)

_deps = {}
AI_SETTINGS_PATH = Path("ai_settings.json")


def configure_dialogue_check_ai_review_dependencies(**deps):
    global AI_SETTINGS_PATH
    _deps.update(deps)
    AI_SETTINGS_PATH = deps.get("AI_SETTINGS_PATH", AI_SETTINGS_PATH)
    configure_dialogue_ai_review_text_dependencies(**deps)
    configure_dialogue_ai_review_chunks_dependencies(**deps)
    configure_dialogue_ai_review_markers_dependencies(**deps)
    configure_dialogue_ai_review_runner_dependencies(**deps)
    configure_dialogue_ai_review_prompts_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"dialogue check AI review dependency not configured: {name}")
    return value



def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def AggregateAIAPI(*args, **kwargs):
    return _dep("AggregateAIAPI")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


def probe_selected_dialogue_model(*args, **kwargs):
    return probe_dialogue_model_access(*args, **kwargs)


class DialogueCheckAIReviewMixin(
    DialogueCheckAIReviewPromptsMixin,
    DialogueCheckAIReviewRunnerMixin,
    DialogueCheckAIReviewMarkersMixin,
    DialogueCheckAIReviewChunksMixin,
    DialogueCheckAIReviewTextMixin,
):
    pass
