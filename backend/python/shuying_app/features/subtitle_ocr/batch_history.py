# -*- coding: utf-8 -*-
"""Subtitle OCR batch extraction and history dialogs."""

from __future__ import annotations

from shuying_app.features.subtitle_ocr.batch_history_batch_actions import SubtitleBatchActionsMixin
from shuying_app.features.subtitle_ocr.batch_history_batch_dialog import SubtitleBatchDialogMixin
from shuying_app.features.subtitle_ocr.batch_history_history_dialog import SubtitleHistoryDialogMixin
from shuying_app.features.subtitle_ocr.batch_history_task_controls import SubtitleTaskControlsMixin


class SubtitleBatchHistoryMixin(
    SubtitleTaskControlsMixin,
    SubtitleHistoryDialogMixin,
    SubtitleBatchActionsMixin,
    SubtitleBatchDialogMixin,
):
    pass
