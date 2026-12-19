# -*- coding: utf-8 -*-
"""Dependency wiring for full-sensing video recognition."""

from __future__ import annotations

_deps = {}


def configure_video_copywriting_full_recognition_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting full recognition dependency not configured: {name}")
    return value


def get_video_copywriting_acceleration_label(*args, **kwargs):
    return _dep("get_video_copywriting_acceleration_label")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)
