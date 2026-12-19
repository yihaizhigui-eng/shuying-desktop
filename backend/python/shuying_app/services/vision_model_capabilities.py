# -*- coding: utf-8 -*-
"""Strict visual-model capability and native-video transport negotiation.

The video-recognition model picker must only expose models whose selected
provider and protocol have a documented native-video input contract. Image
input and ordered-frame input are recorded separately; neither makes a model a
video model.

The built-in matrix is intentionally conservative. A provider can extend it
with an exact, protocol-scoped ``vision_model_capabilities`` declaration. An
unknown or ambiguous combination fails closed. Negotiation never changes the
selected model and never authorizes evidence reduction.

Primary sources checked when this matrix was introduced:

* Google Gemini video, Files API, and Python Gen AI SDK:
  https://ai.google.dev/gemini-api/docs/video-understanding
  https://ai.google.dev/gemini-api/docs/files
  https://github.com/googleapis/python-genai
* OpenAI image inputs and official Python SDK examples:
  https://developers.openai.com/api/docs/guides/images-vision
  https://github.com/openai/openai-python
* Anthropic vision and official Python SDK image source types:
  https://docs.anthropic.com/en/docs/build-with-claude/vision
  https://github.com/anthropics/anthropic-sdk-python
* Alibaba Cloud visual understanding and Qwen VL reference implementation:
  https://help.aliyun.com/zh/model-studio/vision
  https://help.aliyun.com/zh/model-studio/get-temporary-file-url
  https://github.com/dashscope/dashscope-sdk-python
* Volcengine Ark multimodal understanding, Files API, and official example:
  https://www.volcengine.com/docs/82379/1958521
  https://www.volcengine.com/docs/82379/1895586
  https://github.com/volcengine/OpenViking
"""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Sequence


PROTOCOL_GEMINI_NATIVE = "gemini-generate-content"
PROTOCOL_GEMINI_COMPATIBLE_CHAT = "gemini-compatible-chat"
PROTOCOL_OPENAI_CHAT = "openai-chat-completions"
PROTOCOL_OPENAI_COMPATIBLE = "openai-compatible"
PROTOCOL_ANTHROPIC_MESSAGES = "anthropic-messages"
PROTOCOL_QWEN_CHAT = "qwen-chat"
PROTOCOL_DASHSCOPE = "dashscope-generation"
PROTOCOL_DOUBAO_CHAT = "doubao-chat"
PROTOCOL_VOLCENGINE_ARK = "volcengine-ark"

VIDEO_INPUT_GEMINI_FILE = "gemini_file"
VIDEO_INPUT_PROVIDER_FILE = "provider_file"
VIDEO_INPUT_INLINE = "inline_video"
VIDEO_INPUT_URL = "video_url"
NON_NATIVE_INPUT_ORDERED_FRAMES = "ordered_frames"

IMAGE_INPUT_URL = "image_url"
IMAGE_INPUT_INLINE = "inline_image"
IMAGE_INPUT_FILE = "image_file"

# Compatibility names for callers that use "transport" rather than "input".
TRANSPORT_GEMINI_FILE = VIDEO_INPUT_GEMINI_FILE
TRANSPORT_INLINE_VIDEO = VIDEO_INPUT_INLINE
TRANSPORT_VIDEO_URL = VIDEO_INPUT_URL
TRANSPORT_ORDERED_FRAMES = NON_NATIVE_INPUT_ORDERED_FRAMES

NATIVE_VIDEO_INPUTS = frozenset(
    {
        VIDEO_INPUT_GEMINI_FILE,
        VIDEO_INPUT_PROVIDER_FILE,
        VIDEO_INPUT_INLINE,
        VIDEO_INPUT_URL,
    }
)

OFFICIAL_CAPABILITY_SOURCES = MappingProxyType(
    {
        "google": (
            "https://ai.google.dev/gemini-api/docs/video-understanding",
            "https://ai.google.dev/gemini-api/docs/files",
            "https://github.com/googleapis/python-genai",
        ),
        "shuying_gateway": (
            "",
            "https://github.com/googleapis/python-genai",
        ),
        "openai": (
            "https://developers.openai.com/api/docs/guides/images-vision",
            "https://github.com/openai/openai-python",
        ),
        "anthropic": (
            "https://docs.anthropic.com/en/docs/build-with-claude/vision",
            "https://github.com/anthropics/anthropic-sdk-python",
        ),
        "dashscope": (
            "https://help.aliyun.com/zh/model-studio/vision",
            "https://help.aliyun.com/zh/model-studio/get-temporary-file-url",
            "https://github.com/dashscope/dashscope-sdk-python",
        ),
        "volcengine": (
            "https://www.volcengine.com/docs/82379/1958521",
            "https://www.volcengine.com/docs/82379/1895586",
            "https://github.com/volcengine/OpenViking",
        ),
    }
)


class VisionModelCapabilityError(ValueError):
    """Base error for strict visual capability resolution."""


class UnknownVisionModelCapabilityError(VisionModelCapabilityError):
    """The exact provider/protocol/model combination has no declaration."""


class NativeVideoRequiredError(VisionModelCapabilityError):
    """The selected model does not expose native video through this route."""


class CommercialNativeVideoUnavailableError(NativeVideoRequiredError):
    """The native-video model has no executable commercial route in this mode."""


class VisionCapabilityConfigurationError(VisionModelCapabilityError):
    """A provider capability declaration is malformed or ambiguous."""


# Short aliases keep the API readable in adapters and tests.
CapabilityError = VisionModelCapabilityError
UnknownCapabilityError = UnknownVisionModelCapabilityError


@dataclass(frozen=True)
class VisionModelCapability:
    """Resolved capability for one immutable provider/protocol/model tuple."""

    provider: str
    protocol: str
    model: str
    native_video_inputs: tuple[str, ...] = ()
    image_inputs: tuple[str, ...] = ()
    ordered_frames_supported: bool = False
    declaration: str = "builtin"
    source_urls: tuple[str, ...] = ()
    preserves_full_evidence: bool = True
    allows_model_fallback: bool = False
    allows_evidence_reduction: bool = False

    @property
    def supports_native_video(self) -> bool:
        return bool(self.native_video_inputs)

    @property
    def native_video(self) -> bool:
        return self.supports_native_video

    @property
    def selectable_for_video(self) -> bool:
        return self.supports_native_video

    @property
    def supports_ordered_frames(self) -> bool:
        return self.ordered_frames_supported

    def supports_video_input(self, input_mode: Any) -> bool:
        return _normalize_video_input(input_mode) in self.native_video_inputs

    def to_bridge_dict(self) -> dict[str, Any]:
        """Return an explicit, JSON-safe native-video capability contract."""

        return {
            "provider": self.provider,
            "protocol": self.protocol,
            "model": self.model,
            "native_video_capable": self.supports_native_video,
            "nativeVideoCapable": self.supports_native_video,
            "selectable_for_video_recognition": self.selectable_for_video,
            "selectableForVideoRecognition": self.selectable_for_video,
            "native_video_inputs": list(self.native_video_inputs),
            "nativeVideoInputs": list(self.native_video_inputs),
            "image_inputs": list(self.image_inputs),
            "imageInputs": list(self.image_inputs),
            "ordered_frames_supported": self.ordered_frames_supported,
            "orderedFramesSupported": self.ordered_frames_supported,
            "ordered_frames_are_native_video": False,
            "orderedFramesAreNativeVideo": False,
            "preserves_full_evidence": self.preserves_full_evidence,
            "preservesFullEvidence": self.preserves_full_evidence,
            "allows_model_fallback": self.allows_model_fallback,
            "allowsModelFallback": self.allows_model_fallback,
            "allows_evidence_reduction": self.allows_evidence_reduction,
            "allowsEvidenceReduction": self.allows_evidence_reduction,
            "declaration": self.declaration,
            "source_urls": list(self.source_urls),
            "sourceUrls": list(self.source_urls),
        }


@dataclass(frozen=True)
class NativeVideoTransportPlan:
    """A native-video route that keeps the user's selected model unchanged."""

    provider: str
    protocol: str
    selected_model: str
    video_input: str
    capability: VisionModelCapability
    preserves_full_evidence: bool = True
    allows_model_fallback: bool = False
    allows_evidence_reduction: bool = False

    @property
    def model(self) -> str:
        return self.selected_model

    @property
    def transport(self) -> str:
        return self.video_input


@dataclass(frozen=True)
class _BuiltinRule:
    providers: frozenset[str]
    protocols: frozenset[str]
    model_patterns: tuple[str, ...]
    native_video_inputs: tuple[str, ...]
    image_inputs: tuple[str, ...]
    ordered_frames_supported: bool
    source_key: str


_PROTOCOL_ALIASES = {
    "gemini": PROTOCOL_GEMINI_NATIVE,
    "gemini-native": PROTOCOL_GEMINI_NATIVE,
    "google-gemini": PROTOCOL_GEMINI_NATIVE,
    "gemini-generate-content": PROTOCOL_GEMINI_NATIVE,
    "gemini-compatible-chat": PROTOCOL_GEMINI_COMPATIBLE_CHAT,
    "openai": PROTOCOL_OPENAI_CHAT,
    "openai-chat": PROTOCOL_OPENAI_CHAT,
    "openai-chat-completions": PROTOCOL_OPENAI_CHAT,
    "chat-completions": PROTOCOL_OPENAI_COMPATIBLE,
    "openai-compatible": PROTOCOL_OPENAI_COMPATIBLE,
    "anthropic": PROTOCOL_ANTHROPIC_MESSAGES,
    "anthropic-messages": PROTOCOL_ANTHROPIC_MESSAGES,
    "claude-native": PROTOCOL_ANTHROPIC_MESSAGES,
    "qwen": PROTOCOL_QWEN_CHAT,
    "qwen-chat": PROTOCOL_QWEN_CHAT,
    "dashscope": PROTOCOL_DASHSCOPE,
    "dashscope-generation": PROTOCOL_DASHSCOPE,
    "doubao": PROTOCOL_DOUBAO_CHAT,
    "doubao-chat": PROTOCOL_DOUBAO_CHAT,
    "volcengine": PROTOCOL_VOLCENGINE_ARK,
    "volcengine-ark": PROTOCOL_VOLCENGINE_ARK,
    "ark": PROTOCOL_VOLCENGINE_ARK,
}

_PROVIDER_ALIASES = {
    "google": "google",
    "google-gemini": "google",
    "gemini": "google",
    "openai": "openai",
    "anthropic": "anthropic",
    "claude": "anthropic",
    "qwen": "dashscope",
    "dashscope": "dashscope",
    "aliyun": "dashscope",
    "alibaba-cloud": "dashscope",
    "doubao": "volcengine",
    "volcengine": "volcengine",
    "volcano-ark": "volcengine",
    "ark": "volcengine",
    "shuying": "shuying_official",
    "shuying-api": "shuying_official",
    "shuying-official": "shuying_official",
    "shuying-official-api": "shuying_official",
}

_VIDEO_INPUT_ALIASES = {
    "gemini-file": VIDEO_INPUT_GEMINI_FILE,
    "gemini-file-uri": VIDEO_INPUT_GEMINI_FILE,
    "gemini-files-api": VIDEO_INPUT_GEMINI_FILE,
    "native-file": VIDEO_INPUT_GEMINI_FILE,
    "native-file-uri": VIDEO_INPUT_GEMINI_FILE,
    "file-uri": VIDEO_INPUT_GEMINI_FILE,
    "provider-file": VIDEO_INPUT_PROVIDER_FILE,
    "provider-files-api": VIDEO_INPUT_PROVIDER_FILE,
    "ark-file": VIDEO_INPUT_PROVIDER_FILE,
    "ark-files-api": VIDEO_INPUT_PROVIDER_FILE,
    "inline": VIDEO_INPUT_INLINE,
    "inline-data": VIDEO_INPUT_INLINE,
    "inline-video": VIDEO_INPUT_INLINE,
    "video-inline": VIDEO_INPUT_INLINE,
    "url": VIDEO_INPUT_URL,
    "remote-url": VIDEO_INPUT_URL,
    "video-url": VIDEO_INPUT_URL,
    "ordered-frames": NON_NATIVE_INPUT_ORDERED_FRAMES,
    "frames": NON_NATIVE_INPUT_ORDERED_FRAMES,
    "image-sequence": NON_NATIVE_INPUT_ORDERED_FRAMES,
}

_IMAGE_INPUT_ALIASES = {
    "url": IMAGE_INPUT_URL,
    "image-url": IMAGE_INPUT_URL,
    "inline": IMAGE_INPUT_INLINE,
    "inline-image": IMAGE_INPUT_INLINE,
    "base64": IMAGE_INPUT_INLINE,
    "file": IMAGE_INPUT_FILE,
    "image-file": IMAGE_INPUT_FILE,
}

_VIDEO_MODEL_EXCLUSION_MARKERS = (
    "embedding",
    "image-generation",
    "imagen",
    "text-embedding",
    "tts",
)


_BUILTIN_RULES = (
    _BuiltinRule(
        providers=frozenset({"google"}),
        protocols=frozenset({PROTOCOL_GEMINI_NATIVE}),
        model_patterns=(
            "gemini-2.0-flash*",
            "gemini-2.5-flash*",
            "gemini-2.5-pro*",
            "gemini-3.1-flash*",
            "gemini-3.1-pro*",
            "gemini-3.5-flash*",
            "gemini-3.7-flash*",
            "gemini-3.8-flash*",
            "gemini-4*",
        ),
        native_video_inputs=(VIDEO_INPUT_GEMINI_FILE, VIDEO_INPUT_INLINE),
        image_inputs=(IMAGE_INPUT_FILE, IMAGE_INPUT_INLINE, IMAGE_INPUT_URL),
        ordered_frames_supported=True,
        source_key="google",
    ),
    _BuiltinRule(
        providers=frozenset({"shuying_official"}),
        protocols=frozenset({PROTOCOL_GEMINI_NATIVE}),
        model_patterns=(
            "gemini-4-argon",
            "gemini-3.1-pro-preview",
            "gemini-3.7-flash",
            "gemini-3.8-flash",
        ),
        native_video_inputs=(VIDEO_INPUT_INLINE,),
        image_inputs=(IMAGE_INPUT_INLINE,),
        ordered_frames_supported=True,
        source_key="shuying_gateway",
    ),
    _BuiltinRule(
        providers=frozenset({"openai", "shuying_official"}),
        protocols=frozenset({PROTOCOL_OPENAI_CHAT, PROTOCOL_OPENAI_COMPATIBLE}),
        model_patterns=("gpt-4o*", "gpt-4.1*", "gpt-5*"),
        native_video_inputs=(),
        image_inputs=(IMAGE_INPUT_INLINE, IMAGE_INPUT_URL),
        ordered_frames_supported=True,
        source_key="openai",
    ),
    _BuiltinRule(
        providers=frozenset({"anthropic", "shuying_official"}),
        protocols=frozenset({PROTOCOL_ANTHROPIC_MESSAGES}),
        model_patterns=("claude-*",),
        native_video_inputs=(),
        image_inputs=(IMAGE_INPUT_FILE, IMAGE_INPUT_INLINE, IMAGE_INPUT_URL),
        ordered_frames_supported=True,
        source_key="anthropic",
    ),
    _BuiltinRule(
        providers=frozenset({"dashscope", "shuying_official"}),
        protocols=frozenset(
            {PROTOCOL_QWEN_CHAT, PROTOCOL_DASHSCOPE, PROTOCOL_OPENAI_COMPATIBLE}
        ),
        model_patterns=(
            "qwen-vl-*",
            "qwen2-vl-*",
            "qwen2.5-vl-*",
            "qwen3-vl-*",
        ),
        native_video_inputs=(VIDEO_INPUT_URL, VIDEO_INPUT_INLINE),
        image_inputs=(IMAGE_INPUT_INLINE, IMAGE_INPUT_URL),
        ordered_frames_supported=True,
        source_key="dashscope",
    ),
    _BuiltinRule(
        providers=frozenset({"volcengine", "shuying_official"}),
        protocols=frozenset(
            {PROTOCOL_DOUBAO_CHAT, PROTOCOL_VOLCENGINE_ARK, PROTOCOL_OPENAI_COMPATIBLE}
        ),
        model_patterns=(
            "doubao-1-5-vision-lite*",
            "doubao-1-5-vision-pro*",
            "doubao-seed-1-6-vision*",
            "doubao-seed-1.6-vision*",
            "doubao-seed-2-*",
        ),
        # Ark's official Chat SDK defines ``video_url.url`` as either a URL or
        # base64-encoded video data. Both are native video, never frame input.
        native_video_inputs=(VIDEO_INPUT_URL, VIDEO_INPUT_INLINE),
        image_inputs=(IMAGE_INPUT_INLINE, IMAGE_INPUT_URL),
        ordered_frames_supported=True,
        source_key="volcengine",
    ),
)


def normalize_vision_protocol(value: Any) -> str:
    normalized = _slug(value)
    return _PROTOCOL_ALIASES.get(normalized, normalized)


def _slug(value: Any) -> str:
    text = str(value or "").strip().lower().replace("_", "-")
    return re.sub(r"-+", "-", text).strip("-")


def _normalize_model(value: Any) -> str:
    model = str(value or "").strip()
    if model.lower().startswith("models/"):
        model = model[7:]
    return model.lower()


def _normalize_video_input(value: Any) -> str:
    normalized = _slug(value)
    return _VIDEO_INPUT_ALIASES.get(normalized, normalized.replace("-", "_"))


def _normalize_image_input(value: Any) -> str:
    normalized = _slug(value)
    return _IMAGE_INPUT_ALIASES.get(normalized, normalized.replace("-", "_"))


def _as_values(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, str):
        return [item for item in re.split(r"[,;\n]+", value) if item.strip()]
    if isinstance(value, Mapping):
        return [key for key, enabled in value.items() if bool(enabled)]
    if isinstance(value, Iterable):
        return list(value)
    return [value]


def _ordered_unique(values: Iterable[str]) -> tuple[str, ...]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return tuple(result)


def _provider_identity(
    provider_config: Mapping[str, Any] | None,
    provider_key: Any = None,
) -> str:
    provider = provider_config if isinstance(provider_config, Mapping) else {}
    candidates = (
        provider_key,
        provider.get("provider_key"),
        provider.get("provider_id"),
        provider.get("id"),
        provider.get("key"),
        provider.get("provider"),
        provider.get("name"),
    )
    for candidate in candidates:
        normalized = _slug(candidate)
        if not normalized:
            continue
        return _PROVIDER_ALIASES.get(normalized, normalized)

    base_urls = (
        str(provider.get("base_url") or "").strip().lower(),
        str(provider.get("gemini_native_base_url") or "").strip().lower(),
        str(provider.get("gemini_native_file_upload_base_url") or "").strip().lower(),
    )
    known_hosts = (
        ("service.invalid", "shuying_official"),
        ("generativelanguage.googleapis.com", "google"),
        ("api.openai.com", "openai"),
        ("api.anthropic.com", "anthropic"),
        ("dashscope.aliyuncs.com", "dashscope"),
        ("ark.cn-beijing.volces.com", "volcengine"),
    )
    for base_url in base_urls:
        for host, identity in known_hosts:
            if host in base_url:
                return identity

    api_type = normalize_vision_protocol(provider.get("api_type"))
    by_protocol = {
        PROTOCOL_GEMINI_NATIVE: "google",
        PROTOCOL_ANTHROPIC_MESSAGES: "anthropic",
        PROTOCOL_QWEN_CHAT: "dashscope",
        PROTOCOL_DASHSCOPE: "dashscope",
        PROTOCOL_DOUBAO_CHAT: "volcengine",
        PROTOCOL_VOLCENGINE_ARK: "volcengine",
    }
    return by_protocol.get(api_type, "")


def is_shuying_official_provider(
    provider_config: Mapping[str, Any] | None = None,
    provider_key: Any = None,
) -> bool:
    """Identify the official aggregate without trusting stale route fields."""

    return _provider_identity(provider_config, provider_key) == "shuying_official"


def _model_matches(model: str, patterns: Sequence[str]) -> bool:
    normalized = _normalize_model(model)
    if any(marker in normalized for marker in _VIDEO_MODEL_EXCLUSION_MARKERS):
        return False
    return any(fnmatch.fnmatchcase(normalized, _normalize_model(pattern)) for pattern in patterns)


def _configured_matrix(
    provider_config: Mapping[str, Any] | None,
) -> tuple[bool, Any]:
    provider = provider_config if isinstance(provider_config, Mapping) else {}
    for field in (
        "vision_model_capabilities",
        "vision_capabilities",
        "visual_model_capabilities",
    ):
        if field in provider:
            return True, provider.get(field)
    return False, None


def _looks_like_protocol(value: Any) -> bool:
    normalized = normalize_vision_protocol(value)
    return normalized in set(_PROTOCOL_ALIASES.values())


def _configured_rows(raw: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes, bytearray)):
        for item in raw:
            if not isinstance(item, Mapping):
                raise VisionCapabilityConfigurationError(
                    "vision capability rows must be mappings"
                )
            rows.append(dict(item))
        return rows
    if not isinstance(raw, Mapping):
        raise VisionCapabilityConfigurationError(
            "vision_model_capabilities must be a mapping or list"
        )

    for outer_key, outer_value in raw.items():
        if _looks_like_protocol(outer_key):
            if not isinstance(outer_value, Mapping):
                raise VisionCapabilityConfigurationError(
                    f"protocol capability {outer_key!r} must map models to declarations"
                )
            for model_pattern, declaration in outer_value.items():
                if not isinstance(declaration, Mapping):
                    raise VisionCapabilityConfigurationError(
                        f"capability for {model_pattern!r} must be a mapping"
                    )
                rows.append(
                    {
                        **dict(declaration),
                        "model": declaration.get("model") or model_pattern,
                        "protocol": declaration.get("protocol") or outer_key,
                    }
                )
            continue

        if not isinstance(outer_value, Mapping):
            raise VisionCapabilityConfigurationError(
                f"capability for {outer_key!r} must be a mapping"
            )
        protocols = outer_value.get("protocols")
        if isinstance(protocols, Mapping):
            shared = {
                key: value
                for key, value in outer_value.items()
                if key != "protocols"
            }
            for protocol, declaration in protocols.items():
                if not isinstance(declaration, Mapping):
                    raise VisionCapabilityConfigurationError(
                        f"protocol capability for {outer_key!r} must be a mapping"
                    )
                rows.append(
                    {
                        **shared,
                        **dict(declaration),
                        "model": declaration.get("model") or outer_key,
                        "protocol": declaration.get("protocol") or protocol,
                    }
                )
            continue
        row = dict(outer_value)
        row.setdefault("model", outer_key)
        rows.append(row)
    return rows


def _row_patterns(row: Mapping[str, Any]) -> tuple[str, ...]:
    value = row.get("model") or row.get("model_pattern") or row.get("models")
    patterns = tuple(str(item).strip() for item in _as_values(value) if str(item).strip())
    if not patterns:
        raise VisionCapabilityConfigurationError(
            "every vision capability row requires an exact model or model pattern"
        )
    return patterns


def _row_protocols(row: Mapping[str, Any]) -> tuple[str, ...]:
    value = row.get("protocol") or row.get("protocol_name") or row.get("protocols")
    protocols = tuple(
        normalize_vision_protocol(item)
        for item in _as_values(value)
        if str(item or "").strip()
    )
    if not protocols:
        raise VisionCapabilityConfigurationError(
            "every vision capability row requires an explicit protocol"
        )
    return protocols


def _pattern_specificity(pattern: str) -> tuple[int, int]:
    wildcard_count = pattern.count("*") + pattern.count("?") + pattern.count("[")
    return (-wildcard_count, len(pattern.replace("*", "").replace("?", "")))


def _matching_configured_row(
    raw: Any,
    protocol: str,
    model: str,
) -> Mapping[str, Any] | None:
    matches: list[tuple[tuple[int, int], Mapping[str, Any]]] = []
    normalized_model = _normalize_model(model)
    for row in _configured_rows(raw):
        if protocol not in _row_protocols(row):
            continue
        matched_patterns = [
            pattern
            for pattern in _row_patterns(row)
            if fnmatch.fnmatchcase(normalized_model, _normalize_model(pattern))
        ]
        if not matched_patterns:
            continue
        score = max(_pattern_specificity(pattern) for pattern in matched_patterns)
        matches.append((score, row))
    if not matches:
        return None
    best_score = max(score for score, _row in matches)
    winners = [row for score, row in matches if score == best_score]
    if len(winners) != 1:
        raise VisionCapabilityConfigurationError(
            f"ambiguous vision capability declarations for protocol={protocol!r}, model={model!r}"
        )
    return winners[0]


def _first_present(row: Mapping[str, Any], fields: Sequence[str]) -> Any:
    for field in fields:
        if field in row:
            return row.get(field)
    return None


def _capability_from_configured_row(
    provider: str,
    protocol: str,
    model: str,
    row: Mapping[str, Any],
) -> VisionModelCapability:
    raw_video_inputs = _first_present(
        row,
        (
            "native_video_inputs",
            "native_video_transports",
            "video_inputs",
            "video_transports",
        ),
    )
    video_inputs = [
        _normalize_video_input(item) for item in _as_values(raw_video_inputs)
    ]
    boolean_inputs = (
        ("supports_gemini_files", VIDEO_INPUT_GEMINI_FILE),
        ("supports_inline_video", VIDEO_INPUT_INLINE),
        ("supports_video_url", VIDEO_INPUT_URL),
    )
    for field, input_mode in boolean_inputs:
        if row.get(field) is True:
            video_inputs.append(input_mode)
    video_inputs_tuple = _ordered_unique(video_inputs)

    native_flag = _first_present(
        row,
        ("native_video", "supports_native_video", "native_video_input"),
    )
    if native_flag is True and not video_inputs_tuple:
        raise VisionCapabilityConfigurationError(
            "native_video=true requires at least one explicit native video input"
        )
    if native_flag is False and video_inputs_tuple:
        raise VisionCapabilityConfigurationError(
            "native_video=false conflicts with declared native video inputs"
        )
    if NON_NATIVE_INPUT_ORDERED_FRAMES in video_inputs_tuple:
        raise VisionCapabilityConfigurationError(
            "ordered_frames is not native video input and cannot be declared as one"
        )
    unknown_video_inputs = set(video_inputs_tuple).difference(NATIVE_VIDEO_INPUTS)
    if unknown_video_inputs:
        raise VisionCapabilityConfigurationError(
            "unknown native video inputs: " + ", ".join(sorted(unknown_video_inputs))
        )

    raw_image_inputs = _first_present(
        row,
        ("image_inputs", "image_transports", "native_image_inputs"),
    )
    image_inputs = [
        _normalize_image_input(item) for item in _as_values(raw_image_inputs)
    ]
    if row.get("supports_image_url") is True:
        image_inputs.append(IMAGE_INPUT_URL)
    if row.get("supports_inline_image") is True:
        image_inputs.append(IMAGE_INPUT_INLINE)

    ordered_frames = bool(
        row.get("supports_ordered_frames")
        or row.get("ordered_frames_supported")
    )
    if row.get("allow_model_fallback") is True or str(row.get("fallback_model") or "").strip():
        raise VisionCapabilityConfigurationError(
            "vision capability declarations cannot authorize a fallback model"
        )
    if row.get("allow_evidence_reduction") is True or row.get("preserves_full_evidence") is False:
        raise VisionCapabilityConfigurationError(
            "vision capability declarations cannot reduce the evidence layer"
        )
    if row.get("selectable_for_video") is False and video_inputs_tuple:
        raise VisionCapabilityConfigurationError(
            "selectable_for_video=false conflicts with native video inputs"
        )

    sources = _ordered_unique(
        str(item).strip()
        for item in _as_values(row.get("source_urls") or row.get("source_url"))
        if str(item).strip()
    )
    return VisionModelCapability(
        provider=provider,
        protocol=protocol,
        model=str(model).strip(),
        native_video_inputs=video_inputs_tuple,
        image_inputs=_ordered_unique(image_inputs),
        ordered_frames_supported=ordered_frames,
        declaration="provider_config",
        source_urls=sources,
    )


def _declared_provider_protocols(provider_config: Mapping[str, Any] | None) -> set[str]:
    provider = provider_config if isinstance(provider_config, Mapping) else {}
    result: set[str] = set()
    for value in (
        provider.get("api_type"),
        provider.get("protocol"),
        provider.get("vision_protocol"),
    ):
        normalized = normalize_vision_protocol(value)
        if normalized and normalized not in {"multi-protocol", "multi"}:
            result.add(normalized)
    for field in (
        "family_adapters",
        "family_protocols",
        "model_protocol_overrides",
        "customer_bucket_video_protocols",
    ):
        mapping = provider.get(field)
        if isinstance(mapping, Mapping):
            result.update(
                normalize_vision_protocol(value)
                for value in mapping.values()
                if str(value or "").strip()
            )
    return result


def resolve_vision_model_capability(
    provider_config: Mapping[str, Any] | None,
    protocol: Any,
    model: Any,
    *,
    provider_key: Any = None,
) -> VisionModelCapability:
    """Resolve one exact provider/protocol/model capability or fail closed."""

    model_id = str(model or "").strip()
    protocol_id = normalize_vision_protocol(protocol)
    if not model_id:
        raise UnknownVisionModelCapabilityError("visual model is required")
    if not protocol_id:
        raise UnknownVisionModelCapabilityError(
            f"protocol is required for visual model {model_id!r}"
        )

    provider = _provider_identity(provider_config, provider_key)
    has_configured_matrix, raw_matrix = _configured_matrix(provider_config)
    if has_configured_matrix:
        row = _matching_configured_row(raw_matrix, protocol_id, model_id)
        if row is None:
            raise UnknownVisionModelCapabilityError(
                f"no configured vision capability for provider={provider or 'unknown'!r}, "
                f"protocol={protocol_id!r}, model={model_id!r}"
            )
        capability = _capability_from_configured_row(
            provider or "configured_provider", protocol_id, model_id, row
        )
    else:
        if not provider:
            raise UnknownVisionModelCapabilityError(
                f"provider identity is required for protocol={protocol_id!r}, model={model_id!r}"
            )
        declared_protocols = _declared_provider_protocols(provider_config)
        if declared_protocols and protocol_id not in declared_protocols:
            raise UnknownVisionModelCapabilityError(
                f"provider {provider!r} does not declare protocol {protocol_id!r}"
            )

        matches = [
            rule
            for rule in _BUILTIN_RULES
            if provider in rule.providers
            and protocol_id in rule.protocols
            and _model_matches(model_id, rule.model_patterns)
        ]
        if not matches:
            raise UnknownVisionModelCapabilityError(
                f"unknown vision capability for provider={provider!r}, "
                f"protocol={protocol_id!r}, model={model_id!r}"
            )
        if len(matches) != 1:
            raise VisionCapabilityConfigurationError(
                f"ambiguous built-in vision capability for provider={provider!r}, "
                f"protocol={protocol_id!r}, model={model_id!r}"
            )
        rule = matches[0]
        capability = VisionModelCapability(
            provider=provider,
            protocol=protocol_id,
            model=model_id,
            native_video_inputs=rule.native_video_inputs,
            image_inputs=rule.image_inputs,
            ordered_frames_supported=rule.ordered_frames_supported,
            declaration="builtin",
            source_urls=tuple(OFFICIAL_CAPABILITY_SOURCES[rule.source_key]),
        )

    if provider == "shuying_official" and protocol_id == PROTOCOL_GEMINI_NATIVE:
        if VIDEO_INPUT_INLINE not in capability.native_video_inputs:
            raise UnknownVisionModelCapabilityError(
                "述影 API 官方 Gemini 未声明 inline_video，已停止识别。"
            )
        capability = replace(
            capability,
            native_video_inputs=(VIDEO_INPUT_INLINE,),
            ordered_frames_supported=False,
        )
    return capability


def require_native_video_model(
    provider_config: Mapping[str, Any] | None,
    protocol: Any,
    model: Any,
    *,
    provider_key: Any = None,
) -> VisionModelCapability:
    """Return capability only when the exact route accepts native video."""

    capability = resolve_vision_model_capability(
        provider_config, protocol, model, provider_key=provider_key
    )
    if not capability.supports_native_video:
        reason = "image/ordered-frame input is not native video input"
        raise NativeVideoRequiredError(
            f"model {capability.model!r} is not selectable for video recognition: {reason}"
        )
    return capability


def negotiate_native_video_transport(
    provider_config: Mapping[str, Any] | None,
    protocol: Any,
    model: Any,
    requested_transport: Any = None,
    *,
    provider_key: Any = None,
) -> NativeVideoTransportPlan:
    """Select a declared native-video input without fallback or degradation."""

    capability = require_native_video_model(
        provider_config, protocol, model, provider_key=provider_key
    )
    if requested_transport is None or not str(requested_transport).strip():
        selected_input = capability.native_video_inputs[0]
    else:
        selected_input = _normalize_video_input(requested_transport)
        if selected_input == NON_NATIVE_INPUT_ORDERED_FRAMES:
            raise NativeVideoRequiredError(
                "ordered_frames is not an allowed video-recognition route; "
                "the selected model must receive native video"
            )
        if selected_input not in capability.native_video_inputs:
            raise NativeVideoRequiredError(
                f"model {capability.model!r} does not support native video input "
                f"{selected_input!r} through protocol {capability.protocol!r}"
            )
    return NativeVideoTransportPlan(
        provider=capability.provider,
        protocol=capability.protocol,
        selected_model=capability.model,
        video_input=selected_input,
        capability=capability,
    )


def is_native_video_model(
    provider_config: Mapping[str, Any] | None,
    protocol: Any,
    model: Any,
    *,
    provider_key: Any = None,
) -> bool:
    """Fail-closed predicate used by model discovery and dropdown filtering."""

    try:
        require_native_video_model(
            provider_config, protocol, model, provider_key=provider_key
        )
    except VisionModelCapabilityError:
        return False
    return True


def filter_native_video_models(
    provider_config: Mapping[str, Any] | None,
    protocol: Any,
    models: Iterable[Any],
    *,
    provider_key: Any = None,
) -> list[str]:
    """Keep only documented native-video models, preserving source order."""

    result: list[str] = []
    seen: set[str] = set()
    for model in models or ():
        model_id = str(model or "").strip()
        key = _normalize_model(model_id)
        if not model_id or key in seen:
            continue
        seen.add(key)
        if is_native_video_model(
            provider_config, protocol, model_id, provider_key=provider_key
        ):
            result.append(model_id)
    return result


def get_native_video_capability_for_bridge(
    provider_config: Mapping[str, Any] | None,
    protocol: Any,
    model: Any,
    *,
    provider_key: Any = None,
) -> dict[str, Any]:
    """Resolve a bridge-ready native-video contract or raise explicitly.

    This intentionally uses ``require_native_video_model`` rather than the
    broader visual capability resolver. A bridge cannot accidentally treat an
    image-only or ordered-frame model as selectable video input.
    """

    return require_native_video_model(
        provider_config,
        protocol,
        model,
        provider_key=provider_key,
    ).to_bridge_dict()


def _customer_provider_credential_source(
    provider: str,
    provider_config: Mapping[str, Any] | None,
    explicit_source: Any = None,
) -> str:
    source = str(explicit_source or "").strip()
    if source:
        return source
    config = provider_config if isinstance(provider_config, Mapping) else {}
    for field in (
        "video_credential_source",
        "credential_source",
        "api_key_source",
    ):
        source = str(config.get(field) or "").strip()
        if source:
            return source
    if not str(config.get("api_key") or config.get("apiKey") or "").strip():
        return ""
    if provider == "volcengine":
        return "customer_ark_api_key"
    if provider == "dashscope":
        return "customer_dashscope_api_key"
    return "customer"


def _validated_optional_file_size(value: Any) -> int | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        size = int(value)
    except (TypeError, ValueError) as error:
        raise CommercialNativeVideoUnavailableError(
            "video file size must be a positive integer"
        ) from error
    if size <= 0:
        raise CommercialNativeVideoUnavailableError(
            "video file size must be a positive integer"
        )
    return size


def get_commercial_native_video_capability_for_bridge(
    provider_config: Mapping[str, Any] | None,
    protocol: Any,
    model: Any,
    *,
    provider_key: Any = None,
    has_user_bucket: bool = False,
    credential_source: Any = None,
    video_file_size_bytes: Any = None,
) -> dict[str, Any]:
    """Resolve the current commercial picker contract without changing routes.

    Customer-bucket mode intentionally returns the existing native capability
    unchanged.  No-bucket mode is stricter: media must move from the desktop
    directly to a provider-owned production interface, with zero video bytes
    through ShuYing.  A provider's temporary upload feature is not enough.
    """

    capability = require_native_video_model(
        provider_config,
        protocol,
        model,
        provider_key=provider_key,
    )
    record = capability.to_bridge_dict()
    if (
        capability.provider == "shuying_official"
        and capability.protocol == PROTOCOL_GEMINI_NATIVE
        and VIDEO_INPUT_INLINE in capability.native_video_inputs
    ):
        record["native_video_inputs"] = [VIDEO_INPUT_INLINE]
        record["nativeVideoInputs"] = [VIDEO_INPUT_INLINE]
        record.update(
            {
                "commercial_video_selectable": True,
                "commercialVideoSelectable": True,
                "production_approved": True,
                "productionApproved": True,
                "bucket_mode": "with_bucket" if has_user_bucket else "without_bucket",
                "bucketMode": "with_bucket" if has_user_bucket else "without_bucket",
                "recognition_media_route": "local_video_bucket_inline",
                "recognitionMediaRoute": "local_video_bucket_inline",
                "local_video_bucket_required": True,
                "localVideoBucketRequired": True,
                "video_bucket_text_required": True,
                "videoBucketTextRequired": True,
                "requires_gemini_files_api": False,
                "requiresGeminiFilesApi": False,
                "video_bytes_via_shuying": True,
                "videoBytesViaShuying": True,
            }
        )
        return record
    if bool(has_user_bucket):
        if VIDEO_INPUT_URL in capability.native_video_inputs:
            record["native_video_inputs"] = [VIDEO_INPUT_URL]
            record["nativeVideoInputs"] = [VIDEO_INPUT_URL]
        record.update(
            {
                "commercial_video_selectable": True,
                "commercialVideoSelectable": True,
                "production_approved": True,
                "productionApproved": True,
                "bucket_mode": "with_bucket",
                "bucketMode": "with_bucket",
                "video_bytes_via_shuying": False,
                "videoBytesViaShuying": False,
            }
        )
        return record

    provider = capability.provider
    size_bytes = _validated_optional_file_size(video_file_size_bytes)
    if provider == "dashscope":
        from shuying_app.features.video_copywriting.qwen_client_direct_video import (
            qwen_no_bucket_capability,
        )

        no_bucket = qwen_no_bucket_capability(
            model=capability.model,
            credential_source=_customer_provider_credential_source(
                provider,
                provider_config,
                credential_source,
            ),
            file_size_bytes=size_bytes,
            has_customer_bucket=False,
        )
        raise CommercialNativeVideoUnavailableError(no_bucket.reason)

    if provider == "volcengine":
        from shuying_app.features.video_copywriting.doubao_client_direct_video import (
            doubao_no_bucket_capability,
        )

        no_bucket = doubao_no_bucket_capability(
            model=capability.model,
            credential_source=_customer_provider_credential_source(
                provider,
                provider_config,
                credential_source,
            ),
            has_customer_bucket=False,
        )
        if not no_bucket.available:
            raise CommercialNativeVideoUnavailableError(no_bucket.reason)
        if size_bytes is not None and size_bytes > no_bucket.max_bytes:
            raise CommercialNativeVideoUnavailableError(
                "the video exceeds the official 512 MB Ark Files API limit"
            )
        record.update(
            {
                "native_video_inputs": [VIDEO_INPUT_PROVIDER_FILE],
                "nativeVideoInputs": [VIDEO_INPUT_PROVIDER_FILE],
                "commercial_video_selectable": True,
                "commercialVideoSelectable": True,
                "production_approved": True,
                "productionApproved": True,
                "bucket_mode": "without_bucket",
                "bucketMode": "without_bucket",
                "client_direct_route": no_bucket.route,
                "clientDirectRoute": no_bucket.route,
                "max_video_bytes": no_bucket.max_bytes,
                "maxVideoBytes": no_bucket.max_bytes,
                "video_file_size_verified": size_bytes is not None,
                "videoFileSizeVerified": size_bytes is not None,
                "video_file_size_preflight_required": True,
                "videoFileSizePreflightRequired": True,
                "requires_customer_ark_api_key": True,
                "requiresCustomerArkApiKey": True,
                "video_bytes_via_shuying": False,
                "videoBytesViaShuying": False,
            }
        )
        return record

    if (
        provider == "google"
        and capability.protocol == PROTOCOL_GEMINI_NATIVE
        and VIDEO_INPUT_GEMINI_FILE in capability.native_video_inputs
    ):
        record["native_video_inputs"] = [VIDEO_INPUT_GEMINI_FILE]
        record["nativeVideoInputs"] = [VIDEO_INPUT_GEMINI_FILE]
        record.update(
            {
                "commercial_video_selectable": True,
                "commercialVideoSelectable": True,
                "production_approved": True,
                "productionApproved": True,
                "bucket_mode": "without_bucket",
                "bucketMode": "without_bucket",
                "recognition_media_route": (
                    "local_video_bucket_relay_url"
                    if provider == "shuying_official"
                    else "local_video_bucket_gemini_file_uri"
                ),
                "recognitionMediaRoute": (
                    "local_video_bucket_relay_url"
                    if provider == "shuying_official"
                    else "local_video_bucket_gemini_file_uri"
                ),
                "video_bytes_via_shuying": provider == "shuying_official",
                "videoBytesViaShuying": provider == "shuying_official",
            }
        )
        return record

    raise CommercialNativeVideoUnavailableError(
        f"model {capability.model!r} has no verified production no-bucket "
        "client-direct video route"
    )


def get_video_recognition_bucket_capability_for_bridge(
    provider_config: Mapping[str, Any] | None,
    protocol: Any,
    model: Any,
    *,
    provider_key: Any = None,
    has_user_bucket: bool = False,
) -> dict[str, Any]:
    """Resolve the exact media contract used by the recognition picker.

    Customer-bucket mode requires a real video URL input for providers that
    explicitly support that route. ShuYing aggregate Gemini is the fixed
    exception: both bucket modes use the complete local videoBucket file and
    txt evidence with GenerateContent inlineData. Neither mode authorizes
    ordered frames, a text-only request, model substitution, or evidence
    reduction.
    """

    capability = require_native_video_model(
        provider_config,
        protocol,
        model,
        provider_key=provider_key,
    )
    provider_mapping = provider_config if isinstance(provider_config, Mapping) else {}
    shuying_inline_only = (
        capability.provider == "shuying_official"
        and capability.protocol == PROTOCOL_GEMINI_NATIVE
    )
    file_transport = str(provider_mapping.get("gemini_file_transport") or "").strip().lower()
    if shuying_inline_only:
        file_transport = ""
    gemini_file_transport_enabled = (
        capability.provider == "google"
        and capability.protocol == PROTOCOL_GEMINI_NATIVE
        and VIDEO_INPUT_GEMINI_FILE in capability.native_video_inputs
        and provider_mapping.get("gemini_native_file_upload") is True
        and file_transport in {"native-file-uri", "relay-url"}
    )
    required_input = VIDEO_INPUT_INLINE if shuying_inline_only else (
        VIDEO_INPUT_URL if bool(has_user_bucket) else VIDEO_INPUT_INLINE
    )
    if (
        gemini_file_transport_enabled
    ):
        required_input = VIDEO_INPUT_GEMINI_FILE
    if required_input not in capability.native_video_inputs:
        route_name = (
            "customer-bucket video URL"
            if has_user_bucket
            else "local videoBucket Gemini Files URI"
        )
        raise CommercialNativeVideoUnavailableError(
            f"model {capability.model!r} does not support the required {route_name} route"
        )

    local_file_route = (
        "local_video_bucket_relay_url"
        if file_transport == "relay-url"
        else "local_video_bucket_gemini_file_uri"
    )
    recognition_route = (
        "local_video_bucket_inline"
        if shuying_inline_only
        else (
            local_file_route
            if required_input == VIDEO_INPUT_GEMINI_FILE
            else "user_bucket_signed_url"
            if has_user_bucket
            else "local_video_bucket_inline"
        )
    )
    record = capability.to_bridge_dict()
    record["native_video_inputs"] = [required_input]
    record["nativeVideoInputs"] = [required_input]
    record.update(
        {
            "commercial_video_selectable": True,
            "commercialVideoSelectable": True,
            "production_approved": True,
            "productionApproved": True,
            "bucket_mode": "with_bucket" if has_user_bucket else "without_bucket",
            "bucketMode": "with_bucket" if has_user_bucket else "without_bucket",
            "recognition_media_route": recognition_route,
            "recognitionMediaRoute": recognition_route,
            "local_video_bucket_required": required_input != VIDEO_INPUT_URL,
            "localVideoBucketRequired": required_input != VIDEO_INPUT_URL,
            "video_bucket_text_required": True,
            "videoBucketTextRequired": True,
            "requires_gemini_files_api": False,
            "requiresGeminiFilesApi": False,
            "video_bytes_via_shuying": bool(
                (shuying_inline_only or required_input == VIDEO_INPUT_GEMINI_FILE)
                and capability.provider == "shuying_official"
            ),
            "videoBytesViaShuying": bool(
                (shuying_inline_only or required_input == VIDEO_INPUT_GEMINI_FILE)
                and capability.provider == "shuying_official"
            ),
            "preserves_full_evidence": True,
            "preservesFullEvidence": True,
            "allows_model_fallback": False,
            "allowsModelFallback": False,
            "allows_evidence_reduction": False,
            "allowsEvidenceReduction": False,
        }
    )
    return record


def get_native_video_capabilities_for_bridge(
    provider_config: Mapping[str, Any] | None,
    protocol: Any,
    models: Iterable[Any],
    *,
    provider_key: Any = None,
) -> list[dict[str, Any]]:
    """Return bridge records only for explicitly native-video models."""

    result: list[dict[str, Any]] = []
    for model in filter_native_video_models(
        provider_config,
        protocol,
        models,
        provider_key=provider_key,
    ):
        result.append(
            get_native_video_capability_for_bridge(
                provider_config,
                protocol,
                model,
                provider_key=provider_key,
            )
        )
    return result


# Public naming aliases used by different backend layers.
resolve_vision_capability = resolve_vision_model_capability
negotiate_vision_model_transport = negotiate_native_video_transport
supports_native_video = is_native_video_model
filter_video_recognition_models = filter_native_video_models
list_selectable_native_video_models = filter_native_video_models


__all__ = [
    "CapabilityError",
    "CommercialNativeVideoUnavailableError",
    "IMAGE_INPUT_FILE",
    "IMAGE_INPUT_INLINE",
    "IMAGE_INPUT_URL",
    "NATIVE_VIDEO_INPUTS",
    "NON_NATIVE_INPUT_ORDERED_FRAMES",
    "NativeVideoRequiredError",
    "NativeVideoTransportPlan",
    "OFFICIAL_CAPABILITY_SOURCES",
    "PROTOCOL_ANTHROPIC_MESSAGES",
    "PROTOCOL_DASHSCOPE",
    "PROTOCOL_DOUBAO_CHAT",
    "PROTOCOL_GEMINI_NATIVE",
    "PROTOCOL_OPENAI_CHAT",
    "PROTOCOL_OPENAI_COMPATIBLE",
    "PROTOCOL_QWEN_CHAT",
    "PROTOCOL_VOLCENGINE_ARK",
    "TRANSPORT_GEMINI_FILE",
    "TRANSPORT_INLINE_VIDEO",
    "TRANSPORT_ORDERED_FRAMES",
    "TRANSPORT_VIDEO_URL",
    "UnknownCapabilityError",
    "UnknownVisionModelCapabilityError",
    "VIDEO_INPUT_GEMINI_FILE",
    "VIDEO_INPUT_PROVIDER_FILE",
    "VIDEO_INPUT_INLINE",
    "VIDEO_INPUT_URL",
    "VisionCapabilityConfigurationError",
    "VisionModelCapability",
    "VisionModelCapabilityError",
    "filter_native_video_models",
    "filter_video_recognition_models",
    "get_native_video_capabilities_for_bridge",
    "get_native_video_capability_for_bridge",
    "get_commercial_native_video_capability_for_bridge",
    "get_video_recognition_bucket_capability_for_bridge",
    "is_shuying_official_provider",
    "is_native_video_model",
    "list_selectable_native_video_models",
    "negotiate_native_video_transport",
    "negotiate_vision_model_transport",
    "normalize_vision_protocol",
    "require_native_video_model",
    "resolve_vision_capability",
    "resolve_vision_model_capability",
    "supports_native_video",
]
