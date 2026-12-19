# -*- coding: utf-8 -*-
"""Internal aggregate AI configuration for runtime wiring."""

from __future__ import annotations

import os

from shuying_app.app.app_config import (
    DEFAULT_AGGREGATOR_CHAT_PATH,
    DEFAULT_AGGREGATOR_MODELS_PATH,
    DEFAULT_AGGREGATOR_RESPONSES_PATH,
    DIALOGUE_MODEL_PLACEHOLDER,
    INTERNAL_AI_CONFIG_PATH,
)
from shuying_app.services import ai_config as modular_ai_config

from .ai_runtime_model_helpers import is_real_ai_model_option, split_internal_model_options

def load_internal_ai_config():
    return modular_ai_config.load_internal_ai_config(INTERNAL_AI_CONFIG_PATH, split_internal_model_options)


INTERNAL_AI_CONFIG = load_internal_ai_config()
INTERNAL_AGGREGATOR_BASE_URL = str(INTERNAL_AI_CONFIG.get("base_url", "") or "").strip()
INTERNAL_AGGREGATOR_MODEL = str(INTERNAL_AI_CONFIG.get("model", "") or "").strip()
if not is_real_ai_model_option(INTERNAL_AGGREGATOR_MODEL):
    INTERNAL_AGGREGATOR_MODEL = ""
INTERNAL_AGGREGATOR_CHAT_PATH = str(INTERNAL_AI_CONFIG.get("chat_path", "") or DEFAULT_AGGREGATOR_CHAT_PATH).strip()
INTERNAL_AGGREGATOR_RESPONSES_PATH = str(INTERNAL_AI_CONFIG.get("responses_path", "") or DEFAULT_AGGREGATOR_RESPONSES_PATH).strip()
INTERNAL_AGGREGATOR_MODELS_PATH = str(INTERNAL_AI_CONFIG.get("models_path", "") or DEFAULT_AGGREGATOR_MODELS_PATH).strip()
INTERNAL_DOMESTIC_AI_CONFIG = INTERNAL_AI_CONFIG.get("domestic", {}) if isinstance(INTERNAL_AI_CONFIG.get("domestic"), dict) else {}
INTERNAL_DOMESTIC_AGGREGATOR_BASE_URL = str(
    os.environ.get("CINEFLOW_DOMESTIC_AI_BASE_URL", "").strip()
    or INTERNAL_DOMESTIC_AI_CONFIG.get("base_url", "")
).strip()
INTERNAL_DOMESTIC_AGGREGATOR_MODEL = str(
    os.environ.get("CINEFLOW_DOMESTIC_AI_MODEL", "").strip()
    or INTERNAL_DOMESTIC_AI_CONFIG.get("model", "")
).strip()
if not is_real_ai_model_option(INTERNAL_DOMESTIC_AGGREGATOR_MODEL):
    INTERNAL_DOMESTIC_AGGREGATOR_MODEL = ""
INTERNAL_DOMESTIC_AGGREGATOR_CHAT_PATH = str(
    os.environ.get("CINEFLOW_DOMESTIC_AI_CHAT_PATH", "").strip()
    or INTERNAL_DOMESTIC_AI_CONFIG.get("chat_path", "")
    or DEFAULT_AGGREGATOR_CHAT_PATH
).strip()
INTERNAL_DOMESTIC_AGGREGATOR_RESPONSES_PATH = str(
    os.environ.get("CINEFLOW_DOMESTIC_AI_RESPONSES_PATH", "").strip()
    or INTERNAL_DOMESTIC_AI_CONFIG.get("responses_path", "")
    or DEFAULT_AGGREGATOR_RESPONSES_PATH
).strip()
INTERNAL_DOMESTIC_AGGREGATOR_MODELS_PATH = str(
    os.environ.get("CINEFLOW_DOMESTIC_AI_MODELS_PATH", "").strip()
    or INTERNAL_DOMESTIC_AI_CONFIG.get("models_path", "")
    or DEFAULT_AGGREGATOR_MODELS_PATH
).strip()

def get_dialogue_model_options():
    return modular_ai_config.get_dialogue_model_options(
        INTERNAL_AI_CONFIG.get("models", []),
        INTERNAL_AGGREGATOR_MODEL,
        DIALOGUE_MODEL_PLACEHOLDER,
        split_internal_model_options,
        is_real_ai_model_option,
    )


DIALOGUE_MODEL_OPTIONS = get_dialogue_model_options()

def get_domestic_dialogue_model_options():
    return modular_ai_config.get_domestic_dialogue_model_options(
        INTERNAL_DOMESTIC_AI_CONFIG,
        INTERNAL_DOMESTIC_AGGREGATOR_MODEL,
        DIALOGUE_MODEL_OPTIONS,
        split_internal_model_options,
        is_real_ai_model_option,
    )


DOMESTIC_DIALOGUE_MODEL_OPTIONS = get_domestic_dialogue_model_options()
