# -*- coding: utf-8 -*-
"""Read-only depth-method library bundled with every ShuYing installation.

The source prose is available to the learning-library UI for analysis, but it
is never returned by :func:`build_builtin_analysis_method_instruction`.  Model
prompts receive anonymous method cards only, so facts and wording from an old
film cannot leak into a new project.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any, Iterable


BUILTIN_ANALYSIS_SCHEMA_VERSION = 1
BUILTIN_ANALYSIS_LIBRARY_ID = "shuying-builtin-depth-analysis"
BUILTIN_ANALYSIS_ITEM_COUNT = 9
BUILTIN_ANALYSIS_METHOD_MARKER = "BUILTIN_DEPTH_ANALYSIS_LIBRARY_V1"
PROTECTED_BUILTIN_ANALYSIS_BUNDLE_TYPE = "builtin_analysis_library"
PROTECTED_BUILTIN_ANALYSIS_BUNDLE_VERSION = 1
PROTECTED_BUILTIN_ANALYSIS_FILENAME = "builtin_analysis_library.bin"

_REQUIRED_METHOD_FIELDS = (
    "openingMethod",
    "openingTemplate",
    "endingMethod",
    "depthMethod",
    "qualityGate",
)
_ALLOWED_SOURCE_COUNTS = {
    "verified_user_reference": 7,
    "software_generated_reference": 1,
    "user_requirement_method_card": 1,
}
_ALLOWED_PROMPT_STAGES = frozenset({"opening", "ending", "depth"})
_ALLOWED_STAGE_ROLES = frozenset(
    {
        "approved_user_style_reference",
        "generated_diagnostic_reference",
    }
)


class BuiltinAnalysisLibraryError(RuntimeError):
    """The authoritative built-in analysis resource is missing or invalid."""


def builtin_analysis_index_path(backend_root: Path | str | None = None) -> Path:
    """Return the authoritative plaintext index used by source checkouts."""

    if backend_root is None:
        backend_root = Path(__file__).resolve().parents[2]
    return (
        Path(backend_root).expanduser().resolve()
        / "extra_resources"
        / "builtin_analysis_library"
        / "index.json"
    )


def builtin_analysis_bundle_path(backend_root: Path | str | None = None) -> Path:
    """Return the protected bundle path used by customer builds."""

    if backend_root is None:
        backend_root = Path(__file__).resolve().parents[2]
    return (
        Path(backend_root).expanduser().resolve()
        / "extra_resources"
        / PROTECTED_BUILTIN_ANALYSIS_FILENAME
    )


def builtin_analysis_resource_path(backend_root: Path | str | None = None) -> Path:
    """Choose plaintext in development and the protected bundle in releases.

    A source checkout intentionally keeps using ``index.json`` even when a
    developer has generated a nearby test bundle.  Protected builds omit the
    plaintext directory, so the same lookup then selects the ``.bin`` file.
    """

    index_path = builtin_analysis_index_path(backend_root)
    if index_path.is_file():
        return index_path
    bundle_path = builtin_analysis_bundle_path(backend_root)
    if bundle_path.is_file():
        return bundle_path
    # Preserve the longstanding, useful missing-index error in development.
    return index_path


def _read_index(index_path: Path) -> dict[str, Any]:
    if not index_path.exists() or not index_path.is_file():
        raise BuiltinAnalysisLibraryError(
            f"Built-in analysis index does not exist: {index_path}"
        )
    try:
        raw = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise BuiltinAnalysisLibraryError(
            f"Built-in analysis index is unreadable: {index_path}: {error}"
        ) from error
    if not isinstance(raw, dict):
        raise BuiltinAnalysisLibraryError("Built-in analysis index must be a JSON object.")
    return raw


def _read_protected_bundle(bundle_path: Path) -> tuple[dict[str, Any], dict[str, str]]:
    if not bundle_path.exists() or not bundle_path.is_file():
        raise BuiltinAnalysisLibraryError(
            f"Built-in analysis protected bundle does not exist: {bundle_path}"
        )
    try:
        from shuying_app.features.skill_manager.logic_protected_bundle import (
            decrypt_protected_payload,
        )

        payload = decrypt_protected_payload(bundle_path)
    except (OSError, ValueError) as error:
        raise BuiltinAnalysisLibraryError(
            f"Built-in analysis protected bundle is unreadable: {bundle_path}: {error}"
        ) from error

    if payload.get("version") != PROTECTED_BUILTIN_ANALYSIS_BUNDLE_VERSION:
        raise BuiltinAnalysisLibraryError(
            "Unsupported built-in analysis protected bundle version."
        )
    if payload.get("bundleType") != PROTECTED_BUILTIN_ANALYSIS_BUNDLE_TYPE:
        raise BuiltinAnalysisLibraryError(
            "Unexpected built-in analysis protected bundle type."
        )
    raw = payload.get("index")
    contents = payload.get("contents")
    if not isinstance(raw, dict):
        raise BuiltinAnalysisLibraryError(
            "Built-in analysis protected bundle has no index object."
        )
    if not isinstance(contents, dict) or any(
        not isinstance(key, str) or not isinstance(value, str)
        for key, value in contents.items()
    ):
        raise BuiltinAnalysisLibraryError(
            "Built-in analysis protected bundle has an invalid contents object."
        )
    if payload.get("libraryId") != raw.get("libraryId"):
        raise BuiltinAnalysisLibraryError(
            "Built-in analysis protected bundle libraryId mismatch."
        )
    if payload.get("libraryVersion") != raw.get("libraryVersion"):
        raise BuiltinAnalysisLibraryError(
            "Built-in analysis protected bundle libraryVersion mismatch."
        )
    if payload.get("itemCount") != BUILTIN_ANALYSIS_ITEM_COUNT:
        raise BuiltinAnalysisLibraryError(
            "Built-in analysis protected bundle itemCount mismatch."
        )
    return dict(raw), dict(contents)


def _normalize_content_key(relative_value: Any, item_id: str) -> str:
    value = str(relative_value or "").strip()
    relative = Path(value)
    if (
        not value
        or relative.is_absolute()
        or ".." in relative.parts
        or relative == Path(".")
    ):
        raise BuiltinAnalysisLibraryError(
            f"Built-in analysis item {item_id} has a non-relative contentFile."
        )
    return relative.as_posix()


def _resolve_content_path(resource_root: Path, relative_value: Any, item_id: str) -> Path:
    value = _normalize_content_key(relative_value, item_id)
    relative = Path(value)
    candidate = (resource_root / relative).resolve()
    if candidate != resource_root and resource_root not in candidate.parents:
        raise BuiltinAnalysisLibraryError(
            f"Built-in analysis item {item_id} escapes the resource root."
        )
    if not candidate.exists() or not candidate.is_file():
        raise BuiltinAnalysisLibraryError(
            f"Built-in analysis content does not exist for {item_id}: {value}"
        )
    return candidate


def _validate_method_card(item_id: str, card: Any) -> dict[str, Any]:
    if not isinstance(card, dict):
        raise BuiltinAnalysisLibraryError(
            f"Built-in analysis item {item_id} has no methodCard object."
        )
    for field in _REQUIRED_METHOD_FIELDS:
        if not str(card.get(field) or "").strip():
            raise BuiltinAnalysisLibraryError(
                f"Built-in analysis item {item_id} is missing methodCard.{field}."
            )
    evidence_chain = card.get("evidenceChain")
    if not isinstance(evidence_chain, list) or len(evidence_chain) < 3:
        raise BuiltinAnalysisLibraryError(
            f"Built-in analysis item {item_id} needs at least three evidenceChain steps."
        )
    if any(not str(step or "").strip() for step in evidence_chain):
        raise BuiltinAnalysisLibraryError(
            f"Built-in analysis item {item_id} has an empty evidenceChain step."
        )
    return card


def _validate_stage_roles(item_id: str, stage_roles: Any) -> dict[str, str]:
    if stage_roles is None:
        return {}
    if not isinstance(stage_roles, dict):
        raise BuiltinAnalysisLibraryError(
            f"Built-in analysis item {item_id} has invalid stageRoles."
        )
    normalized: dict[str, str] = {}
    for raw_stage, raw_role in stage_roles.items():
        stage = str(raw_stage or "").strip().lower()
        role = str(raw_role or "").strip()
        if stage not in _ALLOWED_PROMPT_STAGES or role not in _ALLOWED_STAGE_ROLES:
            raise BuiltinAnalysisLibraryError(
                f"Built-in analysis item {item_id} has unsupported stage role: "
                f"{stage or '<empty>'}={role or '<empty>'}."
            )
        normalized[stage] = role
    return normalized


def _item_stage_role(item: dict[str, Any], stage: str) -> str:
    stage_roles = item.get("stageRoles")
    if not isinstance(stage_roles, dict):
        return ""
    return str(stage_roles.get(stage) or "").strip()


def load_builtin_analysis_library(
    index_path: Path | str | None = None,
    *,
    include_text: bool = False,
) -> dict[str, Any]:
    """Load the optional local analysis library. A fresh checkout has no personal texts.

    Corrupt or changed resources raise an explicit error.  The loader
    does not retry, regenerate, substitute defaults or write into the user's
    learning library.
    """

    resolved_resource = (
        Path(index_path).expanduser().resolve()
        if index_path is not None
        else builtin_analysis_resource_path()
    )
    # 开源版本不带个人参考稿。仅允许缺省资源为空，显式配置的其他路径仍严格校验。
    if not resolved_resource.exists() and resolved_resource == builtin_analysis_index_path():
        return {"schemaVersion": BUILTIN_ANALYSIS_SCHEMA_VERSION,
                "libraryId": BUILTIN_ANALYSIS_LIBRARY_ID, "libraryVersion": "community",
                "readonly": True, "analysisOnly": True, "items": [],
                "protected": False, "indexPath": "", "resourcePath": ""}
    protected_contents: dict[str, str] | None = None
    if resolved_resource.suffix.lower() == ".bin":
        raw, protected_contents = _read_protected_bundle(resolved_resource)
        resource_root: Path | None = None
    else:
        raw = _read_index(resolved_resource)
        resource_root = resolved_resource.parent.resolve()
    if raw.get("schemaVersion") != BUILTIN_ANALYSIS_SCHEMA_VERSION:
        raise BuiltinAnalysisLibraryError("Unsupported built-in analysis schemaVersion.")
    if str(raw.get("libraryId") or "") != BUILTIN_ANALYSIS_LIBRARY_ID:
        raise BuiltinAnalysisLibraryError("Unexpected built-in analysis libraryId.")
    if not str(raw.get("libraryVersion") or "").strip():
        raise BuiltinAnalysisLibraryError("Built-in analysis libraryVersion is required.")
    if raw.get("readonly") is not True or raw.get("analysisOnly") is not True:
        raise BuiltinAnalysisLibraryError(
            "Built-in analysis library must be readonly and analysisOnly."
        )

    prompt_policy = raw.get("promptPolicy")
    required_policy = {
        "methodCardOnly": True,
        "allowRawTextInjection": False,
        "forbidFactTransfer": True,
        "forbidPhraseCopy": True,
        "automaticFallback": False,
        "automaticRetry": False,
    }
    if not isinstance(prompt_policy, dict) or any(
        prompt_policy.get(key) is not expected
        for key, expected in required_policy.items()
    ):
        raise BuiltinAnalysisLibraryError("Built-in analysis promptPolicy is invalid.")

    items = raw.get("items")
    if not isinstance(items, list) or len(items) != BUILTIN_ANALYSIS_ITEM_COUNT:
        raise BuiltinAnalysisLibraryError(
            f"Built-in analysis library must contain exactly {BUILTIN_ANALYSIS_ITEM_COUNT} items."
        )

    seen_ids: set[str] = set()
    seen_content_keys: set[str] = set()
    source_counts: Counter[str] = Counter()
    validated_items: list[dict[str, Any]] = []
    for raw_item in items:
        if not isinstance(raw_item, dict):
            raise BuiltinAnalysisLibraryError("Built-in analysis item must be an object.")
        item = dict(raw_item)
        item_id = str(item.get("id") or "").strip()
        if not item_id or item_id in seen_ids:
            raise BuiltinAnalysisLibraryError(
                f"Built-in analysis item has a missing or duplicate id: {item_id!r}"
            )
        seen_ids.add(item_id)
        if item.get("readonly") is not True or item.get("analysisOnly") is not True:
            raise BuiltinAnalysisLibraryError(
                f"Built-in analysis item {item_id} must be readonly and analysisOnly."
            )
        if not isinstance(item.get("version"), int) or int(item["version"]) < 1:
            raise BuiltinAnalysisLibraryError(
                f"Built-in analysis item {item_id} has an invalid version."
            )
        source_kind = str(item.get("sourceKind") or "").strip()
        if source_kind not in _ALLOWED_SOURCE_COUNTS:
            raise BuiltinAnalysisLibraryError(
                f"Built-in analysis item {item_id} has an unsupported sourceKind."
            )
        source_counts[source_kind] += 1
        _validate_method_card(item_id, item.get("methodCard"))
        item["stageRoles"] = _validate_stage_roles(item_id, item.get("stageRoles"))

        content_key = _normalize_content_key(item.get("contentFile"), item_id)
        if content_key in seen_content_keys:
            raise BuiltinAnalysisLibraryError(
                f"Built-in analysis item {item_id} has a duplicate contentFile."
            )
        seen_content_keys.add(content_key)
        content_path: Path | None = None
        if protected_contents is not None:
            if content_key not in protected_contents:
                raise BuiltinAnalysisLibraryError(
                    f"Built-in analysis protected content does not exist for {item_id}: "
                    f"{content_key}"
                )
            content_text = protected_contents[content_key]
            try:
                content_bytes = content_text.encode("utf-8")
            except UnicodeError as error:
                raise BuiltinAnalysisLibraryError(
                    f"Built-in analysis protected content is unreadable for {item_id}: {error}"
                ) from error
        else:
            if resource_root is None:  # pragma: no cover - defensive invariant
                raise BuiltinAnalysisLibraryError(
                    "Built-in analysis plaintext resource root is unavailable."
                )
            content_path = _resolve_content_path(resource_root, content_key, item_id)
            try:
                content_bytes = content_path.read_bytes()
                content_text = content_bytes.decode("utf-8")
            except (OSError, UnicodeError) as error:
                raise BuiltinAnalysisLibraryError(
                    f"Built-in analysis content is unreadable for {item_id}: {error}"
                ) from error
        expected_size = item.get("contentBytes")
        if not isinstance(expected_size, int) or expected_size != len(content_bytes):
            raise BuiltinAnalysisLibraryError(
                f"Built-in analysis content size mismatch for {item_id}."
            )
        expected_digest = str(item.get("contentSha256") or "").strip().lower()
        actual_digest = hashlib.sha256(content_bytes).hexdigest()
        if expected_digest != actual_digest:
            raise BuiltinAnalysisLibraryError(
                f"Built-in analysis content digest mismatch for {item_id}."
            )
        if not content_text.strip():
            raise BuiltinAnalysisLibraryError(
                f"Built-in analysis content is empty for {item_id}."
            )
        item["contentPath"] = str(content_path) if content_path is not None else ""
        item["contentResource"] = content_key
        item["protectedContent"] = protected_contents is not None
        if include_text:
            item["content"] = content_text
        validated_items.append(item)

    if dict(source_counts) != _ALLOWED_SOURCE_COUNTS:
        raise BuiltinAnalysisLibraryError(
            "Built-in analysis source composition must be 7 verified references, "
            "1 software-generated analysis reference and 1 user requirement card."
        )
    if protected_contents is not None and set(protected_contents) != seen_content_keys:
        raise BuiltinAnalysisLibraryError(
            "Built-in analysis protected bundle must contain exactly the nine indexed texts."
        )

    result = dict(raw)
    result["indexPath"] = str(resolved_resource)
    result["resourcePath"] = str(resolved_resource)
    result["protected"] = protected_contents is not None
    result["items"] = validated_items
    return result


def _normalize_prompt_stages(stages: Iterable[str] | str) -> tuple[str, ...]:
    requested = (stages,) if isinstance(stages, str) else tuple(stages)
    normalized: list[str] = []
    for value in requested:
        stage = str(value or "").strip().lower()
        if stage not in _ALLOWED_PROMPT_STAGES:
            raise BuiltinAnalysisLibraryError(
                f"Unsupported built-in analysis prompt stage: {stage or '<empty>'}"
            )
        if stage not in normalized:
            normalized.append(stage)
    if not normalized:
        raise BuiltinAnalysisLibraryError("At least one prompt stage is required.")
    return tuple(normalized)


def build_builtin_analysis_method_instruction(
    stages: Iterable[str] | str = ("opening", "ending"),
    *,
    index_path: Path | str | None = None,
    limit_chars: int = 16_000,
) -> str:
    """Build prompt context from anonymous method cards, never source prose."""

    normalized_stages = _normalize_prompt_stages(stages)
    library = load_builtin_analysis_library(index_path=index_path, include_text=False)
    include_depth = "depth" in normalized_stages or bool(
        {"opening", "ending"}.intersection(normalized_stages)
    )
    opening_only = set(normalized_stages) == {"opening"}
    ref08_stage_rule = (
        "方法卡08只在开头阶段提供用户确认的匿名观点设问方法，其正文与结尾仍作为软件生成稿诊断；"
        "旧版‘只识别失败写法，不向新开头提供命题、证据链、结构或语气’的限制不再适用于本卡的开头阶段。"
        if opening_only
        else "方法卡08是软件生成反例诊断；在正文或结尾参与同一次审查时，只使用诊断方法，不把软件稿外形作为正向开头方式。"
    )
    lines = [
        BUILTIN_ANALYSIS_METHOD_MARKER,
        "九份分析资料只提供匿名写作方法，不提供可复用原句。",
        "严禁迁移样本中的片名、角色、台词、数字、剧情事实和固定句式。",
        "深度必须形成：具体细节→个人解释→多处证据验证→人物选择及代价→现实或主题增量→首尾回收。",
        "开头阶段先逐一比对方法卡01-07的七篇真人入口：反常愿望与缺失、推责表达与责任倒置、异常待遇与边界成本、微小信号与关系重估、克制动作与尊严保护、两种回应与价值站位、高压事件与连锁后果。方法卡08另提供用户确认的观点设问型入口。根据当前正文与用户选择决定主线，不按编号轮换，也不把多条方法拼成清单。",
        "除用户手动选择电影悬念式时已经明确要求问题结构外，开头没有统一的疑问句门禁；疑问、陈述、动作、反差、对白造成的后果或由全篇事实支撑的价值追问都可以作为其他入口。真实角色对白本身只在用户手动选择“对白开头”时允许使用；自动选择和其他风格不得输出对白行。观点设问可以先于具体动作出现，但整组问题必须由当前作品的一项人物困境、关系、规则或核心矛盾承重，只提出未知，不复述剧情链、不提前给答案，也不能用问号包装已经说出的答案。",
        "个人见解是作者为当前作品选择的观看角度，可以是判断、追问、假设、态度或情绪命题；不要求紧跟某个动作，也不要求在开头回答。不能跳出故事替观众宣布与当前作品无关的万能主题；其核心概念必须能由当前正文整体支撑，不能编造人物、身份、数字、对白、反转或结局。",
        f"{ref08_stage_rule}方法卡09只记录电影结尾要求，不参与开头选型。",
        "结尾不能靠空泛金句、祝福或互动代替个人见解；作者判断必须由本片已经讲过的事实支撑。",
    ]
    for position, item in enumerate(library["items"], start=1):
        card = item["methodCard"]
        source_kind = str(item.get("sourceKind") or "").strip()
        opening_stage_role = _item_stage_role(item, "opening")
        approved_opening_reference = (
            source_kind == "verified_user_reference"
            or (
                opening_only
                and opening_stage_role == "approved_user_style_reference"
            )
        )
        lines.append(f"方法卡{position:02d} [{item['id']}]")
        if "opening" in normalized_stages:
            if source_kind == "verified_user_reference":
                opening_label = "真人开头方法（正向参考）"
            elif opening_only and opening_stage_role == "approved_user_style_reference":
                opening_label = "用户确认的观点设问型开头方法（正向参考）"
            elif source_kind == "software_generated_reference":
                opening_label = "软件稿开头反例诊断（不得模仿句壳）"
            else:
                opening_label = "结尾需求对开头的边界（不提供开头方式）"
            opening_method = (
                str(card.get("openingDiagnosticMethod") or card["openingMethod"]).strip()
                if source_kind == "software_generated_reference" and not opening_only
                else str(card["openingMethod"]).strip()
            )
            lines.append(f"{opening_label}：{opening_method}")
            if source_kind == "verified_user_reference":
                lines.append(f"通用开头模板：{str(card['openingTemplate']).strip()}")
            elif approved_opening_reference:
                lines.append(f"匿名开头方法结构：{str(card['openingTemplate']).strip()}")
        if "ending" in normalized_stages:
            lines.append(f"结尾方法：{str(card['endingMethod']).strip()}")
        if opening_only and source_kind == "verified_user_reference":
            lines.append(f"深度方法：{str(card['depthMethod']).strip()}")
        elif include_depth and not opening_only:
            lines.append(f"深度方法：{str(card['depthMethod']).strip()}")
            chain = "→".join(str(step).strip() for step in card["evidenceChain"])
            lines.append(f"证据链：{chain}")
            lines.append(f"验收：{str(card['qualityGate']).strip()}")
        elif opening_only and opening_stage_role == "approved_user_style_reference":
            lines.append(
                "用途边界：只使用上述匿名功能顺序；不得读取或迁移样本原文、片名、人物、"
                "数字、账号名、事实和固定句式。"
            )
        elif opening_only and source_kind == "software_generated_reference":
            lines.append("用途边界：只识别失败写法，不向新开头提供命题、证据链、结构或语气。")
        elif opening_only and source_kind == "user_requirement_method_card":
            lines.append("用途边界：只确认电影结尾合同与开头无关，不参与本次开头的选点、深度或表达。")

    instruction = "\n".join(lines).strip()
    try:
        max_chars = int(limit_chars)
    except (TypeError, ValueError) as error:
        raise BuiltinAnalysisLibraryError("limit_chars must be an integer.") from error
    if max_chars < 1 or len(instruction) > max_chars:
        raise BuiltinAnalysisLibraryError(
            f"Built-in analysis method instruction needs {len(instruction)} chars, "
            f"but limit_chars is {max_chars}; truncation is forbidden."
        )
    return instruction


__all__ = [
    "BUILTIN_ANALYSIS_ITEM_COUNT",
    "BUILTIN_ANALYSIS_LIBRARY_ID",
    "BUILTIN_ANALYSIS_METHOD_MARKER",
    "BUILTIN_ANALYSIS_SCHEMA_VERSION",
    "PROTECTED_BUILTIN_ANALYSIS_BUNDLE_TYPE",
    "PROTECTED_BUILTIN_ANALYSIS_BUNDLE_VERSION",
    "PROTECTED_BUILTIN_ANALYSIS_FILENAME",
    "BuiltinAnalysisLibraryError",
    "build_builtin_analysis_method_instruction",
    "builtin_analysis_bundle_path",
    "builtin_analysis_index_path",
    "builtin_analysis_resource_path",
    "load_builtin_analysis_library",
]
