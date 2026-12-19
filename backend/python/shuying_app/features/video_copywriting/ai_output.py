# -*- coding: utf-8 -*-
"""Video copywriting output cleanup, read-only review, and display finalization."""

from __future__ import annotations

from shuying_app.features.video_copywriting.ai_output_cleaning import (
    VideoCopywritingAIOutputCleaningMixin,
    configure_ai_output_cleaning_dependencies,
)
from shuying_app.features.video_copywriting.ai_output_finalize import VideoCopywritingAIOutputFinalizeMixin
from shuying_app.features.video_copywriting.script_quality_review_ai import (
    VideoRecognitionScriptQualityReviewMixin,
    configure_video_recognition_script_quality_review_dependencies,
)


def configure_video_copywriting_ai_output_dependencies(**deps):
    configure_ai_output_cleaning_dependencies(**deps)
    configure_video_recognition_script_quality_review_dependencies(**deps)


class VideoCopywritingAIOutputMixin(
    VideoRecognitionScriptQualityReviewMixin,
    VideoCopywritingAIOutputFinalizeMixin,
    VideoCopywritingAIOutputCleaningMixin,
):
    pass
