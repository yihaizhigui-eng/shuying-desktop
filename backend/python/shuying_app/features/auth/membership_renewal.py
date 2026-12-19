# -*- coding: utf-8 -*-
"""Membership renewal page and activation-code redemption."""

from __future__ import annotations

from shuying_app.features.auth.membership_renewal_page import (
    MembershipRenewalPageMixin,
    configure_membership_renewal_page_dependencies,
)
from shuying_app.features.auth.membership_renewal_state import (
    MembershipRenewalStateMixin,
    configure_membership_renewal_state_dependencies,
)
from shuying_app.features.auth.membership_renewal_submit import (
    MembershipRenewalSubmitMixin,
    configure_membership_renewal_submit_dependencies,
)

_deps = {}
AUTH_SERVER_URL = ""
LICENSE_STATUS_CACHE_SECONDS = 0
AuthServerError = Exception


def configure_membership_renewal_dependencies(**deps):
    global AUTH_SERVER_URL, LICENSE_STATUS_CACHE_SECONDS, AuthServerError
    _deps.update(deps)
    AUTH_SERVER_URL = deps.get("AUTH_SERVER_URL", AUTH_SERVER_URL)
    LICENSE_STATUS_CACHE_SECONDS = deps.get("LICENSE_STATUS_CACHE_SECONDS", LICENSE_STATUS_CACHE_SECONDS)
    AuthServerError = deps.get("AuthServerError", AuthServerError)
    configure_membership_renewal_page_dependencies(**deps)
    configure_membership_renewal_state_dependencies(**deps)
    configure_membership_renewal_submit_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"membership dependency not configured: {name}")
    return value


def build_license_display(*args, **kwargs):
    return _dep("build_license_display")(*args, **kwargs)


def call_auth_server(*args, **kwargs):
    return _dep("call_auth_server")(*args, **kwargs)


def compact_date_text(*args, **kwargs):
    return _dep("compact_date_text")(*args, **kwargs)


def format_auth_server_error_message(*args, **kwargs):
    return _dep("format_auth_server_error_message")(*args, **kwargs)


def get_local_device_id(*args, **kwargs):
    return _dep("get_local_device_id")(*args, **kwargs)


def get_local_device_name(*args, **kwargs):
    return _dep("get_local_device_name")(*args, **kwargs)


def is_membership_valid_status(*args, **kwargs):
    return _dep("is_membership_valid_status")(*args, **kwargs)


def load_license_status(*args, **kwargs):
    return _dep("load_license_status")(*args, **kwargs)


def load_login_credential_cache(*args, **kwargs):
    return _dep("load_login_credential_cache")(*args, **kwargs)


def merge_auth_device_status(*args, **kwargs):
    return _dep("merge_auth_device_status")(*args, **kwargs)


def merge_auth_subscription_status(*args, **kwargs):
    return _dep("merge_auth_subscription_status")(*args, **kwargs)


def normalize_license_status(*args, **kwargs):
    return _dep("normalize_license_status")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


def save_license_status(*args, **kwargs):
    return _dep("save_license_status")(*args, **kwargs)


def save_login_credential_cache(*args, **kwargs):
    return _dep("save_login_credential_cache")(*args, **kwargs)


class MembershipRenewalMixin(
    MembershipRenewalPageMixin,
    MembershipRenewalStateMixin,
    MembershipRenewalSubmitMixin,
):
    pass
