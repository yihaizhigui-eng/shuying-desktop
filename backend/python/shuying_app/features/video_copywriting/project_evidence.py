# -*- coding: utf-8 -*-
"""Video copywriting project evidence and writing-shot index export."""

from __future__ import annotations

from shuying_app.features.video_copywriting.project_evidence_dialogue import (
    VideoCopywritingProjectDialogueMixin,
    configure_video_copywriting_project_dialogue_dependencies,
)
from shuying_app.features.video_copywriting.project_evidence_timeline import (
    VideoCopywritingProjectTimelineMixin,
    configure_video_copywriting_project_timeline_dependencies,
)
from shuying_app.features.video_copywriting.project_evidence_records import (
    VideoCopywritingProjectRecordsMixin,
    configure_video_copywriting_project_records_dependencies,
)
from shuying_app.features.video_copywriting.project_evidence_writing_text import (
    VideoCopywritingProjectWritingTextMixin,
    configure_video_copywriting_project_writing_text_dependencies,
)
def configure_video_copywriting_project_evidence_dependencies(**deps):
    configure_video_copywriting_project_dialogue_dependencies(**deps)
    configure_video_copywriting_project_timeline_dependencies(**deps)
    configure_video_copywriting_project_records_dependencies(**deps)
    configure_video_copywriting_project_writing_text_dependencies(**deps)

class VideoCopywritingProjectEvidenceMixin(
    VideoCopywritingProjectWritingTextMixin,
    VideoCopywritingProjectRecordsMixin,
    VideoCopywritingProjectTimelineMixin,
    VideoCopywritingProjectDialogueMixin,
):
    pass
