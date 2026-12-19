# -*- coding: utf-8 -*-
"""Scan, validate, and import client-side skills."""

from __future__ import annotations

from .logic_actions import SkillManagerActionsMixin
from .logic_config import (
    BASE_DIR,
    SKILL_MANAGER_BUILTIN_DIR,
    SKILL_MANAGER_PROTECTED_BUNDLE,
    SKILL_MANAGER_USER_DIR,
    configure_skill_manager_logic_dependencies,
)
from .logic_models import ClientSkill
from .logic_prompting import (
    GLOBAL_WRITING_SKILL_EXCLUDED_NAMES,
    GLOBAL_WRITING_SKILL_KEYWORDS,
    GLOBAL_WRITING_SKILL_MAX_CHARS,
    GLOBAL_WRITING_SKILL_PRIORITY,
    SkillManagerPromptingMixin,
)
from .logic_protected_bundle import (
    PROTECTED_SKILL_BUNDLE_MAC_BYTES,
    PROTECTED_SKILL_BUNDLE_MAGIC,
    PROTECTED_SKILL_BUNDLE_NONCE_BYTES,
    PROTECTED_SKILL_KEY_PARTS,
    _protected_skill_bundle_cache,
    _protected_skill_key,
    _protected_skill_stream,
    _protected_skill_xor,
    decrypt_protected_skill_bundle,
    encrypt_protected_skill_payload,
)
from .logic_scan import SkillManagerScanMixin


class SkillManagerLogicMixin(
    SkillManagerActionsMixin,
    SkillManagerPromptingMixin,
    SkillManagerScanMixin,
):
    pass


__all__ = [
    "ClientSkill",
    "GLOBAL_WRITING_SKILL_EXCLUDED_NAMES",
    "GLOBAL_WRITING_SKILL_KEYWORDS",
    "GLOBAL_WRITING_SKILL_MAX_CHARS",
    "GLOBAL_WRITING_SKILL_PRIORITY",
    "PROTECTED_SKILL_BUNDLE_MAC_BYTES",
    "PROTECTED_SKILL_BUNDLE_MAGIC",
    "PROTECTED_SKILL_BUNDLE_NONCE_BYTES",
    "PROTECTED_SKILL_KEY_PARTS",
    "SKILL_MANAGER_BUILTIN_DIR",
    "SKILL_MANAGER_PROTECTED_BUNDLE",
    "SKILL_MANAGER_USER_DIR",
    "SkillManagerLogicMixin",
    "configure_skill_manager_logic_dependencies",
    "decrypt_protected_skill_bundle",
    "encrypt_protected_skill_payload",
]
