# -*- coding: utf-8 -*-
"""Wash movie rating candidate scoring and prompt formatting."""

from __future__ import annotations

import difflib
import hashlib
import html
import json
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

_deps = {}


def configure_wash_movie_rating_match_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash movie rating dependency not configured: {name}")
    return value



def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


class WashMovieRatingMatchMixin:
    def score_movie_rating_candidate_match(self, movie_name="", candidate=None):
        candidate = candidate if isinstance(candidate, dict) else {}
        movie_name_key = self.normalize_movie_title_key(movie_name)
        generic_names = {"这部", "这部作品", "作品", "未填写", "电影名字", "片名", "标题", "未知"}
        if movie_name_key and movie_name_key not in generic_names:
            query_names = self.extract_movie_title_aliases(movie_name)
        else:
            query_names = self.extract_movie_title_aliases(candidate.get("matched_query", ""))
        if not query_names:
            return 0.0
        title_names = self.extract_movie_title_aliases(
            candidate.get("title", ""),
            candidate.get("aliases", []),
            candidate.get("summary", ""),
        )
        if not title_names:
            return 0.0
        best = 0.0
        for query in query_names:
            query_key = self.normalize_movie_title_key(query)
            if len(query_key) < 2 or query_key in {"这部", "作品", "未填写", "电影名字"}:
                continue
            for title in title_names:
                title_key = self.normalize_movie_title_key(title)
                if len(title_key) < 2:
                    continue
                score = difflib.SequenceMatcher(None, query_key, title_key, autojunk=False).ratio()
                if query_key == title_key:
                    score = 1.0
                elif len(query_key) >= 3 and len(title_key) >= 3 and (query_key in title_key or title_key in query_key):
                    shorter = query_key if len(query_key) <= len(title_key) else title_key
                    longer = title_key if len(query_key) <= len(title_key) else query_key
                    suffix = longer[len(shorter) :] if longer.startswith(shorter) else ""
                    if re.match(r"^(?:\d+|[一二三四五六七八九十]+|[ivx]+)", suffix, flags=re.IGNORECASE):
                        score = max(score, 0.74)
                    elif re.search(r"\d|[一二三四五六七八九十]", query_key):
                        score = max(score, 0.92)
                    else:
                        score = max(score, 0.78)
                if score > best:
                    best = score
        if str(candidate.get("source", "")).startswith("豆瓣"):
            best += 0.03
        return min(best, 1.0)

    def choose_movie_rating_candidate(self, movie_name="", candidates=None):
        candidates = [
            item
            for item in (candidates or [])
            if isinstance(item, dict)
            and item.get("estimated") is not True
            and "预估" not in str(item.get("source") or "")
            and self.movie_rating_candidate_value(item)
        ]
        if not candidates:
            return None
        scored = [
            (self.score_movie_rating_candidate_match(movie_name, item), index, item)
            for index, item in enumerate(candidates)
        ]
        scored.sort(
            key=lambda row: (
                row[0],
                str(row[2].get("source", "")).startswith("豆瓣"),
                -row[1],
            ),
            reverse=True,
        )
        best_score, _, best_item = scored[0]
        if best_score >= 0.82:
            selected = dict(best_item)
            selected["match_confidence"] = round(best_score, 3)
            return selected
        return None

    def get_movie_rating_context(self, movie_name="", source_text="", video_path="", force_refresh=False):
        movie_name = str(movie_name or "").strip()
        source_text = str(source_text or "").strip()
        video_path = str(video_path or "").strip()
        cache_key = "|".join(
            [
                re.sub(r"\s+", "", movie_name),
                Path(video_path).stem if video_path else "",
                hashlib.sha1(source_text[:1200].encode("utf-8", errors="ignore")).hexdigest()[:12] if source_text else "",
            ]
        )
        cache = getattr(self, "movie_rating_lookup_cache", {})
        if not force_refresh and cache_key in cache:
            cached = cache[cache_key] if isinstance(cache[cache_key], dict) else {}
            verified = self.verified_movie_rating_selection(cached)
            if verified:
                result = dict(cached)
                result.update({"available": True, "estimated": False, "selected": verified})
            else:
                result = self.build_estimated_movie_rating_context(
                    movie_name,
                    source_text,
                    video_path,
                    cached.get("candidates") if isinstance(cached.get("candidates"), list) else None,
                )
            cache[cache_key] = result
            self.movie_rating_lookup_cache = cache
            return result
        candidates = self.fetch_movie_rating_candidates(movie_name, source_text, video_path)
        selected = self.choose_movie_rating_candidate(movie_name, candidates)
        if selected:
            selected = dict(selected)
            rating = self.movie_rating_candidate_value(selected)
            selected["rating"] = rating
            selected["score"] = rating
            selected["estimated"] = False
            candidate_context = {
                "available": True,
                "estimated": False,
                "selected": selected,
                "candidates": candidates,
            }
            verified = self.verified_movie_rating_selection(candidate_context)
            if verified:
                candidate_context["selected"] = verified
                result = candidate_context
            else:
                result = self.build_estimated_movie_rating_context(movie_name, source_text, video_path, candidates)
        else:
            result = self.build_estimated_movie_rating_context(movie_name, source_text, video_path, candidates)
        cache[cache_key] = result
        self.movie_rating_lookup_cache = cache
        return result

    def format_movie_rating_context_for_prompt(self, rating_context):
        selected = self.verified_movie_rating_selection(rating_context)
        if not selected:
            return ""
        source = selected.get("source") or "平台"
        pieces = [
            "平台评分证据（实时检索）：",
            f"- 可引用评分：{source}《{selected.get('title') or '片名未明'}》{selected.get('rating')} 分",
        ]
        if selected.get("year"):
            pieces.append(f"- 年份：{selected.get('year')}")
        if selected.get("url"):
            pieces.append(f"- 来源链接：{selected.get('url')}")
        pieces.append("- 若文案需要评分，只能引用上面的分数；口播可以转换数字读法，但不能改动数值。")
        return "\n".join(pieces)
