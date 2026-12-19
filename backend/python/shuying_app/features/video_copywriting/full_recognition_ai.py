# -*- coding: utf-8 -*-
"""Adaptive AI batch execution for full recognition."""

from __future__ import annotations

from .full_recognition_ai_execute import (
    execute_video_copywriting_full_recognition_ai_batches,
    refresh_video_copywriting_ai_batch_start_progress,
)
from .full_recognition_ai_prepare import prepare_video_copywriting_full_recognition_ai_batches
from .full_recognition_ai_recovery import recover_video_copywriting_full_recognition_missing_results


class VideoCopywritingFullRecognitionAIMixin:
    def run_video_copywriting_full_recognition_ai_batches(self, video_path, selected_model, provider, task_id, state):
        ctx = prepare_video_copywriting_full_recognition_ai_batches(
            self,
            video_path,
            selected_model,
            provider,
            task_id,
            state,
        )
        refresh_video_copywriting_ai_batch_start_progress(self, task_id, ctx)
        if not execute_video_copywriting_full_recognition_ai_batches(
            self,
            video_path,
            selected_model,
            task_id,
            ctx,
        ):
            return False
        if not recover_video_copywriting_full_recognition_missing_results(self, video_path, task_id, ctx):
            return False
        state["provider_capability_profile"] = ctx["provider_capability_profile"]
        return True
