# -*- coding: utf-8 -*-
"""Data feedback scoring, profile, and screenshot parsing mixin."""

from __future__ import annotations

from shuying_app.features.data_feedback.logic_metrics import (
    DataFeedbackLogicMetricsMixin,
    configure_data_feedback_logic_metrics_dependencies,
)
from shuying_app.features.data_feedback.logic_scoring import (
    DataFeedbackLogicScoringMixin,
    configure_data_feedback_logic_scoring_dependencies,
)
from shuying_app.features.data_feedback.logic_storage import (
    DataFeedbackLogicStorageMixin,
    configure_data_feedback_logic_storage_dependencies,
)
from shuying_app.features.data_feedback.logic_cloud_learning import (
    DataFeedbackCloudLearningMixin,
    configure_data_feedback_logic_cloud_learning_dependencies,
)
from shuying_app.features.data_feedback.logic_context import (
    DataFeedbackLogicContextMixin,
    configure_data_feedback_logic_context_dependencies,
)
from shuying_app.features.data_feedback.logic_screenshot_ai import (
    DataFeedbackLogicScreenshotAIMixin,
    configure_data_feedback_logic_screenshot_ai_dependencies,
)

_deps = {}
DATA_FEEDBACK_SOURCE_OPTIONS = ()
DATA_FEEDBACK_AGE_OPTIONS = ()
DATA_FEEDBACK_MODEL_PROMPT_LIMIT = 18


def configure_data_feedback_logic_dependencies(**deps):
    global DATA_FEEDBACK_SOURCE_OPTIONS, DATA_FEEDBACK_AGE_OPTIONS, DATA_FEEDBACK_MODEL_PROMPT_LIMIT
    _deps.update(deps)
    DATA_FEEDBACK_SOURCE_OPTIONS = deps.get("DATA_FEEDBACK_SOURCE_OPTIONS", DATA_FEEDBACK_SOURCE_OPTIONS)
    DATA_FEEDBACK_AGE_OPTIONS = deps.get("DATA_FEEDBACK_AGE_OPTIONS", DATA_FEEDBACK_AGE_OPTIONS)
    DATA_FEEDBACK_MODEL_PROMPT_LIMIT = deps.get("DATA_FEEDBACK_MODEL_PROMPT_LIMIT", DATA_FEEDBACK_MODEL_PROMPT_LIMIT)
    configure_data_feedback_logic_metrics_dependencies(**deps)
    configure_data_feedback_logic_scoring_dependencies(**deps)
    configure_data_feedback_logic_storage_dependencies(**deps)
    configure_data_feedback_logic_cloud_learning_dependencies(**deps)
    configure_data_feedback_logic_context_dependencies(**deps)
    configure_data_feedback_logic_screenshot_ai_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"data feedback logic dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def choose_fastest_video_copywriting_vision_model(*args, **kwargs):
    return _dep("choose_fastest_video_copywriting_vision_model")(*args, **kwargs)


def ensure_data_feedback_dir(*args, **kwargs):
    return _dep("ensure_data_feedback_dir")(*args, **kwargs)


def get_data_feedback_account_dir(*args, **kwargs):
    return _dep("get_data_feedback_account_dir")(*args, **kwargs)


def get_data_feedback_index_path(*args, **kwargs):
    return _dep("get_data_feedback_index_path")(*args, **kwargs)


def get_data_feedback_profile_path(*args, **kwargs):
    return _dep("get_data_feedback_profile_path")(*args, **kwargs)


def normalize_data_feedback_account_name(*args, **kwargs):
    return _dep("normalize_data_feedback_account_name")(*args, **kwargs)


def safe_load_json_file(*args, **kwargs):
    return _dep("safe_load_json_file")(*args, **kwargs)


def safe_save_json_file(*args, **kwargs):
    return _dep("safe_save_json_file")(*args, **kwargs)


class DataFeedbackLogicMixin(
    DataFeedbackLogicScreenshotAIMixin,
    DataFeedbackLogicContextMixin,
    DataFeedbackCloudLearningMixin,
    DataFeedbackLogicStorageMixin,
    DataFeedbackLogicScoringMixin,
    DataFeedbackLogicMetricsMixin,
):
    pass
