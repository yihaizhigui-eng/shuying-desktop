# -*- coding: utf-8 -*-
"""Application paths and top-level metadata."""

from __future__ import annotations

from pathlib import Path

from shuying_app.app.runtime_state import iter_existing_runtime_dirs
from shuying_app.config import paths as modular_paths

APP_TITLE = "述影AI创作"
EXTENSION_STORE_URL = "https://chromewebstore.google.com/detail/datatool-video-downloader/dcembjiicioienepbaldihjhmkedagee"
WANGYAN_OCR_REPO_URL = "https://github.com/nhjydywd/SubtitleOCR"
WANGYAN_OCR_RELEASES_URL = "https://github.com/nhjydywd/SubtitleOCR/releases"

def get_base_dir():
    return modular_paths.base_dir()


BASE_DIR = get_base_dir()
VIDEO_EXTRACT_DOWNLOAD_DIR = modular_paths.user_desktop_dir()
ASSETS_DIR = modular_paths.first_existing_path(
    modular_paths.bundle_dir() / "assets",
    *iter_existing_runtime_dirs("assets"),
    BASE_DIR / "assets",
    default=modular_paths.bundle_dir() / "assets",
)
ICON_DIR = ASSETS_DIR / "icons"
APP_ICON_PNG = ASSETS_DIR / "app_icon.png"
APP_ICON_ICO = ASSETS_DIR / "app_icon.ico"
SUBOCR_RUNNER_PATH = modular_paths.first_existing_path(
    BASE_DIR / "subocr_runner.py",
    BASE_DIR / "subocr_runner.pyc",
    modular_paths.bundle_dir() / "subocr_runner.py",
    modular_paths.bundle_dir() / "subocr_runner.pyc",
    default=BASE_DIR / "subocr_runner.py",
)
AI_SETTINGS_PATH = modular_paths.runtime_config_file("ai_api_settings.json")
BUCKET_PROXY_SETTINGS_PATH = modular_paths.runtime_config_file("bucket_proxy_settings.json")
INTERNAL_AI_CONFIG_PATH = modular_paths.runtime_config_file("ai_gateway_config.json")
LICENSE_STATUS_PATH = modular_paths.runtime_config_file("license_status.json")
MACHINE_IDENTITY_PATH = modular_paths.runtime_config_file("machine_identity.json")
AUTH_SERVER_CONFIG_PATH = modular_paths.runtime_config_file("auth_server_config.json")
LOGIN_CREDENTIAL_CACHE_PATH = modular_paths.runtime_config_file("login_credentials.json")
STYLE_MEMORY_DIR = modular_paths.first_existing_path(
    modular_paths.runtime_state_dir() / "style_memory",
    BASE_DIR / "style_memory",
    default=modular_paths.runtime_state_dir() / "style_memory",
)
STYLE_MEMORY_INDEX_PATH = STYLE_MEMORY_DIR / "style_memory_index.json"
STYLE_MEMORY_PROFILE_PATH = STYLE_MEMORY_DIR / "style_profile.json"
STYLE_MEMORY_RUNTIME_DIR = None
DATA_FEEDBACK_DIR = modular_paths.first_existing_path(
    modular_paths.runtime_state_dir() / "data_feedback",
    BASE_DIR / "data_feedback",
    default=modular_paths.runtime_state_dir() / "data_feedback",
)
DATA_FEEDBACK_INDEX_PATH = DATA_FEEDBACK_DIR / "data_feedback_index.json"
DATA_FEEDBACK_PROFILE_PATH = DATA_FEEDBACK_DIR / "data_feedback_profile.json"
DATA_FEEDBACK_RUNTIME_DIR = None
DATA_FEEDBACK_ACCOUNTS_PATH = DATA_FEEDBACK_DIR / "accounts.json"
SKILL_MANAGER_BUILTIN_DIR = modular_paths.runtime_resource_dir("extra_resources", "skills")
SKILL_MANAGER_PROTECTED_BUNDLE = modular_paths.runtime_resource_dir("extra_resources", "skills_protected.bin")
SKILL_MANAGER_USER_DIR = modular_paths.first_existing_path(
    modular_paths.runtime_state_dir() / "user_skills",
    BASE_DIR / "user_skills",
    default=modular_paths.runtime_state_dir() / "user_skills",
)
BUILTIN_STYLE_SAMPLE_DIR = next(
    iter_existing_runtime_dirs("extra_resources", "style_samples"),
    modular_paths.runtime_resources_dir() / "extra_resources" / "style_samples",
)
