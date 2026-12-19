# -*- coding: utf-8 -*-
"""TransNetV2 model path lookup."""

from __future__ import annotations

import os
from pathlib import Path

from . import scene_hwaccel_transnet_config as transnet_config


class VideoCopywritingSceneHwaccelTransnetModelMixin:
    def get_video_copywriting_transnetv2_model_path(self):
        override = os.environ.get("SHUYING_TRANSNETV2_ONNX", "").strip()
        candidates = [Path(override)] if override else []
        candidates.extend(transnet_config.VIDEO_COPYWRITING_TRANSNETV2_MODEL_CANDIDATES)
        for path in candidates:
            try:
                if path and Path(path).exists() and Path(path).stat().st_size > 1024 * 1024:
                    return Path(path)
            except OSError:
                continue
        return None
