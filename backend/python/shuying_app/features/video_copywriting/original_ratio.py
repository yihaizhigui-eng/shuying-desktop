# -*- coding: utf-8 -*-
"""Original-dialogue ratio rules and customer-facing script checks."""

from __future__ import annotations

from shuying_app.features.video_copywriting.original_ratio_prompts import (
    VideoCopywritingOriginalRatioPromptsMixin,
    configure_video_copywriting_original_ratio_prompts_dependencies,
)

def configure_video_copywriting_original_ratio_dependencies(**deps):
    configure_video_copywriting_original_ratio_prompts_dependencies(**deps)


class VideoCopywritingOriginalRatioMixin(
    VideoCopywritingOriginalRatioPromptsMixin,
):
    pass
