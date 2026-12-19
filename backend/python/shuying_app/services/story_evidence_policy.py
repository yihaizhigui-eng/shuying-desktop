# -*- coding: utf-8 -*-
"""Verified story-research contracts shared by copywriting workflows."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from shuying_app.features.selected.quality_contract import (
    SELECTED_EVIDENCE_MODE_RECOVERY,
    SELECTED_EVIDENCE_MODE_SOURCE_LOCKED,
    SELECTED_EVIDENCE_MODE_VERIFIED_EXTERNAL,
    audit_selected_source_locked_facts,
    build_selected_source_locked_evidence,
    selected_source_boundary_sufficient,
)
from shuying_app.services.ai_errors import redact_ai_secret


EVIDENCE_MODE_VERIFIED_EXTERNAL = SELECTED_EVIDENCE_MODE_VERIFIED_EXTERNAL
EVIDENCE_MODE_SOURCE_LOCKED = SELECTED_EVIDENCE_MODE_SOURCE_LOCKED
EVIDENCE_MODE_RECOVERY = SELECTED_EVIDENCE_MODE_RECOVERY

STORY_ENRICHMENT_STATUS_VERIFIED_EXTERNAL = "verified_external"
STORY_ENRICHMENT_STATUS_VIDEO_EVIDENCE_ONLY = "video_evidence_only"
STORY_ENRICHMENT_STATUS_FAILED = "failed"
STORY_ENRICHMENT_STATUS_NOT_APPLICABLE = "not_applicable"

_PROTECTED_DIALOGUE_RE = re.compile(r"^\s*\[[^\]\r\n]{1,32}\]\s*\S")
_EPISODE_LOOKUP_HINT_RE = re.compile(
    r"(?i)(?:s\d{1,2}e\d{1,3}|ep?\s*\d{1,3}|(?<!\d)\d{1,3}\s*(?:-|_|~|\u5230|\u81f3)\s*\d{1,3}(?!\d)|"
    r"\u7b2c\s*[\u96f6\u3007\u4e00\u4e8c\u4e24\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\u767e\u5343\d]{1,8}\s*[\u96c6\u8bdd\u56de]|"
    r"(?<=[^\d])\d{1,3}\s*[\u96c6\u8bdd\u56de](?![\u9526\u5408\u77ed\u89e3\u7247]))"
)
def _story_research_title_looks_mojibake(value: Any) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    if "\ufffd" in text or "锟斤拷" in text:
        return True
    suspicious = sum(1 for char in text if char in "�锟斤拷")
    return suspicious >= max(2, len(text) // 4)


def _story_research_lookup_movie_name(
    *,
    title: str,
    movie_name: str,
    raw_movie_name: str = "",
    raw_video_path: str = "",
) -> str:
    """Keep upload-level episode hints available to story research."""

    raw_candidates = []
    for value in (raw_movie_name, raw_video_path):
        text = str(value or "").strip()
        if not text:
            continue
        try:
            name = Path(text).name
        except Exception:
            name = text
        for candidate in (name, text):
            candidate = str(candidate or "").strip()
            if candidate and candidate not in raw_candidates:
                raw_candidates.append(candidate)
    for candidate in raw_candidates:
        if _EPISODE_LOOKUP_HINT_RE.search(candidate):
            return candidate
    return str(movie_name or title or "").strip()


def _story_research_title_from_lookup_name(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        text = Path(text).stem
    except Exception:
        pass
    text = re.sub(r"\.(?:mp4|mkv|mov|avi|wmv|flv|webm)$", "", text, flags=re.I).strip()
    text = re.sub(
        r"[\s_（(]*(?:第)?\d{1,3}\s*[-_—~～至到]\s*(?:第)?\d{1,3}\s*(?:集|话|回|episode|ep)?[\s_）)]*$",
        "",
        text,
        flags=re.I,
    ).strip()
    text = re.sub(
        r"[\s_（(]*(?:第\s*)?\d{1,3}\s*(?:集|话|回|episode|ep)?[\s_）)]*$",
        "",
        text,
        flags=re.I,
    ).strip()
    return text.strip("《》-_—~～ 　")[:80]


def source_boundary_sufficient(source_text: str) -> bool:
    """Apply one conservative local-evidence threshold across workflows."""

    return selected_source_boundary_sufficient(source_text)


def resolve_story_evidence_mode(*, research_available: bool, source_text: str) -> str:
    if research_available:
        return EVIDENCE_MODE_VERIFIED_EXTERNAL
    if source_boundary_sufficient(source_text):
        return EVIDENCE_MODE_SOURCE_LOCKED
    return EVIDENCE_MODE_RECOVERY


def apply_story_evidence_policy(
    research_pack: dict[str, Any] | None,
    source_text: str,
    *,
    source_label: str = "用户原稿",
) -> dict[str, Any]:
    """Attach the mandatory three-state delivery decision to research output.

    Feature code should consume ``evidence_mode`` and
    ``generation_evidence_text`` instead of branching directly on
    ``research_pack['available']``.
    """

    result = dict(research_pack or {})
    mode = resolve_story_evidence_mode(
        research_available=bool(result.get("available")),
        source_text=source_text,
    )
    external_text = str(result.get("evidence_text") or "").strip()
    source_lock_text = (
        build_source_locked_evidence(source_text, source_label=source_label)
        if mode == EVIDENCE_MODE_SOURCE_LOCKED
        else ""
    )
    generation_evidence_text = external_text if mode == EVIDENCE_MODE_VERIFIED_EXTERNAL else source_lock_text
    forbidden_future_beats = [
        str(item or "").strip()
        for item in result.get("forbidden_future_beats") or []
        if str(item or "").strip()
    ]
    if mode == EVIDENCE_MODE_VERIFIED_EXTERNAL and forbidden_future_beats:
        generation_evidence_text = "\n\n".join(
            (
                generation_evidence_text,
                "【主体终点之后的禁写剧情】\n"
                "以下事件只用于拦截越界续写，不得写入本次正文：\n"
                + "\n".join(f"- {item}" for item in forbidden_future_beats),
            )
        ).strip()
    result.update(
        {
            "evidence_mode": mode,
            "evidenceMode": mode,
            "generation_allowed": mode != EVIDENCE_MODE_RECOVERY,
            "generationAllowed": mode != EVIDENCE_MODE_RECOVERY,
            "generation_evidence_text": generation_evidence_text,
            "generationEvidenceText": generation_evidence_text,
            "attempt_charged": mode != EVIDENCE_MODE_RECOVERY,
            "attemptCharged": mode != EVIDENCE_MODE_RECOVERY,
            "evidence_policy_version": 1,
            "evidencePolicyVersion": 1,
        }
    )
    return result


def collect_story_research_with_policy(
    host: Any,
    movie_name: str,
    *,
    source_text: str,
    scope: str,
    segment_mode: bool = False,
    source_identity: dict[str, Any] | None = None,
    require_structured_synopsis: bool = True,
    policy_source_text: str | None = None,
    source_label: str = "用户原稿",
) -> dict[str, Any]:
    """The only production entrypoint for story research consumers.

    Lookup/provider failures are normalized into an unavailable research pack
    before applying the local-source policy.  A transient network exception
    must never bypass the same source-locked fallback used for an ordinary
    no-result response.
    """

    from shuying_app.services import story_research

    try:
        research_pack = story_research.collect_story_research(
            host,
            movie_name,
            source_text=source_text,
            scope=scope,
            segment_mode=segment_mode,
            source_identity=source_identity,
            require_structured_synopsis=require_structured_synopsis,
        )
    except Exception as error:
        safe_error = redact_ai_secret(str(error))[:500]
        research_pack = {
            "available": False,
            "title": str(movie_name or "").strip(),
            "provider": "story_research_unavailable",
            "scope": scope,
            "segment_mode": bool(segment_mode),
            "cache_hit": False,
            "reason": f"外部剧情资料检索异常：{safe_error[:180]}",
            "research_error": safe_error,
        }
    return apply_story_evidence_policy(
        research_pack,
        policy_source_text if policy_source_text is not None else source_text,
        source_label=source_label,
    )


def apply_story_research_enrichment(
    research_pack: dict[str, Any] | None,
    *,
    fallback_title: str = "",
    unavailable_reason: str = "",
) -> dict[str, Any]:
    """Normalize research without turning a failed lookup into a writing route."""

    raw = dict(research_pack or {})
    evidence_text = str(raw.get("evidence_text") or raw.get("research_text") or "").strip()
    sources = []
    seen_source_urls = set()
    for item in raw.get("sources") or []:
        if not isinstance(item, dict):
            continue
        source_url = str(item.get("url") or item.get("link") or "").strip()
        if not re.match(r"^https?://[^\s/]+", source_url, flags=re.I):
            continue
        normalized_url = source_url.rstrip("/")
        if normalized_url in seen_source_urls:
            continue
        seen_source_urls.add(normalized_url)
        sources.append(dict(item))
    available = bool(raw.get("available") and evidence_text and sources)
    not_applicable = bool(
        raw.get("not_applicable")
        or raw.get("notApplicable")
        or str(raw.get("error_code") or raw.get("errorCode") or "").strip()
        == "story_research_not_applicable"
    )
    raw_status = str(raw.get("enrichment_status") or raw.get("enrichmentStatus") or "").strip()
    video_evidence_only = (
        raw_status == STORY_ENRICHMENT_STATUS_VIDEO_EVIDENCE_ONLY
        and bool(raw.get("generation_allowed") or raw.get("generationAllowed"))
    )
    status = (
        STORY_ENRICHMENT_STATUS_VERIFIED_EXTERNAL
        if available
        else (
            STORY_ENRICHMENT_STATUS_VIDEO_EVIDENCE_ONLY
            if video_evidence_only
            else
            STORY_ENRICHMENT_STATUS_NOT_APPLICABLE
            if not_applicable
            else STORY_ENRICHMENT_STATUS_FAILED
        )
    )
    reason_candidates = (
        raw.get("reason"),
        raw.get("official_web_search_error"),
        raw.get("public_episode_search_error"),
        raw.get("public_movie_search_error"),
        unavailable_reason,
    )
    reason = next(
        (str(value).strip() for value in reason_candidates if str(value or "").strip()),
        "" if available else "剧情资料接口未返回同时包含正文与可核验来源的资料。",
    )
    error_code = str(
        raw.get("error_code")
        or raw.get("errorCode")
        or ("" if available else "story_research_unavailable")
    ).strip()
    title = str(raw.get("title") or fallback_title or "").strip()
    result = {
        **raw,
        "available": available,
        "external_available": available,
        "enrichment_available": available,
        "enrichmentAvailable": available,
        "enrichment_status": status,
        "enrichmentStatus": status,
        "not_applicable": not_applicable,
        "notApplicable": not_applicable,
        "verified": available,
        "research_status": "verified" if available else ("not_applicable" if not_applicable else "failed"),
        "researchStatus": "verified" if available else ("not_applicable" if not_applicable else "failed"),
        "error_code": error_code,
        "errorCode": error_code,
        "generation_allowed": available or not_applicable or video_evidence_only,
        "generationAllowed": available or not_applicable or video_evidence_only,
        "attempt_charged": available or not_applicable or video_evidence_only,
        "attemptCharged": available or not_applicable or video_evidence_only,
        "title": title,
        "evidence_text": evidence_text if available else "",
        "research_text": evidence_text if available else "",
        "sources": sources if available else [],
        "source_count": len(sources) if available else 0,
        "reason": reason,
        "enrichment_policy_version": 2,
        "enrichmentPolicyVersion": 2,
    }
    return result


def collect_story_research_enrichment(
    host: Any,
    movie_name: str,
    *,
    source_text: str,
    scope: str = "recognition_chat",
    source_identity: dict[str, Any] | None = None,
    require_structured_synopsis: bool = True,
    raw_movie_name: str = "",
    raw_video_path: str = "",
) -> dict[str, Any]:
    """Collect one verified enrichment pack or return an explicit failure."""

    identity = dict(source_identity or {})
    title = str(identity.get("title") or identity.get("confirmed_title") or movie_name or "").strip()
    media_type = str(identity.get("media_type") or "unknown").strip().lower()
    identity_rejected = bool(identity.get("model_checked") and not identity.get("identity_confirmed"))
    if not title or identity_rejected or media_type == "non_media":
        reason = (
            "片源身份未准确确认，无法请求可核验的剧情补充资料。"
            if not title or identity_rejected
            else "当前素材已识别为非影视内容，不适用剧情资料补充接口。"
        )
        return apply_story_research_enrichment(
            {
                "available": False,
                "title": title,
                "media_type": media_type,
                "provider": "story_research_failed",
                "error_code": (
                    "story_research_not_applicable"
                    if media_type == "non_media"
                    else "story_research_identity_unconfirmed"
                ),
                "not_applicable": media_type == "non_media",
                "scope": scope,
                "cache_hit": False,
            },
            fallback_title=title,
            unavailable_reason=reason,
        )

    try:
        from shuying_app.services import story_research

        lookup_movie_name = _story_research_lookup_movie_name(
            title=title,
            movie_name=movie_name,
            raw_movie_name=raw_movie_name,
            raw_video_path=raw_video_path,
        )
        clean_lookup_title = _story_research_title_from_lookup_name(lookup_movie_name)
        if (
            clean_lookup_title
            and _EPISODE_LOOKUP_HINT_RE.search(str(lookup_movie_name or ""))
            and (not title or _story_research_title_looks_mojibake(title))
        ):
            title = clean_lookup_title
            identity["title"] = clean_lookup_title
            if media_type in {"", "unknown", "unknown_media"}:
                identity["media_type"] = "tv_series"
        research_pack = story_research.collect_story_research(
            host,
            lookup_movie_name,
            source_text=source_text,
            scope=scope,
            segment_mode=True,
            source_identity=identity,
            require_structured_synopsis=require_structured_synopsis,
        )
    except Exception as error:
        research_pack = {
            "available": False,
            "title": title,
            "media_type": media_type,
            "provider": "story_research_failed",
            "error_code": "story_research_exception",
            "scope": scope,
            "cache_hit": False,
            "reason": f"外部剧情资料检索异常：{redact_ai_secret(str(error))[:180]}",
        }
    return apply_story_research_enrichment(
        research_pack,
        fallback_title=title,
    )


def format_story_research_enrichment_prompt_block(
    enrichment: dict[str, Any] | None,
) -> str:
    """Format verified research as facts and citations, without writing rules."""

    pack = enrichment if isinstance(enrichment, dict) else {}
    available = bool(pack.get("enrichment_available") or pack.get("enrichmentAvailable"))
    if pack.get("not_applicable") or pack.get("notApplicable"):
        return ""
    if (
        not available
        and str(pack.get("enrichment_status") or pack.get("enrichmentStatus") or "").strip()
        == STORY_ENRICHMENT_STATUS_VIDEO_EVIDENCE_ONLY
        and bool(pack.get("generation_allowed") or pack.get("generationAllowed"))
    ):
        return ""
    if not available:
        reason = redact_ai_secret(
            str(pack.get("reason") or pack.get("error") or "剧情资料接口未返回可核验资料")
        )[:240]
        code = str(pack.get("error_code") or pack.get("errorCode") or "story_research_unavailable")
        raise RuntimeError(f"剧情资料补充失败（{code}）：{reason}")

    title = str(pack.get("title") or "").strip()
    media_type = str(pack.get("media_type") or "").strip()
    episode_label = str(pack.get("episode_label") or "").strip()
    movie_version = str(pack.get("movie_version") or "").strip()
    lines = ["【已核验剧情补充资料】"]
    lines.append(f"- 作品：{title or '未标明'}")
    if media_type:
        lines.append(f"- 作品类型：{media_type}")
    if movie_version:
        lines.append(f"- 版本：{movie_version}")
    if episode_label:
        lines.append(f"- 集数范围：{episode_label}")
    lines.extend(
        [
            "- 使用边界：外部剧情资料与当前视频冲突时，以完整视频证据为准；外部资料不授权写入当前视频范围之外的剧情。",
            "- 剧情资料：",
            str(pack.get("evidence_text") or pack.get("research_text") or "").strip()[:12000],
        ]
    )
    source_lines: list[str] = []
    for item in pack.get("sources") or []:
        if not isinstance(item, dict):
            continue
        source_title = str(item.get("title") or item.get("name") or "来源").strip()
        source_url = str(item.get("url") or item.get("link") or "").strip()
        label = f"{source_title}：{source_url}" if source_url else source_title
        if label and label not in source_lines:
            source_lines.append(label[:600])
        if len(source_lines) >= 8:
            break
    if source_lines:
        lines.append("- 可核验来源：")
        lines.extend(f"  - {item}" for item in source_lines)
    return "\n".join(line for line in lines if str(line or "").strip())


def build_source_locked_evidence(source_text: str, *, source_label: str = "用户原稿") -> str:
    """Build the same closed-world evidence card with a workflow-specific label."""

    card = build_selected_source_locked_evidence(source_text)
    label = str(source_label or "用户原稿").strip()
    return card.replace("用户原稿", label).replace("下方原稿", f"下方{label}")


def build_merge_source_reference(
    main_text: str,
    secondary_text: str = "",
    timeline_text: str = "",
    *,
    secondary_policy: str = "",
) -> str:
    """Return only the material that the merge prompt may use as story facts.

    Main-draft protected dialogue remains authoritative.  Bracketed dialogue
    from auxiliary/timeline material is removed because it is corroborating
    evidence, not permission to introduce or rewrite character dialogue.
    """

    blocks = [str(main_text or "").strip()]
    policy = str(secondary_policy or "").strip().lower()

    def without_protected_dialogue(value: str) -> str:
        return "\n".join(
            line
            for line in str(value or "").splitlines()
            if line.strip() and not _PROTECTED_DIALOGUE_RE.match(line)
        ).strip()

    if policy not in {"ignore", "fact_check_only"}:
        blocks.append(without_protected_dialogue(secondary_text))
    blocks.append(without_protected_dialogue(timeline_text))
    return "\n".join(block for block in blocks if block).strip()


def audit_source_locked_facts(
    source_text: str,
    result_text: str,
    *,
    allowed_work_titles: Any = None,
    allowed_presenter_names: Any = None,
    allowed_additional_dialogue_text: str = "",
) -> dict[str, Any]:
    return audit_selected_source_locked_facts(
        source_text,
        result_text,
        allowed_work_titles=allowed_work_titles,
        allowed_presenter_names=allowed_presenter_names,
        allowed_additional_dialogue_text=allowed_additional_dialogue_text,
    )
