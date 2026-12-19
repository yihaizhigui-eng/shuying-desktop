# -*- coding: utf-8 -*-
"""Video-copywriting dependency wiring for the workbench."""

from __future__ import annotations

from .workbench_config_video_ai import configure_video_workbench_ai_dependencies
from .workbench_config_video_evidence import configure_video_workbench_evidence_dependencies
from .workbench_config_video_foundation import configure_video_workbench_foundation_dependencies


def configure_video_workbench_dependencies():
    configure_video_workbench_foundation_dependencies()
    configure_video_workbench_evidence_dependencies()
    configure_video_workbench_ai_dependencies()
