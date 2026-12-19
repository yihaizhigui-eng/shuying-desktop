# -*- coding: utf-8 -*-
"""Development entry point routed through the same guarded desktop startup."""

from __future__ import annotations

import runpy
from pathlib import Path


if __name__ == "__main__":
    runpy.run_path(
        str(Path(__file__).resolve().with_name("movie_script_workbench.py")),
        run_name="__main__",
    )

