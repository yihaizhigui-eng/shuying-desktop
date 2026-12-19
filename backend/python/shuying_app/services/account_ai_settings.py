# -*- coding: utf-8 -*-
"""Account-bound AI settings synchronization helpers."""

from __future__ import annotations


ACCOUNT_AI_SETTINGS_ENDPOINTS = (
    "/account/ai-settings",
    "/account/settings/ai",
    "/account-settings/ai",
    "/user/ai-settings",
    "/users/me/ai-settings",
)


class AccountAISettingsSyncError(Exception):
    pass


def _compact_error(error) -> str:
    text = str(error or "").strip()
    return text or "账号 AI 设置同步失败。"


def _looks_like_missing_endpoint(error_text) -> bool:
    text = str(error_text or "").strip().lower()
    return any(marker in text for marker in ("not found", "404", "method not allowed", "405"))


def _final_error(errors, fallback) -> str:
    if not errors:
        return fallback
    if all(_looks_like_missing_endpoint(error) for error in errors):
        return fallback
    return errors[-1]


def _extract_settings(payload):
    if not isinstance(payload, dict):
        return None
    if isinstance(payload.get("settings"), dict):
        return payload.get("settings")
    if isinstance(payload.get("ai_settings"), dict):
        return payload.get("ai_settings")
    if isinstance(payload.get("ai_api_settings"), dict):
        return payload.get("ai_api_settings")
    data = payload.get("data")
    if isinstance(data, dict):
        return _extract_settings(data)
    if isinstance(payload.get("providers"), dict):
        return payload
    return None


def load_account_ai_settings(call_server, auth_token, normalize_settings=None, timeout=5):
    token = str(auth_token or "").strip()
    if not token:
        raise AccountAISettingsSyncError("请先登录账号。")

    errors = []
    for endpoint in ACCOUNT_AI_SETTINGS_ENDPOINTS:
        try:
            payload = call_server("GET", endpoint, token=token, timeout=timeout)
        except Exception as error:
            errors.append(_compact_error(error))
            continue
        settings = _extract_settings(payload)
        if settings is None:
            errors.append(f"{endpoint} 未返回 AI 设置。")
            continue
        if normalize_settings:
            settings = normalize_settings(settings)
        return {"endpoint": endpoint, "settings": settings}

    raise AccountAISettingsSyncError(_final_error(errors, "授权服务器暂未提供账号 AI 设置。"))


def save_account_ai_settings(call_server, auth_token, settings, account="", timeout=6):
    token = str(auth_token or "").strip()
    if not token:
        raise AccountAISettingsSyncError("请先登录账号。")
    if not isinstance(settings, dict):
        raise AccountAISettingsSyncError("AI 设置为空，无法同步到账号。")

    payload = {
        "scope": "ai_api",
        "account": str(account or "").strip(),
        "settings": settings,
        "active_provider": settings.get("active_provider", ""),
        "providers": settings.get("providers", {}),
        "request": settings.get("request", {}),
    }
    errors = []
    for endpoint in ACCOUNT_AI_SETTINGS_ENDPOINTS:
        for method in ("PUT", "POST"):
            try:
                result = call_server(method, endpoint, data=payload, token=token, timeout=timeout)
            except Exception as error:
                errors.append(_compact_error(error))
                continue
            return {"endpoint": endpoint, "method": method, "result": result if isinstance(result, dict) else {}}

    raise AccountAISettingsSyncError(_final_error(errors, "授权服务器暂未提供账号 AI 设置保存接口。"))
