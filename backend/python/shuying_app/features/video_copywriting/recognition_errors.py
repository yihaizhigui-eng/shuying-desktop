# -*- coding: utf-8 -*-
"""Shared errors for video copywriting recognition."""

from __future__ import annotations


class VideoCopywritingRecognitionFatalError(RuntimeError):
    """A recognition failure that should stop the whole task immediately."""


class VideoCopywritingRecognitionCapacityError(RuntimeError):
    """A paid response violated the request's precomputed batch capacity contract."""

    def __init__(
        self,
        message="批次容量合同不成立",
        *,
        finish_reason="",
        finish_details="",
        usage=None,
        request_max_tokens=0,
        response_chars=0,
        expected_indexes=None,
        parsed_indexes=None,
    ):
        self.finish_reason = str(finish_reason or "")
        self.finish_details = str(finish_details or "")
        self.usage = dict(usage or {}) if isinstance(usage, dict) else None
        self.request_max_tokens = max(int(request_max_tokens or 0), 0)
        self.response_chars = max(int(response_chars or 0), 0)
        self.expected_indexes = tuple(int(value) for value in (expected_indexes or []))
        self.parsed_indexes = tuple(int(value) for value in (parsed_indexes or []))
        detail = str(message or "批次容量合同不成立")
        diagnostics = [
            f"finish_reason={self.finish_reason or 'unknown'}",
            f"request_max_tokens={self.request_max_tokens}",
            f"response_chars={self.response_chars}",
            f"complete={len(self.parsed_indexes)}/{len(self.expected_indexes)}",
        ]
        if self.finish_details:
            diagnostics.append(f"native_finish_reason={self.finish_details}")
        super().__init__(f"批次容量合同不成立：{detail}（{', '.join(diagnostics)}）")
