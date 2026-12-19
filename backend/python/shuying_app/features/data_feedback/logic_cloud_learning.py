# -*- coding: utf-8 -*-
"""Compatibility facade for data feedback cloud learning."""

from __future__ import annotations

from shuying_app.features.data_feedback.cloud_learning_deps import (
    CLOUD_LEARNING_ENDPOINT,
    CLOUD_LEARNING_MAX_BATCH,
    CLOUD_LEARNING_MAX_PENDING,
    CLOUD_LEARNING_MIN_SCRIPT_CHARS,
    CLOUD_LEARNING_QUEUE_FILE,
    CLOUD_LEARNING_SCORE_FLOOR,
    call_auth_server,
    configure_data_feedback_logic_cloud_learning_dependencies,
    ensure_data_feedback_dir,
    get_local_device_id,
    load_license_status,
    normalize_data_feedback_account_name,
    normalize_license_status,
    safe_load_json_file,
    safe_save_json_file,
)
from shuying_app.features.data_feedback.cloud_learning_flow import DataFeedbackCloudLearningFlowMixin
from shuying_app.features.data_feedback.cloud_learning_payload import DataFeedbackCloudLearningPayloadMixin
from shuying_app.features.data_feedback.cloud_learning_queue import DataFeedbackCloudLearningQueueMixin
from shuying_app.features.data_feedback.cloud_learning_upload import DataFeedbackCloudLearningUploadMixin


class DataFeedbackCloudLearningMixin(
    DataFeedbackCloudLearningUploadMixin,
    DataFeedbackCloudLearningFlowMixin,
    DataFeedbackCloudLearningPayloadMixin,
    DataFeedbackCloudLearningQueueMixin,
):
    pass
