# -*- coding: utf-8 -*-
"""AI runtime error helpers."""

from __future__ import annotations

from shuying_app.services import ai_errors as modular_ai_errors

def redact_ai_secret(text):
    return modular_ai_errors.redact_ai_secret(text)


def extract_ai_error_message(detail):
    return modular_ai_errors.extract_ai_error_message(detail)


AITransientError = modular_ai_errors.AITransientError
AIPermanentError = modular_ai_errors.AIPermanentError

def is_retryable_ai_error(error):
    return modular_ai_errors.is_retryable_ai_error(error)


def is_ai_rate_limit_or_empty_response(error):
    return modular_ai_errors.is_ai_rate_limit_or_empty_response(error)


def get_ai_retry_cooldown_seconds(error, attempt=1):
    return modular_ai_errors.get_ai_retry_cooldown_seconds(error, attempt=attempt)
