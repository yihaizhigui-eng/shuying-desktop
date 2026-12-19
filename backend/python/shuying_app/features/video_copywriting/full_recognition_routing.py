# -*- coding: utf-8 -*-
"""Immutable provider and transport routing for one recognition task."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Mapping


BUCKET_MODE_WITH_BUCKET = "with_bucket"
BUCKET_MODE_WITHOUT_BUCKET = "without_bucket"


class VideoRecognitionRouteDriftError(RuntimeError):
    """Raised before media work when a preflight route has changed."""

    def __init__(self, task_id: str, differences: Mapping[str, tuple[str, str]]):
        self.task_id = str(task_id)
        self.differences = dict(differences)
        details = "; ".join(
            f"{field}: locked={locked!r}, requested={requested!r}"
            for field, (locked, requested) in self.differences.items()
        )
        super().__init__(
            f"视频识别任务 {self.task_id!r} 的预检路线发生变化：{details}。"
            "已停止识别，不会自动换厂商、换协议、换模型或切换存储桶模式。"
        )


def _required_text(value: Any, field_name: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(f"{field_name} must be a non-empty value")
    return text


def _canonical_json(value: Any, field_name: str) -> str:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
            sort_keys=True,
        )
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field_name} must contain JSON-compatible values") from error


def _fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class VideoRecognitionRouteContract:
    """The exact preflight decision consumed by all later task stages."""

    task_id: str
    provider_identity: str
    selected_model: str
    protocol: str
    bucket_mode: str
    capability_route: str
    media_transport_route: str
    selection_mode: str
    provider_fingerprint: str
    route_fingerprint: str
    _provider_json: str = field(repr=False)
    _route_json: str = field(repr=False)

    @classmethod
    def from_preflight(
        cls,
        *,
        task_id: Any,
        provider: Mapping[str, Any],
        native_video_route: Mapping[str, Any],
        selection_mode: Any,
    ) -> "VideoRecognitionRouteContract":
        if not isinstance(provider, Mapping) or not provider:
            raise ValueError("provider must be a non-empty mapping")
        if not isinstance(native_video_route, Mapping) or not native_video_route:
            raise ValueError("native_video_route must be a non-empty mapping")

        route = dict(native_video_route)
        has_user_bucket = route.get("has_user_bucket")
        if not isinstance(has_user_bucket, bool):
            raise ValueError("native_video_route.has_user_bucket must be boolean")
        bucket_mode = (
            BUCKET_MODE_WITH_BUCKET
            if has_user_bucket
            else BUCKET_MODE_WITHOUT_BUCKET
        )
        route["bucket_mode"] = bucket_mode
        route["selection_mode"] = _required_text(selection_mode, "selection_mode")
        provider_json = _canonical_json(dict(provider), "provider")
        route_json = _canonical_json(route, "native_video_route")
        return cls(
            task_id=_required_text(task_id, "task_id"),
            provider_identity=_required_text(
                route.get("provider_identity"), "provider_identity"
            ),
            selected_model=_required_text(route.get("selected_model"), "selected_model"),
            protocol=_required_text(route.get("protocol"), "protocol"),
            bucket_mode=bucket_mode,
            capability_route=_required_text(
                route.get("capability_route") or route.get("native_video_input"),
                "capability_route",
            ),
            media_transport_route=_required_text(
                route.get("media_transport_route"), "media_transport_route"
            ),
            selection_mode=route["selection_mode"],
            provider_fingerprint=_fingerprint(provider_json),
            route_fingerprint=_fingerprint(route_json),
            _provider_json=provider_json,
            _route_json=route_json,
        )

    @property
    def provider(self) -> dict[str, Any]:
        return json.loads(self._provider_json)

    @property
    def native_video_route(self) -> dict[str, Any]:
        return json.loads(self._route_json)

    @property
    def snapshot(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "provider_identity": self.provider_identity,
            "selected_model": self.selected_model,
            "protocol": self.protocol,
            "bucket_mode": self.bucket_mode,
            "capability_route": self.capability_route,
            "media_transport_route": self.media_transport_route,
            "selection_mode": self.selection_mode,
            "provider_fingerprint": self.provider_fingerprint,
            "route_fingerprint": self.route_fingerprint,
        }

    def assert_matches(self, candidate: "VideoRecognitionRouteContract") -> None:
        if not isinstance(candidate, VideoRecognitionRouteContract):
            raise TypeError("candidate must be a VideoRecognitionRouteContract")
        if candidate.task_id != self.task_id:
            raise VideoRecognitionRouteDriftError(
                self.task_id,
                {"task_id": (self.task_id, candidate.task_id)},
            )
        fields = (
            "provider_identity",
            "provider_fingerprint",
            "selected_model",
            "protocol",
            "bucket_mode",
            "capability_route",
            "media_transport_route",
            "selection_mode",
            "route_fingerprint",
        )
        differences = {
            field_name: (
                str(getattr(self, field_name)),
                str(getattr(candidate, field_name)),
            )
            for field_name in fields
            if getattr(self, field_name) != getattr(candidate, field_name)
        }
        if differences:
            raise VideoRecognitionRouteDriftError(self.task_id, differences)


__all__ = [
    "BUCKET_MODE_WITH_BUCKET",
    "BUCKET_MODE_WITHOUT_BUCKET",
    "VideoRecognitionRouteContract",
    "VideoRecognitionRouteDriftError",
]
