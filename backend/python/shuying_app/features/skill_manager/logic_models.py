# -*- coding: utf-8 -*-
"""Skill manager data models."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

@dataclass(frozen=True)
class ClientSkill:
    name: str
    display_name: str
    description: str
    source: str
    status: str
    path: Path
    skill_file: Path
    skill_text: str = ""
    skill_files: dict[str, str] = field(default_factory=dict)
    protected: bool = False
    auto_apply: bool = False
    invocation_policy: str = "semantic"
    triggers: tuple[str, ...] = ()
    modes: tuple[str, ...] = ()
    skill_type: str = ""
    read_only: bool = False
    backend_hidden: bool = False
    model_invocation_enabled: bool = True
    user_invocable: bool = True
    enabled: bool = True
    review_status: str = "passed"
    review_score: int = 100
    review_summary: str = ""
    review_warnings: tuple[str, ...] = ()
    version: str = ""
    installed_at: str = ""
    updated_at: str = ""
    checksum: str = ""
    domains: tuple[str, ...] = ()
    safe_mode: bool = False
    requires_manual_review: bool = False
    last_dispatch_status: str = ""
    last_dispatch_at: str = ""
    last_invoked_at: str = ""
    last_dispatch_reason: str = ""
    last_matched_triggers: tuple[str, ...] = ()
