# -*- coding: utf-8 -*-
"""Transport contract for no-bucket, text-only video evidence requests."""

from __future__ import annotations

import base64
import binascii
import copy
import json
import math
import re
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlsplit


_ALLOWED_SOURCE_URL_FIELDS = frozenset({"source_url"})
_FORBIDDEN_KEYS = frozenset(
    {
        "base64",
        "file_uri",
        "input_video",
        "multipart",
        "video_url",
    }
)
_MEDIA_KEY_PREFIXES = frozenset(
    {"audio", "file", "frame", "image", "media", "thumbnail", "video"}
)
_MEDIA_TRANSPORT_SUFFIXES = frozenset(
    {"base64", "bytes", "data", "file", "path", "uri", "url"}
)
_VIDEO_EXTENSIONS = (
    "3g2",
    "3gp",
    "asf",
    "avi",
    "flv",
    "m2ts",
    "m4v",
    "mkv",
    "mov",
    "mp4",
    "mpeg",
    "mpg",
    "mts",
    "ogv",
    "rm",
    "rmvb",
    "ts",
    "vob",
    "webm",
    "wmv",
)
_VIDEO_EXTENSION_RE = re.compile(
    r"\.((?:" + "|".join(_VIDEO_EXTENSIONS) + r"))(?=$|[?#/\\.]|\s)",
    re.IGNORECASE,
)
_WINDOWS_PATH_RE = re.compile(r"^[a-zA-Z]:[\\/]")
_UNC_PATH_RE = re.compile(r"^(?:\\\\|//)[^\\/]+[\\/]")
_URI_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
_BASE64_RE = re.compile(r"^[A-Za-z0-9+/]+={0,2}$")
_MEDIA_MIME_RE = re.compile(r"^(?:audio|image|video)/[a-z0-9.+-]+(?:\s*;|$)", re.IGNORECASE)


class TextOnlyEvidenceContractError(ValueError):
    """Raised when a no-bucket request attempts to carry media or a link."""

    def __init__(self, field_path: str, reason: str):
        self.field_path = field_path
        self.reason = reason
        super().__init__(f"纯文字证据契约拒绝字段 {field_path}: {reason}")


def _canonical_key(key: str) -> str:
    value = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", key.strip())
    return re.sub(r"[^a-zA-Z0-9]+", "_", value).strip("_").lower()


def _field_path(parent: str, key: str) -> str:
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
        return f"{parent}.{key}"
    return f"{parent}[{json.dumps(key, ensure_ascii=False)}]"


def _is_forbidden_key(key: str) -> bool:
    canonical = _canonical_key(key)
    if canonical in _FORBIDDEN_KEYS or "base64" in canonical.split("_"):
        return True
    parts = canonical.split("_")
    return bool(
        len(parts) >= 2
        and parts[0] in _MEDIA_KEY_PREFIXES
        and parts[-1] in _MEDIA_TRANSPORT_SUFFIXES
    )


def _looks_like_bare_base64(value: str) -> bool:
    compact = "".join(value.split())
    if len(compact) < 8 or len(compact) % 4 != 0 or not _BASE64_RE.fullmatch(compact):
        return False
    if re.fullmatch(r"[0-9a-fA-F]+", compact):
        return False
    try:
        decoded = base64.b64decode(compact, validate=True)
    except (ValueError, binascii.Error):
        return False
    if not decoded:
        return False
    media_magic = (
        b"\x00\x00\x00\x18ftyp",
        b"\x00\x00\x00\x1cftyp",
        b"\x1aE\xdf\xa3",
        b"RIFF",
        b"OggS",
        b"FLV",
        b"ID3",
        b"fLaC",
        b"\x89PNG\r\n\x1a\n",
        b"\xff\xd8\xff",
    )
    if decoded.startswith(media_magic):
        return True
    if compact.endswith("=") or "+" in compact or "/" in compact:
        return True
    control_bytes = sum(byte < 9 or 13 < byte < 32 for byte in decoded)
    return control_bytes / len(decoded) > 0.08


def _audit_string(value: str, path: str, field_name: str | None) -> None:
    stripped = value.strip()
    lowered = stripped.lower()
    canonical_field = _canonical_key(field_name) if field_name else ""

    if lowered.startswith("data:") or ";base64," in lowered:
        raise TextOnlyEvidenceContractError(path, "不允许 data URI 或 Base64 媒体载荷")
    if _MEDIA_MIME_RE.match(lowered):
        raise TextOnlyEvidenceContractError(path, "不允许音频、图片或视频 MIME")
    if "multipart/form-data" in lowered:
        raise TextOnlyEvidenceContractError(path, "不允许 multipart 媒体请求")
    if _VIDEO_EXTENSION_RE.search(stripped):
        raise TextOnlyEvidenceContractError(path, "不允许视频文件名、路径或视频外链")
    if _WINDOWS_PATH_RE.match(stripped) or _UNC_PATH_RE.match(stripped):
        raise TextOnlyEvidenceContractError(path, "不允许本地文件路径")

    parsed = urlsplit(stripped)
    if parsed.scheme.lower() in {"http", "https"} and parsed.netloc:
        if canonical_field not in _ALLOWED_SOURCE_URL_FIELDS:
            raise TextOnlyEvidenceContractError(path, "外链默认禁止，仅 source_url 可承载文字来源链接")
        return
    if _URI_SCHEME_RE.match(stripped):
        raise TextOnlyEvidenceContractError(path, "不允许文件 URI、对象 URI 或其他外部资源 URI")
    if _looks_like_bare_base64(stripped):
        raise TextOnlyEvidenceContractError(path, "不允许裸 Base64 二进制载荷")


def _audit(value: Any, path: str, field_name: str | None, active_ids: set[int]) -> None:
    if value is None or isinstance(value, (bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise TextOnlyEvidenceContractError(path, "数值元数据必须是有限数")
        return
    if isinstance(value, str):
        _audit_string(value, path, field_name)
        return
    if isinstance(value, (bytes, bytearray, memoryview)):
        raise TextOnlyEvidenceContractError(path, "不允许 bytes、bytearray 或其他二进制载荷")

    if isinstance(value, Mapping):
        object_id = id(value)
        if object_id in active_ids:
            raise TextOnlyEvidenceContractError(path, "结构化证据不能包含循环引用")
        active_ids.add(object_id)
        try:
            for key, item in value.items():
                if not isinstance(key, str):
                    raise TextOnlyEvidenceContractError(path, "对象字段名必须是字符串")
                item_path = _field_path(path, key)
                if _is_forbidden_key(key):
                    raise TextOnlyEvidenceContractError(item_path, "字段名属于媒体传输通道")
                _audit(item, item_path, key, active_ids)
        finally:
            active_ids.remove(object_id)
        return

    if isinstance(value, Sequence):
        object_id = id(value)
        if object_id in active_ids:
            raise TextOnlyEvidenceContractError(path, "结构化证据不能包含循环引用")
        active_ids.add(object_id)
        try:
            for index, item in enumerate(value):
                _audit(item, f"{path}[{index}]", field_name, active_ids)
        finally:
            active_ids.remove(object_id)
        return

    raise TextOnlyEvidenceContractError(path, f"不支持非 JSON 类型 {type(value).__name__}")


def assert_text_only_evidence(payload: Any) -> Any:
    """Validate that ``payload`` contains only structured text/number evidence.

    The original value is returned for convenient inline use. Nothing is removed
    or rewritten: a prohibited value always raises with its exact field path.
    """

    _audit(payload, "$", None, set())
    try:
        encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise TextOnlyEvidenceContractError("$", f"无法安全序列化为 JSON: {exc}") from exc
    decoded = json.loads(encoded)
    _audit(decoded, "$", None, set())
    return payload


def clean_text_only_evidence(payload: Any) -> Any:
    """Return an isolated JSON-native copy after strict text-only validation."""

    assert_text_only_evidence(payload)
    encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    cleaned = json.loads(encoded)
    assert_text_only_evidence(cleaned)
    return cleaned


def build_text_only_evidence_request(evidence: Any, metadata: Any) -> dict[str, Any]:
    """Build a no-bucket request that cannot contain or reference media."""

    request = {
        "evidence": copy.deepcopy(evidence),
        "metadata": copy.deepcopy(metadata),
    }
    cleaned = clean_text_only_evidence(request)
    # Audit the exact JSON representation that crosses the process boundary.
    wire_copy = json.loads(
        json.dumps(cleaned, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    )
    assert_text_only_evidence(wire_copy)
    return wire_copy


__all__ = [
    "TextOnlyEvidenceContractError",
    "assert_text_only_evidence",
    "build_text_only_evidence_request",
    "clean_text_only_evidence",
]
