# -*- coding: utf-8 -*-
"""Base implementation for a component agent managed by the supervisor."""

from __future__ import annotations

from typing import Any, ClassVar

from shuying_app.agent_runtime.contracts import AgentComponent, AgentTaskStatus


class CallbackComponentAgent:
    component: ClassVar[AgentComponent]
    display_name: ClassVar[str] = "组件 Agent"
    dispatch_message: ClassVar[str] = "正在执行组件任务"

    def execute(self, state: dict[str, Any], supervisor: Any) -> dict[str, Any]:
        task_id = str(state.get("task_id") or "")
        if supervisor.is_cancelled(task_id):
            return {
                "status": AgentTaskStatus.CANCELLED.value,
                "stage": "cancelled",
            }
        supervisor.emit(
            task_id,
            self.component,
            "dispatch",
            f"总 Agent 已将任务分发给{self.display_name}：{self.dispatch_message}。",
            details={"agent": self.__class__.__name__},
        )
        executor_result = supervisor.execute_registered_callback(task_id)
        return {
            "status": AgentTaskStatus.AWAITING_RESULT.value,
            "stage": "awaiting_result",
            "executor_result": executor_result,
        }
