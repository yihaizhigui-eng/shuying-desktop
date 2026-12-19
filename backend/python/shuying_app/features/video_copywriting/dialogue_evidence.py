# -*- coding: utf-8 -*-
"""Video copywriting dialogue evidence extraction and repair helpers."""

from __future__ import annotations

from shuying_app.features.video_copywriting.dialogue_evidence_extract import (
    VideoCopywritingDialogueEvidenceExtractMixin,
    configure_video_copywriting_dialogue_evidence_extract_dependencies,
)
from shuying_app.features.video_copywriting.dialogue_evidence_match import (
    VideoCopywritingDialogueEvidenceMatchMixin,
)
from shuying_app.features.video_copywriting.dialogue_evidence_text import (
    VideoCopywritingDialogueEvidenceTextMixin,
    configure_video_copywriting_dialogue_evidence_text_dependencies,
)

def configure_video_copywriting_dialogue_evidence_dependencies(**deps):
    configure_video_copywriting_dialogue_evidence_extract_dependencies(**deps)
    configure_video_copywriting_dialogue_evidence_text_dependencies(**deps)


class VideoCopywritingDialogueEvidenceMixin(
    VideoCopywritingDialogueEvidenceTextMixin,
    VideoCopywritingDialogueEvidenceExtractMixin,
    VideoCopywritingDialogueEvidenceMatchMixin,
):
    pass
