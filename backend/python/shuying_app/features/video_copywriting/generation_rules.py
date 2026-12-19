# -*- coding: utf-8 -*-
"""Video copywriting generation rules, target parsing, and long-script prompts."""

from __future__ import annotations

from shuying_app.features.video_copywriting.generation_targets import (
    VideoCopywritingGenerationTargetsMixin,
    configure_video_copywriting_generation_targets_dependencies,
)
from shuying_app.features.video_copywriting.generation_dialogue_roles import (
    VideoCopywritingGenerationDialogueRolesMixin,
    configure_video_copywriting_generation_dialogue_roles_dependencies,
)
from shuying_app.features.video_copywriting.generation_prompt_rules import (
    VideoCopywritingGenerationPromptRulesMixin,
    configure_video_copywriting_generation_prompt_rules_dependencies,
)

def configure_video_copywriting_generation_rules_dependencies(**deps):
    configure_video_copywriting_generation_targets_dependencies(**deps)
    configure_video_copywriting_generation_dialogue_roles_dependencies(**deps)
    configure_video_copywriting_generation_prompt_rules_dependencies(**deps)


class VideoCopywritingGenerationRulesMixin(
    VideoCopywritingGenerationPromptRulesMixin,
    VideoCopywritingGenerationDialogueRolesMixin,
    VideoCopywritingGenerationTargetsMixin,
):
    pass
