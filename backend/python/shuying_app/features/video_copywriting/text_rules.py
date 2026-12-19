# -*- coding: utf-8 -*-
"""Video copywriting text cleanup and final-script validation rules."""

from __future__ import annotations

from shuying_app.features.video_copywriting.text_rules_cleaning import (
    VideoCopywritingTextRulesCleaningMixin,
    configure_text_rules_cleaning_dependencies,
)
from shuying_app.features.video_copywriting.text_rules_dialogue import (
    VideoCopywritingTextRulesDialogueMixin,
    configure_text_rules_dialogue_dependencies,
)
from shuying_app.features.video_copywriting.text_rules_validation import (
    VideoCopywritingTextRulesValidationMixin,
    configure_text_rules_validation_dependencies,
)

VIDEO_COPYWRITING_ORIGINAL_DIALOGUE_RATIO_MAX = 0.20
VIDEO_COPYWRITING_ORIGINAL_DIALOGUE_RATIO_MIN = 0.05
VIDEO_COPYWRITING_ORIGINAL_DIALOGUE_RATIO_TARGET = 0.20


def configure_video_copywriting_text_rules_dependencies(**deps):
    global VIDEO_COPYWRITING_ORIGINAL_DIALOGUE_RATIO_MAX, VIDEO_COPYWRITING_ORIGINAL_DIALOGUE_RATIO_MIN, VIDEO_COPYWRITING_ORIGINAL_DIALOGUE_RATIO_TARGET
    VIDEO_COPYWRITING_ORIGINAL_DIALOGUE_RATIO_MAX = deps.get("VIDEO_COPYWRITING_ORIGINAL_DIALOGUE_RATIO_MAX", VIDEO_COPYWRITING_ORIGINAL_DIALOGUE_RATIO_MAX)
    VIDEO_COPYWRITING_ORIGINAL_DIALOGUE_RATIO_MIN = deps.get("VIDEO_COPYWRITING_ORIGINAL_DIALOGUE_RATIO_MIN", VIDEO_COPYWRITING_ORIGINAL_DIALOGUE_RATIO_MIN)
    VIDEO_COPYWRITING_ORIGINAL_DIALOGUE_RATIO_TARGET = deps.get("VIDEO_COPYWRITING_ORIGINAL_DIALOGUE_RATIO_TARGET", VIDEO_COPYWRITING_ORIGINAL_DIALOGUE_RATIO_TARGET)
    configure_text_rules_cleaning_dependencies(**deps)
    configure_text_rules_dialogue_dependencies(**deps)
    configure_text_rules_validation_dependencies(**deps)


class VideoCopywritingTextRulesMixin(
    VideoCopywritingTextRulesValidationMixin,
    VideoCopywritingTextRulesDialogueMixin,
    VideoCopywritingTextRulesCleaningMixin,
):
    pass
