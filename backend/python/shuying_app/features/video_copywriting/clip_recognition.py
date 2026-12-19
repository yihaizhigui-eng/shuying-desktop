# -*- coding: utf-8 -*-
"""Video copywriting single-clip recognition and result-file helpers."""

from __future__ import annotations

from shuying_app.features.video_copywriting.clip_recognition_fallback import (
    VideoCopywritingClipRecognitionFallbackMixin,
)
from shuying_app.features.video_copywriting.clip_recognition_files import (
    VideoCopywritingClipRecognitionFilesMixin,
    configure_video_copywriting_clip_recognition_files_dependencies,
)

def configure_video_copywriting_clip_recognition_dependencies(**deps):
    configure_video_copywriting_clip_recognition_files_dependencies(**deps)

class VideoCopywritingClipRecognitionMixin(
    VideoCopywritingClipRecognitionFallbackMixin,
    VideoCopywritingClipRecognitionFilesMixin,
):
    pass
