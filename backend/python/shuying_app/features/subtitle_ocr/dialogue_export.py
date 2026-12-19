# -*- coding: utf-8 -*-
"""Subtitle dialogue marking, export, and AI correction workflow."""

from __future__ import annotations

from pathlib import Path

from shuying_app.features.subtitle_ocr.dialogue_export_lifecycle import (
    SubtitleDialogueExportLifecycleMixin,
    configure_subtitle_dialogue_export_lifecycle_dependencies,
)
from shuying_app.features.subtitle_ocr.dialogue_marker_batch import (
    SubtitleDialogueMarkerBatchMixin,
    configure_subtitle_dialogue_marker_batch_dependencies,
)
from shuying_app.features.subtitle_ocr.dialogue_role_context import (
    SubtitleDialogueRoleContextMixin,
    configure_subtitle_dialogue_role_context_dependencies,
)
from shuying_app.features.subtitle_ocr.dialogue_marker_ai import (
    SubtitleDialogueMarkerAIMixin,
    configure_subtitle_dialogue_marker_ai_dependencies,
)
from shuying_app.features.subtitle_ocr.dialogue_marker_rules import (
    SubtitleDialogueMarkerRulesMixin,
    configure_subtitle_dialogue_marker_rules_dependencies,
)
from shuying_app.features.subtitle_ocr.dialogue_audio_fusion import (
    SubtitleDialogueAudioFusionMixin,
    configure_subtitle_dialogue_audio_fusion_dependencies,
)
from shuying_app.features.subtitle_ocr.dialogue_ocr_correction import (
    SubtitleDialogueOcrCorrectionMixin,
    configure_subtitle_dialogue_ocr_correction_dependencies,
)
from shuying_app.features.subtitle_ocr.dialogue_segment_apply import (
    SubtitleDialogueSegmentApplyMixin,
    configure_subtitle_dialogue_segment_apply_dependencies,
)

BASE_DIR = Path(".")
AI_SETTINGS_PATH = None
_deps = {}


def configure_subtitle_dialogue_export_dependencies(**deps):
    global BASE_DIR, AI_SETTINGS_PATH
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    AI_SETTINGS_PATH = deps.get("AI_SETTINGS_PATH", AI_SETTINGS_PATH)
    configure_subtitle_dialogue_export_lifecycle_dependencies(**deps)
    configure_subtitle_dialogue_marker_batch_dependencies(**deps)
    configure_subtitle_dialogue_role_context_dependencies(**deps)
    configure_subtitle_dialogue_marker_ai_dependencies(**deps)
    configure_subtitle_dialogue_marker_rules_dependencies(**deps)
    configure_subtitle_dialogue_audio_fusion_dependencies(**deps)
    configure_subtitle_dialogue_ocr_correction_dependencies(**deps)
    configure_subtitle_dialogue_segment_apply_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle dialogue export dependency not configured: {name}")
    return value


def AggregateAIAPI(*args, **kwargs):
    return _dep("AggregateAIAPI")(*args, **kwargs)


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class SubtitleDialogueExportMixin(
    SubtitleDialogueSegmentApplyMixin,
    SubtitleDialogueOcrCorrectionMixin,
    SubtitleDialogueAudioFusionMixin,
    SubtitleDialogueMarkerRulesMixin,
    SubtitleDialogueMarkerAIMixin,
    SubtitleDialogueRoleContextMixin,
    SubtitleDialogueMarkerBatchMixin,
    SubtitleDialogueExportLifecycleMixin,
):
    pass
