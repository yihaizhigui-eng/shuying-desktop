# -*- coding: utf-8 -*-
"""Internal AI gateway configuration loading."""

from __future__ import annotations

import json
import os
from pathlib import Path


def load_internal_ai_config(config_path, split_options):
    config = {}
    config_path = Path(config_path)
    if config_path.exists():
        try:
            with open(config_path, "r", encoding="utf-8") as file:
                payload = json.load(file)
            if isinstance(payload, dict):
                config.update(payload)
        except (OSError, json.JSONDecodeError):
            pass

    env_map = {
        "base_url": "CINEFLOW_AI_BASE_URL",
        "model": "CINEFLOW_AI_MODEL",
        "chat_path": "CINEFLOW_AI_CHAT_PATH",
        "responses_path": "CINEFLOW_AI_RESPONSES_PATH",
        "models_path": "CINEFLOW_AI_MODELS_PATH",
    }
    for key, env_name in env_map.items():
        env_value = os.environ.get(env_name, "").strip()
        if env_value:
            config[key] = env_value

    env_models = os.environ.get("CINEFLOW_AI_MODEL_OPTIONS", "").strip() or os.environ.get("CINEFLOW_AI_MODELS", "").strip()
    if env_models:
        config["models"] = split_options(env_models)
    elif isinstance(config.get("models"), str):
        config["models"] = split_options(config.get("models"))
    elif isinstance(config.get("model_options"), (list, str)):
        config["models"] = split_options(config.get("model_options"))

    return config


def get_dialogue_model_options(configured_models, primary_model, placeholder, split_options, is_real_option):
    options = []
    configured_models = split_options(configured_models)
    if primary_model:
        configured_models.insert(0, primary_model)
    for model in configured_models:
        if is_real_option(model) and model not in options:
            options.append(model)
    return options or [placeholder]


def get_domestic_dialogue_model_options(domestic_config, domestic_model, fallback_options, split_options, is_real_option):
    configured_models = split_options(
        os.environ.get("CINEFLOW_DOMESTIC_AI_MODEL_OPTIONS", "").strip()
        or os.environ.get("CINEFLOW_DOMESTIC_AI_MODELS", "").strip()
        or domestic_config.get("models", [])
        or domestic_config.get("model_options", [])
    )
    if domestic_model:
        configured_models.insert(0, domestic_model)
    options = []
    for model in configured_models:
        if is_real_option(model) and model not in options:
            options.append(model)
    return options or fallback_options
