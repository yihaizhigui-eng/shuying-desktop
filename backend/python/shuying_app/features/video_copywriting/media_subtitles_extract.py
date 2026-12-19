# -*- coding: utf-8 -*-
"""Subtitle extraction process helpers."""

from __future__ import annotations


class VideoCopywritingMediaSubtitlesExtractMixin:
    def terminate_process_quietly(self, process):
        try:
            self.terminate_process_tree(process, timeout=1.0)
        except Exception:
            pass
