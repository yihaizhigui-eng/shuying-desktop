# -*- coding: utf-8 -*-
"""AI runtime settings normalization."""

from __future__ import annotations

from shuying_app.services import ai_settings as modular_ai_settings

from .ai_runtime_internal_config import (
    DIALOGUE_MODEL_OPTIONS,
    INTERNAL_AGGREGATOR_BASE_URL,
    INTERNAL_AGGREGATOR_MODEL,
    INTERNAL_DOMESTIC_AGGREGATOR_BASE_URL,
    INTERNAL_DOMESTIC_AGGREGATOR_MODEL,
)
from .ai_runtime_model_helpers import (
    is_model_placeholder,
    is_real_ai_model_option,
    split_internal_model_options,
)
from .ai_runtime_presets import AI_PROVIDER_PRESETS

def default_ai_api_settings():
    return modular_ai_settings.default_ai_api_settings(AI_PROVIDER_PRESETS)


def normalize_ai_base_url(base_url):
    return modular_ai_settings.normalize_ai_base_url(base_url)


def normalize_ai_api_settings(raw):
    return modular_ai_settings.normalize_ai_api_settings(
        raw,
        AI_PROVIDER_PRESETS,
        DIALOGUE_MODEL_OPTIONS,
        split_internal_model_options,
        is_real_ai_model_option,
        is_model_placeholder,
        internal_aggregator_base_url=INTERNAL_AGGREGATOR_BASE_URL,
        internal_aggregator_model=INTERNAL_AGGREGATOR_MODEL,
        internal_domestic_base_url=INTERNAL_DOMESTIC_AGGREGATOR_BASE_URL,
        internal_domestic_model=INTERNAL_DOMESTIC_AGGREGATOR_MODEL,
    )
