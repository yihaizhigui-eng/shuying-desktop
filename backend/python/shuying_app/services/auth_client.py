# -*- coding: utf-8 -*-
"""Authorization server client."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from shuying_app.services.tls_context import (
    build_certificate_verification_message,
    is_certificate_verification_error,
    open_verified_url,
    read_http_error_body,
)


class AuthServerError(Exception):
    pass


AUTH_INVALID_CREDENTIALS_CODE = "invalid_credentials"
AUTH_SESSION_REJECTED_CODE = "auth_session_rejected"
AUTH_SERVER_UNAVAILABLE_CODE = "auth_server_unavailable"


def normalize_auth_path(path) -> str:
    """Normalize an endpoint path before applying auth-specific semantics."""
    value = str(path or "").strip().split("?", 1)[0].split("#", 1)[0]
    if not value:
        return ""
    return "/" + value.lstrip("/").rstrip("/")


def auth_http_status_code(error) -> int:
    """Read an HTTP status from urllib errors without losing the original error."""
    values = [
        getattr(error, "status_code", 0),
        getattr(error, "code", 0),
    ]
    if isinstance(error, dict):
        values.extend((error.get("status_code"), error.get("statusCode"), error.get("http_status")))
    for value in values:
        try:
            code = int(value or 0)
        except (TypeError, ValueError):
            continue
        if code > 0:
            return code
    match = re.search(r"\b([45]\d{2})\b", str(error or ""))
    return int(match.group(1)) if match else 0


def auth_error_code(error, path=None, token=None, status_code=None) -> str:
    """Return the auth meaning without guessing from a translated message.

    A 401/403 from the login endpoint means the submitted credentials were
    rejected.  The same response from a protected endpoint means the bearer
    session is no longer accepted.  Keeping this distinction here prevents
    callers from having to infer it from user-facing text.
    """
    if isinstance(error, dict):
        explicit_values = (
            error.get("auth_code"),
            error.get("semantic_code"),
            error.get("error_code"),
            error.get("code"),
        )
        error_path = error.get("path") or error.get("endpoint")
        error_text = error.get("message") or error.get("error") or error.get("detail") or ""
    else:
        explicit_values = (
            getattr(error, "auth_code", None),
            getattr(error, "semantic_code", None),
            getattr(error, "error_code", None),
            getattr(error, "code", None),
        )
        error_path = getattr(error, "path", None) or getattr(error, "endpoint", None)
        error_text = str(error or "")
    for value in explicit_values:
        normalized = str(value or "").strip().lower()
        if normalized in {
            AUTH_INVALID_CREDENTIALS_CODE,
            AUTH_SESSION_REJECTED_CODE,
            AUTH_SERVER_UNAVAILABLE_CODE,
        }:
            return normalized

    request_path = normalize_auth_path(path or error_path)
    status = auth_http_status_code(error) if status_code is None else int(status_code or 0)
    if status in {502, 503, 504}:
        return AUTH_SERVER_UNAVAILABLE_CODE
    if status in {401, 403}:
        return (
            AUTH_INVALID_CREDENTIALS_CODE
            if request_path == "/auth/login"
            else AUTH_SESSION_REJECTED_CODE
        )

    lower_text = str(error_text or "").lower()
    # Some auth servers return a credential error as 400/422 or plain text
    # instead of using HTTP 401.  Keep that meaning at the request boundary;
    # protected endpoints still use the session meaning below.
    if request_path == "/auth/login" and any(
        marker in lower_text
        for marker in (
            "invalid credentials",
            "incorrect password",
            "wrong password",
            "invalid username",
            "账号或密码不正确",
            "账号或密码错误",
            "邮箱或密码不正确",
            "邮箱或密码错误",
            "密码不正确",
            "密码错误",
        )
    ):
        return AUTH_INVALID_CREDENTIALS_CODE
    if any(
        marker in lower_text
        for marker in (
            "not authenticated",
            "unauthorized",
            "authentication credentials",
            "credentials were not provided",
            "缺少登录凭证",
            "未提供登录凭证",
            "登录凭证无效",
            "登录凭证已过期",
            "登录凭证已失效",
            "登录状态已失效",
            "session expired",
            "invalid token",
        )
    ):
        return (
            AUTH_INVALID_CREDENTIALS_CODE
            if request_path == "/auth/login"
            else AUTH_SESSION_REJECTED_CODE
        )
    return ""


def load_auth_server_url(default_url, config_path=None, bundled_config_path=None) -> str:
    env_url = os.environ.get("SHUYING_AUTH_SERVER_URL", "").strip()
    if env_url:
        return env_url.rstrip("/")
    config_paths = []
    if config_path:
        config_paths.append(Path(config_path))
    if bundled_config_path:
        bundled = Path(bundled_config_path)
        if bundled not in config_paths:
            config_paths.append(bundled)
    for path in config_paths:
        if not path.exists():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                url = str(payload.get("server_url") or payload.get("auth_server_url") or "").strip()
                if url:
                    return url.rstrip("/")
        except (OSError, json.JSONDecodeError):
            pass
    return str(default_url or "").rstrip("/")


def format_auth_server_error_message(error, path=None, token=None, status_code=None) -> str:
    text = str(error or "").strip() or "授权服务器请求失败。"
    http_status = auth_http_status_code(error) if status_code is None else int(status_code or 0)
    if http_status in {502, 503, 504}:
        return "登录服务暂时不可用，服务器没有正常回应，请稍后再试。"
    semantic_code = auth_error_code(error, path=path, token=token, status_code=http_status)
    if semantic_code == AUTH_SESSION_REJECTED_CODE:
        return "登录状态已失效，请重新登录。"
    if semantic_code == AUTH_INVALID_CREDENTIALS_CODE:
        return "账号或密码不正确，请重新输入。"
    if "邮箱验证码服务还没有配置发信邮箱" in text or "没有配置发信邮箱" in text:
        return "验证码暂时发不出去，请联系管理员处理。"
    lower_text = text.lower()
    min_length_match = re.search(r"at least\s+(\d+)\s+characters?", lower_text)
    if "string should have at least" in lower_text and min_length_match:
        return f"激活码至少需要 {min_length_match.group(1)} 位，请检查是否复制完整。"
    if "string should have at least" in lower_text:
        return "激活码长度不够，请检查是否复制完整。"
    max_length_match = re.search(r"at most\s+(\d+)\s+characters?", lower_text)
    if "string should have at most" in lower_text and max_length_match:
        return f"激活码最多 {max_length_match.group(1)} 位，请检查后重新输入。"
    if "field required" in lower_text:
        return "信息没有填写完整，请补全后再提交。"
    if "input should be a valid string" in lower_text:
        return "输入内容格式不正确，请检查后重新输入。"
    if "activation" in lower_text and ("not found" in lower_text or "invalid" in lower_text):
        return "激活码不存在或格式不正确，请检查后重新输入。"
    if "already used" in lower_text or "has been used" in lower_text:
        return "这个激活码已经使用过，请更换新的激活码。"
    if (
        "winerror 10061" in lower_text
        or "connection refused" in lower_text
        or "actively refused" in lower_text
        or "目标计算机积极拒绝" in text
        or "目标计算机拒绝" in text
    ):
        return "暂时无法连接登录服务，请检查网络后重试。"
    if (
        "winerror 10054" in lower_text
        or "connection reset" in lower_text
        or "forcibly closed" in lower_text
        or "remote end closed connection without response" in lower_text
        or "远程主机强迫关闭" in text
    ):
        return "登录服务连接被中断，请稍后重新登录。"
    if (
        "timed out" in lower_text
        or "timeout" in lower_text
        or "超时" in text
        or "name or service not known" in lower_text
        or "getaddrinfo failed" in lower_text
    ):
        return "登录服务响应超时，请检查网络后重试。"
    return text


def read_auth_error_message(error, path=None, token=None) -> str:
    response = getattr(error, "fp", None)
    if response is None:
        return format_auth_server_error_message(error or "授权服务器请求失败。", path=path, token=token)
    try:
        raw = read_http_error_body(error).decode("utf-8", errors="replace")
    except Exception:
        return format_auth_server_error_message(error or "授权服务器请求失败。", path=path, token=token)
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return format_auth_server_error_message(
            raw.strip() or str(error) or "授权服务器请求失败。",
            path=path,
            token=token,
            status_code=auth_http_status_code(error),
        )
    detail = payload.get("detail") if isinstance(payload, dict) else None
    if isinstance(detail, list):
        messages = []
        for item in detail:
            if isinstance(item, dict):
                messages.append(str(item.get("msg") or item.get("message") or item))
            else:
                messages.append(str(item))
        return format_auth_server_error_message(
            "\n".join(messages) or "授权服务器请求失败。",
            path=path,
            token=token,
            status_code=auth_http_status_code(error),
        )
    if isinstance(payload, dict):
        message = detail or payload.get("message") or "授权服务器请求失败。"
    else:
        message = payload or "授权服务器请求失败。"
    return format_auth_server_error_message(
        message,
        path=path,
        token=token,
        status_code=auth_http_status_code(error),
    )


def call_auth_server(base_url, method, path, data=None, token=None, timeout=8):
    base_url = str(base_url or "").strip().rstrip("/")
    if not base_url:
        raise AuthServerError("未配置授权服务器地址。")
    request_path = normalize_auth_path(path)
    endpoint = base_url + "/" + str(path or "").lstrip("/")
    body = None
    headers = {"Accept": "application/json"}
    if data is not None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(endpoint, data=body, headers=headers, method=str(method or "GET").upper())
    try:
        with open_verified_url(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        status_code = int(getattr(error, "code", 0) or 0)
        translated_message = read_auth_error_message(error, path=request_path, token=token)
        # The status line alone cannot classify a 400/422 login rejection.
        # Re-evaluate the already translated response body so a server that
        # uses a plain credential message still receives the same semantic
        # code as a 401/403 response.
        semantic_code = auth_error_code(error, path=request_path, token=token, status_code=status_code)
        if not semantic_code:
            semantic_code = auth_error_code(
                translated_message,
                path=request_path,
                token=token,
                status_code=status_code,
            )
        translated = AuthServerError(translated_message)
        translated.status_code = status_code
        translated.path = request_path
        if semantic_code:
            translated.code = semantic_code
            translated.auth_code = semantic_code
        raise translated from error
    except urllib.error.URLError as error:
        if is_certificate_verification_error(error):
            raise AuthServerError(build_certificate_verification_message(endpoint, error)) from error
        raise AuthServerError(format_auth_server_error_message(f"无法连接授权服务器：{error.reason}")) from error
    except OSError as error:
        raise AuthServerError(format_auth_server_error_message(f"授权服务器请求失败：{error}")) from error
    if not raw.strip():
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError as error:
        raise AuthServerError("授权服务器返回了无法识别的数据。") from error
