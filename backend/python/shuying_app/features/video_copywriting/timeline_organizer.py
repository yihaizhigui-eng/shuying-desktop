# -*- coding: utf-8 -*-
"""Video copywriting timeline cleanup, evidence graph, and local narrative organizer."""

from __future__ import annotations

from shuying_app.features.video_copywriting.timeline_text_utils import (
    VideoCopywritingTimelineTextUtilsMixin,
    configure_video_copywriting_timeline_text_utils_dependencies,
)
from shuying_app.features.video_copywriting.timeline_indexes import (
    VideoCopywritingTimelineIndexesMixin,
    configure_video_copywriting_timeline_indexes_dependencies,
)
from shuying_app.features.video_copywriting.timeline_organized_lines import (
    VideoCopywritingTimelineOrganizedLinesMixin,
    configure_video_copywriting_timeline_organized_lines_dependencies,
)
from shuying_app.features.video_copywriting.timeline_project_evidence import (
    VideoCopywritingTimelineProjectEvidenceMixin,
    configure_video_copywriting_timeline_project_evidence_dependencies,
)
from shuying_app.features.video_copywriting.timeline_context import (
    VideoCopywritingTimelineContextMixin,
    configure_video_copywriting_timeline_context_dependencies,
)

def configure_video_copywriting_timeline_organizer_dependencies(**deps):
    configure_video_copywriting_timeline_text_utils_dependencies(**deps)
    configure_video_copywriting_timeline_indexes_dependencies(**deps)
    configure_video_copywriting_timeline_organized_lines_dependencies(**deps)
    configure_video_copywriting_timeline_project_evidence_dependencies(**deps)
    configure_video_copywriting_timeline_context_dependencies(**deps)

class VideoCopywritingTimelineOrganizerMixin(
    VideoCopywritingTimelineContextMixin,
    VideoCopywritingTimelineProjectEvidenceMixin,
    VideoCopywritingTimelineOrganizedLinesMixin,
    VideoCopywritingTimelineIndexesMixin,
    VideoCopywritingTimelineTextUtilsMixin,
):
    pass
