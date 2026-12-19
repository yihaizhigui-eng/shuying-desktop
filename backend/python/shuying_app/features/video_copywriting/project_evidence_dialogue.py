# -*- coding: utf-8 -*-
"""Video copywriting project dialogue-layer evidence helpers."""

from __future__ import annotations

from shuying_app.features.video_copywriting.project_dialogue_cleaning import (
    VideoCopywritingProjectDialogueCleaningMixin,
    configure_project_dialogue_cleaning_dependencies,
)
from shuying_app.features.video_copywriting.project_dialogue_segments import (
    VideoCopywritingProjectDialogueSegmentsMixin,
    configure_project_dialogue_segments_dependencies,
)
def configure_video_copywriting_project_dialogue_dependencies(**deps):
    configure_project_dialogue_cleaning_dependencies(**deps)
    configure_project_dialogue_segments_dependencies(**deps)

class VideoCopywritingProjectDialogueMixin(
    VideoCopywritingProjectDialogueSegmentsMixin,
    VideoCopywritingProjectDialogueCleaningMixin,
):
    pass
