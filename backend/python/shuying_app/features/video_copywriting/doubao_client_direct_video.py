# -*- coding: utf-8 -*-
"""Strict client-direct native-video contract for Volcengine Ark.

Ark accepts a local video through ``POST /api/v3/files`` and returns a File
ID for the Responses API.  The upload request is made by the desktop directly
to Ark with the customer's Ark credential; ShuYing is never a media hop.

Official limits used here (checked 2026-08-13):

* Local file upload to Ark-managed storage: 512 MB.
* URL and Base64 video inputs: 50 MB (request body at most 64 MB for Base64).
* The 2 GB route requires the customer's own Volcengine TOS bucket, so it is
  not a no-bucket route.

Sources:
https://www.volcengine.com/docs/82379/1895586
https://www.volcengine.com/docs/82379/1885708
https://github.com/volcengine/volcengine-python-sdk
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urlsplit


ARK_API_HOST = "ark.cn-beijing.volces.com"
ARK_API_BASE_URL = f"https://{ARK_API_HOST}/api/v3"
ARK_FILES_ENDPOINT = f"{ARK_API_BASE_URL}/files"
ARK_RESPONSES_ENDPOINT = f"{ARK_API_BASE_URL}/responses"

# Volcengine documents these limits in MB/GB.  Use decimal units so the
# preflight never admits a file above the provider's published ceiling.
ARK_MANAGED_LOCAL_FILE_MAX_BYTES = 512_000_000
ARK_URL_VIDEO_MAX_BYTES = 50_000_000
ARK_BASE64_VIDEO_MAX_SOURCE_BYTES = 50_000_000
ARK_BASE64_REQUEST_MAX_BYTES = 64_000_000
ARK_CUSTOMER_TOS_VIDEO_MAX_BYTES = 2_000_000_000

ARK_FILE_PURPOSE = "user_data"
ARK_FILE_READY_STATUS = "active"
DOUBAO_DIRECT_ROUTE = "volcengine_ark_files_api"
DOUBAO_INPUT_KIND = "ark_file_id"


class DoubaoClientDirectVideoError(ValueError):
    """The requested Ark media route cannot execute without violating policy."""


@dataclass(frozen=True)
class DoubaoClientDirectVideoCapability:
    available: bool
    route: str
    input_kind: str
    max_bytes: int
    upload_endpoint: str
    responses_endpoint: str
    requires_customer_ark_api_key: bool
    requires_customer_bucket: bool
    video_bytes_via_shuying: bool
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "route": self.route,
            "input_kind": self.input_kind,
            "max_bytes": self.max_bytes,
            "upload_endpoint": self.upload_endpoint,
            "responses_endpoint": self.responses_endpoint,
            "requires_customer_ark_api_key": self.requires_customer_ark_api_key,
            "requires_customer_bucket": self.requires_customer_bucket,
            "video_bytes_via_shuying": self.video_bytes_via_shuying,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class DoubaoClientDirectVideoPlan:
    local_path: Path
    size_bytes: int
    mime_type: str
    model: str
    upload_endpoint: str
    upload_form: Mapping[str, str]
    responses_endpoint: str
    response_video_part: Mapping[str, Any]
    credential_source: str
    video_bytes_via_shuying: bool = False


_VIDEO_MIME_BY_SUFFIX = {
    ".avi": "video/x-msvideo",
    ".mov": "video/quicktime",
    ".mp4": "video/mp4",
}

_CUSTOMER_CREDENTIAL_SOURCES = frozenset(
    {
        "customer",
        "customer_ark_api_key",
        "customer_volcengine_account",
        "user",
        "user_ark_api_key",
    }
)


def _normalize_credential_source(value: Any) -> str:
    return str(value or "").strip().lower().replace("-", "_").replace(" ", "_")


def _is_customer_credential_source(value: Any) -> bool:
    return _normalize_credential_source(value) in _CUSTOMER_CREDENTIAL_SOURCES


def _normalize_model(value: Any) -> str:
    return str(value or "").strip().lower()


def is_supported_doubao_video_model(model: Any) -> bool:
    """Return true only for an explicitly visual Doubao model identifier."""

    normalized = _normalize_model(model)
    return normalized.startswith("doubao-") and (
        "vision" in normalized or normalized.startswith("doubao-seed-2-")
    )


def require_official_ark_endpoint(endpoint: Any, *, expected_path: str) -> str:
    """Accept only the official Ark HTTPS host and the exact API path."""

    text = str(endpoint or "").strip()
    try:
        parsed = urlsplit(text)
        port = parsed.port
    except (TypeError, ValueError) as error:
        raise DoubaoClientDirectVideoError("火山方舟地址格式无效。") from error
    if (
        parsed.scheme.lower() != "https"
        or (parsed.hostname or "").lower() != ARK_API_HOST
        or port not in (None, 443)
        or parsed.path.rstrip("/") != expected_path.rstrip("/")
        or parsed.query
        or parsed.fragment
        or parsed.username
        or parsed.password
    ):
        raise DoubaoClientDirectVideoError(
            "豆包视频只能直连火山方舟官方地址；已拒绝述影或其他中转主机。"
        )
    return parsed.geturl()


def doubao_no_bucket_capability(
    *,
    model: Any,
    credential_source: Any,
    has_customer_bucket: bool = False,
) -> DoubaoClientDirectVideoCapability:
    """Describe whether the no-bucket route is genuinely executable.

    Ark's multipart Files API requires an Ark API key on the upload request.
    It does not publish a resumable session URL that ShuYing can mint without
    exposing its credential.  Therefore only a customer-owned Ark credential
    can authorize a commercial client-direct no-bucket route.
    """

    reason = ""
    available = True
    if has_customer_bucket:
        available = False
        reason = "该请求属于客户自有桶路线，不是豆包无桶客户端直传路线。"
    elif not is_supported_doubao_video_model(model):
        available = False
        reason = "所选豆包模型没有明确的原生视频能力声明。"
    elif not _is_customer_credential_source(credential_source):
        available = False
        reason = (
            "火山方舟 Files API 上传必须由客户自己的方舟 API Key 鉴权；"
            "官方没有可供述影代签的临时直传会话，因此当前路线不能商业执行。"
        )
    return DoubaoClientDirectVideoCapability(
        available=available,
        route=DOUBAO_DIRECT_ROUTE,
        input_kind=DOUBAO_INPUT_KIND,
        max_bytes=ARK_MANAGED_LOCAL_FILE_MAX_BYTES,
        upload_endpoint=ARK_FILES_ENDPOINT,
        responses_endpoint=ARK_RESPONSES_ENDPOINT,
        requires_customer_ark_api_key=True,
        requires_customer_bucket=False,
        video_bytes_via_shuying=False,
        reason=reason,
    )


def build_doubao_client_direct_video_plan(
    path: str | Path,
    *,
    model: Any,
    credential_source: Any,
    has_customer_bucket: bool = False,
    upload_endpoint: str = ARK_FILES_ENDPOINT,
    responses_endpoint: str = ARK_RESPONSES_ENDPOINT,
) -> DoubaoClientDirectVideoPlan:
    """Preflight a local video and build provider-native request fragments.

    This helper reads only file metadata.  It does not open, encode, upload,
    transcode, split, sample, or otherwise alter the source video.
    """

    capability = doubao_no_bucket_capability(
        model=model,
        credential_source=credential_source,
        has_customer_bucket=has_customer_bucket,
    )
    if not capability.available:
        raise DoubaoClientDirectVideoError(capability.reason)

    official_upload = require_official_ark_endpoint(
        upload_endpoint,
        expected_path="/api/v3/files",
    )
    official_responses = require_official_ark_endpoint(
        responses_endpoint,
        expected_path="/api/v3/responses",
    )

    local_path = Path(path)
    try:
        if not local_path.is_file():
            raise DoubaoClientDirectVideoError("豆包客户端直传缺少可读取的本地视频文件。")
        size_bytes = int(local_path.stat().st_size)
    except OSError as error:
        raise DoubaoClientDirectVideoError("无法读取豆包客户端直传视频文件。") from error
    if size_bytes <= 0:
        raise DoubaoClientDirectVideoError("豆包客户端直传视频文件为空。")
    if size_bytes > ARK_MANAGED_LOCAL_FILE_MAX_BYTES:
        raise DoubaoClientDirectVideoError(
            "无桶本地文件超过火山方舟托管空间 512 MB 官方上限；"
            "已停止，不会抽帧、压缩、换模或经述影服务器转发。"
        )

    suffix = local_path.suffix.lower()
    mime_type = _VIDEO_MIME_BY_SUFFIX.get(suffix)
    if not mime_type:
        raise DoubaoClientDirectVideoError(
            "该视频格式没有通过火山方舟官方视频格式清单预检。"
        )

    normalized_model = str(model or "").strip()
    return DoubaoClientDirectVideoPlan(
        local_path=local_path,
        size_bytes=size_bytes,
        mime_type=mime_type,
        model=normalized_model,
        upload_endpoint=official_upload,
        upload_form={"purpose": ARK_FILE_PURPOSE},
        responses_endpoint=official_responses,
        response_video_part={"type": "input_video", "file_id": "<ark_file_id>"},
        credential_source=_normalize_credential_source(credential_source),
    )


def validate_ark_uploaded_file(file_payload: Mapping[str, Any]) -> str:
    """Require an active provider-owned File ID before model submission."""

    payload = file_payload if isinstance(file_payload, Mapping) else {}
    status = str(payload.get("status") or "").strip().lower()
    file_id = str(payload.get("id") or "").strip()
    if status != ARK_FILE_READY_STATUS:
        raise DoubaoClientDirectVideoError(
            "火山方舟文件尚未明确进入 active 状态，不能提交视觉模型。"
        )
    if not file_id.startswith("file-") or any(ch.isspace() for ch in file_id):
        raise DoubaoClientDirectVideoError("火山方舟返回了无效的 File ID。")
    return file_id


def build_doubao_responses_video_part(file_payload: Mapping[str, Any]) -> dict[str, str]:
    return {"type": "input_video", "file_id": validate_ark_uploaded_file(file_payload)}


__all__ = [
    "ARK_API_BASE_URL",
    "ARK_API_HOST",
    "ARK_BASE64_REQUEST_MAX_BYTES",
    "ARK_BASE64_VIDEO_MAX_SOURCE_BYTES",
    "ARK_CUSTOMER_TOS_VIDEO_MAX_BYTES",
    "ARK_FILES_ENDPOINT",
    "ARK_MANAGED_LOCAL_FILE_MAX_BYTES",
    "ARK_RESPONSES_ENDPOINT",
    "ARK_URL_VIDEO_MAX_BYTES",
    "DoubaoClientDirectVideoCapability",
    "DoubaoClientDirectVideoError",
    "DoubaoClientDirectVideoPlan",
    "build_doubao_client_direct_video_plan",
    "build_doubao_responses_video_part",
    "doubao_no_bucket_capability",
    "is_supported_doubao_video_model",
    "require_official_ark_endpoint",
    "validate_ark_uploaded_file",
]
