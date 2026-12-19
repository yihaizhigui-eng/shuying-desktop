# -*- coding: utf-8 -*-
"""Skill manager dependency wiring."""

from __future__ import annotations

from pathlib import Path

from shuying_app.config import paths as modular_paths

_deps = {}
BASE_DIR = modular_paths.base_dir()
SKILL_MANAGER_BUILTIN_DIR = modular_paths.runtime_resources_dir() / "extra_resources" / "skills"
SKILL_MANAGER_PROTECTED_BUNDLE = modular_paths.runtime_resources_dir() / "extra_resources" / "skills_protected.bin"
SKILL_MANAGER_USER_DIR = modular_paths.runtime_state_dir() / "user_skills"

def configure_skill_manager_logic_dependencies(**deps):
    global BASE_DIR, SKILL_MANAGER_BUILTIN_DIR, SKILL_MANAGER_PROTECTED_BUNDLE, SKILL_MANAGER_USER_DIR
    _deps.update(deps)
    BASE_DIR = Path(deps.get("BASE_DIR", BASE_DIR))
    SKILL_MANAGER_BUILTIN_DIR = Path(deps.get("SKILL_MANAGER_BUILTIN_DIR", SKILL_MANAGER_BUILTIN_DIR))
    SKILL_MANAGER_PROTECTED_BUNDLE = Path(deps.get("SKILL_MANAGER_PROTECTED_BUNDLE", SKILL_MANAGER_PROTECTED_BUNDLE))
    SKILL_MANAGER_USER_DIR = Path(deps.get("SKILL_MANAGER_USER_DIR", SKILL_MANAGER_USER_DIR))
