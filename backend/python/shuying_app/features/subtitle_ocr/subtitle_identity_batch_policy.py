# -*- coding: utf-8 -*-
"""Deterministic, bounded scheduling for subtitle-identity vision calls.

The resolver validates decisions for one or more clips, while the bridge owns
the actual model transport.  This module sits between them: it never rewrites
clip evidence or calls a model, but creates balanced, capacity-bounded batches
that the bridge can submit with a bounded worker pool.

The policy intentionally uses the *actual transport image count* when a
caller has it.  For example, after contact-sheet rendering a clip is one
image, even though it still retains three original representative frames for
strict resolver validation.  The clip ceiling remains lower than the image
ceiling because large structured multimodal responses become slow and brittle
before they reach the provider's raw image-count limit.
"""

from __future__ import annotations

import copy
import math
import os
from collections.abc import Iterable, Mapping, Sequence
from typing import Any


SUBTITLE_IDENTITY_BATCH_POLICY_VERSION = "subtitle-identity-batch-policy-v1"
DEFAULT_MAX_IMAGES_PER_BATCH = 24
# Real-video evidence showed that 21 and then 11 contact sheets in one request
# could spend 67-91 seconds and return no valid structured decisions.  Six
# clips keeps the multimodal response small while retaining batched transport.
DEFAULT_MAX_CLIPS_PER_BATCH = 6
DEFAULT_MAX_CONCURRENT_BATCHES = 2
_E2E_TEST_MODE_ENV = "SHUYING_E2E_TEST_MODE"
_E2E_MAX_CONCURRENT_BATCHES_ENV = "SHUYING_SUBTITLE_IDENTITY_E2E_MAX_CONCURRENT_BATCHES"


def resolve_subtitle_identity_e2e_max_concurrent_batches(
    environ: Mapping[str, Any] | None = None,
) -> int:
    """Allow the deliberately higher visual-batch cap in an explicit E2E run.

    Production normally uses the verified two-worker policy.  This legacy
    test hook only permits an explicitly isolated E2E run to select three or
    four workers; normal users never depend on either environment variable.
    The batch planner still applies any server-originated throttle after this
    value and therefore can only reduce it.
    """

    environment = os.environ if environ is None else environ
    if str(environment.get(_E2E_TEST_MODE_ENV) or "").strip() != "1":
        return DEFAULT_MAX_CONCURRENT_BATCHES
    requested = str(environment.get(_E2E_MAX_CONCURRENT_BATCHES_ENV) or "").strip()
    if requested not in {"3", "4"}:
        return DEFAULT_MAX_CONCURRENT_BATCHES
    return int(requested)


def _as_positive_int(value: Any, *, field: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a positive integer")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field} must be a positive integer") from error
    if parsed <= 0 or str(value).strip() not in {str(parsed), f"+{parsed}"}:
        # ``int(1.2)`` and booleans are not safe capacity settings.  Integer
        # strings are useful for configuration, so keep them supported.
        raise ValueError(f"{field} must be a positive integer")
    return parsed


def _as_nonnegative_int(value: Any, *, field: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be a non-negative integer")
    try:
        parsed = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field} must be a non-negative integer") from error
    if parsed < 0 or str(value).strip() not in {str(parsed), f"+{parsed}"}:
        raise ValueError(f"{field} must be a non-negative integer")
    return parsed


def normalise_subtitle_identity_visual_server_throttle(value: Any) -> dict[str, int] | None:
    """Return one trusted, bounded server-throttle signal for this task.

    A provider's ``429`` is an explicit instruction that the present parallel
    envelope is unsafe.  NewAPI's official limiter pairs that status with a
    ``Retry-After`` number of seconds when it has one.  Keep that value for the
    caller to schedule before retrying, and use one worker when the server did
    not provide a more specific concurrency ceiling.  This deliberately never
    treats a request-per-window header as a concurrency limit.
    """

    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise TypeError("server_throttle must be a mapping")

    raw_status = value.get("statusCode")
    status_code: int | None
    if raw_status is None or str(raw_status).strip() == "":
        status_code = None
    else:
        status_code = _as_positive_int(raw_status, field="server throttle statusCode")

    raw_retry_after = value.get("retryAfterSeconds")
    retry_after_seconds: int | None
    if raw_retry_after is None or str(raw_retry_after).strip() == "":
        retry_after_seconds = None
    else:
        retry_after_seconds = _as_nonnegative_int(
            raw_retry_after,
            field="server throttle retryAfterSeconds",
        )

    raw_concurrency = value.get("maxConcurrentBatches")
    max_concurrent_batches: int | None
    if raw_concurrency is None or str(raw_concurrency).strip() == "":
        max_concurrent_batches = None
    else:
        max_concurrent_batches = _as_positive_int(
            raw_concurrency,
            field="server throttle maxConcurrentBatches",
        )

    if status_code != 429 and retry_after_seconds is None and max_concurrent_batches is None:
        raise ValueError("server_throttle must contain a 429, Retry-After, or concurrency limit")
    if max_concurrent_batches is None and (status_code == 429 or retry_after_seconds is not None):
        # A 429/Retry-After says the existing envelope was rejected.  One
        # worker is the only universally safe automatic fallback until a
        # provider supplies a more precise concurrency ceiling.
        max_concurrent_batches = 1

    normalised: dict[str, int] = {}
    if status_code is not None:
        normalised["statusCode"] = status_code
    if retry_after_seconds is not None:
        normalised["retryAfterSeconds"] = retry_after_seconds
    if max_concurrent_batches is not None:
        normalised["maxConcurrentBatches"] = max_concurrent_batches
    return normalised


def merge_subtitle_identity_visual_server_throttles(values: Iterable[Any]) -> dict[str, int] | None:
    """Combine same-task server signals without relaxing any limit."""

    merged: dict[str, int] | None = None
    for value in values or []:
        normalised = normalise_subtitle_identity_visual_server_throttle(value)
        if normalised is None:
            continue
        if merged is None:
            merged = dict(normalised)
            continue
        if normalised.get("statusCode") == 429:
            merged["statusCode"] = 429
        elif "statusCode" not in merged and "statusCode" in normalised:
            merged["statusCode"] = normalised["statusCode"]
        if "retryAfterSeconds" in normalised:
            merged["retryAfterSeconds"] = max(
                int(merged.get("retryAfterSeconds") or 0),
                normalised["retryAfterSeconds"],
            )
        if "maxConcurrentBatches" in normalised:
            merged["maxConcurrentBatches"] = min(
                int(merged.get("maxConcurrentBatches") or normalised["maxConcurrentBatches"]),
                normalised["maxConcurrentBatches"],
            )
    return merged


def _clip_id(value: Any) -> str:
    return str(value or "").strip()


def _frame_evidence(clip: Mapping[str, Any]) -> dict[str, Any]:
    """Mirror resolver frame-ID rules without modifying its implementation."""

    raw_frames = clip.get("frames")
    source_name = "frames"
    if not isinstance(raw_frames, Sequence) or isinstance(raw_frames, (str, bytes)):
        raw_frames = clip.get("representativeFrames")
        source_name = "representativeFrames"
    if not isinstance(raw_frames, Sequence) or isinstance(raw_frames, (str, bytes)):
        raw_frames = []
    clip_id = _clip_id(clip.get("clipId"))
    frame_ids: list[str] = []
    frame_paths: list[str] = []
    for source_index, raw_frame in enumerate(raw_frames, 1):
        if not isinstance(raw_frame, Mapping):
            continue
        path = str(raw_frame.get("framePath") or "").strip()
        if not path:
            continue
        frame_ids.append(f"{clip_id}:frame:{source_index:02d}")
        frame_paths.append(path)
    return {
        "source": source_name,
        "frameIds": frame_ids,
        "framePaths": frame_paths,
        "frameCount": len(frame_ids),
    }


def _default_transport_image_count(clip: Mapping[str, Any], evidence: Mapping[str, Any]) -> int:
    """Count the images the transport will attach when no override is known."""

    image_paths = clip.get("visionImagePaths")
    if isinstance(image_paths, Sequence) and not isinstance(image_paths, (str, bytes)):
        return sum(1 for path in image_paths if str(path or "").strip())
    return int(evidence["frameCount"])


def _normalise_image_count_overrides(
    value: Mapping[str, Any] | None,
    clip_ids: Sequence[str],
) -> dict[str, int]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise TypeError("transport_image_counts must be a mapping keyed by clipId")
    known = set(clip_ids)
    normalised: dict[str, int] = {}
    for raw_clip_id, raw_count in value.items():
        clip_id = _clip_id(raw_clip_id)
        if not clip_id:
            raise ValueError("transport_image_counts contains an empty clipId")
        if clip_id in normalised:
            raise ValueError(f"transport_image_counts contains duplicate clipId: {clip_id}")
        normalised[clip_id] = _as_nonnegative_int(raw_count, field=f"transport image count for {clip_id}")
    unknown = sorted(set(normalised).difference(known))
    if unknown:
        raise ValueError(f"transport_image_counts has unknown clip IDs: {unknown}")
    return normalised


def _normalise_clips(
    clips: Iterable[dict[str, Any]],
    transport_image_counts: Mapping[str, Any] | None,
) -> list[dict[str, Any]]:
    if isinstance(clips, (str, bytes, Mapping)):
        raise TypeError("subtitle identity clips must be an iterable of objects")
    source: list[dict[str, Any]] = []
    seen: set[str] = set()
    for source_index, raw_clip in enumerate(clips or [], 1):
        if not isinstance(raw_clip, Mapping):
            raise ValueError("subtitle identity evidence clip must be an object")
        clip = copy.deepcopy(dict(raw_clip))
        clip_id = _clip_id(clip.get("clipId"))
        if not clip_id or clip_id in seen:
            raise ValueError("subtitle identity evidence clips require unique non-empty clipId values")
        seen.add(clip_id)
        source.append({"sourceIndex": source_index, "clipId": clip_id, "clip": clip})

    overrides = _normalise_image_count_overrides(transport_image_counts, [item["clipId"] for item in source])
    for item in source:
        evidence = _frame_evidence(item["clip"])
        transport_count = overrides.get(item["clipId"], _default_transport_image_count(item["clip"], evidence))
        item["frameEvidence"] = evidence
        item["transportImageCount"] = transport_count
    return source


def _try_weighted_schedule(
    items: Sequence[dict[str, Any]],
    quotas: Sequence[int],
    *,
    max_images_per_batch: int,
) -> list[list[dict[str, Any]]] | None:
    """Place high-image clips first into the least-loaded eligible batch.

    Quotas always sum to the input size, so a successful packing also proves
    that clip-count batch sizes differ by at most one.  Sorting inside each
    resulting batch by source order preserves stable prompt ordering.
    """

    batches: list[list[dict[str, Any]]] = [[] for _ in quotas]
    image_totals = [0 for _ in quotas]
    weighted = sorted(
        items,
        key=lambda item: (-int(item["transportImageCount"]), int(item["sourceIndex"]), item["clipId"]),
    )
    for item in weighted:
        image_count = int(item["transportImageCount"])
        candidates = [
            index
            for index, quota in enumerate(quotas)
            if len(batches[index]) < quota and image_totals[index] + image_count <= max_images_per_batch
        ]
        if not candidates:
            return None
        chosen = min(
            candidates,
            key=lambda index: (image_totals[index], len(batches[index]), index),
        )
        batches[chosen].append(item)
        image_totals[chosen] += image_count
    if any(len(batch) != quotas[index] for index, batch in enumerate(batches)):
        return None
    return [sorted(batch, key=lambda item: int(item["sourceIndex"])) for batch in batches]


def _balanced_batches(
    items: Sequence[dict[str, Any]],
    *,
    max_clips_per_batch: int,
    max_images_per_batch: int,
) -> list[list[dict[str, Any]]]:
    if not items:
        return []
    too_large = [item["clipId"] for item in items if int(item["transportImageCount"]) > max_images_per_batch]
    if too_large:
        raise ValueError(
            "a subtitle identity clip cannot fit max_images_per_batch: " + ", ".join(sorted(too_large))
        )
    total_images = sum(int(item["transportImageCount"]) for item in items)
    minimum_batches = max(
        math.ceil(len(items) / max_clips_per_batch),
        math.ceil(total_images / max_images_per_batch),
        1,
    )
    for batch_count in range(minimum_batches, len(items) + 1):
        base_size, extra_slots = divmod(len(items), batch_count)
        quotas = [base_size + (1 if index < extra_slots else 0) for index in range(batch_count)]
        if max(quotas) > max_clips_per_batch:
            continue
        scheduled = _try_weighted_schedule(
            items,
            quotas,
            max_images_per_batch=max_images_per_batch,
        )
        if scheduled is not None:
            return scheduled
    # The per-item guard above means this should be unreachable.  Retaining an
    # explicit exception prevents silently sending an unbounded batch if a new
    # input shape invalidates that invariant.
    raise ValueError("subtitle identity clips cannot be scheduled within configured batch limits")


def _speaker_grouped_batches(
    items: Sequence[dict[str, Any]],
    *,
    max_clips_per_batch: int,
    max_images_per_batch: int,
) -> list[list[dict[str, Any]]]:
    """Keep same-speaker clips together so the visual model can compare them.

    The ordinary weighted scheduler deliberately balances image payloads.  That
    is useful for generic vision work, but it separates the three evidence
    clips belonging to one diarized voice across different requests.  A
    speaker-local pass lets one request see two clips from the same voice and
    make a consistent identity decision.  Leftover single clips are packed
    together afterwards so the request count does not grow for speakers with
    an odd number of samples.
    """

    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        clip = item.get("clip") if isinstance(item, dict) else {}
        speaker = clip.get("speaker") if isinstance(clip, Mapping) else {}
        speaker_id = _clip_id(speaker.get("id")) if isinstance(speaker, Mapping) else ""
        key = speaker_id or f"__clip__{item.get('sourceIndex', 0)}"
        grouped.setdefault(key, []).append(item)

    ordered_groups = sorted(
        grouped.values(),
        key=lambda group: min(int(item.get("sourceIndex", 0)) for item in group),
    )
    same_speaker_chunks: list[list[dict[str, Any]]] = []
    singletons: list[dict[str, Any]] = []
    for group in ordered_groups:
        group = sorted(group, key=lambda item: int(item.get("sourceIndex", 0)))
        current: list[dict[str, Any]] = []
        current_images = 0
        for item in group:
            image_count = int(item["transportImageCount"])
            if image_count > max_images_per_batch:
                raise ValueError(
                    "a subtitle identity clip cannot fit max_images_per_batch: "
                    + str(item["clipId"])
                )
            if (
                current
                and (
                    len(current) >= max_clips_per_batch
                    or current_images + image_count > max_images_per_batch
                )
            ):
                if len(current) == 1:
                    singletons.extend(current)
                else:
                    same_speaker_chunks.append(current)
                current = []
                current_images = 0
            current.append(item)
            current_images += image_count
        if current:
            if len(current) == 1:
                singletons.extend(current)
            else:
                same_speaker_chunks.append(current)

    packed_singletons: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    current_images = 0
    for item in sorted(singletons, key=lambda value: int(value.get("sourceIndex", 0))):
        image_count = int(item["transportImageCount"])
        if (
            current
            and (
                len(current) >= max_clips_per_batch
                or current_images + image_count > max_images_per_batch
            )
        ):
            packed_singletons.append(current)
            current = []
            current_images = 0
        current.append(item)
        current_images += image_count
    if current:
        packed_singletons.append(current)

    batches = same_speaker_chunks + packed_singletons
    return sorted(
        [sorted(batch, key=lambda item: int(item.get("sourceIndex", 0))) for batch in batches],
        key=lambda batch: min(int(item.get("sourceIndex", 0)) for item in batch),
    )


def build_subtitle_identity_visual_batch_plan(
    clips: Iterable[dict[str, Any]],
    *,
    transport_image_counts: Mapping[str, Any] | None = None,
    max_clips_per_batch: int = DEFAULT_MAX_CLIPS_PER_BATCH,
    max_images_per_batch: int = DEFAULT_MAX_IMAGES_PER_BATCH,
    max_concurrent_batches: int = DEFAULT_MAX_CONCURRENT_BATCHES,
    server_throttle: Mapping[str, Any] | None = None,
    group_by_speaker: bool = False,
) -> dict[str, Any]:
    """Return a deterministic plan for parallel subtitle-identity calls.

    ``transport_image_counts`` is optional and keyed by the strict evidence
    ``clipId``.  Pass ``1`` for each contact-sheet clip and the fallback frame
    count for clips without a contact sheet.  Contact-sheet clips share the
    same 24-image envelope instead of being split by the old eight-clip cap.
    The returned ``batches`` can be consumed directly:

    .. code-block:: python

        plan = build_subtitle_identity_visual_batch_plan(manifests, transport_image_counts=counts)
        workers = min(plan["maxConcurrentBatches"], plan["batchCount"])
        # submit resolve_subtitle_identity_visual_evidence(batch["clips"], ...)

    Every returned clip is a deep copy of the input clip plus read-only plan
    metadata under ``frameEvidence``; resolver-compatible frame IDs are kept
    intact and no source frame is dropped.

    ``server_throttle`` is the resolver's same-task, server-originated 429 /
    ``Retry-After`` signal.  It can only reduce the caller's requested
    parallelism.  The retry delay is retained as plan metadata for the
    execution layer; this policy deliberately does not sleep or discard
    batches.
    """

    clip_limit = _as_positive_int(max_clips_per_batch, field="max_clips_per_batch")
    image_limit = _as_positive_int(max_images_per_batch, field="max_images_per_batch")
    concurrency_limit = _as_positive_int(max_concurrent_batches, field="max_concurrent_batches")
    normalised_server_throttle = normalise_subtitle_identity_visual_server_throttle(server_throttle)
    if normalised_server_throttle is not None:
        concurrency_limit = min(
            concurrency_limit,
            normalised_server_throttle["maxConcurrentBatches"],
        )
    items = _normalise_clips(clips, transport_image_counts)
    has_complete_speaker_ids = all(
        isinstance(item.get("clip"), Mapping)
        and isinstance(item["clip"].get("speaker"), Mapping)
        and bool(_clip_id(item["clip"]["speaker"].get("id")))
        for item in items
    )
    use_speaker_grouping = bool(group_by_speaker and has_complete_speaker_ids)
    scheduled = (
        _speaker_grouped_batches(
            items,
            max_clips_per_batch=clip_limit,
            max_images_per_batch=image_limit,
        )
        if use_speaker_grouping
        else _balanced_batches(
            items,
            max_clips_per_batch=clip_limit,
            max_images_per_batch=image_limit,
        )
    )

    batches: list[dict[str, Any]] = []
    for sequence, batch_items in enumerate(scheduled, 1):
        clip_ids = [str(item["clipId"]) for item in batch_items]
        clips_with_evidence: list[dict[str, Any]] = []
        clip_evidence: list[dict[str, Any]] = []
        for item in batch_items:
            clip = copy.deepcopy(item["clip"])
            evidence = copy.deepcopy(item["frameEvidence"])
            evidence["transportImageCount"] = int(item["transportImageCount"])
            clip["frameEvidence"] = copy.deepcopy(evidence)
            clips_with_evidence.append(clip)
            clip_evidence.append({"clipId": item["clipId"], **evidence})
        batches.append(
            {
                "batchId": f"subtitle-identity-vision-batch-{sequence:02d}",
                "sequence": sequence,
                "clipIds": clip_ids,
                "clipCount": len(clip_ids),
                "imageCount": sum(int(item["transportImageCount"]) for item in batch_items),
                "clipEvidence": clip_evidence,
                "clips": clips_with_evidence,
            }
        )

    plan = {
        "version": SUBTITLE_IDENTITY_BATCH_POLICY_VERSION,
        "maxClipsPerBatch": clip_limit,
        "maxImagesPerBatch": image_limit,
        "maxConcurrentBatches": concurrency_limit,
        "serverThrottle": copy.deepcopy(normalised_server_throttle),
        "retryAfterSeconds": (
            normalised_server_throttle.get("retryAfterSeconds")
            if normalised_server_throttle is not None
            else None
        ),
        "sourceClipIds": [item["clipId"] for item in items],
        "totalClipCount": len(items),
        "totalImageCount": sum(int(item["transportImageCount"]) for item in items),
        "batchCount": len(batches),
        "executionWaves": math.ceil(len(batches) / concurrency_limit) if batches else 0,
        "batchGrouping": "speaker-local-v1" if use_speaker_grouping else "balanced-weighted-v1",
        "batches": batches,
    }
    validation = validate_subtitle_identity_visual_batch_plan(plan)
    if not validation["ok"]:
        raise ValueError(f"generated invalid subtitle identity batch plan: {validation['errors']}")
    return plan


def validate_subtitle_identity_visual_batch_plan(plan: Any) -> dict[str, Any]:
    """Verify plan IDs, evidence references, and every configured bound."""

    errors: list[dict[str, str]] = []

    def add(code: str, *, batch_id: str = "", clip_id: str = "", detail: str = "") -> None:
        errors.append({"code": code, "batchId": batch_id, "clipId": clip_id, "detail": detail})

    if not isinstance(plan, Mapping):
        add("invalid_plan")
        return {"ok": False, "errors": errors}
    if str(plan.get("version") or "").strip() != SUBTITLE_IDENTITY_BATCH_POLICY_VERSION:
        add("unsupported_version")
    try:
        clip_limit = _as_positive_int(plan.get("maxClipsPerBatch"), field="maxClipsPerBatch")
        image_limit = _as_positive_int(plan.get("maxImagesPerBatch"), field="maxImagesPerBatch")
        concurrency_limit = _as_positive_int(plan.get("maxConcurrentBatches"), field="maxConcurrentBatches")
    except ValueError as error:
        add("invalid_limits", detail=str(error))
        clip_limit = image_limit = concurrency_limit = 0
    try:
        server_throttle = normalise_subtitle_identity_visual_server_throttle(plan.get("serverThrottle"))
    except (TypeError, ValueError) as error:
        add("invalid_server_throttle", detail=str(error))
        server_throttle = None
    if server_throttle is not None:
        if plan.get("serverThrottle") != server_throttle:
            add("unnormalised_server_throttle")
        if concurrency_limit > server_throttle["maxConcurrentBatches"]:
            add("server_concurrency_limit_exceeded")
        if plan.get("retryAfterSeconds") != server_throttle.get("retryAfterSeconds"):
            add("retry_after_mismatch")
    elif plan.get("retryAfterSeconds") is not None:
        add("unexpected_retry_after")
    source_ids = plan.get("sourceClipIds")
    if not isinstance(source_ids, list):
        add("invalid_source_clip_ids")
        source_ids = []
    source_ids = [_clip_id(value) for value in source_ids]
    if any(not clip_id for clip_id in source_ids) or len(set(source_ids)) != len(source_ids):
        add("invalid_source_clip_ids")
    batches = plan.get("batches")
    if not isinstance(batches, list):
        add("invalid_batches")
        batches = []

    seen_batch_ids: set[str] = set()
    seen_clip_ids: set[str] = set()
    total_images = 0
    for expected_sequence, raw_batch in enumerate(batches, 1):
        if not isinstance(raw_batch, Mapping):
            add("invalid_batch")
            continue
        batch_id = str(raw_batch.get("batchId") or "").strip()
        if not batch_id or batch_id in seen_batch_ids:
            add("duplicate_batch_id", batch_id=batch_id)
        seen_batch_ids.add(batch_id)
        expected_batch_id = f"subtitle-identity-vision-batch-{expected_sequence:02d}"
        if batch_id != expected_batch_id:
            add("unexpected_batch_id", batch_id=batch_id, detail=expected_batch_id)
        clip_ids = raw_batch.get("clipIds")
        clips = raw_batch.get("clips")
        evidence_rows = raw_batch.get("clipEvidence")
        if not isinstance(clip_ids, list) or not isinstance(clips, list) or not isinstance(evidence_rows, list):
            add("invalid_batch_payload", batch_id=batch_id)
            continue
        normalised_ids = [_clip_id(value) for value in clip_ids]
        if not normalised_ids or len(normalised_ids) != len(clips) or len(normalised_ids) != len(evidence_rows):
            add("mismatched_batch_payload", batch_id=batch_id)
            continue
        if len(normalised_ids) > clip_limit:
            add("clip_limit_exceeded", batch_id=batch_id)
        batch_images = 0
        for position, clip_id in enumerate(normalised_ids):
            if not clip_id:
                add("empty_clip_id", batch_id=batch_id)
                continue
            if clip_id in seen_clip_ids:
                add("duplicate_clip_id", batch_id=batch_id, clip_id=clip_id)
            seen_clip_ids.add(clip_id)
            clip = clips[position]
            evidence = evidence_rows[position]
            if not isinstance(clip, Mapping) or _clip_id(clip.get("clipId")) != clip_id:
                add("clip_id_mismatch", batch_id=batch_id, clip_id=clip_id)
                continue
            if not isinstance(evidence, Mapping) or _clip_id(evidence.get("clipId")) != clip_id:
                add("evidence_clip_id_mismatch", batch_id=batch_id, clip_id=clip_id)
                continue
            expected_evidence = _frame_evidence(clip)
            supplied_frame_ids = evidence.get("frameIds")
            if supplied_frame_ids != expected_evidence["frameIds"]:
                add("frame_evidence_mismatch", batch_id=batch_id, clip_id=clip_id)
            try:
                image_count = _as_nonnegative_int(
                    evidence.get("transportImageCount"),
                    field=f"transport image count for {clip_id}",
                )
            except ValueError:
                add("invalid_image_count", batch_id=batch_id, clip_id=clip_id)
                image_count = 0
            batch_images += image_count
        if raw_batch.get("clipCount") != len(normalised_ids):
            add("clip_count_mismatch", batch_id=batch_id)
        if raw_batch.get("imageCount") != batch_images:
            add("image_count_mismatch", batch_id=batch_id)
        if batch_images > image_limit:
            add("image_limit_exceeded", batch_id=batch_id)
        total_images += batch_images

    if set(source_ids) != seen_clip_ids:
        add("source_clip_coverage_mismatch")
    if plan.get("totalClipCount") != len(source_ids):
        add("total_clip_count_mismatch")
    if plan.get("totalImageCount") != total_images:
        add("total_image_count_mismatch")
    if plan.get("batchCount") != len(batches):
        add("batch_count_mismatch")
    return {"ok": not errors, "errors": errors}


__all__ = [
    "DEFAULT_MAX_CLIPS_PER_BATCH",
    "DEFAULT_MAX_CONCURRENT_BATCHES",
    "DEFAULT_MAX_IMAGES_PER_BATCH",
    "SUBTITLE_IDENTITY_BATCH_POLICY_VERSION",
    "build_subtitle_identity_visual_batch_plan",
    "merge_subtitle_identity_visual_server_throttles",
    "normalise_subtitle_identity_visual_server_throttle",
    "resolve_subtitle_identity_e2e_max_concurrent_batches",
    "validate_subtitle_identity_visual_batch_plan",
]
