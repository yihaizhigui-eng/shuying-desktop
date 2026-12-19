# -*- coding: utf-8 -*-
"""Style-memory and data-feedback store adapters."""

from __future__ import annotations

from shuying_app.app.app_config import DATA_FEEDBACK_STORE, STYLE_MEMORY_STORE
from shuying_app.storage import data_feedback_store as modular_data_feedback_store
from shuying_app.storage import style_memory_store as modular_style_memory_store

STYLE_MEMORY_RUNTIME_DIR = None
DATA_FEEDBACK_RUNTIME_DIR = None


def ensure_style_memory_dir():
    global STYLE_MEMORY_RUNTIME_DIR
    STYLE_MEMORY_STORE.runtime_dir = STYLE_MEMORY_RUNTIME_DIR
    STYLE_MEMORY_RUNTIME_DIR = STYLE_MEMORY_STORE.ensure_dir()
    return STYLE_MEMORY_RUNTIME_DIR


def ensure_data_feedback_dir():
    global DATA_FEEDBACK_RUNTIME_DIR
    DATA_FEEDBACK_STORE.runtime_dir = DATA_FEEDBACK_RUNTIME_DIR
    DATA_FEEDBACK_RUNTIME_DIR = DATA_FEEDBACK_STORE.ensure_dir()
    return DATA_FEEDBACK_RUNTIME_DIR


def get_data_feedback_accounts_path():
    return DATA_FEEDBACK_STORE.accounts_path()


def normalize_data_feedback_account_name(name):
    return DATA_FEEDBACK_STORE.normalize_account_name(name)


def get_data_feedback_account_slug(name):
    return DATA_FEEDBACK_STORE.account_slug(name)


def normalize_data_feedback_accounts(data):
    return DATA_FEEDBACK_STORE.normalize_accounts(data)


def get_data_feedback_account_dir(account_name=None):
    return DATA_FEEDBACK_STORE.account_dir(account_name)


def get_style_memory_index_path():
    return STYLE_MEMORY_STORE.index_path()


def get_style_memory_profile_path():
    return STYLE_MEMORY_STORE.profile_path()


def get_data_feedback_index_path(account_name=None):
    return DATA_FEEDBACK_STORE.index_path(account_name)


def get_data_feedback_profile_path(account_name=None):
    return DATA_FEEDBACK_STORE.profile_path(account_name)


def get_data_feedback_legacy_index_path():
    return DATA_FEEDBACK_STORE.legacy_index_path()


def get_data_feedback_legacy_profile_path():
    return DATA_FEEDBACK_STORE.legacy_profile_path()


def get_data_feedback_legacy_samples_dir():
    return DATA_FEEDBACK_STORE.legacy_samples_dir()


def migrate_legacy_data_feedback_store(accounts=None):
    return DATA_FEEDBACK_STORE.migrate_legacy_store(accounts or load_data_feedback_accounts())


def load_data_feedback_accounts():
    return DATA_FEEDBACK_STORE.load_accounts()


def save_data_feedback_accounts(data):
    return DATA_FEEDBACK_STORE.save_accounts(data)


def safe_load_json_file(path, fallback):
    return modular_data_feedback_store.safe_load_json_file(path, fallback)


def safe_save_json_file(path, payload):
    return modular_data_feedback_store.safe_save_json_file(path, payload)


def normalize_style_memory_text(text):
    return modular_style_memory_store.normalize_style_memory_text(text)


def get_style_memory_digest(text):
    return modular_style_memory_store.get_style_memory_digest(text)
