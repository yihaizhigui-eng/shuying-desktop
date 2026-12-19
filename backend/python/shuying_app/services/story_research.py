# -*- coding: utf-8 -*-
"""Stateless, source-backed story research for copywriting workflows."""

from __future__ import annotations

import html
import hashlib
import difflib
import json
import math
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from shuying_app.features.video_copywriting.source_identity import (
    build_video_copywriting_source_identity,
    is_video_copywriting_placeholder_title,
)
from shuying_app.services.ai_errors import redact_ai_secret
from shuying_app.services.output_length_control import (
    build_output_length_contract,
    estimate_visible_text_output_token_budget,
)
from shuying_app.services.ai_gateway_task_profiles import get_ai_task_request_timeout


OFFICIAL_SEARCH_PROVIDER_KEY = "shuying_official"
_CACHE_TTL_SECONDS = 6 * 60 * 60
_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_LOCK = threading.RLock()
_OFFICIAL_SEARCH_TOTAL_BUDGET_SECONDS = 100.0
_OFFICIAL_SEARCH_MAX_MODELS = 1
# Compatibility/readout baseline only.  The request path now derives its
# timeout from the live prompt and output budget instead of using this value.
_OFFICIAL_SEARCH_REQUEST_TIMEOUT_SECONDS = 90
_OFFICIAL_SEARCH_ATTEMPTS = 1
_OFFICIAL_SEARCH_RETRY_DELAY_SECONDS = 0.25
_STORY_RESEARCH_CACHE_SCHEMA_VERSION = 3
_MIN_STORY_EVIDENCE_RELEVANCE = 0.14
_PUBLIC_STORY_SEARCH_TIMEOUT_SECONDS = 7.0
_PUBLIC_STORY_PAGE_TIMEOUT_SECONDS = 5.0
_PUBLIC_STORY_GET_ATTEMPTS = 2
_PUBLIC_STORY_GET_RETRY_DELAY_SECONDS = 0.15
_PUBLIC_STORY_MAX_SEARCH_RESULTS = 18
_PUBLIC_STORY_MAX_FETCHED_PAGES = 4
_PUBLIC_STORY_ALLOWED_HOST_SUFFIXES = (
    "bilibili.com",
    "cctv.com",
    "cntv.cn",
    "douban.com",
    "dzwww.com",
    "iqiyi.com",
    "mgtv.com",
    "mtime.com",
    "netflix.com",
    "netflixlife.com",
    "readysteadycut.com",
    "whattowatch.com",
    "decider.com",
    "collider.com",
    "screenrant.com",
    "thecinemaholic.com",
    "qq.com",
    "sina.com.cn",
    "sohu.com",
    "thepaper.cn",
    "tvmao.com",
    "tvmaze.com",
    "tvsou.com",
    "youku.com",
    "wikidata.org",
    "163.com",
)

STORY_RESEARCH_STATUS_VERIFIED = "verified"
STORY_RESEARCH_STATUS_FAILED = "failed"


class StoryResearchConfigurationError(RuntimeError):
    """Raised when the saved ShuYing research provider cannot be loaded."""


def _story_research_path(value: Any) -> Path | None:
    if not value:
        return None
    try:
        return Path(value).expanduser()
    except (OSError, RuntimeError, TypeError, ValueError):
        return None


def _resolve_story_research_settings_path(host: Any) -> Path | None:
    api_candidates: list[Any] = []
    candidates: list[Any] = []
    if host is not None:
        ai_api = getattr(host, "ai_api", None)
        if ai_api is not None:
            api_candidates.append(getattr(ai_api, "settings_path", None))
            config = getattr(ai_api, "config", None)
            if config is not None:
                api_candidates.append(getattr(config, "settings_path", None))
        candidates.append(getattr(host, "ai_settings_file", None))
    candidates.append(os.environ.get("SHUYING_PC_AI_SETTINGS_PATH"))
    try:
        from shuying_app.app import app_config_paths

        candidates.append(getattr(app_config_paths, "AI_SETTINGS_PATH", None))
    except Exception:
        pass
    # An already-created API client owns its exact settings path, including in
    # tests and packaged runtimes where the file may be virtualized.  Legacy
    # host fields are different: a stale non-empty value must not shadow the
    # real runtime configuration discovered below it.
    for candidate in api_candidates:
        path = _story_research_path(candidate)
        if path is not None and str(path).strip():
            return path
    for candidate in candidates:
        path = _story_research_path(candidate)
        if path is not None and path.is_file():
            return path
    return None


def _story_research_has_ai_settings(host: Any) -> bool:
    api = getattr(host, "ai_api", None) if host is not None else None
    if api is not None and callable(getattr(api, "get_provider", None)):
        return True
    return _resolve_story_research_settings_path(host) is not None


def _story_research_api(host: Any, required_method: str) -> Any:
    api = getattr(host, "ai_api", None) if host is not None else None
    if (
        api is not None
        and callable(getattr(api, "get_provider", None))
        and callable(getattr(api, required_method, None))
    ):
        return api
    settings_path = _resolve_story_research_settings_path(host)
    if settings_path is None:
        raise StoryResearchConfigurationError(
            "自定义服务剧情资料 API 配置不可用：未找到可读取的 ai_api_settings.json"
        )
    try:
        from shuying_app.services.ai_runtime import AggregateAIAPI

        return AggregateAIAPI(Path(settings_path))
    except Exception as error:
        safe_error = redact_ai_secret(str(error))[:180]
        raise StoryResearchConfigurationError(
            f"自定义服务剧情资料 API 配置加载失败：{safe_error}"
        ) from error


def _story_research_failure(
    error_code: str,
    reason: Any,
    **fields: Any,
) -> dict[str, Any]:
    safe_reason = redact_ai_secret(str(reason or "剧情资料检索失败")).strip()[:500]
    return {
        **fields,
        "available": False,
        "external_available": False,
        "verified": False,
        "research_status": STORY_RESEARCH_STATUS_FAILED,
        "researchStatus": STORY_RESEARCH_STATUS_FAILED,
        "error_code": str(error_code or "story_research_failed"),
        "errorCode": str(error_code or "story_research_failed"),
        "error": safe_reason,
        "reason": safe_reason,
        "research_text": "",
        "evidence_text": "",
        "sources": [],
        "source_count": 0,
        "generation_allowed": False,
        "generationAllowed": False,
    }


def _verified_story_sources(values: Any) -> list[dict[str, Any]]:
    sources: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for item in values if isinstance(values, (list, tuple)) else []:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or item.get("link") or "").strip()
        try:
            parsed = urllib.parse.urlsplit(url)
        except ValueError:
            continue
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            continue
        normalized_url = url.rstrip("/")
        if normalized_url in seen_urls:
            continue
        seen_urls.add(normalized_url)
        sources.append(dict(item))
    return sources


def _verified_story_research_result(result: dict[str, Any]) -> dict[str, Any]:
    verified = dict(result or {})
    evidence_text = str(
        verified.get("evidence_text") or verified.get("research_text") or ""
    ).strip()
    sources = _verified_story_sources(verified.get("sources"))
    if not evidence_text or not sources:
        return _story_research_failure(
            "story_research_unverified_payload",
            "剧情资料返回缺少正文或可核验来源，未通过资料层核验。",
            title=verified.get("title") or "",
            media_type=verified.get("media_type") or "",
            provider=verified.get("provider") or "story_research_failed",
            scope=verified.get("scope") or "",
            cache_hit=bool(verified.get("cache_hit")),
        )
    verified.update(
        {
            "available": True,
            "external_available": True,
            "verified": True,
            "research_status": STORY_RESEARCH_STATUS_VERIFIED,
            "researchStatus": STORY_RESEARCH_STATUS_VERIFIED,
            "error_code": "",
            "errorCode": "",
            "error": "",
            "generation_allowed": True,
            "generationAllowed": True,
            "evidence_text": evidence_text,
            "research_text": evidence_text,
            "sources": sources,
            "source_count": len(sources),
        }
    )
    return verified


def _clean_text(value: Any, max_chars: int = 7000) -> str:
    text = re.sub(r"<script[^>]*>[\s\S]*?</script>", " ", str(value or ""), flags=re.I)
    text = re.sub(r"<style[^>]*>[\s\S]*?</style>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    return text[:max_chars].strip()


def _story_evidence_relevance_score(source_text: str, research_text: str) -> float:
    """Return lexical event overlap without treating a title-only hit as episode evidence."""

    def grams(value: str, width: int) -> set[str]:
        normalized = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", str(value or "")).lower()
        if len(normalized) < width:
            return {normalized} if normalized else set()
        return {normalized[index:index + width] for index in range(len(normalized) - width + 1)}

    source = str(source_text or "").strip()
    research = str(research_text or "").strip()
    if not source or not research:
        return 0.0
    scores: list[float] = []
    for width in (2, 3):
        source_grams = grams(source, width)
        research_grams = grams(research, width)
        if not source_grams or not research_grams:
            continue
        scores.append(len(source_grams & research_grams) / min(len(source_grams), len(research_grams)))
    return round(max(scores or [0.0]), 4)


def _credible_title(value: Any) -> str:
    title = str(value or "").strip().strip("《》")
    if not title or is_video_copywriting_placeholder_title(title):
        return ""
    title = re.sub(r"\.(?:mp4|mkv|mov|avi|wmv|flv|webm)$", "", title, flags=re.I).strip()
    title = re.sub(r"[\s_（(]*[sS]\d{1,2}[eE]\d{1,3}[\s_）)]*$", "", title).strip()
    title = re.sub(
        r"[\s_（(]*(?:第)?\d{1,3}\s*[-_—~～至到]\s*(?:第)?\d{1,3}\s*(?:集|话|回|episode|ep)?[\s_）)]*$",
        "",
        title,
        flags=re.I,
    ).strip()
    title = re.sub(
        r"[\s_（(]*(?:第\s*)?\d{1,3}\s*(?:集|话|回|episode|ep)[\s_）)]*$",
        "",
        title,
        flags=re.I,
    ).strip()
    title = title.strip("《》-_—~～ 　")
    if title in {"这部作品", "这部电影", "这部电视剧", "未确认", "未知作品"}:
        return ""
    return title[:80]


def _title_looks_mojibake(value: Any) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    if "\ufffd" in text or "锟斤拷" in text:
        return True
    suspicious = sum(1 for char in text if char in "�锟斤拷")
    return suspicious >= max(2, len(text) // 4)


def _title_episode_range_hint(value: Any) -> tuple[int | None, int | None, str]:
    text = str(value or "").strip()
    if not text:
        return None, None, ""
    patterns = (
        r"[sS]\d{1,2}[eE](\d{1,3})(?:\s*[-_—~～至到]\s*[sS]?\d{0,2}[eE]?(\d{1,3}))?",
        r"(?:第)?(\d{1,3})\s*[-_—~～至到]\s*(?:第)?(\d{1,3})\s*(?:集|话|回|episode|ep)?",
        r"(?:第\s*)?(\d{1,3})\s*(?:集|话|回|episode|ep)",
    )
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.I)
        if not match:
            continue
        try:
            start = int(match.group(1))
            second = match.group(2) if match.lastindex and match.lastindex >= 2 else None
            end = int(second or start)
        except (TypeError, ValueError):
            continue
        if 1 <= start <= 999 and 1 <= end <= 999:
            if end < start:
                start, end = end, start
            return start, end, f"第{start}集" if start == end else f"第{start}集至第{end}集"
    return None, None, ""


def detect_story_title(movie_name: str = "", source_text: str = "") -> tuple[str, dict[str, Any]]:
    """Resolve a title without adding a separate model call."""

    identity = build_video_copywriting_source_identity(
        chat_context={"movie_name": movie_name},
        evidence_text=source_text,
        movie_name=movie_name,
    )
    title = _credible_title(identity.get("title")) or _credible_title(movie_name)
    return title, identity


def _official_search_model_score(model: str) -> tuple[int, int, int, int, str] | None:
    """Rank future GPT releases by parsed version instead of pinning one model ID."""

    normalized = str(model or "").strip().lower()
    match = re.match(r"^gpt-(\d+(?:\.\d+){0,2})(?:-(.*))?$", normalized)
    if not match:
        return None
    suffix = str(match.group(2) or "")
    if any(marker in suffix for marker in ("audio", "image", "vision", "realtime", "tts", "transcribe", "embedding")):
        return None
    version = [int(part) for part in match.group(1).split(".")[:3]]
    version.extend([0] * (3 - len(version)))
    variant_score = 40
    if any(marker in suffix.split("-") for marker in ("max", "ultra", "pro", "sol")):
        variant_score = 60
    elif not suffix:
        variant_score = 50
    elif "terra" in suffix:
        variant_score = 35
    elif "luna" in suffix:
        variant_score = 30
    elif "mini" in suffix:
        variant_score = 10
    elif "nano" in suffix:
        variant_score = 0
    return version[0], version[1], version[2], variant_score, normalized


def _official_search_models(provider: dict[str, Any]) -> list[str]:
    configured = str(provider.get("model") or "").strip()
    available: list[str] = []
    for value in provider.get("available_model_options") or provider.get("model_options") or []:
        current = str(value or "").strip()
        if current and current not in available:
            available.append(current)
    if configured and configured not in available:
        available.append(configured)
    ranked = sorted(
        ((score, model) for model in available if (score := _official_search_model_score(model)) is not None),
        reverse=True,
    )
    if not ranked:
        return [configured] if configured else []

    # Try the strongest variant of each release first, then same-release fallbacks.
    leaders: list[str] = []
    fallbacks: list[str] = []
    seen_versions: set[tuple[int, int, int]] = set()
    for score, model in ranked:
        version = score[:3]
        if version in seen_versions:
            fallbacks.append(model)
        else:
            seen_versions.add(version)
            leaders.append(model)
    return leaders + fallbacks


def _official_search_model(provider: dict[str, Any]) -> str:
    models = _official_search_models(provider)
    return models[0] if models else ""


def _provider_with_live_models(api: Any, provider: dict[str, Any]) -> dict[str, Any]:
    """Merge the current official model catalog so future releases are discovered automatically."""

    models_method = getattr(api, "models", None)
    if not callable(models_method):
        return provider
    try:
        from shuying_app.services.ai_runtime import extract_model_ids_from_response

        live_models = extract_model_ids_from_response(models_method(provider_key=OFFICIAL_SEARCH_PROVIDER_KEY))
    except Exception:
        return provider
    if not live_models:
        return provider
    merged: list[str] = []
    for value in list(live_models) + list(
        provider.get("available_model_options") or provider.get("model_options") or []
    ):
        current = str(value or "").strip()
        if current and current not in merged:
            merged.append(current)
    refreshed = dict(provider)
    refreshed["available_model_options"] = merged
    return refreshed


def _official_response_sources(response: dict[str, Any], fallback_title: str) -> list[dict[str, str]]:
    sources: list[dict[str, str]] = []

    def add_source(url: Any, title: Any = "") -> None:
        clean_url = str(url or "").strip().rstrip(".,;)]}，。；）】")
        if not clean_url.startswith(("http://", "https://")):
            return
        source = {
            "type": "自定义服务联网检索",
            "title": str(title or fallback_title or "联网资料").strip()[:160],
            "url": clean_url[:1200],
        }
        if source not in sources:
            sources.append(source)

    output = response.get("output") if isinstance(response, dict) else []
    for item in output if isinstance(output, list) else []:
        if not isinstance(item, dict):
            continue
        if str(item.get("type") or "").lower() == "web_search_call":
            action = item.get("action")
            if isinstance(action, dict):
                action_sources = action.get("sources")
                for source in action_sources if isinstance(action_sources, list) else []:
                    if isinstance(source, dict):
                        add_source(source.get("url"), source.get("title"))
                add_source(action.get("url"), action.get("title"))
        for content in item.get("content") or []:
            if not isinstance(content, dict):
                continue
            for annotation in content.get("annotations") or []:
                if not isinstance(annotation, dict):
                    continue
                citation = annotation.get("url_citation") if isinstance(annotation.get("url_citation"), dict) else annotation
                add_source(citation.get("url"), citation.get("title"))
            for url in re.findall(r"https?://[^\s<>\"'，。；、）】]+", str(content.get("text") or "")):
                add_source(url)
    for citation in response.get("citations") if isinstance(response.get("citations"), list) else []:
        if isinstance(citation, dict):
            add_source(citation.get("url") or citation.get("uri"), citation.get("title"))
    candidates = response.get("candidates") if isinstance(response, dict) else []
    for candidate in candidates if isinstance(candidates, list) else []:
        if not isinstance(candidate, dict):
            continue
        grounding = candidate.get("groundingMetadata") or candidate.get("grounding_metadata")
        if not isinstance(grounding, dict):
            continue
        chunks = grounding.get("groundingChunks") or grounding.get("grounding_chunks")
        for chunk in chunks if isinstance(chunks, list) else []:
            if not isinstance(chunk, dict):
                continue
            web = chunk.get("web")
            if isinstance(web, dict):
                add_source(web.get("uri") or web.get("url"), web.get("title"))
    return sources[:12]


def _story_research_output_plan(
    output_shape: Any,
    *,
    model: str,
    provider: dict[str, Any] | None = None,
    task_kind: str,
    source: str,
) -> tuple[dict[str, Any], int]:
    """Build a request cap from the current research answer shape."""

    if isinstance(output_shape, str):
        shape_text = output_shape
    else:
        try:
            shape_text = json.dumps(output_shape, ensure_ascii=False, separators=(",", ":"))
        except (TypeError, ValueError):
            shape_text = "{}"
    output_chars = max(len(shape_text), 1)
    contract = build_output_length_contract(
        target_chars=output_chars,
        min_chars=output_chars,
        max_chars=output_chars,
        task_kind=task_kind,
        source=source,
        hard_stop=False,
        suppress_length_stop_sentinel=True,
        structured_json=not isinstance(output_shape, str),
    )
    max_tokens = estimate_visible_text_output_token_budget(
        output_chars,
        model=str(model or ""),
        provider=provider if isinstance(provider, dict) else None,
        task_kind=task_kind,
        output_shape_only=True,
    )
    return (contract.to_dict() if contract else {}), max(max_tokens, 1)


def _story_research_request_timeout(
    messages: Any,
    *,
    task_kind: str,
    max_tokens: int = 0,
) -> int | None:
    """Resolve the local wait from the exact research request shape.

    Story research has a few direct ``AggregateAIAPI`` call sites instead of
    going through ``AIManager``.  Those calls must still use the shared
    prompt/output budget policy; passing a historical seconds literal here
    would bypass it and cut a legitimate evidence response short.
    """

    prompt_chars = sum(
        len(str(item.get("content") or ""))
        for item in (messages if isinstance(messages, (list, tuple)) else [])
        if isinstance(item, dict)
    )
    return get_ai_task_request_timeout(
        task_kind,
        prompt_chars=prompt_chars,
        max_tokens=max_tokens,
    )


def _story_scope_shape_counts(source_text: str) -> tuple[int, int, int]:
    """Use the current script's actual density within existing parser bounds."""

    clean = _clean_text(source_text, max_chars=14000)
    chars = max(len(clean), 1)
    line_count = max(len([line for line in clean.splitlines() if line.strip()]), 1)
    clue_count = min(10, line_count)
    beat_count = min(28, line_count)
    return chars, clue_count, beat_count


def _tv_episode_scope_output_shape(source_text: str, identity: dict[str, Any]) -> dict[str, Any]:
    chars, clue_count, beat_count = _story_scope_shape_counts(source_text)
    episode_count = 1 if _episode_number((identity or {}).get("episode")) is not None else 0
    field_chars = min(260, chars)
    return {
        "series_title": "x" * min(80, chars),
        "media_type": "tv_series",
        "identity_confidence": 100,
        "episode_confidence": 100,
        "episode_start": 999,
        "episode_end": 999,
        "episode_synopses": [
            {"episode": 999, "synopsis": "x" * min(1800, chars)}
            for _ in range(episode_count)
        ],
        "main_start_anchor": "x" * field_chars,
        "main_end_anchor": "x" * field_chars,
        "matched_source_clues": ["x" * field_chars for _ in range(clue_count)],
        "episode_story_beats": ["x" * field_chars for _ in range(beat_count)],
        "forbidden_adjacent_beats": ["x" * field_chars for _ in range(clue_count)],
        "reason": "x" * field_chars,
    }


def _movie_segment_scope_output_shape(source_text: str) -> dict[str, Any]:
    chars, clue_count, beat_count = _story_scope_shape_counts(source_text)
    field_chars = min(260, chars)
    return {
        "movie_title": "x" * min(80, chars),
        "media_type": "movie",
        "movie_version": "x" * min(180, chars),
        "movie_synopsis": "x" * min(900, chars),
        "identity_confidence": 100,
        "segment_confidence": 100,
        "main_start_anchor": "x" * field_chars,
        "main_end_anchor": "x" * field_chars,
        "opening_hook": "x" * field_chars,
        "recap": "x" * field_chars,
        "ending_teaser": "x" * field_chars,
        "matched_source_clues": ["x" * field_chars for _ in range(clue_count)],
        "allowed_story_beats": ["x" * field_chars for _ in range(beat_count)],
        "forbidden_future_beats": ["x" * field_chars for _ in range(clue_count)],
        "segment_is_full_movie": False,
        "reason": "x" * field_chars,
    }


def _official_responses_web_search(
    host: Any,
    query: str,
    *,
    title: str = "",
    output_shape: Any = None,
    task_kind: str = "story_research_web_search_plan",
) -> dict[str, Any]:
    try:
        from shuying_app.services.ai_runtime import is_retryable_ai_error

        search_started = time.monotonic()
        # Keep a bounded research transaction, but let the bound grow with
        # the actual model request below.  The historical 100/90 second
        # values are only the short-request floor; they must not become a
        # hard ceiling for a large evidence prompt or JSON response.
        search_total_budget = float(_OFFICIAL_SEARCH_TOTAL_BUDGET_SECONDS)
        api = _story_research_api(host, "responses")
        _, provider = api.get_provider(OFFICIAL_SEARCH_PROVIDER_KEY)
        if not str(provider.get("api_key") or "").strip():
            return {
                "error": "自定义服务剧情资料 API 令牌未配置",
                "error_code": "story_research_api_key_missing",
            }
        # Normal research must not spend an extra network round trip refreshing
        # the model catalog.  The configured/verified catalog is already good
        # enough; query live models only as a last resort when it is empty.
        models = _official_search_models(provider)[:_OFFICIAL_SEARCH_MAX_MODELS]
        if not models:
            provider = _provider_with_live_models(api, provider)
            models = _official_search_models(provider)[:_OFFICIAL_SEARCH_MAX_MODELS]
        if not models:
            return {
                "error": "自定义服务剧情资料 API 没有可用的联网检索模型",
                "error_code": "story_research_model_unavailable",
            }
        last_error = "自定义服务模型没有执行联网搜索"
        for model_index, model in enumerate(models):
            remaining_budget = search_total_budget - (time.monotonic() - search_started)
            if remaining_budget <= 0:
                last_error = f"自定义服务联网搜索超过 {search_total_budget:.0f} 秒总预算"
                break
            response: dict[str, Any] = {}
            # The commercial research contract uses one selected model and one
            # request. Failures stay visible instead of switching or retrying.
            attempts = _OFFICIAL_SEARCH_ATTEMPTS
            for attempt in range(attempts):
                try:
                    remaining_budget = search_total_budget - (time.monotonic() - search_started)
                    if remaining_budget <= 0:
                        last_error = f"自定义服务联网搜索超过 {search_total_budget:.0f} 秒总预算"
                        break
                    output_length_contract, output_max_tokens = _story_research_output_plan(
                        output_shape if output_shape is not None else query,
                        model=model,
                        provider=provider,
                        task_kind=task_kind,
                        source=(
                            "story_research_responses_output_shape"
                            if output_shape is not None
                            else "story_research_responses_prompt_shape"
                        ),
                    )
                    request_timeout = _story_research_request_timeout(
                        [{"role": "user", "content": query}],
                        task_kind=task_kind,
                        max_tokens=output_max_tokens,
                    )
                    try:
                        request_timeout_seconds = float(request_timeout or 0)
                    except (TypeError, ValueError, OverflowError):
                        request_timeout_seconds = 0.0
                    if request_timeout_seconds > 0:
                        # Preserve the short-request SLA while extending the
                        # enclosing research transaction beyond it whenever
                        # this request's own budget requires more time.
                        search_total_budget = max(
                            search_total_budget,
                            request_timeout_seconds + 8.0,
                        )
                    response = api.responses(
                        query,
                        provider_key=OFFICIAL_SEARCH_PROVIDER_KEY,
                        model=model,
                        tools=[{"type": "web_search"}],
                        tool_choice={"type": "web_search"},
                        include=["web_search_call.action.sources"],
                        max_output_tokens=output_max_tokens,
                        _gateway_task_kind=task_kind,
                        output_length_contract=output_length_contract,
                        _request_timeout=request_timeout,
                    )
                    break
                except Exception as error:
                    last_error = str(error)[:160]
                    response = {}
                    remaining_budget = search_total_budget - (
                        time.monotonic() - search_started
                    )
                    if (
                        attempt + 1 < attempts
                        and remaining_budget > 4
                        and is_retryable_ai_error(error)
                    ):
                        time.sleep(
                            min(
                                _OFFICIAL_SEARCH_RETRY_DELAY_SECONDS,
                                max(0.0, remaining_budget - 4),
                            )
                        )
                        continue
                    break
            if not response:
                continue
            output = (response.get("output") or []) if isinstance(response, dict) else []
            search_calls = [
                item
                for item in output if isinstance(item, dict) and item.get("type") == "web_search_call"
            ]
            if not search_calls:
                last_error = f"模型 {model} 没有执行联网搜索"
                continue
            if not any(str(item.get("status") or "").lower() in {"completed", "succeeded"} for item in search_calls):
                last_error = f"模型 {model} 的联网搜索没有完成"
                continue
            text = _clean_text(api.extract_response_text(response), max_chars=12000)
            if len(re.sub(r"\s+", "", text)) < 100:
                last_error = f"模型 {model} 没有返回足够的可核验资料"
                continue
            sources = _official_response_sources(response, title)
            if not sources:
                last_error = f"模型 {model} 没有返回可核验的来源链接"
                continue
            return {
                "text": text,
                "sources": sources,
                "model": model,
                "tool_used": True,
                "search_call_count": len(search_calls),
            }
        return {
            "error": last_error,
            "error_code": "story_research_web_search_failed",
        }
    except StoryResearchConfigurationError as error:
        return {
            "error": str(error),
            "error_code": "story_research_config_unavailable",
        }
    except Exception as error:
        return {
            "error": f"自定义服务剧情资料联网搜索失败：{redact_ai_secret(str(error))[:160]}",
            "error_code": "story_research_api_call_failed",
        }


def _official_web_search(host: Any, title: str) -> dict[str, Any]:
    if not title:
        return {}
    prompt = f"""你必须先实际执行联网搜索，核实影视作品《{title}》的公开资料。
重点检索：作品类型、导演或主创、主要人物及演员、人物关系、关键剧情节点、结局和公开上映信息。
只写网页来源能够支持的事实；不同来源冲突时明确标记。不得用训练记忆补齐，不得编造评分、票房、台词或幕后细节。
不要写观后感或泛泛评论。每组关键事实都附完整来源 URL，优先采用片方、主流媒体或专业影视资料库；篇幅应与本次检索问题所需的事实范围相称，避免无关扩写。"""
    return _official_responses_web_search(host, prompt, title=title)


def _extract_json_object(value: Any) -> dict[str, Any]:
    text = str(value or "").strip()
    if not text:
        return {}
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I).strip()
    text = re.sub(r"\s*```$", "", text).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return {}
    try:
        payload = json.loads(text[start : end + 1])
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _confidence_percent(value: Any) -> float:
    try:
        number = float(value or 0)
    except (TypeError, ValueError):
        return 0.0
    if 0 < number <= 1:
        number *= 100
    return round(max(0.0, min(100.0, number)), 1)


def _segment_text(value: Any, max_chars: int = 220) -> str:
    return _clean_text(value, max_chars=max_chars).strip(" \t\r\n-—：:；;")


def _segment_list(value: Any, *, max_items: int, max_chars: int = 220) -> list[str]:
    if not isinstance(value, list):
        return []
    items: list[str] = []
    for raw in value:
        item = _segment_text(raw, max_chars=max_chars)
        if item and item not in items:
            items.append(item)
        if len(items) >= max_items:
            break
    return items


def _public_story_url_allowed(value: Any) -> bool:
    try:
        parsed = urllib.parse.urlsplit(str(value or "").strip())
    except (TypeError, ValueError):
        return False
    host = str(parsed.hostname or "").strip().lower().rstrip(".")
    if parsed.scheme not in {"http", "https"} or not host:
        return False
    return any(host == suffix or host.endswith(f".{suffix}") for suffix in _PUBLIC_STORY_ALLOWED_HOST_SUFFIXES)


def _decode_public_story_html(raw: bytes, charset_hint: str = "") -> str:
    if not raw:
        return ""
    head = raw[:5000].decode("ascii", errors="ignore")
    meta_match = re.search(r"charset\s*=\s*['\"]?([a-zA-Z0-9._-]+)", head, flags=re.I)
    declared_candidates = [charset_hint, meta_match.group(1) if meta_match else ""]
    for encoding in dict.fromkeys(str(item or "").strip() for item in declared_candidates):
        if not encoding or encoding.lower().replace("_", "-") not in {
            "utf-8", "utf8", "gbk", "gb2312", "gb18030",
        }:
            continue
        try:
            return raw.decode(encoding, errors="strict")
        except (LookupError, UnicodeDecodeError):
            continue
    candidates = [*declared_candidates, "utf-8", "gb18030"]
    best_text = ""
    best_score = float("-inf")
    for encoding in dict.fromkeys(str(item or "").strip() for item in candidates):
        if not encoding:
            continue
        try:
            text = raw.decode(encoding, errors="replace")
        except (LookupError, UnicodeDecodeError):
            continue
        cjk_count = len(re.findall(r"[\u4e00-\u9fff]", text[:50000]))
        replacement_count = text[:50000].count("\ufffd")
        score = cjk_count - replacement_count * 20
        if score > best_score:
            best_text = text
            best_score = score
    return best_text


def _fetch_public_story_page(url: str) -> str:
    if not _public_story_url_allowed(url):
        return ""
    for attempt in range(_PUBLIC_STORY_GET_ATTEMPTS):
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ShuYingAI/0.0.9",
                "Accept-Language": "zh-CN,zh;q=0.9",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=_PUBLIC_STORY_PAGE_TIMEOUT_SECONDS) as response:
                final_url = str(response.geturl() or url)
                if not _public_story_url_allowed(final_url):
                    return ""
                raw = response.read(900000)
                charset = str(response.headers.get_content_charset() or "")
            decoded = _clean_text(_decode_public_story_html(raw, charset), max_chars=30000)
            if decoded:
                return decoded
        except Exception:
            pass
        if attempt + 1 < _PUBLIC_STORY_GET_ATTEMPTS:
            time.sleep(_PUBLIC_STORY_GET_RETRY_DELAY_SECONDS)
    return ""


def _public_story_query_clues(source_text: str, *, max_items: int = 4) -> list[str]:
    source = str(source_text or "")
    roles = [
        _segment_text(item, max_chars=16)
        for item in re.findall(r"\[([^\]\r\n]{1,16})\]", source)
    ]
    lines = []
    for raw_line in source.splitlines():
        line = re.sub(r"^\s*\[[^\]\r\n]{1,16}\]\s*", "", raw_line).strip()
        line = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", line)
        if 6 <= len(line) <= 30:
            lines.append(line)

    windows: list[str] = []
    for index, line in enumerate(lines):
        windows.append(line)
        if index + 1 < len(lines) and len(line + lines[index + 1]) <= 30:
            windows.append(line + lines[index + 1])

    generic = {
        "就在刚才",
        "冷静下来以后",
        "经过这一回",
        "可他万万想不到",
        "事情还没有结束",
        "接下来会发生什么",
    }

    def clue_score(value: str) -> tuple[int, int, str]:
        unique_ratio = len(set(value)) / max(len(value), 1)
        concrete_bonus = 5 if re.search(r"\d|委员长|司令|将军|警察|学生|医院|车站|学校|军队|政府|公司", value) else 0
        dialogue_bonus = 3 if value in lines else 0
        return int(len(value) + unique_ratio * 8 + concrete_bonus + dialogue_bonus), len(value), value

    result: list[str] = []
    for value in sorted(dict.fromkeys(windows), key=clue_score, reverse=True):
        if value in generic or value in result:
            continue
        result.append(value)
        if len(result) >= max_items:
            break
    role_prefix = " ".join(list(dict.fromkeys(item for item in roles if item))[:2])
    if role_prefix:
        result = [f"{role_prefix} {item}".strip()[:46] for item in result]
    return result[:max_items]


def _research_title_aliases(title: str, *, media_type: str = "") -> list[str]:
    credible_title = _credible_title(title)
    if not credible_title:
        return []
    aliases = [credible_title]
    douban = _douban_subject_suggest(credible_title)
    for value in (
        douban.get("sub_title") if isinstance(douban, dict) else "",
        douban.get("title") if isinstance(douban, dict) else "",
        *_wikidata_title_aliases(credible_title, media_type=media_type),
    ):
        current = _credible_title(value)
        if current and current not in aliases:
            aliases.append(current)
    return aliases[:5]


def _parse_360_story_search_results(search_html: str, title: str) -> list[dict[str, str]]:
    decoded = html.unescape(str(search_html or ""))
    normalized_title = re.sub(r"\s+", "", str(title or "")).lower()
    results: list[dict[str, str]] = []
    for match in re.finditer(r'<li\s+class="res-list"[\s\S]*?</li>', decoded, flags=re.I):
        block = match.group(0)
        title_match = re.search(r"<h3[\s\S]*?<a[^>]*>([\s\S]*?)</a>", block, flags=re.I)
        result_title = _clean_text(title_match.group(1) if title_match else "", max_chars=240)
        snippet_match = re.search(
            r'<(?:p|span)[^>]+class=["\'][^"\']*(?:res-desc|res-list-summary)[^"\']*["\'][^>]*>([\s\S]*?)</(?:p|span)>',
            block,
            flags=re.I,
        )
        snippet = _clean_text(snippet_match.group(1) if snippet_match else "", max_chars=900)
        direct_match = re.search(r'data-mdurl=["\']([^"\']+)["\']', block, flags=re.I)
        direct_url = html.unescape(direct_match.group(1) if direct_match else "").strip()
        combined = re.sub(r"\s+", "", f"{result_title}{snippet}").lower()
        if normalized_title and normalized_title not in combined:
            continue
        if not result_title or not direct_url.startswith(("http://", "https://")):
            continue
        item = {"title": result_title, "snippet": snippet, "url": direct_url}
        if item not in results:
            results.append(item)
        if len(results) >= _PUBLIC_STORY_MAX_SEARCH_RESULTS:
            break
    return results


def _search_360_story_results(query: str, title: str) -> list[dict[str, str]]:
    url = "https://www.so.com/s?q=" + urllib.parse.quote(str(query or ""))
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36",
            "Accept-Language": "zh-CN,zh;q=0.9",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=_PUBLIC_STORY_SEARCH_TIMEOUT_SECONDS) as response:
            raw = response.read(900000)
            charset = str(response.headers.get_content_charset() or "")
    except Exception:
        return []
    return _parse_360_story_search_results(_decode_public_story_html(raw, charset), title)


def _parse_baidu_story_search_results(search_html: str, title: str) -> list[dict[str, str]]:
    decoded = html.unescape(str(search_html or ""))
    normalized_title = re.sub(r"\s+", "", str(title or "")).lower()
    blocks = re.findall(
        r'<div[^>]+class=["\'][^"\']*(?:result|c-container)[^"\']*["\'][^>]*>[\s\S]*?(?=<div[^>]+class=["\'][^"\']*(?:result|c-container)[^"\']*["\'][^>]*>|</body>|$)',
        decoded,
        flags=re.I,
    )
    results: list[dict[str, str]] = []
    for block in blocks:
        title_match = re.search(r"<h3[\s\S]*?<a[^>]*>([\s\S]*?)</a>", block, flags=re.I)
        result_title = _clean_text(title_match.group(1) if title_match else "", max_chars=240)
        snippet = _clean_text(re.sub(r"<h3[\s\S]*?</h3>", " ", block, flags=re.I), max_chars=900)
        direct_url = ""
        for pattern in (
            r'\bmu=["\'](https?://[^"\']+)["\']',
            r'\bdata-url=["\'](https?://[^"\']+)["\']',
            r'<a[^>]+href=["\'](https?://[^"\']+)["\']',
        ):
            match = re.search(pattern, block, flags=re.I)
            if match:
                direct_url = html.unescape(match.group(1)).strip()
                break
        combined = re.sub(r"\s+", "", f"{result_title}{snippet}").lower()
        if normalized_title and normalized_title not in combined:
            continue
        if not result_title or not direct_url.startswith(("http://", "https://")):
            continue
        item = {"title": result_title, "snippet": snippet, "url": direct_url}
        if item not in results:
            results.append(item)
        if len(results) >= _PUBLIC_STORY_MAX_SEARCH_RESULTS:
            break
    return results


def _search_baidu_story_results(query: str, title: str) -> list[dict[str, str]]:
    url = "https://www.baidu.com/s?wd=" + urllib.parse.quote(str(query or ""))
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36",
            "Accept-Language": "zh-CN,zh;q=0.9",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=_PUBLIC_STORY_SEARCH_TIMEOUT_SECONDS) as response:
            raw = response.read(900000)
            charset = str(response.headers.get_content_charset() or "")
    except Exception:
        return []
    return _parse_baidu_story_search_results(_decode_public_story_html(raw, charset), title)


def _search_public_story_results(query: str, title: str) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    for searcher in (_search_360_story_results, _search_baidu_story_results):
        for item in searcher(query, title):
            if item not in results:
                results.append(item)
            if len(results) >= _PUBLIC_STORY_MAX_SEARCH_RESULTS:
                return results
    return results


def _structured_public_tv_episode_evidence(title: str) -> dict[str, Any]:
    """Fetch one exact series and its per-episode pages through TVMao's public GET endpoints."""

    credible_title = _credible_title(title)
    normalized_title = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", credible_title).lower()
    if not normalized_title:
        return {"results": [], "page_documents": []}
    query_url = (
        "https://www.tvmao.com/servlet/queryobject?type=all&term="
        + urllib.parse.quote(credible_title)
    )
    payload = _fetch_public_story_json(query_url, referer="https://www.tvmao.com/")

    selected: dict[str, Any] = {}
    for item in payload if isinstance(payload, list) else []:
        if not isinstance(item, dict) or item.get("typeId") != 11:
            continue
        candidate_title = re.sub(
            r"[^0-9a-zA-Z\u4e00-\u9fff]+",
            "",
            str(item.get("name") or ""),
        ).lower()
        if candidate_title == normalized_title:
            selected = item
            break
    if not selected:
        return {"results": [], "page_documents": [], "queries": [query_url]}

    series_url = urllib.parse.urljoin("https://www.tvmao.com/", str(selected.get("url") or ""))
    episode_index_url = series_url.rstrip("/") + "/episode"
    episode_index_text = _fetch_public_story_page(episode_index_url)
    if not episode_index_text or credible_title not in episode_index_text[:1200]:
        return {"results": [], "page_documents": [], "queries": [query_url, episode_index_url]}
    count_match = re.search(r"共\s*(\d{1,3})\s*集", episode_index_text[:1600])
    episode_count = min(int(count_match.group(1)), 120) if count_match else 0
    if episode_count < 1:
        return {"results": [], "page_documents": [], "queries": [query_url, episode_index_url]}

    episode_urls = {
        episode: (
            episode_index_url
            if episode == 1
            else f"{episode_index_url}/{(episode - 1) // 3}-{episode}"
        )
        for episode in range(1, episode_count + 1)
    }
    remaining_urls = [url for episode, url in episode_urls.items() if episode != 1]
    fetched_pages: list[str] = []
    if remaining_urls:
        with ThreadPoolExecutor(max_workers=min(12, len(remaining_urls)), thread_name_prefix="tvmao-episode-page") as executor:
            fetched_pages = list(executor.map(_fetch_public_story_page, remaining_urls))
    page_documents = [{"url": episode_index_url, "text": episode_index_text}]
    page_documents.extend(
        {"url": url, "text": page_text}
        for url, page_text in zip(remaining_urls, fetched_pages)
        if page_text
    )
    year = str(selected.get("year") or "").strip()
    actors = _segment_text(selected.get("actors"), max_chars=100)
    results = [
        {
            "title": f"{credible_title}（{year or '年份待核验'}）电视剧资料 - 电视猫",
            "snippet": f"电视剧《{credible_title}》，{year + '年，' if year else ''}主演：{actors}",
            "url": series_url,
        },
        {
            "title": f"{credible_title}第1-{episode_count}集分集剧情 - 电视猫",
            "snippet": f"电视剧《{credible_title}》共{episode_count}集，逐集剧情简介",
            "url": episode_index_url,
        },
    ]
    return {
        "results": results,
        "page_documents": page_documents,
        "queries": [query_url, episode_index_url],
        "structured_exact_identity": True,
        "structured_series_url": series_url,
        "structured_episode_urls": episode_urls,
    }


def _collect_public_tv_episode_evidence(title: str, source_text: str) -> dict[str, Any]:
    credible_title = _credible_title(title)
    if not credible_title or not str(source_text or "").strip():
        return {"text": "", "sources": [], "queries": []}
    aliases = _research_title_aliases(credible_title, media_type="tv_series")
    structured = {"results": [], "page_documents": [], "queries": []}
    for alias in aliases:
        structured = _structured_public_tv_episode_evidence(alias)
        if structured.get("page_documents") or structured.get("results"):
            break
    clues = _public_story_query_clues(source_text)
    # Searching one concrete episode reliably returns both episode pages and
    # whole-series indexes, whereas a bare "分集剧情" query is often rendered
    # as an AI card with no extractable source URL.
    query_titles = aliases[:3] or [credible_title]
    queries = []
    for query_title in query_titles:
        queries.append(f"{query_title} 第1集 分集剧情")
        queries.append(f"{query_title} episode recap")
    queries.extend(f"{query_title} {clue} 第几集" for query_title in query_titles[:2] for clue in clues[:2])
    queries = list(dict.fromkeys(queries))[:8]

    if structured.get("page_documents"):
        search_groups = []
    else:
        with ThreadPoolExecutor(max_workers=len(queries), thread_name_prefix="tv-episode-search") as executor:
            search_groups = list(executor.map(lambda query: _search_public_story_results(query, credible_title), queries))

    results: list[dict[str, str]] = list(structured.get("results") or [])
    for group in search_groups:
        for item in group:
            if item not in results:
                results.append(item)

    sources: list[dict[str, str]] = []
    snippets: list[str] = []
    for item in results[:_PUBLIC_STORY_MAX_SEARCH_RESULTS]:
        snippets.append(
            f"搜索结果标题：{item.get('title')}\n搜索摘要：{item.get('snippet')}\n来源：{item.get('url')}"
        )
        source = {
            "type": "公开分集网页",
            "title": str(item.get("title") or credible_title)[:160],
            "url": str(item.get("url") or "")[:1200],
        }
        if source["url"] and source not in sources:
            sources.append(source)

    def page_candidate_score(item: dict[str, str]) -> tuple[int, str]:
        label = f"{item.get('title')} {item.get('url')}".lower()
        score = 0
        if any(marker in label for marker in ("全集", "1-", "大结局", "分集剧情介绍")):
            score += 8
        if any(marker in label for marker in ("tvmao.com", "tvsou.com", "dzwww.com", "sohu.com", "sina.com.cn")):
            score += 5
        if any(marker in label for marker in ("v.qq.com", "youku.com", "iqiyi.com", "bilibili.com")):
            score -= 2
        return score, label

    page_candidates = [
        item["url"]
        for item in sorted(results, key=page_candidate_score, reverse=True)
        if _public_story_url_allowed(item.get("url"))
    ]
    page_candidates = list(dict.fromkeys(page_candidates))[:_PUBLIC_STORY_MAX_FETCHED_PAGES]
    pages: list[str] = []
    page_documents: list[dict[str, str]] = list(structured.get("page_documents") or [])
    existing_urls = {item.get("url") for item in page_documents}
    page_candidates = [url for url in page_candidates if url not in existing_urls]
    if page_candidates:
        with ThreadPoolExecutor(max_workers=len(page_candidates), thread_name_prefix="tv-story-page") as executor:
            page_texts = list(executor.map(_fetch_public_story_page, page_candidates))
        for url, page_text in zip(page_candidates, page_texts):
            if page_text:
                pages.append(f"原始分集页：{url}\n{page_text[:22000]}")
                page_documents.append({"url": url, "text": page_text})

    structured_episode_text = _episode_documents_for_parser(
        source_text,
        page_documents,
        max_chars=36000,
    )
    evidence_text = "\n\n".join(
        item for item in (structured_episode_text, *snippets, *pages) if item
    )[:42000].strip()
    return {
        "text": evidence_text,
        "sources": sources,
        "queries": [*(structured.get("queries") or []), *queries],
        "clues": clues,
        "results": results,
        "page_documents": page_documents,
        "structured_exact_identity": bool(structured.get("structured_exact_identity")),
        "structured_series_url": str(structured.get("structured_series_url") or ""),
        "structured_episode_urls": dict(structured.get("structured_episode_urls") or {}),
        "title_aliases": aliases,
    }


def _fetch_public_json(url: str, *, referer: str = "") -> Any:
    if not _public_story_url_allowed(url):
        return None
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ShuYingAI/0.0.9",
        "Accept-Language": "zh-CN,zh;q=0.9",
    }
    if referer:
        headers["Referer"] = referer
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=_PUBLIC_STORY_PAGE_TIMEOUT_SECONDS) as response:
            final_url = str(response.geturl() or url)
            if not _public_story_url_allowed(final_url):
                return None
            raw = response.read(900000)
            charset = str(response.headers.get_content_charset() or "")
        return json.loads(_decode_public_story_html(raw, charset))
    except Exception:
        return None


def _douban_subject_suggest(title: str) -> dict[str, Any]:
    credible_title = _credible_title(title)
    if not credible_title:
        return {}
    url = "https://movie.douban.com/j/subject_suggest?q=" + urllib.parse.quote(credible_title)
    payload = _fetch_public_json(url, referer="https://movie.douban.com/")
    if not isinstance(payload, list):
        return {}
    normalized_title = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", credible_title).lower()
    for item in payload:
        if not isinstance(item, dict):
            continue
        item_title = str(item.get("title") or "").strip()
        item_sub_title = str(item.get("sub_title") or "").strip()
        combined = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", item_title + item_sub_title).lower()
        if normalized_title and normalized_title not in combined:
            continue
        return {
            "title": item_title,
            "sub_title": item_sub_title,
            "year": str(item.get("year") or "").strip(),
            "episode": item.get("episode"),
            "type": str(item.get("type") or "").strip(),
            "url": str(item.get("url") or "").strip(),
            "id": str(item.get("id") or "").strip(),
            "query_url": url,
        }
    return {}


def _wikidata_title_aliases(title: str, *, media_type: str = "") -> list[str]:
    """Return public cross-language title aliases for research lookup only."""

    credible_title = _credible_title(title)
    if not credible_title:
        return []
    media_type = str(media_type or "").strip().lower()
    url = (
        "https://www.wikidata.org/w/api.php?action=wbsearchentities&search="
        + urllib.parse.quote(credible_title)
        + "&language=zh&format=json&limit=5"
    )
    payload = _fetch_public_json(url, referer="https://www.wikidata.org/")
    if not isinstance(payload, dict):
        return []
    aliases: list[str] = []

    def add(value: Any) -> None:
        alias = _credible_title(value)
        if not alias:
            return
        normalized = re.sub(r"\s+", "", alias).casefold()
        if normalized == re.sub(r"\s+", "", credible_title).casefold():
            return
        if alias not in aliases:
            aliases.append(alias)

    def media_match(description: str) -> bool:
        text = str(description or "").strip().lower()
        if not text:
            return True
        if media_type in {"tv_series", "short_drama"}:
            return any(marker in text for marker in ("television series", "tv series", "series", "电视剧", "剧集"))
        if media_type == "movie":
            return any(marker in text for marker in ("film", "movie", "motion picture", "电影"))
        return any(marker in text for marker in ("television", "series", "film", "movie", "电视剧", "剧集", "电影"))

    for item in payload.get("search") if isinstance(payload.get("search"), list) else []:
        if not isinstance(item, dict):
            continue
        display = item.get("display") if isinstance(item.get("display"), dict) else {}
        label_payload = display.get("label") if isinstance(display.get("label"), dict) else {}
        desc_payload = display.get("description") if isinstance(display.get("description"), dict) else {}
        description = str(desc_payload.get("value") or item.get("description") or "")
        if not media_match(description):
            continue
        add(label_payload.get("value") or item.get("label"))
        for alias in item.get("aliases") if isinstance(item.get("aliases"), list) else []:
            add(alias)
        if len(aliases) >= 6:
            break
    return aliases[:6]


def _source_hint_story_beats(source_text: str, max_items: int = 8) -> list[str]:
    beats = []
    for raw_line in str(source_text or "").splitlines():
        line = re.sub(r"^\s*\[[^\]\r\n]{1,24}\]\s*", "", str(raw_line or "")).strip()
        line = _segment_text(line, max_chars=180)
        if len(re.sub(r"\s+", "", line)) < 8:
            continue
        if line not in beats:
            beats.append(line)
        if len(beats) >= max_items:
            break
    if len(beats) >= 2:
        return beats[:max_items]
    start_anchor, end_anchor = _source_boundary_anchors(source_text)
    return [item for item in (start_anchor, end_anchor) if item][:max_items]


def _structured_public_tvmaze_episode_scope(
    title: str,
    source_text: str,
    identity: dict[str, Any],
) -> dict[str, Any]:
    identity = dict(identity or {})
    episode_start = _episode_number(identity.get("episode_start"))
    episode_end = _episode_number(identity.get("episode_end"))
    if episode_start is None:
        hinted_start, hinted_end, _label = _title_episode_range_hint(
            identity.get("episode_label") or identity.get("title") or title
        )
        episode_start, episode_end = hinted_start, hinted_end
    if episode_start is None:
        return {}
    if episode_end is None:
        episode_end = episode_start
    if episode_end < episode_start or episode_end - episode_start > 7:
        return {}
    credible_title = _credible_title(title)
    if not credible_title:
        return {}
    douban = _douban_subject_suggest(credible_title)
    aliases = [
        credible_title,
        *_wikidata_title_aliases(credible_title, media_type="tv_series"),
        str(douban.get("sub_title") or "").strip(),
        str(douban.get("title") or "").strip(),
    ]
    aliases = [item for item in dict.fromkeys(aliases) if item]
    show_payload = None
    show_query_url = ""
    for alias in aliases[:4]:
        url = "https://api.tvmaze.com/singlesearch/shows?q=" + urllib.parse.quote(alias) + "&embed=episodes"
        payload = _fetch_public_json(url)
        if isinstance(payload, dict) and isinstance((payload.get("_embedded") or {}).get("episodes"), list):
            show_payload = payload
            show_query_url = url
            break
    if not isinstance(show_payload, dict):
        return {}
    episodes = (show_payload.get("_embedded") or {}).get("episodes") or []
    by_number = {}
    for item in episodes:
        if not isinstance(item, dict):
            continue
        number = _episode_number(item.get("number"))
        if number is None:
            continue
        summary = _segment_text(item.get("summary"), max_chars=1200)
        name = _segment_text(item.get("name"), max_chars=120)
        if summary or name:
            by_number[number] = {
                "episode": number,
                "synopsis": _segment_text(f"{name}：{summary}" if name else summary, max_chars=1300),
                "url": str(item.get("url") or "").strip(),
            }
    required = list(range(episode_start, episode_end + 1))
    if any(number not in by_number for number in required):
        return {}
    start_anchor, end_anchor = _source_boundary_anchors(source_text)
    story_beats = _source_hint_story_beats(source_text, max_items=10)
    if not start_anchor or not end_anchor or len(story_beats) < 2:
        return {}
    matched_clues = [
        f"本地标题/文件名集数线索指向第{episode_start}集至第{episode_end}集。",
        f"TVMaze 公开接口返回《{show_payload.get('name') or credible_title}》对应集数的独立简介。",
    ]
    sources = []
    if douban.get("url"):
        sources.append({"type": "豆瓣公开条目", "title": str(douban.get("title") or credible_title), "url": str(douban.get("url"))})
    show_url = str(show_payload.get("url") or "").strip()
    if show_url:
        sources.append({"type": "TVMaze 公开剧集资料", "title": str(show_payload.get("name") or credible_title), "url": show_url})
    for number in required:
        if by_number[number].get("url"):
            sources.append({
                "type": "TVMaze 公开分集简介",
                "title": f"{show_payload.get('name') or credible_title} episode {number}",
                "url": by_number[number]["url"],
            })
    forbidden = []
    next_episode = by_number.get(episode_end + 1)
    if next_episode:
        forbidden.append(f"第{episode_end + 1}集：{_segment_text(next_episode.get('synopsis'), max_chars=240)}")
    return {
        "series_title": credible_title,
        "media_type": "tv_series",
        "identity_confidence": max(84, _confidence_percent(identity.get("confidence"))),
        "episode_confidence": 78,
        "episode_start": episode_start,
        "episode_end": episode_end,
        "episode_synopses": [
            {"episode": number, "synopsis": by_number[number]["synopsis"]}
            for number in required
        ],
        "main_start_anchor": start_anchor,
        "main_end_anchor": end_anchor,
        "matched_source_clues": matched_clues,
        "episode_story_beats": story_beats,
        "forbidden_adjacent_beats": forbidden,
        "reason": "本地标题/文件名给出明确集数范围，豆瓣公开条目提供别名，TVMaze 公开接口返回对应分集简介。",
        "sources": sources[:12],
        "search_queries": [
            str(douban.get("query_url") or ""),
            show_query_url,
        ],
    }


def _public_page_episode_synopses(page_text: str) -> dict[int, str]:
    text = str(page_text or "")
    if not text:
        return {}
    marker_pattern = re.compile(
        r"(?:电视剧\s*[《〈]?[^》〉\r\n]{0,30}[》〉]?)?\s*第\s*"
        r"(\d{1,3}|[零〇一二两三四五六七八九十百]{1,5})\s*集"
        r"(?:分集剧情|剧情介绍|剧情|[：:])?",
        flags=re.I,
    )
    markers = list(marker_pattern.finditer(text))
    collected: dict[int, str] = {}
    for index, marker in enumerate(markers):
        episode = _episode_number(marker.group(1))
        if episode is None:
            continue
        end = markers[index + 1].start() if index + 1 < len(markers) else min(len(text), marker.end() + 1800)
        synopsis_text = text[marker.end():end]
        synopsis_text = re.sub(
            r"电视猫\s*时间\s*[：:]?\s*\d{4}-\d{1,2}-\d{1,2}(?:\s+\d{1,2}:\d{1,2}:\d{1,2})?",
            " ",
            synopsis_text,
        )
        synopsis_text = re.sub(r"图片版权", " ", synopsis_text)
        synopsis_text = re.split(
            r"(?:\(\s*[^()\n]{0,50}剧情系电视猫原创|上传剧照图片|电视剧相关推荐|相关推荐|每日电视剧热度榜|电视节目指南)",
            synopsis_text,
            maxsplit=1,
        )[0]
        synopsis = _segment_text(synopsis_text, max_chars=1800)
        synopsis_chars = len(re.sub(r"\s+", "", synopsis))
        if synopsis_chars < 40:
            continue
        existing = collected.get(episode, "")
        if synopsis_chars > len(re.sub(r"\s+", "", existing)):
            collected[episode] = synopsis
    return collected


def _longest_common_substring_size(left: str, right: str) -> int:
    """Return the exact longest shared contiguous span in linear time.

    ``difflib.SequenceMatcher`` can become expensive for a 200k-character user
    draft containing repeated subtitle fragments.  A suffix automaton keeps the
    episode tie-break exact without truncating or sampling either evidence side.
    """

    if not left or not right:
        return 0
    shorter, longer = (left, right) if len(left) <= len(right) else (right, left)

    transitions: list[dict[str, int]] = [{}]
    links = [-1]
    lengths = [0]
    last = 0
    for char in shorter:
        current = len(transitions)
        transitions.append({})
        lengths.append(lengths[last] + 1)
        links.append(0)
        parent = last
        while parent >= 0 and char not in transitions[parent]:
            transitions[parent][char] = current
            parent = links[parent]
        if parent < 0:
            links[current] = 0
        else:
            target = transitions[parent][char]
            if lengths[parent] + 1 == lengths[target]:
                links[current] = target
            else:
                clone = len(transitions)
                transitions.append(dict(transitions[target]))
                lengths.append(lengths[parent] + 1)
                links.append(links[target])
                while parent >= 0 and transitions[parent].get(char) == target:
                    transitions[parent][char] = clone
                    parent = links[parent]
                links[target] = clone
                links[current] = clone
        last = current

    state = 0
    matched = 0
    best = 0
    for char in longer:
        while state and char not in transitions[state]:
            state = links[state]
            matched = min(matched, lengths[state])
        next_state = transitions[state].get(char)
        if next_state is None:
            state = 0
            matched = 0
            continue
        state = next_state
        matched += 1
        best = max(best, matched)
    return best


def _episode_synopsis_idf_scores(source_text: str, synopses: dict[int, str]) -> dict[int, float]:
    def normalized(value: str) -> str:
        text = str(value or "").replace("儋州", "澹州")
        return re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", text).lower()

    def grams(value: str) -> set[str]:
        compact = normalized(value)
        return {
            compact[index:index + width]
            for width in (2, 3, 4)
            for index in range(max(0, len(compact) - width + 1))
        }

    documents = {episode: grams(text) for episode, text in synopses.items() if text}
    source_grams = grams(source_text)
    if not source_grams or len(documents) < 3:
        return {}
    document_frequency: dict[str, int] = {}
    for document_grams in documents.values():
        for gram in document_grams:
            document_frequency[gram] = document_frequency.get(gram, 0) + 1
    document_count = len(documents)
    source_clauses = [
        item.strip()
        for item in re.split(r"[。！？!?；;\r\n]+", str(source_text or ""))
        if len(normalized(item)) >= 4
    ]
    scores: dict[int, float] = {}
    if len(source_clauses) < 2:
        for episode, document_grams in documents.items():
            weighted_overlap = sum(
                math.log((document_count + 1) / (document_frequency[gram] + 1)) + 1
                for gram in source_grams & document_grams
            )
            scores[episode] = round(weighted_overlap / max(math.sqrt(len(document_grams)), 1.0), 4)
        return scores

    event_concepts = (
        r"照顾|抚养|守护|保护",
        r"收.{0,8}为徒|拜师|师父|老师|弟子|教.{0,6}(?:学|练|医|武)",
        r"学医|医术|医药|药理|药性|看病|治病",
        r"用毒|毒术|下毒|中毒|服毒",
    )
    normalized_source = normalized(source_text)
    for episode, document_grams in documents.items():
        target = str(synopses.get(episode) or "")
        normalized_target = normalized(target)
        longest_exact_match = _longest_common_substring_size(
            normalized_source,
            normalized_target,
        )
        # Exact subtitle/synopsis spans are highly discriminative, but keep the
        # bonus bounded so a short recurring phrase cannot beat a paraphrased
        # multi-event match on its own.
        sequence_bonus = min(18.0, longest_exact_match / 12.0)
        windows = [target[index:index + 260] for index in range(0, max(len(target), 1), 120)]
        coverage_count = 0
        capped_overlap = 0.0
        concept_bonus = 0.0
        for clause in source_clauses:
            clause_grams = grams(clause)
            best_overlap = 0.0
            best_concept_hits = 0
            best_value = 0.0
            for window in windows:
                weighted_overlap = sum(
                    math.log((document_count + 1) / (document_frequency[gram] + 1)) + 1
                    for gram in clause_grams & grams(window)
                )
                concept_hits = sum(
                    bool(re.search(pattern, clause)) and bool(re.search(pattern, window))
                    for pattern in event_concepts
                )
                value = weighted_overlap + concept_hits * 4.0
                if value > best_value:
                    best_value = value
                    best_overlap = weighted_overlap
                    best_concept_hits = concept_hits
            if best_overlap >= 4.0 or best_concept_hits:
                coverage_count += 1
            capped_overlap += min(best_overlap, 10.0)
            concept_bonus += best_concept_hits * 4.0
        scores[episode] = round(
            (coverage_count * 8.0 + capped_overlap + concept_bonus) / 10.0
            + sequence_bonus,
            4,
        )
    return scores


def _episode_documents_for_parser(
    source_text: str,
    page_documents: list[dict[str, str]],
    *,
    max_chars: int = 36000,
) -> str:
    """Pack fetched per-episode pages into the parser evidence budget.

    Structured TVMao pages used to live only in ``page_documents`` while the
    model saw search snippets.  Keep all normal-sized series; for very long
    series, retain the highest-relevance candidates and their source URLs.
    """

    synopses: dict[int, str] = {}
    urls: dict[int, str] = {}
    for document in page_documents or []:
        if not isinstance(document, dict):
            continue
        url = str(document.get("url") or "")
        for episode, synopsis in _public_page_episode_synopses(document.get("text") or "").items():
            current = synopses.get(episode, "")
            if len(re.sub(r"\s+", "", synopsis)) > len(re.sub(r"\s+", "", current)):
                synopses[episode] = _segment_text(synopsis, max_chars=1000)
                urls[episode] = url
    if not synopses:
        return ""

    def episode_block(episode: int) -> str:
        score = scores.get(episode)
        score_text = f"；原稿相关度={score:.3f}" if score is not None else ""
        return (
            f"第{episode}集{score_text}\n"
            f"剧情简介：{synopses[episode]}\n"
            f"来源：{urls.get(episode) or '公开分集页'}"
        )

    scores = _episode_synopsis_idf_scores(source_text, synopses)
    all_episodes = sorted(synopses)
    all_blocks = [episode_block(episode) for episode in all_episodes]
    header = "【公开网页结构化分集正文｜仅可据此定位集数】"
    if len("\n\n".join([header, *all_blocks])) <= max_chars:
        selected = all_episodes
    else:
        ranked = sorted(
            all_episodes,
            key=lambda episode: (scores.get(episode, 0.0), -episode),
            reverse=True,
        )
        selected = []
        used = len(header)
        for episode in ranked:
            block_chars = len(episode_block(episode)) + 2
            if selected and used + block_chars > max_chars:
                continue
            selected.append(episode)
            used += block_chars
            if used >= max_chars:
                break
        selected.sort()
    blocks = [episode_block(episode) for episode in selected]
    return "\n\n".join([header, *blocks])[:max_chars].strip()


def _source_boundary_anchors(source_text: str) -> tuple[str, str]:
    lines = [
        re.sub(r"^\s*\[[^\]\r\n]{1,16}\]\s*", "", line).strip()
        for line in str(source_text or "").splitlines()
        if str(line or "").strip()
    ]
    if len(lines) == 1:
        sentence_lines = [
            item.strip()
            for item in re.split(r"(?<=[。！？!?；;])\s*", lines[0])
            if item.strip()
        ]
        if len(sentence_lines) >= 2:
            lines = sentence_lines
    if not lines:
        return "", ""
    start_index = 0
    for index, line in enumerate(lines[:20]):
        if re.search(r"就在刚才|原来|事情还要从|时间回到", line):
            start_index = min(index + 1, len(lines) - 1)
            break
    anchor_lines = [line.rstrip("，。！？!?；; ") for line in lines]
    start_anchor = _segment_text("，".join(anchor_lines[start_index:start_index + 5]), max_chars=220)
    end_anchor = _segment_text("，".join(anchor_lines[max(start_index, len(anchor_lines) - 12):]), max_chars=260)
    return start_anchor, end_anchor


def _matching_episode_clues(source_text: str, synopsis: str, episode: int) -> list[str]:
    source = re.sub(r"\s+", "", str(source_text or ""))
    target = re.sub(r"\s+", "", str(synopsis or ""))
    matcher = difflib.SequenceMatcher(None, source, target, autojunk=False)
    common: list[str] = []
    generic = {"就在", "一个", "以后", "已经", "起来", "没有", "他们"}
    for block in sorted(matcher.get_matching_blocks(), key=lambda item: item.size, reverse=True):
        phrase = source[block.a:block.a + block.size].strip("，。！？；：、 ")
        if len(phrase) < 3 or phrase in generic or phrase in common:
            continue
        common.append(phrase[:24])
        if len(common) >= 6:
            break
    clues = [f"原稿“{phrase}”对应第{episode}集简介中的同一事件线索" for phrase in common]
    if len(clues) >= 2:
        return clues

    target = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", str(synopsis or "")).replace("儋州", "澹州")
    clauses = [
        item.strip()
        for item in re.split(r"[。！？!?；;\r\n]+", str(source_text or ""))
        if len(re.sub(r"\s+", "", item)) >= 4
    ]
    concept_patterns = (
        ("照顾/抚养关系", r"照顾|抚养|守护|保护"),
        ("师徒关系", r"收.{0,8}为徒|拜师|师父|老师|弟子|教.{0,6}(?:学|练|医|武)"),
        ("医术", r"学医|医术|医药|药理|药性|看病|治病"),
        ("用毒", r"用毒|毒术|下毒|中毒|服毒"),
    )
    generic_grams = {"一个", "他们", "开始", "来到", "以后", "已经", "自己", "事情", "范闲"}
    for clause in clauses:
        normalized_clause = re.sub(
            r"[^0-9a-zA-Z\u4e00-\u9fff]+",
            "",
            clause,
        ).replace("儋州", "澹州")
        shared = {
            normalized_clause[index:index + width]
            for width in (4, 3, 2)
            for index in range(max(0, len(normalized_clause) - width + 1))
            if normalized_clause[index:index + width] in target
            and normalized_clause[index:index + width] not in generic_grams
        }
        distinct: list[str] = []
        for gram in sorted(shared, key=lambda item: (-len(item), normalized_clause.find(item))):
            if any(gram in existing or existing in gram for existing in distinct):
                continue
            distinct.append(gram)
            if len(distinct) >= 4:
                break
        concept_labels = [
            label
            for label, pattern in concept_patterns
            if re.search(pattern, clause) and re.search(pattern, synopsis)
        ]
        if len(distinct) < 2 and not concept_labels:
            continue
        labels = list(dict.fromkeys([*distinct, *concept_labels]))[:5]
        clue = f"原稿“{_segment_text(clause, max_chars=100)}”与第{episode}集简介中的{'、'.join(labels)}相符"
        if clue not in clues:
            clues.append(clue)
        if len(clues) >= 6:
            break
    return clues


def _source_episode_story_beats(source_text: str, clues: list[str]) -> list[str]:
    clue_phrases = [
        match.group(1)
        for item in clues
        if (match := re.search(r"原稿“([^”]+)”", item))
    ]
    beats: list[str] = []
    clean_lines = [
        re.sub(r"^\s*\[[^\]\r\n]{1,16}\]\s*", "", line).strip()
        for line in str(source_text or "").splitlines()
    ]
    for index, line in enumerate(clean_lines):
        if not line or not any(phrase in line or line in phrase for phrase in clue_phrases):
            continue
        beat = _segment_text("，".join(item for item in clean_lines[index:index + 3] if item), max_chars=180)
        if beat and beat not in beats:
            beats.append(beat)
        if len(beats) >= 10:
            break
    if len(beats) < 2:
        for clue in clue_phrases:
            beat = _segment_text(clue, max_chars=180)
            if beat and beat not in beats:
                beats.append(beat)
    return beats[:10]


def _deterministic_public_tv_episode_scope(
    title: str,
    source_text: str,
    evidence: dict[str, Any],
    identity: dict[str, Any],
) -> dict[str, Any]:
    synopsis_candidates: dict[int, str] = {}
    synopsis_urls: dict[int, str] = {}
    for document in evidence.get("page_documents") or []:
        if not isinstance(document, dict):
            continue
        for episode, synopsis in _public_page_episode_synopses(document.get("text") or "").items():
            current = synopsis_candidates.get(episode, "")
            if len(re.sub(r"\s+", "", synopsis)) > len(re.sub(r"\s+", "", current)):
                synopsis_candidates[episode] = synopsis
                synopsis_urls[episode] = str(document.get("url") or "")
    scores = _episode_synopsis_idf_scores(source_text, synopsis_candidates)
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    if len(ranked) < 2:
        return {}
    top_episode, top_score = ranked[0]
    second_score = ranked[1][1]
    score_ratio = top_score / max(second_score, 0.0001)
    if top_score < 1.2 or score_ratio < 1.18:
        return {}

    selected = [top_episode]
    for adjacent in (top_episode - 1, top_episode + 1):
        adjacent_score = scores.get(adjacent, 0.0)
        if adjacent in synopsis_candidates and adjacent_score >= top_score * 0.82:
            selected.append(adjacent)
    episode_start, episode_end = min(selected), max(selected)
    if episode_end - episode_start > 2:
        return {}
    if any(episode not in synopsis_candidates for episode in range(episode_start, episode_end + 1)):
        return {}

    verification_queries = [
        f"{title} 第{episode}集 分集剧情"
        for episode in range(episode_start, episode_end + 1)
    ]
    structured_episode_urls = dict(evidence.get("structured_episode_urls") or {})
    structured_series_url = str(evidence.get("structured_series_url") or "")
    if evidence.get("structured_exact_identity") and all(
        structured_episode_urls.get(episode)
        for episode in range(episode_start, episode_end + 1)
    ):
        verified_episodes = set(range(episode_start, episode_end + 1))
        verification_results = [{
            "title": f"{title}电视剧身份资料",
            "snippet": f"电视剧《{title}》的独立资料页",
            "url": structured_series_url,
        }] if structured_series_url else []
    else:
        with ThreadPoolExecutor(max_workers=len(verification_queries), thread_name_prefix="tv-episode-verify") as executor:
            verification_groups = list(executor.map(lambda query: _search_public_story_results(query, title), verification_queries))
        verification_results = [item for group in verification_groups for item in group]
        verified_episodes = {
            episode
            for episode in range(episode_start, episode_end + 1)
            if any(re.search(rf"第\s*{episode}\s*(?:集|回)", f"{item.get('title')} {item.get('snippet')}") for item in verification_results)
        }
    if verified_episodes != set(range(episode_start, episode_end + 1)):
        return {}

    primary_synopsis = synopsis_candidates[top_episode]
    matched_clues = _matching_episode_clues(source_text, primary_synopsis, top_episode)
    if len(matched_clues) < 2:
        return {}
    story_beats = _source_episode_story_beats(source_text, matched_clues)
    if len(story_beats) < 2:
        return {}
    start_anchor, end_anchor = _source_boundary_anchors(source_text)
    if not start_anchor or not end_anchor:
        return {}

    sources: list[dict[str, str]] = []
    for episode in range(episode_start, episode_end + 1):
        synopsis_url = synopsis_urls.get(episode, "")
        if synopsis_url:
            sources.append({
                "type": "公开分集剧情页",
                "title": f"{title}第{episode}集剧情简介",
                "url": synopsis_url,
            })
    for item in verification_results:
        source = {
            "type": "公开集数交叉验证",
            "title": str(item.get("title") or title)[:160],
            "url": str(item.get("url") or "")[:1200],
        }
        if source["url"] and source not in sources:
            sources.append(source)
        if len(sources) >= 12:
            break
    if len({item.get("url") for item in sources if item.get("url")}) < 2:
        return {}

    confidence = 92 if score_ratio >= 1.35 else 82
    adjacent_synopsis = synopsis_candidates.get(episode_end + 1, "")
    forbidden = [
        f"第{episode_end + 1}集：{_segment_text(adjacent_synopsis, max_chars=240)}"
    ] if adjacent_synopsis else []
    return {
        "series_title": title,
        "media_type": "tv_series",
        "identity_confidence": max(confidence, _confidence_percent(identity.get("confidence"))),
        "episode_confidence": confidence,
        "episode_start": episode_start,
        "episode_end": episode_end,
        "episode_synopses": [
            {"episode": episode, "synopsis": _segment_text(synopsis_candidates[episode], max_chars=1800)}
            for episode in range(episode_start, episode_end + 1)
        ],
        "main_start_anchor": start_anchor,
        "main_end_anchor": end_anchor,
        "matched_source_clues": matched_clues,
        "episode_story_beats": story_beats,
        "forbidden_adjacent_beats": forbidden,
        "reason": f"公开分集目录的第{top_episode}集匹配分最高，且另有视频/分集页面交叉确认。",
        "sources": sources,
        "search_queries": [*(evidence.get("queries") or []), *verification_queries],
        "score_ratio": round(score_ratio, 3),
    }


def _public_tv_episode_web_search(
    host: Any,
    title_hint: str,
    source_text: str,
    identity: dict[str, Any],
    *,
    allow_ai_parser: bool = True,
) -> dict[str, Any]:
    title_hint = _credible_title(title_hint)
    if not title_hint:
        return {"error": "未识别到可靠剧名，跳过公开分集目录直查，改用原稿剧情线索联网反查"}
    structured_tvmaze_scope = _structured_public_tvmaze_episode_scope(
        title_hint,
        source_text,
        identity,
    )
    if structured_tvmaze_scope:
        sources = [
            item for item in structured_tvmaze_scope.pop("sources", []) if isinstance(item, dict)
        ]
        search_queries = list(structured_tvmaze_scope.pop("search_queries", []) or [])
        return {
            "text": json.dumps(structured_tvmaze_scope, ensure_ascii=False),
            "sources": sources[:12],
            "model": "deterministic_public_tvmaze_episode_matcher",
            "tool_used": False,
            "public_search_used": True,
            "deterministic_evidence_match": True,
            "search_queries": search_queries[:6],
        }
    evidence = _collect_public_tv_episode_evidence(title_hint, source_text)
    evidence_text = str(evidence.get("text") or "").strip()
    sources = [item for item in evidence.get("sources") or [] if isinstance(item, dict)]
    if not evidence_text or not sources:
        return {"error": "公开网页没有返回可核验的分集资料"}
    deterministic_scope = _deterministic_public_tv_episode_scope(
        title_hint,
        source_text,
        evidence,
        identity,
    )
    if deterministic_scope:
        deterministic_sources = [
            item for item in deterministic_scope.pop("sources", []) if isinstance(item, dict)
        ]
        search_queries = list(deterministic_scope.pop("search_queries", []) or [])
        return {
            "text": json.dumps(deterministic_scope, ensure_ascii=False),
            "sources": deterministic_sources[:12],
            "model": "deterministic_public_evidence_matcher",
            "tool_used": False,
            "public_search_used": True,
            "deterministic_evidence_match": True,
            "search_queries": search_queries[:6],
        }
    if not allow_ai_parser:
        return {"error": "公开分集资料未能确定性核验，本次不调用官网聚合解析模型"}
    episode_hint = str(identity.get("episode_label") or "").strip()
    prompt = f"""你是影视分集证据解析器。下面的资料已由软件从公开搜索结果和原始网页实时取得。
只能使用 <public_evidence> 内明确出现的事实，不得使用训练记忆，不得补写网页未支持的集数或剧情。

任务：
1. 核实作品确实是电视剧《{title_hint}》，并判断 <tv_script> 主体对应第几集到第几集。
2. episode_synopses 必须按集分别概括公开网页中的该集剧情；不得复制全剧简介，不得把第 48 集内容写进第 47 集。
3. matched_source_clues 至少给出两条“原稿事件—网页分集事件”的对应关系。
4. episode_story_beats 只列原稿实际覆盖、且公开资料能支持的连续事件。
5. 如果证据不足、页面互相冲突或缺少任意一集简介，就把 episode_confidence 设为 64 以下，并把 episode_start、episode_end 设为 null。

本地已有集数线索：{episode_hint or '无，只能由网页证据判断'}

只返回合法 JSON：
{{
  "series_title": "准确剧名或空字符串",
  "media_type": "tv_series",
  "identity_confidence": 0,
  "episode_confidence": 0,
  "episode_start": null,
  "episode_end": null,
  "episode_synopses": [{{"episode": 1, "synopsis": "这一集的独立剧情简介"}}],
  "main_start_anchor": "原稿主体开始事件或空字符串",
  "main_end_anchor": "原稿主体结束事件或空字符串",
  "matched_source_clues": [],
  "episode_story_beats": [],
  "forbidden_adjacent_beats": [],
  "reason": "一句话说明定位依据"
}}

<tv_script>
{_clean_text(source_text, max_chars=14000)}
</tv_script>

<public_evidence>
{evidence_text}
</public_evidence>"""
    parser_messages = [
        {"role": "system", "content": "你只做网页证据解析，只返回合法 JSON。"},
        {"role": "user", "content": prompt},
    ]
    try:
        api = _story_research_api(host, "chat")
        _, provider = api.get_provider(OFFICIAL_SEARCH_PROVIDER_KEY)
        models = _official_search_models(provider)[:_OFFICIAL_SEARCH_MAX_MODELS]
        if not models:
            return {"error": "自定义兼容服务 没有可用的剧情解析模型"}
        task_kind = "story_research_tv_public_evidence_plan"
        last_error = ""
        text = ""
        model = ""
        for candidate_model in models:
            try:
                output_length_contract, output_max_tokens = _story_research_output_plan(
                    _tv_episode_scope_output_shape(source_text, identity),
                    model=candidate_model,
                    provider=provider,
                    task_kind=task_kind,
                    source="story_research_tv_public_evidence_json",
                )
                response = api.chat(
                    parser_messages,
                    provider_key=OFFICIAL_SEARCH_PROVIDER_KEY,
                    model=candidate_model,
                    temperature=0,
                    max_tokens=output_max_tokens,
                    _gateway_task_kind=task_kind,
                    output_length_contract=output_length_contract,
                    _request_timeout=_story_research_request_timeout(
                        parser_messages,
                        task_kind=task_kind,
                        max_tokens=output_max_tokens,
                    ),
                )
                candidate_text = _clean_text(api.extract_text(response), max_chars=14000)
                if _extract_json_object(candidate_text):
                    text = candidate_text
                    model = candidate_model
                    break
                last_error = f"模型 {candidate_model} 没有返回合法 JSON"
            except Exception as error:
                last_error = f"模型 {candidate_model} 解析失败：{str(error)[:120]}"
        if not text:
            return {"error": last_error or "公开分集资料解析没有返回合法 JSON"}
    except StoryResearchConfigurationError as error:
        return {
            "error": str(error),
            "error_code": "story_research_config_unavailable",
        }
    except Exception as error:
        return {
            "error": f"公开分集资料解析失败：{redact_ai_secret(str(error))[:160]}",
            "error_code": "story_research_public_episode_parse_failed",
        }
    return {
        "text": text,
        "sources": sources[:12],
        "model": model,
        "tool_used": False,
        "public_search_used": True,
        "search_queries": evidence.get("queries") or [],
    }


def _episode_number(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        text = str(value or "")
        match = re.search(r"(?<!\d)(\d{1,3})(?!\d)", text)
        if match:
            number = int(match.group(1))
        else:
            chinese_match = re.search(r"[零〇一二两三四五六七八九十百]{1,5}", text)
            chinese = chinese_match.group(0) if chinese_match else ""
            digits = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
            if "百" in chinese:
                left, right = chinese.split("百", 1)
                number = digits.get(left[-1:] or "一", 1) * 100
                chinese = right
            else:
                number = 0
            if "十" in chinese:
                left, right = chinese.split("十", 1)
                number += digits.get(left[-1:] or "一", 1) * 10
                number += digits.get(right[-1:], 0)
            elif chinese:
                number += digits.get(chinese[-1:], 0)
    return number if 1 <= number <= 999 else None


def _episode_synopsis_list(
    value: Any,
    *,
    episode_start: int | None,
    episode_end: int | None,
) -> list[dict[str, Any]]:
    if not isinstance(value, list) or episode_start is None or episode_end is None:
        return []
    collected: dict[int, str] = {}
    for item in value:
        if not isinstance(item, dict):
            continue
        episode = _episode_number(item.get("episode"))
        synopsis = _segment_text(item.get("synopsis"), max_chars=1800)
        if episode is None or not synopsis or not episode_start <= episode <= episode_end:
            continue
        collected.setdefault(episode, synopsis)
    return [
        {"episode": episode, "synopsis": collected[episode]}
        for episode in sorted(collected)
    ]


def _tv_episode_cache_key(
    title: str,
    source_text: str,
    scope: str,
    identity: dict[str, Any],
) -> str:
    normalized_source = re.sub(r"\s+", "", str(source_text or ""))
    source_digest = hashlib.sha256(normalized_source.encode("utf-8", errors="ignore")).hexdigest()[:24]
    episode_start = _episode_number(identity.get("episode_start")) or _episode_number(identity.get("episode"))
    episode_end = _episode_number(identity.get("episode_end")) or episode_start
    if episode_start is not None and episode_end is not None:
        episode_key = f"{min(episode_start, episode_end)}-{max(episode_start, episode_end)}"
    else:
        episode_key = str(identity.get("episode_label") or "unlocated").strip().lower()
    normalized_title = re.sub(r"\s+", "", str(title or "")).lower()
    return f"v{_STORY_RESEARCH_CACHE_SCHEMA_VERSION}:tv_episode:{str(scope or '').strip().lower()}:{normalized_title}:{episode_key}:{source_digest}"


def _official_tv_episode_web_search(
    host: Any,
    title_hint: str,
    source_text: str,
    identity: dict[str, Any],
) -> dict[str, Any]:
    excerpt = _clean_text(source_text, max_chars=14000)
    if not excerpt:
        return {"error": "电视剧原稿为空"}
    episode_hint = str(identity.get("episode_label") or "").strip()
    hint = f"用户提供的剧名候选是《{title_hint}》" if title_hint else "用户未提供可靠剧名"
    if episode_hint:
        hint += f"，本地集数线索是{episode_hint}，但剧名和集数都必须经网页剧情核实"
    else:
        hint += "，必须用原稿中的人物、对白含义和连续事件反查准确剧名与集数范围"
    prompt = f"""你必须实际执行联网搜索，定位一篇电视剧解说原稿对应原剧第几集到第几集。
{hint}。

硬步骤：
1. 先确认作品类型确实是电视剧或连续短剧；不得把同名电影、人物传记、历史事件百科或全剧简介当作分集资料。
2. 从原稿提取至少三类辨识线索：人物组合、地点、可搜索的对白含义、连续动作、道具或反转；用这些线索查询逐集剧情、分集梗概、字幕或可靠剧集页面。
3. 返回原稿主体开始事件落在哪一集、主体结束事件落在哪一集。跨集时必须返回 episode_start 与 episode_end；只覆盖一集时两者相同。
4. episode_synopses 必须为 episode_start 到 episode_end 的每一集分别提供一条该集剧情简介；跨两集就返回两条，严禁用同一段全剧简介重复填充。
5. episode_story_beats 只能写 episode_start 到 episode_end 内、且与原稿主体连续对应的事实。不得混入前一集回顾、下一集预告、全剧结局或其他集剧情。
6. matched_source_clues 必须列出原稿线索与网页分集资料的具体对应关系，不能只写片名相同。
7. 无法可靠定位集数或缺少任意一集的独立简介时，episode_confidence 必须低于 65，episode_start/episode_end 返回 null；不得凭训练记忆猜集数。

只返回合法 JSON，不要 Markdown、不要额外说明：
{{
  "series_title": "准确剧名或空字符串",
  "media_type": "tv_series",
  "identity_confidence": 0,
  "episode_confidence": 0,
  "episode_start": null,
  "episode_end": null,
  "episode_synopses": [
    {{"episode": 1, "synopsis": "只概括这一集的主要剧情，不得写全剧简介或相邻集剧情"}}
  ],
  "main_start_anchor": "原稿主体在对应集数中的开始事件或空字符串",
  "main_end_anchor": "原稿主体在对应集数中的结束事件或空字符串",
  "matched_source_clues": [],
  "episode_story_beats": [],
  "forbidden_adjacent_beats": [],
  "reason": "一句话说明集数定位依据"
}}

<tv_script>
{excerpt}
</tv_script>"""
    return _official_responses_web_search(
        host,
        prompt,
        title=title_hint or "电视剧分集定位",
        output_shape=_tv_episode_scope_output_shape(source_text, identity),
        task_kind="story_research_tv_episode_plan",
    )


def _normalize_tv_episode_scope(
    raw_scope: dict[str, Any],
    *,
    title_hint: str,
    identity: dict[str, Any],
    source_text: str,
) -> dict[str, Any]:
    title = _credible_title(raw_scope.get("series_title")) or _credible_title(title_hint)
    media_type = str(raw_scope.get("media_type") or identity.get("media_type") or "").strip().lower()
    identity_confidence = _confidence_percent(raw_scope.get("identity_confidence"))
    episode_confidence = _confidence_percent(raw_scope.get("episode_confidence"))
    episode_start = _episode_number(raw_scope.get("episode_start"))
    episode_end = _episode_number(raw_scope.get("episode_end"))
    if episode_start is not None and episode_end is None:
        episode_end = episode_start
    if episode_start is not None and episode_end is not None and episode_end < episode_start:
        episode_start = episode_end = None
    episode_synopses = _episode_synopsis_list(
        raw_scope.get("episode_synopses"),
        episode_start=episode_start,
        episode_end=episode_end,
    )
    expected_episodes = (
        set(range(episode_start, episode_end + 1))
        if episode_start is not None
        and episode_end is not None
        and 0 <= episode_end - episode_start <= 7
        else set()
    )
    synopsis_episodes = {int(item["episode"]) for item in episode_synopses}
    start_anchor = _segment_text(raw_scope.get("main_start_anchor"), max_chars=260)
    end_anchor = _segment_text(raw_scope.get("main_end_anchor"), max_chars=260)
    matched_clues = _segment_list(raw_scope.get("matched_source_clues"), max_items=10, max_chars=260)
    story_beats = _segment_list(raw_scope.get("episode_story_beats"), max_items=28, max_chars=260)
    forbidden_beats = _segment_list(raw_scope.get("forbidden_adjacent_beats"), max_items=10, max_chars=260)
    evidence_for_relevance = "\n".join([*matched_clues, *story_beats, start_anchor, end_anchor])
    relevance = _story_evidence_relevance_score(source_text, evidence_for_relevance)
    located = bool(
        title
        and media_type in {"tv_series", "short_drama", "电视剧", "短剧"}
        and episode_start is not None
        and episode_end is not None
        and synopsis_episodes == expected_episodes
        and start_anchor
        and end_anchor
        and len(matched_clues) >= 2
        and len(story_beats) >= 2
        and identity_confidence >= 65
        and episode_confidence >= 65
        and relevance >= 0.10
    )
    return {
        "available": located,
        "title": title,
        "identity": identity,
        "media_type": "tv_series",
        "identity_confidence": identity_confidence,
        "episode_confidence": episode_confidence,
        "episode_start": episode_start if located else None,
        "episode_end": episode_end if located else None,
        "episode_label": (
            f"第{episode_start}集"
            if located and episode_start == episode_end
            else (f"第{episode_start}集至第{episode_end}集" if located else "")
        ),
        "episode_synopses": episode_synopses if located else [],
        "main_start_anchor": start_anchor if located else "",
        "main_end_anchor": end_anchor if located else "",
        "matched_source_clues": matched_clues if located else [],
        "episode_story_beats": story_beats if located else [],
        "forbidden_adjacent_beats": forbidden_beats if located else [],
        "research_relevance_score": relevance,
        "reason": _segment_text(raw_scope.get("reason"), max_chars=360),
    }


def _tv_episode_evidence_text(result: dict[str, Any]) -> str:
    if not result.get("available"):
        return ""
    lines = [
        "【已核验电视剧剧情资料】",
        "作品类型：电视剧",
        f"准确剧名：{result.get('title')}",
        f"对应集数：{result.get('episode_label')}",
        "分集剧情简介：",
    ]
    lines.extend(
        f"- 第{item.get('episode')}集：{item.get('synopsis')}"
        for item in result.get("episode_synopses") or []
    )
    lines.append("资料与视频片段的对应线索：")
    lines.extend(f"- {item}" for item in result.get("matched_source_clues") or [])
    lines.append("已核验剧情事件：")
    lines.extend(f"- {item}" for item in result.get("episode_story_beats") or [])
    return "\n".join(lines).strip()


def collect_tv_episode_research(
    host: Any,
    title: str,
    *,
    source_text: str,
    scope: str,
    identity: dict[str, Any],
    allow_official: bool = True,
) -> dict[str, Any]:
    """Locate a TV script by episode range; never expose whole-series summaries."""

    title = _credible_title(title)
    identity = dict(identity or {})
    if not title and _credible_title(identity.get("title")):
        title = _credible_title(identity.get("title"))
    if not title:
        identity["title"] = ""

    key = _tv_episode_cache_key(title, source_text, scope, identity)
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached and time.time() - cached[0] < _CACHE_TTL_SECONDS:
            result = dict(cached[1])
            result["cache_hit"] = True
            return _verified_story_research_result(result)

    public_result: dict[str, Any] = _public_tv_episode_web_search(
        host,
        title,
        source_text,
        identity,
        allow_ai_parser=allow_official,
    )

    lookup_result = public_result
    raw_scope = _extract_json_object(lookup_result.get("text"))
    episode_scope = _normalize_tv_episode_scope(
        raw_scope,
        title_hint=title,
        identity=identity,
        source_text=source_text,
    )
    sources = [item for item in lookup_result.get("sources") or [] if isinstance(item, dict)]
    available = bool(episode_scope.get("available") and sources)

    official_result: dict[str, Any] = {}
    if not available and allow_official:
        try:
            official_result = _official_tv_episode_web_search(host, title, source_text, identity)
        except Exception as error:
            official_result = {"error": f"自定义服务分集资料检索异常：{str(error)[:180]}"}
        lookup_result = official_result
        raw_scope = _extract_json_object(lookup_result.get("text"))
        episode_scope = _normalize_tv_episode_scope(
            raw_scope,
            title_hint=title,
            identity=identity,
            source_text=source_text,
        )
        sources = [item for item in lookup_result.get("sources") or [] if isinstance(item, dict)]
        available = bool(episode_scope.get("available") and sources)

    episode_scope["available"] = available
    evidence_text = _tv_episode_evidence_text(episode_scope)
    public_search_used = bool(available and lookup_result.get("public_search_used"))
    deterministic_evidence_match = bool(available and lookup_result.get("deterministic_evidence_match"))
    result = {
        **episode_scope,
        "external_available": available,
        "provider": (
            "public_tv_episode_web+deterministic_evidence_matcher"
            if deterministic_evidence_match
            else ("public_tv_episode_web+shuying_official_parser" if public_search_used
            else ("shuying_official_tv_episode_web" if available else "story_research_failed")
            )
        ),
        "research_text": evidence_text if available else "",
        "evidence_text": evidence_text,
        "sources": sources if available else [],
        "source_count": len(sources) if available else 0,
        "official_web_search_model": str(lookup_result.get("model") or ""),
        "official_web_search_used": bool(lookup_result.get("tool_used")),
        "official_web_search_error": str(official_result.get("error") or "")[:180],
        "public_episode_search_used": public_search_used,
        "deterministic_episode_evidence_match": deterministic_evidence_match,
        "public_episode_search_error": str(public_result.get("error") or "")[:180],
        "public_episode_search_queries": list(lookup_result.get("search_queries") or [])[:4],
        "scope": scope,
        "episode_scoped": True,
        "cache_hit": False,
    }
    if available:
        result = _verified_story_research_result(result)
        with _CACHE_LOCK:
            _CACHE[key] = (time.time(), dict(result))
        return result
    failure_reason = (
        str(official_result.get("error") or "").strip()
        or str(public_result.get("error") or "").strip()
        or str(episode_scope.get("reason") or "").strip()
        or "电视剧剧情资料未能确认准确剧名、集数范围和可核验分集来源。"
    )
    failure = _story_research_failure(
        str(
            official_result.get("error_code")
            or public_result.get("error_code")
            or "story_research_episode_unverified"
        ),
        failure_reason,
        title=episode_scope.get("title") or title,
        media_type="tv_series",
        provider="story_research_failed",
        scope=scope,
        episode_scoped=True,
        cache_hit=False,
    )
    failure.update(
        {
            "official_web_search_error": str(official_result.get("error") or "")[:180],
            "public_episode_search_error": str(public_result.get("error") or "")[:180],
        }
    )
    return failure


def _segment_cache_key(title: str, source_text: str, scope: str) -> str:
    normalized_source = re.sub(r"\s+", "", str(source_text or ""))
    source_digest = hashlib.sha256(normalized_source.encode("utf-8", errors="ignore")).hexdigest()[:24]
    return f"segment:{str(scope or '').strip().lower()}:{_cache_key(title)}:{source_digest}"


def _fetch_public_story_json(url: str, *, referer: str = "") -> Any:
    if not _public_story_url_allowed(url):
        return None
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ShuYingAI/0.0.9",
        "Accept-Language": "zh-CN,zh;q=0.9",
    }
    if referer:
        headers["Referer"] = referer
    for attempt in range(_PUBLIC_STORY_GET_ATTEMPTS):
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=_PUBLIC_STORY_PAGE_TIMEOUT_SECONDS) as response:
                final_url = str(response.geturl() or url)
                if not _public_story_url_allowed(final_url):
                    return None
                raw = response.read(900000)
                charset = str(response.headers.get_content_charset() or "")
            return json.loads(_decode_public_story_html(raw, charset))
        except Exception:
            pass
        if attempt + 1 < _PUBLIC_STORY_GET_ATTEMPTS:
            time.sleep(_PUBLIC_STORY_GET_RETRY_DELAY_SECONDS)
    return None


def _structured_public_movie_evidence(title: str) -> dict[str, Any]:
    """Resolve exact movie records through public GET endpoints, without a search model."""

    credible_title = _credible_title(title)
    normalized_title = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", credible_title).lower()
    if not normalized_title:
        return {"results": [], "page_documents": []}
    encoded_title = urllib.parse.quote(credible_title)
    tvmao_query = f"https://www.tvmao.com/servlet/queryobject?type=all&term={encoded_title}"
    douban_query = f"https://movie.douban.com/j/subject_suggest?q={encoded_title}"

    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="movie-structured-query") as executor:
        tvmao_future = executor.submit(
            _fetch_public_story_json,
            tvmao_query,
            referer="https://www.tvmao.com/",
        )
        douban_future = executor.submit(
            _fetch_public_story_json,
            douban_query,
            referer="https://movie.douban.com/",
        )
        tvmao_payload = tvmao_future.result()
        douban_payload = douban_future.result()

    def exact_title(value: Any) -> bool:
        normalized = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", str(value or "")).lower()
        return bool(normalized and normalized == normalized_title)

    results: list[dict[str, str]] = []
    fetch_jobs: list[dict[str, Any]] = []
    for item in tvmao_payload if isinstance(tvmao_payload, list) else []:
        if not isinstance(item, dict) or item.get("typeId") != 51 or not exact_title(item.get("name")):
            continue
        path = str(item.get("url") or "")
        page_url = urllib.parse.urljoin("https://www.tvmao.com/", path)
        if not _public_story_url_allowed(page_url):
            continue
        year = str(item.get("year") or "").strip()
        actors = _segment_text(item.get("actors"), max_chars=100)
        results.append({
            "title": f"{credible_title}（{year or '年份待核验'}）电影剧情简介 - 电视猫",
            "snippet": f"电影《{credible_title}》，{year + '年，' if year else ''}主演：{actors}",
            "url": page_url,
        })
        fetch_jobs.append({"provider": "tvmao", "url": page_url})

    for item in douban_payload if isinstance(douban_payload, list) else []:
        if not isinstance(item, dict) or item.get("type") != "movie" or not exact_title(item.get("title")):
            continue
        # Douban's subject-suggest endpoint labels both films and TV series as
        # ``type=movie``.  Its ``episode`` field is the reliable discriminator.
        episode_count_match = re.search(r"\d{1,3}", str(item.get("episode") or ""))
        if episode_count_match and int(episode_count_match.group(0)) > 1:
            continue
        subject_id = re.sub(r"\D+", "", str(item.get("id") or ""))
        if not subject_id:
            continue
        subject_url = f"https://movie.douban.com/subject/{subject_id}/"
        api_url = f"https://m.douban.com/rexxar/api/v2/movie/{subject_id}"
        year = str(item.get("year") or "").strip()
        results.append({
            "title": f"{credible_title}（{year or '年份待核验'}）电影资料 - 豆瓣",
            "snippet": f"电影《{credible_title}》，{year + '年' if year else '年份待核验'}",
            "url": subject_url,
        })
        fetch_jobs.append({
            "provider": "douban",
            "url": api_url,
            "referer": f"https://m.douban.com/movie/subject/{subject_id}/",
        })

    def fetch_job(job: dict[str, Any]) -> dict[str, str]:
        url = str(job.get("url") or "")
        if job.get("provider") == "tvmao":
            return {"url": url, "text": _fetch_public_story_page(url)}
        payload = _fetch_public_story_json(url, referer=str(job.get("referer") or ""))
        if not isinstance(payload, dict) or not exact_title(payload.get("title")):
            return {"url": url, "text": ""}
        episode_count_match = re.search(
            r"\d{1,3}",
            str(payload.get("episodes_count") or payload.get("episode") or ""),
        )
        if episode_count_match and int(episode_count_match.group(0)) > 1:
            return {"url": url, "text": ""}
        intro = _segment_text(payload.get("intro"), max_chars=1800)
        year = str(payload.get("year") or "").strip()
        countries = " ".join(
            _segment_text(item, max_chars=40)
            for item in payload.get("countries") or []
            if _segment_text(item, max_chars=40)
        )
        directors = " ".join(
            _segment_text(item.get("name"), max_chars=40)
            for item in payload.get("directors") or []
            if isinstance(item, dict) and _segment_text(item.get("name"), max_chars=40)
        )
        if not intro or not year or not directors:
            return {"url": url, "text": ""}
        text = (
            f"{credible_title}\n{countries}\n{year}年\n电影\n导演: {directors}\n"
            f"剧情简介\n{intro}\n演员表"
        )
        return {"url": url, "text": text}

    page_documents: list[dict[str, str]] = []
    if fetch_jobs:
        with ThreadPoolExecutor(max_workers=min(4, len(fetch_jobs)), thread_name_prefix="movie-structured-page") as executor:
            page_documents = [
                item
                for item in executor.map(fetch_job, fetch_jobs)
                if item.get("text")
            ]
    return {
        "results": list({item["url"]: item for item in results}.values()),
        "page_documents": list({item["url"]: item for item in page_documents}.values()),
        "queries": [tvmao_query, douban_query],
    }


def _collect_public_movie_evidence(title: str) -> dict[str, Any]:
    credible_title = _credible_title(title)
    if not credible_title:
        return {"text": "", "sources": [], "queries": [], "page_documents": []}
    aliases = _research_title_aliases(credible_title, media_type="movie")
    structured = {"results": [], "page_documents": [], "queries": []}
    for alias in aliases:
        structured = _structured_public_movie_evidence(alias)
        if structured.get("page_documents") or structured.get("results"):
            break
    queries = []
    for query_title in (aliases[:3] or [credible_title]):
        queries.extend(
            [
                f"{query_title} 电影 剧情简介",
                f"{query_title} 电影 导演 上映",
                f"{query_title} film plot synopsis",
            ]
        )
    queries = list(dict.fromkeys(queries))[:8]
    results: list[dict[str, str]] = list(structured.get("results") or [])
    page_documents: list[dict[str, str]] = list(structured.get("page_documents") or [])
    if len({urllib.parse.urlsplit(item.get("url") or "").hostname for item in results}) < 2:
        with ThreadPoolExecutor(max_workers=len(queries), thread_name_prefix="movie-story-search") as executor:
            search_groups = list(executor.map(lambda query: _search_public_story_results(query, credible_title), queries))
    else:
        search_groups = []
    for group in search_groups:
        for item in group:
            if item not in results:
                results.append(item)

    def candidate_score(item: dict[str, str]) -> tuple[int, str]:
        label = f"{item.get('title')} {item.get('url')}".lower()
        score = 0
        if "剧情简介" in label or "剧情介绍" in label:
            score += 6
        if "tvmao.com/movie" in label:
            score += 8
        elif "movie.douban.com" in label:
            score += 7
        elif any(marker in label for marker in ("mtime.com", "cctv.com", "sina.com.cn")):
            score += 5
        elif "sohu.com" in label:
            score += 1
        return score, label

    candidates = [
        item["url"]
        for item in sorted(results, key=candidate_score, reverse=True)
        if _public_story_url_allowed(item.get("url"))
    ]
    candidates = list(dict.fromkeys(candidates))[:_PUBLIC_STORY_MAX_FETCHED_PAGES]
    existing_urls = {item.get("url") for item in page_documents}
    candidates = [url for url in candidates if url not in existing_urls]
    if candidates:
        with ThreadPoolExecutor(max_workers=len(candidates), thread_name_prefix="movie-story-page") as executor:
            page_texts = list(executor.map(_fetch_public_story_page, candidates))
        page_documents.extend([
            {"url": url, "text": page_text}
            for url, page_text in zip(candidates, page_texts)
            if page_text
        ])

    sources: list[dict[str, str]] = []
    snippets: list[str] = []
    for item in results[:_PUBLIC_STORY_MAX_SEARCH_RESULTS]:
        snippets.append(
            f"搜索结果标题：{item.get('title')}\n搜索摘要：{item.get('snippet')}\n来源：{item.get('url')}"
        )
        source = {
            "type": "公开电影网页",
            "title": str(item.get("title") or credible_title)[:160],
            "url": str(item.get("url") or "")[:1200],
        }
        if source["url"] and source not in sources:
            sources.append(source)
    pages = [f"原始电影页：{item['url']}\n{item['text'][:12000]}" for item in page_documents]
    return {
        "text": "\n\n".join([*snippets, *pages])[:26000].strip(),
        "sources": sources,
        "queries": [*(structured.get("queries") or []), *queries],
        "results": results,
        "page_documents": page_documents,
        "title_aliases": aliases,
    }


def _movie_page_identity_and_synopsis(title: str, page_text: str) -> dict[str, str]:
    text = str(page_text or "")
    if not text or re.sub(r"\s+", "", title) not in re.sub(r"\s+", "", text[:5000]):
        return {}
    marker_matches = list(re.finditer(r"剧情简介|故事简介|影片简介", text))
    candidates: list[str] = []
    for marker in marker_matches:
        tail = text[marker.end():marker.end() + 2600]
        stop_positions = [
            position for label in ("演员表", "相关推荐", "幕后", "角色介绍", "播出时间", "获奖")
            if (position := tail.find(label)) >= 0
        ]
        if stop_positions:
            tail = tail[:min(stop_positions)]
        candidate = _segment_text(tail, max_chars=1400)
        if 100 <= len(re.sub(r"\s+", "", candidate)) <= 1400:
            candidates.append(candidate)
    if not candidates:
        return {}
    synopsis = max(candidates, key=lambda item: len(re.sub(r"\s+", "", item)))
    year_match = re.search(r"(?<!\d)((?:19|20)\d{2})\s*年", text[:5000])
    region_match = re.search(r"中国内地|中国大陆|中国香港|中国台湾|美国|英国|法国|德国|日本|韩国|印度", text[:5000])
    director_match = re.search(r"导演\s*[:：]\s*([^|\n\r]{1,50})", text[:5000])
    year = year_match.group(1) if year_match else ""
    region = region_match.group(0) if region_match else ""
    director = _segment_text(director_match.group(1) if director_match else "", max_chars=50)
    if not year or not director:
        return {}
    version = f"{year}年{region}电影版，导演{director}".strip()
    return {"movie_version": version, "movie_synopsis": synopsis}


def _source_movie_story_beats(source_text: str) -> list[str]:
    lines = [
        re.sub(r"^\s*\[[^\]\r\n]{1,16}\]\s*", "", line).strip()
        for line in str(source_text or "").splitlines()
        if str(line or "").strip()
    ]
    if len(lines) == 1:
        sentence_lines = [
            item.strip()
            for item in re.split(r"(?<=[。！？!?；;])\s*", lines[0])
            if item.strip()
        ]
        if len(sentence_lines) >= 2:
            lines = sentence_lines
    beats: list[str] = []
    for index in range(0, len(lines), 2):
        beat = _segment_text(
            "，".join(item.rstrip("，。！？!?；; ") for item in lines[index:index + 2]),
            max_chars=240,
        )
        if beat and beat not in beats:
            beats.append(beat)
    return beats[:20]


def _deterministic_public_movie_scope(
    title: str,
    source_text: str,
    evidence: dict[str, Any],
) -> dict[str, Any]:
    candidates: list[dict[str, str]] = []
    for document in evidence.get("page_documents") or []:
        if not isinstance(document, dict):
            continue
        parsed = _movie_page_identity_and_synopsis(title, document.get("text") or "")
        if not parsed:
            continue
        parsed["url"] = str(document.get("url") or "")
        parsed["relevance"] = str(
            _story_evidence_relevance_score(source_text, parsed.get("movie_synopsis") or "")
        )
        candidates.append(parsed)
    if not candidates:
        return {}
    candidate = max(
        candidates,
        key=lambda item: (
            float(item.get("relevance") or 0),
            1 if "douban.com" in str(item.get("url") or "") else 0,
        ),
    )
    relevance = float(candidate.get("relevance") or 0)
    if relevance < 0.10:
        return {}

    supporting_sources: list[dict[str, str]] = []
    candidate_url = str(candidate.get("url") or "")
    if candidate_url:
        supporting_sources.append({
            "type": "公开电影剧情页",
            "title": f"{title}电影剧情简介",
            "url": candidate_url,
        })
    for item in evidence.get("results") or []:
        if not isinstance(item, dict):
            continue
        combined = f"{item.get('title')} {item.get('snippet')}"
        if title not in combined or "电影" not in combined:
            continue
        source = {
            "type": "公开电影身份交叉验证",
            "title": str(item.get("title") or title)[:160],
            "url": str(item.get("url") or "")[:1200],
        }
        if source["url"] and source not in supporting_sources:
            supporting_sources.append(source)
        if len(supporting_sources) >= 10:
            break
    if len({item.get("url") for item in supporting_sources if item.get("url")}) < 2:
        return {}

    start_anchor, end_anchor = _source_boundary_anchors(source_text)
    allowed_beats = _source_movie_story_beats(source_text)
    if not start_anchor or not end_anchor or len(allowed_beats) < 2:
        return {}
    matched_clues = [
        item.replace("第1集简介", "电影简介")
        for item in _matching_episode_clues(source_text, candidate.get("movie_synopsis") or "", 1)
    ]
    return {
        "movie_title": title,
        "media_type": "movie",
        "movie_version": candidate.get("movie_version") or "",
        "movie_synopsis": candidate.get("movie_synopsis") or "",
        "identity_confidence": 92,
        "segment_confidence": 86,
        "main_start_anchor": start_anchor,
        "main_end_anchor": end_anchor,
        "opening_hook": "",
        "recap": "",
        "ending_teaser": "",
        "matched_source_clues": matched_clues,
        "allowed_story_beats": allowed_beats,
        "forbidden_future_beats": [],
        "segment_is_full_movie": False,
        "reason": "电影剧情页与第二个电影资料来源共同确认版本和基础简介，原稿范围仍按上传内容收紧。",
        "sources": supporting_sources,
        "search_queries": evidence.get("queries") or [],
    }


def _public_movie_scope_web_search(host: Any, title_hint: str, source_text: str) -> dict[str, Any]:
    title_hint = _credible_title(title_hint)
    if not title_hint:
        return {"error": "未识别到可靠片名，跳过公开电影资料直查，改用原稿剧情线索联网反查"}
    evidence = _collect_public_movie_evidence(title_hint)
    if not evidence.get("text") or not evidence.get("sources"):
        return {"error": "公开网页没有返回可核验的电影资料"}
    scope = _deterministic_public_movie_scope(title_hint, source_text, evidence)
    if not scope:
        return {"error": "公开电影资料不足以同时确认版本、简介和原稿范围"}
    sources = [item for item in scope.pop("sources", []) if isinstance(item, dict)]
    queries = list(scope.pop("search_queries", []) or [])
    return {
        "text": json.dumps(scope, ensure_ascii=False),
        "sources": sources[:12],
        "model": "deterministic_public_evidence_matcher",
        "tool_used": False,
        "public_search_used": True,
        "deterministic_evidence_match": True,
        "search_queries": queries[:4],
    }


def _official_segment_web_search(
    host: Any,
    title_hint: str,
    source_text: str,
) -> dict[str, Any]:
    excerpt = _clean_text(source_text, max_chars=14000)
    if not excerpt:
        return {"error": "分集对标稿为空"}
    hint = f"用户提供的片名候选是《{title_hint}》，但仍须用剧情证据核实。" if title_hint else "用户没有提供可靠片名，必须从剧情线索反查作品。"
    prompt = f"""你必须先实际执行联网搜索，再定位一篇电影解说原稿在准确电影版本中的剧情范围。
{hint}

任务方法：
1. 先确认作品类型确实是电影；不得混入同名电视剧、短剧、续集、翻拍版或人物百科。
2. 从原稿中提取具有辨识度的人物、地点、对白含义、动作、道具和反转，并联网核实准确片名及版本。
3. 返回该准确电影版本的基础剧情简介，至少交代核心人物关系和整片主线；简介只用于作品核实，不得代替原稿范围定位。
4. 查询该电影版本的公开剧情时间线，把原稿主体事件按真实先后顺序与电影事件对齐；原稿覆盖整片时可以标记整片，覆盖局部时必须收紧到局部起止点。
5. 单独识别开头钩子、前情回顾、正文主体和尾部预告。开头提前展示的后段画面不能当作主体起点；前情回顾不能扩大正文范围；尾部预告不能当作已经发生的剧情。
6. main_start_anchor 与 main_end_anchor 必须描述可在电影剧情中定位的具体事件。没有可靠分钟数时不要编造时间码。
7. allowed_story_beats 只列从主体起点到主体终点之间、当前原稿实际覆盖的连续事件，按时间顺序排列。
8. forbidden_future_beats 只列紧接主体终点之后最容易被误补进来的后续事件，用于写作拦截；不要把这些事件混入 allowed_story_beats。
9. 如果无法可靠确认片名、电影版本、基础简介或起止点，confidence 必须如实降低，不得凭训练记忆强行补齐。

只返回下面结构的合法 JSON，不要 Markdown，不要额外说明：
{{
  "movie_title": "准确片名或空字符串",
  "media_type": "movie",
  "movie_version": "可区分该版本的年份、地区、导演或主演组合；无法确认则为空字符串",
  "movie_synopsis": "该准确版本的基础剧情简介，概括人物关系与整片主线，不展开逐场细节",
  "identity_confidence": 0,
  "segment_confidence": 0,
  "main_start_anchor": "正文主体开始事件或空字符串",
  "main_end_anchor": "正文主体结束事件或空字符串",
  "opening_hook": "开头钩子事件，没有则为空字符串",
  "recap": "前情回顾范围，没有则为空字符串",
  "ending_teaser": "集尾预告事件，没有则为空字符串",
  "matched_source_clues": [],
  "allowed_story_beats": [],
  "forbidden_future_beats": [],
  "segment_is_full_movie": false,
  "reason": "一句话说明匹配依据"
}}

<benchmark_script>
{excerpt}
</benchmark_script>"""
    return _official_responses_web_search(
        host,
        prompt,
        title=title_hint or "电影剧情范围定位",
        output_shape=_movie_segment_scope_output_shape(source_text),
        task_kind="story_research_movie_segment_plan",
    )


def _normalize_segment_scope(
    raw_scope: dict[str, Any],
    *,
    title_hint: str,
    identity: dict[str, Any],
    source_text: str,
) -> dict[str, Any]:
    model_title = _credible_title(raw_scope.get("movie_title"))
    title = model_title or _credible_title(title_hint)
    media_type = str(raw_scope.get("media_type") or "").strip().lower()
    movie_version = _segment_text(raw_scope.get("movie_version"), max_chars=180)
    movie_synopsis = _segment_text(raw_scope.get("movie_synopsis"), max_chars=900)
    identity_confidence = _confidence_percent(raw_scope.get("identity_confidence"))
    segment_confidence = _confidence_percent(raw_scope.get("segment_confidence"))
    start_anchor = _segment_text(raw_scope.get("main_start_anchor"), max_chars=260)
    end_anchor = _segment_text(raw_scope.get("main_end_anchor"), max_chars=260)
    allowed_beats = _segment_list(raw_scope.get("allowed_story_beats"), max_items=28, max_chars=260)
    forbidden_beats = _segment_list(raw_scope.get("forbidden_future_beats"), max_items=10, max_chars=260)
    matched_clues = _segment_list(raw_scope.get("matched_source_clues"), max_items=10, max_chars=260)
    relevance = _story_evidence_relevance_score(
        source_text,
        "\n".join([start_anchor, end_anchor, *matched_clues, *allowed_beats]),
    )
    located = bool(
        title
        and media_type in {"movie", "film", "feature_film", "电影"}
        and movie_version
        and movie_synopsis
        and start_anchor
        and end_anchor
        and len(allowed_beats) >= 2
        and identity_confidence >= 65
        and segment_confidence >= 65
        and relevance >= 0.10
    )
    return {
        "available": located,
        "title": title,
        "identity": identity,
        "media_type": "movie",
        "movie_version": movie_version if located else "",
        "movie_synopsis": movie_synopsis if located else "",
        "identity_confidence": identity_confidence,
        "segment_confidence": segment_confidence,
        "main_start_anchor": start_anchor,
        "main_end_anchor": end_anchor,
        "opening_hook": _segment_text(raw_scope.get("opening_hook"), max_chars=260),
        "recap": _segment_text(raw_scope.get("recap"), max_chars=260),
        "ending_teaser": _segment_text(raw_scope.get("ending_teaser"), max_chars=260),
        "allowed_story_beats": allowed_beats,
        "matched_source_clues": matched_clues,
        "forbidden_future_beats": forbidden_beats,
        "segment_is_full_movie": bool(raw_scope.get("segment_is_full_movie")) if located else False,
        "reason": _segment_text(raw_scope.get("reason"), max_chars=360),
        "research_relevance_score": relevance,
    }


def _segment_evidence_text(segment: dict[str, Any]) -> str:
    if not segment.get("available"):
        return ""
    lines = [
        "【已核验电影剧情资料】",
        "作品类型：电影",
        f"准确片名：{segment.get('title') or '未确认'}",
        f"准确版本：{segment.get('movie_version') or '未确认'}",
        f"电影剧情简介：{segment.get('movie_synopsis') or '未确认'}",
        f"视频片段对应剧情起点：{segment.get('main_start_anchor')}",
        f"视频片段对应剧情终点：{segment.get('main_end_anchor')}",
    ]
    matched_clues = segment.get("matched_source_clues") or []
    if matched_clues:
        lines.append("资料与视频片段的对应线索：")
        lines.extend(f"- {item}" for item in matched_clues)
    lines.append("已核验剧情事件：")
    lines.extend(f"- {item}" for item in segment.get("allowed_story_beats") or [])
    return "\n".join(lines).strip()


def collect_story_segment_research(
    host: Any,
    movie_name: str,
    *,
    source_text: str,
    scope: str,
    identity_hint: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Locate one creator-defined movie segment without exposing the full plot to the writer."""

    title_hint, detected_identity = detect_story_title(movie_name, source_text)
    identity = dict(identity_hint or detected_identity or {})
    title_hint = _credible_title(identity.get("title")) or title_hint
    if not title_hint:
        identity["title"] = ""
    key = _segment_cache_key(title_hint, source_text, scope)
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached and time.time() - cached[0] < _CACHE_TTL_SECONDS:
            result = dict(cached[1])
            result["cache_hit"] = True
            return _verified_story_research_result(result)

    try:
        public_result: dict[str, Any] = _public_movie_scope_web_search(host, title_hint, source_text)
    except Exception as error:
        public_result = {"error": f"公开电影资料检索异常：{str(error)[:180]}"}
    public_search_used = bool(public_result.get("public_search_used"))
    deterministic_evidence_match = bool(public_result.get("deterministic_evidence_match"))
    official_result: dict[str, Any] = {}
    lookup_result = public_result
    if not lookup_result.get("text"):
        try:
            official_result = _official_segment_web_search(host, title_hint, source_text)
        except Exception as error:
            official_result = {"error": f"自定义服务电影资料检索异常：{str(error)[:180]}"}
        lookup_result = official_result
    raw_scope = _extract_json_object(lookup_result.get("text"))
    segment = _normalize_segment_scope(
        raw_scope,
        title_hint=title_hint,
        identity=identity,
        source_text=source_text,
    )
    sources = [item for item in lookup_result.get("sources") or [] if isinstance(item, dict)]
    available = bool(segment.get("available") and sources)
    segment["available"] = available
    evidence_text = _segment_evidence_text(segment)
    result = {
        **segment,
        "external_available": available,
        "provider": (
            "public_movie_web+deterministic_evidence_matcher"
            if available and deterministic_evidence_match
            else ("shuying_official_movie_scope_web" if available else "story_research_failed")
        ),
        "research_text": evidence_text if available else "",
        "evidence_text": evidence_text,
        "sources": sources if available else [],
        "source_count": len(sources) if available else 0,
        "official_web_search_model": str(lookup_result.get("model") or ""),
        "official_web_search_used": bool(official_result.get("tool_used")),
        "official_web_search_error": str(official_result.get("error") or "")[:180],
        "public_movie_search_used": public_search_used,
        "deterministic_movie_evidence_match": deterministic_evidence_match,
        "public_movie_search_error": str(public_result.get("error") or "")[:180],
        "public_movie_search_queries": list(lookup_result.get("search_queries") or [])[:4],
        "scope": scope,
        "segment_mode": True,
        "movie_scope_scoped": True,
        "media_type": "movie",
        "cache_hit": False,
    }
    if segment.get("available"):
        result = _verified_story_research_result(result)
        with _CACHE_LOCK:
            _CACHE[key] = (time.time(), dict(result))
        return result
    failure_reason = (
        str(official_result.get("error") or "").strip()
        or str(public_result.get("error") or "").strip()
        or str(segment.get("reason") or "").strip()
        or "电影剧情资料未能确认准确版本、片段范围和可核验来源。"
    )
    failure = _story_research_failure(
        str(
            official_result.get("error_code")
            or public_result.get("error_code")
            or "story_research_movie_unverified"
        ),
        failure_reason,
        title=segment.get("title") or title_hint,
        media_type="movie",
        provider="story_research_failed",
        scope=scope,
        segment_mode=True,
        movie_scope_scoped=True,
        cache_hit=False,
    )
    failure.update(
        {
            "official_web_search_error": str(official_result.get("error") or "")[:180],
            "public_movie_search_error": str(public_result.get("error") or "")[:180],
        }
    )
    return failure


def _fetch_json_url(url: str, timeout: float = 4.0) -> dict[str, Any]:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ShuYingAI/0.0.7"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read(800000).decode("utf-8", errors="replace")
    payload = json.loads(raw)
    return payload if isinstance(payload, dict) else {}


def _wikipedia_research(title: str) -> dict[str, Any]:
    if not title:
        return {}
    url = (
        "https://zh.wikipedia.org/w/api.php?action=query&prop=extracts&explaintext=1&redirects=1"
        f"&format=json&titles={urllib.parse.quote(title)}"
    )
    try:
        payload = _fetch_json_url(url)
        pages = ((payload.get("query") or {}).get("pages") or {})
        page = next((item for item in pages.values() if isinstance(item, dict)), {})
        extract = _clean_text(page.get("extract"), max_chars=7000)
    except Exception:
        return {}
    if len(re.sub(r"\s+", "", extract)) < 100:
        return {}
    return {
        "text": extract,
        "sources": [{"type": "维基百科剧情资料", "title": str(page.get("title") or title), "url": url}],
    }


def _host_plot_research(host: Any, title: str) -> dict[str, Any]:
    parts: list[str] = []
    sources: list[dict[str, str]] = []
    normalized_query_title = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", str(title or "")).lower()
    fetcher_names = ("fetch_douban_movie_candidates", "fetch_maoyan_movie_candidates")

    def fetch_candidates(fetcher_name: str) -> tuple[str, list[Any]]:
        fetcher = getattr(host, fetcher_name, None)
        if not callable(fetcher):
            return fetcher_name, []
        try:
            candidates = fetcher(title, limit=5)
        except Exception:
            candidates = []
        return fetcher_name, list(candidates or [])

    # Independent providers should cost only the slower lookup's latency.
    with ThreadPoolExecutor(max_workers=len(fetcher_names), thread_name_prefix="story-provider") as executor:
        provider_results = list(executor.map(fetch_candidates, fetcher_names))

    for _fetcher_name, candidates in provider_results:
        for item in candidates or []:
            if not isinstance(item, dict):
                continue
            candidate_title = str(item.get("title") or "").strip()
            normalized_candidate_title = re.sub(
                r"[^0-9a-zA-Z\u4e00-\u9fff]+",
                "",
                candidate_title,
            ).lower()
            title_similarity = difflib.SequenceMatcher(
                None,
                normalized_query_title,
                normalized_candidate_title,
                autojunk=False,
            ).ratio()
            if normalized_query_title and (
                normalized_candidate_title != normalized_query_title
                and title_similarity < 0.78
            ):
                continue
            summary = _clean_text(item.get("summary"), max_chars=1800)
            if len(re.sub(r"\s+", "", summary)) < 70 or summary in parts:
                continue
            parts.append(summary)
            sources.append(
                {
                    "type": str(item.get("source") or "公开剧情资料"),
                    "title": candidate_title or title,
                    "url": str(item.get("url") or ""),
                }
            )
    return {"text": "\n\n".join(parts)[:7000], "sources": sources}


def _public_research(host: Any, title: str) -> dict[str, Any]:
    if not title:
        return {}
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="story-research") as executor:
        wiki_future = executor.submit(_wikipedia_research, title)
        host_future = executor.submit(_host_plot_research, host, title)
        wiki = wiki_future.result()
        host_result = host_future.result()
    parts = []
    sources = []
    for result in (wiki, host_result):
        text = str(result.get("text") or "").strip()
        if text and text not in parts:
            parts.append(text)
        for source in result.get("sources") or []:
            if source not in sources:
                sources.append(source)
    return {"text": "\n\n".join(parts)[:12000], "sources": sources}


def _cache_key(title: str) -> str:
    normalized = re.sub(r"\s+", "", str(title or "")).lower()
    return f"v{_STORY_RESEARCH_CACHE_SCHEMA_VERSION}:{normalized}" if normalized else ""


def collect_story_research(
    host: Any,
    movie_name: str,
    *,
    source_text: str = "",
    scope: str = "",
    segment_mode: bool = False,
    source_identity: dict[str, Any] | None = None,
    require_structured_synopsis: bool = False,
) -> dict[str, Any]:
    """Collect story evidence for writing.

    When ``require_structured_synopsis`` is enabled, an unknown media type is
    resolved against the movie and TV pipelines in parallel.  The caller then
    receives either a versioned movie synopsis or a complete episode-scoped TV
    synopsis pack; a loose whole-work search result is never treated as enough
    evidence to start writing.
    """

    detected_title, detected_identity = detect_story_title(movie_name, source_text)
    identity = dict(source_identity or detected_identity or {})
    episode_hint_start = episode_hint_end = None
    episode_hint_label = ""
    hint_candidates: list[tuple[int, int, str]] = []
    for episode_hint_source in (
        identity.get("episode_label"),
        identity.get("title"),
        movie_name,
    ):
        hinted_start, hinted_end, hinted_label = _title_episode_range_hint(
            episode_hint_source
        )
        if hinted_start is not None and hinted_end is not None:
            hint_candidates.append((hinted_start, hinted_end, hinted_label))
    if hint_candidates:
        episode_hint_start, episode_hint_end, episode_hint_label = hint_candidates[0]
        for hinted_start, hinted_end, hinted_label in hint_candidates[1:]:
            current_span = int(episode_hint_end or episode_hint_start) - int(episode_hint_start)
            candidate_span = hinted_end - hinted_start
            same_scope = (
                hinted_start == episode_hint_start
                or hinted_end == episode_hint_end
                or (
                    hinted_start <= episode_hint_start
                    and hinted_end >= int(episode_hint_end or episode_hint_start)
                )
            )
            if same_scope and candidate_span > current_span:
                episode_hint_start, episode_hint_end, episode_hint_label = hinted_start, hinted_end, hinted_label

    existing_episode_start = _episode_number(identity.get("episode_start"))
    existing_episode_end = _episode_number(identity.get("episode_end")) or existing_episode_start
    hinted_range_expands_existing = bool(
        episode_hint_start is not None
        and episode_hint_end is not None
        and existing_episode_start is not None
        and existing_episode_end is not None
        and episode_hint_start <= existing_episode_start
        and episode_hint_end >= existing_episode_end
        and episode_hint_end - episode_hint_start > existing_episode_end - existing_episode_start
    )
    if episode_hint_start is not None and (
        existing_episode_start is None or hinted_range_expands_existing
    ):
        identity["episode_start"] = episode_hint_start
        identity["episode"] = episode_hint_start
    existing_episode_start = _episode_number(identity.get("episode_start"))
    existing_episode_end = _episode_number(identity.get("episode_end")) or existing_episode_start
    hinted_range_expands_existing = bool(
        episode_hint_start is not None
        and episode_hint_end is not None
        and existing_episode_start is not None
        and existing_episode_end is not None
        and episode_hint_start <= existing_episode_start
        and episode_hint_end >= existing_episode_end
        and episode_hint_end - episode_hint_start > existing_episode_end - existing_episode_start
    )
    if episode_hint_end is not None and (
        existing_episode_end is None or hinted_range_expands_existing
    ):
        identity["episode_end"] = episode_hint_end
    if episode_hint_label and (
        not identity.get("episode_label")
        or (
            _episode_number(identity.get("episode_start")) == episode_hint_start
            and _episode_number(identity.get("episode_end")) == episode_hint_end
        )
    ):
        identity["episode_label"] = episode_hint_label
    title = _credible_title(identity.get("title")) or detected_title
    raw_lookup_title = _credible_title(movie_name)
    identity_title = _credible_title(identity.get("title"))
    if (
        episode_hint_start is not None
        and raw_lookup_title
        and (
            not identity_title
            or _title_looks_mojibake(identity_title)
            or _title_looks_mojibake(detected_title)
        )
    ):
        title = raw_lookup_title
        identity["title"] = raw_lookup_title
    media_type = str(identity.get("media_type") or "").strip().lower()
    if media_type in {"tv_series", "short_drama"}:
        return collect_tv_episode_research(
            host,
            title,
            source_text=source_text,
            scope=scope,
            identity=identity,
        )

    if media_type == "movie" and require_structured_synopsis and episode_hint_start is not None:
        # A trusted movie label can be wrong for uploaded files named like
        # ``...4集.mp4``.  Verify the explicit episode scope first and return as
        # soon as public episode evidence is available; do not wait for the
        # slower movie-version lookup to time out.
        tv_identity = {**identity, "media_type": "tv_series"}
        tv_result = collect_tv_episode_research(
            host,
            title,
            source_text=source_text,
            scope=scope,
            identity=tv_identity,
        )
        if tv_result.get("available"):
            tv_result["media_type_correction"] = "episode_hint_overrode_movie_label"
            return tv_result
        movie_identity = {**identity, "media_type": "movie"}
        movie_result = collect_story_segment_research(
            host,
            title,
            source_text=source_text,
            scope=scope,
            identity_hint=movie_identity,
        )

        movie_available = bool(movie_result.get("available"))
        if movie_available:
            return movie_result
        failure = _story_research_failure(
            "story_research_media_conflict_unverified",
            "片源身份同时带有电影标签和集数线索；电影版本与电视剧分集资料均未通过来源核验。",
            title=title,
            identity=identity,
            media_type="unknown_media",
            provider="story_research_failed",
            scope=scope,
            cache_hit=False,
        )
        failure.update({"movie_lookup": movie_result, "tv_lookup": tv_result})
        return failure

    if media_type == "movie":
        return collect_story_segment_research(
            host,
            title,
            source_text=source_text,
            scope=scope,
            identity_hint=identity,
        )

    if (
        not require_structured_synopsis
        and episode_hint_start is not None
        and title
        and source_text
    ):
        tv_probe_identity = {**identity, "media_type": "tv_series"}
        tv_probe = collect_tv_episode_research(
            host,
            title,
            source_text=source_text,
            scope=scope,
            identity=tv_probe_identity,
            allow_official=False,
        )
        if tv_probe.get("available"):
            tv_probe["media_type_probe"] = "episode_hint_public_only"
            return tv_probe

    if segment_mode and not require_structured_synopsis:
        return collect_story_segment_research(
            host,
            movie_name,
            source_text=source_text,
            scope=scope,
            identity_hint=identity,
        )

    if require_structured_synopsis:
        # Search is the only stage allowed to fan out.  The writing stage still
        # receives one verified evidence pack and produces one continuous body.
        tv_identity = {**identity, "media_type": "tv_series"}
        tv_result = collect_tv_episode_research(
            host,
            title,
            source_text=source_text,
            scope=scope,
            identity=tv_identity,
        )
        tv_available = bool(tv_result.get("available"))
        if tv_available:
            return tv_result
        movie_identity = {**identity, "media_type": "movie"}
        movie_result = collect_story_segment_research(
            host,
            title,
            source_text=source_text,
            scope=scope,
            identity_hint=movie_identity,
        )

        movie_available = bool(movie_result.get("available"))
        if movie_available:
            return movie_result

        unavailable_reason = (
            "自动识别出的作品名不可靠；已改用原稿人物、对白和连续事件联网反查，仍未取得可核验的电影版本或电视剧分集资料。"
            if not title
            else "外部剧情资料未通过核验；未能确认准确电影版本，也未能确认电视剧季数、涉及集数和对应逐集简介。"
        )
        failure_code = str(
            tv_result.get("error_code")
            or movie_result.get("error_code")
            or "story_research_structured_unverified"
        )
        failure = _story_research_failure(
            failure_code,
            unavailable_reason,
            title=title,
            identity=identity,
            media_type="unknown_media",
            provider="story_research_failed",
            scope=scope,
            cache_hit=False,
        )
        failure.update(
            {
                "unavailable_reason": unavailable_reason,
                "movie_lookup": movie_result,
                "tv_lookup": tv_result,
            }
        )
        return failure

    key = _cache_key(title)
    if key:
        with _CACHE_LOCK:
            cached = _CACHE.get(key)
            if cached and time.time() - cached[0] < _CACHE_TTL_SECONDS:
                result = dict(cached[1])
                result["cache_hit"] = True
                result["scope"] = scope
                return _verified_story_research_result(result)

    official_result: dict[str, Any] = {}
    public_result: dict[str, Any] = {}
    if title:
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="story-evidence") as executor:
            public_future = executor.submit(_public_research, host, title)
            official_future = executor.submit(_official_web_search, host, title)
            public_result = public_future.result()
            official_result = official_future.result()

    parts: list[str] = []
    sources: list[dict[str, Any]] = []
    providers: list[str] = []
    rejected_providers: list[str] = []
    relevance_scores: list[float] = []
    for provider_name, research_result in (("shuying_official_web", official_result), ("public_web", public_result)):
        current_text = str(research_result.get("text") or "").strip()
        relevance = _story_evidence_relevance_score(source_text, current_text) if source_text and current_text else 1.0
        if current_text:
            relevance_scores.append(relevance)
        if source_text and current_text and relevance < _MIN_STORY_EVIDENCE_RELEVANCE:
            rejected_providers.append(provider_name)
            continue
        if current_text and current_text not in parts:
            parts.append(current_text)
            providers.append(provider_name)
        for source in research_result.get("sources") or []:
            if isinstance(source, dict) and source not in sources:
                sources.append(source)
    # Keep enough verified context for writing while avoiding a research block
    # that is several times longer than the user's source script.
    research_text = "\n\n".join(parts)[:10000].strip()
    provider = "+".join(providers) if providers else "story_research_failed"
    evidence_text = f"【已核验剧情补充资料】\n{research_text}" if research_text else ""
    result = {
        "available": bool(research_text),
        "external_available": bool(research_text),
        "title": title,
        "identity": identity,
        "provider": provider,
        "research_text": research_text,
        "evidence_text": evidence_text,
        "sources": sources,
        "source_count": len(sources),
        "official_web_search_model": str(official_result.get("model") or ""),
        "official_web_search_used": bool(official_result.get("tool_used")),
        "official_web_search_error": str(official_result.get("error") or "")[:180],
        "research_relevance_score": round(max(relevance_scores or [0.0]), 4),
        "rejected_irrelevant_providers": rejected_providers,
        "scope": scope,
        "cache_hit": False,
    }
    if research_text and sources:
        result = _verified_story_research_result(result)
    else:
        failure_reason = (
            str(official_result.get("error") or "").strip()
            or "未取得同时包含剧情正文与可核验来源的补充资料。"
        )
        result = _story_research_failure(
            str(official_result.get("error_code") or "story_research_unverified"),
            failure_reason,
            title=title,
            identity=identity,
            media_type=str(identity.get("media_type") or "unknown_media"),
            provider="story_research_failed",
            scope=scope,
            cache_hit=False,
        )
        result.update(
            {
                "official_web_search_error": str(official_result.get("error") or "")[:180],
                "rejected_irrelevant_providers": rejected_providers,
            }
        )
    if key and result.get("available"):
        with _CACHE_LOCK:
            _CACHE[key] = (time.time(), dict(result))
    return result
