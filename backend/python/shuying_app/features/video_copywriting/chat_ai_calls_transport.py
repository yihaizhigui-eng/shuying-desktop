# -*- coding: utf-8 -*-
"""Transport helpers for video-copywriting chat AI calls."""

from __future__ import annotations

import json
import os
import queue
import re
import threading
import time
from collections.abc import Mapping

from . import chat_ai_calls_config as cfg
from shuying_app.services.ai_errors import (
    AINoVisibleTextError,
    is_ai_auth_unavailable_error,
    redact_ai_secret,
)
from shuying_app.services.ai_gateway_task_profiles import (
    get_ai_task_hard_timeout_slack,
    get_ai_task_profile,
    get_ai_task_request_timeout,
)
from shuying_app.services.ai_models import is_claude_model
from shuying_app.features.video_copywriting.output_budget import (
    plan_video_copywriting_output_budget,
)


VIDEO_COPYWRITING_AUTH_RETRY_DELAYS = (3.0, 8.0, 20.0)


def _video_copywriting_response_diagnostic_mapping(value):
    if isinstance(value, dict):
        return value
    for method_name in ("model_dump", "to_dict"):
        method = getattr(value, method_name, None)
        if not callable(method):
            continue
        try:
            mapped = method()
        except Exception:
            continue
        if isinstance(mapped, dict):
            return mapped
    return {}


def _redact_video_copywriting_response_diagnostic_text(value, limit=500):
    text = redact_ai_secret(str(value or ""))
    text = re.sub(
        r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{8,}",
        r"\1***",
        text,
    )
    text = re.sub(r"(?i)AIza[A-Za-z0-9_-]{20,}", "AIza***", text)
    text = re.sub(
        r"(?i)((?:api[_ -]?key|access[_ -]?token|token|secret|authorization)\s*[:=]\s*)"
        r"[^\s,;]+",
        r"\1***",
        text,
    )
    text = re.sub(
        r"(?is)((?:prompt|提示词|完整提示|request\s+content)\s*[:=]\s*).+",
        r"\1[REDACTED]",
        text,
    )
    text = re.sub(
        r"(?i)data:(?:video|image|audio)/[^;,\s]+;base64,[A-Za-z0-9+/=_-]+",
        "[REDACTED_MEDIA_DATA]",
        text,
    )
    return text[: max(int(limit or 0), 0)]


def _safe_video_copywriting_response_diagnostic_scalar(value):
    if value is None or isinstance(value, (bool, int, float)):
        return value
    enum_value = getattr(value, "value", None)
    if enum_value is not None and enum_value is not value:
        value = enum_value
    return _redact_video_copywriting_response_diagnostic_text(value)


def _sanitize_video_copywriting_safety_ratings(value):
    if not isinstance(value, (list, tuple)):
        value = [value]
    aliases = (
        ("blocked", ("blocked",)),
        ("category", ("category",)),
        ("probability", ("probability",)),
        ("probability_score", ("probability_score", "probabilityScore")),
        ("severity", ("severity",)),
        ("severity_score", ("severity_score", "severityScore")),
        ("overwritten_threshold", ("overwritten_threshold", "overwrittenThreshold")),
    )
    sanitized = []
    for raw_rating in value:
        rating = _video_copywriting_response_diagnostic_mapping(raw_rating)
        if not rating:
            continue
        safe_rating = {}
        for output_key, input_keys in aliases:
            for input_key in input_keys:
                if input_key not in rating or rating.get(input_key) is None:
                    continue
                safe_rating[output_key] = _safe_video_copywriting_response_diagnostic_scalar(
                    rating.get(input_key)
                )
                break
        if safe_rating:
            sanitized.append(safe_rating)
    return sanitized


def _sanitize_video_copywriting_prompt_feedback(value):
    feedback = _video_copywriting_response_diagnostic_mapping(value)
    if not feedback:
        return {}
    sanitized = {}
    for output_key, input_keys in (
        ("block_reason", ("block_reason", "blockReason")),
        ("block_reason_message", ("block_reason_message", "blockReasonMessage")),
    ):
        for input_key in input_keys:
            if input_key not in feedback or feedback.get(input_key) is None:
                continue
            sanitized[output_key] = _safe_video_copywriting_response_diagnostic_scalar(
                feedback.get(input_key)
            )
            break
    ratings = feedback.get("safety_ratings")
    if ratings is None:
        ratings = feedback.get("safetyRatings")
    safe_ratings = _sanitize_video_copywriting_safety_ratings(ratings)
    if safe_ratings:
        sanitized["safety_ratings"] = safe_ratings
    return sanitized


def extract_video_copywriting_ai_response_diagnostics(response):
    response = _video_copywriting_response_diagnostic_mapping(response)
    diagnostics = {
        "finish_reason": "",
        "finish_details": "",
        "finish_message": "",
        "finish_reasons": [],
        "safety_ratings": [],
        "prompt_feedback": [],
        "usage": None,
        "model": "",
    }
    if not response:
        return diagnostics
    diagnostics["usage"] = response.get("usage") or response.get("usage_metadata") or response.get("usageMetadata")
    diagnostics["model"] = str(response.get("model") or "").strip()
    diagnostics["finish_reason"] = _safe_video_copywriting_response_diagnostic_scalar(
        response.get("finish_reason") or response.get("finishReason") or ""
    ).strip()
    top_level_details = response.get("native_finish_reason") or response.get("finish_details")
    if top_level_details is not None:
        diagnostics["finish_details"] = _redact_video_copywriting_response_diagnostic_text(
            top_level_details,
            limit=360,
        )
    top_level_message = response.get("finish_message") or response.get("finishMessage")
    if top_level_message is not None:
        diagnostics["finish_message"] = _redact_video_copywriting_response_diagnostic_text(
            top_level_message,
            limit=360,
        )

    def collect_layer(source, layer, *, index=None, choice_index=None):
        layer = _video_copywriting_response_diagnostic_mapping(layer)
        if not layer:
            return
        location = {"source": source}
        if index is not None:
            location["index"] = int(index)
        if choice_index is not None:
            location["choice_index"] = int(choice_index)

        finish_reason = layer.get("finish_reason")
        if finish_reason is None:
            finish_reason = layer.get("finishReason")
        finish_details = layer.get("native_finish_reason")
        if finish_details is None:
            finish_details = layer.get("finish_details")
        if finish_details is None:
            finish_details = layer.get("finishDetails")
        if finish_reason is not None or finish_details is not None:
            finish_entry = dict(location)
            if finish_reason is not None:
                finish_entry["finish_reason"] = _safe_video_copywriting_response_diagnostic_scalar(
                    finish_reason
                )
            if finish_details is not None:
                finish_entry["finish_details"] = _safe_video_copywriting_response_diagnostic_scalar(
                    finish_details
                )
            diagnostics["finish_reasons"].append(finish_entry)

        finish_message = layer.get("finish_message")
        if finish_message is None:
            finish_message = layer.get("finishMessage")
        if finish_message is not None and not diagnostics["finish_message"]:
            diagnostics["finish_message"] = _redact_video_copywriting_response_diagnostic_text(
                finish_message,
                limit=360,
            )

        ratings = layer.get("safety_ratings")
        if ratings is None:
            ratings = layer.get("safetyRatings")
        safe_ratings = _sanitize_video_copywriting_safety_ratings(ratings)
        if safe_ratings:
            diagnostics["safety_ratings"].append(
                {**location, "ratings": safe_ratings}
            )

        feedback = layer.get("prompt_feedback")
        if feedback is None:
            feedback = layer.get("promptFeedback")
        safe_feedback = _sanitize_video_copywriting_prompt_feedback(feedback)
        if safe_feedback:
            diagnostics["prompt_feedback"].append(
                {**location, "feedback": safe_feedback}
            )

    collect_layer("top_level", response)
    choices = response.get("choices")
    if isinstance(choices, list):
        for choice_index, choice in enumerate(choices):
            collect_layer("choice", choice, index=choice_index)
            choice_mapping = _video_copywriting_response_diagnostic_mapping(choice)
            nested_candidates = choice_mapping.get("candidates")
            if not isinstance(nested_candidates, list):
                nested_candidate = choice_mapping.get("candidate")
                nested_candidates = [nested_candidate] if nested_candidate is not None else []
            for candidate_index, candidate in enumerate(nested_candidates):
                collect_layer(
                    "candidate",
                    candidate,
                    index=candidate_index,
                    choice_index=choice_index,
                )
    if isinstance(choices, list) and choices:
        choice = _video_copywriting_response_diagnostic_mapping(choices[0])
        diagnostics["finish_reason"] = _safe_video_copywriting_response_diagnostic_scalar(
            choice.get("finish_reason") or diagnostics["finish_reason"] or ""
        ).strip()
        details = choice.get("finish_details")
        if details is None:
            details = choice.get("native_finish_reason")
        if details is not None:
            diagnostics["finish_details"] = _redact_video_copywriting_response_diagnostic_text(
                details,
                limit=360,
            )
        message = choice.get("finish_message") or choice.get("finishMessage")
        if message is not None:
            diagnostics["finish_message"] = _redact_video_copywriting_response_diagnostic_text(
                message,
                limit=360,
            )
    candidates = response.get("candidates")
    if isinstance(candidates, list):
        for candidate_index, candidate in enumerate(candidates):
            collect_layer("candidate", candidate, index=candidate_index)
    if isinstance(candidates, list) and candidates:
        candidate = _video_copywriting_response_diagnostic_mapping(candidates[0])
        native_reason = candidate.get("finishReason") or candidate.get("finish_reason")
        if native_reason:
            diagnostics["finish_details"] = _redact_video_copywriting_response_diagnostic_text(
                native_reason,
                limit=360,
            )
            if not diagnostics["finish_reason"]:
                diagnostics["finish_reason"] = _safe_video_copywriting_response_diagnostic_scalar(
                    native_reason
                ).strip()
        message = candidate.get("finishMessage") or candidate.get("finish_message")
        if message is not None:
            diagnostics["finish_message"] = _redact_video_copywriting_response_diagnostic_text(
                message,
                limit=360,
            )

    if not diagnostics["finish_reason"]:
        for feedback_entry in diagnostics["prompt_feedback"]:
            feedback = feedback_entry.get("feedback") or {}
            block_reason = str(feedback.get("block_reason") or "").strip()
            if block_reason and block_reason.upper() not in {
                "BLOCK_REASON_UNSPECIFIED",
                "UNSPECIFIED",
            }:
                diagnostics["finish_reason"] = "content_filter"
                diagnostics["finish_details"] = block_reason[:360]
                break
    return diagnostics


def is_video_copywriting_ai_safety_blocked(response_diagnostics):
    if not isinstance(response_diagnostics, dict):
        return False
    markers = []
    for key in ("finish_reason", "finish_details"):
        value = str(response_diagnostics.get(key) or "").strip().lower()
        if value:
            markers.append(value)
    for item in response_diagnostics.get("finish_reasons") or []:
        if not isinstance(item, dict):
            continue
        for key in ("finish_reason", "finish_details"):
            value = str(item.get(key) or "").strip().lower()
            if value:
                markers.append(value)
    blocked_markers = (
        "content_filter",
        "prohibited_content",
        "blocklist",
        "safety",
        "recitation",
        "spii",
        "image_prohibited_content",
        "image_safety",
    )
    if any(marker in value for value in markers for marker in blocked_markers):
        return True
    for feedback_entry in response_diagnostics.get("prompt_feedback") or []:
        feedback = feedback_entry.get("feedback") if isinstance(feedback_entry, dict) else {}
        block_reason = str((feedback or {}).get("block_reason") or "").strip().upper()
        if block_reason and block_reason not in {"BLOCK_REASON_UNSPECIFIED", "UNSPECIFIED"}:
            return True
    for rating_entry in response_diagnostics.get("safety_ratings") or []:
        ratings = rating_entry.get("ratings") if isinstance(rating_entry, dict) else []
        if any(bool(rating.get("blocked")) for rating in ratings or [] if isinstance(rating, dict)):
            return True
    return False


def format_video_copywriting_ai_safety_diagnostics_for_log(response_diagnostics):
    if not isinstance(response_diagnostics, dict):
        return "{}"
    payload = {
        key: response_diagnostics.get(key)
        for key in (
            "finish_reason",
            "finish_details",
            "finish_message",
            "finish_reasons",
            "safety_ratings",
            "prompt_feedback",
        )
        if response_diagnostics.get(key) not in (None, "", [], {})
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def format_video_copywriting_ai_usage_for_log(usage):
    if not isinstance(usage, dict):
        return ""
    parts = []
    for key in ("prompt_tokens", "completion_tokens", "total_tokens", "input_tokens", "output_tokens"):
        value = usage.get(key)
        if value is not None:
            parts.append(f"{key}={value}")
    return ", ".join(parts)


def is_video_copywriting_ai_incomplete_finish(response_diagnostics):
    if not isinstance(response_diagnostics, dict):
        return True
    markers = []
    for key in ("finish_reason", "finish_details"):
        value = str(response_diagnostics.get(key) or "").strip().lower()
        if value:
            markers.append(value)
    joined = " ".join(markers)
    if not joined:
        return True
    bad_markers = (
        "length",
        "max_tokens",
        "max-output",
        "max_output",
        "finish_reason_max_tokens",
        "content_filter",
        "safety",
        "recitation",
        "blocked",
    )
    return any(marker in joined for marker in bad_markers)


def is_video_copywriting_ai_length_limited_finish(response_diagnostics):
    if not isinstance(response_diagnostics, dict):
        return False
    markers = []
    for key in ("finish_reason", "finish_details"):
        value = str(response_diagnostics.get(key) or "").strip().lower()
        if value:
            markers.append(value)
    joined = " ".join(markers)
    if not joined:
        return False
    length_markers = (
        "length",
        "max_tokens",
        "max-output",
        "max_output",
        "finish_reason_max_tokens",
    )
    blocked_markers = ("content_filter", "safety", "recitation", "blocked")
    return any(marker in joined for marker in length_markers) and not any(
        marker in joined for marker in blocked_markers
    )


def call_video_copywriting_ai_with_deadline(self, ai, messages, hard_timeout=None, **kwargs):
    try:
        timeout = float(hard_timeout or 0)
    except (TypeError, ValueError):
        timeout = 0
    if timeout <= 0:
        return ai.chat(messages, **kwargs)

    result_queue = queue.Queue(maxsize=1)

    def run_call():
        try:
            result_queue.put((True, ai.chat(messages, **kwargs)))
        except BaseException as error:
            result_queue.put((False, error))

    thread = threading.Thread(target=run_call, name="shuying-video-copywriting-ai-call", daemon=True)
    thread.start()
    try:
        ok, value = result_queue.get(timeout=timeout)
    except queue.Empty as error:
        raise cfg.AITransientError(f"AI 聚合接口超过 {int(timeout)} 秒未响应。") from error
    if ok:
        return value
    raise value


def _positive_timeout_seconds(value):
    try:
        timeout = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    return timeout if timeout > 0 else 0.0


def _format_timeout_seconds(value):
    timeout = _positive_timeout_seconds(value)
    if timeout <= 0:
        return "0"
    if timeout >= 10:
        return str(int(round(timeout)))
    return f"{timeout:.2f}".rstrip("0").rstrip(".")


def get_video_copywriting_stream_first_token_timeout(
    request_timeout=None,
    hard_timeout=None,
    task_kind=None,
    *,
    model="",
    provider=None,
):
    # These two foreground routes routinely carry a full long-video evidence
    # context. Their time-to-first-text legitimately varies with prompt size and
    # provider reasoning. The existing hard request deadline remains authoritative;
    # a second fixed first-text deadline only kills a healthy paid request.
    if task_kind in {
        "video_recognition_script_generation",
        "video_recognition_evidence_chat",
    }:
        return 0.0
    # Anthropic Messages may legally stream thinking blocks before its first
    # text_delta.  A local first-text deadline would terminate a healthy
    # Claude request before the provider has begun the visible answer.
    if is_claude_model(model, provider):
        return 0.0
    configured = _positive_timeout_seconds(
        os.environ.get("SHUYING_VIDEO_COPYWRITING_FIRST_TOKEN_TIMEOUT")
    )
    if configured > 0:
        timeout = configured
    else:
        profile_timeout = 0.0
        if task_kind:
            try:
                profile_timeout = _positive_timeout_seconds(
                    get_ai_task_profile(task_kind).get("stream_first_token_timeout")
                )
            except Exception:
                profile_timeout = 0.0
        if profile_timeout > 0:
            timeout = profile_timeout
        else:
            request_seconds = _positive_timeout_seconds(request_timeout)
            if request_seconds > 0:
                timeout = min(max(45.0, request_seconds * 0.35), 180.0)
            else:
                timeout = 90.0
    hard_seconds = _positive_timeout_seconds(hard_timeout)
    if hard_seconds > 0:
        timeout = min(timeout, hard_seconds)
    return timeout


def call_video_copywriting_stream_with_deadline(
    self,
    ai,
    messages,
    on_delta=None,
    hard_timeout=None,
    first_token_timeout=None,
    first_delta_predicate=None,
    first_delta_label="首字",
    **kwargs,
):
    total_timeout = _positive_timeout_seconds(hard_timeout)
    first_timeout = _positive_timeout_seconds(first_token_timeout)
    if total_timeout > 0 and first_timeout > total_timeout:
        first_timeout = total_timeout
    if total_timeout <= 0 and first_timeout <= 0:
        return ai.chat_stream(messages, on_delta=on_delta, **kwargs)

    result_queue = queue.Queue(maxsize=1)
    first_delta_seen = threading.Event()
    provider_activity_seen = threading.Event()
    finished = threading.Event()
    timed_out = threading.Event()
    last_delta_at = 0.0
    last_delta_chars = 0
    last_wait_log_at = 0.0

    def append_stream_wait_log(message, level="INFO"):
        if not hasattr(self, "append_backend_log"):
            return
        try:
            self.append_backend_log(
                f"文案生成流式等待诊断：{message}；已接收正文约 {last_delta_chars} 字符。",
                level=level,
            )
        except TypeError:
            try:
                self.append_backend_log(
                    f"文案生成流式等待诊断：{message}；已接收正文约 {last_delta_chars} 字符。"
                )
            except Exception:
                pass
        except Exception:
            pass

    def wrapped_on_delta(piece, full_text):
        nonlocal last_delta_at, last_delta_chars
        if timed_out.is_set():
            return False
        raw_delta_seen = bool(str(piece or "").strip() or str(full_text or "").strip())
        if raw_delta_seen:
            provider_activity_seen.set()
        has_delta = raw_delta_seen
        if has_delta and first_delta_predicate:
            try:
                has_delta = bool(first_delta_predicate(piece, full_text))
            except Exception:
                has_delta = False
        if has_delta:
            first_delta_seen.set()
            last_delta_at = time.monotonic()
            last_delta_chars = max(last_delta_chars, len(str(full_text or "")))
        if on_delta:
            if timed_out.is_set():
                return False
            return on_delta(piece, full_text)
        return None

    def wrapped_on_stream_activity(**_activity):
        if timed_out.is_set():
            return False
        provider_activity_seen.set()
        return True

    def run_call():
        try:
            result_queue.put(
                (
                    True,
                    ai.chat_stream(
                        messages,
                        on_delta=wrapped_on_delta,
                        _stream_activity_callback=wrapped_on_stream_activity,
                        **kwargs,
                    ),
                )
            )
        except BaseException as error:
            result_queue.put((False, error))
        finally:
            finished.set()

    thread = threading.Thread(target=run_call, name="shuying-video-copywriting-ai-stream", daemon=True)
    thread.start()
    started = time.monotonic()

    if first_timeout > 0:
        first_deadline = started + first_timeout
        while not first_delta_seen.is_set() and not provider_activity_seen.is_set():
            remaining = first_deadline - time.monotonic()
            if remaining <= 0:
                if not finished.is_set():
                    timed_out.set()
                    raise cfg.AITransientError(
                        f"AI 聚合接口超过 {_format_timeout_seconds(first_timeout)} 秒未返回{first_delta_label or '首字'}。"
                    )
                break
            try:
                ok, value = result_queue.get(timeout=min(remaining, 0.05))
            except queue.Empty:
                continue
            if ok:
                return value
            raise value

    if total_timeout > 0:
        if first_delta_seen.is_set():
            wait_state = f"已收到{first_delta_label or '首字'}"
        elif provider_activity_seen.is_set():
            wait_state = "模型已开始流式响应或推理"
        else:
            wait_state = "正在等待模型完成"
        append_stream_wait_log(
            f"{wait_state}，等待模型完成流式返回，整体上限 {_format_timeout_seconds(total_timeout)} 秒"
        )
        while True:
            now = time.monotonic()
            remaining = total_timeout - (now - started)
            if remaining <= 0:
                timed_out.set()
                append_stream_wait_log(
                    f"超过 {_format_timeout_seconds(total_timeout)} 秒仍未完成流式生成",
                    level="ERROR",
                )
                raise cfg.AITransientError(
                    f"AI 聚合接口超过 {_format_timeout_seconds(total_timeout)} 秒未完成流式生成。"
                )
            try:
                ok, value = result_queue.get(timeout=min(remaining, 1.0))
            except queue.Empty:
                now = time.monotonic()
                if now - last_wait_log_at >= 20.0:
                    last_wait_log_at = now
                    idle_seconds = now - last_delta_at if last_delta_at else now - started
                    append_stream_wait_log(
                        f"流式请求仍在进行，距上次正文增量 {idle_seconds:.1f} 秒，剩余超时约 {max(0, int(remaining))} 秒"
                    )
                continue
            break
    else:
        ok, value = result_queue.get()
    if ok:
        return value
    raise value


def call_video_copywriting_chat_with_candidates(
    self,
    ai,
    messages,
    model_candidates,
    task_id,
    stage_label="",
    temperature=None,
    max_tokens=None,
    rating_context=None,
    request_timeout=None,
    retries=None,
    retry_delays=None,
    on_stream_delta=None,
    task_kind=None,
    top_p=None,
    seed=None,
    output_length_contract=None,
    response_format=None,
    output_shape=None,
    gemini_thinking_level=None,
    gemini_include_thoughts=None,
):
    # Kept as a keyword-only compatibility surface while callers migrate.  A
    # historical number is never allowed to become this request's provider
    # cap: the request itself owns the budget below.
    del max_tokens
    candidates = list(model_candidates or [])
    if len(candidates) > 1:
        try:
            self.append_backend_log(
                f"文案生成已按用户设置锁定当前模型，忽略 {len(candidates) - 1} 个备用候选。",
                level="WARN",
            )
        except Exception:
            pass
        candidates = candidates[:1]
    direct_full_generation = task_kind in {
        "video_copywriting_full_generation",
        "video_recognition_script_generation",
        "video_recognition_script_segment_generation",
    }
    # Body writers are physically single-request.  `retries=0` only disables
    # the manager retry; the transport used to have a separate auth retry loop
    # that could still issue three more paid writer calls before any text was
    # received.  Keep auth retries only for non-body planning/verification
    # tasks.  The read-only metrics audit is likewise intentionally excluded.
    auth_retry_safe_task = False
    strict_machine_response = task_kind in {
        "video_recognition_script_plan",
        "video_recognition_script_segment_verification",
        "video_recognition_script_quality_review",
    }
    completion_checked_response = direct_full_generation or strict_machine_response
    if direct_full_generation:
        try:
            self.video_copywriting_last_generation_finish_warning = ""
            self.video_copywriting_last_generation_finish_reason = ""
            self.video_copywriting_last_generation_finish_details = ""
        except Exception:
            pass
    if direct_full_generation:
        candidates = candidates[:1]
    last_error = None
    blocked_provider_keys = getattr(self, "video_copywriting_chat_blocked_provider_keys", set()) or set()
    if not isinstance(blocked_provider_keys, set):
        blocked_provider_keys = set(blocked_provider_keys)
    if direct_full_generation:
        blocked_provider_keys = set()

    def active_provider_key():
        try:
            key, _provider = self.ai_api.get_provider()
            return str(key or "").strip()
        except Exception:
            return ""

    def candidate_provider_key(provider_key):
        return str(provider_key or active_provider_key() or "__active_provider__").strip()

    def is_account_level_error(error):
        if hasattr(self, "is_video_copywriting_account_level_ai_error"):
            try:
                return bool(self.is_video_copywriting_account_level_ai_error(error))
            except Exception:
                pass
        text = str(error or "").lower()
        account_markers = (
            "insufficient quota",
            "insufficient credits",
            "insufficient balance",
            "quota exceeded",
            "out of credits",
            "no credits",
            "billing",
            "payment required",
            "invalid api key",
            "invalid_api_key",
            "invalid token",
            "401",
            "402",
        )
        if any(marker in text for marker in account_markers):
            return True
        return "403" in text and any(marker in text for marker in ("quota", "balance", "credit", "billing", "api key"))

    def model_request_activity_interval_seconds():
        try:
            interval = float(
                getattr(self, "video_copywriting_model_request_activity_interval_seconds", 20.0)
            )
        except (TypeError, ValueError, OverflowError):
            interval = 20.0
        return max(0.001, min(30.0, interval))

    for model_index, selected_model in enumerate(candidates, 1):
        if self.is_video_copywriting_chat_cancelled(task_id):
            raise RuntimeError("用户已取消当前文案生成。")
        runtime_model, provider_key = self.parse_video_copywriting_model_candidate(selected_model)
        try:
            _resolved_key, runtime_provider = self.ai_api.get_provider(provider_key)
        except Exception:
            runtime_provider = {}
        resolved_provider_key = candidate_provider_key(provider_key)
        if resolved_provider_key in blocked_provider_keys:
            continue
        request_activity_stop = threading.Event()
        request_activity_thread = None
        publish_request_activity = None
        try:
            request_budget = plan_video_copywriting_output_budget(
                messages,
                model=runtime_model,
                provider=runtime_provider,
                task_kind=task_kind,
                output_length_contract=output_length_contract,
                response_format=response_format,
                output_shape=output_shape,
                source="video_copywriting_chat_transport",
            )
            effective_request_timeout = request_timeout
            if effective_request_timeout is None:
                effective_request_timeout = get_ai_task_request_timeout(
                    task_kind,
                    prompt_chars=sum(
                        len(str(item.get("content") or ""))
                        for item in (messages or [])
                        if isinstance(item, Mapping)
                    ),
                    max_tokens=request_budget.max_tokens,
                )
            hard_timeout = (
                get_ai_task_hard_timeout_slack(effective_request_timeout)
                if effective_request_timeout
                else None
            )
            effective_retries = retries
            effective_retry_delays = retry_delays
            if not task_kind:
                if effective_retries is None:
                    effective_retries = 2
                if effective_retry_delays is None:
                    effective_retry_delays = (1.2, 2.8)
            call_kwargs = {
                "retries": effective_retries,
                "retry_delays": effective_retry_delays,
                "provider_key": provider_key,
                "model": runtime_model,
                "request_timeout": effective_request_timeout,
                "task_kind": task_kind,
            }
            if direct_full_generation:
                call_kwargs["_require_terminal_finish_reason"] = True
            if request_budget.max_tokens > 0:
                call_kwargs["max_tokens"] = request_budget.max_tokens
            if temperature is not None:
                call_kwargs["temperature"] = temperature
            if request_budget.output_length_contract:
                call_kwargs["output_length_contract"] = request_budget.output_length_contract
            if response_format:
                call_kwargs["response_format"] = response_format
            if top_p is not None:
                call_kwargs["top_p"] = top_p
            if seed is not None:
                call_kwargs["seed"] = seed
            if gemini_thinking_level is not None:
                call_kwargs["gemini_thinking_level"] = gemini_thinking_level
            if gemini_include_thoughts is not None:
                call_kwargs["gemini_include_thoughts"] = gemini_include_thoughts

            callback = getattr(self, "publish_video_copywriting_model_request_activity", None)
            if callable(callback):
                def publish_request_activity(state):
                    try:
                        callback(
                            state=str(state or "waiting"),
                            stage_label=str(stage_label or ""),
                            task_kind=str(task_kind or ""),
                            hard_timeout_seconds=hard_timeout,
                        )
                    except Exception:
                        # Progress reporting must never make a valid model result fail.
                        pass

                publish_request_activity("started")

                def pulse_model_request_activity():
                    interval = model_request_activity_interval_seconds()
                    while not request_activity_stop.wait(interval):
                        publish_request_activity("waiting")

                request_activity_thread = threading.Thread(
                    target=pulse_model_request_activity,
                    name="shuying-video-copywriting-request-activity",
                    daemon=True,
                )
                request_activity_thread.start()
            if on_stream_delta and hasattr(ai, "chat_stream"):
                # Direct full-generation streams own their retry boundary here.
                # Keep the manager's generic retry disabled because it cannot know
                # whether a prior attempt has already emitted content.
                if direct_full_generation:
                    call_kwargs["retries"] = 0
                    call_kwargs["retry_delays"] = ()
                first_delta_predicate = None
                first_delta_label = "首字"
                if task_kind == "video_recognition_script_generation" and response_format:
                    from shuying_app.features.video_copywriting.structured_generation import (
                        extract_partial_script_from_generation_json,
                    )

                    first_delta_predicate = lambda _piece, full_text: bool(
                        extract_partial_script_from_generation_json(full_text).strip()
                    )
                    first_delta_label = "script 正文预览"
                auth_retry_index = 0
                while True:
                    stream_attempt_state = {"content_seen": False}

                    def tracked_on_stream_delta(piece, full_text, _state=stream_attempt_state):
                        has_content = bool(str(piece or "").strip() or str(full_text or "").strip())
                        if has_content and first_delta_predicate:
                            try:
                                has_content = bool(first_delta_predicate(piece, full_text))
                            except Exception:
                                has_content = False
                        if has_content:
                            _state["content_seen"] = True
                        return on_stream_delta(piece, full_text)

                    try:
                        first_token_timeout = get_video_copywriting_stream_first_token_timeout(
                            effective_request_timeout,
                            hard_timeout,
                            task_kind,
                            model=runtime_model,
                            provider=runtime_provider,
                        )
                        if first_delta_predicate:
                            # A strict structured response can remain inside
                            # schema-constrained generation before any script
                            # character is safe to expose.  The request already
                            # has a bounded total deadline and a visible activity
                            # heartbeat, so a second local first-text deadline
                            # would terminate a healthy single paid request.
                            first_token_timeout = 0.0
                        response = self.call_video_copywriting_stream_with_deadline(
                            ai,
                            messages,
                            on_delta=tracked_on_stream_delta,
                            hard_timeout=hard_timeout,
                            first_token_timeout=first_token_timeout,
                            first_delta_predicate=first_delta_predicate,
                            first_delta_label=first_delta_label,
                            **call_kwargs,
                        )
                        break
                    except AINoVisibleTextError:
                        # A Claude request can spend its completion budget on
                        # hidden reasoning and finish without visible copy.
                        # It has already reached the provider, so the legacy
                        # stream -> chat fallback must not issue another
                        # billable request.
                        raise
                    except Exception as stream_error:
                        if self.is_video_copywriting_chat_cancelled(task_id):
                            raise
                        can_retry_auth = bool(
                            auth_retry_safe_task
                            and not stream_attempt_state["content_seen"]
                            and is_ai_auth_unavailable_error(stream_error)
                            and auth_retry_index < len(VIDEO_COPYWRITING_AUTH_RETRY_DELAYS)
                        )
                        if can_retry_auth:
                            delay = VIDEO_COPYWRITING_AUTH_RETRY_DELAYS[auth_retry_index]
                            auth_retry_index += 1
                            self.append_backend_log(
                                f"文案生成{stage_label}认证通道暂不可用，尚未收到任何正文增量；"
                                f"保持同一模型、完整上下文和全部生成参数，{_format_timeout_seconds(delay)} 秒后"
                                f"安全重试 {auth_retry_index}/{len(VIDEO_COPYWRITING_AUTH_RETRY_DELAYS)}。",
                                level="WARN",
                            )
                            time.sleep(delay)
                            if self.is_video_copywriting_chat_cancelled(task_id):
                                raise RuntimeError("用户已取消当前文案生成。")
                            continue
                        if direct_full_generation:
                            if is_ai_auth_unavailable_error(stream_error) and stream_attempt_state["content_seen"]:
                                stop_reason = "已收到正文增量，为避免重复生成或重复计费，按安全边界停止且不重试"
                            elif is_ai_auth_unavailable_error(stream_error) and auth_retry_index:
                                stop_reason = "认证通道安全重试已用尽"
                            else:
                                stop_reason = "已按单次生成规则停止，不再补打第二次请求"
                            self.append_backend_log(
                                f"文案生成{stage_label}实时返回不可用，{stop_reason}："
                                f"{cfg.redact_ai_secret(str(stream_error))[:180]}",
                                level="ERROR",
                            )
                            raise
                        self.append_backend_log(
                            f"文案生成{stage_label}实时返回不可用，已自动回退完整返回：{cfg.redact_ai_secret(str(stream_error))[:180]}",
                            level="WARN",
                        )
                        response = self.call_video_copywriting_ai_with_deadline(
                            ai,
                            messages,
                            hard_timeout=hard_timeout,
                            **call_kwargs,
                        )
                        break
            else:
                auth_retry_index = 0
                while True:
                    try:
                        response = self.call_video_copywriting_ai_with_deadline(
                            ai,
                            messages,
                            hard_timeout=hard_timeout,
                            **call_kwargs,
                        )
                        break
                    except Exception as call_error:
                        if self.is_video_copywriting_chat_cancelled(task_id):
                            raise
                        can_retry_auth = bool(
                            auth_retry_safe_task
                            and is_ai_auth_unavailable_error(call_error)
                            and auth_retry_index < len(VIDEO_COPYWRITING_AUTH_RETRY_DELAYS)
                        )
                        if not can_retry_auth:
                            raise
                        delay = VIDEO_COPYWRITING_AUTH_RETRY_DELAYS[auth_retry_index]
                        auth_retry_index += 1
                        self.append_backend_log(
                            f"文案生成{stage_label}认证通道暂不可用，当前非流式请求未返回任何内容；"
                            f"保持同一模型、完整上下文和全部生成参数，{_format_timeout_seconds(delay)} 秒后"
                            f"安全重试 {auth_retry_index}/{len(VIDEO_COPYWRITING_AUTH_RETRY_DELAYS)}。",
                            level="WARN",
                        )
                        time.sleep(delay)
                        if self.is_video_copywriting_chat_cancelled(task_id):
                            raise RuntimeError("用户已取消当前文案生成。")
            response_diagnostics = extract_video_copywriting_ai_response_diagnostics(response)
            if direct_full_generation:
                try:
                    self.video_copywriting_last_generation_finish_reason = str(
                        response_diagnostics.get("finish_reason") or ""
                    ).strip()
                    self.video_copywriting_last_generation_finish_details = str(
                        response_diagnostics.get("finish_details") or ""
                    ).strip()
                except Exception:
                    pass
            extracted_text = self.ai_api.extract_text(response)
            if completion_checked_response:
                result = str(extracted_text or "").strip()
                try:
                    finish_reason = response_diagnostics.get("finish_reason") or "unknown"
                    finish_details = response_diagnostics.get("finish_details") or ""
                    usage_text = format_video_copywriting_ai_usage_for_log(response_diagnostics.get("usage"))
                    response_model = response_diagnostics.get("model") or runtime_model or selected_model
                    level = "WARN" if finish_reason.lower() in {"length", "content_filter", "safety", "stop_sequence"} else "INFO"
                    detail_text = f"，finish_details={finish_details}" if finish_details else ""
                    usage_suffix = f"，usage=({usage_text})" if usage_text else ""
                    self.append_backend_log(
                        f"文案生成{stage_label}返回诊断：model={response_model}，finish_reason={finish_reason}{detail_text}，正文字符={len(result)}{usage_suffix}。",
                        level=level,
                    )
                except Exception:
                    pass
            else:
                result = self.clean_video_copywriting_ai_text(
                    extracted_text,
                    rating_context=rating_context,
                )
            if not result:
                raise cfg.AITransientError("模型没有返回内容。")
            if completion_checked_response and is_video_copywriting_ai_incomplete_finish(response_diagnostics):
                finish_reason = response_diagnostics.get("finish_reason") or "unknown"
                finish_details = response_diagnostics.get("finish_details") or ""
                detail_text = f"，详情={finish_details}" if finish_details else ""
                if (
                    task_kind == "video_copywriting_full_generation"
                    and is_video_copywriting_ai_length_limited_finish(response_diagnostics)
                ):
                    warning = (
                        f"模型本次返回达到输出上限（finish_reason={finish_reason}{detail_text}），"
                        "已保留大模型一次返回正文；未使用本地兜底、补写或二次生成。"
                    )
                    try:
                        self.video_copywriting_last_generation_finish_warning = warning
                    except Exception:
                        pass
                    self.append_backend_log(warning, level="WARN")
                    if self.is_video_copywriting_chat_cancelled(task_id):
                        raise RuntimeError("用户已取消当前文案生成。")
                    return result, selected_model
                raise cfg.AITransientError(
                    f"模型返回未完整完成，已阻止输出半截文案：finish_reason={finish_reason}{detail_text}"
                )
            if self.is_video_copywriting_chat_cancelled(task_id):
                raise RuntimeError("用户已取消当前文案生成。")
            return result, selected_model
        except AINoVisibleTextError:
            # Keep the provider's no-visible-text signal intact at the outer
            # candidate boundary as well.  Besides preventing a model switch,
            # this lets the task layer mark the actual request as failed
            # instead of masking it as an ordinary transient error.
            raise
        except Exception as error:
            last_error = error
            if self.is_video_copywriting_chat_cancelled(task_id):
                raise
            if is_account_level_error(error):
                self.append_backend_log(
                    f"文案生成{stage_label}当前 API 账号不可用，已停止生成且不切换模型：{cfg.redact_ai_secret(str(error))[:220]}",
                    level="WARN",
                )
                break
            if not cfg.is_retryable_ai_error(error):
                break
            continue
        finally:
            request_activity_stop.set()
            if request_activity_thread is not None:
                request_activity_thread.join(timeout=0.1)
            if publish_request_activity is not None:
                publish_request_activity("finished")
    raise last_error or RuntimeError("模型没有返回内容。")
