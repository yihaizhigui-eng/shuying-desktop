# -*- coding: utf-8 -*-
"""Subtitle OCR progress mapping and line estimation helpers."""

from __future__ import annotations

import math

from shuying_app.features.subtitle_ocr import page_progress_deps as deps


class SubtitlePageProgressMappingMixin:
    def get_subocr_ready_text(self):
        subocr_dir = deps.get_subocr_dir()
        if subocr_dir:
            return "OCR 已就绪：望言 OCR 本地引擎"
        return "未找到本机 OCR 资源，请确认 extra_resources/subocr 是否存在"

    def map_subocr_stage_progress(self, stage, percent):
        try:
            percent = float(percent)
        except (TypeError, ValueError):
            percent = 0.0
        percent = max(0.0, min(percent, 1.0))
        if stage == "anchors":
            return min(percent * 0.24, 0.24)
        if stage == "pipeline":
            return min(0.05 + percent * 0.75, 0.80)
        return percent

    def reset_subtitle_line_progress(self):
        self.subtitle_line_progress_count = 0
        self.subtitle_line_progress_estimated_total = 0
        self.subtitle_line_progress_video_ratio = 0.0

    def estimate_subtitle_total_lines(self, line_count=0, video_ratio=None):
        line_count = max(int(line_count or 0), 0)
        video_ratio = self.subtitle_line_progress_video_ratio if video_ratio is None else float(video_ratio or 0.0)
        candidates = []
        duration = max(float(getattr(self, "video_duration_seconds", 0.0) or 0.0), 0.0)
        if duration > 0:
            candidates.append(int(math.ceil(duration / 2.0)))
        if video_ratio >= 0.08 and line_count > 0:
            candidates.append(int(math.ceil(line_count / max(min(video_ratio, 0.98), 0.08))))
        previous = int(getattr(self, "subtitle_line_progress_estimated_total", 0) or 0)
        if previous > 0:
            candidates.append(previous)
        candidates.append(max(line_count + 8, 30))
        estimate = max(candidates)
        return max(estimate, line_count + 1)

    def get_subtitle_line_progress_count(self):
        segment_count = int(getattr(self, "subtitle_segment_text_count", 0) or 0)
        if segment_count:
            return segment_count
        if getattr(self, "subtitle_ocr_lines", None):
            return len(self.subtitle_ocr_lines)
        if getattr(self, "subtitle_segments", None):
            count = 0
            for item in self.sorted_subtitle_segments(self.subtitle_segments):
                count += len(self.prune_subtitle_noise_texts(item.get("texts", [])))
            if count:
                return count
        return len(self.clean_subtitle_lines(self.pending_subtitle_text))
