# -*- coding: utf-8 -*-
"""Video copywriting increment supplement start, cancellation, and model calls."""

from __future__ import annotations

import re
import threading
import tkinter as tk
import unicodedata
from tkinter import messagebox

from shuying_app.ui.components.widgets import RoundedTextButton
from shuying_app.features.video_copywriting.output_budget import (
    plan_video_copywriting_output_budget,
)

_deps = {}
AITransientError = RuntimeError
VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES = 1
VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT = 2.0
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS = 1800
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES = 68
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS = 5200
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS = 14000
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS = 2200


def configure_video_copywriting_increment_worker_flow_dependencies(**deps):
    global AITransientError, VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES, VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS
    _deps.update(deps)
    AITransientError = deps.get("AITransientError", AITransientError)
    VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES = deps.get("VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES", VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES)
    VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT = deps.get("VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT", VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting increment supplement dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def is_model_placeholder(*args, **kwargs):
    return _dep("is_model_placeholder")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoCopywritingIncrementWorkerFlowMixin:
        def start_video_copywriting_increment_supplement(self, target_ratio):
            script = self.get_video_copywriting_exportable_script()
            if not script:
                messagebox.showinfo("提示", "请先生成一篇文案，再调整增量。")
                return
            if getattr(self, "video_copywriting_chat_running", False):
                messagebox.showinfo("提示", "当前正在生成文案，请等完成后再调整增量。")
                return
            if getattr(self, "video_copywriting_increment_supplement_running", False):
                return
            provider = self.get_active_ai_provider_settings()
            selected_model = self.video_copywriting_chat_model_var.get().strip()
            runtime_model = self.resolve_ai_runtime_model(selected_model, provider)
            allow_model_fallback = is_model_placeholder(selected_model)
            model_candidates = self.get_video_copywriting_chat_model_candidates(
                runtime_model,
                provider,
                allow_fallback=allow_model_fallback,
            )
            if not model_candidates:
                messagebox.showinfo("模型未配置", "当前 API 平台没有可用于调整增量的文本模型，请先在 AI 设置里识别或选择文本模型。")
                return
            current_ratio = getattr(self, "video_copywriting_last_script_increment_ratio", None)
            direction = self.get_video_copywriting_increment_adjust_direction(target_ratio, current_ratio)
            task_label = "减少增量" if direction == "reduce" else "增加增量"
            self.video_copywriting_increment_supplement_task_id += 1
            task_id = self.video_copywriting_increment_supplement_task_id
            self.video_copywriting_increment_supplement_running = True
            self.update_video_copywriting_export_button_state()
            self.refresh_video_copywriting_video_state()
            self.set_video_copywriting_status(f"正在{task_label}到约 {self.format_wash_increment_ratio_percent(target_ratio)}", "#ffd863")
            self.set_video_copywriting_pending_stage(
                f"正在{task_label}",
                f"当前增量约 {self.format_wash_increment_ratio_percent(current_ratio) if current_ratio is not None else '未统计'}，目标 {self.format_wash_increment_ratio_percent(target_ratio)}。",
            )
            chat_context = self.snapshot_video_copywriting_chat_context()
            threading.Thread(
                target=self._video_copywriting_increment_supplement_worker,
                args=(task_id, script, float(target_ratio), model_candidates, chat_context),
                daemon=True,
            ).start()

        def is_video_copywriting_increment_supplement_cancelled(self, task_id):
            return (
                not getattr(self, "video_copywriting_increment_supplement_running", False)
                or task_id != getattr(self, "video_copywriting_increment_supplement_task_id", 0)
            )

        def stop_video_copywriting_increment_supplement(self):
            if not getattr(self, "video_copywriting_increment_supplement_running", False):
                return
            self.video_copywriting_increment_supplement_task_id += 1
            self.video_copywriting_increment_supplement_running = False
            self.clear_video_copywriting_pending_reply()
            self.append_video_copywriting_message("assistant", "已终止增量调整。")
            self.set_video_copywriting_status("增量调整已终止", "#ffd863")
            self.append_backend_log("用户终止视频识别文案增量调整任务", level="WARN")
            self.refresh_video_copywriting_video_state()
            self.update_video_copywriting_export_button_state()

        def call_video_copywriting_increment_supplement_with_candidates(
            self,
            ai,
            messages,
            model_candidates,
            task_id,
            temperature=0.54,
            max_tokens=None,
            rating_context=None,
        ):
            candidates = list(model_candidates or [])
            last_error = None
            blocked_provider_keys = getattr(self, "video_copywriting_chat_blocked_provider_keys", set()) or set()
            if not isinstance(blocked_provider_keys, set):
                blocked_provider_keys = set(blocked_provider_keys)

            def active_provider_key():
                try:
                    key, _provider = self.ai_api.get_provider()
                    return str(key or "").strip()
                except Exception:
                    return ""

            def candidate_provider_key(provider_key):
                return str(provider_key or active_provider_key() or "__active_provider__").strip()
            for model_index, selected_model in enumerate(candidates, 1):
                if self.is_video_copywriting_increment_supplement_cancelled(task_id):
                    raise RuntimeError("增量调整任务已取消。")
                runtime_model, provider_key = self.parse_video_copywriting_model_candidate(selected_model)
                resolved_provider_key = candidate_provider_key(provider_key)
                if resolved_provider_key in blocked_provider_keys:
                    continue
                if model_index > 1:
                    self.append_backend_log(
                        f"增量调整模型不稳定，切换备用模型 {model_index}/{len(candidates)}：{selected_model}",
                        level="WARN",
                    )
                try:
                    try:
                        _provider_key, provider = self.ai_api.get_provider(provider_key)
                    except Exception:
                        provider = {}
                    request_budget = plan_video_copywriting_output_budget(
                        messages,
                        model=runtime_model,
                        provider=provider,
                        task_kind="copywriting_ratio",
                        source="video_copywriting_increment_adjustment",
                    )
                    response = ai.chat(
                        messages,
                        retries=2,
                        retry_delays=(1.5, 3.0),
                        provider_key=provider_key,
                        model=runtime_model,
                        temperature=temperature,
                        max_tokens=request_budget.max_tokens,
                        output_length_contract=request_budget.output_length_contract,
                        task_kind="copywriting_ratio",
                    )
                    result = self.clean_video_copywriting_ai_text(
                        self.ai_api.extract_text(response),
                        rating_context=rating_context,
                    )
                    if not result:
                        raise AITransientError("模型没有返回增量调整内容。")
                    if self.is_video_copywriting_increment_supplement_cancelled(task_id):
                        raise RuntimeError("增量调整任务已取消。")
                    return result, selected_model
                except Exception as error:
                    last_error = error
                    if self.is_video_copywriting_increment_supplement_cancelled(task_id):
                        raise
                    if hasattr(self, "is_video_copywriting_account_level_ai_error") and self.is_video_copywriting_account_level_ai_error(error):
                        blocked_provider_keys.add(resolved_provider_key)
                        self.video_copywriting_chat_blocked_provider_keys = blocked_provider_keys
                        self.append_backend_log(
                            f"增量调整当前 API 账号不可用，已自动切换下一个可用账号：{redact_ai_secret(str(error))[:220]}",
                            level="WARN",
                        )
                        continue
                    if not is_retryable_ai_error(error):
                        if len(candidates) > model_index:
                            continue
                        break
                    continue
            raise last_error or RuntimeError("模型没有返回增量调整内容。")
