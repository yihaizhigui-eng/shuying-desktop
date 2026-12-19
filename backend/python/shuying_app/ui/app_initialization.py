# -*- coding: utf-8 -*-
"""Main window runtime state initialization."""

from __future__ import annotations

from .app_initialization_config import (
    DATA_FEEDBACK_DEFAULT_ACCOUNT,
    DEFAULT_DIALOGUE_MODEL,
    JIYING_DEFAULT_STYLE_ID,
    VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER,
    VIDEO_COPYWRITING_ORIGINAL_RATIO_PLACEHOLDER,
    VIDEO_EXTRACT_DOWNLOAD_DIR,
    AggregateAIAPI,
    _dep,
    configure_app_initialization_dependencies,
    load_bucket_proxy_settings,
    load_data_feedback_accounts,
    load_license_status,
)
from .app_initialization_core import AppInitializationCoreMixin
from .app_initialization_feedback import AppInitializationFeedbackMixin
from .app_initialization_services import AppInitializationServicesMixin
from .app_initialization_subtitle import AppInitializationSubtitleMixin
from .app_initialization_video_copywriting import AppInitializationVideoCopywritingMixin


class AppInitializationMixin(
    AppInitializationCoreMixin,
    AppInitializationSubtitleMixin,
    AppInitializationVideoCopywritingMixin,
    AppInitializationFeedbackMixin,
    AppInitializationServicesMixin,
):
    def initialize_app_state(self):
        self.initialize_core_state()
        self.initialize_subtitle_state()
        self.initialize_video_copywriting_state()
        self.initialize_feedback_state()
        self.initialize_service_state()


__all__ = [
    "AppInitializationMixin",
    "configure_app_initialization_dependencies",
]
