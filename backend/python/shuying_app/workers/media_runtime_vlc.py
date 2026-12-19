# -*- coding: utf-8 -*-
"""VLC and browser extension runtime lookup."""

from __future__ import annotations

import os
from pathlib import Path

from shuying_app.app.app_config import BASE_DIR
from shuying_app.app.runtime_state import VENDOR_DIRS, iter_existing_runtime_dirs
from shuying_app.config import resource_locator as modular_resource_locator
from shuying_app.services.humanizer_runtime import get_extra_resources_dir

VLC_DLL_DIRECTORIES = {}
VLC_MODULE_CACHE = None
VLC_IMPORT_ERROR = ""

def get_vlc_runtime_dir():
    return modular_resource_locator.get_vlc_runtime_dir(VENDOR_DIRS, BASE_DIR, get_extra_resources_dir(), os.name)


def prepare_vlc_runtime():
    return modular_resource_locator.prepare_vlc_runtime(get_vlc_runtime_dir(), VLC_DLL_DIRECTORIES, os.name)


def load_vlc_module():
    global VLC_MODULE_CACHE, VLC_IMPORT_ERROR
    if VLC_MODULE_CACHE is not None:
        return VLC_MODULE_CACHE
    VLC_MODULE_CACHE, VLC_IMPORT_ERROR = modular_resource_locator.load_vlc_module(get_vlc_runtime_dir(), VLC_DLL_DIRECTORIES, os.name)
    return VLC_MODULE_CACHE


def get_extension_dir():
    return modular_resource_locator.get_extension_dir(iter_existing_runtime_dirs("browser_extension"), BASE_DIR, __file__, Path.cwd())
