# -*- coding: utf-8 -*-
"""Strict no-bucket native-video preflight for Alibaba Cloud Qwen.

This module is deliberately transport-only.  It does not upload, transcode,
sample, encode, or inspect video content.  The desktop can use these pure
helpers before showing a Qwen model or constructing a provider-native request.

Official facts checked on 2026-08-13:

* DashScope accepts local video paths only through its Python/Java SDK and the
  local video must not exceed 100 MB.
* The SDK exchanges the local path for an ``oss://`` object by obtaining an
  upload policy and sending the bytes from the client to Alibaba Cloud OSS.
* The generic temporary-file service accepts at most 1 GB, expires after 48
  hours, and Alibaba explicitly says it must not be used in production.
* Production files above 100 MB require a customer-owned public URL such as
  OSS.  That is a customer-bucket route, not a no-bucket route.

Consequently, the SDK local-path protocol can be described and validated, but
it is never reported as commercially selectable for a no-bucket customer.
This prevents the model picker from promising a production route that the
provider does not publish.

Sources:
https://help.aliyun.com/zh/model-studio/vision
https://help.aliyun.com/zh/model-studio/get-temporary-file-url
https://github.com/dashscope/dashscope-sdk-python
https://github.com/QwenLM/Qwen3-VL
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Mapping
from urllib.parse import urlsplit


DASHSCOPE_API_HOST = "dashscope.aliyuncs.com"
DASHSCOPE_API_BASE_URL = f"https://{DASHSCOPE_API_HOST}/api/v1"
DASHSCOPE_UPLOAD_POLICY_ENDPOINT = f"{DASHSCOPE_API_BASE_URL}/uploads"
DASHSCOPE_MULTIMODAL_ENDPOINT = (
    f"{DASHSCOPE_API_BASE_URL}/services/aigc/"
    "multimodal-generation/generation"
)

# Alibaba publishes decimal MB/GB limits, so use decimal units here.
QWEN_LOCAL_PATH_VIDEO_MAX_BYTES = 100_000_000
QWEN_TEMPORARY_UPLOAD_MAX_BYTES = 1_000_000_000
QWEN_TEMPORARY_UPLOAD_TTL_SECONDS = 48 * 60 * 60

QWEN_DIRECT_ROUTE = "dashscope_sdk_local_video"
QWEN_INPUT_KIND = "dashscope_local_file"
QWEN_OSS_RESOLVE_HEADER = "X-DashScope-OssResourceResolve"
QWEN_OSS_RESOLVE_VALUE = "enable"


class QwenClientDirectVideoError(ValueError):
    """The requested Qwen media route is invalid or cannot be promised."""


@dataclass(frozen=True)
class QwenVideoLimits:
    max_duration_seconds: int
    public_url_max_bytes: int


@dataclass(frozen=True)
class QwenClientDirectVideoCapability:
    """Capability result suitable for a commercial model picker.

    ``technical_transport_executable`` records whether the documented SDK
    mechanism can process this exact local file.  ``available`` and
    ``selectable_for_video`` intentionally mean commercially selectable.
    """

    available: bool
    selectable_for_video: bool
    technical_transport_executable: bool
    production_approved: bool
    route: str
    input_kind: str
    max_bytes: int
    max_duration_seconds: int
    public_url_max_bytes: int
    requires_customer_dashscope_api_key: bool
    requires_customer_bucket: bool
    video_bytes_via_shuying: bool
    reason: str = ""

    @property
    def selectable_for_commercial_video(self) -> bool:
        return self.selectable_for_video

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "selectable_for_video": self.selectable_for_video,
            "selectable_for_commercial_video": self.selectable_for_video,
            "technical_transport_executable": self.technical_transport_executable,
            "production_approved": self.production_approved,
            "route": self.route,
            "input_kind": self.input_kind,
            "max_bytes": self.max_bytes,
            "max_duration_seconds": self.max_duration_seconds,
            "public_url_max_bytes": self.public_url_max_bytes,
            "requires_customer_dashscope_api_key": (
                self.requires_customer_dashscope_api_key
            ),
            "requires_customer_bucket": self.requires_customer_bucket,
            "video_bytes_via_shuying": self.video_bytes_via_shuying,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class QwenClientDirectVideoPlan:
    """Provider-native SDK payload metadata for an executable local file.

    The plan remains marked non-production.  Callers must use the capability's
    commercial selector when deciding whether to expose the model in the app.
    """

    local_path: Path
    size_bytes: int
    duration_seconds: float | None
    mime_type: str
    model: str
    upload_policy_endpoint: str
    multimodal_endpoint: str
    dashscope_message: Mapping[str, Any]
    request_headers: Mapping[str, str]
    production_approved: bool = False
    video_bytes_via_shuying: bool = False


@dataclass(frozen=True)
class ValidatedQwenUploadPolicy:
    upload_host: str
    upload_dir: str
    max_file_size_bytes: int
    expires_in_seconds: int


_CUSTOMER_CREDENTIAL_SOURCES = frozenset(
    {
        "customer",
        "customer_alibaba_cloud_account",
        "customer_dashscope_api_key",
        "customer_qwen_api_key",
        "user",
        "user_dashscope_api_key",
        "user_qwen_api_key",
    }
)

_VIDEO_MIME_BY_SUFFIX = {
    ".avi": "video/x-msvideo",
    ".flv": "video/x-flv",
    ".mkv": "video/x-matroska",
    ".mov": "video/quicktime",
    ".mp4": "video/mp4",
    ".wmv": "video/x-ms-wmv",
}

_WORKSPACE_API_HOST_RE = re.compile(
    r"^[a-z0-9][a-z0-9-]{0,62}\.[a-z0-9-]+\.maas\.aliyuncs\.com$"
)
_OSS_UPLOAD_HOST_RE = re.compile(
    r"^(?:[a-z0-9][a-z0-9-]{0,62}\.)?"
    r"oss-[a-z0-9-]+\.aliyuncs\.com$"
)


def _normalize(value: Any) -> str:
    return str(value or "").strip().lower().replace("-", "_").replace(" ", "_")


def _normalized_model(value: Any) -> str:
    return str(value or "").strip().lower()


def _is_customer_credential(value: Any) -> bool:
    return _normalize(value) in _CUSTOMER_CREDENTIAL_SOURCES


def is_supported_qwen_video_model(model: Any) -> bool:
    """Return true only for Qwen families with official video input docs."""

    name = _normalized_model(model)
    if re.match(r"^qwen3\.(?:5|6|7|8)-(?:plus|flash|max)(?:[-_].*)?$", name):
        return True
    return any(
        name.startswith(prefix)
        for prefix in (
            "qwen-vl-",
            "qwen2-vl-",
            "qwen2.5-vl-",
            "qwen3-vl-",
        )
    )


def qwen_video_limits(model: Any) -> QwenVideoLimits:
    """Resolve conservative size and duration limits from the official table."""

    name = _normalized_model(model)
    if not is_supported_qwen_video_model(name):
        raise QwenClientDirectVideoError(
            "The selected model has no verified native Qwen video contract."
        )
    if re.match(r"^qwen3\.(?:5|6|7|8)-", name):
        return QwenVideoLimits(2 * 60 * 60, 2_000_000_000)
    if name.startswith(("qwen3-vl-plus", "qwen3-vl-flash")) or name.startswith(
        ("qwen3-vl-235b-a22b-thinking", "qwen3-vl-235b-a22b-instruct")
    ):
        return QwenVideoLimits(60 * 60, 2_000_000_000)
    if name.startswith("qwen3-vl-"):
        return QwenVideoLimits(20 * 60, 2_000_000_000)
    if name == "qwen-vl-max" or name.startswith("qwen-vl-max-latest"):
        return QwenVideoLimits(20 * 60, 2_000_000_000)
    if name.startswith(("qwen-vl-plus", "qwen-vl-max-", "qwen2.5-vl-")):
        return QwenVideoLimits(10 * 60, 1_000_000_000)
    return QwenVideoLimits(40, 150_000_000)


def require_official_dashscope_endpoint(
    endpoint: Any,
    *,
    expected_path: str,
) -> str:
    """Accept only an official Alibaba Cloud HTTPS API endpoint."""

    text = str(endpoint or "").strip()
    try:
        parsed = urlsplit(text)
        port = parsed.port
    except (TypeError, ValueError) as error:
        raise QwenClientDirectVideoError("Invalid DashScope endpoint.") from error
    host = (parsed.hostname or "").lower()
    official_host = host in {
        DASHSCOPE_API_HOST,
        "dashscope-intl.aliyuncs.com",
    } or bool(_WORKSPACE_API_HOST_RE.fullmatch(host))
    if (
        parsed.scheme.lower() != "https"
        or not official_host
        or port not in (None, 443)
        or parsed.path.rstrip("/") != expected_path.rstrip("/")
        or parsed.query
        or parsed.fragment
        or parsed.username
        or parsed.password
    ):
        raise QwenClientDirectVideoError(
            "Qwen control traffic must target the exact official DashScope endpoint."
        )
    return parsed.geturl()


def require_official_dashscope_upload_host(upload_host: Any) -> str:
    """Validate the Alibaba OSS host returned by an upload policy."""

    text = str(upload_host or "").strip()
    try:
        parsed = urlsplit(text)
        port = parsed.port
    except (TypeError, ValueError) as error:
        raise QwenClientDirectVideoError("Invalid DashScope upload host.") from error
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme.lower() != "https"
        or not _OSS_UPLOAD_HOST_RE.fullmatch(host)
        or port not in (None, 443)
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
        or parsed.username
        or parsed.password
    ):
        raise QwenClientDirectVideoError(
            "Qwen video bytes may only target the exact Alibaba Cloud OSS host "
            "issued by DashScope."
        )
    return parsed.geturl().rstrip("/")


def _safe_upload_dir(value: Any) -> str:
    upload_dir = str(value or "").strip().strip("/")
    path = PurePosixPath(upload_dir)
    if (
        not upload_dir
        or "\\" in upload_dir
        or "://" in upload_dir
        or path.is_absolute()
        or any(part in ("", ".", "..") for part in path.parts)
    ):
        raise QwenClientDirectVideoError("Invalid DashScope upload directory.")
    return upload_dir


def validate_qwen_upload_policy(
    policy: Mapping[str, Any],
    *,
    file_size_bytes: int,
) -> ValidatedQwenUploadPolicy:
    """Validate policy metadata before the desktop opens a video stream."""

    if not isinstance(policy, Mapping):
        raise QwenClientDirectVideoError("DashScope upload policy is missing.")
    for key in (
        "oss_access_key_id",
        "signature",
        "policy",
        "x_oss_object_acl",
        "x_oss_forbid_overwrite",
    ):
        if not str(policy.get(key) or "").strip():
            raise QwenClientDirectVideoError(
                f"DashScope upload policy is missing {key}."
            )
    upload_host = require_official_dashscope_upload_host(policy.get("upload_host"))
    upload_dir = _safe_upload_dir(policy.get("upload_dir"))
    try:
        size_bytes = int(file_size_bytes)
        policy_max_mb = int(policy.get("max_file_size_mb") or 100)
        expires_in_seconds = int(policy.get("expire_in_seconds") or 0)
    except (TypeError, ValueError) as error:
        raise QwenClientDirectVideoError(
            "DashScope upload policy contains invalid numeric limits."
        ) from error
    policy_max_bytes = policy_max_mb * 1_000_000
    if policy_max_bytes <= 0 or policy_max_bytes > QWEN_TEMPORARY_UPLOAD_MAX_BYTES:
        raise QwenClientDirectVideoError("DashScope upload policy size is invalid.")
    if size_bytes <= 0 or size_bytes > min(
        QWEN_LOCAL_PATH_VIDEO_MAX_BYTES,
        policy_max_bytes,
    ):
        raise QwenClientDirectVideoError(
            "The local video exceeds the verified DashScope SDK upload limit."
        )
    if expires_in_seconds <= 0:
        raise QwenClientDirectVideoError("DashScope upload policy has expired.")
    return ValidatedQwenUploadPolicy(
        upload_host=upload_host,
        upload_dir=upload_dir,
        max_file_size_bytes=policy_max_bytes,
        expires_in_seconds=expires_in_seconds,
    )


def qwen_no_bucket_capability(
    *,
    model: Any,
    credential_source: Any,
    file_size_bytes: int | None = None,
    duration_seconds: float | None = None,
    has_customer_bucket: bool = False,
) -> QwenClientDirectVideoCapability:
    """Describe the exact no-bucket state without claiming production support."""

    technical = True
    reason = ""
    try:
        limits = qwen_video_limits(model)
    except QwenClientDirectVideoError as error:
        limits = QwenVideoLimits(0, 0)
        technical = False
        reason = str(error)
    if technical and has_customer_bucket:
        technical = False
        reason = "This is a customer-storage URL route, not a no-bucket route."
    if technical and not _is_customer_credential(credential_source):
        technical = False
        reason = (
            "DashScope local upload requires a customer-owned DashScope credential "
            "on the desktop."
        )
    if technical and file_size_bytes is not None:
        try:
            size = int(file_size_bytes)
        except (TypeError, ValueError):
            size = 0
        if size <= 0 or size > QWEN_LOCAL_PATH_VIDEO_MAX_BYTES:
            technical = False
            reason = (
                "The video exceeds the 100 MB local-path limit. Qwen publishes no "
                "production no-bucket large-file upload protocol."
            )
    if technical and duration_seconds is not None:
        try:
            duration = float(duration_seconds)
        except (TypeError, ValueError):
            duration = 0.0
        if duration < 2.0 or duration > limits.max_duration_seconds:
            technical = False
            reason = "The video duration is outside the selected Qwen model limit."
    if technical:
        reason = (
            "The SDK local-path transport uses Alibaba temporary storage, which the "
            "official documentation says must not be used in production."
        )
    return QwenClientDirectVideoCapability(
        available=False,
        selectable_for_video=False,
        technical_transport_executable=technical,
        production_approved=False,
        route=QWEN_DIRECT_ROUTE,
        input_kind=QWEN_INPUT_KIND,
        max_bytes=QWEN_LOCAL_PATH_VIDEO_MAX_BYTES,
        max_duration_seconds=limits.max_duration_seconds,
        public_url_max_bytes=limits.public_url_max_bytes,
        requires_customer_dashscope_api_key=True,
        requires_customer_bucket=False,
        video_bytes_via_shuying=False,
        reason=reason,
    )


def build_qwen_dashscope_local_video_message(
    path: str | Path,
    *,
    prompt: str,
) -> dict[str, Any]:
    """Build the documented DashScope local-video message without altering media."""

    local_path = Path(path).resolve()
    text = str(prompt or "").strip()
    if not text:
        raise QwenClientDirectVideoError("Qwen video prompt is required.")
    return {
        "role": "user",
        "content": [
            {"video": local_path.as_uri()},
            {"text": text},
        ],
    }


def build_qwen_client_direct_video_plan(
    path: str | Path,
    *,
    model: Any,
    prompt: str,
    credential_source: Any,
    duration_seconds: float | None = None,
    has_customer_bucket: bool = False,
    upload_policy_endpoint: str = DASHSCOPE_UPLOAD_POLICY_ENDPOINT,
    multimodal_endpoint: str = DASHSCOPE_MULTIMODAL_ENDPOINT,
) -> QwenClientDirectVideoPlan:
    """Build a non-production SDK plan only when its technical preflight passes."""

    local_path = Path(path)
    try:
        if not local_path.is_file():
            raise QwenClientDirectVideoError(
                "Qwen client-direct transport requires a readable local video."
            )
        size_bytes = int(local_path.stat().st_size)
    except OSError as error:
        raise QwenClientDirectVideoError(
            "Unable to read the Qwen client-direct video."
        ) from error
    capability = qwen_no_bucket_capability(
        model=model,
        credential_source=credential_source,
        file_size_bytes=size_bytes,
        duration_seconds=duration_seconds,
        has_customer_bucket=has_customer_bucket,
    )
    if not capability.technical_transport_executable:
        raise QwenClientDirectVideoError(capability.reason)
    suffix = local_path.suffix.lower()
    mime_type = _VIDEO_MIME_BY_SUFFIX.get(suffix)
    if not mime_type:
        raise QwenClientDirectVideoError(
            "The local file format is not in the verified Qwen video format list."
        )
    official_policy_endpoint = require_official_dashscope_endpoint(
        upload_policy_endpoint,
        expected_path="/api/v1/uploads",
    )
    official_multimodal_endpoint = require_official_dashscope_endpoint(
        multimodal_endpoint,
        expected_path="/api/v1/services/aigc/multimodal-generation/generation",
    )
    duration = None if duration_seconds is None else float(duration_seconds)
    return QwenClientDirectVideoPlan(
        local_path=local_path,
        size_bytes=size_bytes,
        duration_seconds=duration,
        mime_type=mime_type,
        model=str(model or "").strip(),
        upload_policy_endpoint=official_policy_endpoint,
        multimodal_endpoint=official_multimodal_endpoint,
        dashscope_message=build_qwen_dashscope_local_video_message(
            local_path,
            prompt=prompt,
        ),
        request_headers={QWEN_OSS_RESOLVE_HEADER: QWEN_OSS_RESOLVE_VALUE},
    )


__all__ = [
    "DASHSCOPE_API_BASE_URL",
    "DASHSCOPE_API_HOST",
    "DASHSCOPE_MULTIMODAL_ENDPOINT",
    "DASHSCOPE_UPLOAD_POLICY_ENDPOINT",
    "QWEN_DIRECT_ROUTE",
    "QWEN_INPUT_KIND",
    "QWEN_LOCAL_PATH_VIDEO_MAX_BYTES",
    "QWEN_OSS_RESOLVE_HEADER",
    "QWEN_OSS_RESOLVE_VALUE",
    "QWEN_TEMPORARY_UPLOAD_MAX_BYTES",
    "QWEN_TEMPORARY_UPLOAD_TTL_SECONDS",
    "QwenClientDirectVideoCapability",
    "QwenClientDirectVideoError",
    "QwenClientDirectVideoPlan",
    "QwenVideoLimits",
    "ValidatedQwenUploadPolicy",
    "build_qwen_client_direct_video_plan",
    "build_qwen_dashscope_local_video_message",
    "is_supported_qwen_video_model",
    "qwen_no_bucket_capability",
    "qwen_video_limits",
    "require_official_dashscope_endpoint",
    "require_official_dashscope_upload_host",
    "validate_qwen_upload_policy",
]
