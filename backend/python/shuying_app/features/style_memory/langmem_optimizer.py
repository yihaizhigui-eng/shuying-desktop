# -*- coding: utf-8 -*-
"""LangMem-backed optimizer for trusted human commentary style samples."""

from __future__ import annotations

import json
import os
import re
import warnings
from typing import Any

from shuying_app.services.output_length_control import (
    build_output_length_contract,
    estimate_structured_json_reserve_tokens,
)


os.environ.setdefault("LANGCHAIN_TRACING_V2", "false")
os.environ.setdefault("LANGSMITH_TRACING", "false")


DEFAULT_HUMANIZATION_PROFILE = """【用户真人解说风格档案】
- 只学习用户上传文案和视频提取字幕中的真人表达，不学习任何 AI 生成稿。
- 优先使用具体动作、人物反应和当前场景承接剧情，避免空泛总结和模板化升华。
- 句式长短自然变化，转场必须带新信息，口癖只在语境真正合适时出现。
- 不保存电影剧情、片名、人物名、结局、数字或原声对白。
- 本档案只约束表达方式，不能覆盖用户本次提示词和当前电影事实。"""

PROFILE_UPDATE_INSTRUCTIONS = """你正在维护述影的“用户真人解说风格档案”。
只能根据可信正向样本更新表达偏好，可信样本只有视频提取字幕和用户主动上传的文案/字幕。
必须遵守：
一、不复述或保存任何样本剧情、片名、人物名、关系、结局、数字和原声对白。
二、不复制样本原句，只总结口语节奏、句式变化、自然转场、情绪反应、叙事推进和应避免的 AI 模板。
三、不产生“每隔几句必须怎样”之类固定频率，不加入固定六步结构，不强塞固定口癖。
四、保留当前档案中仍然有效的规则，只在多个可信样本支持时补充或修正。
五、输出完整的新版档案，控制在一千二百字以内，使用简洁条目，不写分析过程。
六、明确写出“禁止学习 AI 生成稿”，并声明用户本次提示词和电影事实优先。"""


def _extract_json_object(raw: Any) -> dict[str, Any]:
    text = str(raw or "").strip()
    match = re.search(r"\{[\s\S]*\}", text)
    if not match:
        return {}
    try:
        data = json.loads(match.group(0))
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _langmem_output_plan(payload: Any, model: str = "") -> tuple[dict[str, Any], dict[str, Any]]:
    """Build the optimizer's JSON envelope from its live profile evidence."""

    data = payload if isinstance(payload, dict) else {}
    prompt_data = data.get("prompt") if isinstance(data.get("prompt"), dict) else {}
    current_profile = str(prompt_data.get("prompt") or "").strip()
    sample_lengths = []
    for trajectory in data.get("trajectories") or []:
        if not isinstance(trajectory, (list, tuple)) or not trajectory:
            continue
        messages = trajectory[0] if isinstance(trajectory[0], list) else []
        for message in messages:
            if isinstance(message, dict) and str(message.get("role") or "") == "assistant":
                sample_lengths.append(len(str(message.get("content") or "").strip()))
    evidence_target = max(sample_lengths or [0])
    # Profile validation already defines the supported upper bound.  Within it,
    # use the current profile and actual trusted samples instead of a fixed
    # model-token budget.
    profile_chars = min(4200, max(len(current_profile), evidence_target, 1))
    logic_chars = max(1, min(profile_chars, sum(sample_lengths) or profile_chars))
    response_format = {
        "type": "json_schema",
        "json_schema": {
            "name": "langmem_prompt_optimizer",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["logic", "update_prompt", "new_prompt"],
                "properties": {
                    "logic": {"type": "string", "maxLength": logic_chars},
                    "update_prompt": {"type": "boolean"},
                    "new_prompt": {"type": "string", "maxLength": profile_chars},
                },
            },
        },
    }
    output_chars = profile_chars + logic_chars
    reserve = estimate_structured_json_reserve_tokens(response_format, model=model)
    contract = build_output_length_contract(
        target_chars=output_chars,
        min_chars=output_chars,
        max_chars=output_chars,
        task_kind="style_memory_prompt_optimizer",
        source="langmem_trusted_profile_json",
        hard_stop=False,
        suppress_length_stop_sentinel=True,
        structured_json=True,
        structured_json_reserve_tokens=reserve,
    )
    return response_format, (contract.to_dict() if contract else {})


class _StructuredLangMemInvoker:
    def __init__(self, manager, api, schema):
        self.manager = manager
        self.api = api
        self.schema = schema

    def invoke(self, prompt, *_args, **_kwargs):
        model = ""
        try:
            model = str(getattr(self.api, "settings", {}).get("providers", {}).get(
                getattr(self.api, "settings", {}).get("active_provider", ""), {}
            ).get("model") or "")
        except (AttributeError, TypeError):
            model = ""
        response_format, output_length_contract = _langmem_output_plan(prompt, model)
        response = self.manager.chat(
            [
                {
                    "role": "system",
                    "content": (
                        "你是述影的 LangMem 结构化输出适配器。"
                        "严格按照 JSON 返回 logic、update_prompt、new_prompt 三个字段，禁止输出 Markdown。"
                    ),
                },
                {"role": "user", "content": str(prompt or "")},
            ],
            retries=1,
            retry_delays=(1.5,),
            temperature=0.0,
            task_kind="style_memory_prompt_optimizer",
            response_format=response_format,
            output_length_contract=output_length_contract,
        )
        data = _extract_json_object(self.api.extract_text(response))
        if not data:
            raise ValueError("LangMem 优化器没有返回可解析 JSON")
        return {
            "logic": str(data.get("logic") or "").strip(),
            "update_prompt": bool(data.get("update_prompt", True)),
            "new_prompt": str(data.get("new_prompt") or "").strip(),
        }


class ShuYingLangMemModelAdapter:
    """Minimal LangMem model adapter that reuses ShuYing's configured AI gateway."""

    def __init__(self, manager, api):
        self.manager = manager
        self.api = api

    def with_structured_output(self, schema, method=None):
        del method
        return _StructuredLangMemInvoker(self.manager, self.api, schema)


def _create_langmem_prompt_optimizer(adapter):
    with warnings.catch_warnings():
        warnings.filterwarnings(
            "ignore",
            message="Core Pydantic V1 functionality isn't compatible with Python 3.14 or greater.*",
        )
        warnings.filterwarnings(
            "ignore",
            message="Importing Send from langgraph.constants is deprecated.*",
        )
        try:
            from langmem import create_prompt_optimizer
        except (ImportError, ModuleNotFoundError):
            return None
    return create_prompt_optimizer(adapter, kind="prompt_memory")


def _coerce_prompt_optimizer_result(updated, fallback_profile: str) -> str:
    fallback = str(fallback_profile or DEFAULT_HUMANIZATION_PROFILE).strip()
    if isinstance(updated, dict):
        if not bool(updated.get("update_prompt", True)):
            return fallback
        result = str(updated.get("new_prompt") or "").strip()
        return result or fallback
    result = str(updated or "").strip()
    return result or fallback


def compact_trusted_style_sample(text: str, max_chars: int = 3000) -> str:
    lines = [line.strip() for line in str(text or "").replace("\r\n", "\n").splitlines() if line.strip()]
    if not lines:
        return ""
    full = "\n".join(lines)
    if len(full) <= max_chars:
        return full
    selected = []
    selected.extend(lines[:18])
    if len(lines) > 36:
        step = max(1, len(lines) // 18)
        selected.extend(lines[index] for index in range(18, len(lines) - 18, step))
    selected.extend(lines[-18:])
    result = []
    used = 0
    for line in selected:
        if line in result:
            continue
        if result and used + len(line) + 1 > max_chars:
            break
        result.append(line)
        used += len(line) + 1
    return "\n".join(result)


def validate_humanization_profile(profile: str, samples: list[dict[str, Any]] | None = None) -> bool:
    text = str(profile or "").strip()
    compact = re.sub(r"\s+", "", text)
    if len(compact) < 180 or len(compact) > 4200:
        return False
    required = ("句式", "节奏", "转场", "口语", "避免", "AI生成稿")
    if sum(1 for marker in required if marker in compact) < 4:
        return False
    if "```" in text or re.search(r"^\s*\[[^\]\n]{1,32}\]\s*\S+", text, flags=re.M):
        return False
    bad_markers = ("这篇文案讲述了", "故事主要讲", "结局是", "人物最后", "以下是分析过程")
    if any(marker in compact for marker in bad_markers):
        return False
    for sample in samples or []:
        movie_name = str(sample.get("movie_name") or "").strip()
        if len(movie_name) >= 2 and movie_name in text:
            return False
        for line in str(sample.get("text") or "").splitlines():
            line_compact = re.sub(r"\s+", "", line)
            if len(line_compact) >= 28 and line_compact in compact:
                return False
    return True


def optimize_humanization_profile_with_langmem(
    manager,
    api,
    *,
    current_profile: str = "",
    samples: list[dict[str, Any]] | None = None,
) -> str:
    trusted_samples = []
    for sample in samples or []:
        excerpt = compact_trusted_style_sample(str(sample.get("text") or ""))
        if not excerpt:
            continue
        trusted_samples.append(
            {
                "source": str(sample.get("source") or "可信样本").strip(),
                "movie_name": str(sample.get("movie_name") or "").strip(),
                "text": excerpt,
            }
        )
    if not trusted_samples:
        return str(current_profile or DEFAULT_HUMANIZATION_PROFILE).strip()

    trajectories = []
    for sample in trusted_samples[:5]:
        messages = [
            {
                "role": "user",
                "content": (
                    f"下面是{sample['source']}得到的真人电影解说样本。"
                    "只学习表达方法，不学习其中的电影内容。"
                ),
            },
            {"role": "assistant", "content": sample["text"]},
        ]
        feedback = (
            "这是可信正向人类样本。提炼自然口语、句式节奏、场景承接、转场和情绪反应；"
            "禁止保留剧情事实、专名、数字、对白或原句。"
        )
        trajectories.append((messages, feedback))

    adapter = ShuYingLangMemModelAdapter(manager, api)
    payload = {
        "trajectories": trajectories,
        "prompt": {
            "prompt": str(current_profile or DEFAULT_HUMANIZATION_PROFILE).strip(),
            "update_instructions": PROFILE_UPDATE_INSTRUCTIONS,
        },
    }
    optimizer = _create_langmem_prompt_optimizer(adapter)
    if optimizer is None:
        updated = adapter.with_structured_output(None).invoke(payload)
    else:
        updated = optimizer.invoke(payload)
    result = _coerce_prompt_optimizer_result(
        updated,
        str(current_profile or DEFAULT_HUMANIZATION_PROFILE).strip(),
    )
    if not validate_humanization_profile(result, trusted_samples):
        raise ValueError("LangMem 生成的用户风格档案未通过去剧情和防照抄校验")
    return result
