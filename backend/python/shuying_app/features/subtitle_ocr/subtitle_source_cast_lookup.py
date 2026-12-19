"""Resolve an unnamed work from literal source names, never a guessed title."""
from collections.abc import Callable, Mapping, Sequence
from html.parser import HTMLParser
import re
from typing import Any
from urllib.parse import urlencode

from .subtitle_public_cast_lookup import (
    MAX_HTML_CHARS, MAX_ROWS, WIKIPEDIA_API_ENDPOINT, parse_cast_tables,
)

VERSION = "subtitle-source-cast-v1"
SEARCH_LIMIT = 20
NAME_PATTERN = re.compile(r"[\u3400-\u9fffA-Za-z0-9·]{2,12}")
SCREEN_CATEGORY = re.compile(r"(?:电视剧(?:集)?|電視劇(?:集)?|电影|電影)$")


class _Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.values = []
        self.parts = None

    def handle_starttag(self, tag, attrs):
        if tag == "p":
            self.parts = []

    def handle_data(self, data):
        if self.parts is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "p" and self.parts is not None:
            self.values.append("".join(self.parts).strip())
            self.parts = None


def lookup_public_cast_by_source_roles(
    roles: Sequence[str], source_lines: Sequence[str], request: Callable[[dict[str, Any]], Any],
) -> dict[str, Any]:
    """Read both Chinese variants and all bounded candidates before selecting.

    Search membership is not identity evidence. Only a single screen work whose
    explicit cast table contains both literal source names supplies a catalogue.
    Incomplete, ambiguous or failed queries never select the first result.
    """
    lines = [re.sub(r"\s+", "", str(line)) for line in source_lines]
    hits = {role: sum(line.count(role) for line in lines)
            for role in roles if isinstance(role, str) and NAME_PATTERN.fullmatch(role)}
    names = sorted((role for role, count in hits.items() if count), key=lambda role: (-hits[role], role))[:2]

    def unavailable(reason):
        return {"version": VERSION, "available": False, "reason": reason, "roles": [], "sourceNames": names}

    if len(names) != 2:
        return unavailable("source_names_insufficient")

    def read(**params):
        payload = request({"url": WIKIPEDIA_API_ENDPOINT,
                           "params": {"format": "json", "formatversion": 2, **params}})
        if not isinstance(payload, Mapping) or payload.get("error"):
            raise ValueError("invalid_response")
        return payload

    try:
        variants = []
        for variant in ("zh-cn", "zh-tw"):
            packet = read(action="parse", text="\n\n".join(names), contentmodel="wikitext", prop="text", variant=variant)
            parsed = packet.get("parse")
            html = parsed.get("text") if isinstance(parsed, Mapping) else None
            if not isinstance(html, str) or len(html) > MAX_HTML_CHARS:
                return unavailable("invalid_response")
            paragraphs = _Paragraphs()
            paragraphs.feed(html)
            paragraphs.close()
            converted = paragraphs.values
            if len(converted) != 2 or len(set(converted)) != 2 or not all(NAME_PATTERN.fullmatch(n) for n in converted):
                return unavailable("invalid_name_conversion")
            variants.append(converted)

        page_ids = set()
        # Separate, explicit AND queries: CirrusSearch OR groups are not ordinary
        # Boolean expressions and can silently broaden the search.
        queries = list(dict.fromkeys(' AND '.join('"' + n + '"' for n in pair) for pair in variants))
        for query in queries:
            packet = read(action="query", list="search", srsearch=query, srnamespace=0,
                          srlimit=SEARCH_LIMIT, srprop="", srinfo="totalhits", variant="zh-cn")
            found = packet.get("query")
            matches = found.get("search") if isinstance(found, Mapping) else None
            info = found.get("searchinfo") if isinstance(found, Mapping) else None
            total = info.get("totalhits") if isinstance(info, Mapping) else None
            if not isinstance(matches, list) or type(total) is not int:
                return unavailable("invalid_response")
            if packet.get("continue") or total != len(matches) or len(matches) > SEARCH_LIMIT:
                return unavailable("source_search_incomplete")
            for match in matches:
                if not isinstance(match, Mapping) or match.get("ns") != 0 or type(match.get("pageid")) is not int or match["pageid"] <= 0:
                    return unavailable("invalid_response")
                page_ids.add(match["pageid"])
        if not page_ids:
            return unavailable("source_work_not_found")

        packet = read(action="query", pageids="|".join(map(str, sorted(page_ids))),
                      prop="categories", cllimit=500, clshow="!hidden", variant="zh-cn")
        query = packet.get("query")
        pages = query.get("pages") if isinstance(query, Mapping) else None
        if packet.get("continue"):
            return unavailable("source_search_incomplete")
        if not isinstance(pages, list) or len(pages) != len(page_ids):
            return unavailable("invalid_response")
        if any(not isinstance(page, Mapping) for page in pages):
            return unavailable("invalid_response")
        if {page.get("pageid") for page in pages} != page_ids:
            return unavailable("page_identity_mismatch")

        catalogues = []
        for page in pages:
            if page.get("missing") or page.get("ns") != 0:
                return unavailable("page_identity_mismatch")
            categories = page.get("categories", [])
            if not isinstance(categories, list) or any(not isinstance(c, Mapping) for c in categories):
                return unavailable("invalid_response")
            if not any(SCREEN_CATEGORY.search(str(c.get("title") or "")) for c in categories):
                continue
            packet = read(action="parse", pageid=page["pageid"], prop="text", variant="zh-cn")
            parsed = packet.get("parse")
            if not isinstance(parsed, Mapping) or parsed.get("pageid") != page["pageid"]:
                return unavailable("page_identity_mismatch")
            html = parsed.get("text")
            if not isinstance(html, str) or len(html) > MAX_HTML_CHARS:
                return unavailable("source_cast_incomplete")
            cast = parse_cast_tables(html)
            if len(cast) >= MAX_ROWS:
                return unavailable("source_cast_incomplete")
            if not set(variants[0]).issubset({row["role"] for row in cast}):
                continue
            title = str(parsed.get("title") or "").strip()
            if not title:
                return unavailable("invalid_response")
            catalogues.append({"version": VERSION, "available": True, "reason": "ok",
                               "title": title, "pageId": str(page["pageid"]), "roles": cast,
                               "sourceNames": names, "matchedNames": variants[0],
                               "sourceUrl": "https://zh.wikipedia.org/wiki/" + urlencode({"": title})[1:]})
        if len(catalogues) != 1:
            return unavailable("source_work_ambiguous" if catalogues else "source_work_not_found")
        return catalogues[0]
    except ValueError:
        return unavailable("invalid_response")
    except OSError:
        # Match the public-catalogue transport contract: explicitly unavailable,
        # with no second request, alternate title or inferred catalogue.
        return unavailable("transport_error")
