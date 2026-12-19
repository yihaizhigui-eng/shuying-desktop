# -*- coding: utf-8 -*-
"""Provider-neutral reliability primitives for commercial media transfer.

The module is deliberately transport-only: it never selects a model, rewrites
request content, or inspects/modifies evidence.  Callers retain ownership of
the provider request and pass only transport metadata into these helpers.

Protocol references:
- RFC 9110 section 10.2.3 (Retry-After)
- urllib3 Retry (exponential backoff and jitter)
- Google resumable-media (server-confirmed upload offsets)
"""

from __future__ import annotations

import errno
import hashlib
import json
import logging
import math
import random
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from enum import Enum
from typing import Any, Callable, Mapping, TypeVar
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


__all__ = [
    "CancellationToken",
    "ExponentialBackoff",
    "MediaTransferReliabilityError",
    "NativeVideoTransferTarget",
    "ResumeOffsetError",
    "ResumeOffsetMismatchError",
    "RetryCategory",
    "RetryDecision",
    "RetryPolicy",
    "TimeoutBudget",
    "TransferAttempt",
    "TransferCancelledError",
    "TransferTimeoutBudgetExceeded",
    "VideoTransferEligibilityError",
    "build_idempotency_headers",
    "cancellable_sleep",
    "classify_http_status",
    "classify_transfer_error",
    "create_idempotency_key",
    "execute_with_retries",
    "extract_resume_offset",
    "format_safe_log_record",
    "is_retryable_http_status",
    "log_transfer_event",
    "parse_retry_after",
    "redact_transfer_log_value",
    "require_locked_native_video_target",
    "retry_after_from_headers",
    "sanitize_transfer_log_fields",
    "validate_idempotency_key",
    "validate_resume_offset",
]


T = TypeVar("T")


class MediaTransferReliabilityError(RuntimeError):
    """Base class for local transfer-safety failures."""


class TransferCancelledError(MediaTransferReliabilityError):
    """The caller cancelled before the next transfer operation could run."""


class TransferTimeoutBudgetExceeded(TimeoutError, MediaTransferReliabilityError):
    """The end-to-end timeout budget cannot accommodate more transfer work."""


class VideoTransferEligibilityError(MediaTransferReliabilityError, ValueError):
    """The selected target is not eligible for native-video transfer."""


class ResumeOffsetError(MediaTransferReliabilityError, ValueError):
    """A resumable-upload offset is absent, malformed, or outside the object."""


class ResumeOffsetMismatchError(ResumeOffsetError):
    """The provider-confirmed offset differs from the locally expected offset."""

    def __init__(self, expected_offset: int, confirmed_offset: int, total_size: int | None = None):
        self.expected_offset = expected_offset
        self.confirmed_offset = confirmed_offset
        self.total_size = total_size
        suffix = f", total_size={total_size}" if total_size is not None else ""
        super().__init__(
            "resumable upload offset mismatch: "
            f"expected={expected_offset}, confirmed={confirmed_offset}{suffix}"
        )


class RetryCategory(str, Enum):
    RATE_LIMIT = "rate_limit"
    REQUEST_TIMEOUT = "request_timeout"
    SERVER_ERROR = "server_error"
    NETWORK_ERROR = "network_error"
    NON_RETRYABLE = "non_retryable"
    CANCELLED = "cancelled"
    BUDGET_EXHAUSTED = "budget_exhausted"


@dataclass(frozen=True, slots=True)
class NativeVideoTransferTarget:
    """Immutable task-level model lock and its declared video capability.

    ``supports_native_video`` is intentionally tri-state.  Only explicit
    ``True`` is accepted; ``None`` (unknown) and ``False`` (including an
    image-only model) are rejected before any network operation.  Likewise,
    the sole accepted input kind is ``native_video``: ordered/extracted frames
    are never treated as a substitute by this transport layer.
    """

    provider: str
    model: str
    protocol: str
    locked: bool
    supports_native_video: bool | None
    input_kind: str = "native_video"

    def __post_init__(self) -> None:
        for name in ("provider", "model", "protocol", "input_kind"):
            if not str(getattr(self, name) or "").strip():
                raise ValueError(f"{name} must be non-empty")
        if not isinstance(self.locked, bool):
            raise TypeError("locked must be bool")
        if self.supports_native_video is not None and not isinstance(self.supports_native_video, bool):
            raise TypeError("supports_native_video must be bool or None")


def require_locked_native_video_target(target: Any) -> NativeVideoTransferTarget:
    """Fail closed unless the exact locked target accepts native video."""

    if not isinstance(target, NativeVideoTransferTarget):
        raise VideoTransferEligibilityError(
            "native-video transfer requires an explicit NativeVideoTransferTarget"
        )
    if not target.locked:
        raise VideoTransferEligibilityError(
            "visual model must be locked for the task before media transfer"
        )
    if target.supports_native_video is not True:
        raise VideoTransferEligibilityError(
            "locked visual model does not have explicitly confirmed native-video capability"
        )
    if target.input_kind.strip().casefold() != "native_video":
        raise VideoTransferEligibilityError(
            "native-video transfer rejects extracted frames and image-only substitutions"
        )
    return target


@dataclass(frozen=True, slots=True)
class RetryDecision:
    retryable: bool
    category: RetryCategory
    status_code: int | None = None
    retry_after_seconds: float | None = None

    @property
    def should_retry(self) -> bool:
        return self.retryable


@dataclass(frozen=True, slots=True)
class ExponentialBackoff:
    """Truncated exponential backoff with additive random jitter.

    ``retry_number`` is one-based: the wait after the first failed attempt is
    retry number 1.  Jitter is additive and bounded, matching the established
    urllib3/Google guidance while keeping a deterministic ceiling.
    """

    initial_delay_seconds: float = 0.5
    multiplier: float = 2.0
    max_delay_seconds: float = 30.0
    jitter_ratio: float = 0.25

    def __post_init__(self) -> None:
        values = (
            self.initial_delay_seconds,
            self.multiplier,
            self.max_delay_seconds,
            self.jitter_ratio,
        )
        if not all(math.isfinite(float(value)) for value in values):
            raise ValueError("backoff values must be finite")
        if self.initial_delay_seconds < 0:
            raise ValueError("initial_delay_seconds must be non-negative")
        if self.multiplier < 1:
            raise ValueError("multiplier must be at least 1")
        if self.max_delay_seconds < 0:
            raise ValueError("max_delay_seconds must be non-negative")
        if self.jitter_ratio < 0:
            raise ValueError("jitter_ratio must be non-negative")

    def delay_for_retry(
        self,
        retry_number: int,
        *,
        random_value: float | Callable[[], float] | None = None,
    ) -> float:
        if isinstance(retry_number, bool) or int(retry_number) != retry_number or retry_number < 1:
            raise ValueError("retry_number must be a positive integer")
        exponential = self.initial_delay_seconds * (self.multiplier ** (int(retry_number) - 1))
        base_delay = min(self.max_delay_seconds, exponential)
        if base_delay <= 0 or self.jitter_ratio <= 0 or base_delay >= self.max_delay_seconds:
            return float(base_delay)

        sample_source = random.random if random_value is None else random_value
        sample = float(sample_source() if callable(sample_source) else sample_source)
        if not math.isfinite(sample) or not 0 <= sample <= 1:
            raise ValueError("random_value must be between 0 and 1")
        jitter = base_delay * self.jitter_ratio * sample
        return float(min(self.max_delay_seconds, base_delay + jitter))


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    max_attempts: int = 5
    per_attempt_timeout_seconds: float | None = 120.0
    backoff: ExponentialBackoff = field(default_factory=ExponentialBackoff)

    def __post_init__(self) -> None:
        if isinstance(self.max_attempts, bool) or int(self.max_attempts) != self.max_attempts:
            raise ValueError("max_attempts must be an integer")
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if self.per_attempt_timeout_seconds is not None:
            timeout = float(self.per_attempt_timeout_seconds)
            if not math.isfinite(timeout) or timeout <= 0:
                raise ValueError("per_attempt_timeout_seconds must be positive and finite")


class TimeoutBudget:
    """Monotonic end-to-end deadline shared by attempts and retry waits."""

    def __init__(self, total_seconds: float, *, clock: Callable[[], float] = time.monotonic):
        total = float(total_seconds)
        if not math.isfinite(total) or total <= 0:
            raise ValueError("total_seconds must be positive and finite")
        self.total_seconds = total
        self._clock = clock
        self.started_at = float(clock())
        self.deadline = self.started_at + total

    @property
    def elapsed_seconds(self) -> float:
        return max(0.0, float(self._clock()) - self.started_at)

    @property
    def remaining_seconds(self) -> float:
        return max(0.0, self.deadline - float(self._clock()))

    @property
    def expired(self) -> bool:
        return self.remaining_seconds <= 0

    def remaining(self) -> float:
        return self.remaining_seconds

    def raise_if_expired(self, phase: str = "media transfer") -> None:
        if self.expired:
            raise TransferTimeoutBudgetExceeded(f"timeout budget exhausted during {phase}")

    def timeout_for(self, maximum_seconds: float | None = None) -> float:
        self.raise_if_expired()
        remaining = self.remaining_seconds
        if maximum_seconds is None:
            return remaining
        maximum = float(maximum_seconds)
        if not math.isfinite(maximum) or maximum <= 0:
            raise ValueError("maximum_seconds must be positive and finite")
        return min(remaining, maximum)


class CancellationToken:
    """Thread-safe cooperative cancellation for requests and retry waits."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def is_cancelled(self) -> bool:
        return self.cancelled

    def raise_if_cancelled(self) -> None:
        if self.cancelled:
            raise TransferCancelledError("media transfer cancelled")

    def wait(self, timeout_seconds: float) -> bool:
        return self._event.wait(max(0.0, float(timeout_seconds)))


def _cancellation_requested(cancellation: Any) -> bool:
    if cancellation is None:
        return False
    try:
        if isinstance(cancellation, CancellationToken):
            return cancellation.cancelled
        if callable(cancellation):
            return bool(cancellation())
        is_set = getattr(cancellation, "is_set", None)
        if callable(is_set):
            return bool(is_set())
        value = getattr(cancellation, "cancelled", False)
        return bool(value() if callable(value) else value)
    except Exception:
        return False


def _raise_if_cancelled(cancellation: Any) -> None:
    if _cancellation_requested(cancellation):
        raise TransferCancelledError("media transfer cancelled")


def cancellable_sleep(
    delay_seconds: float,
    *,
    cancellation: Any = None,
    timeout_budget: TimeoutBudget | None = None,
    sleep: Callable[[float], None] = time.sleep,
    poll_interval_seconds: float = 0.25,
) -> None:
    """Sleep cooperatively so cancellation and the global deadline stay live."""

    delay = float(delay_seconds)
    poll = float(poll_interval_seconds)
    if not math.isfinite(delay) or delay < 0:
        raise ValueError("delay_seconds must be non-negative and finite")
    if not math.isfinite(poll) or poll <= 0:
        raise ValueError("poll_interval_seconds must be positive and finite")

    _raise_if_cancelled(cancellation)
    if timeout_budget is not None:
        timeout_budget.raise_if_expired("retry wait")

    remaining_delay = delay
    while remaining_delay > 0:
        _raise_if_cancelled(cancellation)
        available = timeout_budget.remaining_seconds if timeout_budget is not None else remaining_delay
        if available <= 0:
            raise TransferTimeoutBudgetExceeded("timeout budget exhausted during retry wait")
        step = min(remaining_delay, poll, available)
        if isinstance(cancellation, CancellationToken) and sleep is time.sleep:
            if cancellation.wait(step):
                raise TransferCancelledError("media transfer cancelled during retry wait")
        else:
            sleep(step)
        remaining_delay = max(0.0, remaining_delay - step)
        if timeout_budget is not None and timeout_budget.expired and remaining_delay > 0:
            raise TransferTimeoutBudgetExceeded("timeout budget exhausted during retry wait")

    _raise_if_cancelled(cancellation)


def _coerce_status_code(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        code = int(value)
    except (TypeError, ValueError):
        return None
    return code if 100 <= code <= 599 else None


def _header_value(headers: Any, name: str) -> Any:
    if headers is None:
        return None
    getter = getattr(headers, "get", None)
    if callable(getter):
        direct = getter(name)
        if direct is not None:
            return direct
    items = getattr(headers, "items", None)
    if callable(items):
        for key, value in items():
            if str(key).casefold() == name.casefold():
                return value
    return None


def parse_retry_after(value: Any, *, now: datetime | float | None = None) -> float | None:
    """Parse Retry-After delay-seconds or an RFC HTTP-date.

    Invalid values return ``None``.  A past HTTP-date returns zero, allowing an
    immediate policy-controlled retry without ignoring the server header.
    """

    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        seconds = float(value)
        return seconds if math.isfinite(seconds) and seconds >= 0 else None

    text = str(value).strip()
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        seconds = float(text)
        return seconds if math.isfinite(seconds) else None

    try:
        retry_at = parsedate_to_datetime(text)
    except (TypeError, ValueError, OverflowError):
        return None
    if retry_at is None:
        return None
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=timezone.utc)

    if isinstance(now, datetime):
        current = now
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
    elif now is None:
        current = datetime.now(timezone.utc)
    else:
        try:
            current = datetime.fromtimestamp(float(now), tz=timezone.utc)
        except (TypeError, ValueError, OverflowError):
            return None
    return max(0.0, (retry_at.astimezone(timezone.utc) - current.astimezone(timezone.utc)).total_seconds())


def retry_after_from_headers(headers: Any, *, now: datetime | float | None = None) -> float | None:
    return parse_retry_after(_header_value(headers, "Retry-After"), now=now)


def is_retryable_http_status(status_code: Any) -> bool:
    code = _coerce_status_code(status_code)
    return bool(code in {408, 429} or (code is not None and 500 <= code <= 599))


def classify_http_status(
    status_code: Any,
    *,
    headers: Any = None,
    now: datetime | float | None = None,
) -> RetryDecision:
    code = _coerce_status_code(status_code)
    retry_after = retry_after_from_headers(headers, now=now)
    if code == 429:
        return RetryDecision(True, RetryCategory.RATE_LIMIT, code, retry_after)
    if code == 408:
        return RetryDecision(True, RetryCategory.REQUEST_TIMEOUT, code, retry_after)
    if code is not None and 500 <= code <= 599:
        return RetryDecision(True, RetryCategory.SERVER_ERROR, code, retry_after)
    return RetryDecision(False, RetryCategory.NON_RETRYABLE, code, retry_after)


_TRANSIENT_ERRNOS = {
    errno.ECONNABORTED,
    errno.ECONNREFUSED,
    errno.ECONNRESET,
    errno.EHOSTUNREACH,
    errno.ENETDOWN,
    errno.ENETUNREACH,
    errno.ENETRESET,
    errno.EPIPE,
    errno.ETIMEDOUT,
}
_TRANSIENT_EXCEPTION_NAMES = {
    "connecterror",
    "connecttimeout",
    "networkerror",
    "pooltimeout",
    "readtimeout",
    "remoteprotocolerror",
    "writetimeout",
}


def _error_status_and_headers(error: BaseException) -> tuple[int | None, Any]:
    response = getattr(error, "response", None)
    for source in (response, error):
        if source is None:
            continue
        for attribute in ("status_code", "status", "code"):
            code = _coerce_status_code(getattr(source, attribute, None))
            if code is not None:
                headers = getattr(source, "headers", None) or getattr(error, "headers", None)
                return code, headers
    return None, getattr(error, "headers", None)


def classify_transfer_error(
    error: BaseException,
    *,
    now: datetime | float | None = None,
) -> RetryDecision:
    if isinstance(error, TransferCancelledError):
        return RetryDecision(False, RetryCategory.CANCELLED)
    if isinstance(error, TransferTimeoutBudgetExceeded):
        return RetryDecision(False, RetryCategory.BUDGET_EXHAUSTED)

    status_code, headers = _error_status_and_headers(error)
    if status_code is not None:
        return classify_http_status(status_code, headers=headers, now=now)

    if isinstance(error, (TimeoutError, ConnectionError)):
        return RetryDecision(True, RetryCategory.NETWORK_ERROR)
    if isinstance(error, OSError) and getattr(error, "errno", None) in _TRANSIENT_ERRNOS:
        return RetryDecision(True, RetryCategory.NETWORK_ERROR)
    if error.__class__.__name__.casefold() in _TRANSIENT_EXCEPTION_NAMES:
        return RetryDecision(True, RetryCategory.NETWORK_ERROR)
    return RetryDecision(False, RetryCategory.NON_RETRYABLE)


_IDEMPOTENCY_KEY_RE = re.compile(r"^[\x21-\x7e]{1,255}$")


def validate_idempotency_key(value: Any) -> str:
    key = str(value or "")
    if not _IDEMPOTENCY_KEY_RE.fullmatch(key) or "\r" in key or "\n" in key:
        raise ValueError("idempotency key must be 1-255 visible ASCII characters")
    return key


def create_idempotency_key(
    operation_id: Any = None,
    *,
    scope: str = "media-transfer",
    payload_digest: str = "",
) -> str:
    """Create one key per logical operation, stable across all retries.

    Supplying ``operation_id`` derives a deterministic key without exposing the
    identifier.  Without it, a random UUID key is generated once by the caller
    or :func:`execute_with_retries`.
    """

    if operation_id is None or str(operation_id) == "":
        return f"sy-v1-{uuid.uuid4().hex}"
    material = "\0".join((str(scope), str(operation_id), str(payload_digest))).encode("utf-8")
    digest = hashlib.sha256(material).hexdigest()
    return f"sy-v1-{digest}"


def build_idempotency_headers(
    idempotency_key: Any,
    headers: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    key = validate_idempotency_key(idempotency_key)
    result = dict(headers or {})
    existing_name = next((name for name in result if str(name).casefold() == "idempotency-key"), None)
    if existing_name is not None:
        existing = validate_idempotency_key(result[existing_name])
        if existing != key:
            raise ValueError("conflicting Idempotency-Key header")
        return result
    result["Idempotency-Key"] = key
    return result


def _coerce_offset(value: Any, *, field_name: str) -> int:
    if isinstance(value, bool):
        raise ResumeOffsetError(f"{field_name} must be a non-negative integer")
    if isinstance(value, str):
        value = value.strip()
        if not re.fullmatch(r"\d+", value):
            raise ResumeOffsetError(f"{field_name} must be a non-negative integer")
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise ResumeOffsetError(f"{field_name} must be a non-negative integer") from error
    if number < 0 or (isinstance(value, float) and number != value):
        raise ResumeOffsetError(f"{field_name} must be a non-negative integer")
    return number


def extract_resume_offset(headers: Any, *, default: int | None = None) -> int:
    """Extract the next byte offset from common resumable-upload headers.

    Supported direct headers are ``Upload-Offset`` and Google's
    ``X-Goog-Upload-Size-Received``/``X-Goog-Upload-Offset``.  A standard
    ``Range: bytes=0-N`` acknowledgement is interpreted as ``N + 1``.
    Conflicting acknowledgements are rejected instead of guessing.
    """

    candidates: list[int] = []
    for name in ("Upload-Offset", "X-Goog-Upload-Size-Received", "X-Goog-Upload-Offset"):
        raw = _header_value(headers, name)
        if raw is not None:
            candidates.append(_coerce_offset(raw, field_name=name))

    range_value = _header_value(headers, "Range")
    if range_value is not None:
        match = re.fullmatch(r"\s*bytes\s*=\s*(\d+)\s*-\s*(\d+)\s*", str(range_value), re.IGNORECASE)
        if not match:
            raise ResumeOffsetError("Range acknowledgement is malformed")
        start, end = int(match.group(1)), int(match.group(2))
        if start != 0 or end < start:
            raise ResumeOffsetError("Range acknowledgement must describe bytes from offset zero")
        candidates.append(end + 1)

    if not candidates:
        if default is None:
            raise ResumeOffsetError("provider did not confirm a resumable upload offset")
        return _coerce_offset(default, field_name="default offset")
    if len(set(candidates)) != 1:
        raise ResumeOffsetError("provider returned conflicting resumable upload offsets")
    return candidates[0]


def validate_resume_offset(
    expected_offset: Any,
    confirmed_offset: Any,
    *,
    total_size: Any = None,
) -> int:
    """Require exact agreement before reading/sending the next media chunk."""

    expected = _coerce_offset(expected_offset, field_name="expected offset")
    confirmed = _coerce_offset(confirmed_offset, field_name="confirmed offset")
    total = None if total_size is None else _coerce_offset(total_size, field_name="total size")
    if total is not None and (expected > total or confirmed > total):
        raise ResumeOffsetError("resumable upload offset exceeds total media size")
    if expected != confirmed:
        raise ResumeOffsetMismatchError(expected, confirmed, total)
    return confirmed


_SENSITIVE_KEY_PARTS = (
    "authorization",
    "credential",
    "cookie",
    "idempotencykey",
    "password",
    "privatekey",
    "proxyauthorization",
    "refreshtoken",
    "secret",
    "signature",
    "xapikey",
    "accesstoken",
    "apikey",
)
_PAYLOAD_KEYS = {
    "audio",
    "audiobytes",
    "body",
    "evidence",
    "framebytes",
    "frames",
    "media",
    "mediabytes",
    "content",
    "payload",
    "rawcontent",
    "requestbody",
    "requestpayload",
    "responsebody",
    "video",
    "videobytes",
    "videopayload",
}
_SENSITIVE_QUERY_KEYS = {
    "access_token",
    "api_key",
    "apikey",
    "authorization",
    "credential",
    "key",
    "password",
    "refresh_token",
    "secret",
    "sig",
    "signature",
    "token",
    "x-amz-credential",
    "x-amz-signature",
    "x-goog-credential",
    "x-goog-signature",
}
_URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)


def _normalized_log_key(key: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(key or "").casefold())


def _redact_url(url: str) -> str:
    trailing = ""
    while url and url[-1] in ").,;]}":
        trailing = url[-1] + trailing
        url = url[:-1]
    try:
        parts = urlsplit(url)
        hostname = parts.hostname or ""
        if ":" in hostname and not hostname.startswith("["):
            hostname = f"[{hostname}]"
        netloc = hostname
        if parts.port is not None:
            netloc += f":{parts.port}"
        query = []
        for key, value in parse_qsl(parts.query, keep_blank_values=True):
            safe_value = "<redacted>" if key.casefold() in _SENSITIVE_QUERY_KEYS else value
            query.append((key, safe_value))
        safe = urlunsplit((parts.scheme, netloc, parts.path, urlencode(query), parts.fragment))
        return safe + trailing
    except (TypeError, ValueError):
        return "<redacted-url>" + trailing


def _redact_string(value: str) -> str:
    text = value
    text = re.sub(r"(?i)\b(Bearer|Basic)\s+[^\s,;]+", r"\1 <redacted>", text)
    text = re.sub(r"\bsk-[A-Za-z0-9_-]{6,}\b", "sk-<redacted>", text)
    text = re.sub(
        r"(?i)([?&](?:access_token|api_key|apikey|authorization|credential|key|password|refresh_token|secret|sig|signature|token|x-amz-credential|x-amz-signature|x-goog-credential|x-goog-signature)=)[^&\s]+",
        r"\1<redacted>",
        text,
    )
    text = _URL_RE.sub(lambda match: _redact_url(match.group(0)), text)
    return text


def redact_transfer_log_value(value: Any, *, key: Any = "", _depth: int = 0) -> Any:
    """Return a redacted copy suitable for logs; never mutate caller data."""

    normalized_key = _normalized_log_key(key)
    if any(part in normalized_key for part in _SENSITIVE_KEY_PARTS):
        return "<redacted>"
    if normalized_key in _PAYLOAD_KEYS:
        if isinstance(value, (bytes, bytearray, memoryview)):
            return f"<redacted-bytes:{len(value)}>"
        return "<redacted-payload>"
    if _depth >= 8:
        return "<redacted-depth-limit>"
    if isinstance(value, Mapping):
        return {
            str(item_key): redact_transfer_log_value(item_value, key=item_key, _depth=_depth + 1)
            for item_key, item_value in value.items()
        }
    if isinstance(value, (list, tuple, set, frozenset)):
        return [redact_transfer_log_value(item, _depth=_depth + 1) for item in value]
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"<bytes:{len(value)}>"
    if isinstance(value, BaseException):
        return _redact_string(str(value))
    if isinstance(value, str):
        return _redact_string(value)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return _redact_string(str(value))


def sanitize_transfer_log_fields(fields: Mapping[str, Any] | None) -> dict[str, Any]:
    if not fields:
        return {}
    return {
        str(key): redact_transfer_log_value(value, key=key)
        for key, value in fields.items()
    }


def format_safe_log_record(event: str, fields: Mapping[str, Any] | None = None) -> str:
    record = {"event": redact_transfer_log_value(str(event or "media_transfer"))}
    record.update(sanitize_transfer_log_fields(fields))
    return json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def log_transfer_event(
    logger: logging.Logger,
    event: str,
    *,
    level: int = logging.INFO,
    fields: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    safe_fields = sanitize_transfer_log_fields(fields)
    record = {"event": redact_transfer_log_value(str(event or "media_transfer")), **safe_fields}
    logger.log(level, "%s", json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return record


@dataclass(frozen=True, slots=True)
class TransferAttempt:
    number: int
    max_attempts: int
    idempotency_key: str
    timeout_seconds: float | None
    target: NativeVideoTransferTarget

    @property
    def request_headers(self) -> dict[str, str]:
        return {"Idempotency-Key": self.idempotency_key}


def _coerce_timeout_budget(
    timeout_budget: TimeoutBudget | float | None,
    *,
    clock: Callable[[], float],
) -> TimeoutBudget | None:
    if timeout_budget is None or isinstance(timeout_budget, TimeoutBudget):
        return timeout_budget
    return TimeoutBudget(float(timeout_budget), clock=clock)


def execute_with_retries(
    operation: Callable[[TransferAttempt], T],
    *,
    target: NativeVideoTransferTarget,
    policy: RetryPolicy | None = None,
    idempotency_key: str | None = None,
    operation_id: Any = None,
    timeout_budget: TimeoutBudget | float | None = None,
    cancellation: Any = None,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    random_value: float | Callable[[], float] | None = None,
    logger: logging.Logger | None = None,
    log_fields: Mapping[str, Any] | None = None,
) -> T:
    """Execute one logical transfer operation with bounded, safe retries.

    The same locked model target and idempotency key are supplied to every
    attempt.  The callable owns the HTTP request and must apply
    ``attempt.request_headers`` and ``attempt.timeout_seconds``.  Only
    explicitly retryable transport failures are replayed; this function has no
    model, protocol, frame-extraction, or evidence fallback behavior.
    """

    if not callable(operation):
        raise TypeError("operation must be callable")
    locked_target = require_locked_native_video_target(target)
    retry_policy = policy or RetryPolicy()
    budget = _coerce_timeout_budget(timeout_budget, clock=clock)
    stable_key = validate_idempotency_key(
        idempotency_key if idempotency_key is not None else create_idempotency_key(operation_id)
    )
    base_log_fields = dict(log_fields or {})

    for attempt_number in range(1, retry_policy.max_attempts + 1):
        _raise_if_cancelled(cancellation)
        if budget is not None:
            budget.raise_if_expired("media transfer")
            attempt_timeout = budget.timeout_for(retry_policy.per_attempt_timeout_seconds)
        else:
            attempt_timeout = retry_policy.per_attempt_timeout_seconds

        attempt = TransferAttempt(
            number=attempt_number,
            max_attempts=retry_policy.max_attempts,
            idempotency_key=stable_key,
            timeout_seconds=attempt_timeout,
            target=locked_target,
        )
        if logger is not None:
            log_transfer_event(
                logger,
                "media_transfer_attempt",
                fields={
                    **base_log_fields,
                    "attempt": attempt_number,
                    "max_attempts": retry_policy.max_attempts,
                    "timeout_seconds": attempt_timeout,
                    "idempotency_key": stable_key,
                },
            )

        try:
            return operation(attempt)
        except (TransferCancelledError, TransferTimeoutBudgetExceeded):
            raise
        except Exception as error:
            if _cancellation_requested(cancellation):
                raise TransferCancelledError("media transfer cancelled") from error
            decision = classify_transfer_error(error)
            exhausted = attempt_number >= retry_policy.max_attempts
            if logger is not None:
                log_transfer_event(
                    logger,
                    "media_transfer_failure",
                    level=logging.WARNING,
                    fields={
                        **base_log_fields,
                        "attempt": attempt_number,
                        "status_code": decision.status_code,
                        "retry_category": decision.category.value,
                        "retryable": decision.retryable and not exhausted,
                        "error": error,
                    },
                )
            if not decision.retryable or exhausted:
                raise

            retry_number = attempt_number
            delay = retry_policy.backoff.delay_for_retry(
                retry_number,
                random_value=random_value,
            )
            if decision.retry_after_seconds is not None:
                delay = max(delay, decision.retry_after_seconds)

            if budget is not None and delay >= budget.remaining_seconds:
                raise TransferTimeoutBudgetExceeded(
                    "timeout budget cannot accommodate the required retry delay"
                ) from error
            if logger is not None:
                log_transfer_event(
                    logger,
                    "media_transfer_retry_scheduled",
                    fields={
                        **base_log_fields,
                        "attempt": attempt_number,
                        "next_attempt": attempt_number + 1,
                        "delay_seconds": delay,
                        "retry_category": decision.category.value,
                        "retry_after_seconds": decision.retry_after_seconds,
                        "idempotency_key": stable_key,
                    },
                )
            cancellable_sleep(
                delay,
                cancellation=cancellation,
                timeout_budget=budget,
                sleep=sleep,
            )

    raise AssertionError("unreachable retry state")
