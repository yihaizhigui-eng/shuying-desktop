# -*- coding: utf-8 -*-
"""Runtime UI state caches and Tk base class."""

from __future__ import annotations

import tkinter as tk

ICON_CACHE = {}
BRAND_ICON_IMAGE_CACHE = {}
APP_ICON_IMAGE = None
APP_USER_MODEL_ID = "ShuYing.MovieScriptWorkbench"
SOFT_DOT_CACHE = {}
VLC_DLL_DIRECTORIES = {}
VLC_MODULE_CACHE = None
VLC_IMPORT_ERROR = ""
APP_TK_BASE = tk.Tk
