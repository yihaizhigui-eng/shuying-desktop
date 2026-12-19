# -*- coding: utf-8 -*-
"""Video copywriting style and long-script prompt rules."""

from __future__ import annotations

from shuying_app.features.video_copywriting.generation_prompt_messages import VideoCopywritingGenerationPromptMessagesMixin
from shuying_app.features.video_copywriting.prompt_contract_compiler import (
    VideoCopywritingPromptContractCompilerMixin,
)
from shuying_app.features.video_copywriting.generation_prompt_styles import (
    VideoCopywritingGenerationPromptStylesMixin,
    configure_generation_prompt_styles_dependencies,
)

def configure_video_copywriting_generation_prompt_rules_dependencies(**deps):
    configure_generation_prompt_styles_dependencies(**deps)


class VideoCopywritingGenerationPromptRulesMixin(
    VideoCopywritingGenerationPromptStylesMixin,
    VideoCopywritingPromptContractCompilerMixin,
    VideoCopywritingGenerationPromptMessagesMixin,
):
    pass
