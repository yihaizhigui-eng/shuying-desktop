# -*- coding: utf-8 -*-
"""Authentication, registration, renewal, and license dialogs."""

from __future__ import annotations

from shuying_app.features.auth.dialogs_profile import (
    AuthProfileDialogsMixin,
    configure_auth_profile_dialog_dependencies,
)
from shuying_app.features.auth.dialogs_member_center import (
    AuthMemberCenterDialogMixin,
    configure_auth_member_center_dialog_dependencies,
)
from shuying_app.features.auth.dialogs_activation import (
    AuthActivationDialogMixin,
    configure_auth_activation_dialog_dependencies,
)
from shuying_app.features.auth.dialogs_login import (
    AuthLoginDialogMixin,
    configure_auth_login_dialog_dependencies,
)
from shuying_app.features.auth.dialogs_password_reset import (
    AuthPasswordResetDialogMixin,
    configure_auth_password_reset_dialog_dependencies,
)
from shuying_app.features.auth.dialogs_register import (
    AuthRegisterDialogMixin,
    configure_auth_register_dialog_dependencies,
)
from shuying_app.features.auth.dialogs_license import (
    AuthLicenseDialogMixin,
    configure_auth_license_dialog_dependencies,
)

_deps = {}
AUTH_SERVER_URL = ""
LICENSE_CARD_LABELS = ()
REGISTER_ACTIVATION_CODE_PLACEHOLDER = ""
REGISTER_EMAIL_CODE_COOLDOWN_SECONDS = 60
AuthServerError = Exception


def configure_auth_dialog_dependencies(**deps):
    global AUTH_SERVER_URL, LICENSE_CARD_LABELS, REGISTER_ACTIVATION_CODE_PLACEHOLDER, REGISTER_EMAIL_CODE_COOLDOWN_SECONDS, AuthServerError
    _deps.update(deps)
    AUTH_SERVER_URL = deps.get("AUTH_SERVER_URL", AUTH_SERVER_URL)
    LICENSE_CARD_LABELS = deps.get("LICENSE_CARD_LABELS", LICENSE_CARD_LABELS)
    REGISTER_ACTIVATION_CODE_PLACEHOLDER = deps.get("REGISTER_ACTIVATION_CODE_PLACEHOLDER", REGISTER_ACTIVATION_CODE_PLACEHOLDER)
    REGISTER_EMAIL_CODE_COOLDOWN_SECONDS = deps.get("REGISTER_EMAIL_CODE_COOLDOWN_SECONDS", REGISTER_EMAIL_CODE_COOLDOWN_SECONDS)
    AuthServerError = deps.get("AuthServerError", AuthServerError)
    configure_auth_profile_dialog_dependencies(**deps)
    configure_auth_member_center_dialog_dependencies(**deps)
    configure_auth_activation_dialog_dependencies(**deps)
    configure_auth_login_dialog_dependencies(**deps)
    configure_auth_password_reset_dialog_dependencies(**deps)
    configure_auth_register_dialog_dependencies(**deps)
    configure_auth_license_dialog_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"auth dialog dependency not configured: {name}")
    return value


def build_license_display(*args, **kwargs):
    return _dep("build_license_display")(*args, **kwargs)

def call_auth_server(*args, **kwargs):
    return _dep("call_auth_server")(*args, **kwargs)

def clear_login_credential_cache(*args, **kwargs):
    return _dep("clear_login_credential_cache")(*args, **kwargs)

def format_auth_server_error_message(*args, **kwargs):
    return _dep("format_auth_server_error_message")(*args, **kwargs)

def get_license_card_label(*args, **kwargs):
    return _dep("get_license_card_label")(*args, **kwargs)

def get_license_card_type_from_label(*args, **kwargs):
    return _dep("get_license_card_type_from_label")(*args, **kwargs)

def is_membership_valid_status(*args, **kwargs):
    return _dep("is_membership_valid_status")(*args, **kwargs)

def load_license_status(*args, **kwargs):
    return _dep("load_license_status")(*args, **kwargs)

def load_login_credential_cache(*args, **kwargs):
    return _dep("load_login_credential_cache")(*args, **kwargs)

def merge_auth_subscription_status(*args, **kwargs):
    return _dep("merge_auth_subscription_status")(*args, **kwargs)

def normalize_license_status(*args, **kwargs):
    return _dep("normalize_license_status")(*args, **kwargs)

def parse_license_expiry(*args, **kwargs):
    return _dep("parse_license_expiry")(*args, **kwargs)

def rounded_rect(*args, **kwargs):
    return _dep("rounded_rect")(*args, **kwargs)

def save_license_status(*args, **kwargs):
    return _dep("save_license_status")(*args, **kwargs)

def save_login_credential_cache(*args, **kwargs):
    return _dep("save_login_credential_cache")(*args, **kwargs)


class AuthDialogsMixin(
    AuthLicenseDialogMixin,
    AuthRegisterDialogMixin,
    AuthPasswordResetDialogMixin,
    AuthLoginDialogMixin,
    AuthActivationDialogMixin,
    AuthMemberCenterDialogMixin,
    AuthProfileDialogsMixin,
):
    pass
