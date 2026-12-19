# -*- coding: utf-8 -*-
"""Thin adapter between the Tk workbench and the central supervisor."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any, Callable

from .contracts import AgentComponent, AgentEvent, AgentTaskRequest
from .creative_contract_registry import get_component_creative_contract_registration
from .requirements import build_agent_requirements
from .skill_dispatch_budget import plan_skill_dispatch_output_budget
from .skill_router import AgentSkillRouter
from .storage import AgentTaskStore
from .supervisor import AgentSupervisor
from shuying_app.services.ai_runtime import AIManager


_COMPONENT_MODE = {
    AgentComponent.VIDEO_COPYWRITING: "video_copywriting",
    AgentComponent.SELECTED: "selected",
    AgentComponent.MERGE: "merge",
    AgentComponent.WASH: "wash",
    AgentComponent.DATA_FEEDBACK: "data_feedback",
    AgentComponent.DIALOGUE_REVIEW: "dialogue_review",
    AgentComponent.VIDEO_RECOGNITION: "video_recognition",
}


def _text_fingerprint(value: str) -> dict[str, Any]:
    text = str(value or "")
    if not text:
        return {"chars": 0, "sha256": ""}
    return {
        "chars": len(text),
        "sha256": hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest(),
    }


class WorkbenchAgentRuntime:
    def __init__(self, owner: Any, store: AgentTaskStore | None = None):
        self.owner = owner
        self.skill_router = AgentSkillRouter(max_skills=6)
        self.supervisor = AgentSupervisor(store=store, event_sink=self._handle_event)
        self.last_skill_dispatch_report: dict[str, Any] = {"source": "none", "selected": [], "error": ""}

    def _handle_event(self, event: AgentEvent) -> None:
        if not hasattr(self.owner, "append_backend_log"):
            return
        labels = {
            AgentComponent.VIDEO_RECOGNITION: "视频识别",
            AgentComponent.VIDEO_COPYWRITING: "视频文案",
            AgentComponent.SELECTED: "精选",
            AgentComponent.MERGE: "二合一",
            AgentComponent.WASH: "爆款洗稿",
            AgentComponent.DATA_FEEDBACK: "数据反馈",
            AgentComponent.DIALOGUE_REVIEW: "角色对白",
        }
        label = labels.get(event.component, event.component.value)
        self.owner.append_backend_log(f"总Agent · {label}：{event.message}", level=event.level)

    def _active_account_name(self) -> str:
        getter = getattr(self.owner, "get_active_data_feedback_account_name", None)
        if not callable(getter):
            return ""
        try:
            return str(getter() or "").strip()
        except Exception:
            return ""

    def _skill_dispatch_agent_enabled(self) -> bool:
        value = str(os.environ.get("SHUYING_SKILL_DISPATCH_AGENT", "") or "").strip().lower()
        return value not in {"0", "false", "off", "no", "disabled"}

    def _complete_skill_dispatch(self, messages):
        if not self._skill_dispatch_agent_enabled():
            raise RuntimeError("Skill 调度 Agent 已通过环境变量关闭")
        api = getattr(self.owner, "ai_api", None)
        if api is None:
            raise RuntimeError("当前没有可用 AI API，使用规则调度")
        kwargs: dict[str, Any] = {
            "temperature": 0,
            "retries": 0,
            "task_kind": "skill_dispatch",
        }
        try:
            provider = self.owner.get_active_ai_provider_settings()
        except Exception:
            provider = {}
        selected_model = ""
        for attr in ("video_copywriting_chat_model_var", "dialogue_model_var"):
            var = getattr(self.owner, attr, None)
            if hasattr(var, "get"):
                selected_model = str(var.get() or "").strip()
                if selected_model:
                    break
        resolver = getattr(self.owner, "resolve_ai_runtime_model", None)
        if callable(resolver):
            try:
                model = resolver(selected_model, provider)
                if model:
                    kwargs["model"] = model
            except Exception:
                pass
        budget = plan_skill_dispatch_output_budget(
            messages,
            model=str(kwargs.get("model") or ""),
            provider=provider if isinstance(provider, dict) else None,
        )
        kwargs["max_tokens"] = budget.max_tokens
        kwargs["output_length_contract"] = budget.output_length_contract
        response = AIManager(api).chat(messages, **kwargs)
        extractor = getattr(api, "extract_text", None)
        if callable(extractor):
            return extractor(response)
        return str(response or "")

    def select_skill_items_with_report(self, items, *, mode="video_copywriting", user_text=""):
        selected, report = self.skill_router.select_with_report(
            list(items or []),
            mode=mode,
            user_text=user_text,
            ai_complete=self._complete_skill_dispatch,
        )
        self.last_skill_dispatch_report = report
        return selected, report

    def select_skill_items(self, items, *, mode="video_copywriting", user_text=""):
        selected, _report = self.select_skill_items_with_report(items, mode=mode, user_text=user_text)
        return selected

    def get_last_skill_dispatch_report(self):
        return dict(self.last_skill_dispatch_report or {})

    def _shared_context(self, component: AgentComponent, instruction: str = "", context: dict[str, Any] | None = None) -> dict[str, Any]:
        mode = _COMPONENT_MODE.get(component, component.value)
        shared: dict[str, Any] = {}
        account_name = self._active_account_name()
        if account_name:
            shared["account_name"] = account_name
        feedback_builder = getattr(self.owner, "build_data_feedback_context", None)
        if callable(feedback_builder) and mode in {"video_copywriting", "selected", "merge", "wash"}:
            try:
                feedback = feedback_builder(mode=mode)
                if feedback:
                    shared["data_feedback"] = feedback
            except Exception as error:
                shared["data_feedback_error"] = str(error)[:300]
        public_learning_builder = getattr(self.owner, "build_public_learning_generation_guidance", None)
        if callable(public_learning_builder) and mode in {"video_copywriting", "selected", "merge", "wash"}:
            try:
                context_source = context if isinstance(context, dict) else {}
                source_text = "\n\n".join(
                    str(context_source.get(key) or "").strip()
                    for key in (
                        "writing_evidence_reference",
                        "video_content_reference",
                        "recognized_text",
                        "source_text",
                        "main_text",
                        "secondary_text",
                        "script",
                    )
                    if str(context_source.get(key) or "").strip()
                )
                if not source_text:
                    source_text = str(instruction or "")
                instruction_text = public_learning_builder(
                    mode,
                    source_text=source_text,
                    payload=context_source,
                    max_chars=1000,
                )
                if instruction_text:
                    shared["public_learning"] = {
                        "instruction": instruction_text,
                        "source": "public_learning_pack_cache",
                    }
            except Exception as error:
                shared["public_learning_error"] = str(error)[:300]
        skill_getter = getattr(self.owner, "get_global_writing_skill_items", None)
        if callable(skill_getter) and mode in {"video_copywriting", "selected", "merge", "wash"}:
            try:
                safe_skill_getter = getattr(self.owner, "safe_get_global_writing_skill_items", None)
                skill_items = (
                    safe_skill_getter(mode=mode)
                    if callable(safe_skill_getter)
                    else skill_getter(mode=mode)
                )
                items, report = self.select_skill_items_with_report(
                    skill_items,
                    mode=mode,
                    user_text=instruction,
                )
                shared["skill_names"] = [
                    str(getattr(item, "display_name", "") or getattr(item, "name", "")).strip()
                    for item, _raw in items
                    if str(getattr(item, "display_name", "") or getattr(item, "name", "")).strip()
                ]
                shared["skill_dispatch"] = report
            except Exception as error:
                shared["skill_error"] = str(error)[:300]
        return shared

    @staticmethod
    def _summarize_context(context: dict[str, Any] | None) -> dict[str, Any]:
        source = dict(context or {})
        summary: dict[str, Any] = {}
        direct_keys = (
            "movie_name",
            "presenter_name",
            "signature",
            "video_path",
            "project_evidence_path",
            "reference_link",
            "supplement_opening",
            "supplement_ending",
            "tv_ending",
            "ending_type",
            "ending_word_target",
            "ending_word_min",
            "ending_word_max",
            "opening_style",
            "original_ratio",
            "original_ratio_target",
            "increment_ratio",
            "increment_ratio_target",
            "main_control_ratio",
            "main_control_ratio_target",
            "secondary_material_ratio",
            "secondary_material_ratio_target",
            "front_structure_preserve_ratio",
            "front_structure_preserve_ratio_target",
            "tail_rewrite_ratio",
            "tail_rewrite_ratio_target",
            "similarity_limit",
            "current_script_chars",
        )
        for key in direct_keys:
            value = source.get(key)
            if value not in (None, "", [], {}):
                summary[key] = str(value) if isinstance(value, Path) else value
        for key in (
            "recognized_text",
            "source_text",
            "main_text",
            "secondary_text",
            "script",
            "video_content_reference",
            "writing_evidence_reference",
        ):
            if key in source:
                summary[f"{key}_fingerprint"] = _text_fingerprint(str(source.get(key) or ""))
        return summary

    def run_component_task(
        self,
        component: AgentComponent | str,
        local_task_id: str | int,
        *,
        instruction: str = "",
        model: str = "",
        context: dict[str, Any] | None = None,
        executor: Callable[[], Any],
    ) -> str:
        component_enum = component if isinstance(component, AgentComponent) else AgentComponent(str(component))
        # Every current and future component must explicitly own an independent
        # creative contract or deliberately opt out as neutral infrastructure.
        get_component_creative_contract_registration(component_enum)
        shared_context = self._shared_context(component_enum, instruction=instruction, context=context)
        account_name = str(shared_context.get("account_name") or "")
        requirements = build_agent_requirements(
            component_enum,
            instruction=instruction,
            context=context,
            account_name=account_name,
        )
        if isinstance(context, dict):
            context.setdefault("agent_shared_context", shared_context)
            context.setdefault("agent_requirements", requirements.model_dump(mode="json"))
        request = AgentTaskRequest(
            component=component_enum,
            local_task_id=str(local_task_id),
            instruction=str(instruction or ""),
            model=str(model or ""),
            requirements=requirements,
            context_summary=self._summarize_context(context),
            shared_context=shared_context,
        )
        return self.supervisor.run_task(request, executor)

    def finish_component_task(self, component: AgentComponent | str, local_task_id: str | int, success: bool, payload: Any = None) -> None:
        self.supervisor.finish_by_local_task(component, local_task_id, success, payload)

    def review_component_result(
        self,
        component: AgentComponent | str,
        local_task_id: str | int,
        payload: Any,
        *,
        success: bool = True,
    ):
        return self.supervisor.review_by_local_task(
            component,
            local_task_id,
            payload,
            success=success,
        )

    def get_repairable_quality_issues(self, report):
        return self.supervisor.quality_agent.repairable_issues(report)

    def cancel_component_task(self, component: AgentComponent | str, local_task_id: str | int) -> None:
        self.supervisor.cancel_by_local_task(component, local_task_id)

    def cancel_all_tasks(self) -> None:
        self.supervisor.cancel_all()

    def is_component_task_cancelled(self, component: AgentComponent | str, local_task_id: str | int) -> bool:
        return self.supervisor.is_local_task_cancelled(component, local_task_id)

    def progress_component_task(
        self,
        component: AgentComponent | str,
        local_task_id: str | int,
        stage: str,
        message: str,
        *,
        level: str = "INFO",
        details: dict[str, Any] | None = None,
    ) -> None:
        self.supervisor.progress_by_local_task(component, local_task_id, stage, message, level=level, details=details)


def create_workbench_agent_runtime(owner: Any, store: AgentTaskStore | None = None) -> WorkbenchAgentRuntime:
    return WorkbenchAgentRuntime(owner, store=store)
