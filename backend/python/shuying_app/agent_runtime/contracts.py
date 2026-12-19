# -*- coding: utf-8 -*-
"""Typed contracts shared by the supervisor and all component agents."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


def utc_now_text() -> str:
    return datetime.now(timezone.utc).isoformat()


class AgentComponent(str, Enum):
    VIDEO_RECOGNITION = "video_recognition"
    VIDEO_COPYWRITING = "video_copywriting"
    SELECTED = "selected"
    MERGE = "merge"
    WASH = "wash"
    DATA_FEEDBACK = "data_feedback"
    DIALOGUE_REVIEW = "dialogue_review"


class AgentTaskStatus(str, Enum):
    QUEUED = "queued"
    PREPARING = "preparing"
    RUNNING = "running"
    AWAITING_RESULT = "awaiting_result"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AgentRequirements(BaseModel):
    model_config = ConfigDict(extra="allow")

    movie_name: str = ""
    presenter_name: str = ""
    account_name: str = ""
    word_exact: int | None = None
    word_min: int | None = None
    word_max: int | None = None
    original_ratio_min: float | None = None
    original_ratio_max: float | None = None
    increment_ratio_min: float | None = None
    increment_ratio_max: float | None = None
    main_control_ratio_min: float | None = None
    main_control_ratio_max: float | None = None
    secondary_material_ratio_min: float | None = None
    secondary_material_ratio_max: float | None = None
    front_structure_preserve_ratio_min: float | None = None
    front_structure_preserve_ratio_max: float | None = None
    tail_rewrite_ratio_min: float | None = None
    tail_rewrite_ratio_max: float | None = None
    similarity_limit: float | None = None
    supplement_opening: bool | None = None
    movie_opening: bool | None = None
    tv_opening: bool | None = None
    opening_type: str = ""
    opening_style: str = ""
    supplement_ending: bool | None = None
    tv_ending: bool | None = None
    ending_type: str = ""
    ending_word_target: int | None = None
    ending_word_min: int | None = None
    ending_word_max: int | None = None
    output_format: str = ""


class AgentTaskRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    task_id: str = Field(default_factory=lambda: uuid4().hex)
    component: AgentComponent
    local_task_id: str
    instruction: str = ""
    model: str = ""
    requirements: AgentRequirements = Field(default_factory=AgentRequirements)
    context_summary: dict[str, Any] = Field(default_factory=dict)
    shared_context: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=utc_now_text)


class AgentEvent(BaseModel):
    task_id: str
    component: AgentComponent
    stage: str
    message: str
    level: str = "INFO"
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: str = Field(default_factory=utc_now_text)


class QualityIssue(BaseModel):
    code: str
    message: str
    severity: str = "warning"
    location: str = ""
    expected: str = ""
    actual: str = ""
    repair_action: str = ""


class RepairOperation(BaseModel):
    operation: str
    anchor: str
    content: str = ""
    issue_code: str = ""
    reason: str = ""


class RepairPlan(BaseModel):
    operations: list[RepairOperation] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    summary: str = ""


class QualityReport(BaseModel):
    passed: bool = True
    issues: list[QualityIssue] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    repair_rounds: int = 0


class AgentTaskSnapshot(BaseModel):
    task_id: str
    component: AgentComponent
    local_task_id: str
    status: AgentTaskStatus
    stage: str = ""
    error: str = ""
    result: Any = None
    quality_report: QualityReport | None = None
    updated_at: str = Field(default_factory=utc_now_text)
