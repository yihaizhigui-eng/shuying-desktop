# -*- coding: utf-8 -*-
"""Immutable task-level routing locks for visual-model work.

The lock follows the explicit-model contracts used by the official Google
Gen AI and OpenAI SDKs, and deliberately does not expose LiteLLM-style model
fallback routing.  A task resolves one provider/model/protocol/capability
route, then every later request and resume must match that exact route.

References:
* https://github.com/googleapis/python-genai
* https://github.com/openai/openai-python
* https://github.com/BerriAI/litellm
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any


LOCK_VERSION = 1
SELECTION_MANUAL = "manual"
SELECTION_AUTO = "auto"
_SELECTION_MODES = frozenset({SELECTION_MANUAL, SELECTION_AUTO})
_ROUTE_FIELDS = (
    "provider_identity",
    "selected_model",
    "protocol",
    "capability_route",
)


class VisionTaskLockError(RuntimeError):
    """Base error for task-level visual-model locking."""


class VisionTaskNotLockedError(VisionTaskLockError):
    """Raised when a route is validated before the task has been locked."""


class VisionTaskAutoResolutionError(VisionTaskLockError):
    """Raised when the task's one permitted automatic resolution fails."""


class VisionTaskDriftError(VisionTaskLockError):
    """Raised before transport when any locked routing identity changes."""

    def __init__(
        self,
        task_id: str,
        differences: Mapping[str, tuple[str, str]],
    ) -> None:
        copied = {
            str(field): (str(values[0]), str(values[1]))
            for field, values in differences.items()
        }
        self.task_id = str(task_id)
        self.differences = MappingProxyType(copied)
        details = "; ".join(
            f"{field}: locked={locked!r}, requested={requested!r}"
            for field, (locked, requested) in copied.items()
        )
        super().__init__(
            f"visual model route drift for task {self.task_id!r}; {details}. "
            "The task is locked and model fallback is forbidden."
        )


def _required_text(value: Any, field: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{field} must be a non-empty value")
    return text


def _canonical_json(value: Any, field: str) -> str:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        )
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field} must contain JSON-compatible identity data") from error


def _canonical_identity(value: Any, field: str) -> str:
    if isinstance(value, str):
        return _required_text(value, field)
    if isinstance(value, Mapping):
        if not value:
            raise ValueError(f"{field} must be a non-empty value")
        return _canonical_json(dict(value), field)
    raise TypeError(f"{field} must be a non-empty string or mapping")


def _selection_mode(value: Any) -> str:
    mode = _required_text(value, "selection_mode").casefold()
    if mode not in _SELECTION_MODES:
        expected = ", ".join(sorted(_SELECTION_MODES))
        raise ValueError(f"selection_mode must be one of: {expected}")
    return mode


@dataclass(frozen=True, slots=True)
class VisionTaskSelection:
    """The immutable provider and transport route selected for one task."""

    task_id: str
    provider_identity: str
    selected_model: str
    protocol: str
    capability_route: str
    selection_mode: str = SELECTION_MANUAL
    lock_version: int = LOCK_VERSION

    def __post_init__(self) -> None:
        object.__setattr__(self, "task_id", _required_text(self.task_id, "task_id"))
        object.__setattr__(
            self,
            "provider_identity",
            _canonical_identity(self.provider_identity, "provider_identity"),
        )
        object.__setattr__(
            self,
            "selected_model",
            _required_text(self.selected_model, "selected_model"),
        )
        object.__setattr__(self, "protocol", _required_text(self.protocol, "protocol"))
        object.__setattr__(
            self,
            "capability_route",
            _canonical_identity(self.capability_route, "capability_route"),
        )
        object.__setattr__(self, "selection_mode", _selection_mode(self.selection_mode))
        if int(self.lock_version) != LOCK_VERSION:
            raise ValueError(
                f"unsupported vision task lock version {self.lock_version!r}; "
                f"expected {LOCK_VERSION}"
            )
        object.__setattr__(self, "lock_version", LOCK_VERSION)

    @property
    def selected_visual_model(self) -> str:
        """Explicit alias used by video-recognition callers."""

        return self.selected_model

    @property
    def fingerprint(self) -> str:
        payload = json.dumps(
            self.to_dict(),
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        return {
            "lock_version": self.lock_version,
            "task_id": self.task_id,
            "provider_identity": self.provider_identity,
            "selected_model": self.selected_model,
            "protocol": self.protocol,
            "capability_route": self.capability_route,
            "selection_mode": self.selection_mode,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "VisionTaskSelection":
        if not isinstance(payload, Mapping):
            raise TypeError("vision task lock snapshot must be a mapping")
        return cls(
            lock_version=payload.get("lock_version", LOCK_VERSION),
            task_id=payload.get("task_id", ""),
            provider_identity=payload.get("provider_identity", ""),
            selected_model=payload.get(
                "selected_model",
                payload.get("selected_visual_model", ""),
            ),
            protocol=payload.get("protocol", ""),
            capability_route=payload.get("capability_route", ""),
            selection_mode=payload.get("selection_mode", SELECTION_MANUAL),
        )


def _build_selection(
    *,
    task_id: Any,
    provider_identity: Any,
    selected_model: Any,
    protocol: Any,
    capability_route: Any,
    selection_mode: str,
) -> VisionTaskSelection:
    return VisionTaskSelection(
        task_id=_required_text(task_id, "task_id"),
        provider_identity=_canonical_identity(provider_identity, "provider_identity"),
        selected_model=_required_text(selected_model, "selected_model"),
        protocol=_required_text(protocol, "protocol"),
        capability_route=_canonical_identity(capability_route, "capability_route"),
        selection_mode=selection_mode,
    )


def _selection_from_auto_result(task_id: str, result: Any) -> VisionTaskSelection:
    if isinstance(result, VisionTaskSelection):
        if result.task_id != task_id:
            raise ValueError(
                f"automatic resolver returned task_id {result.task_id!r}; "
                f"expected {task_id!r}"
            )
        return _build_selection(
            task_id=task_id,
            provider_identity=result.provider_identity,
            selected_model=result.selected_model,
            protocol=result.protocol,
            capability_route=result.capability_route,
            selection_mode=SELECTION_AUTO,
        )
    if not isinstance(result, Mapping):
        raise TypeError(
            "automatic resolver must return VisionTaskSelection or one route mapping"
        )
    returned_task_id = str(result.get("task_id") or "").strip()
    if returned_task_id and returned_task_id != task_id:
        raise ValueError(
            f"automatic resolver returned task_id {returned_task_id!r}; "
            f"expected {task_id!r}"
        )
    return _build_selection(
        task_id=task_id,
        provider_identity=result.get("provider_identity"),
        selected_model=result.get(
            "selected_model",
            result.get("selected_visual_model"),
        ),
        protocol=result.get("protocol"),
        capability_route=result.get("capability_route"),
        selection_mode=SELECTION_AUTO,
    )


class VisionTaskLock:
    """Thread-safe, fail-closed visual-model lock for exactly one task."""

    def __init__(
        self,
        task_id: Any,
        *,
        snapshot: VisionTaskSelection | Mapping[str, Any] | None = None,
    ) -> None:
        self._task_id = _required_text(task_id, "task_id")
        self._mutex = threading.RLock()
        self._selection: VisionTaskSelection | None = None
        self._auto_resolution_attempted = False
        self._auto_resolution_error: VisionTaskAutoResolutionError | None = None
        if snapshot is not None:
            restored = (
                snapshot
                if isinstance(snapshot, VisionTaskSelection)
                else VisionTaskSelection.from_dict(snapshot)
            )
            if restored.task_id != self._task_id:
                raise ValueError(
                    f"snapshot task_id {restored.task_id!r} does not match "
                    f"lock task_id {self._task_id!r}"
                )
            self._selection = restored
            self._auto_resolution_attempted = restored.selection_mode == SELECTION_AUTO

    @property
    def task_id(self) -> str:
        return self._task_id

    @property
    def is_locked(self) -> bool:
        with self._mutex:
            return self._selection is not None

    @property
    def selection(self) -> VisionTaskSelection:
        with self._mutex:
            if self._selection is None:
                raise VisionTaskNotLockedError(
                    f"visual model route for task {self._task_id!r} is not locked"
                )
            return self._selection

    @property
    def snapshot(self) -> dict[str, Any]:
        return self.selection.to_dict()

    def _accept_or_reject(self, requested: VisionTaskSelection) -> VisionTaskSelection:
        current = self._selection
        if current is None:
            self._selection = requested
            return requested
        differences: dict[str, tuple[str, str]] = {}
        for field in (*_ROUTE_FIELDS, "selection_mode"):
            locked_value = str(getattr(current, field))
            requested_value = str(getattr(requested, field))
            if locked_value != requested_value:
                differences[field] = (locked_value, requested_value)
        if differences:
            raise VisionTaskDriftError(self._task_id, differences)
        return current

    def bind_manual(
        self,
        *,
        provider_identity: Any,
        selected_model: Any,
        protocol: Any,
        capability_route: Any,
    ) -> VisionTaskSelection:
        """Lock an explicit user selection, or verify an identical repeat."""

        requested = _build_selection(
            task_id=self._task_id,
            provider_identity=provider_identity,
            selected_model=selected_model,
            protocol=protocol,
            capability_route=capability_route,
            selection_mode=SELECTION_MANUAL,
        )
        with self._mutex:
            return self._accept_or_reject(requested)

    bind = bind_manual

    def resolve_auto_once(
        self,
        resolver: Callable[[], VisionTaskSelection | Mapping[str, Any]],
    ) -> VisionTaskSelection:
        """Run automatic selection once at task start and permanently lock it.

        The resolver returns one route, never a candidate list.  A failed first
        resolution is remembered and re-raised; a second resolver is not run.
        """

        if not callable(resolver):
            raise TypeError("automatic visual-model resolver must be callable")
        with self._mutex:
            if self._selection is not None:
                if self._selection.selection_mode != SELECTION_AUTO:
                    raise VisionTaskDriftError(
                        self._task_id,
                        {"selection_mode": (self._selection.selection_mode, SELECTION_AUTO)},
                    )
                return self._selection
            if self._auto_resolution_attempted:
                if self._auto_resolution_error is not None:
                    raise self._auto_resolution_error
                raise VisionTaskAutoResolutionError(
                    f"automatic visual-model resolution for task {self._task_id!r} "
                    "was already attempted"
                )

            self._auto_resolution_attempted = True
            try:
                requested = _selection_from_auto_result(self._task_id, resolver())
            except Exception as error:
                failure = VisionTaskAutoResolutionError(
                    f"automatic visual-model resolution failed for task "
                    f"{self._task_id!r}; no fallback model was attempted: {error}"
                )
                self._auto_resolution_error = failure
                raise failure from error
            self._selection = requested
            return requested

    def assert_matches(
        self,
        *,
        provider_identity: Any,
        selected_model: Any,
        protocol: Any,
        capability_route: Any,
    ) -> VisionTaskSelection:
        """Validate a request or resume route without mutating the lock."""

        with self._mutex:
            current = self.selection
            requested_values = {
                "provider_identity": _canonical_identity(
                    provider_identity,
                    "provider_identity",
                ),
                "selected_model": _required_text(selected_model, "selected_model"),
                "protocol": _required_text(protocol, "protocol"),
                "capability_route": _canonical_identity(
                    capability_route,
                    "capability_route",
                ),
            }
            differences = {
                field: (str(getattr(current, field)), str(requested))
                for field, requested in requested_values.items()
                if str(getattr(current, field)) != str(requested)
            }
            if differences:
                raise VisionTaskDriftError(self._task_id, differences)
            return current

    validate_request = assert_matches

    @classmethod
    def from_snapshot(cls, snapshot: Mapping[str, Any]) -> "VisionTaskLock":
        restored = VisionTaskSelection.from_dict(snapshot)
        return cls(restored.task_id, snapshot=restored)


# Readable aliases for callers that use model-first naming.
TaskVisionModelLock = VisionTaskLock
VisionTaskModelDriftError = VisionTaskDriftError


__all__ = [
    "LOCK_VERSION",
    "SELECTION_AUTO",
    "SELECTION_MANUAL",
    "TaskVisionModelLock",
    "VisionTaskAutoResolutionError",
    "VisionTaskDriftError",
    "VisionTaskLock",
    "VisionTaskLockError",
    "VisionTaskModelDriftError",
    "VisionTaskNotLockedError",
    "VisionTaskSelection",
]
