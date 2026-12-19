# -*- coding: utf-8 -*-
"""Wash movie rating external source fetchers."""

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


def configure_wash_movie_rating_sources_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash movie rating dependency not configured: {name}")
    return value



def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


class WashMovieRatingSourcesMixin:
    def fetch_douban_subject_rating(self, subject_id):
        """Fetch one verifiable Douban score by the exact suggested subject ID."""

        subject_id = str(subject_id or "").strip()
        if not re.fullmatch(r"\d+", subject_id):
            return {}
        raw = self.fetch_text_url(
            f"https://movie.douban.com/j/subject_abstract?subject_id={subject_id}"
        )
        payload = json.loads(raw)
        subject = payload.get("subject") if isinstance(payload, dict) else None
        if not isinstance(subject, dict) or str(subject.get("id") or "").strip() != subject_id:
            return {}
        rating = self.normalize_movie_rating_value(subject.get("rate", ""))
        if not rating:
            return {}
        return {
            "rating": rating,
            "url": str(subject.get("url") or f"https://movie.douban.com/subject/{subject_id}/").strip(),
            "year": str(subject.get("release_year") or "").strip(),
        }

    def fetch_douban_movie_candidates(self, query, limit=6):
        query = str(query or "").strip()
        if not query:
            return []
        encoded = urllib.parse.quote(query)
        candidates = []

        try:
            suggest_text = self.fetch_text_url(f"https://movie.douban.com/j/subject_suggest?q={encoded}")
            for item in json.loads(suggest_text):
                title = item.get("title") or item.get("sub_title")
                try:
                    verified = self.fetch_douban_subject_rating(item.get("id"))
                except Exception:
                    verified = {}
                self.add_wash_movie_candidate(
                    candidates,
                    title,
                    source="豆瓣实时" if verified else "豆瓣 suggest",
                    year=verified.get("year") or item.get("year", ""),
                    category=item.get("type", ""),
                    summary=item.get("sub_title", ""),
                    rating=verified.get("rating", ""),
                    url=verified.get("url") or item.get("url", ""),
                    aliases=[title, item.get("sub_title", ""), item.get("original_title", "")],
                    matched_query=query,
                )
        except Exception:
            pass

        try:
            page = self.fetch_text_url(f"https://www.douban.com/search?cat=1002&q={encoded}")
            for block in page.split('<div class="result">')[1:]:
                category_match = re.search(r"<span>\[([^\]]+)\]</span>", block)
                title_match = re.search(r"<h3>[\s\S]*?<a [^>]*>([\s\S]*?)</a>", block)
                if not title_match:
                    continue
                cast_match = re.search(r'<span class="subject-cast">([\s\S]*?)</span>', block)
                summary_match = re.search(r"<p>([\s\S]*?)</p>", block)
                rating_match = re.search(r'<span class="rating_nums">([\s\S]*?)</span>', block)
                url_match = re.search(r'href="([^"]*(?:movie\.douban\.com%2Fsubject%2F\d+%2F|movie\.douban\.com/subject/\d+/)[^"]*)"', block)
                cast = self.clean_html_text(cast_match.group(1) if cast_match else "")
                title_text = self.clean_html_text(title_match.group(1))
                summary_text = summary_match.group(1) if summary_match else cast
                year_match = re.search(r"(19|20)\d{2}", cast)
                self.add_wash_movie_candidate(
                    candidates,
                    title_text,
                    source="豆瓣搜索",
                    year=year_match.group(0) if year_match else "",
                    category=category_match.group(1) if category_match else "",
                    summary=summary_text,
                    rating=self.normalize_movie_rating_value(rating_match.group(1) if rating_match else ""),
                    url=self.resolve_douban_link_url(url_match.group(1) if url_match else ""),
                    aliases=[title_text, cast, summary_text],
                    matched_query=query,
                )
                if len(candidates) >= limit:
                    break
        except Exception:
            pass

        candidates.sort(key=lambda item: bool(self.normalize_movie_rating_value(item.get("rating", ""))), reverse=True)
        return candidates[:limit]

    def fetch_maoyan_movie_candidates(self, query, limit=6):
        query = str(query or "").strip()
        if not query:
            return []
        encoded = urllib.parse.quote(query)
        candidates = []
        try:
            data = json.loads(self.fetch_text_url(f"https://m.maoyan.com/ajax/search?kw={encoded}&cityId=1&stype=-1", timeout=8))
        except Exception:
            data = {}
        movie_section = data.get("movies") if isinstance(data, dict) else {}
        for item in (movie_section or {}).get("list", [])[:limit]:
            title = item.get("movieAlias") or item.get("nm")
            self.add_wash_movie_candidate(
                candidates,
                title,
                source="猫眼",
                year=str(item.get("rt") or item.get("frt") or "")[:4],
                category=item.get("cat", "") or item.get("movieTypeDesc", ""),
                summary="；".join(str(item.get(key, "")).strip() for key in ("nm", "enm", "star", "pubDesc") if str(item.get(key, "")).strip()),
                rating=self.normalize_movie_rating_value(item.get("sc", "")),
                url=f"https://www.maoyan.com/films/{item.get('id')}" if item.get("id") else "",
                aliases=[title, item.get("nm", ""), item.get("enm", ""), item.get("movieAlias", "")],
                matched_query=query,
            )
        return candidates[:limit]

    def build_movie_rating_search_queries(self, movie_name="", source_text="", video_path=""):
        queries = []

        def add(value):
            value = re.sub(r"\s+", " ", str(value or "")).strip(" 《》[]【】()（）\"'“”‘’")
            if value and value not in {"电影名字", "这部电影", "这部作品", "未填写"} and value not in queries:
                queries.append(value)

        add(movie_name)
        source_stem = Path(str(video_path or "")).stem
        source_stem = re.sub(r"[-_（(]?(?:字幕|对白|解说|cut|clip|1080p|720p|4k).*$", "", source_stem, flags=re.IGNORECASE)
        add(source_stem)
        title_match = re.search(r"《([^》]{1,32})》", str(source_text or ""))
        if title_match:
            add(title_match.group(1))
        return queries[:5]

    def fetch_movie_rating_candidates(self, movie_name="", source_text="", video_path="", limit=8):
        candidates = []
        for query in self.build_movie_rating_search_queries(movie_name, source_text, video_path):
            for fetcher in (self.fetch_douban_movie_candidates, self.fetch_maoyan_movie_candidates):
                try:
                    items = fetcher(query, limit=limit)
                except Exception:
                    items = []
                for item in items:
                    rating = self.movie_rating_candidate_value(item)
                    if not rating:
                        continue
                    self.add_wash_movie_candidate(
                        candidates,
                        item.get("title"),
                        source=item.get("source", ""),
                        year=item.get("year", ""),
                        category=item.get("category", ""),
                        summary=item.get("summary", ""),
                        rating=rating,
                        url=item.get("url", ""),
                        aliases=item.get("aliases", []),
                        matched_query=item.get("matched_query", query),
                    )
                if len(candidates) >= limit:
                    return candidates[:limit]
        return candidates[:limit]
