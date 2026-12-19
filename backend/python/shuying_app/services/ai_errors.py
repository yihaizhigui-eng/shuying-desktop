# -*- coding: utf-8 -*-
"""AI error types, redaction, and retry policy."""

from __future__ import annotations

import json
import re


class AITransientError(RuntimeError):
    """Temporary AI/API failure that may succeed on retry."""


class AIPermanentError(RuntimeError):
    """Permanent AI/API failure that should not be retried blindly."""


class AIIncompleteStreamError(AIPermanentError):
    """Visible stream text arrived without an explicit model completion."""

    def __init__(
        self,
        *,
        model: str = "",
        finish_reason: str = "",
        content_chars: int = 0,
    ):
        self.model = str(model or "")
        self.finish_reason = str(finish_reason or "")
        self.content_chars = max(int(content_chars or 0), 0)
        detail = "模型流式响应没有明确结束状态，已阻止半截正文进入正式交付"
        if self.finish_reason:
            detail += f"（finish_reason={self.finish_reason}）"
        if self.content_chars:
            detail += f"（visible_chars={self.content_chars}）"
        super().__init__(detail)


class AINoVisibleTextError(AIPermanentError):
    """A completed model request did not yield any customer-visible text.

    This is deliberately non-retryable.  A provider can bill hidden reasoning
    even when it emits no final text, so an automatic fallback request would
    duplicate a charge without proving that a second request can succeed.
    """

    def __init__(
        self,
        *,
        model: str = "",
        finish_reason: str = "",
        usage: dict | None = None,
        elapsed_seconds: float | None = None,
        event_count: int | None = None,
        event_types: tuple[str, ...] | list[str] | None = None,
        saw_reasoning: bool = False,
        max_tokens: int | None = None,
        block_reason: str = "",
        failure_layer: str = "",
    ):
        self.model = str(model or "")
        self.finish_reason = str(finish_reason or "")
        self.usage = dict(usage) if isinstance(usage, dict) else {}
        self.elapsed_seconds = float(elapsed_seconds) if elapsed_seconds is not None else None
        self.event_count = int(event_count) if event_count is not None else 0
        self.event_types = tuple(str(item) for item in (event_types or ()) if str(item))
        self.saw_reasoning = bool(saw_reasoning)
        self.block_reason = block_reason if block_reason in {
            "SAFETY", "OTHER", "BLOCKLIST", "PROHIBITED_CONTENT", "IMAGE_SAFETY",
        } else ""
        self.failure_layer = failure_layer if failure_layer in {
            "model_input_blocked", "model_output_blocked",
        } else ""
        try:
            self.max_tokens = int(max_tokens) if max_tokens is not None else None
        except (TypeError, ValueError):
            self.max_tokens = None

        detail = "模型未返回可展示正文；请求已停止，未自动重复扣费"
        if self.failure_layer == "model_input_blocked":
            detail = "模型服务拒绝了本次输入，未返回生成结果；系统不会自动重复调用"
        elif self.failure_layer == "model_output_blocked":
            detail = "模型服务的安全策略拒绝了本次输出；未采用被拦截的结果，系统不会自动重复调用"
        if self.block_reason:
            detail += f"（block_reason={self.block_reason}）"
        if self.finish_reason:
            detail += f"（finish_reason={self.finish_reason}）"
        if self.max_tokens is not None:
            detail += f"（max_tokens={self.max_tokens}）"
        if self.elapsed_seconds is not None:
            detail += f"（elapsed={self.elapsed_seconds:.1f}s）"
        if self.event_count:
            detail += f"（sse_events={self.event_count}）"
        if self.event_types:
            detail += f"（event_types={','.join(self.event_types[:6])}）"
        super().__init__(detail)


class AIVisibleTextTimeoutError(AINoVisibleTextError):
    """The model did not begin visible output within the derived safety window."""

    def __init__(self, *, deadline_seconds: float, **kwargs):
        self.deadline_seconds = float(deadline_seconds)
        super().__init__(**kwargs)
        self.args = (
            f"模型在 {self.deadline_seconds:.1f}s 内未开始返回可展示正文；请求已停止，未自动重复扣费"
            + (f"（sse_events={self.event_count}）" if self.event_count else ""),
        )


class AIReasoningBudgetExhaustedError(AINoVisibleTextError):
    """A reasoning model hit its completion ceiling before visible text.

    Only transport-safe metadata is retained.  In particular, hidden model
    reasoning is deliberately never attached to this exception or rendered to
    the customer-facing result.
    """

    def __init__(
        self,
        *,
        model: str = "",
        finish_reason: str = "",
        usage: dict | None = None,
        max_tokens: int | None = None,
    ):
        self.max_tokens = None
        try:
            self.max_tokens = int(max_tokens) if max_tokens is not None else None
        except (TypeError, ValueError):
            self.max_tokens = None
        super().__init__(
            model=model,
            finish_reason=finish_reason,
            usage=usage,
            max_tokens=self.max_tokens,
        )
        completion_tokens = self.usage.get("completion_tokens", self.usage.get("output_tokens"))
        detail = "模型推理额度已耗尽，尚未开始返回可展示正文"
        if self.finish_reason:
            detail += f"（finish_reason={self.finish_reason}）"
        if completion_tokens is not None:
            detail += f"（completion_tokens={completion_tokens}）"
        self.args = (detail,)


def describe_ai_error_chain(error: BaseException) -> list[dict]:
    """Keep diagnostic types/codes/frames, never exception text or request data."""
    network_modules = {
        "socket", "ssl", "http.client", "urllib.request", "urllib.error",
        "shuying_app.services.ai_gateway_transport", "shuying_app.services.tls_context",
    }
    pending = [error]
    seen = set()
    result = []
    while pending and len(result) < 8:
        current = pending.pop(0)
        if not isinstance(current, BaseException) or id(current) in seen:
            continue
        seen.add(id(current))
        item = {"type": type(current).__name__}
        if isinstance(current, AINoVisibleTextError) and current.failure_layer:
            item["failureLayer"] = current.failure_layer
            if current.block_reason:
                item["blockReason"] = current.block_reason
            if current.finish_reason in {
                "SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII",
                "IMAGE_SAFETY", "IMAGE_PROHIBITED_CONTENT",
            }:
                item["finishReason"] = current.finish_reason
        for name in ("errno", "winerror", "code", "status"):
            value = getattr(current, name, None)
            if type(value) is int:
                item[name] = value
        frames = []
        trace = current.__traceback__
        while trace is not None:
            module = trace.tb_frame.f_globals.get("__name__")
            if module in network_modules:
                frames.append({"module": module, "function": trace.tb_frame.f_code.co_name})
            trace = trace.tb_next
        if frames:
            item["networkFrames"] = frames[-8:]
        result.append(item)
        if current.__cause__ is not None:
            pending.append(current.__cause__)
        elif not current.__suppress_context__:
            pending.append(current.__context__)
        # urllib can retain the original socket exception only in `reason`.
        reason = getattr(current, "reason", None)
        if isinstance(reason, BaseException):
            pending.append(reason)
    return result


def redact_ai_secret(text) -> str:
    text = str(text or "")
    # A remote error envelope can echo the submitted multimodal request. Do
    # not let video bytes or transport credentials enter a persisted job,
    # event, bridge log, or customer-facing error message.
    text = re.sub(
        r"(?is)(data:(?:video|audio|image)/[a-z0-9.+-]+;base64,)[A-Za-z0-9+/=\r\n]+",
        r"\1***",
        text,
    )
    text = re.sub(
        r"(?i)(\b(?:authorization|x-api-key|api[-_ ]?key|cookie|set-cookie|token|secret)\b\s*[:=]\s*(?:bearer\s+)?)[^\s,;}]+",
        r"\1***",
        text,
    )
    text = re.sub(
        r'''(?i)(["'](?:data|base64|authorization|x-api-key|api[-_ ]?key|cookie|token|secret)["']\s*:\s*["'])([^"']+)(["'])''',
        r"\1***\3",
        text,
    )
    text = re.sub(r"(sk-[A-Za-z0-9_-]{5})[A-Za-z0-9_-]{8,}", r"\1***", text)
    text = re.sub(
        r"(?<![A-Za-z0-9+/=])[A-Za-z0-9+/]{256,}={0,2}(?![A-Za-z0-9+/=])",
        "***",
        text,
    )
    return text


def extract_ai_error_message(detail) -> str:
    detail = str(detail or "")
    try:
        payload = json.loads(detail)
    except json.JSONDecodeError:
        return redact_ai_secret(detail)

    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            for key in ("message", "code", "type"):
                value = error.get(key)
                if value:
                    return redact_ai_secret(value)
        for key in ("message", "detail", "error"):
            value = payload.get(key)
            if isinstance(value, str) and value:
                return redact_ai_secret(value)
    return redact_ai_secret(detail)


def is_retryable_ai_error(error) -> bool:
    # A model response that spent its budget on hidden reasoning has already
    # reached the provider and must never be replayed as a generic retry.
    # Do not broaden that rule to every HTTP error wrapped as AIPermanentError:
    # the established text classifier still needs to retry rate-limit replies
    # such as "操作过快".
    if isinstance(error, (AINoVisibleTextError, AIIncompleteStreamError)):
        return False
    if isinstance(error, AITransientError):
        return True
    text = str(error or "").lower()
    retry_markers = (
        "连接被服务器断开",
        "connection reset",
        "remote end closed",
        "timed out",
        "timeout",
        "temporarily unavailable",
        "rate limit",
        "usage limit",
        "limit has been reached",
        "too many requests",
        "请求太频繁",
        "请求过于频繁",
        "请求频繁",
        "操作过于频繁",
        "操作过快",
        "访问频繁",
        "empty response",
        "invalid json",
        "expecting value",
        "429",
        "413",
        "payload too large",
        "request entity too large",
        "body too large",
        "request too large",
        "too many images",
        "content length",
        "context length",
        "500",
        "502",
        "503",
        "504",
    )
    return any(marker in text for marker in retry_markers)


def is_ai_auth_unavailable_error(error) -> bool:
    """Return whether an error is the gateway's explicit 503 auth-pool rejection."""

    text = str(error or "").lower()
    if re.search(r"(?<!\d)503(?!\d)", text) is None:
        return False
    return "auth_unavailable" in text or "no auth available" in text


def is_ai_rate_limit_or_empty_response(error) -> bool:
    text = str(error or "").lower()
    markers = (
        "429",
        "rate limit",
        "usage limit",
        "limit has been reached",
        "too many requests",
        "请求太频繁",
        "请求过于频繁",
        "请求频繁",
        "操作过于频繁",
        "操作过快",
        "访问频繁",
        "empty response",
        "invalid json",
        "expecting value",
        "非 json",
        "空内容",
    )
    return any(marker in text for marker in markers)


def get_ai_retry_cooldown_seconds(error, attempt=1) -> float:
    text = str(error or "").lower()
    try:
        attempt = max(1, int(attempt or 1))
    except (TypeError, ValueError):
        attempt = 1
    if any(
        marker in text
        for marker in (
            "429",
            "rate limit",
            "usage limit",
            "limit has been reached",
            "too many requests",
            "请求太频繁",
            "请求过于频繁",
            "请求频繁",
            "操作过于频繁",
            "操作过快",
            "访问频繁",
        )
    ):
        return min(45.0, 12.0 * attempt)
    if any(marker in text for marker in ("empty response", "invalid json", "expecting value", "非 json", "空内容")):
        return min(24.0, 6.0 * attempt)
    return min(8.0, 1.5 * attempt)
