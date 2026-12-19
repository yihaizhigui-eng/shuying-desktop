# -*- coding: utf-8 -*-
"""LangGraph-backed supervisor for all ShuYing component agents."""

from __future__ import annotations

import os
import json
import threading
import warnings
from collections.abc import Callable
from typing import Any, TypedDict

os.environ.setdefault("LANGCHAIN_TRACING_V2", "false")
os.environ.setdefault("LANGSMITH_TRACING", "false")
warnings.filterwarnings(
    "ignore",
    message="Core Pydantic V1 functionality isn't compatible with Python 3.14 or greater.*",
)

from langgraph.graph import END, START, StateGraph

from .agents import (
    DataFeedbackAgent,
    DialogueReviewAgent,
    HumanizationReviewAgent,
    MergeAgent,
    QualityReviewAgent,
    SelectedAgent,
    VideoCopywritingAgent,
    VideoRecognitionAgent,
    WashAgent,
)
from .contracts import AgentComponent, AgentEvent, AgentRequirements, AgentTaskRequest, AgentTaskStatus, QualityReport
from .requirements import format_agent_requirements
from .storage import AgentTaskStore, sanitize_for_storage


class SupervisorState(TypedDict, total=False):
    task_id: str
    component: str
    local_task_id: str
    status: str
    stage: str
    request: dict[str, Any]
    executor_result: Any
    error: str


class AgentSupervisor:
    def __init__(
        self,
        store: AgentTaskStore | None = None,
        event_sink: Callable[[AgentEvent], None] | None = None,
    ):
        self.store = store or AgentTaskStore()
        self.event_sink = event_sink
        self._lock = threading.RLock()
        self._executors: dict[str, Callable[[], Any]] = {}
        self._cancel_events: dict[str, threading.Event] = {}
        self._local_task_index: dict[tuple[str, str], str] = {}
        self.quality_agent = QualityReviewAgent()
        self.humanization_agent = HumanizationReviewAgent()
        self.agents = {
            agent.component.value: agent
            for agent in (
                VideoRecognitionAgent(),
                VideoCopywritingAgent(),
                SelectedAgent(),
                MergeAgent(),
                WashAgent(),
                DataFeedbackAgent(),
                DialogueReviewAgent(),
            )
        }
        self.graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(SupervisorState)
        graph.add_node("prepare", self._prepare_node)
        for component, agent in self.agents.items():
            graph.add_node(component, lambda state, selected=agent: selected.execute(state, self))
            graph.add_edge(component, END)
        graph.add_edge(START, "prepare")
        graph.add_conditional_edges(
            "prepare",
            self._route_component,
            {component: component for component in self.agents},
        )
        return graph.compile()

    def _prepare_node(self, state: SupervisorState) -> SupervisorState:
        task_id = str(state.get("task_id") or "")
        component = AgentComponent(str(state.get("component") or ""))
        request_data = state.get("request") if isinstance(state.get("request"), dict) else {}
        request = AgentTaskRequest.model_validate(request_data)
        self.store.update_task(
            task_id,
            status=AgentTaskStatus.PREPARING,
            stage="prepare",
        )
        contract_text = format_agent_requirements(request.requirements)
        skill_names = request.shared_context.get("skill_names") if isinstance(request.shared_context, dict) else []
        skill_text = "、".join(str(item) for item in (skill_names or []) if str(item).strip())
        message = f"总 Agent 已整理任务单：{contract_text}。"
        if skill_text:
            message += f" 本次可调用 Skill：{skill_text}。"
        self.emit(task_id, component, "prepare", message)
        return {"status": AgentTaskStatus.PREPARING.value, "stage": "prepare"}

    @staticmethod
    def _route_component(state: SupervisorState) -> str:
        return str(state.get("component") or "")

    def run_task(self, request: AgentTaskRequest, executor: Callable[[], Any]) -> str:
        key = (request.component.value, request.local_task_id)
        with self._lock:
            self._executors[request.task_id] = executor
            self._cancel_events[request.task_id] = threading.Event()
            self._local_task_index[key] = request.task_id
        self.store.create_task(request)
        self.emit(request.task_id, request.component, "queued", "任务已进入总 Agent 队列。")
        state: SupervisorState = {
            "task_id": request.task_id,
            "component": request.component.value,
            "local_task_id": request.local_task_id,
            "status": AgentTaskStatus.QUEUED.value,
            "stage": "queued",
            "request": request.model_dump(mode="json"),
        }
        try:
            result = self.graph.invoke(state)
            status = AgentTaskStatus(str(result.get("status") or AgentTaskStatus.AWAITING_RESULT.value))
            current = self.store.load_task(request.task_id)
            current_status = str(current.get("status") or "")
            terminal_statuses = {
                AgentTaskStatus.COMPLETED.value,
                AgentTaskStatus.FAILED.value,
                AgentTaskStatus.CANCELLED.value,
            }
            if current_status in terminal_statuses:
                status = AgentTaskStatus(current_status)
            else:
                self.store.update_task(
                    request.task_id,
                    status=status,
                    stage=str(result.get("stage") or "awaiting_result"),
                )
                if status == AgentTaskStatus.AWAITING_RESULT:
                    self.emit(
                        request.task_id,
                        request.component,
                        "awaiting_result",
                        "组件 Agent 已执行主流程，正在等待最终结果。",
                    )
        except Exception as error:
            self.store.update_task(
                request.task_id,
                status=AgentTaskStatus.FAILED,
                stage="failed",
                error=str(error),
            )
            self.emit(request.task_id, request.component, "failed", f"组件 Agent 执行失败：{str(error)[:300]}", level="ERROR")
            with self._lock:
                if self._local_task_index.get(key) == request.task_id:
                    self._local_task_index.pop(key, None)
            raise
        finally:
            with self._lock:
                self._executors.pop(request.task_id, None)
        return request.task_id

    def execute_registered_callback(self, task_id: str) -> Any:
        with self._lock:
            executor = self._executors.get(task_id)
        if executor is None:
            raise RuntimeError("总 Agent 没有找到当前组件的执行工具。")
        if self.is_cancelled(task_id):
            return None
        return executor()

    def emit(
        self,
        task_id: str,
        component: AgentComponent,
        stage: str,
        message: str,
        *,
        level: str = "INFO",
        details: dict[str, Any] | None = None,
    ) -> None:
        event = AgentEvent(
            task_id=task_id,
            component=component,
            stage=str(stage),
            message=str(message),
            level=str(level or "INFO").upper(),
            details=sanitize_for_storage(details or {}),
        )
        self.store.add_event(event)
        if self.event_sink is not None:
            try:
                self.event_sink(event)
            except Exception:
                pass

    def _resolve_task_id(self, component: AgentComponent | str, local_task_id: str | int) -> str:
        component_value = component.value if isinstance(component, AgentComponent) else str(component)
        key = (component_value, str(local_task_id))
        with self._lock:
            task_id = self._local_task_index.get(key, "")
        return task_id or self.store.find_latest_task_id(component_value, str(local_task_id))

    def finish_by_local_task(
        self,
        component: AgentComponent | str,
        local_task_id: str | int,
        success: bool,
        payload: Any = None,
    ) -> None:
        component_enum = component if isinstance(component, AgentComponent) else AgentComponent(str(component))
        task_id = self._resolve_task_id(component_enum, local_task_id)
        if not task_id:
            return
        if self.is_cancelled(task_id):
            self.store.update_task(task_id, status=AgentTaskStatus.CANCELLED, stage="cancelled")
            return
        report = self.review_by_task_id(task_id, component_enum, bool(success), payload)
        report_passed = bool(report.passed)
        soft_accept_quality_miss = bool(success and component_enum == AgentComponent.VIDEO_COPYWRITING)
        accepted = bool(success and (report_passed or soft_accept_quality_miss))
        status = AgentTaskStatus.COMPLETED if accepted else AgentTaskStatus.FAILED
        if success and not report_passed and not soft_accept_quality_miss:
            hard_messages = [issue.message for issue in report.issues if issue.severity == "error"]
            error_text = "；".join(hard_messages[:8]) or "统一质检未通过"
        else:
            error_text = "" if success else str(payload or "组件任务失败")[:4000]
        self.store.update_task(
            task_id,
            status=status,
            stage=status.value,
            result=payload,
            quality_report=report,
            error=error_text,
        )
        if accepted and report_passed:
            message = "组件任务已完成，统一质检 Agent 已验收通过。"
        elif accepted:
            error_count = sum(1 for issue in report.issues if issue.severity == "error")
            message = f"组件模型首稿已交付，统一质检记录 {error_count} 个质量提醒；不拦截正文。"
        elif success:
            error_count = sum(1 for issue in report.issues if issue.severity == "error")
            message = f"组件结果未通过统一质检，已按失败任务记录，共 {error_count} 个硬项问题。"
        else:
            message = "组件任务失败，统一质检 Agent 已记录原因。"
        self.emit(task_id, component_enum, status.value, message, level="INFO" if accepted else "ERROR")
        key = (component_enum.value, str(local_task_id))
        with self._lock:
            if self._local_task_index.get(key) == task_id:
                self._local_task_index.pop(key, None)

    def review_by_task_id(
        self,
        task_id: str,
        component: AgentComponent | str,
        success: bool,
        payload: Any,
    ) -> QualityReport:
        component_enum = component if isinstance(component, AgentComponent) else AgentComponent(str(component))
        requirements = AgentRequirements()
        row = self.store.load_task(str(task_id))
        raw_request = row.get("request_json") if isinstance(row, dict) else ""
        if raw_request:
            try:
                request_data = json.loads(str(raw_request))
                requirements = AgentRequirements.model_validate((request_data or {}).get("requirements") or {})
            except Exception:
                requirements = AgentRequirements()
        return self.quality_agent.review(component_enum, bool(success), payload, requirements=requirements)

    def review_by_local_task(
        self,
        component: AgentComponent | str,
        local_task_id: str | int,
        payload: Any,
        *,
        success: bool = True,
    ) -> QualityReport:
        component_enum = component if isinstance(component, AgentComponent) else AgentComponent(str(component))
        task_id = self._resolve_task_id(component_enum, local_task_id)
        if not task_id:
            return self.quality_agent.review(component_enum, bool(success), payload)
        return self.review_by_task_id(task_id, component_enum, bool(success), payload)

    def cancel_by_local_task(self, component: AgentComponent | str, local_task_id: str | int) -> None:
        component_enum = component if isinstance(component, AgentComponent) else AgentComponent(str(component))
        task_id = self._resolve_task_id(component_enum, local_task_id)
        if not task_id:
            return
        with self._lock:
            event = self._cancel_events.setdefault(task_id, threading.Event())
            event.set()
            key = (component_enum.value, str(local_task_id))
            if self._local_task_index.get(key) == task_id:
                self._local_task_index.pop(key, None)
        self.store.update_task(task_id, status=AgentTaskStatus.CANCELLED, stage="cancelled")
        self.emit(task_id, component_enum, "cancelled", "总 Agent 已接收终止命令。", level="WARN")

    def cancel_all(self) -> None:
        with self._lock:
            active = list(self._local_task_index.items())
        for (component, local_task_id), _task_id in active:
            try:
                self.cancel_by_local_task(component, local_task_id)
            except Exception:
                pass

    def is_cancelled(self, task_id: str) -> bool:
        with self._lock:
            event = self._cancel_events.get(str(task_id))
        return bool(event and event.is_set())

    def is_local_task_cancelled(self, component: AgentComponent | str, local_task_id: str | int) -> bool:
        task_id = self._resolve_task_id(component, local_task_id)
        return bool(task_id and self.is_cancelled(task_id))

    def progress_by_local_task(
        self,
        component: AgentComponent | str,
        local_task_id: str | int,
        stage: str,
        message: str,
        *,
        level: str = "INFO",
        details: dict[str, Any] | None = None,
    ) -> None:
        component_enum = component if isinstance(component, AgentComponent) else AgentComponent(str(component))
        task_id = self._resolve_task_id(component_enum, local_task_id)
        if not task_id:
            return
        self.store.update_task(task_id, status=AgentTaskStatus.RUNNING, stage=stage)
        self.emit(task_id, component_enum, stage, message, level=level, details=details)
