# -*- coding: utf-8 -*-
"""AI gateway settings and provider endpoint helpers."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import threading
import time

from shuying_app.services.ai_errors import (
    extract_ai_error_message,
    is_retryable_ai_error,
    redact_ai_secret,
)
from shuying_app.storage.data_feedback_store import (
    safe_load_json_file,
    safe_save_json_file,
)
from shuying_app.services.vision_model_capabilities import is_shuying_official_provider


_REQUEST_TIMEOUT_UNSET = object()


# v1/v2 remembered only a profile.  A manual-enabled Messages request also
# needs the exact minimum accepted by that endpoint/model, so those entries
# cannot prove a safe retry and are intentionally not reused.
CLAUDE_NATIVE_THINKING_PROFILE_CACHE_VERSION = "claude-native-thinking-profile-v3"
CLAUDE_NATIVE_THINKING_PROFILE_CACHE_TTL_SECONDS = 7 * 24 * 60 * 60
CLAUDE_NATIVE_THINKING_PROFILE_CACHE_MAX_ENTRIES = 256
_CLAUDE_NATIVE_THINKING_PROFILES = {
    "provider_default",
    "disabled",
    "manual_enabled",
    "adaptive",
}
_CLAUDE_NATIVE_TASK_THINKING_SCOPES = {
    "dialogue_ledger",
    # Keep compact title/metadata observations separate by actual product
    # task.  A provider-default Claude reserve is evidence from one request
    # shape, not a reusable model-wide quota.
    "rewrite_title_inference",
    "video_recognition_source_identity",
    "movie_rating",
    "movie_rating_lookup",
    "copywriting_delivery",
    "two_in_one_delivery",
    "video_script_delivery",
    "script_supplement_opening",
    "script_supplement_ending",
}
CLAUDE_NATIVE_TASK_REASONING_RESERVE_MAX_SCOPES = 16
_CLAUDE_NATIVE_THINKING_PROFILE_CACHE_LOCK = threading.RLock()

class AggregateAIAPIConfigMixin:
    def __init__(
        self,
        settings_path,
        default_settings_factory,
        normalize_settings,
        provider_presets,
        default_models_path="/models",
        litellm_loader=None,
        retry_checker=is_retryable_ai_error,
        redactor=redact_ai_secret,
        error_message_extractor=extract_ai_error_message,
    ):
        self.settings_path = Path(settings_path)
        self.default_settings_factory = default_settings_factory
        self.normalize_settings = normalize_settings
        self.provider_presets = provider_presets
        self.default_models_path = default_models_path
        self.litellm_loader = litellm_loader or (lambda: None)
        self.retry_checker = retry_checker
        self.redactor = redactor
        self.error_message_extractor = error_message_extractor
        self.task_runtime_stats = {}
        self.settings = self.load()

    def load(self):
        if not self.settings_path.exists():
            return self.default_settings_factory()
        try:
            with open(self.settings_path, "r", encoding="utf-8") as file:
                return self.normalize_settings(json.load(file))
        except (OSError, json.JSONDecodeError):
            return self.default_settings_factory()

    def save(self, settings=None):
        self.settings = self.normalize_settings(settings or self.settings)
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.settings_path, "w", encoding="utf-8") as file:
            json.dump(self.settings, file, ensure_ascii=False, indent=2)
        return self.settings

    def claude_native_thinking_profile_cache_path(self):
        """Return the credential-free sidecar used for Claude capabilities."""

        settings_path = Path(getattr(self, "settings_path", "") or "")
        if not settings_path.name:
            return None
        return settings_path.with_name(
            f"{settings_path.name}.claude-native-thinking-capabilities.json"
        )

    def _claude_native_thinking_profile_cache_digest(self, provider, model):
        """Hash the exact Messages endpoint and actual request model.

        The sidecar deliberately stores neither the endpoint/model pair nor an
        API key.  An API key is also deliberately absent from the identity:
        thinking support is a protocol capability of one gateway endpoint and
        actual model, rather than a property of a customer's credential.
        """

        key_builder = getattr(self, "_claude_native_profile_cache_key", None)
        if not callable(key_builder):
            return ""
        endpoint, actual_model = key_builder(provider, model)
        if not endpoint or not actual_model:
            return ""
        identity = json.dumps(
            [str(endpoint), str(actual_model)],
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(identity).hexdigest()

    @staticmethod
    def _sanitize_claude_native_thinking_profile_cache_entries(raw_entries, now=None):
        def positive_integer(value):
            if isinstance(value, bool):
                return 0
            try:
                return max(0, int(value))
            except (TypeError, ValueError):
                return 0

        def verified_timestamp(value):
            try:
                verified_at = float(value or 0.0)
            except (TypeError, ValueError):
                return 0.0
            age = now - verified_at
            if (
                verified_at <= 0
                or age < -300
                or age > CLAUDE_NATIVE_THINKING_PROFILE_CACHE_TTL_SECONDS
            ):
                return 0.0
            return verified_at

        now = float(time.time() if now is None else now)
        cleaned = {}
        if not isinstance(raw_entries, dict):
            return cleaned
        for digest, raw_entry in raw_entries.items():
            digest = str(digest or "").strip().lower()
            if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
                continue
            if not isinstance(raw_entry, dict):
                continue
            entry = {}
            profile = str(raw_entry.get("thinking_profile") or "").strip().lower()
            verified_at = verified_timestamp(raw_entry.get("verified_at"))
            manual_minimum = positive_integer(
                raw_entry.get("manual_enabled_min_budget_tokens")
            )
            if (
                profile in _CLAUDE_NATIVE_THINKING_PROFILES
                and verified_at > 0
                and (profile != "manual_enabled" or manual_minimum > 0)
            ):
                entry["thinking_profile"] = profile
                entry["verified_at"] = verified_at
                if profile == "manual_enabled":
                    entry["manual_enabled_min_budget_tokens"] = manual_minimum

            task_capabilities = {}
            raw_task_capabilities = raw_entry.get("task_capabilities")
            if isinstance(raw_task_capabilities, dict):
                for scope, raw_capability in raw_task_capabilities.items():
                    scope = str(scope or "").strip().lower()
                    if (
                        scope not in _CLAUDE_NATIVE_TASK_THINKING_SCOPES
                        or not isinstance(raw_capability, dict)
                    ):
                        continue
                    task_profile = str(
                        raw_capability.get("thinking_profile") or ""
                    ).strip().lower()
                    task_verified_at = verified_timestamp(
                        raw_capability.get("verified_at")
                    )
                    task_minimum = positive_integer(
                        raw_capability.get("manual_enabled_min_budget_tokens")
                    )
                    if (
                        task_profile not in _CLAUDE_NATIVE_THINKING_PROFILES
                        or task_verified_at <= 0
                        or (
                            task_profile == "manual_enabled"
                            and task_minimum <= 0
                        )
                    ):
                        continue
                    task_capabilities[scope] = {
                        "thinking_profile": task_profile,
                        "verified_at": task_verified_at,
                    }
                    if task_profile == "manual_enabled":
                        task_capabilities[scope][
                            "manual_enabled_min_budget_tokens"
                        ] = task_minimum
            if task_capabilities:
                entry["task_capabilities"] = task_capabilities

            # A reserve is never a provider/model-name default.  It is saved
            # only after one completed native request spent its entire
            # provider-reported output ceiling before emitting visible text.
            # Keep it in the same credential-free endpoint/model sidecar as
            # the related task-scoped Messages capability, but do not let one
            # task's observation affect an ordinary chat request.
            task_reasoning_reserves = {}
            raw_task_reasoning_reserves = raw_entry.get("task_reasoning_reserves")
            if isinstance(raw_task_reasoning_reserves, dict):
                for scope, raw_reserve in raw_task_reasoning_reserves.items():
                    scope = str(scope or "").strip().lower()
                    if (
                        scope not in _CLAUDE_NATIVE_TASK_THINKING_SCOPES
                        or not isinstance(raw_reserve, dict)
                    ):
                        continue
                    reserve_tokens = positive_integer(
                        raw_reserve.get("observed_reasoning_reserve_tokens")
                    )
                    reserve_verified_at = verified_timestamp(
                        raw_reserve.get("verified_at")
                    )
                    if reserve_tokens <= 0 or reserve_verified_at <= 0:
                        continue
                    task_reasoning_reserves[scope] = {
                        "observed_reasoning_reserve_tokens": reserve_tokens,
                        "verified_at": reserve_verified_at,
                    }
            if len(task_reasoning_reserves) > CLAUDE_NATIVE_TASK_REASONING_RESERVE_MAX_SCOPES:
                newest_reserves = sorted(
                    task_reasoning_reserves.items(),
                    key=lambda item: float(item[1].get("verified_at") or 0.0),
                    reverse=True,
                )[:CLAUDE_NATIVE_TASK_REASONING_RESERVE_MAX_SCOPES]
                task_reasoning_reserves = dict(newest_reserves)
            if task_reasoning_reserves:
                entry["task_reasoning_reserves"] = task_reasoning_reserves
            if entry:
                cleaned[digest] = entry
        return cleaned

    @staticmethod
    def _claude_native_thinking_cache_entry_latest_verification(entry):
        entry = entry if isinstance(entry, dict) else {}
        timestamps = []
        try:
            timestamps.append(float(entry.get("verified_at") or 0.0))
        except (TypeError, ValueError):
            pass
        task_capabilities = entry.get("task_capabilities")
        if isinstance(task_capabilities, dict):
            for capability in task_capabilities.values():
                if not isinstance(capability, dict):
                    continue
                try:
                    timestamps.append(float(capability.get("verified_at") or 0.0))
                except (TypeError, ValueError):
                    pass
        task_reasoning_reserves = entry.get("task_reasoning_reserves")
        if isinstance(task_reasoning_reserves, dict):
            for reserve in task_reasoning_reserves.values():
                if not isinstance(reserve, dict):
                    continue
                try:
                    timestamps.append(float(reserve.get("verified_at") or 0.0))
                except (TypeError, ValueError):
                    pass
        return max(timestamps, default=0.0)

    def _load_claude_native_thinking_profile_cache(self):
        """Load valid profile capabilities once, failing closed to no cache."""

        if getattr(self, "_claude_native_thinking_profile_cache_loaded", False):
            cached = getattr(self, "_claude_native_persisted_thinking_profiles", {})
            return cached if isinstance(cached, dict) else {}
        with _CLAUDE_NATIVE_THINKING_PROFILE_CACHE_LOCK:
            if getattr(self, "_claude_native_thinking_profile_cache_loaded", False):
                cached = getattr(self, "_claude_native_persisted_thinking_profiles", {})
                return cached if isinstance(cached, dict) else {}
            path = self.claude_native_thinking_profile_cache_path()
            raw = safe_load_json_file(path, {}) if path is not None else {}
            entries = {}
            if (
                isinstance(raw, dict)
                and raw.get("version") == CLAUDE_NATIVE_THINKING_PROFILE_CACHE_VERSION
            ):
                entries = self._sanitize_claude_native_thinking_profile_cache_entries(
                    raw.get("entries")
                )
            self._claude_native_persisted_thinking_profiles = entries
            self._claude_native_thinking_profile_cache_loaded = True
            return entries

    def get_persisted_claude_native_thinking_profile(self, provider, model):
        digest = self._claude_native_thinking_profile_cache_digest(provider, model)
        if not digest:
            return ""
        entry = self._load_claude_native_thinking_profile_cache().get(digest)
        if not isinstance(entry, dict):
            return ""
        profile = str(entry.get("thinking_profile") or "").strip().lower()
        if profile not in _CLAUDE_NATIVE_THINKING_PROFILES:
            return ""
        if profile == "manual_enabled":
            try:
                if int(entry.get("manual_enabled_min_budget_tokens") or 0) <= 0:
                    return ""
            except (TypeError, ValueError):
                return ""
        return profile

    def get_persisted_claude_native_manual_thinking_minimum_budget_tokens(
        self,
        provider,
        model,
    ):
        """Return a verified normal-request manual-thinking minimum, if any."""

        digest = self._claude_native_thinking_profile_cache_digest(provider, model)
        if not digest:
            return 0
        entry = self._load_claude_native_thinking_profile_cache().get(digest)
        if not isinstance(entry, dict):
            return 0
        if str(entry.get("thinking_profile") or "").strip().lower() != "manual_enabled":
            return 0
        try:
            return max(0, int(entry.get("manual_enabled_min_budget_tokens") or 0))
        except (TypeError, ValueError):
            return 0

    def get_persisted_claude_native_task_thinking_capability(
        self,
        provider,
        model,
        scope,
    ):
        """Return one verified task-only thinking capability without leaking it.

        Task-scoped modes are intentionally separate from the ordinary profile:
        a dialogue ledger must never make the next ordinary chat use a native
        thinking parameter merely because both hit the same endpoint/model.
        """

        scope = str(scope or "").strip().lower()
        if scope not in _CLAUDE_NATIVE_TASK_THINKING_SCOPES:
            return None
        digest = self._claude_native_thinking_profile_cache_digest(provider, model)
        if not digest:
            return None
        entry = self._load_claude_native_thinking_profile_cache().get(digest)
        task_capabilities = entry.get("task_capabilities") if isinstance(entry, dict) else None
        capability = task_capabilities.get(scope) if isinstance(task_capabilities, dict) else None
        if not isinstance(capability, dict):
            return None
        profile = str(capability.get("thinking_profile") or "").strip().lower()
        if profile not in _CLAUDE_NATIVE_THINKING_PROFILES:
            return None
        # Dialogue-ledger requests now intentionally omit ``thinking`` and
        # let the selected provider/model choose its own reasoning mode.
        # Ignore a capability saved by older builds (for example ``disabled``)
        # rather than allowing a stale cache to alter a new request.
        if scope == "dialogue_ledger" and profile != "provider_default":
            return None
        try:
            minimum = max(0, int(capability.get("manual_enabled_min_budget_tokens") or 0))
        except (TypeError, ValueError):
            return None
        if profile == "manual_enabled" and minimum <= 0:
            return None
        return {
            "thinking_profile": profile,
            "manual_enabled_min_budget_tokens": minimum,
        }

    def get_persisted_claude_native_task_reasoning_reserve_tokens(
        self,
        provider,
        model,
        scope,
    ):
        """Return one completed-request reserve for an exact native task scope.

        The value is not a configured quota.  It is a provider-observed
        output consumption saved only after the native Messages response used
        its whole ``max_tokens`` ceiling without visible text.  Endpoint and
        requested model remain part of the digest, while ``scope`` prevents one
        task from changing another task's budget.
        """

        scope = str(scope or "").strip().lower()
        if scope not in _CLAUDE_NATIVE_TASK_THINKING_SCOPES:
            return 0
        digest = self._claude_native_thinking_profile_cache_digest(provider, model)
        if not digest:
            return 0
        entry = self._load_claude_native_thinking_profile_cache().get(digest)
        reserves = entry.get("task_reasoning_reserves") if isinstance(entry, dict) else None
        reserve = reserves.get(scope) if isinstance(reserves, dict) else None
        if not isinstance(reserve, dict):
            return 0
        try:
            value = reserve.get("observed_reasoning_reserve_tokens")
            if isinstance(value, bool):
                return 0
            return max(0, int(value or 0))
        except (TypeError, ValueError):
            return 0

    def persist_claude_native_task_reasoning_reserve_tokens(
        self,
        provider,
        model,
        scope,
        observed_reasoning_reserve_tokens,
    ):
        """Persist one exact completed-request reasoning reserve.

        Cache write failure is deliberately non-fatal: the paid response has
        already completed and must not turn into another transport attempt.
        """

        scope = str(scope or "").strip().lower()
        if scope not in _CLAUDE_NATIVE_TASK_THINKING_SCOPES:
            return False
        try:
            if isinstance(observed_reasoning_reserve_tokens, bool):
                return False
            reserve_tokens = max(0, int(observed_reasoning_reserve_tokens or 0))
        except (TypeError, ValueError):
            return False
        if reserve_tokens <= 0:
            return False
        digest = self._claude_native_thinking_profile_cache_digest(provider, model)
        path = self.claude_native_thinking_profile_cache_path()
        if not digest or path is None:
            return False
        with _CLAUDE_NATIVE_THINKING_PROFILE_CACHE_LOCK:
            now = time.time()
            raw = safe_load_json_file(path, {})
            entries = {}
            if (
                isinstance(raw, dict)
                and raw.get("version") == CLAUDE_NATIVE_THINKING_PROFILE_CACHE_VERSION
            ):
                entries = self._sanitize_claude_native_thinking_profile_cache_entries(
                    raw.get("entries"),
                    now=now,
                )
            entry = dict(entries.get(digest) or {})
            task_reasoning_reserves = dict(entry.get("task_reasoning_reserves") or {})
            task_reasoning_reserves[scope] = {
                "observed_reasoning_reserve_tokens": reserve_tokens,
                "verified_at": now,
            }
            if len(task_reasoning_reserves) > CLAUDE_NATIVE_TASK_REASONING_RESERVE_MAX_SCOPES:
                newest_reserves = sorted(
                    task_reasoning_reserves.items(),
                    key=lambda item: float(
                        (item[1] if isinstance(item[1], dict) else {}).get(
                            "verified_at"
                        )
                        or 0.0
                    ),
                    reverse=True,
                )[:CLAUDE_NATIVE_TASK_REASONING_RESERVE_MAX_SCOPES]
                task_reasoning_reserves = dict(newest_reserves)
            entry["task_reasoning_reserves"] = task_reasoning_reserves
            entries[digest] = entry
            if len(entries) > CLAUDE_NATIVE_THINKING_PROFILE_CACHE_MAX_ENTRIES:
                newest = sorted(
                    entries.items(),
                    key=lambda item: self._claude_native_thinking_cache_entry_latest_verification(
                        item[1]
                    ),
                    reverse=True,
                )[:CLAUDE_NATIVE_THINKING_PROFILE_CACHE_MAX_ENTRIES]
                entries = dict(newest)
            try:
                safe_save_json_file(
                    path,
                    {
                        "version": CLAUDE_NATIVE_THINKING_PROFILE_CACHE_VERSION,
                        "entries": entries,
                    },
                )
            except (OSError, TypeError, ValueError):
                return False
            self._claude_native_persisted_thinking_profiles = entries
            self._claude_native_thinking_profile_cache_loaded = True
            return True

    def persist_claude_native_thinking_profile(
        self,
        provider,
        model,
        profile,
        *,
        manual_enabled_min_budget_tokens=None,
    ):
        """Atomically remember one successfully negotiated legal profile.

        Callers invoke this only after a transport-proven pre-generation 400
        moved the request to another official Messages thinking profile and
        that candidate subsequently completed.  Cache failure never fails the
        customer's already successful request.
        """

        profile = str(profile or "").strip().lower()
        if profile not in _CLAUDE_NATIVE_THINKING_PROFILES:
            return False
        try:
            manual_minimum = max(0, int(manual_enabled_min_budget_tokens or 0))
        except (TypeError, ValueError):
            manual_minimum = 0
        if profile == "manual_enabled" and manual_minimum <= 0:
            return False
        digest = self._claude_native_thinking_profile_cache_digest(provider, model)
        path = self.claude_native_thinking_profile_cache_path()
        if not digest or path is None:
            return False
        with _CLAUDE_NATIVE_THINKING_PROFILE_CACHE_LOCK:
            now = time.time()
            raw = safe_load_json_file(path, {})
            entries = {}
            if (
                isinstance(raw, dict)
                and raw.get("version") == CLAUDE_NATIVE_THINKING_PROFILE_CACHE_VERSION
            ):
                entries = self._sanitize_claude_native_thinking_profile_cache_entries(
                    raw.get("entries"),
                    now=now,
                )
            entry = dict(entries.get(digest) or {})
            entry["thinking_profile"] = profile
            entry["verified_at"] = now
            if profile == "manual_enabled":
                entry["manual_enabled_min_budget_tokens"] = manual_minimum
            else:
                entry.pop("manual_enabled_min_budget_tokens", None)
            entries[digest] = entry
            if len(entries) > CLAUDE_NATIVE_THINKING_PROFILE_CACHE_MAX_ENTRIES:
                newest = sorted(
                    entries.items(),
                    key=lambda item: self._claude_native_thinking_cache_entry_latest_verification(
                        item[1]
                    ),
                    reverse=True,
                )[:CLAUDE_NATIVE_THINKING_PROFILE_CACHE_MAX_ENTRIES]
                entries = dict(newest)
            try:
                safe_save_json_file(
                    path,
                    {
                        "version": CLAUDE_NATIVE_THINKING_PROFILE_CACHE_VERSION,
                        "entries": entries,
                    },
                )
            except (OSError, TypeError, ValueError):
                return False
            self._claude_native_persisted_thinking_profiles = entries
            self._claude_native_thinking_profile_cache_loaded = True
            return True

    def persist_claude_native_task_thinking_capability(
        self,
        provider,
        model,
        scope,
        profile,
        *,
        manual_enabled_min_budget_tokens=None,
    ):
        """Persist one verified task-only native thinking capability.

        This is written only after the corrected request has completed, never
        after the validation error that proposed it.  It therefore cannot turn
        untrusted gateway error text into a standing request policy.
        """

        scope = str(scope or "").strip().lower()
        profile = str(profile or "").strip().lower()
        if (
            scope not in _CLAUDE_NATIVE_TASK_THINKING_SCOPES
            or profile not in _CLAUDE_NATIVE_THINKING_PROFILES
        ):
            return False
        try:
            manual_minimum = max(0, int(manual_enabled_min_budget_tokens or 0))
        except (TypeError, ValueError):
            manual_minimum = 0
        if profile == "manual_enabled" and manual_minimum <= 0:
            return False
        digest = self._claude_native_thinking_profile_cache_digest(provider, model)
        path = self.claude_native_thinking_profile_cache_path()
        if not digest or path is None:
            return False
        with _CLAUDE_NATIVE_THINKING_PROFILE_CACHE_LOCK:
            now = time.time()
            raw = safe_load_json_file(path, {})
            entries = {}
            if (
                isinstance(raw, dict)
                and raw.get("version") == CLAUDE_NATIVE_THINKING_PROFILE_CACHE_VERSION
            ):
                entries = self._sanitize_claude_native_thinking_profile_cache_entries(
                    raw.get("entries"),
                    now=now,
                )
            entry = dict(entries.get(digest) or {})
            task_capabilities = dict(entry.get("task_capabilities") or {})
            task_capabilities[scope] = {
                "thinking_profile": profile,
                "verified_at": now,
            }
            if profile == "manual_enabled":
                task_capabilities[scope][
                    "manual_enabled_min_budget_tokens"
                ] = manual_minimum
            entry["task_capabilities"] = task_capabilities
            entries[digest] = entry
            if len(entries) > CLAUDE_NATIVE_THINKING_PROFILE_CACHE_MAX_ENTRIES:
                newest = sorted(
                    entries.items(),
                    key=lambda item: self._claude_native_thinking_cache_entry_latest_verification(
                        item[1]
                    ),
                    reverse=True,
                )[:CLAUDE_NATIVE_THINKING_PROFILE_CACHE_MAX_ENTRIES]
                entries = dict(newest)
            try:
                safe_save_json_file(
                    path,
                    {
                        "version": CLAUDE_NATIVE_THINKING_PROFILE_CACHE_VERSION,
                        "entries": entries,
                    },
                )
            except (OSError, TypeError, ValueError):
                return False
            self._claude_native_persisted_thinking_profiles = entries
            self._claude_native_thinking_profile_cache_loaded = True
            return True

    def get_provider(self, provider_key=None):
        key = provider_key or self.settings.get("active_provider", "custom_openai_compatible")
        providers = self.settings.get("providers", {})
        if key not in providers:
            # A caller that names one provider must never spend another
            # provider's account because its key was stale or misspelled.
            # Settings normalization owns the safe active-provider default;
            # the request boundary is deliberately strict.
            raise ValueError(f"AI 平台不存在或已失效：{key}")
        return key, providers[key]

    def get_chat_endpoint(self, provider):
        return self.get_endpoint(provider, "chat_path", "/chat/completions")

    def get_claude_native_messages_base_url(self, provider):
        """Return the Anthropic Messages API root for an opted-in provider.

        The official ShuYing gateway exposes New API's native Anthropic route
        alongside its OpenAI-compatible route.  Route selection remains
        capability-gated by the provider/model metadata; this method only
        normalizes the common ``.../v1/openai`` spelling to the matching
        ``.../v1`` Messages root.
        """

        provider = provider if isinstance(provider, dict) else {}
        explicit_base_url = provider.get("claude_native_base_url")
        api_type = str(provider.get("api_type") or "").strip().lower().replace("_", "-")
        base_url = str(
            explicit_base_url
            or (
                provider.get("base_url")
                if api_type in {"anthropic", "anthropic-messages", "claude-messages"}
                or provider.get("claude_native_messages")
                or provider.get("claude_native_messages_models")
                else ""
            )
            or ""
        ).strip().rstrip("/")
        if not base_url:
            return ""
        lowered = base_url.lower()
        if lowered.endswith("/v1/openai"):
            return base_url[: -len("/openai")]
        if lowered.endswith("/openai/v1"):
            return base_url[: -len("/openai/v1")] + "/v1"
        return base_url

    def get_claude_native_messages_endpoint(self, provider):
        base_url = self.get_claude_native_messages_base_url(provider)
        if not base_url:
            return ""
        if base_url.lower().endswith("/messages"):
            return base_url
        return base_url + "/messages"

    def get_claude_native_model_info_endpoint(self, provider, model):
        """Return the native Anthropic Models URL for exactly one model ID.

        The Messages and Models endpoints share the same ``/v1`` root.  Start
        from the existing native Messages derivation so custom gateways retain
        their configured root, then encode the complete model identifier as
        one URL path segment.  In particular, a gateway alias containing a
        slash must not be allowed to change the request path.
        """

        model_id = str(model or "").strip()
        if not model_id:
            return ""
        messages_endpoint = self.get_claude_native_messages_endpoint(provider)
        if not messages_endpoint or not messages_endpoint.lower().endswith("/messages"):
            return ""
        import urllib.parse

        models_base_url = messages_endpoint[: -len("/messages")]
        if not models_base_url:
            return ""
        return f"{models_base_url}/models/{urllib.parse.quote(model_id, safe='')}"

    def get_gemini_native_base_url(self, provider):
        provider = provider if isinstance(provider, dict) else {}
        explicit_base_url = provider.get("gemini_native_base_url")
        configured_base_url = str(provider.get("base_url", "")).strip().rstrip("/")
        api_type = str(provider.get("api_type") or "").strip().lower().replace("_", "-")
        is_google_endpoint = "generativelanguage.googleapis.com" in configured_base_url.lower()
        base_url = str(
            explicit_base_url
            or (
                configured_base_url
                if api_type in {"gemini", "google-gemini", "gemini-native", "gemini-generate-content"}
                or is_google_endpoint
                or provider.get("gemini_native_generate_content")
                else ""
            )
            or ""
        ).strip().rstrip("/")
        if not base_url:
            return ""
        lowered = base_url.lower()
        if lowered.endswith("/v1beta/openai"):
            return base_url[: -len("/openai")]
        if lowered.endswith("/v1/openai"):
            return base_url[: -len("/v1/openai")] + "/v1beta"
        if lowered.endswith("/v1"):
            return base_url[:-len("/v1")] + "/v1beta"
        if lowered.endswith("/v1beta"):
            return base_url
        return base_url + "/v1beta"

    def get_gemini_native_endpoint(self, provider, model, stream=False):
        import urllib.parse

        base_url = self.get_gemini_native_base_url(provider)
        model_name = str(model or "").strip()
        if model_name.startswith("models/"):
            model_name = model_name.split("/", 1)[1]
        action = "streamGenerateContent?alt=sse" if stream else "generateContent"
        return f"{base_url}/models/{urllib.parse.quote(model_name, safe='.-_')}: {action}".replace(": ", ":")

    def get_gemini_native_file_upload_endpoint(self, provider):
        import urllib.parse

        if is_shuying_official_provider(provider):
            return ""
        if not self.provider_supports_gemini_native_file_upload(provider):
            return ""
        provider = provider if isinstance(provider, dict) else {}
        base_url = str(provider.get("gemini_native_file_upload_base_url") or "").strip().rstrip("/")
        if not base_url:
            base_url = self.get_gemini_native_base_url(provider)
        if not base_url:
            return ""
        parsed = urllib.parse.urlsplit(base_url)
        path = parsed.path.rstrip("/")
        for version in ("/v1beta", "/v1"):
            if path.endswith(version):
                path = path[: -len(version)] + "/upload" + version + "/files"
                break
        else:
            path = path + "/upload/v1beta/files"
        return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))

    def provider_supports_gemini_native_file_upload(self, provider=None):
        import urllib.parse

        if isinstance(provider, str):
            try:
                _key, provider = self.get_provider(provider)
            except Exception:
                provider = {}
        elif provider is None:
            try:
                _key, provider = self.get_provider()
            except Exception:
                provider = {}
        provider = provider if isinstance(provider, dict) else {}
        if is_shuying_official_provider(provider):
            return False
        upload_base = str(provider.get("gemini_native_file_upload_base_url") or "").strip().rstrip("/")
        base_url = upload_base or self.get_gemini_native_base_url(provider)
        host = (urllib.parse.urlsplit(base_url).hostname or "").lower()
        explicit = provider.get("gemini_native_file_upload")
        if isinstance(explicit, bool):
            if host == "service.invalid":
                return explicit and bool(provider.get("gemini_native_generate_content"))
            return explicit and host == "generativelanguage.googleapis.com"
        if isinstance(explicit, str) and explicit.strip():
            enabled = explicit.strip().lower() in {"1", "true", "yes", "on", "native", "google"}
            if host == "service.invalid":
                return enabled and bool(provider.get("gemini_native_generate_content"))
            return enabled and host == "generativelanguage.googleapis.com"
        return host == "generativelanguage.googleapis.com"

    def get_gemini_file_transport(self, provider=None):
        """Return the native Files URI protocol after client-direct upload."""

        if provider is None:
            try:
                _key, provider = self.get_provider()
            except Exception:
                provider = {}
        provider = provider if isinstance(provider, dict) else {}
        if is_shuying_official_provider(provider):
            return ""
        explicit = str(provider.get("gemini_file_transport") or "").strip().lower()
        if explicit in {"native-file-uri", "relay-url"}:
            return explicit
        import urllib.parse

        base_url = str(
            provider.get("gemini_native_file_upload_base_url")
            or self.get_gemini_native_base_url(provider)
            or ""
        ).strip()
        host = (urllib.parse.urlsplit(base_url).hostname or "").lower()
        return "native-file-uri" if host == "generativelanguage.googleapis.com" else ""

    def get_gemini_inline_request_max_bytes(self, provider=None):
        if provider is None:
            try:
                _key, provider = self.get_provider()
            except Exception:
                provider = {}
        provider = provider if isinstance(provider, dict) else {}
        try:
            configured = int(provider.get("gemini_inline_request_max_bytes") or 0)
        except (TypeError, ValueError):
            configured = 0
        return max(0, configured)

    def get_gemini_native_file_endpoint(self, provider, file_name):
        import urllib.parse

        text = str(file_name or "").strip()
        if not text:
            return ""
        if text.startswith(("http://", "https://")):
            return text
        base_url = self.get_gemini_native_base_url(provider)
        if not base_url:
            return ""
        clean_name = text.lstrip("/")
        encoded_name = "/".join(
            urllib.parse.quote(part, safe="")
            for part in clean_name.split("/")
            if part
        )
        return f"{base_url}/{encoded_name}" if encoded_name else ""

    def get_responses_endpoint(self, provider):
        return self.get_endpoint(provider, "responses_path", "/responses")

    def get_models_endpoint(self, provider):
        return self.get_endpoint(provider, "models_path", self.default_models_path)

    def get_images_endpoint(self, provider):
        """Return the explicitly configured image-generation endpoint.

        Image generation is a separate provider capability.  Do not infer it
        from the chat endpoint: providers such as OpenRouter expose a
        dedicated Images API, while the official ShuYing gateway declares the
        OpenAI-compatible ``/images/generations`` route in its preset.
        """

        provider = provider if isinstance(provider, dict) else {}
        raw_path = provider.get("images_path")
        if raw_path is None or not str(raw_path).strip():
            return ""
        return self.get_endpoint(provider, "images_path", "/images/generations")

    def get_endpoint(self, provider, path_key, default_path):
        base_url = str(provider.get("base_url", "")).strip().rstrip("/")
        path = str(provider.get(path_key, default_path)).strip() or default_path
        if not path.startswith("/"):
            path = "/" + path
        if base_url.lower().endswith(path.lower()):
            return base_url
        return base_url + path

    def get_request_timeout(self, override=_REQUEST_TIMEOUT_UNSET):
        """Resolve a transport timeout without inventing a 60-second limit.

        ``None`` and an explicit ``0`` both mean that this layer must not set
        a local total wait.  A positive value remains an explicit caller or
        component choice and is capped only by the shared safety ceiling.
        """

        if override is _REQUEST_TIMEOUT_UNSET:
            timeout = self.settings.get("request", {}).get("timeout")
        else:
            timeout = override
        if timeout is None:
            return None
        try:
            timeout = float(timeout)
        except (TypeError, ValueError):
            return None
        if timeout <= 0:
            return None
        return max(10, min(int(timeout), 900))

    def pop_request_timeout_override(self, overrides):
        for key in ("request_timeout", "_request_timeout", "transport_timeout", "_transport_timeout"):
            if key in overrides:
                return self.get_request_timeout(overrides.pop(key))
        return self.get_request_timeout()

    def record_ai_task_metric(self, task_kind, provider_key="", model="", elapsed=0, success=True, stream=False, error=None):
        task = str(task_kind or "").strip()
        if not task:
            return
        try:
            elapsed = max(0.0, float(elapsed or 0))
        except (TypeError, ValueError):
            elapsed = 0.0
        provider = str(provider_key or self.settings.get("active_provider") or "shuying_official").strip()
        model_name = str(model or "").strip() or "__default_model__"
        key = f"{task}|{provider}|{model_name}"
        stats = self.task_runtime_stats.setdefault(
            key,
            {
                "task_kind": task,
                "provider_key": provider,
                "model": model_name,
                "calls": 0,
                "success": 0,
                "failures": 0,
                "total_elapsed": 0.0,
                "last_elapsed": 0.0,
                "last_success": False,
                "last_error": "",
                "stream_calls": 0,
            },
        )
        stats["calls"] += 1
        stats["total_elapsed"] += elapsed
        stats["last_elapsed"] = elapsed
        stats["last_success"] = bool(success)
        if stream:
            stats["stream_calls"] += 1
        if success:
            stats["success"] += 1
            stats["last_error"] = ""
        else:
            stats["failures"] += 1
            stats["last_error"] = self.redactor(str(error or ""))[:240]

    def get_ai_task_runtime_stats(self, task_kind=None):
        task = str(task_kind or "").strip()
        values = list(self.task_runtime_stats.values())
        if task:
            values = [item for item in values if item.get("task_kind") == task]
        output = []
        for item in values:
            data = dict(item)
            calls = max(int(data.get("calls") or 0), 1)
            data["avg_elapsed"] = float(data.get("total_elapsed") or 0.0) / calls
            output.append(data)
        return output
