# -*- coding: utf-8 -*-
"""Wash pipeline line-count, increment-ratio, and similarity repair helpers."""

from __future__ import annotations

import concurrent.futures
import json
import re
import threading
import tkinter as tk
from tkinter import messagebox

from shuying_app.features.copywriting_increment_contract import build_increment_counting_contract
from shuying_app.services.output_length_control import (
    build_output_length_contract,
    estimate_visible_text_output_token_budget,
)

_deps = {}
AI_SETTINGS_PATH = None
WASH_SIMILARITY_LIMIT = 0.50
WASH_SIMILARITY_REPAIR_TARGET = 0.40
AITransientError = RuntimeError



def configure_wash_pipeline_repairs_dependencies(**deps):
    global AI_SETTINGS_PATH, WASH_SIMILARITY_LIMIT, WASH_SIMILARITY_REPAIR_TARGET, AITransientError
    _deps.update(deps)
    AI_SETTINGS_PATH = deps.get("AI_SETTINGS_PATH", AI_SETTINGS_PATH)
    WASH_SIMILARITY_LIMIT = deps.get("WASH_SIMILARITY_LIMIT", WASH_SIMILARITY_LIMIT)
    WASH_SIMILARITY_REPAIR_TARGET = deps.get("WASH_SIMILARITY_REPAIR_TARGET", WASH_SIMILARITY_REPAIR_TARGET)
    AITransientError = deps.get("AITransientError", AITransientError)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash pipeline dependency not configured: {name}")
    return value


def AggregateAIAPI(*args, **kwargs):
    return _dep("AggregateAIAPI")(*args, **kwargs)


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


def _wash_increment_ratio_output_plan(model: str, task_kind: str) -> tuple[dict, dict, int]:
    """The ratio audit returns one bounded JSON number, not free-form prose."""

    output_shape = {"increment_ratio": 100}
    output_chars = len(json.dumps(output_shape, ensure_ascii=False, separators=(",", ":")))
    response_format = {
        "type": "json_schema",
        "json_schema": {
            "name": "wash_increment_ratio",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["increment_ratio"],
                "properties": {"increment_ratio": {"type": "number", "minimum": 0, "maximum": 100}},
            },
        },
    }
    contract = build_output_length_contract(
        target_chars=output_chars,
        min_chars=output_chars,
        max_chars=output_chars,
        task_kind=task_kind,
        source="wash_increment_ratio_json",
        hard_stop=False,
        suppress_length_stop_sentinel=True,
        structured_json=True,
    )
    max_tokens = estimate_visible_text_output_token_budget(
        output_chars,
        model=str(model or ""),
        task_kind=task_kind,
        output_shape_only=True,
    )
    return response_format, (contract.to_dict() if contract else {}), max(max_tokens, 1)


class WashPipelineRepairsMixin:
    def build_wash_increment_ratio_prompt(self, text):
        increment_counting_contract = build_increment_counting_contract(
            target_ratio="当前文案真实比例",
            allow_labels=False,
        )
        return f"""请你作为影视解说文案质检员，判断下面这份文案中“增量信息”的占比。

判定标准：
1. {increment_counting_contract}
2. 不算增量 = 角色做了什么、剧情如何推进、人物对白、原片对白、对白含义复述、同义改写后的情节复述、电影专用结尾段、影评收束、评分、互动引导、祝福收束。
3. 不要按照 [增量] 标签或加粗符号统计，必须按整篇语义判断；正文里没有标签但三件套完整的理解同样计入增量。
4. 任何 [角色名] 或 【角色名】 开头的对白行都不计入增量，也不计入增量占比分母。
5. 请估算“有效语义增量字数 / 扣除对白后的有效文案字数”的百分比。

只输出 JSON，不要解释：
{{"increment_ratio": 25}}

待质检文案：
{text}"""

    def parse_wash_percentage(self, text):
        raw = str(text or "").strip()
        json_match = re.search(r"\{[\s\S]*\}", raw)
        if json_match:
            try:
                data = json.loads(json_match.group(0))
                for key in ("increment_ratio", "increment_ratio_percent", "ratio", "percent"):
                    if key in data:
                        value = float(data[key])
                        return max(0.0, min(value, 100.0))
            except (TypeError, ValueError, json.JSONDecodeError):
                pass
        percent_match = re.search(r"(\d+(?:\.\d+)?)\s*%?", raw)
        if not percent_match:
            return None
        value = float(percent_match.group(1))
        return max(0.0, min(value, 100.0))

    def call_wash_increment_ratio_ai(self, api, selected_model, text, request_timeout=None, task_kind=None):
        task_kind = task_kind or "wash_increment_ratio"
        messages = [
            {
                "role": "system",
                "content": "你是影视解说文案质检员，只负责按三件套口径估算有效语义增量占比，并输出 JSON。",
            },
            {"role": "user", "content": self.build_wash_increment_ratio_prompt(text)},
        ]
        retries = 0 if request_timeout is not None else 1
        retry_delays = () if request_timeout is not None else (2.0,)
        response_format, output_length_contract, output_max_tokens = _wash_increment_ratio_output_plan(
            selected_model,
            task_kind,
        )
        response = AIManager(api).chat(
            messages,
            retries=retries,
            retry_delays=retry_delays,
            temperature=0.1,
            max_tokens=output_max_tokens,
            model=selected_model,
            request_timeout=request_timeout,
            task_kind=task_kind,
            response_format=response_format,
            output_length_contract=output_length_contract,
        )
        return self.parse_wash_percentage(api.extract_text(response))

    def calculate_wash_increment_ratio_by_ai(self, api, selected_model, text, request_timeout=None, task_kind=None):
        clean_text = str(text or "").strip()
        if not clean_text:
            return None
        try:
            chunks = self.split_wash_text_chunks(clean_text, char_limit=5200, line_limit=180)
            weighted_ratio = 0.0
            weighted_chars = 0
            for chunk in chunks:
                ratio = self.call_wash_increment_ratio_ai(
                    api,
                    selected_model,
                    chunk["text"],
                    request_timeout=request_timeout,
                    task_kind=task_kind,
                )
                if ratio is None:
                    continue
                chars = self.count_wash_text_chars(chunk["text"])
                weighted_ratio += ratio * chars
                weighted_chars += chars
            if weighted_chars <= 0:
                return None
            return weighted_ratio / weighted_chars
        except Exception:
            return None
