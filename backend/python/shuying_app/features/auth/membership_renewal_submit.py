# -*- coding: utf-8 -*-
"""Membership renewal activation-code submit flow."""

from __future__ import annotations

import threading
import tkinter as tk

_deps = {}
AUTH_SERVER_URL = ""
LICENSE_STATUS_CACHE_SECONDS = 0
AuthServerError = Exception


def configure_membership_renewal_submit_dependencies(**deps):
    global AUTH_SERVER_URL, LICENSE_STATUS_CACHE_SECONDS, AuthServerError
    _deps.update(deps)
    AUTH_SERVER_URL = deps.get("AUTH_SERVER_URL", AUTH_SERVER_URL)
    LICENSE_STATUS_CACHE_SECONDS = deps.get("LICENSE_STATUS_CACHE_SECONDS", LICENSE_STATUS_CACHE_SECONDS)
    AuthServerError = deps.get("AuthServerError", AuthServerError)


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

class MembershipRenewalSubmitMixin:
    def redeem_activation_code_for_account(self, email, activation_code, token=""):
        payload = {"code": activation_code}
        if email:
            payload["email"] = email
            payload["account"] = email
        return call_auth_server("POST", "/activation/redeem", payload, token=token or None)

    def submit_member_renewal_page(self, account, activation_code, placeholder, status_label, submit_button=None):
        if getattr(self, "member_renewal_submit_in_progress", False):
            return
        email = self.normalize_register_qq_email(account)
        if not self.is_valid_qq_email(email):
            status_label.configure(text="请填写正确的 QQ 号。", fg="#fca5a5")
            return
        activation_code = str(activation_code or "").strip()
        if not activation_code or activation_code == placeholder:
            status_label.configure(text="请填写激活码。", fg="#fca5a5")
            return
        if len(activation_code) < 8:
            status_label.configure(text="激活码至少需要 8 位，请检查是否复制完整。", fg="#fca5a5")
            return

        status = normalize_license_status(load_license_status())
        current_account = str(status.get("account") or "").strip().lower()
        current_token = str(status.get("access_token") or "").strip()
        token = current_token if current_account == email.lower() else ""
        self.member_renewal_submit_in_progress = True
        self.member_renewal_submit_generation += 1
        generation = self.member_renewal_submit_generation
        self.member_renewal_loading_step = 0
        self.set_member_renewal_submit_loading(submit_button, running=True)
        self.animate_member_renewal_submit_loading(status_label, submit_button)
        threading.Thread(
            target=self._member_renewal_page_worker,
            args=(generation, email, activation_code, token, status_label, submit_button),
            daemon=True,
        ).start()

    def _member_renewal_page_worker(self, generation, email, activation_code, token, status_label=None, submit_button=None):
        renewed_status = {}
        is_active = False
        success_message = "续费成功。"
        error_message = ""
        try:
            try:
                redeemed = self.redeem_activation_code_for_account(email, activation_code, token=token)
            except AuthServerError:
                if not token:
                    raise
                redeemed = self.redeem_activation_code_for_account(email, activation_code, token="")
            subscription = redeemed.get("subscription") if isinstance(redeemed, dict) else {}
            success_message = self.build_member_renewal_success_message(subscription)
            returned_token = ""
            if isinstance(redeemed, dict):
                returned_token = str(redeemed.get("access_token") or redeemed.get("token") or "").strip()
            active_token = returned_token or token
            if active_token:
                renewed_status = dict(normalize_license_status(load_license_status()))
                renewed_status["logged_in"] = True
                renewed_status["account"] = email
                renewed_status["access_token"] = active_token
                renewed_status["auth_server_url"] = AUTH_SERVER_URL
                renewed_status = merge_auth_subscription_status(
                    renewed_status,
                    account=email,
                    token=active_token,
                    subscription=subscription,
                )
                renewed_status = self.fetch_subscription_status_from_server(renewed_status)
                renewed_status = save_license_status(renewed_status)
                is_active = is_membership_valid_status(renewed_status)
                if is_active:
                    success_message = ""
                else:
                    success_message = self.build_member_renewal_success_message(subscription)
        except (AuthServerError, OSError) as error:
            error_message = format_auth_server_error_message(error)
        except Exception as error:
            error_message = format_auth_server_error_message(error)
        try:
            self.after(
                0,
                lambda: self.finish_member_renewal_page(
                    generation,
                    renewed_status,
                    is_active,
                    success_message,
                    error_message,
                    status_label,
                    submit_button,
                ),
            )
        except tk.TclError:
            pass

    def finish_member_renewal_page(self, generation, renewed_status, is_active, success_message, error_message, status_label=None, submit_button=None):
        if generation != getattr(self, "member_renewal_submit_generation", 0):
            return
        self.member_renewal_submit_in_progress = False
        self.set_member_renewal_submit_loading(submit_button, running=False)
        if renewed_status:
            self.license_status = normalize_license_status(renewed_status)
            self.update_license_status_ui(enforce_lock=False)
        if error_message:
            if status_label and status_label.winfo_exists():
                status_label.configure(text=f"续费失败：{error_message}", fg="#fca5a5")
            return
        if is_active:
            if getattr(self, "active_module", "") == "renewal":
                self.show_target_page()
            return
        if status_label and status_label.winfo_exists():
            status_label.configure(text=success_message or "续费成功。", fg="#86efac")
