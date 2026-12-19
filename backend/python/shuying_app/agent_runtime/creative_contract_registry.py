# -*- coding: utf-8 -*-
"""Registration gate for component-owned creative reasoning contracts.

The registry shares an interface, not prompt prose.  Every component must be
classified explicitly.  Writing components own three independent contract
entry points; neutral infrastructure components opt out deliberately.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping

from .contracts import AgentComponent


@dataclass(frozen=True)
class ComponentCreativeContractRegistration:
    creative_contract_required: bool
    creative_contract_owner: str = ""
    narrative_scope_contract: str = ""
    increment_reasoning_contract: str = ""
    legacy_priority_contract: str = ""
    classification_reason: str = ""


def _writing(
    owner: str,
    narrative_scope_contract: str,
    increment_reasoning_contract: str,
    legacy_priority_contract: str,
) -> ComponentCreativeContractRegistration:
    return ComponentCreativeContractRegistration(
        creative_contract_required=True,
        creative_contract_owner=owner,
        narrative_scope_contract=narrative_scope_contract,
        increment_reasoning_contract=increment_reasoning_contract,
        legacy_priority_contract=legacy_priority_contract,
        classification_reason="直接生成或重构面向用户的创作文案",
    )


def _neutral(reason: str) -> ComponentCreativeContractRegistration:
    return ComponentCreativeContractRegistration(
        creative_contract_required=False,
        classification_reason=reason,
    )


COMPONENT_CREATIVE_CONTRACT_REGISTRY: dict[
    AgentComponent, ComponentCreativeContractRegistration
] = {
    AgentComponent.VIDEO_COPYWRITING: _writing(
        "shuying_app.features.video_copywriting.generation_prompt_styles.VideoCopywritingGenerationPromptStylesMixin",
        "get_video_copywriting_narrative_scope_rule",
        "get_video_copywriting_open_increment_reasoning_rule",
        "get_video_copywriting_legacy_rule_priority",
    ),
    AgentComponent.WASH: _writing(
        "shuying_app.features.wash.pipeline_full_style.WashPipelineFullStyleMixin",
        "build_wash_full_narrative_scope_contract",
        "build_wash_full_open_increment_contract",
        "build_wash_full_legacy_priority_contract",
    ),
    AgentComponent.SELECTED: _writing(
        "shuying_app.features.selected.logic_prompts.SelectedLogicPromptsMixin",
        "build_selected_narrative_scope_contract",
        "build_selected_open_increment_reasoning_contract",
        "build_selected_legacy_priority_contract",
    ),
    AgentComponent.MERGE: _writing(
        "shuying_app.features.merge.writing_contract",
        "build_merge_narrative_scope_contract",
        "build_merge_open_increment_reasoning_contract",
        "build_merge_legacy_priority_contract",
    ),
    AgentComponent.VIDEO_RECOGNITION: _neutral("事实识别组件，不直接生成创作文案"),
    AgentComponent.DATA_FEEDBACK: _neutral("反馈分析组件，不直接生成创作文案"),
    AgentComponent.DIALOGUE_REVIEW: _neutral("只读对白审查组件，不直接生成创作文案"),
}


def _component_name(component: AgentComponent | str) -> str:
    return component.value if isinstance(component, AgentComponent) else str(component)


def validate_creative_contract_registry(
    registry: Mapping[AgentComponent | str, ComponentCreativeContractRegistration] | None = None,
    components: Iterable[AgentComponent | str] | None = None,
) -> bool:
    """Fail closed when a current or future component lacks a declaration."""

    active_registry = registry if registry is not None else COMPONENT_CREATIVE_CONTRACT_REGISTRY
    active_components = tuple(components) if components is not None else tuple(AgentComponent)
    errors: list[str] = []
    creative_owners: dict[str, str] = {}
    creative_entry_sets: dict[tuple[str, str, str], str] = {}
    for component in active_components:
        name = _component_name(component)
        registration = active_registry.get(component)
        if registration is None:
            errors.append(f"{name} 未注册 creative_contract_required 分类")
            continue
        if not isinstance(registration, ComponentCreativeContractRegistration):
            errors.append(f"{name} 的创作合同注册对象无效")
            continue
        if not registration.classification_reason.strip():
            errors.append(f"{name} 未说明写作/中性组件分类原因")
        if not registration.creative_contract_required:
            continue
        required_fields = {
            "creative_contract_owner": registration.creative_contract_owner,
            "narrative_scope_contract": registration.narrative_scope_contract,
            "increment_reasoning_contract": registration.increment_reasoning_contract,
            "legacy_priority_contract": registration.legacy_priority_contract,
        }
        for field_name, value in required_fields.items():
            if not str(value or "").strip():
                errors.append(f"{name} 缺少 {field_name}")
        owner = registration.creative_contract_owner.strip()
        if owner:
            previous = creative_owners.get(owner)
            if previous and previous != name:
                errors.append(f"{name} 与 {previous} 共用了 creative_contract_owner：{owner}")
            creative_owners[owner] = name
        entry_set = (
            registration.narrative_scope_contract.strip(),
            registration.increment_reasoning_contract.strip(),
            registration.legacy_priority_contract.strip(),
        )
        if all(entry_set):
            previous = creative_entry_sets.get(entry_set)
            if previous and previous != name:
                errors.append(f"{name} 与 {previous} 共用了整套创作合同入口")
            creative_entry_sets[entry_set] = name
    if errors:
        raise RuntimeError("创作合同注册门禁失败：" + "；".join(errors))
    return True


def get_component_creative_contract_registration(
    component: AgentComponent | str,
) -> ComponentCreativeContractRegistration:
    component_enum = component if isinstance(component, AgentComponent) else AgentComponent(str(component))
    registration = COMPONENT_CREATIVE_CONTRACT_REGISTRY.get(component_enum)
    validate_creative_contract_registry(
        registry=COMPONENT_CREATIVE_CONTRACT_REGISTRY,
        components=(component_enum,),
    )
    assert registration is not None
    return registration


# Import-time gate: adding a future AgentComponent without an explicit writing
# contract or neutral opt-out is a startup/test failure, never a silent fallback.
validate_creative_contract_registry()


__all__ = [
    "COMPONENT_CREATIVE_CONTRACT_REGISTRY",
    "ComponentCreativeContractRegistration",
    "get_component_creative_contract_registration",
    "validate_creative_contract_registry",
]
