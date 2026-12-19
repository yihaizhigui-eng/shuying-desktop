# -*- coding: utf-8 -*-
"""Shared verified TLS context for application HTTPS requests."""

from __future__ import annotations

import ssl
import sys
import time
import errno
import urllib.parse
import urllib.error
import urllib.request
from functools import lru_cache
from pathlib import Path
from collections.abc import Callable, Sequence


def _bundled_ca_file() -> str:
    module_path = Path(__file__).resolve()
    project_root = module_path.parents[2] if len(module_path.parents) > 2 else module_path.parent
    roots = [
        Path(getattr(sys, "_MEIPASS", "") or project_root),
        Path(sys.executable).resolve().parent,
        project_root,
        Path.cwd(),
    ]
    seen = set()
    for root in roots:
        for candidate in (
            root / "runtime_local" / "deps" / "vendor" / "certifi" / "cacert.pem",
            root / "vendor" / "certifi" / "cacert.pem",
            root / "_internal" / "runtime_local" / "deps" / "vendor" / "certifi" / "cacert.pem",
            root / "_internal" / "vendor" / "certifi" / "cacert.pem",
        ):
            try:
                candidate = candidate.resolve()
            except OSError:
                continue
            key = str(candidate).casefold()
            if key in seen:
                continue
            seen.add(key)
            try:
                if candidate.is_file():
                    return str(candidate)
            except OSError:
                continue

    try:
        import certifi
    except ImportError:
        return ""
    try:
        path = Path(certifi.where()).resolve()
    except (OSError, RuntimeError, TypeError, ValueError):
        return ""
    try:
        return str(path) if path.is_file() else ""
    except OSError:
        return ""


@lru_cache(maxsize=1)
def get_https_context() -> ssl.SSLContext:
    """Return one verified context using bundled and operating-system roots."""
    ca_file = _bundled_ca_file()
    if not ca_file:
        return ssl.create_default_context()

    try:
        context = ssl.create_default_context(cafile=ca_file)
    except (OSError, ssl.SSLError):
        return ssl.create_default_context()

    # Keep locally managed Windows roots as an addition to certifi. This
    # preserves compatibility with correctly configured enterprise proxies,
    # while the bundled Mozilla roots cover old or damaged system stores.
    try:
        context.load_default_certs(ssl.Purpose.SERVER_AUTH)
    except (OSError, ssl.SSLError):
        pass
    return context


class _ValidatedRedirectHandler(urllib.request.HTTPRedirectHandler):
    def __init__(self, validator):
        super().__init__()
        self._validator = validator

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._validator(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_verified_url(request, *, timeout=None, redirect_url_validator=None):
    """Open a verified URL and optionally validate every redirect target."""

    if callable(redirect_url_validator):
        opener = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=get_https_context()),
            _ValidatedRedirectHandler(redirect_url_validator),
        )
        return opener.open(request, timeout=timeout)
    return urllib.request.urlopen(
        request,
        timeout=timeout,
        context=get_https_context(),
    )


def read_http_error_body(error: urllib.error.HTTPError, limit: int | None = None) -> bytes:
    """Read and deterministically close an ``HTTPError`` response body."""

    with error:
        return error.read() if limit is None else error.read(max(0, int(limit)))


def is_transient_network_error(error) -> bool:
    """Return whether a failed HTTPS operation is safe to repeat.

    Only transport interruptions and explicitly retryable HTTP responses are
    accepted.  Certificate failures, HTTP 4xx responses (apart from 408/429),
    and parsing/application errors stay non-retryable and reach the caller.
    The exception chain is walked because ``urllib`` commonly wraps socket
    timeouts inside ``URLError.reason``.
    """

    pending = [error]
    seen = set()
    while pending:
        current = pending.pop(0)
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        if is_certificate_verification_error(current):
            return False

        if isinstance(current, urllib.error.HTTPError):
            status = int(getattr(current, "code", 0) or 0)
            if status in {408, 429} or 500 <= status <= 599:
                return True
            return False

        if isinstance(current, (TimeoutError, ConnectionError)):
            return True
        if isinstance(current, OSError):
            transient_errnos = {
                errno.ECONNABORTED,
                errno.ECONNREFUSED,
                errno.ECONNRESET,
                errno.EHOSTUNREACH,
                errno.ENETDOWN,
                errno.ENETRESET,
                errno.ENETUNREACH,
                errno.EPIPE,
                errno.ETIMEDOUT,
            }
            if getattr(current, "errno", None) in transient_errnos:
                return True
        if isinstance(current, ssl.SSLError):
            text = str(current).lower()
            if any(marker in text for marker in ("eof", "timed out", "timeout", "reset", "broken pipe")):
                return True

        for candidate in (
            getattr(current, "reason", None),
            getattr(current, "__cause__", None),
            getattr(current, "__context__", None),
        ):
            if candidate is not None:
                pending.append(candidate)
    return False


def run_with_network_retries(
    operation: Callable[[], object],
    *,
    max_attempts: int = 3,
    retry_delays: Sequence[float] = (0.8, 1.6),
    sleep: Callable[[float], None] = time.sleep,
):
    """Run one idempotent network operation with bounded transport retries.

    The operation is retried only for :func:`is_transient_network_error`
    failures.  Once the attempts are exhausted, the last original exception is
    raised so the caller still gets a truthful failure and no synthetic result.
    """

    if isinstance(max_attempts, bool) or int(max_attempts) != max_attempts or max_attempts < 1:
        raise ValueError("max_attempts must be a positive integer")
    delays = tuple(float(delay) for delay in retry_delays)
    if any(delay < 0 for delay in delays):
        raise ValueError("retry_delays must be non-negative")

    attempts = int(max_attempts)
    for attempt in range(attempts):
        try:
            return operation()
        except Exception as error:
            if attempt + 1 >= attempts or not is_transient_network_error(error):
                raise
            delay_index = min(attempt, len(delays) - 1)
            if delay_index >= 0:
                sleep(delays[delay_index])
    raise AssertionError("unreachable network retry state")


def is_certificate_verification_error(error) -> bool:
    """Recognize certificate failures through urllib and exception chains."""
    pending = [error]
    seen = set()
    while pending:
        current = pending.pop(0)
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, ssl.SSLCertVerificationError):
            return True
        if isinstance(current, ssl.SSLError):
            text = str(current).lower()
            if "certificate_verify_failed" in text or "certificate verify failed" in text:
                return True
        for candidate in (
            getattr(current, "reason", None),
            getattr(current, "__cause__", None),
            getattr(current, "__context__", None),
        ):
            if candidate is not None:
                pending.append(candidate)
    return False


def build_certificate_verification_message(endpoint="", error=None) -> str:
    """Return a safe, actionable message for a failed TLS trust chain."""
    host = urllib.parse.urlparse(str(endpoint or "")).hostname or "当前接口"
    detail = ""
    reason = getattr(error, "reason", error)
    if isinstance(reason, ssl.SSLCertVerificationError):
        detail = str(getattr(reason, "verify_message", "") or "").strip()
    suffix = f"（{detail}）" if detail else ""
    return (
        f"HTTPS 证书校验失败：{host} 的可信证书链无法建立{suffix}。"
        "请同步系统时间，检查代理、VPN 或杀毒软件的 HTTPS 扫描，并更新 Windows 根证书；"
        "仍失败请安装最新版述影客户端。"
    )
