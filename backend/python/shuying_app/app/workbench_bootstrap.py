# -*- coding: utf-8 -*-
"""Workbench dependency bootstrap."""

from __future__ import annotations

from .workbench_config_core import configure_core_workbench_dependencies
from .workbench_config_features import configure_feature_workbench_dependencies
from .workbench_config_video import configure_video_workbench_dependencies

_CONFIGURED = False


def configure_workbench_dependencies():
    global _CONFIGURED
    if _CONFIGURED:
        return
    configure_core_workbench_dependencies()
    configure_video_workbench_dependencies()
    configure_feature_workbench_dependencies()
    _CONFIGURED = True


configure_workbench_dependencies()
