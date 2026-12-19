# -*- coding: utf-8 -*-
"""Central supervisor and component-agent runtime for ShuYing."""

from .contracts import AgentComponent, AgentRequirements, AgentTaskRequest, AgentTaskStatus
from .creative_contract_registry import validate_creative_contract_registry


# Startup gate for future components: every AgentComponent must explicitly own
# an independent creative contract or declare itself neutral infrastructure.
validate_creative_contract_registry()

__all__ = [
    "AgentComponent",
    "AgentRequirements",
    "AgentTaskRequest",
    "AgentTaskStatus",
    "validate_creative_contract_registry",
    "WorkbenchAgentRuntime",
    "create_workbench_agent_runtime",
]


def __getattr__(name):
    if name in {"WorkbenchAgentRuntime", "create_workbench_agent_runtime"}:
        from .workbench_bridge import WorkbenchAgentRuntime, create_workbench_agent_runtime

        globals()["WorkbenchAgentRuntime"] = WorkbenchAgentRuntime
        globals()["create_workbench_agent_runtime"] = create_workbench_agent_runtime
        return globals()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
