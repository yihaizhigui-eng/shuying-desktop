# -*- coding: utf-8 -*-
"""Strict, transport-neutral visual identity decisions for subtitle clips.

The caller supplies already extracted evidence clips and injects a transport
callable.  This module neither decodes media nor performs a network/model call.
It only builds a bounded vision request and accepts a role name when the
response grounds that decision in a frame belonging to the same clip.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from .subtitle_identity_batch_policy import (
    merge_subtitle_identity_visual_server_throttles,
    normalise_subtitle_identity_visual_server_throttle,
)
from .subtitle_identity_catalog import (
    SubtitleIdentityCatalog,
    is_explicit_subtitle_identity_label,
    is_generic_subtitle_identity_label,
    is_usable_subtitle_identity_label,
    subtitle_identity_label_requires_trusted_catalog,
    trusted_catalog_supports_subtitle_identity_label,
)


SUBTITLE_IDENTITY_VISUAL_RESOLVER_VERSION = "subtitle-identity-visual-resolver-v1"
KEEP_IDENTITY = "KEEP"
DEFAULT_MIN_CONFIDENCE = 0.8
MAX_ROLE_NAME_LENGTH = 40
DEFAULT_FACE_REFERENCE_MIN_CLIPS = 3
DEFAULT_FACE_REFERENCE_MIN_SPAN_SECONDS = 8.0
DEFAULT_FACE_REFERENCE_MAX_ROLES = 24

_DECISION_RE = re.compile(r"^[^\[\]\r\n]{1,40}$")
def _clip_id(value: Any) -> str:
    return str(value or "").strip()


def select_subtitle_identity_face_references(
    clips: Iterable[dict[str, Any]],
    decisions: Mapping[str, Any],
    *,
    trusted_role_names: Iterable[str] | None = None,
    min_clips: int = DEFAULT_FACE_REFERENCE_MIN_CLIPS,
    min_span_seconds: float = DEFAULT_FACE_REFERENCE_MIN_SPAN_SECONDS,
    max_roles: int = DEFAULT_FACE_REFERENCE_MAX_ROLES,
    min_confidence: float = 0.95,
) -> list[dict[str, Any]]:
    """Choose one internal face reference only after independent agreement.

    A name guessed for one shot is not a reference.  The same name must first
    be returned for several clips spread across the timeline.  Diarization IDs
    are deliberately not an identity boundary: edits can split one character
    across several voice clusters.  The local face verifier later keeps only a
    face cluster repeated in independent source clips.
    """

    clip_map = {
        _clip_id(clip.get("clipId")): clip
        for clip in clips or []
        if isinstance(clip, dict) and _clip_id(clip.get("clipId"))
    }
    trusted_roles = {
        str(value or "").strip()
        for value in (trusted_role_names or ())
        if str(value or "").strip()
    }
    grouped: dict[str, list[dict[str, Any]]] = {}
    for clip_id, raw_decision in (decisions.items() if isinstance(decisions, Mapping) else ()):
        clip = clip_map.get(_clip_id(clip_id))
        if not clip or not isinstance(raw_decision, Mapping):
            continue
        role = str(raw_decision.get("identity") or "").strip()
        try:
            confidence = float(raw_decision.get("confidence") or 0.0)
        except (TypeError, ValueError):
            continue
        if (
            not role
            or role == KEEP_IDENTITY
            or (trusted_roles and role not in trusted_roles)
            or confidence < float(min_confidence)
            or is_generic_subtitle_identity_label(role)
            or scene_role_has_source_evidence(role, raw_decision.get("evidence"), clip)
            or not is_usable_subtitle_identity_label(role)
        ):
            continue
        raw_range = clip.get("range") if isinstance(clip.get("range"), Mapping) else {}
        try:
            start_seconds = float(raw_range.get("startSeconds"))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(start_seconds):
            continue
        continuity = clip.get("shotContinuity") if isinstance(clip.get("shotContinuity"), Mapping) else {}
        if str(continuity.get("status") or "") == "verified_first_shot" or continuity.get("verified") is False:
            continue
        speaker = clip.get("speaker") if isinstance(clip.get("speaker"), Mapping) else {}
        speaker_id = str(speaker.get("id") or clip.get("speakerId") or "").strip()
        if not speaker_id:
            continue
        frames = clip.get("identityDecisionFrames")
        if not isinstance(frames, Sequence) or isinstance(frames, (str, bytes)):
            frames = clip.get("representativeFrames")
        usable_frames = [
            frame
            for frame in (frames or [])
            if isinstance(frame, Mapping) and str(frame.get("framePath") or "").strip()
        ]
        if not usable_frames:
            continue
        frame = usable_frames[len(usable_frames) // 2]
        grouped.setdefault(role, []).append(
            {
                "role": role,
                "speakerId": speaker_id,
                "clipId": _clip_id(clip_id),
                "startSeconds": start_seconds,
                "framePath": str(frame.get("framePath") or "").strip(),
                "timestampSeconds": frame.get("timestampSeconds"),
                "confidence": confidence,
            }
        )

    eligible: list[tuple[str, list[dict[str, Any]]]] = []
    required_count = max(2, int(min_clips))
    required_span = max(0.0, float(min_span_seconds))
    for role, candidates in grouped.items():
        candidates.sort(key=lambda item: (item["startSeconds"], item["clipId"]))
        if len(candidates) < required_count:
            continue
        if candidates[-1]["startSeconds"] - candidates[0]["startSeconds"] < required_span:
            continue
        eligible.append((role, candidates))
    eligible.sort(key=lambda item: (-len(item[1]), item[0]))

    references: list[dict[str, Any]] = []
    selected_roles: set[str] = set()
    for role, candidates in eligible:
        if len(references) >= max(1, int(max_roles)):
            break
        if role in selected_roles:
            continue
        anchor = candidates[len(candidates) // 2]
        references.append({
            **anchor,
            "supportingClipCount": len(candidates),
            "supportingClipIds": [item["clipId"] for item in candidates],
            "supportingSpeakerIds": list(dict.fromkeys(item["speakerId"] for item in candidates)),
        })
        selected_roles.add(role)
    return references


def scene_role_has_source_evidence(role: str, evidence: Any, clip: Mapping[str, Any]) -> bool:
    """Accept a scene-specific unnamed role only with a local source citation.

    The model must establish the visual association; a literal citation is
    checked here so a free-form description cannot bypass the name catalog.
    """
    group_role = role in {"众人", "人群", "村民", "士兵们", "观众", "队员们"}
    explicit_role = is_explicit_subtitle_identity_label(role)
    if not isinstance(evidence, Mapping) or (
        is_generic_subtitle_identity_label(role)
        and not explicit_role
        and not group_role
    ):
        return False
    if not re.fullmatch(r"[\u3400-\u9fff]{2,12}", role):
        return False
    if not explicit_role and not group_role and not any(role.endswith(suffix) and len(role) > len(suffix) for suffix in (
        "军官", "士兵", "警卫", "侍卫", "随从", "参谋", "警官", "警察",
        "医生", "护士", "老师", "司机", "服务员", "店员", "工人", "队员",
    )):
        return False
    quote = re.sub(r"\s+", "", str(evidence.get("sourceQuote") or ""))
    if not 3 <= len(quote) <= 80:
        return False
    local_text = "\n".join([
        str(clip.get("localContext") or ""),
        *(str(row.get("text") or "") for row in clip.get("subtitleRows") or [] if isinstance(row, Mapping)),
    ])
    return quote in re.sub(r"\s+", "", local_text) and (not group_role or role in quote)


def _ordered_clip_map(clips: Iterable[dict[str, Any]]) -> tuple[list[str], dict[str, dict[str, Any]]]:
    order: list[str] = []
    mapped: dict[str, dict[str, Any]] = {}
    for raw_clip in clips or []:
        if not isinstance(raw_clip, dict):
            raise ValueError("subtitle identity evidence clip must be an object")
        clip_id = _clip_id(raw_clip.get("clipId"))
        if not clip_id or clip_id in mapped:
            raise ValueError("subtitle identity evidence clips require unique non-empty clipId values")
        order.append(clip_id)
        mapped[clip_id] = dict(raw_clip)
    return order, mapped


def _frame_items(clip: dict[str, Any]) -> list[dict[str, Any]]:
    source = clip.get("representativeFrames")
    if not isinstance(source, Sequence) or isinstance(source, (str, bytes)):
        source = []
    clip_id = _clip_id(clip.get("clipId"))
    frames: list[dict[str, Any]] = []
    for index, raw_frame in enumerate(source, 1):
        if not isinstance(raw_frame, dict):
            continue
        frame_path = str(raw_frame.get("framePath") or "").strip()
        if not frame_path:
            continue
        timestamp = raw_frame.get("timestampSeconds")
        frames.append(
            {
                "frameId": f"{clip_id}:frame:{index:02d}",
                "timestampSeconds": timestamp,
                "framePath": frame_path,
            }
        )
    return frames


def _clip_payload(clip: dict[str, Any]) -> dict[str, Any]:
    frames = _frame_items(clip)
    return {
        "clipId": _clip_id(clip.get("clipId")),
        "requiresVisualIdentity": clip.get("requiresVisualIdentity") is True,
        "speaker": dict(clip.get("speaker") or {}) if isinstance(clip.get("speaker"), dict) else {},
        "range": dict(clip.get("range") or {}) if isinstance(clip.get("range"), dict) else {},
        "text": str(clip.get("text") or "").strip(),
        "subtitleRows": list(clip.get("subtitleRows") or []) if isinstance(clip.get("subtitleRows"), list) else [],
        "frames": frames,
    }


def build_subtitle_identity_visual_request(
    clips: Iterable[dict[str, Any]],
    *,
    retry_clip_ids: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Build the future model payload without binding it to a provider SDK.

    ``frames`` are deliberately local evidence references.  The eventual
    transport can convert them to the provider's ``input_image``/``image_url``
    content parts without allowing this validation layer to send a request.
    """

    order, clip_map = _ordered_clip_map(clips)
    if retry_clip_ids is None:
        selected_ids = order
    else:
        wanted = {_clip_id(value) for value in retry_clip_ids}
        unknown = wanted.difference(clip_map)
        if unknown:
            raise ValueError(f"retry clip IDs are not in the evidence manifest: {sorted(unknown)}")
        selected_ids = [clip_id for clip_id in order if clip_id in wanted]
    return {
        "version": SUBTITLE_IDENTITY_VISUAL_RESOLVER_VERSION,
        "visionInputFormat": {
            "input_image": {"image_url": "transport converts each framePath to an image URL or data URL"}
        },
        "responseContract": {
            "requiredFields": ["clipId", "identity", "confidence", "evidence"],
            "identityValues": [KEEP_IDENTITY, "role name"],
            "exactlyOneDecisionPerClip": True,
            "roleRequiresSameClipFrameEvidence": True,
            "roleMinimumDistinctSameClipFramesWhenAvailable": 2,
            "properNameRequiresTrustedCatalog": True,
            "keepRequiresReason": True,
            "decisionFormat": {
                "clipId": "exact evidence clip ID",
                "identity": "KEEP or a concrete role name",
                "confidence": "number from 0 to 1",
                "evidence": {
                    "frameIds": [
                        "same-clip frame ID; a concrete role must cite two distinct IDs when the clip supplies two or more frames"
                    ],
                    "reason": "visual reasoning",
                },
            },
        },
        "clips": [_clip_payload(clip_map[clip_id]) for clip_id in selected_ids],
    }


def _response_object(response: Any) -> dict[str, Any] | None:
    if isinstance(response, dict):
        return response
    if isinstance(response, str):
        text = response.strip()
        fenced = re.fullmatch(r"```(?:json)?\s*([\s\S]*?)\s*```", text, flags=re.IGNORECASE)
        if fenced:
            text = str(fenced.group(1) or "").strip()
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError):
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def _confidence(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) and 0.0 <= result <= 1.0 else None


def _role_name(value: Any) -> str:
    role = re.sub(r"\s+", " ", str(value or "")).strip()
    if not role or role == KEEP_IDENTITY or not _DECISION_RE.fullmatch(role):
        return ""
    return role if is_usable_subtitle_identity_label(role) else ""


def _matches_forced_source_local_role(clip: Mapping[str, Any], role: str, confidence: float, threshold: float) -> bool:
    """Allow only one evidence-builder local name through without a catalog."""

    if clip.get("forceVisualIdentity") is not True or confidence < threshold:
        return False
    raw_candidates = clip.get("localRoleCandidates")
    if not isinstance(raw_candidates, Sequence) or isinstance(raw_candidates, (str, bytes)):
        return False
    candidates = [_role_name(value) for value in raw_candidates]
    if len(candidates) != 1 or not candidates[0] or is_generic_subtitle_identity_label(candidates[0]):
        return False
    return role == candidates[0]


def _error(errors: list[dict[str, str]], code: str, *, clip_id: str = "", detail: str = "") -> None:
    errors.append({"code": code, "clipId": clip_id, "detail": detail})


_INTEGER_TEXT_RE = re.compile(r"^\+?\d+$")
_HTTP_429_RE = re.compile(r"(?<!\d)429(?!\d)")
_MAX_CONCURRENCY_HEADER_NAMES = (
    "x-max-concurrent-batches",
    "x-max-concurrent-requests",
    "x-ratelimit-concurrent",
    "x-ratelimit-concurrency",
)
_MAX_CONCURRENCY_FIELD_NAMES = (
    "maxConcurrentBatches",
    "maxConcurrentRequests",
    "maxConcurrency",
    "concurrencyLimit",
)


def _strict_nonnegative_integer(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    text = str(value if value is not None else "").strip()
    if not _INTEGER_TEXT_RE.fullmatch(text):
        return None
    return int(text)


def _mapping_or_attribute_value(value: Any, field: str) -> Any:
    if isinstance(value, Mapping):
        return value.get(field)
    return getattr(value, field, None)


def _header_value(headers: Any, name: str) -> Any:
    if isinstance(headers, Mapping):
        target = name.casefold()
        for raw_name, value in headers.items():
            if str(raw_name or "").casefold() == target:
                return value
        return None
    getter = getattr(headers, "get", None)
    if callable(getter):
        return getter(name)
    return None


def _transport_error_contexts(value: Any) -> list[Any]:
    """Return the bounded exception/response chain without retaining secrets."""

    pending = [value]
    contexts: list[Any] = []
    seen: set[int] = set()
    while pending and len(contexts) < 8:
        current = pending.pop(0)
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        contexts.append(current)
        for field in ("__cause__", "__context__", "response", "error"):
            child = _mapping_or_attribute_value(current, field)
            if child is not None and child is not current:
                pending.append(child)
    return contexts


def extract_subtitle_identity_visual_server_throttle(value: Any) -> dict[str, int] | None:
    """Read explicit 429/Retry-After feedback from a transport failure/response.

    Only whitelisted status/header fields are retained.  The resulting compact
    value is safe to attach to attempt diagnostics and pass to the next batch
    plan; it does not contain provider response text, request data, or headers
    other than their parsed numeric rate-limit values.
    """

    status_code: int | None = None
    retry_after_seconds: int | None = None
    max_concurrent_batches: int | None = None
    saw_429_message = False
    for context in _transport_error_contexts(value):
        for field in ("statusCode", "status_code", "status", "code"):
            candidate = _strict_nonnegative_integer(_mapping_or_attribute_value(context, field))
            if candidate is not None and candidate >= 100:
                if status_code is None or candidate == 429:
                    status_code = candidate
                break
        if _HTTP_429_RE.search(str(context or "")):
            saw_429_message = True

        headers = _mapping_or_attribute_value(context, "headers")
        retry_candidate = _strict_nonnegative_integer(_header_value(headers, "Retry-After"))
        if retry_candidate is not None:
            retry_after_seconds = max(retry_after_seconds or 0, retry_candidate)
        for name in _MAX_CONCURRENCY_HEADER_NAMES:
            concurrent_candidate = _strict_nonnegative_integer(_header_value(headers, name))
            if concurrent_candidate is not None and concurrent_candidate > 0:
                max_concurrent_batches = (
                    concurrent_candidate
                    if max_concurrent_batches is None
                    else min(max_concurrent_batches, concurrent_candidate)
                )

        for field in ("retryAfterSeconds", "retry_after_seconds"):
            retry_candidate = _strict_nonnegative_integer(_mapping_or_attribute_value(context, field))
            if retry_candidate is not None:
                retry_after_seconds = max(retry_after_seconds or 0, retry_candidate)
        for field in _MAX_CONCURRENCY_FIELD_NAMES:
            concurrent_candidate = _strict_nonnegative_integer(_mapping_or_attribute_value(context, field))
            if concurrent_candidate is not None and concurrent_candidate > 0:
                max_concurrent_batches = (
                    concurrent_candidate
                    if max_concurrent_batches is None
                    else min(max_concurrent_batches, concurrent_candidate)
                )

    if status_code is None and saw_429_message:
        status_code = 429
    if status_code != 429 and retry_after_seconds is None and max_concurrent_batches is None:
        return None
    raw_signal: dict[str, int] = {}
    if status_code is not None:
        raw_signal["statusCode"] = status_code
    if retry_after_seconds is not None:
        raw_signal["retryAfterSeconds"] = retry_after_seconds
    if max_concurrent_batches is not None:
        raw_signal["maxConcurrentBatches"] = max_concurrent_batches
    return normalise_subtitle_identity_visual_server_throttle(raw_signal)


def validate_subtitle_identity_visual_response(
    response: Any,
    clips: Iterable[dict[str, Any]],
    *,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
    trusted_catalog: SubtitleIdentityCatalog | None = None,
    trusted_role_names: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Validate an exhaustive response and retain only clip-local evidence.

    Individual valid decisions remain observable in ``acceptedDecisions`` so a
    retry can target only failed/low-confidence clips. A free-form personal
    name without a trusted closed-catalog match is converted to ``KEEP``: the
    frames identify a speaker, not the spelling or existence of that name.
    ``ok`` is true only when every requested clip has one valid decision and
    no response-level contract error occurred.
    """

    order, clip_map = _ordered_clip_map(clips)
    trusted_role_keys = {_role_name(value) for value in (trusted_role_names or []) if _role_name(value)}
    threshold = _confidence(min_confidence)
    threshold = DEFAULT_MIN_CONFIDENCE if threshold is None else threshold
    errors: list[dict[str, str]] = []
    failed: set[str] = set()
    accepted: dict[str, dict[str, Any]] = {}
    observed: dict[str, dict[str, Any]] = {}
    downgraded_proper_name_clip_ids: list[str] = []
    payload = _response_object(response)
    if not payload:
        _error(errors, "invalid_response")
        failed.update(order)
        return {
            "ok": False,
            "acceptedDecisions": {},
            "failedClipIds": order,
            "lowConfidenceClipIds": [],
            "errors": errors,
            "clipOrder": order,
            "downgradedProperNameClipIds": [],
        }
    if str(payload.get("version") or "").strip() != SUBTITLE_IDENTITY_VISUAL_RESOLVER_VERSION:
        _error(errors, "unsupported_version")
        failed.update(order)
    decisions = payload.get("decisions")
    if not isinstance(decisions, list):
        _error(errors, "invalid_decisions")
        failed.update(order)
        decisions = []

    received: set[str] = set()
    for raw_decision in decisions:
        if not isinstance(raw_decision, dict):
            _error(errors, "invalid_decision")
            continue
        clip_id = _clip_id(raw_decision.get("clipId"))
        if clip_id not in clip_map:
            _error(errors, "unknown_clip_id", clip_id=clip_id)
            continue
        if clip_id in received:
            _error(errors, "duplicate_clip_id", clip_id=clip_id)
            failed.add(clip_id)
            accepted.pop(clip_id, None)
            continue
        received.add(clip_id)
        identity = str(raw_decision.get("identity") or "").strip()
        confidence = _confidence(raw_decision.get("confidence"))
        evidence = raw_decision.get("evidence")
        if confidence is None:
            _error(errors, "invalid_confidence", clip_id=clip_id)
            failed.add(clip_id)
            continue
        if not isinstance(evidence, dict):
            _error(errors, "invalid_evidence", clip_id=clip_id)
            failed.add(clip_id)
            continue
        reason = str(evidence.get("reason") or "").strip()
        raw_frame_ids = evidence.get("frameIds")
        frame_ids = [str(value or "").strip() for value in raw_frame_ids] if isinstance(raw_frame_ids, list) else []
        if not reason:
            _error(errors, "missing_evidence_reason", clip_id=clip_id)
            failed.add(clip_id)
            continue
        allowed_frame_ids = {frame["frameId"] for frame in _frame_items(clip_map[clip_id])}
        if any(not frame_id or frame_id not in allowed_frame_ids for frame_id in frame_ids):
            _error(errors, "cross_clip_frame_id", clip_id=clip_id)
            failed.add(clip_id)
            continue
        requires_visual_identity = clip_map[clip_id].get("requiresVisualIdentity") is True
        if identity == KEEP_IDENTITY:
            observed[clip_id] = {
                "clipId": clip_id,
                "identity": KEEP_IDENTITY,
                "confidence": confidence,
                "evidence": {"frameIds": frame_ids, "reason": reason},
            }
            if requires_visual_identity:
                _error(errors, "required_identity_unresolved", clip_id=clip_id)
                failed.add(clip_id)
                continue
            accepted[clip_id] = {
                "clipId": clip_id,
                "identity": KEEP_IDENTITY,
                "confidence": confidence,
                "evidence": {"frameIds": frame_ids, "reason": reason},
            }
            continue
        role = _role_name(identity)
        if not role:
            _error(errors, "invalid_role_name", clip_id=clip_id)
            failed.add(clip_id)
            continue
        if (is_generic_subtitle_identity_label(role) and not is_explicit_subtitle_identity_label(role)
                and not scene_role_has_source_evidence(role, evidence, clip_map[clip_id])):
            if requires_visual_identity:
                _error(errors, "required_identity_unresolved", clip_id=clip_id)
                failed.add(clip_id)
                continue
            accepted[clip_id] = {
                "clipId": clip_id,
                "identity": KEEP_IDENTITY,
                "confidence": confidence,
                "evidence": {"frameIds": frame_ids, "reason": "generic_identity_catalog_required"},
            }
            continue
        if not frame_ids:
            _error(errors, "role_without_visual_evidence", clip_id=clip_id)
            failed.add(clip_id)
            continue
        required_frame_count = min(2, len(allowed_frame_ids))
        if len(set(frame_ids)) < required_frame_count:
            if requires_visual_identity:
                _error(errors, "required_identity_unresolved", clip_id=clip_id)
                failed.add(clip_id)
                continue
            accepted[clip_id] = {
                "clipId": clip_id,
                "identity": KEEP_IDENTITY,
                "confidence": confidence,
                "evidence": {
                    "frameIds": frame_ids,
                    "reason": "insufficient_distinct_frame_evidence",
                },
            }
            downgraded_proper_name_clip_ids.append(clip_id)
            continue
        if (
            subtitle_identity_label_requires_trusted_catalog(role)
            and not trusted_catalog_supports_subtitle_identity_label(trusted_catalog, role)
            and role not in trusted_role_keys
            and not _matches_forced_source_local_role(clip_map[clip_id], role, confidence, threshold)
            and not scene_role_has_source_evidence(role, evidence, clip_map[clip_id])
        ):
            # A second model pass would still lack an authoritative cast entry,
            # so keep the line unlabelled instead of retrying a guessed name.
            if requires_visual_identity:
                _error(errors, "required_identity_unresolved", clip_id=clip_id)
                failed.add(clip_id)
                continue
            accepted[clip_id] = {
                "clipId": clip_id,
                "identity": KEEP_IDENTITY,
                "confidence": confidence,
                "evidence": {
                    "frameIds": frame_ids,
                    "reason": "unverified_proper_name_catalog_missing",
                },
            }
            downgraded_proper_name_clip_ids.append(clip_id)
            continue
        accepted[clip_id] = {
            "clipId": clip_id,
            "identity": role,
            "confidence": confidence,
            "evidence": {"frameIds": frame_ids, "reason": reason},
        }
        if evidence.get("sourceQuote"):
            accepted[clip_id]["evidence"]["sourceQuote"] = str(evidence["sourceQuote"])

    for clip_id in order:
        if clip_id not in received:
            _error(errors, "missing_clip_id", clip_id=clip_id)
            failed.add(clip_id)
    for clip_id in list(failed):
        accepted.pop(clip_id, None)
    low_confidence = [
        clip_id
        for clip_id in order
        if clip_id in accepted and accepted[clip_id]["confidence"] < threshold
    ]
    failed_ordered = [clip_id for clip_id in order if clip_id in failed]
    return {
        "ok": not errors and len(accepted) == len(order),
        "acceptedDecisions": {clip_id: accepted[clip_id] for clip_id in order if clip_id in accepted},
        "failedClipIds": failed_ordered,
        "lowConfidenceClipIds": low_confidence,
        "errors": errors,
        "clipOrder": order,
        "downgradedProperNameClipIds": downgraded_proper_name_clip_ids,
        "observedDecisions": observed,
    }


def select_subtitle_identity_visual_retries(validation: dict[str, Any]) -> list[str]:
    """Return failed clips and uncertain concrete identity assignments.

    A validated ``KEEP`` decision has no downstream label mutation.  Retrying a
    low-confidence KEEP merely asks the model to repeat an already-safe no-op,
    so it is deliberately excluded while malformed decisions still retry.
    """

    if not isinstance(validation, dict):
        return []
    retry_ids = {_clip_id(value) for value in (validation.get("failedClipIds") or []) if _clip_id(value)}
    accepted = validation.get("acceptedDecisions")
    accepted = accepted if isinstance(accepted, dict) else {}
    retry_ids.update(
        clip_id
        for value in (validation.get("lowConfidenceClipIds") or [])
        if (clip_id := _clip_id(value))
        and str((accepted.get(clip_id) or {}).get("identity") or "").strip() != KEEP_IDENTITY
    )
    return [clip_id for clip_id in validation.get("clipOrder", []) if clip_id in retry_ids]


def resolve_subtitle_identity_visual_evidence(
    clips: Iterable[dict[str, Any]],
    transport: Callable[[dict[str, Any]], Any],
    *,
    min_confidence: float = DEFAULT_MIN_CONFIDENCE,
    max_retries: int = 0,
    trusted_catalog: SubtitleIdentityCatalog | None = None,
    trusted_role_names: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Resolve evidence through an injected transport without implicit retries."""

    if not callable(transport):
        raise TypeError("subtitle identity visual transport must be callable")
    order, clip_map = _ordered_clip_map(clips)
    validations: list[dict[str, Any]] = []
    decisions: dict[str, dict[str, Any]] = {}
    observed_decisions: dict[str, dict[str, Any]] = {}
    selected_ids = list(order)
    for attempt in range(max(0, int(max_retries)) + 1):
        if not selected_ids:
            break
        payload = build_subtitle_identity_visual_request(clip_map.values(), retry_clip_ids=selected_ids)
        try:
            raw_response = transport(payload)
            validation = validate_subtitle_identity_visual_response(
                raw_response,
                [clip_map[clip_id] for clip_id in selected_ids],
                min_confidence=min_confidence,
                trusted_catalog=trusted_catalog,
                trusted_role_names=trusted_role_names,
            )
            validation["serverThrottle"] = extract_subtitle_identity_visual_server_throttle(raw_response)
        except Exception as error:  # transport boundary: never guess a role after failure
            server_throttle = extract_subtitle_identity_visual_server_throttle(error)
            validation = {
                "ok": False,
                "acceptedDecisions": {},
                "failedClipIds": list(selected_ids),
                "lowConfidenceClipIds": [],
                "errors": [{"code": "transport_error", "clipId": "", "detail": str(error)[:240]}],
                "clipOrder": list(selected_ids),
                "serverThrottle": server_throttle,
            }
        validations.append(validation)
        decisions.update(validation.get("acceptedDecisions") or {})
        observed_decisions.update(validation.get("observedDecisions") or {})
        selected_ids = select_subtitle_identity_visual_retries(validation)
        if attempt >= max(0, int(max_retries)):
            break

    threshold = _confidence(min_confidence)
    threshold = DEFAULT_MIN_CONFIDENCE if threshold is None else threshold
    unresolved = [
        clip_id
        for clip_id in order
        if clip_id not in decisions
        or (
            float(decisions[clip_id].get("confidence") or 0.0) < threshold
            and str(decisions[clip_id].get("identity") or "").strip() != KEEP_IDENTITY
        )
    ]
    return {
        "ok": not unresolved,
        "decisions": {clip_id: decisions[clip_id] for clip_id in order if clip_id in decisions},
        "observedDecisions": {
            clip_id: observed_decisions[clip_id]
            for clip_id in order
            if clip_id in observed_decisions
        },
        "unresolvedClipIds": unresolved,
        "attempts": validations,
        "serverThrottle": merge_subtitle_identity_visual_server_throttles(
            [validation.get("serverThrottle") for validation in validations]
        ),
    }


__all__ = [
    "DEFAULT_MIN_CONFIDENCE",
    "KEEP_IDENTITY",
    "SUBTITLE_IDENTITY_VISUAL_RESOLVER_VERSION",
    "build_subtitle_identity_visual_request",
    "extract_subtitle_identity_visual_server_throttle",
    "resolve_subtitle_identity_visual_evidence",
    "select_subtitle_identity_visual_retries",
    "validate_subtitle_identity_visual_response",
]
