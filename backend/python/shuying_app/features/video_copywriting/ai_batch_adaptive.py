# -*- coding: utf-8 -*-
"""Video copywriting adaptive AI batch state helpers."""

from __future__ import annotations

from shuying_app.features.video_copywriting.ai_batch_adaptive_format import (
    VideoCopywritingAIBatchAdaptiveFormatMixin,
)
from shuying_app.features.video_copywriting.ai_batch_adaptive_outcome import (
    VideoCopywritingAIBatchAdaptiveOutcomeMixin,
)
from shuying_app.features.video_copywriting.ai_batch_adaptive_state import (
    VideoCopywritingAIBatchAdaptiveStateMixin,
    configure_video_copywriting_ai_batch_adaptive_state_dependencies,
)


def configure_video_copywriting_ai_batch_adaptive_dependencies(**deps):
    configure_video_copywriting_ai_batch_adaptive_state_dependencies(**deps)


class VideoCopywritingAIBatchAdaptiveMixin(
    VideoCopywritingAIBatchAdaptiveStateMixin,
    VideoCopywritingAIBatchAdaptiveOutcomeMixin,
    VideoCopywritingAIBatchAdaptiveFormatMixin,
):
    pass
