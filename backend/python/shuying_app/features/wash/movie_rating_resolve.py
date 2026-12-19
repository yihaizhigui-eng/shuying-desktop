# -*- coding: utf-8 -*-
"""Wash movie title candidate AI selection and resolution."""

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


def configure_wash_movie_rating_resolve_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash movie rating dependency not configured: {name}")
    return value



def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


class WashMovieRatingResolveMixin:
    @staticmethod
    def build_wash_movie_candidate_selection_output_contract(candidates):
        """Build the actual selector JSON ceiling from the current candidates."""

        candidate_items = [item for item in (candidates or []) if isinstance(item, dict)]
        longest_title_chars = max(
            (len(str(item.get("title") or "").strip()) for item in candidate_items),
            default=1,
        )
        return {
            "index": max(len(candidate_items), 1),
            "movie_name": "片" * longest_title_chars,
        }

    def build_wash_movie_candidate_prompt(self, source_text, lookup, candidates):
        sample = str(source_text or "").strip()
        if len(sample) > 3600:
            sample = sample[:3600]
        candidate_lines = []
        for index, item in enumerate(candidates[:12], 1):
            pieces = [f"{index}. {item.get('title', '')}"]
            if item.get("year"):
                pieces.append(f"年份：{item['year']}")
            if item.get("category"):
                pieces.append(f"类型：{item['category']}")
            if item.get("rating"):
                pieces.append(f"评分：{item['rating']}")
            if item.get("summary"):
                pieces.append(f"简介：{item['summary']}")
            candidate_lines.append("；".join(pieces))
        return f"""请根据影视解说文案，在豆瓣候选结果中确认最匹配的电影片名。

判断规则：
1. 优先匹配剧情、人物关系、关键事件，不要只看片名相似。
2. 如果候选中有明显匹配项，请输出它的序号和片名。
3. 如果候选都不匹配，movie_name 输出空字符串。
4. 只输出 JSON，不要解释过程。

文案检索摘要：{lookup.get('summary', '')}

豆瓣候选：
{chr(10).join(candidate_lines)}

文案片段：
{sample}

输出格式：
{{"index": 1, "movie_name": "片名"}}"""

    def choose_wash_movie_from_douban_candidates_ai(self, api, selected_model, source_text, lookup, candidates):
        if not candidates:
            return ""
        messages = [
            {
                "role": "system",
                "content": "你是电影片名核对助手，只能从给定豆瓣候选中选择最匹配片名，并只输出 JSON。",
            },
            {"role": "user", "content": self.build_wash_movie_candidate_prompt(source_text, lookup, candidates)},
        ]
        response = AIManager(api).chat(
            messages,
            retries=1,
            retry_delays=(2.0,),
            temperature=0.1,
            max_tokens=self.plan_wash_movie_rating_output_tokens(
                api,
                selected_model,
                self.build_wash_movie_candidate_selection_output_contract(candidates),
            ),
            model=selected_model,
            task_kind="movie_rating",
        )
        raw = api.extract_text(response)
        title = self.parse_wash_movie_name(raw)
        json_match = re.search(r"\{[\s\S]*\}", str(raw or ""))
        if json_match:
            try:
                data = json.loads(json_match.group(0))
                index = int(data.get("index") or 0)
                if 1 <= index <= len(candidates):
                    return candidates[index - 1]["title"]
                title = self.parse_wash_movie_name(data.get("movie_name") or data.get("title") or "")
            except (TypeError, ValueError, json.JSONDecodeError):
                pass
        candidate_titles = {item["title"] for item in candidates}
        return title if title in candidate_titles else ""

    def identify_wash_movie_name_with_douban(self, api, selected_model, source_text):
        lookup = self.extract_wash_movie_lookup_ai(api, selected_model, source_text)
        queries = lookup.get("search_queries") or []
        candidates = []
        for query in queries[:6]:
            for item in self.fetch_douban_movie_candidates(query):
                self.add_wash_movie_candidate(
                    candidates,
                    item.get("title"),
                    source=item.get("source", "豆瓣"),
                    year=item.get("year", ""),
                    category=item.get("category", ""),
                    summary=item.get("summary", ""),
                    rating=item.get("rating", ""),
                    url=item.get("url", ""),
                )
            if len(candidates) >= 10:
                break
        title = self.choose_wash_movie_from_douban_candidates_ai(api, selected_model, source_text, lookup, candidates)
        if title:
            return title
        for item in candidates:
            if item.get("category") == "电影":
                return item["title"]
        return candidates[0]["title"] if candidates else ""

    def infer_wash_movie_name_ai(self, api, selected_model, source_text):
        sample = str(source_text or "").strip()
        if len(sample) > 4200:
            sample = sample[:4200]
        messages = [
            {
                "role": "system",
                "content": "你是电影片名识别助手，根据文案判断片名，并只输出 JSON。",
            },
            {
                "role": "user",
                "content": f"请根据下面文案判断电影片名。只输出 JSON：{{\"movie_name\":\"片名\"}}\n\n文案：\n{sample}",
            },
        ]
        response = AIManager(api).chat(
            messages,
            retries=1,
            retry_delays=(2.0,),
            temperature=0.1,
            max_tokens=self.plan_wash_movie_rating_output_tokens(
                api,
                selected_model,
                self.build_wash_movie_name_output_contract(source_text),
            ),
            model=selected_model,
            task_kind="movie_rating",
        )
        return self.parse_wash_movie_name(api.extract_text(response))

    def apply_inferred_wash_movie_name(self, task_id, movie_name):
        if self.is_wash_task_cancelled(task_id):
            return
        if not movie_name:
            return
        if self.movie_name.get().strip():
            return
        self.movie_name.set(movie_name)

    def resolve_wash_movie_name(self, api, task_id, source_text, selected_model, context):
        movie_name = str(context.get("movie_name") or "").strip()
        if movie_name:
            return movie_name
        try:
            movie_name = self.identify_wash_movie_name_with_douban(api, selected_model, source_text)
        except Exception:
            movie_name = ""
        if not movie_name:
            try:
                movie_name = self.infer_wash_movie_name_ai(api, selected_model, source_text)
            except Exception:
                movie_name = ""
        movie_name = movie_name or "这部电影"
        self.after(0, lambda task_id=task_id, title=movie_name: self.apply_inferred_wash_movie_name(task_id, title))
        return movie_name
