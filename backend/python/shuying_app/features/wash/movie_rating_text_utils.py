# -*- coding: utf-8 -*-
"""Wash movie rating text cleanup and candidate construction."""

from __future__ import annotations

import difflib
import html
import json
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from shuying_app.services.tls_context import open_verified_url

_deps = {}

def normalize_movie_rating_number(value):
    text = unicodedata.normalize("NFKC", str(value or "")).strip()
    text = re.sub(r"[^\d.]", "", text)
    if not text:
        return ""
    try:
        number = float(text)
    except (TypeError, ValueError):
        return ""
    if number <= 0 or number > 10:
        return ""
    return f"{number:.1f}".rstrip("0").rstrip(".")


def extract_movie_rating_candidate_value(candidate):
    candidate = candidate if isinstance(candidate, dict) else {}
    for key in ("rating", "score"):
        value = normalize_movie_rating_number(candidate.get(key, ""))
        if value:
            return value
    return ""


def get_movie_rating_platform_name(candidate):
    candidate = candidate if isinstance(candidate, dict) else {}
    evidence = f"{candidate.get('source') or ''} {candidate.get('url') or ''}".lower()
    if "豆瓣" in evidence or "douban.com" in evidence:
        return "豆瓣"
    if "猫眼" in evidence or "maoyan.com" in evidence:
        return "猫眼"
    return ""


def get_verified_movie_rating_selection(rating_context):
    """Return a canonical live Douban/Maoyan selection or ``None``."""

    context = rating_context if isinstance(rating_context, dict) else {}
    if context.get("available") is not True or context.get("estimated") is not False:
        return None
    selected = context.get("selected") if isinstance(context.get("selected"), dict) else None
    if not selected or selected.get("estimated") is True:
        return None
    source_evidence = f"{selected.get('source') or ''} {selected.get('url') or ''}"
    if "预估" in source_evidence or not get_movie_rating_platform_name(selected):
        return None
    rating = extract_movie_rating_candidate_value(selected)
    if not rating:
        return None
    verified = dict(selected)
    verified["rating"] = rating
    verified["score"] = rating
    verified["estimated"] = False
    return verified


def configure_wash_movie_rating_text_utils_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash movie rating dependency not configured: {name}")
    return value



def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


class WashMovieRatingTextUtilsMixin:
    def fetch_text_url(self, url, timeout=8):
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
            },
        )
        with open_verified_url(request, timeout=timeout) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            return response.read().decode(charset, errors="replace")

    def clean_html_text(self, value):
        value = re.sub(r"<script[\s\S]*?</script>", "", str(value or ""), flags=re.IGNORECASE)
        value = re.sub(r"<style[\s\S]*?</style>", "", value, flags=re.IGNORECASE)
        value = re.sub(r"<[^>]+>", " ", value)
        value = html.unescape(value)
        return re.sub(r"\s+", " ", value).strip()

    def add_wash_movie_candidate(
        self,
        candidates,
        title,
        source="豆瓣",
        year="",
        category="",
        summary="",
        rating="",
        url="",
        aliases=None,
        matched_query="",
    ):
        title = self.parse_wash_movie_name(self.clean_html_text(title))
        if not title:
            return
        key = (title, str(year or ""), str(category or ""))
        for item in candidates:
            if (item.get("title"), item.get("year", ""), item.get("category", "")) == key:
                if rating and not item.get("rating"):
                    item["rating"] = str(rating or "").strip()
                for alias in self.extract_movie_title_aliases(*(aliases or [])):
                    if alias not in item.setdefault("aliases", []):
                        item["aliases"].append(alias)
                return
        candidates.append(
            {
                "title": title,
                "year": str(year or "").strip(),
                "category": str(category or "").strip(),
                "summary": self.clean_html_text(summary)[:220],
                "rating": str(rating or "").strip(),
                "url": str(url or "").strip(),
                "source": source,
                "aliases": self.extract_movie_title_aliases(*(aliases or [])),
                "matched_query": str(matched_query or "").strip(),
            }
        )

    def normalize_movie_title_key(self, value):
        text = self.clean_html_text(value)
        text = unicodedata.normalize("NFKC", str(text or "")).lower()
        text = re.sub(
            r"(?:电影|影片|文案|解说|字幕|完整版|普通话|国语|粤语|高清|蓝光|预告片|cut|clip|1080p|720p|4k)",
            "",
            text,
            flags=re.IGNORECASE,
        )
        text = re.sub(r"[\s《》<>【】\[\]（）(){}“”\"'‘’·・:：/\\|_\-—–.,，。!！?？#]+", "", text)
        return text.strip()

    def extract_movie_title_aliases(self, *values):
        aliases = []

        def add(value):
            value = self.clean_html_text(value)
            value = unicodedata.normalize("NFKC", str(value or "")).strip()
            value = re.sub(r"^(?:电影名|片名|标题)[：:\s]+", "", value).strip()
            if not value:
                return
            pieces = [value]
            pieces.extend(re.split(r"\s*(?:/|／|\||｜|,|，|;|；|:|：|又名|aka|AKA)\s*", value))
            for piece in pieces:
                piece = piece.strip(" 《》<>【】[]（）()\"'“”‘’")
                if not piece:
                    continue
                key = self.normalize_movie_title_key(piece)
                if len(key) < 2:
                    continue
                if piece not in aliases:
                    aliases.append(piece[:64])

        for value in values:
            if isinstance(value, (list, tuple, set)):
                for item in value:
                    add(item)
            else:
                add(value)
        return aliases[:10]

    def normalize_movie_rating_value(self, value):
        return normalize_movie_rating_number(value)

    def estimate_movie_rating_value(self, movie_name="", source_text="", video_path=""):
        """Compatibility shim: unverified ratings are never synthesized."""

        del movie_name, source_text, video_path
        return ""

    def build_estimated_movie_rating_context(self, movie_name="", source_text="", video_path="", candidates=None):
        """Compatibility shim returning an explicit lookup miss, never an estimate."""

        del movie_name, source_text, video_path
        return {
            "available": False,
            "estimated": False,
            "selected": None,
            "candidates": list(candidates or []),
        }

    def movie_rating_candidate_value(self, candidate):
        return extract_movie_rating_candidate_value(candidate)

    def verified_movie_rating_selection(self, rating_context):
        """Return a canonical live Douban/Maoyan selection or ``None``.

        A missing ``estimated`` flag is not enough: the enclosing context must
        explicitly say that the lookup is available and non-estimated.  This
        keeps legacy or hand-built rating payloads from being treated as facts.
        """

        return get_verified_movie_rating_selection(rating_context)

    def resolve_douban_link_url(self, url):
        url = html.unescape(str(url or "").strip())
        if not url:
            return ""
        parsed = urllib.parse.urlparse(url)
        if parsed.netloc.endswith("douban.com") and parsed.path.startswith("/link2/"):
            query = urllib.parse.parse_qs(parsed.query)
            target = (query.get("url") or [""])[0]
            return urllib.parse.unquote(target).strip()
        if "movie.douban.com%2Fsubject%2F" in url:
            match = re.search(r"https?%3A%2F%2Fmovie\.douban\.com%2Fsubject%2F\d+%2F?", url)
            if match:
                return urllib.parse.unquote(match.group(0))
        return url
