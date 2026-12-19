# -*- coding: utf-8 -*-
"""Component agents registered under the ShuYing supervisor."""

from .data_feedback import DataFeedbackAgent
from .dialogue_review import DialogueReviewAgent
from .humanization_review import HumanizationReviewAgent
from .merge import MergeAgent
from .quality_review import QualityReviewAgent
from .selected import SelectedAgent
from .skill_review import SkillReviewAgent
from .video_copywriting import VideoCopywritingAgent
from .video_recognition import VideoRecognitionAgent
from .wash import WashAgent

__all__ = [
    "DataFeedbackAgent",
    "DialogueReviewAgent",
    "HumanizationReviewAgent",
    "MergeAgent",
    "QualityReviewAgent",
    "SelectedAgent",
    "SkillReviewAgent",
    "VideoCopywritingAgent",
    "VideoRecognitionAgent",
    "WashAgent",
]
