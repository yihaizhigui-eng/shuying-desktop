# -*- coding: utf-8 -*-
"""Store singletons backed by app configuration paths."""

from __future__ import annotations

from shuying_app.storage import data_feedback_store as modular_data_feedback_store
from shuying_app.storage import style_memory_store as modular_style_memory_store

from .app_config_feedback import DATA_FEEDBACK_DEFAULT_ACCOUNT
from .app_config_paths import DATA_FEEDBACK_DIR, STYLE_MEMORY_DIR

STYLE_MEMORY_STORE = modular_style_memory_store.StyleMemoryStore(STYLE_MEMORY_DIR)
DATA_FEEDBACK_STORE = modular_data_feedback_store.DataFeedbackStore(DATA_FEEDBACK_DIR, DATA_FEEDBACK_DEFAULT_ACCOUNT)
