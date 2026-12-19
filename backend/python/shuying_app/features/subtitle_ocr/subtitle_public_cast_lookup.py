# -*- coding: utf-8 -*-
"""Read a bounded character/actor table from an exact Chinese Wikipedia page.

The model may identify a work title from the complete transcript, but that
title is not itself permission to invent character names.  This module turns
an exact MediaWiki page into a small, transport-independent role catalogue.
Only tables that explicitly contain both a character and an actor column are
accepted.  Actor names are evidence for face recognition; callers must expose
the character name, never the actor name, in subtitles.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Mapping
from html.parser import HTMLParser
from typing import Any
from urllib.parse import unquote, urlencode


WIKIPEDIA_API_ENDPOINT = "https://zh.wikipedia.org/w/api.php"
SUBTITLE_PUBLIC_CAST_LOOKUP_VERSION = "subtitle-public-cast-lookup-v4"
MAX_HTML_CHARS = 2_000_000
MAX_ROWS = 160


def _clean(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or ""))
    text = re.sub(r"\[[0-9A-Za-z一二三四五六七八九十\-–—]+\]", "", text)
    text = re.sub(r"\s+", " ", text).strip(" \t\r\n:：|｜")
    return text[:120]


def _title_key(value: Any) -> str:
    return re.sub(r"[\s《》<>【】\[\]（）(){}“”\"'‘’·・:：/\\|_\-—–.,，。!！?？#]+", "", _clean(value)).casefold()


def _is_screen_title(candidate: str, work_title: str) -> bool:
    match = re.fullmatch(
        r"(.+?)\s*\((?:\d{4}年?)?(?:电视剧|電視劇|电影|電影|电视电影|電視電影|动画|動畫)\)",
        _clean(candidate),
    )
    return bool(match and _title_key(match.group(1)) == _title_key(work_title))


class _ScreenLinksParser(HTMLParser):
    def __init__(self, work_title: str) -> None:
        super().__init__(convert_charrefs=True)
        self.work_title = work_title
        self.titles: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.casefold() != "a":
            return
        href = str(dict(attrs).get("href") or "")
        if not href.startswith("/wiki/") or "#" in href or "?" in href:
            return
        title = unquote(href[len("/wiki/"):]).replace("_", " ")
        if _is_screen_title(title, self.work_title):
            self.titles.add(_clean(title))


def build_wikipedia_parse_request(title: str) -> dict[str, Any]:
    clean_title = _clean(title)
    if not clean_title or len(clean_title) > 80:
        raise ValueError("work title is empty or too long")
    params = {
        "action": "parse",
        "page": clean_title,
        "prop": "text",
        "format": "json",
        "formatversion": "2",
        "redirects": "1",
        "variant": "zh-cn",
        "origin": "*",
    }
    return {"url": WIKIPEDIA_API_ENDPOINT, "params": params}


class _TableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[str]]] = []
        self._table_depth = 0
        self._rows: list[list[str]] | None = None
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        tag = tag.casefold()
        if tag == "table":
            self._table_depth += 1
            if self._table_depth == 1:
                self._rows = []
        elif self._table_depth == 1 and tag == "tr":
            self._row = []
        elif self._table_depth == 1 and tag in {"th", "td"} and self._row is not None:
            self._cell = []
        elif self._cell is not None and tag in {"br", "hr"}:
            self._cell.append(" / ")

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.casefold()
        if self._table_depth == 1 and tag in {"th", "td"} and self._cell is not None:
            if self._row is not None:
                self._row.append(_clean("".join(self._cell)))
            self._cell = None
        elif self._table_depth == 1 and tag == "tr" and self._row is not None:
            if any(self._row) and self._rows is not None:
                self._rows.append(self._row)
            self._row = None
            self._cell = None
        elif tag == "table" and self._table_depth:
            if self._table_depth == 1 and self._rows:
                self.tables.append(self._rows)
            self._table_depth -= 1
            if self._table_depth == 0:
                self._rows = None
                self._row = None
                self._cell = None


def _column_index(headers: list[str], names: tuple[str, ...]) -> int | None:
    for index, header in enumerate(headers):
        compact = re.sub(r"\s+", "", header)
        if any(name in compact for name in names):
            return index
    return None


def parse_cast_tables(html: str) -> list[dict[str, str]]:
    source = str(html or "")
    if not source or len(source) > MAX_HTML_CHARS:
        return []
    parser = _TableParser()
    try:
        parser.feed(source)
        parser.close()
    except Exception:
        return []
    found: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for table in parser.tables:
        if len(table) < 2:
            continue
        header_index = None
        role_index = None
        actor_index = None
        description_index = None
        for row_index, row in enumerate(table[:4]):
            candidate_role = _column_index(row, ("角色", "剧中人物", "人物"))
            candidate_actor = _column_index(row, ("演员", "饰演者", "饰演"))
            if candidate_role is not None and candidate_actor is not None and candidate_role != candidate_actor:
                header_index, role_index, actor_index = row_index, candidate_role, candidate_actor
                description_index = _column_index(row, ("介绍", "简介", "身份", "人物关系", "备注", "備註"))
                break
        if header_index is None or role_index is None or actor_index is None:
            continue
        for row in table[header_index + 1 :]:
            if max(role_index, actor_index) >= len(row):
                continue
            raw_role = _clean(row[role_index])
            raw_actor = _clean(row[actor_index])
            if not raw_role or not raw_actor:
                continue
            # Cast cells often append editorial notes to a linked name.
            # Keep those notes as evidence, not as part of the identity key.
            # Split before alternate-name separators: notes can contain '/'.
            role_note = ""
            annotated_role = re.fullmatch(r"([^()]+?)\s*((?:\([^()]*\)\s*)+)", raw_role)
            if annotated_role:
                raw_role = annotated_role.group(1).strip()
                role_note = annotated_role.group(2).strip()
            role = re.split(r"[/／、；;]", raw_role, maxsplit=1)[0].strip()
            actor = re.split(r"[/／、；;]", raw_actor, maxsplit=1)[0].strip()
            if not (1 < len(role) <= 24 and 1 < len(actor) <= 24):
                continue
            if any(word in role for word in ("角色", "演员", "配音")) or any(word in actor for word in ("演员", "饰演")):
                continue
            key = (role.casefold(), actor.casefold())
            if key in seen:
                continue
            seen.add(key)
            item = {"role": role, "actor": actor}
            description_parts = [role_note] if role_note else []
            if description_index is not None and description_index < len(row):
                description = _clean(row[description_index])
                if description:
                    description_parts.append(description)
            if description_parts:
                item["description"] = "；".join(description_parts)
            found.append(item)
            if len(found) >= MAX_ROWS:
                return found
    return found


def lookup_public_cast(title: str, request: Callable[[dict[str, Any]], Any]) -> dict[str, Any]:
    """Resolve a work's linked screen page without selecting an ambiguous version."""

    def unavailable(reason: str) -> dict[str, Any]:
        return {"version": SUBTITLE_PUBLIC_CAST_LOOKUP_VERSION, "available": False, "reason": reason, "roles": []}

    def read_page(page_title: str, identity: Mapping[str, Any] | None = None) -> tuple[Mapping[str, Any] | None, str]:
        try:
            packet = build_wikipedia_parse_request(page_title)
        except ValueError:
            return None, "invalid_title"
        if identity is None:
            # Content variant changes rendered Chinese, not the registered page
            # name. Resolve the requested title once, then parse that exact ID.
            try:
                resolved = request({"url": WIKIPEDIA_API_ENDPOINT, "params": {
                    "action": "query", "titles": packet["params"]["page"],
                    "converttitles": "1", "redirects": "1", "format": "json", "formatversion": "2",
                }})
            except Exception:
                return None, "transport_error"
            query = resolved.get("query") if isinstance(resolved, Mapping) else None
            pages = query.get("pages") if isinstance(query, Mapping) else None
            if not isinstance(pages, list) or len(pages) != 1:
                return None, "invalid_response"
            identity = pages[0]
            aliases: dict[str, str] = {}
            for field in ("normalized", "converted", "redirects"):
                records = query.get(field, [])
                if not isinstance(records, list):
                    return None, "invalid_response"
                for record in records:
                    if not isinstance(record, Mapping) or not all(
                        isinstance(record.get(key), str) and record[key] for key in ("from", "to")
                    ):
                        return None, "invalid_response"
                    source, target = record["from"], record["to"]
                    if source in aliases and aliases[source] != target:
                        return None, "title_mismatch"
                    if source != target:
                        aliases[source] = target
            registered_title = packet["params"]["page"]
            visited: set[str] = set()
            while registered_title in aliases:
                if registered_title in visited:
                    return None, "title_mismatch"
                visited.add(registered_title)
                registered_title = aliases[registered_title]
            if not isinstance(identity, Mapping) or _title_key(identity.get("title")) != _title_key(registered_title):
                return None, "title_mismatch"
        if not isinstance(identity, Mapping) or identity.get("missing"):
            return None, "page_not_found"
        if identity.get("ns") != 0 or type(identity.get("pageid")) is not int or identity["pageid"] <= 0:
            return None, "invalid_response"
        packet["params"].pop("page")
        packet["params"]["pageid"] = identity["pageid"]
        try:
            payload = request(packet)
        except Exception:
            return None, "transport_error"
        if not isinstance(payload, Mapping):
            return None, "invalid_response"
        parsed_page = payload.get("parse")
        if not isinstance(parsed_page, Mapping):
            return None, "page_not_found"
        if (_title_key(parsed_page.get("title")) != _title_key(identity.get("title"))
                or parsed_page.get("pageid") != identity["pageid"]):
            return None, "title_mismatch"
        return parsed_page, "ok"

    def page_html(page: Mapping[str, Any]) -> str:
        node = page.get("text")
        return str((node.get("*") if isinstance(node, Mapping) else node) or "")

    parsed, reason = read_page(title)
    if parsed is None:
        return unavailable(reason)
    html = page_html(parsed)
    roles = parse_cast_tables(html)
    if len(roles) < 2 and len(html) <= MAX_HTML_CHARS:
        # A valid exact-title page can describe the source novel. Follow only
        # its explicit same-work screen links, resolving redirect aliases by
        # page ID before choosing anything. This never runs on request errors.
        canonical_title = _clean(parsed.get("title"))
        links = _ScreenLinksParser(canonical_title)
        links.feed(html)
        links.close()
        if len(links.titles) > 8:
            return unavailable("screen_title_ambiguous")
        if links.titles:
            try:
                resolved = request({"url": WIKIPEDIA_API_ENDPOINT, "params": {
                    "action": "query", "titles": "|".join(sorted(links.titles)),
                    "redirects": "1", "format": "json", "formatversion": "2", "variant": "zh-cn",
                }})
            except Exception:
                return unavailable("transport_error")
            query = resolved.get("query") if isinstance(resolved, Mapping) else None
            pages = query.get("pages") if isinstance(query, Mapping) else None
            if not isinstance(pages, list) or not pages:
                return unavailable("invalid_response")
            if len(pages) != 1:
                return unavailable("screen_title_ambiguous")
            page = pages[0]
            if not isinstance(page, Mapping) or page.get("missing") or page.get("ns") != 0 or not page.get("pageid"):
                return unavailable("screen_title_unresolved")
            resolved_title = _clean(page.get("title"))
            if not _is_screen_title(resolved_title, canonical_title):
                return unavailable("title_mismatch")
            parsed, reason = read_page(resolved_title, page)
            if parsed is None:
                return unavailable(reason)
            if str(parsed.get("pageid")) != str(page["pageid"]):
                return unavailable("title_mismatch")
            roles = parse_cast_tables(page_html(parsed))
    if len(roles) < 2:
        return unavailable("cast_table_missing")
    returned_title = _clean(parsed.get("title"))
    return {
        "version": SUBTITLE_PUBLIC_CAST_LOOKUP_VERSION,
        "available": True,
        "reason": "ok",
        "title": returned_title,
        "requestedTitle": _clean(title),
        "pageId": str(parsed.get("pageid") or ""),
        "sourceUrl": f"https://zh.wikipedia.org/wiki/{urlencode({'': returned_title})[1:]}",
        "roles": roles,
    }


__all__ = [
    "SUBTITLE_PUBLIC_CAST_LOOKUP_VERSION",
    "WIKIPEDIA_API_ENDPOINT",
    "build_wikipedia_parse_request",
    "lookup_public_cast",
    "parse_cast_tables",
]
