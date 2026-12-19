# -*- coding: utf-8 -*-
"""Automatic source identity cards for video copywriting.

This module is intentionally local and deterministic. It enriches prompts with
movie/series coordinates without adding any user-facing step.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


_PLACEHOLDER_TITLES = {
    "",
    "未填写",
    "电影名字",
    "电影名",
    "片名",
    "作品名",
    "[电影名字]",
    "[片名]",
    "未知",
}

_GENERIC_TITLE_WORDS = {
    "电影",
    "电视剧",
    "短剧",
    "影视",
    "解说",
    "影视解说",
    "电影解说",
    "电视剧解说",
    "短剧解说",
    "好剧推荐",
    "完整版",
    "全集",
    "合集",
    "片段",
    "素材",
    "视频",
    "文案",
    "任务",
    "教程",
    "补丁包",
    "软件",
    "录屏",
}

_NON_MEDIA_HINT_RE = re.compile(
    r"(教程|补丁包|安装|使用说明|操作指南|软件|录屏|会议|课程|直播回放|更新包|启动器|客户端)"
)
_MEDIA_HINT_RE = re.compile(r"(电影|影片|电视剧|剧集|连续剧|限定剧|迷你剧|短剧|影视|好剧|解说|series|episode|第[零〇一二两三四五六七八九十百千万\d]+集|S\d{1,2}E\d{1,3}|EP?\d{1,3})", re.I)
_TV_HINT_RE = re.compile(r"(电视剧|剧集|连续剧|限定剧|迷你剧|短剧|series|episode|第[零〇一二两三四五六七八九十百千万\d]+集|S\d{1,2}E\d{1,3}|EP?\d{1,3})", re.I)
_MOVIE_HINT_RE = re.compile(r"(电影|影片|院线|片名)", re.I)
_EPISODE_RANGE_RE = re.compile(
    r"(?<!\d)(?:第\s*)?(?P<start>\d{1,3})\s*(?:-|_|~|到|至)\s*(?:第\s*)?(?P<end>\d{1,3})(?:\s*[集话回])?(?!\d)"
)
_SOCIAL_VIDEO_FILENAME_RE = re.compile(
    r"^(?:shuying[_\s-]+)?(?:douyin|kuaishou|bilibili|xhs)[_\s-]+"
    r"(?:19|20)\d{6}[_\s-]+\d{6}[_\s-]+\d{1,3}[_\s-]+(?P<payload>.+)$",
    re.I,
)

_ZH_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}

_ZH_NUMBER_CHARS = "零〇一二两三四五六七八九十百千万"
_EPISODE_UNIT_CHARS = "集话回章期部段季"
_TITLE_EDGE_PUNCTUATION = "《》「」『』“”\"'[]【】()（）.,，。:：;；!！?？#"


def _normalized_title_probe(value: Any) -> str:
    text = re.sub(r"\s+", "", str(value or "")).strip()
    return text.strip(_TITLE_EDGE_PUNCTUATION)


def _looks_like_opaque_capture_title(value: Any) -> bool:
    text = _normalized_title_probe(value)
    return bool(
        re.fullmatch(r"\d{7,}", text)
        or re.fullmatch(r"QQ(?:19|20)\d{6}(?:[-_]?[0-2]\d[0-5]\d[0-5]\d)?", text, re.I)
    )


def _looks_like_episode_or_numeric_title(value: Any) -> bool:
    text = _normalized_title_probe(value)
    if not text:
        return False
    if _looks_like_opaque_capture_title(text):
        return True
    if re.fullmatch(r"\d{1,3}", text):
        return True
    if re.fullmatch(fr"[{_ZH_NUMBER_CHARS}]{{1,8}}", text):
        return True
    if re.fullmatch(fr"第?[{_ZH_NUMBER_CHARS}\d]{{1,8}}[{_EPISODE_UNIT_CHARS}]", text):
        return True
    if re.fullmatch(fr"第[{_ZH_NUMBER_CHARS}\d]{{1,8}}", text):
        return True
    if re.fullmatch(r"(?:S\d{1,2}E\d{1,3}|EP?\d{1,3}|E\d{1,3})", text, re.I):
        return True
    if re.fullmatch(r"[上下中前后](?:集|部|篇|段|半)?", text):
        return True
    return text in {"全集", "合集", "完整版", "片段", "正片", "上集", "下集", "中集"}


def is_video_copywriting_placeholder_title(value: Any) -> bool:
    title = re.sub(r"\s+", "", str(value or "")).strip()
    return title in _PLACEHOLDER_TITLES or _looks_like_episode_or_numeric_title(title)


def _parse_chinese_number(value: str) -> int | None:
    text = str(value or "").strip()
    if not text:
        return None
    if re.fullmatch(r"\d{1,4}", text):
        return int(text)
    total = 0
    section = 0
    number = 0
    unit_map = {"十": 10, "百": 100, "千": 1000}
    for char in text:
        if char in _ZH_DIGITS:
            number = _ZH_DIGITS[char]
        elif char in unit_map:
            section += (number or 1) * unit_map[char]
            number = 0
        elif char == "万":
            total += (section + number or 1) * 10000
            section = 0
            number = 0
        else:
            return None
    result = total + section + number
    return result or None


def _clean_title_candidate(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    text = Path(text).stem if re.search(r"\.(mp4|mov|mkv|avi|flv|wmv|m4v)$", text, re.I) else text
    if _looks_like_opaque_capture_title(text):
        return ""
    social_filename = _SOCIAL_VIDEO_FILENAME_RE.match(text)
    if social_filename:
        payload = str(social_filename.group("payload") or "").strip()
        quoted_payload_title = re.match(r"^[《「『]\s*([^》」』\n]{1,40})\s*[》」』]", payload)
        if not quoted_payload_title:
            return ""
        text = quoted_payload_title.group(1)
    timestamp_digits = re.sub(r"\D", "", text)
    if not re.search(r"[\u4e00-\u9fffA-Za-z]", text) and re.fullmatch(r"(?:19|20)\d{6,12}", timestamp_digits):
        return ""
    quoted_title = re.match(r"^[《「『]\s*([^》」』\n]{1,40})\s*[》」』]", text)
    if quoted_title:
        text = quoted_title.group(1)
    text = re.sub(_EPISODE_RANGE_RE.pattern + r"\s*$", "", text)
    text = text.replace("_", " ").replace("-", " ")
    text = re.sub(r"(?i)\b(shuying|douyin|kuaishou|bilibili|xhs)\b", " ", text)
    text = re.sub(r"\b20\d{6,12}\b|\b\d{8,14}\b|\btask\s*\d+\b", " ", text, flags=re.I)
    text = re.sub(r"#.*$", "", text)
    text = re.sub(r"(?:电视剧|电影|影视|短剧)?解说.*$", "", text)
    text = re.sub(r"(完整版|全集|合集|好剧推荐|因为一个片段看了整部剧).*$", "", text)
    text = re.sub(r"第\s*[零〇一二两三四五六七八九十百千万\d]{1,8}\s*[集话回].*$", "", text)
    text = re.sub(r"(?<!\d)[零〇一二两三四五六七八九十百千万\d]{1,8}\s*[集话回]\s*$", "", text)
    text = re.sub(r"\bS\d{1,2}E\d{1,3}\b|\bEP?\s*\d{1,3}\b.*$", "", text, flags=re.I)
    text = re.sub(r"\s+", "", text)
    text = text.strip(_TITLE_EDGE_PUNCTUATION)
    if not text or text in _GENERIC_TITLE_WORDS or text in _PLACEHOLDER_TITLES:
        return ""
    if re.search(r"(?:解说|精讲|解析|好剧推荐|精选计划|新星计划)$", text, re.I):
        return ""
    if _looks_like_episode_or_numeric_title(text):
        return ""
    if _NON_MEDIA_HINT_RE.search(text) and not _MEDIA_HINT_RE.search(text):
        return ""
    if len(text) > 30:
        return ""
    if len(text) < 2 and not re.search(r"[A-Za-z0-9]", text):
        return ""
    return text


def _add_title(candidates: dict[str, dict[str, Any]], value: Any, *, source: str, weight: float) -> None:
    title = _clean_title_candidate(value)
    if not title:
        return
    current = candidates.setdefault(title, {"score": 0.0, "sources": []})
    current["score"] = 1.0 - ((1.0 - float(current["score"])) * (1.0 - min(float(weight), 0.95)))
    if source and source not in current["sources"]:
        current["sources"].append(source)


def _extract_titles_from_text(text: str, *, source: str, base_weight: float) -> dict[str, dict[str, Any]]:
    candidates: dict[str, dict[str, Any]] = {}
    current = str(text or "")
    if not current.strip():
        return candidates
    current = current[:12000]
    for match in re.finditer(r"[《「『]([^》」』\n]{1,40})[》」』]", current):
        _add_title(candidates, match.group(1), source=source, weight=base_weight + 0.18)
    for match in re.finditer(r"(?:片名|电影名|剧名|电视剧名|作品名)\s*[:：]\s*([^\n，。；;|]{1,40})", current):
        _add_title(candidates, match.group(1), source=source, weight=base_weight + 0.16)
    media_title_re = re.compile(
        r"([\u4e00-\u9fffA-Za-z0-9·]{2,24})\s*(?:第\s*[零〇一二两三四五六七八九十百千万\d]{1,8}\s*[集话回]|S\d{1,2}E\d{1,3}|EP?\s*\d{1,3}|电视剧解说|电影解说|短剧解说|影视解说)",
        re.I,
    )
    for match in media_title_re.finditer(current):
        _add_title(candidates, match.group(1), source=source, weight=base_weight + 0.08)
    for match in re.finditer(r"#([\u4e00-\u9fffA-Za-z0-9·]{2,18})", current):
        tag = match.group(1)
        prefixed_title = re.sub(r"^(?:电视剧|电影|短剧)", "", tag)
        if tag not in _GENERIC_TITLE_WORDS and len(prefixed_title) <= 8:
            _add_title(candidates, prefixed_title, source=source, weight=base_weight - 0.08)
    return candidates


def _merge_candidates(target: dict[str, dict[str, Any]], source: dict[str, dict[str, Any]]) -> None:
    for title, payload in source.items():
        current = target.setdefault(title, {"score": 0.0, "sources": []})
        current["score"] = 1.0 - ((1.0 - float(current["score"])) * (1.0 - float(payload.get("score") or 0.0)))
        for item in payload.get("sources") or []:
            if item not in current["sources"]:
                current["sources"].append(item)


def _episode_from_text(text: str) -> tuple[int | None, int | None, list[str]]:
    season, episode_start, _episode_end, sources = _episode_range_from_text(text)
    return season, episode_start, sources


def _format_episode_range_label(episode_start: int | None, episode_end: int | None) -> str:
    if episode_start is None:
        return ""
    if episode_end is None or episode_end == episode_start:
        return f"第{episode_start}集"
    return f"第{episode_start}集至第{episode_end}集"


def _valid_episode_range(start: int | None, end: int | None) -> tuple[int | None, int | None]:
    if start is None:
        return None, None
    if end is None:
        end = start
    if start <= 0 or end <= 0:
        return None, None
    if end < start:
        start, end = end, start
    if start > 999 or end > 999 or end - start > 7:
        return None, None
    return start, end


def _episode_range_from_text(text: str) -> tuple[int | None, int | None, int | None, list[str]]:
    current = str(text or "")
    sources: list[str] = []
    season: int | None = None
    episode_start: int | None = None
    episode_end: int | None = None
    season_match = re.search(r"\bS(?P<season>\d{1,2})E(?P<episode>\d{1,3})\b", current, re.I)
    if season_match:
        season = int(season_match.group("season"))
        episode_start = int(season_match.group("episode"))
        episode_end = episode_start
        sources.append("SxxEyy 文件/证据标记")
    if episode_start is None:
        match = _EPISODE_RANGE_RE.search(current)
        if match:
            start, end = _valid_episode_range(int(match.group("start")), int(match.group("end")))
            if start is not None:
                episode_start = start
                episode_end = end
                sources.append("数字集数范围标记")
    if episode_start is None:
        match = re.search(r"第\s*(?P<episode>[零〇一二两三四五六七八九十百千万\d]{1,8})\s*[集话回]", current)
        if match:
            episode_start = _parse_chinese_number(match.group("episode"))
            episode_end = episode_start
            sources.append("第几集文字标记")
    if episode_start is None:
        match = re.search(r"\bEP?\s*0*(?P<episode>\d{1,3})\b", current, re.I)
        if match:
            episode_start = int(match.group("episode"))
            episode_end = episode_start
            sources.append("EP/E 文件标记")
    if episode_start is None:
        match = re.search(r"(?<!\d)(?P<episode>\d{1,3})\s*集(?!锦|合|短|解|片)", current)
        if match:
            episode_start = int(match.group("episode"))
            episode_end = episode_start
            sources.append("数字集数标记")
    episode_start, episode_end = _valid_episode_range(episode_start, episode_end)
    return season, episode_start, episode_end, sources


def _load_project_manifest(path: Any) -> dict[str, Any]:
    value = str(path or "").strip()
    if not value:
        return {}
    try:
        target = Path(value)
        if not target.exists() or not target.is_file():
            return {}
        return json.loads(target.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}


def _manifest_strings(manifest: dict[str, Any]) -> list[tuple[str, str]]:
    if not isinstance(manifest, dict):
        return []
    strings: list[tuple[str, str]] = []
    video = manifest.get("video") if isinstance(manifest.get("video"), dict) else {}
    for key in ("title", "movie_title", "series_title", "name", "source_path", "source_path_resolved"):
        value = video.get(key) if key in video else manifest.get(key)
        if value:
            strings.append((str(value), f"项目清单 {key}"))
    return strings


def _duration_from_manifest(manifest: dict[str, Any]) -> tuple[float | None, str]:
    video = manifest.get("video") if isinstance(manifest.get("video"), dict) else {}
    duration = video.get("duration") if isinstance(video, dict) else None
    duration_text = str(video.get("duration_text") or "").strip() if isinstance(video, dict) else ""
    try:
        duration_value = float(duration)
    except (TypeError, ValueError):
        duration_value = None
    return duration_value, duration_text


def _detect_media_type(text_blob: str, title: str, episode: int | None) -> str:
    text = str(text_blob or "")
    if _NON_MEDIA_HINT_RE.search(text) and not (_MEDIA_HINT_RE.search(text) or title or episode):
        return "non_media"
    if episode is not None or _TV_HINT_RE.search(text):
        return "tv_series"
    if _MOVIE_HINT_RE.search(text):
        return "movie"
    if title:
        return "unknown_media"
    return "unknown"


def _explicit_media_type(context: dict[str, Any]) -> str:
    """Read user-selected product coordinates before guessing from a title."""

    if bool(context.get("tv_ending") or context.get("tvEnding")):
        return "tv_series"
    if bool(context.get("supplement_ending") or context.get("supplementEnding")):
        return "movie"
    raw_values = [
        str(context.get(key) or "").strip()
        for key in (
            "media_type",
            "mediaType",
            "source_media_type",
            "sourceMediaType",
            "content_type",
            "contentType",
            "work_type",
            "workType",
        )
    ]
    normalized_values = {value.lower().replace("-", "_") for value in raw_values if value}
    if normalized_values & {"tv", "television", "series", "tv_series"}:
        return "tv_series"
    if normalized_values & {"movie", "film", "feature_film"}:
        return "movie"
    values = " ".join(raw_values)
    if re.search(r"电视剧|连续剧|剧集|tv_series|short_drama|短剧", values, re.I):
        return "short_drama" if re.search(r"short_drama|短剧", values, re.I) else "tv_series"
    if re.search(r"电影|影片|movie", values, re.I):
        return "movie"
    return ""


def _has_strong_tv_identity_evidence(text_blob: str, episode: int | None) -> bool:
    if episode is not None:
        return True
    text = str(text_blob or "")
    return bool(_TV_HINT_RE.search(text))


def _confidence_label(score: float) -> str:
    if score >= 0.78:
        return "高"
    if score >= 0.52:
        return "中"
    return "低"


def build_video_copywriting_source_identity(
    *,
    chat_context: dict[str, Any] | None = None,
    evidence_text: str = "",
    video_path: str = "",
    movie_name: str = "",
    project_manifest_path: str = "",
) -> dict[str, Any]:
    context = chat_context if isinstance(chat_context, dict) else {}
    manifest = context.get("project_manifest") if isinstance(context.get("project_manifest"), dict) else {}
    manifest_path = (
        project_manifest_path
        or context.get("project_manifest_path")
        or context.get("project_evidence_path")
        or context.get("project_manifest")
        or ""
    )
    if not manifest and not isinstance(manifest_path, dict):
        manifest = _load_project_manifest(manifest_path)
    elif isinstance(manifest_path, dict):
        manifest = manifest_path

    title_candidates: dict[str, dict[str, Any]] = {}
    # A non-placeholder value passed through ``movie_name`` is the coordinate
    # explicitly selected or entered for this task.  Evidence may confirm it,
    # but a recurring law, place or person name in the subtitles must never
    # replace it as the work title.
    explicit_title = (
        _clean_title_candidate(movie_name)
        if not is_video_copywriting_placeholder_title(movie_name)
        else ""
    )
    context_movie_name = movie_name or context.get("movie_name") or context.get("source_title") or ""
    if not is_video_copywriting_placeholder_title(context_movie_name):
        _add_title(title_candidates, context_movie_name, source="当前上下文片名", weight=0.88)

    texts_for_detection: list[str] = []
    for value, source in _manifest_strings(manifest):
        texts_for_detection.append(value)
        _merge_candidates(title_candidates, _extract_titles_from_text(value, source=source, base_weight=0.62))
    raw_video_path = video_path or context.get("video_path") or ""
    if raw_video_path:
        texts_for_detection.append(str(raw_video_path))
        _merge_candidates(title_candidates, _extract_titles_from_text(str(raw_video_path), source="视频文件名", base_weight=0.64))
    evidence = str(evidence_text or context.get("writing_evidence_reference") or context.get("recognized_text") or "")
    if evidence:
        texts_for_detection.append(evidence[:12000])
        _merge_candidates(title_candidates, _extract_titles_from_text(evidence, source="识别证据", base_weight=0.46))

    best_title = ""
    best_payload: dict[str, Any] = {"score": 0.0, "sources": []}
    if explicit_title:
        best_title = explicit_title
        best_payload = title_candidates.get(
            explicit_title,
            {"score": 0.88, "sources": ["当前上下文片名"]},
        )
    elif title_candidates:
        best_title, best_payload = max(
            title_candidates.items(),
            key=lambda item: (float(item[1].get("score") or 0.0), len(item[0])),
        )

    detection_text = "\n".join(texts_for_detection)
    season, episode, episode_end, episode_sources = _episode_range_from_text(detection_text)
    explicit_media_type = _explicit_media_type(context)
    detected_media_type = _detect_media_type(detection_text, best_title, episode)
    media_type = explicit_media_type or detected_media_type
    if (
        explicit_media_type == "movie"
        and not bool(context.get("supplement_ending") or context.get("supplementEnding"))
        and _has_strong_tv_identity_evidence(detection_text, episode)
    ):
        media_type = "tv_series"
    title_score = float(best_payload.get("score") or 0.0)
    episode_score = 0.18 if episode is not None else 0.0
    media_score = 0.12 if media_type in {"movie", "tv_series", "unknown_media"} else 0.0
    confidence = max(0.0, min(0.97, title_score + episode_score + media_score))
    if not best_title and media_type == "non_media":
        confidence = 0.7
    duration_seconds, duration_text = _duration_from_manifest(manifest)

    evidence_sources = list(best_payload.get("sources") or [])
    for item in episode_sources:
        if item not in evidence_sources:
            evidence_sources.append(item)
    if not evidence_sources and media_type == "non_media":
        evidence_sources.append("文件名/项目线索显示为非影视素材")

    return {
        "automation": True,
        "requires_user_input": False,
        "title": best_title,
        "media_type": media_type,
        "season": season,
        "episode": episode,
        "episode_label": _format_episode_range_label(episode, episode_end),
        "episode_start": episode,
        "episode_end": episode_end,
        "confidence": round(confidence, 3),
        "confidence_label": _confidence_label(confidence),
        "evidence_sources": evidence_sources[:6],
        "duration_seconds": duration_seconds,
        "duration_text": duration_text,
    }


def ensure_video_copywriting_source_identity(
    context: dict[str, Any] | None,
    *,
    evidence_text: str = "",
    video_path: str = "",
    movie_name: str = "",
    project_manifest_path: str = "",
) -> dict[str, Any]:
    target = context if isinstance(context, dict) else {}
    identity = target.get("source_identity")
    if not isinstance(identity, dict) or not identity:
        identity = build_video_copywriting_source_identity(
            chat_context=target,
            evidence_text=evidence_text,
            video_path=video_path,
            movie_name=movie_name or target.get("movie_name") or "",
            project_manifest_path=project_manifest_path,
        )
        target["source_identity"] = identity

    identity_title = str(identity.get("title") or "").strip()
    current_title = target.get("movie_name") or movie_name
    if is_video_copywriting_placeholder_title(current_title):
        target["movie_name"] = identity_title or ""
    return identity


def build_video_recognition_source_identity_response_format() -> dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "video_recognition_source_identity",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "identity_confirmed",
                    "title",
                    "media_type",
                    "episode_label",
                    "confidence",
                    "can_use_world_knowledge",
                    "evidence",
                    "reason",
                ],
                "properties": {
                    "identity_confirmed": {
                        "type": "boolean",
                        "description": "是否已准确确认片源身份；疑似、像某片、只来自文件名时必须为 false。",
                    },
                    "title": {
                        "type": "string",
                        "description": "准确片名。未确认时必须为空字符串。",
                    },
                    "media_type": {
                        "type": "string",
                        "description": "movie、tv_series、short_drama、non_media 或 unknown。",
                    },
                    "episode_label": {
                        "type": "string",
                        "description": "准确季集位置，例如 第12集 或 S01E12；未确认时为空字符串。",
                    },
                    "confidence": {
                        "type": "integer",
                        "minimum": 0,
                        "maximum": 100,
                        "description": "身份确认置信度整数。未确认时不要高于 64。",
                    },
                    "can_use_world_knowledge": {
                        "type": "boolean",
                        "description": "兼容字段，必须为 false；片名只用于触发后台可核验资料检索，模型记忆不是事实来源。",
                    },
                    "evidence": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "支撑准确确认的证据点，最多 5 条。不能只写文件名。",
                    },
                    "reason": {
                        "type": "string",
                        "description": "简短说明为什么确认或为什么不确认。",
                    },
                },
            },
        },
    }


def build_video_recognition_source_identity_confirmation_messages(
    *,
    user_text: str = "",
    chat_context: dict[str, Any] | None = None,
    evidence_text: str = "",
    local_identity: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    context = chat_context if isinstance(chat_context, dict) else {}
    local = local_identity if isinstance(local_identity, dict) else {}
    video_path = str(context.get("video_path") or "").strip()
    movie_name = str(context.get("movie_name") or "").strip()
    local_payload = {
        "candidate_title": str(local.get("title") or "").strip(),
        "candidate_media_type": str(local.get("media_type") or "unknown").strip(),
        "candidate_episode_label": str(local.get("episode_label") or "").strip(),
        "candidate_sources": local.get("evidence_sources") if isinstance(local.get("evidence_sources"), list) else [],
        "candidate_confidence_label": str(local.get("confidence_label") or "").strip(),
    }
    prompt = (
        "【任务】\n"
        "你只做片源身份准确确认，不写文案、不扩写剧情、不总结证据。\n"
        "目标是判断当前完整识别资料是否足以确认这段素材来自哪一部电影/电视剧/短剧，以及准确集数位置。\n\n"
        "【硬规则】\n"
        "1. 不能使用“疑似片名”。只有人物、事件、对白、地点/年代、集数标记等至少两类线索共同指向同一作品时，才允许 identity_confirmed=true。\n"
        "2. 文件名、用户随手写的标题、本地候选线索、平台话题或模型记忆，单独都不能作为准确片名。\n"
        "3. 无法准确确认时，title 必须是空字符串，identity_confirmed=false，can_use_world_knowledge=false，confidence 不高于 64。\n"
        "4. 准确确认后，片名只用于触发后台外部剧情资料检索；正文事实仍必须以完整识别资料为边界，模型记忆不是资料来源。\n"
        "5. 不要输出解释性段落，只返回符合 schema 的 JSON。\n\n"
        "【用户本次提示词】\n"
        f"{str(user_text or '').strip()}\n\n"
        "【文件与本地候选线索】\n"
        f"video_path: {video_path}\n"
        f"movie_name_field: {movie_name}\n"
        f"local_candidate_json: {json.dumps(local_payload, ensure_ascii=False)}\n\n"
        "【完整识别资料】\n"
        f"{str(evidence_text or '').strip()}"
    )
    return [
        {
            "role": "system",
            "content": (
                "你是影视片源身份确认模型。你的输出只服务后续首稿提示词，不参与正文补写。"
                "准确优先于完整；不确定就明确未确认。"
            ),
        },
        {"role": "user", "content": prompt},
    ]


def _extract_json_object(text: Any) -> dict[str, Any]:
    current = str(text or "").strip()
    if not current:
        return {}
    current = re.sub(r"^```(?:json)?\s*", "", current, flags=re.I).strip()
    current = re.sub(r"\s*```$", "", current).strip()
    try:
        payload = json.loads(current)
        return payload if isinstance(payload, dict) else {}
    except Exception:
        pass
    match = re.search(r"\{.*\}", current, flags=re.S)
    if not match:
        return {}
    try:
        payload = json.loads(match.group(0))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def parse_video_recognition_source_identity_confirmation_response(text: Any) -> dict[str, Any]:
    payload = _extract_json_object(text)
    if not payload:
        return {
            "model_checked": True,
            "identity_confirmed": False,
            "title": "",
            "media_type": "unknown",
            "episode_label": "",
            "confidence": 0.0,
            "confidence_label": "低",
            "can_use_world_knowledge": False,
            "evidence_sources": [],
            "reason": "模型未返回可解析的身份确认 JSON。",
            "source": "model_confirmation",
        }

    try:
        confidence_percent = int(float(payload.get("confidence") or 0))
    except (TypeError, ValueError):
        confidence_percent = 0
    confidence_percent = max(0, min(100, confidence_percent))
    confirmed = bool(payload.get("identity_confirmed"))
    title = _clean_title_candidate(payload.get("title")) if confirmed else ""
    if confirmed and (not title or confidence_percent < 65):
        confirmed = False
        title = ""
    media_type = str(payload.get("media_type") or "unknown").strip() or "unknown"
    if media_type not in {"movie", "tv_series", "short_drama", "non_media", "unknown_media", "unknown"}:
        media_type = "unknown"
    episode_label = str(payload.get("episode_label") or "").strip() if confirmed else ""
    evidence = payload.get("evidence") if isinstance(payload.get("evidence"), list) else []
    evidence_sources = [str(item).strip()[:180] for item in evidence if str(item).strip()][:5]
    reason = str(payload.get("reason") or "").strip()[:260]
    if not confirmed:
        media_type = "non_media" if media_type == "non_media" else "unknown"
    return {
        "model_checked": True,
        "identity_confirmed": confirmed,
        "title": title,
        "confirmed_title": title,
        "media_type": media_type,
        "episode_label": episode_label,
        "confidence": round(confidence_percent / 100.0, 3),
        "model_confidence_percent": confidence_percent,
        "confidence_label": _confidence_label(confidence_percent / 100.0),
        "can_use_world_knowledge": False,
        "evidence_sources": evidence_sources,
        "reason": reason or ("已准确确认片源身份。" if confirmed else "未拿到足够证据准确确认片源身份。"),
        "source": "model_confirmation",
    }


def merge_video_copywriting_source_identity_confirmation(
    local_identity: dict[str, Any] | None,
    confirmation: dict[str, Any] | None,
) -> dict[str, Any]:
    local = dict(local_identity or {})
    parsed = confirmation if isinstance(confirmation, dict) else {}
    if not parsed.get("model_checked"):
        raw_confirmation = (
            json.dumps(parsed, ensure_ascii=False)
            if isinstance(parsed, dict) and parsed
            else confirmation
        )
        parsed = parse_video_recognition_source_identity_confirmation_response(raw_confirmation)

    local_candidate_title = str(local.get("title") or "").strip()
    local_candidate_sources = local.get("evidence_sources") if isinstance(local.get("evidence_sources"), list) else []
    merged = dict(local)
    merged["model_checked"] = True
    merged["identity_confirmed"] = bool(parsed.get("identity_confirmed"))
    merged["confirmed_title"] = str(parsed.get("confirmed_title") or parsed.get("title") or "").strip()
    merged["local_candidate_title"] = local_candidate_title
    merged["local_candidate_media_type"] = str(local.get("media_type") or "unknown").strip() or "unknown"
    merged["local_candidate_episode_label"] = str(local.get("episode_label") or "").strip()
    merged["local_candidate_sources"] = list(local_candidate_sources or [])[:6]
    merged["source"] = "model_confirmation"
    merged["reason"] = str(parsed.get("reason") or "").strip()
    merged["can_use_world_knowledge"] = False
    merged["model_confidence_percent"] = int(parsed.get("model_confidence_percent") or 0)
    merged["confidence"] = parsed.get("confidence", 0.0)
    merged["confidence_label"] = str(parsed.get("confidence_label") or "低").strip() or "低"
    if merged["identity_confirmed"]:
        merged["title"] = merged["confirmed_title"]
        parsed_media_type = str(parsed.get("media_type") or local.get("media_type") or "unknown_media").strip()
        parsed_episode_label = str(parsed.get("episode_label") or "").strip()
        episode_label = parsed_episode_label or str(local.get("episode_label") or "").strip()
        _season_hint, parsed_episode, parsed_episode_end, _episode_sources = _episode_range_from_text(episode_label)
        local_episode = local.get("episode")
        local_episode_start = local.get("episode_start")
        local_episode_end = local.get("episode_end")
        try:
            local_episode_int = int(local_episode) if local_episode is not None else None
        except (TypeError, ValueError):
            local_episode_int = None
        try:
            local_episode_start_int = int(local_episode_start) if local_episode_start is not None else None
        except (TypeError, ValueError):
            local_episode_start_int = None
        try:
            local_episode_end_int = int(local_episode_end) if local_episode_end is not None else None
        except (TypeError, ValueError):
            local_episode_end_int = None
        if local_episode_start_int is None:
            local_episode_start_int = local_episode_int
        local_episode_start_int, local_episode_end_int = _valid_episode_range(
            local_episode_start_int,
            local_episode_end_int,
        )
        episode = parsed_episode or local_episode_start_int or local_episode_int
        episode_start = parsed_episode or local_episode_start_int
        episode_end = parsed_episode_end or parsed_episode or local_episode_end_int or episode_start
        if (
            parsed_episode is not None
            and parsed_episode_end == parsed_episode
            and local_episode_start_int == parsed_episode
            and local_episode_end_int is not None
            and local_episode_end_int > local_episode_start_int
        ):
            episode_end = local_episode_end_int
            episode_label = _format_episode_range_label(local_episode_start_int, local_episode_end_int)
        episode_start, episode_end = _valid_episode_range(episode_start, episode_end)
        if (
            parsed_media_type == "movie"
            and episode_label
            and _has_strong_tv_identity_evidence(episode_label, episode)
        ):
            parsed_media_type = "tv_series"
        merged["media_type"] = parsed_media_type
        merged["episode"] = episode
        merged["episode_label"] = _format_episode_range_label(episode_start, episode_end) or episode_label
        if episode_start is not None:
            merged["episode_start"] = episode_start
            merged["episode_end"] = episode_end
        merged["evidence_sources"] = list(parsed.get("evidence_sources") or local_candidate_sources or [])[:6]
    else:
        merged["title"] = ""
        merged["confirmed_title"] = ""
        merged["media_type"] = "non_media" if parsed.get("media_type") == "non_media" else "unknown"
        merged["episode_label"] = ""
        merged["evidence_sources"] = list(parsed.get("evidence_sources") or [])[:6]
    return merged


def format_video_copywriting_source_identity_prompt_block(identity: dict[str, Any] | None) -> str:
    source = identity if isinstance(identity, dict) else {}
    if not source:
        return ""
    media_labels = {
        "movie": "电影",
        "tv_series": "电视剧/剧集",
        "short_drama": "短剧",
        "unknown_media": "影视作品",
        "non_media": "非影视素材",
        "unknown": "未知",
    }
    model_checked = bool(source.get("model_checked"))
    identity_confirmed = bool(source.get("identity_confirmed"))
    title = str(source.get("title") or source.get("confirmed_title") or "").strip()
    media_type = str(source.get("media_type") or "unknown")
    episode_label = str(source.get("episode_label") or "").strip()
    confidence_label = str(source.get("confidence_label") or "低").strip()
    duration_text = str(source.get("duration_text") or "").strip()
    evidence_sources = source.get("evidence_sources") if isinstance(source.get("evidence_sources"), list) else []
    evidence_line = "、".join(str(item) for item in evidence_sources if str(item).strip()) or "未拿到可靠身份线索"

    if model_checked:
        local_candidate_title = str(source.get("local_candidate_title") or "").strip()
        local_candidate_episode = str(source.get("local_candidate_episode_label") or "").strip()
        local_candidate_sources = source.get("local_candidate_sources") if isinstance(source.get("local_candidate_sources"), list) else []
        local_candidate_line = local_candidate_title or "无"
        if local_candidate_episode:
            local_candidate_line += f" / {local_candidate_episode}"
        if local_candidate_sources:
            local_candidate_line += "（线索：" + "、".join(str(item) for item in local_candidate_sources[:4]) + "）"
        status_line = "已准确确认" if identity_confirmed and title else "未准确确认"
        lines = [
            "【片源身份确认卡】",
            "本卡由当前识别资料与已保存的片源核验结果整理。",
            f"- 片源身份：{status_line}",
            f"- 精确片名：{title if identity_confirmed and title else '未确认'}",
            f"- 类型：{media_labels.get(media_type, '未知')}",
            f"- 剧集位置：{episode_label if identity_confirmed and episode_label else '未确认'}",
            f"- 本地候选线索：{local_candidate_line}",
            f"- 模型置信度：{confidence_label}",
            f"- 判断依据：{evidence_line}",
        ]
        return "\n".join(lines)

    lines = [
        "【自动作品候选线索卡】",
        "本卡由后台自动从文件名、项目清单和识别证据提取；它只是候选线索，不等于准确片名确认。",
        f"- 自动判断类型：{media_labels.get(media_type, '未知')}",
        f"- 候选作品名：{title or '未可靠识别'}",
        f"- 剧集位置：{episode_label or '未可靠识别'}",
        f"- 素材时长：{duration_text or '以当前识别证据为准'}",
        f"- 置信度：{confidence_label}",
        f"- 判断依据：{evidence_line}",
    ]
    return "\n".join(lines)
