# -*- coding: utf-8 -*-
"""Video copywriting AI model candidate, frame limit, and label helpers."""

from __future__ import annotations

import hashlib
import json
import os
import time

_deps = {}
VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_MAX_WORKERS = 3
VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS = 2
VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT = 2
VIDEO_COPYWRITING_AI_REQUEST_CLIP_FRAME_LIMIT = 24
VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT = 3
VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT = 8
VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT = 8
VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_FRAME_LIMIT = 36
VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT = 72



def configure_video_copywriting_ai_batch_models_dependencies(**deps):
    global VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_MAX_WORKERS, VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS, VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_CLIP_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_FRAME_LIMIT, VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT
    _deps.update(deps)
    VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_MAX_WORKERS = deps.get("VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_MAX_WORKERS", VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_MAX_WORKERS)
    VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS = deps.get("VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS", VIDEO_COPYWRITING_AI_LOCAL_IMAGE_BATCH_START_WORKERS)
    VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT", VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_CLIP_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_CLIP_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_CLIP_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_LOCAL_STORY_BUCKET_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_REMOTE_STORY_BUCKET_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_FRAME_LIMIT)
    VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT", VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting AI batching dependency not configured: {name}")
    return value


def get_system_memory_info(*args, **kwargs):
    return _dep("get_system_memory_info")(*args, **kwargs)


def is_video_copywriting_vision_model(*args, **kwargs):
    return _dep("is_video_copywriting_vision_model")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


def score_video_copywriting_vision_model_speed(*args, **kwargs):
    return _dep("score_video_copywriting_vision_model_speed")(*args, **kwargs)


class VideoCopywritingAIBatchModelsMixin:
    def is_video_copywriting_image_input_unsupported_error(self, error):
        text = str(error or "").lower()
        if not text:
            return False
        patterns = (
            "does not support image inputs",
            "does not support images",
            "image inputs are not supported",
            "image input is not supported",
            "not support image",
            "unsupported image input",
            "unsupported image",
            "vision-enabled",
            "vision enabled",
            "try again with a vision model",
            "models are vision-enabled",
        )
        return any(pattern in text for pattern in patterns)

    def is_video_copywriting_permanent_model_error(self, error):
        text = str(error or "").lower()
        if not text:
            return False
        if self.is_video_copywriting_image_input_unsupported_error(error):
            return True
        patterns = (
            "额度不足",
            "余额不足",
            "剩余额度",
            "预扣费额度失败",
            "用户额度不足",
            "insufficient quota",
            "insufficient credits",
            "insufficient balance",
            "quota exceeded",
            "billing",
            "payment required",
            "credit balance",
            "out of credits",
            "no credits",
            "forbidden",
            "permission denied",
            "access denied",
            "model not found",
            "model_not_found",
            "does not exist",
            "not authorized",
            "unauthorized",
            "invalid api key",
            "invalid_api_key",
            "invalid token",
            "api key is invalid",
            "401",
            "402",
            "403",
        )
        return any(pattern in text for pattern in patterns)

    def normalize_video_copywriting_model_failure_reason(self, error):
        if error is None:
            return "unknown"
        text = str(error or "").lower()
        if any(pattern in text for pattern in ("额度不足", "余额不足", "剩余额度", "预扣费额度失败", "insufficient quota", "insufficient credits", "insufficient balance", "quota exceeded", "out of credits", "no credits")):
            return "quota"
        if any(pattern in text for pattern in ("401", "unauthorized", "invalid api key", "invalid_api_key", "invalid token", "api key is invalid")):
            return "auth"
        if any(pattern in text for pattern in ("402", "billing", "payment required", "credit balance")):
            return "billing"
        if any(pattern in text for pattern in ("403", "forbidden", "permission denied", "access denied", "not authorized")):
            return "permission"
        if any(pattern in text for pattern in ("model not found", "model_not_found", "does not exist")):
            return "model_unavailable"
        if self.is_video_copywriting_image_input_unsupported_error(error):
            return "image_unsupported"
        return "transient"

    def is_video_copywriting_account_level_ai_error(self, error):
        reason = self.normalize_video_copywriting_model_failure_reason(error)
        if reason in {"quota", "billing", "auth"}:
            return True
        text = str(error or "").lower()
        if "403" in text and any(
            pattern in text
            for pattern in (
                "额度",
                "余额",
                "预扣费",
                "quota",
                "balance",
                "credit",
                "billing",
                "payment",
                "api key",
                "account",
            )
        ):
            return True
        return False

    def build_video_copywriting_ai_provider_failure_key(self, selected_model=None):
        identity = {}
        try:
            identity, _digest = self.get_video_copywriting_active_provider_identity(
                selected_model,
                self.get_active_ai_provider_settings(),
            )
        except Exception:
            identity = {}
        if not isinstance(identity, dict):
            identity = {}
        payload = {
            "provider_key": str(identity.get("provider_key") or ""),
            "base_url": str(identity.get("base_url") or ""),
            "chat_path": str(identity.get("chat_path") or ""),
            "api_type": str(identity.get("api_type") or ""),
        }
        if not any(payload.values()):
            payload["provider_key"] = "__active_provider__"
        text = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest()[:24], payload

    def block_video_copywriting_ai_provider_for_task(self, selected_model, error=None, task_id=None):
        if task_id is not None and task_id != getattr(self, "video_copywriting_task_id", None):
            return False
        reason = self.normalize_video_copywriting_model_failure_reason(error)
        key, identity = self.build_video_copywriting_ai_provider_failure_key(selected_model)
        blocked = {
            "task_id": int(task_id or getattr(self, "video_copywriting_task_id", 0) or 0),
            "provider_key": key,
            "identity": identity,
            "model": str(selected_model or ""),
            "reason": reason,
            "message": redact_ai_secret(str(error) or ""),
            "blocked_at": time.time(),
        }
        self.video_copywriting_ai_provider_blocked = blocked
        return True

    def is_video_copywriting_ai_provider_blocked(self, selected_model=None, task_id=None):
        blocked = getattr(self, "video_copywriting_ai_provider_blocked", {}) or {}
        if not isinstance(blocked, dict):
            return False
        current_task_id = int(task_id or getattr(self, "video_copywriting_task_id", 0) or 0)
        blocked_task_id = int(blocked.get("task_id", 0) or 0)
        if blocked_task_id and current_task_id and blocked_task_id != current_task_id:
            return False
        return bool(blocked.get("provider_key"))

    def get_video_copywriting_ai_provider_block_reason(self):
        blocked = getattr(self, "video_copywriting_ai_provider_blocked", {}) or {}
        if not isinstance(blocked, dict):
            return ""
        reason = str(blocked.get("reason") or "provider_blocked").strip()
        message = redact_ai_secret(str(blocked.get("message") or "")).strip()
        return f"{reason}：{message}" if message else reason

    def mark_video_copywriting_ai_provider_verified(self, selected_model=None, task_id=None):
        if task_id is not None and task_id != getattr(self, "video_copywriting_task_id", None):
            return
        key, _identity = self.build_video_copywriting_ai_provider_failure_key(selected_model)
        verified = getattr(self, "video_copywriting_ai_provider_verified_keys", set()) or set()
        if not isinstance(verified, set):
            verified = set(verified)
        verified.add(key)
        self.video_copywriting_ai_provider_verified_keys = verified

    def is_video_copywriting_ai_provider_verified(self, selected_model=None):
        key, _identity = self.build_video_copywriting_ai_provider_failure_key(selected_model)
        verified = getattr(self, "video_copywriting_ai_provider_verified_keys", set()) or set()
        if not isinstance(verified, set):
            verified = set(verified)
        return key in verified

    def get_video_copywriting_recognition_model_candidates(self, selected_model=None):
        options = self.get_saved_ai_vision_model_options()
        ordered = []

        def add(model):
            model = str(model or "").strip()
            if model and is_video_copywriting_vision_model(model) and model not in ordered:
                ordered.append(model)

        def recognition_model_sort_key(model):
            text = str(model or "").lower()
            normalized = "".join(ch if ch.isalnum() else "-" for ch in text).strip("-")
            tokens = {part for part in normalized.split("-") if part}
            is_light = bool(tokens & {"mini", "lite", "compact", "nano"})
            tier = 20 if is_light else 0
            return (
                tier,
                score_video_copywriting_vision_model_speed(model),
                len(str(model or "")),
                text,
            )

        add(selected_model)
        for model in sorted(options, key=recognition_model_sort_key):
            add(model)
        return ordered


    def should_allow_video_copywriting_recognition_model_switch(self):
        return bool(getattr(self, "video_copywriting_allow_recognition_model_switch", False))

    def build_video_copywriting_declared_gemini_thinking_options(
        self,
        model,
        provider=None,
        message_chars=0,
    ):
        """Return thinking options only from what the selected model declares.

        Native video recognition is the most expensive request this app sends;
        a rejected thinking level costs the whole batch.  The level therefore
        comes from the resolved capability's own ``options`` tuple, never from a
        value written into this module.  A model whose capability is unknown or
        not adjustable receives no thinking control at all, which is what the
        provider accepts by default.
        """

        from shuying_app.services.reasoning_model_capabilities import (
            CONTROL_THINKING_LEVEL,
            REQUEST_GEMINI_THINKING_LEVEL,
            choose_automatic_reasoning_selection,
            resolve_reasoning_model_capability,
        )

        selected_model = str(model or "").strip()
        if not selected_model:
            return {}
        try:
            capability = resolve_reasoning_model_capability(provider, selected_model)
        except Exception:
            return {}
        if (
            capability is None
            or not capability.adjustable
            or capability.control_kind != CONTROL_THINKING_LEVEL
            or capability.request_mapping != REQUEST_GEMINI_THINKING_LEVEL
        ):
            return {}
        selection = choose_automatic_reasoning_selection(
            capability,
            message_chars=max(0, int(message_chars or 0)),
            has_attachments=True,
            task_kind="video_copywriting_story_bucket_batch",
        )
        if selection is None or str(selection).strip() == "":
            return {}
        return {
            "gemini_thinking_level": selection,
            "gemini_include_thoughts": False,
        }

    def choose_video_copywriting_story_understanding_model(self, selected_model=None, provider=None):
        override = (
            os.environ.get("SHUYING_VIDEO_COPYWRITING_STORY_MODEL", "").strip()
            or os.environ.get("SHUYING_STORY_BUCKET_RECOGNITION_MODEL", "").strip()
            or os.environ.get("SHUYING_AI_STORY_MODEL", "").strip()
        )
        selected_model = str(selected_model or "").strip()
        options = list(self.get_saved_ai_vision_model_options() or [])
        if isinstance(provider, dict):
            provider_options = provider.get("vision_model_options") or provider.get("model_options") or []
            if isinstance(provider_options, (list, tuple)):
                options.extend(provider_options)
            else:
                options.extend(str(provider_options or "").replace("，", ",").replace("；", ";").replace("\n", ",").replace(";", ",").split(","))
        ordered = []

        def add(model):
            model = str(model or "").strip()
            if not model or model in ordered:
                return
            if not is_video_copywriting_vision_model(model):
                return
            ordered.append(model)

        def story_model_sort_key(model):
            text = str(model or "").lower()
            normalized = "".join(ch if ch.isalnum() else "-" for ch in text).strip("-")
            tokens = {part for part in normalized.split("-") if part}
            is_gemini_4 = normalized.startswith("gemini-4") or "-gemini-4-" in f"-{normalized}-"
            if is_gemini_4:
                tier = -10
            elif "flash" in tokens and "lite" not in tokens:
                tier = 0
            elif "pro" in tokens:
                tier = 10
            elif "flash" in tokens:
                tier = 20
            else:
                tier = 30
            if "preview" in tokens:
                tier += 4
            return (
                tier,
                score_video_copywriting_vision_model_speed(model),
                len(str(model or "")),
                text,
            )

        allow_model_switch = self.should_allow_video_copywriting_recognition_model_switch()
        if override and (allow_model_switch or not selected_model):
            add(override)
        add(selected_model)
        if allow_model_switch:
            for model in sorted(options, key=story_model_sort_key):
                add(model)
        return ordered[0] if ordered else str(selected_model or "").strip()

    def record_video_copywriting_model_failure(self, model, error=None, task_id=None):
        if task_id is not None and task_id != getattr(self, "video_copywriting_task_id", None):
            return 0
        model = str(model or "").strip()
        if not model:
            return 0
        failures = getattr(self, "video_copywriting_recognition_model_failures", {}) or {}
        count = int(failures.get(model, 0) or 0) + 1
        failures[model] = count
        self.video_copywriting_recognition_model_failures = failures
        reason = self.normalize_video_copywriting_model_failure_reason(error)
        details = getattr(self, "video_copywriting_recognition_model_failure_reasons", {}) or {}
        model_details = dict(details.get(model, {}) or {})
        model_details[reason] = int(model_details.get(reason, 0) or 0) + 1
        if self.is_video_copywriting_permanent_model_error(error):
            model_details["permanent"] = True
            permanent = getattr(self, "video_copywriting_recognition_model_permanent_failures", set()) or set()
            if not isinstance(permanent, set):
                permanent = set(permanent)
            permanent.add(model)
            self.video_copywriting_recognition_model_permanent_failures = permanent
        details[model] = model_details
        self.video_copywriting_recognition_model_failure_reasons = details
        return count

    def should_avoid_video_copywriting_model(self, model):
        model = str(model or "").strip()
        permanent = getattr(self, "video_copywriting_recognition_model_permanent_failures", set()) or set()
        if not isinstance(permanent, set):
            permanent = set(permanent)
        if model in permanent:
            return True
        details = getattr(self, "video_copywriting_recognition_model_failure_reasons", {}) or {}
        if bool((details.get(model, {}) or {}).get("permanent")):
            return True
        failures = getattr(self, "video_copywriting_recognition_model_failures", {}) or {}
        return int(failures.get(model, 0) or 0) >= 2

    def choose_video_copywriting_retry_model(self, selected_model, task_id=None, error=None):
        current = str(selected_model or "").strip()
        if error is not None:
            self.record_video_copywriting_model_failure(current, error=error, task_id=task_id)
        if not self.should_allow_video_copywriting_recognition_model_switch():
            return ""
        candidates = self.get_video_copywriting_recognition_model_candidates(current)
        for model in candidates:
            model = str(model or "").strip()
            if model and model != current and not self.should_avoid_video_copywriting_model(model):
                return model
        return ""

    def get_video_copywriting_ai_request_frame_limit(self, item=None, fallback=None):
        item = item or {}
        unit_kind = self.get_video_copywriting_unit_kind(item)
        if unit_kind == "story_bucket":
            default = VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_FRAME_LIMIT
            env_name = "SHUYING_AI_REQUEST_STORY_BUCKET_FRAMES"
            minimum = 24
            maximum = VIDEO_COPYWRITING_STORY_BUCKET_FRAME_LIMIT
        else:
            default = VIDEO_COPYWRITING_AI_REQUEST_CLIP_FRAME_LIMIT
            env_name = "SHUYING_AI_REQUEST_CLIP_FRAMES"
            minimum = 8
            maximum = 96
        if fallback is not None:
            default = fallback
        return self.get_video_copywriting_env_int(env_name, default, minimum, maximum)

    def limit_video_copywriting_ai_request_frames(self, item, frame_infos=None, limit=None):
        item = item or {}
        frames = list(frame_infos if frame_infos is not None else item.get("frame_infos") or [])
        if not frames:
            return []
        if limit is None:
            limit = self.get_video_copywriting_ai_request_frame_limit(item)
        try:
            if limit is not None and int(limit) <= 0:
                return []
            limit = max(1, int(limit or len(frames)))
        except (TypeError, ValueError):
            limit = len(frames)
        if len(frames) <= limit:
            return frames
        selected = self.slim_video_copywriting_frame_infos(frames, limit=limit)
        if len(selected) >= len(frames):
            return frames
        return selected

    def limit_video_copywriting_text_for_ai_request(self, text, limit):
        text = str(text or "")
        try:
            limit = max(0, int(limit or 0))
        except (TypeError, ValueError):
            limit = 0
        if not limit or len(text) <= limit:
            return text
        trimmed = text[:limit].rsplit("\n", 1)[0].strip()
        return trimmed or text[:limit].strip()

    def format_video_copywriting_batch_label(self, batch):
        indexes = [int(item.get("index", 0) or 0) for item in batch or []]
        indexes = [index for index in indexes if index > 0]
        if not indexes:
            return "-"
        if len(indexes) == 1:
            return str(indexes[0])
        return f"{min(indexes)}-{max(indexes)}"
