# -*- coding: utf-8 -*-
"""Workbench compatibility facade."""

from __future__ import annotations

from .workbench_imports import *
from .workbench_bootstrap import configure_workbench_dependencies
from .workbench_widget_exports import *
from .workbench_class import MovieScriptWorkbench
from .workbench_entry import main

configure_workbench_dependencies()

__all__ = [name for name in globals() if not name.startswith("_")]
