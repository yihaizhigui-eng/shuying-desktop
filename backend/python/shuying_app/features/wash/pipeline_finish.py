# -*- coding: utf-8 -*-
"""Wash pipeline finish, unpack, editor apply, and copy helpers."""

from __future__ import annotations

import concurrent.futures
import json
import re
import threading
import tkinter as tk
from tkinter import messagebox

from shuying_app.features.opening_strategy_memory import record_opening_strategy
from shuying_app.features.selected.dialogue_blocks import protected_dialogue_lines_preserved

_deps = {}
AI_SETTINGS_PATH = None
WASH_SIMILARITY_LIMIT = 0.50
WASH_SIMILARITY_REPAIR_TARGET = 0.40
AITransientError = RuntimeError



def configure_wash_pipeline_finish_dependencies(**deps):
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


class WashPipelineFinishMixin:
    def guard_wash_delivery_dialogue_before_export(self, source_text, delivery_text):
        """Return whether the generated delivery is export-safe.

        The source draft stays in the editor as user input, but it must never
        be relabelled as a generated/exportable result when the model output
        is empty or fails protected-dialogue checks.
        """
        source = str(source_text or "").strip()
        delivery = str(delivery_text or "").strip()
        if not source:
            return delivery, bool(delivery), False
        if delivery and protected_dialogue_lines_preserved(source, delivery):
            return delivery, True, False
        return delivery, False, True

    def is_wash_length_over_issue(self, issue):
        text = str(issue or "")
        if not text:
            return False
        return bool(re.search(r"(超出|超过|偏多|上限)", text)) and not re.search(r"(不足|低于|少于|下限)", text)

    def classify_wash_delivery_ending_status(self, reason):
        text = str(reason or "").strip()
        if not text:
            return "passed"
        severe_markers = (
            "成稿为空",
            "没有交代故事结局",
            "出现内部提示词术语",
            "公式化总结句",
        )
        if any(marker in text for marker in severe_markers):
            return "high"
        return "minor"

    def finish_wash_pipeline(self, success, payload, task_id=None):
        if task_id is not None and task_id != self.wash_task_id:
            return
        runtime = getattr(self, "agent_runtime", None)
        if runtime is not None and task_id is not None:
            try:
                runtime.finish_component_task("wash", task_id, success, payload)
            except Exception as error:
                if hasattr(self, "append_backend_log"):
                    self.append_backend_log(f"总Agent记录爆款洗稿结果失败：{str(error)[:180]}", level="WARN")
        self.wash_running = False
        self.wash_cancel_requested = False
        self.wash_current_stage_status = ""
        self.set_wash_running_state(False)
        if not success:
            self.set_wash_state_status("error", payload)
            return
        text, source_text, increment_ratio = self.unpack_wash_result_payload(payload)
        text = self.normalize_voiceover_numbers(text)
        text, exportable, dialogue_fallback_used = self.guard_wash_delivery_dialogue_before_export(
            source_text,
            text,
        )
        if isinstance(payload, dict):
            self.wash_generated_body_text = str(
                payload.get("body_text") or text
            ).strip()
            self.wash_tv_ending_text = str(payload.get("tv_ending_text") or "").strip()
        increment_ratio = self.resolve_wash_increment_ratio(text, increment_ratio)
        dialogue_ratio = payload.get("dialogue_ratio") if isinstance(payload, dict) else None
        source_dialogue_ratio = payload.get("source_dialogue_ratio") if isinstance(payload, dict) else None
        similarity = payload.get("similarity") if isinstance(payload, dict) else None
        summary = self.build_wash_completion_summary(
            text,
            source_text,
            increment_ratio,
            similarity=similarity,
        )
        similarity_status = self.classify_wash_delivery_similarity_status(similarity)
        label_color = "#66f2a6"
        completion_color = "#66f2a6"
        result_label = "修改后：处理完成"
        quality_warning = bool(
            isinstance(payload, dict)
            and (
                payload.get("quality_delivery_warning")
                or payload.get("fallback_used")
            )
        )
        quality_messages = (
            [
                str(item).strip()
                for item in payload.get("quality_issue_messages") or []
                if str(item).strip()
            ]
            if isinstance(payload, dict)
            else []
        )
        if dialogue_fallback_used:
            quality_messages = list(
                dict.fromkeys(
                    [
                        *quality_messages,
                        "受保护对白未对齐，已拒绝自动导出；原始稿不会作为生成成品返回。",
                    ]
                )
            )
            quality_warning = True

        if not exportable:
            label_color = completion_color = "#ff9c7a"
            warning_preview = "；".join(quality_messages[:2])
            completion_text = (
                f"未生成可导出的结果：{summary}。{warning_preview}"
                if warning_preview
                else f"未生成可导出的结果：{summary}。"
            )
        elif quality_warning:
            label_color = completion_color = "#ffd863"
            result_label = "修改后：已完成 · 质量提醒"
            warning_preview = "；".join(quality_messages[:2])
            completion_text = (
                f"已保留可导出结果：{summary}。{warning_preview}"
                if warning_preview
                else f"已保留可导出结果：{summary}。"
            )
        elif similarity_status in {"high", "severe"}:
            label_color = completion_color = "#ffd863"
            completion_text = f"旁白相似度过高：{summary}。"
        else:
            completion_text = f"已达标：{summary}。"

        if exportable:
            self.apply_wash_result_to_editor(
                text,
                step=2,
                result_ready=True,
                label_text=result_label,
                label_color=label_color,
            )
        else:
            self.wash_result_ready = False
            preview_label = f"修改后：质检提醒 · {summary}" if summary else "修改后：质检提醒"
            self.set_wash_output_text(text, label_text=preview_label, label_color=label_color)
        self.set_wash_completion_status(
            completion_text,
            completion_color,
        )
        if not exportable:
            return
        self.record_style_memory_ai_generated_text(
            "爆款洗稿",
            text,
            context={"movie_name": self.get_movie_name(), "presenter_name": self.get_presenter_name()},
        )
        should_record_opening_strategy = bool(payload.get("supplement_opening")) if isinstance(payload, dict) else False
        if should_record_opening_strategy:
            try:
                opening_mode = (
                    "wash_movie"
                    if str(payload.get("opening_type") or "").strip().lower() == "movie"
                    else "wash"
                )
                record_opening_strategy(
                    opening_mode,
                    text,
                    movie_name=self.get_movie_name(),
                    presenter_name=self.get_presenter_name(),
                )
            except Exception as error:
                if hasattr(self, "append_backend_log"):
                    self.append_backend_log(f"爆款开头策略记忆写入失败：{error}", level="WARN")

    def classify_wash_delivery_similarity_status(self, similarity):
        if similarity is None:
            return "unknown"
        try:
            value = float(similarity)
        except (TypeError, ValueError):
            return "unknown"
        if value < 50:
            return "passed"
        if value < 70:
            return "high"
        return "severe"

    def classify_wash_delivery_increment_status(self, increment_ratio):
        try:
            value = float(increment_ratio)
        except (TypeError, ValueError):
            return "unknown"
        if 25 <= value <= 30:
            return "passed"
        if 23 <= value <= 32:
            return "minor"
        return "high"

    def unpack_wash_result_payload(self, payload):
        if isinstance(payload, dict):
            text = str(payload.get("text") or "")
            source_text = str(payload.get("source_text") or getattr(self, "wash_source_text", "") or "")
            increment_ratio = payload.get("increment_ratio")
            try:
                increment_ratio = None if increment_ratio is None else float(increment_ratio)
            except (TypeError, ValueError):
                increment_ratio = None
            return text, source_text, increment_ratio
        return str(payload or ""), str(getattr(self, "wash_source_text", "") or ""), None

    def apply_wash_result_to_editor(self, text, step, result_ready=True, label_text="修改后：处理完成", label_color="#66f2a6"):
        current = self.get_wash_output_text()
        if step == 2:
            text = self.normalize_wash_increment_line_breaks(text)
        elif step == 3:
            text = self.normalize_wash_paragraph_breaks(text, limit=64)
        else:
            text = self.normalize_wash_text_spacing(text)
        if step == 3 and current:
            next_text = current.rstrip()
            if text.strip() not in next_text:
                next_text = f"{next_text}\n\n{text.strip()}"
        else:
            next_text = text.strip()
        if step == 2 or any(self.is_increment_label_line(line) for line in str(next_text or "").splitlines()):
            next_text = "\n".join(line for line in str(next_text or "").splitlines() if line.strip()).strip()
        else:
            next_text = self.remove_blank_wash_lines(next_text)
        self.wash_result_ready = bool(result_ready)
        self.set_wash_output_text(next_text, label_text=label_text, label_color=label_color)
        self.refresh_all()

    def copy_wash_result(self):
        text = self.get_wash_output_text()
        if not text:
            messagebox.showinfo("提示", "还没有 AI 生成结果。")
            return
        self.copy_to_clipboard(text, "AI 生成结果")
