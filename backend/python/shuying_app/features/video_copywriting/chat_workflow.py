# -*- coding: utf-8 -*-
"""Video copywriting chat and long-script generation workflow."""

from __future__ import annotations

from shuying_app.features.video_copywriting.chat_session import (
    VideoCopywritingChatSessionMixin,
    configure_video_copywriting_chat_session_dependencies,
)
from shuying_app.features.video_copywriting.chat_ai_calls import (
    VideoCopywritingChatAICallsMixin,
    configure_video_copywriting_chat_ai_calls_dependencies,
)
from shuying_app.features.video_copywriting.chat_long_generation import (
    VideoCopywritingChatLongGenerationMixin,
    configure_video_copywriting_chat_long_generation_dependencies,
)
from shuying_app.features.video_copywriting.chat_messages import (
    VideoCopywritingChatMessagesMixin,
    configure_video_copywriting_chat_messages_dependencies,
)
from shuying_app.features.video_copywriting.edit_budget import (
    VideoCopywritingEditBudgetMixin,
)
from shuying_app.features.video_copywriting.video_recognition_generation_strategy import (
    VideoRecognitionGenerationStrategyMixin,
)
from shuying_app.features.video_copywriting.script_evidence_alignment import (
    VideoCopywritingScriptEvidenceAlignmentMixin,
)

def configure_video_copywriting_chat_workflow_dependencies(**deps):
    configure_video_copywriting_chat_session_dependencies(**deps)
    configure_video_copywriting_chat_ai_calls_dependencies(**deps)
    configure_video_copywriting_chat_long_generation_dependencies(**deps)
    configure_video_copywriting_chat_messages_dependencies(**deps)

class VideoCopywritingChatWorkflowMixin(
    VideoCopywritingScriptEvidenceAlignmentMixin,
    VideoCopywritingEditBudgetMixin,
    VideoCopywritingChatMessagesMixin,
    VideoRecognitionGenerationStrategyMixin,
    VideoCopywritingChatLongGenerationMixin,
    VideoCopywritingChatAICallsMixin,
    VideoCopywritingChatSessionMixin,
):
    pass
