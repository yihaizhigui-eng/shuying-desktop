# -*- coding: utf-8 -*-
"""Subtitle dialogue role lookup and context extraction helpers."""

from __future__ import annotations

import concurrent.futures
import difflib
import json
import math
import re
import threading
import tkinter as tk
import urllib.parse
import urllib.request
from pathlib import Path
from tkinter import filedialog, messagebox

from .output_length_budget import subtitle_compact_json_output_plan
from .role_name_normalization import dedupe_role_candidates

BASE_DIR = Path(".")
AI_SETTINGS_PATH = None
_deps = {}



def configure_subtitle_dialogue_role_context_dependencies(**deps):
    global BASE_DIR, AI_SETTINGS_PATH
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    AI_SETTINGS_PATH = deps.get("AI_SETTINGS_PATH", AI_SETTINGS_PATH)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle dialogue export dependency not configured: {name}")
    return value


def AggregateAIAPI(*args, **kwargs):
    return _dep("AggregateAIAPI")(*args, **kwargs)


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class SubtitleDialogueRoleContextMixin:
    def get_subtitle_role_lookup_title(self, source_path=None):
        title = ""
        try:
            title = self.get_movie_name()
        except Exception:
            title = ""
        title = re.sub(r"^\[|\]$", "", str(title or "")).strip()
        if title and title != "电影名字":
            return title
        source = Path(source_path or self.current_ocr_video or self.video_path.get() or "").stem
        source = re.sub(r"[-_（(]?(?:字幕|对白|解说|cut|clip|1080p|720p|4k).*$", "", source, flags=re.IGNORECASE).strip()
        return source

    def build_subtitle_dialogue_role_context(self, ai, selected_model, lines, source_path=None):
        title = self.get_subtitle_role_lookup_title(source_path=source_path)
        reference_link = self.get_reference_link()
        source_stem = Path(source_path or self.current_ocr_video or self.video_path.get() or "").stem
        cache_key = "|".join(
            [
                str(title or "").strip(),
                str(reference_link or "").strip(),
                source_stem,
            ]
        )
        cache = getattr(self, "subtitle_role_lookup_cache", {})
        if cache_key in cache:
            return cache[cache_key]
        snippets = self.fetch_subtitle_role_web_snippets(title, reference_link)
        roles = self.extract_subtitle_role_candidates_from_snippets(ai, selected_model, title, snippets, lines)
        context = {
            "title": title,
            "snippets": snippets[:6],
            "roles": roles[:24],
        }
        cache[cache_key] = context
        self.subtitle_role_lookup_cache = cache
        return context

    def fetch_subtitle_role_web_snippets(self, title, reference_link="", limit=6):
        title = str(title or "").strip()
        snippets = []

        def add_snippet(source, text, url=""):
            clean = self.clean_html_text(text)
            if not clean:
                return
            clean = re.sub(r"\s+", " ", clean).strip()
            key = clean[:180]
            if any(item.get("text", "")[:180] == key for item in snippets):
                return
            snippets.append({"source": source, "text": clean[:1600], "url": url})

        reference_link = str(reference_link or "").strip()
        if reference_link and reference_link != "未填写" and re.match(r"https?://", reference_link, flags=re.IGNORECASE):
            try:
                add_snippet("参考链接", self.fetch_text_url(reference_link, timeout=6), reference_link)
            except Exception:
                pass

        if not title:
            return snippets[:limit]

        queries = [
            f"{title} 角色 演员表",
            f"{title} 角色名",
            f"{title} 豆瓣 角色",
        ]
        for item in self.fetch_douban_movie_candidates(title, limit=3):
            url = item.get("url", "")
            if url:
                try:
                    add_snippet(item.get("source", "豆瓣"), self.fetch_text_url(url, timeout=6), url)
                except Exception:
                    pass
            add_snippet(item.get("source", "豆瓣候选"), "；".join(str(item.get(key, "")) for key in ("title", "year", "category", "summary")), url)
            if len(snippets) >= limit:
                return snippets[:limit]

        for query in queries:
            encoded = urllib.parse.quote(query)
            for source, url in (
                ("豆瓣搜索", f"https://www.douban.com/search?cat=1002&q={encoded}"),
                ("百度百科搜索", f"https://baike.baidu.com/search/word?word={encoded}"),
                ("维基百科搜索", f"https://zh.wikipedia.org/w/api.php?action=query&list=search&format=json&srsearch={encoded}&utf8=1"),
            ):
                if len(snippets) >= limit:
                    return snippets[:limit]
                try:
                    page = self.fetch_text_url(url, timeout=6)
                except Exception:
                    continue
                if source == "维基百科搜索":
                    try:
                        data = json.loads(page)
                        text = " ".join(item.get("snippet", "") for item in data.get("query", {}).get("search", [])[:5])
                    except Exception:
                        text = page
                    add_snippet(source, text, url)
                else:
                    add_snippet(source, page, url)
        return snippets[:limit]

    def extract_subtitle_role_candidates_from_snippets(self, ai, selected_model, title, snippets, lines):
        roles = []

        def add_role(role):
            role = self.strip_dialogue_marker_word(role)
            role = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9·・]", "", role)
            if not role or len(role) > 12 or self.is_unknown_dialogue_role(role):
                return
            if role not in roles:
                roles.append(role)

        joined = "\n".join(item.get("text", "") for item in snippets or [])
        for pattern in (
            r"(?:饰演|饰|扮演)\s*([\u4e00-\u9fffA-Za-z0-9·・]{2,12})",
            r"([\u4e00-\u9fffA-Za-z0-9·・]{2,12})\s*(?:一角|这个角色|角色)",
        ):
            for match in re.finditer(pattern, joined):
                add_role(match.group(1))

        sample = "\n".join(lines[:80])
        web_text = "\n\n".join(
            f"{index}. 来源：{item.get('source', '')}\n{item.get('text', '')[:1200]}"
            for index, item in enumerate(snippets[:6], 1)
        )
        prompt = f"""请从联网检索资料和字幕片段中整理电影角色名候选。

片名：{title or "未填写"}

要求：
1. 只输出 JSON，不要解释。
2. roles 只放电影人物角色名、明确身份或具体发声物体名，优先真实角色名。
3. 不要输出演员姓名，除非资料明确显示演员本人就是角色。
4. 不要输出“原声”“未知角色”“角色1”“路人”“男主”“女主”这类模糊占位。

联网资料：
{web_text or "未获取到网页资料"}

字幕片段：
{sample[:2600]}

输出格式：
{{"roles":["角色名1","角色名2"]}}"""
        try:
            role_count = max(1, len(roles), min(len(lines or []), len(snippets or [])))
            # The parser accepts role labels up to twelve characters.  This
            # is an output-format bound, not a token quota, and keeps the
            # schema wide enough for a newly discovered role name.
            role_name_chars = max(
                12,
                *[len(str(role or "").strip()) for role in roles if str(role or "").strip()],
            )
            output_shape = {"roles": ["x" * role_name_chars for _ in range(role_count)]}
            output_length_contract, output_max_tokens = subtitle_compact_json_output_plan(
                output_shape,
                model=selected_model,
                task_kind="subtitle_dialogue_marker",
                source="subtitle_role_candidates_json",
            )
            response_format = {
                "type": "json_schema",
                "json_schema": {
                    "name": "subtitle_role_candidates",
                    "strict": True,
                    "schema": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["roles"],
                        "properties": {
                            "roles": {
                                "type": "array",
                                "minItems": 1,
                                "maxItems": role_count,
                                "items": {"type": "string", "maxLength": role_name_chars},
                            }
                        },
                    },
                },
            }
            response = ai.chat(
                [
                    {"role": "system", "content": "你是电影角色资料整理助手，只输出 JSON。"},
                    {"role": "user", "content": prompt},
                ],
                retries=1,
                retry_delays=(2.0,),
                temperature=0.0,
                max_tokens=output_max_tokens,
                model=selected_model,
                task_kind="subtitle_dialogue",
                response_format=response_format,
                output_length_contract=output_length_contract,
            )
            raw = ai.api.extract_text(response)
            match = re.search(r"\{[\s\S]*\}", str(raw or ""))
            if match:
                data = json.loads(match.group(0))
                for role in data.get("roles", []):
                    add_role(role)
        except Exception:
            pass
        return dedupe_role_candidates(roles)

    def format_subtitle_role_context_for_prompt(self, role_context):
        role_context = role_context or {}
        roles = [role for role in role_context.get("roles", []) if role and not self.is_unknown_dialogue_role(role)]
        role_lines = "\n".join(f"- {role}" for role in roles[:24]) or "未获取到可靠角色名候选；如果没有字幕、声音或画面证据确认具体角色，保持未标注，不要猜测姓名。"
        snippet_lines = []
        for item in role_context.get("snippets", [])[:4]:
            snippet_lines.append(f"来源：{item.get('source', '')}\n{item.get('text', '')[:520]}")
        return f"""联网角色候选：
{role_lines}

联网资料摘录：
{chr(10).join(snippet_lines) if snippet_lines else "无"}"""

    def format_subtitle_audio_evidence_for_prompt(self, audio_evidence=None):
        audio_evidence = audio_evidence or {}
        status = audio_evidence.get("status", "未启用音频核对证据")
        if not self.subtitle_audio_evidence_enabled(audio_evidence):
            return f"""音频核对证据：
状态：{status}
当前分块：无可用音频证据。"""
        return f"""音频核对证据：
状态：{status}
当前分块音频证据行：{audio_evidence.get('start', 0)}-{audio_evidence.get('end', 0)} / 共 {audio_evidence.get('line_count', 0)} 行
说明：音频证据用来辅助核对字幕是否出现在原声音轨附近，但不能单独证明它是电影人物对白。
{audio_evidence.get('text', '')}"""
