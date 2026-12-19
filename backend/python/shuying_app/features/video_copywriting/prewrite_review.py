# -*- coding: utf-8 -*-
"""Video copywriting prewrite role review and cache helpers."""

from __future__ import annotations

from shuying_app.features.video_copywriting.prewrite_review_overrides import (
    VideoCopywritingPrewriteReviewOverridesMixin,
)
from shuying_app.features.video_copywriting.prewrite_review_ai import (
    VideoCopywritingPrewriteReviewAIMixin,
)
from shuying_app.features.video_copywriting.prewrite_review_prompt import (
    VideoCopywritingPrewriteReviewPromptMixin,
)


class VideoCopywritingPrewriteReviewMixin(
    VideoCopywritingPrewriteReviewPromptMixin,
    VideoCopywritingPrewriteReviewAIMixin,
    VideoCopywritingPrewriteReviewOverridesMixin,
):
    pass
