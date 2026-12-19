# -*- coding: utf-8 -*-
"""Shared extra-resource directory resolution."""

from __future__ import annotations

from shuying_app.app.app_config import BASE_DIR
from shuying_app.app.runtime_state import iter_existing_runtime_dirs
from shuying_app.config import resource_locator as modular_resource_locator


def get_extra_resources_dir():
    return modular_resource_locator.get_extra_resources_dir(iter_existing_runtime_dirs("extra_resources"), BASE_DIR)
