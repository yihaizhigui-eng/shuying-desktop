# -*- coding: utf-8 -*-
"""Bounded, transport-injected Wikidata metadata for subtitle identities.

The subtitle role resolver needs a *canonical* catalogue of roles when it
tries to turn visual evidence such as "yellow-uniform player" into a role
name.  Search result snippets and model memory are not canonical evidence, so
this module accepts a catalogue only after all of the following are true:

* the supplied title exactly matches one, and only one, Wikidata item label or
  alias;
* the selected item is returned again by ``wbgetentities``;
* its ``P161`` cast statements and their ``P453`` character-role qualifiers
  are represented by concrete item IDs; and
* every referenced actor/role item is returned with a safe label.

It deliberately owns no HTTP client, credentials, logging, cache, or retry
policy.  The caller supplies ``request(packet)`` and is responsible for the
network boundary.  This makes the data parser repeatable in tests and prevents
this low-level module from reading, retaining, or accidentally logging API
credentials.

Official API implementation references:
https://github.com/wikimedia/mediawiki-extensions-Wikibase/blob/master/repo/includes/Api/SearchEntities.php
https://github.com/wikimedia/mediawiki-extensions-Wikibase/blob/master/repo/includes/Api/GetEntities.php
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from typing import Any
from urllib.parse import urlparse


SUBTITLE_IDENTITY_METADATA_LOOKUP_VERSION = "subtitle-identity-metadata-lookup-v1"
WIKIDATA_API_ENDPOINT = "https://www.wikidata.org/w/api.php"
WIKIDATA_CAST_MEMBER_PROPERTY = "P161"
WIKIDATA_CHARACTER_ROLE_PROPERTY = "P453"

DEFAULT_LANGUAGE = "zh"
FALLBACK_LANGUAGE = "en"
MAX_TITLE_LENGTH = 120
MAX_NAME_LENGTH = 100
MAX_ALIASES = 24
MAX_SEARCH_RESULTS = 8
MAX_CAST_STATEMENTS = 120
MAX_RELATED_ENTITIES = 240

_ITEM_ID_RE = re.compile(r"^Q\d{1,12}$")
_WHITESPACE_RE = re.compile(r"\s+")
_TITLE_COMPARISON_RE = re.compile(r"[\s\-‐‑‒–—―_.,，。·…:：;'\"“”‘’()（）\[\]【】{}]+")
_UNSAFE_TEXT_RE = re.compile(r"[<>`\\]")


def _empty_result(reason: str, *, truncated: bool = False) -> dict[str, Any]:
    """Return the only failure shape that callers may use as a fallback.

    The result deliberately excludes exception messages and raw provider
    payloads: either could contain credentials supplied by an injected
    transport, and neither is safe evidence for a role label.
    """

    return {
        "version": SUBTITLE_IDENTITY_METADATA_LOOKUP_VERSION,
        "provider": "wikidata",
        "available": False,
        "reason": reason,
        "truncated": bool(truncated),
        "title": {"entityId": "", "name": "", "aliases": []},
        "cast": [],
        "roleCatalog": [],
    }


def _safe_text(value: Any, *, maximum: int) -> str:
    """Accept plain display text only; do not propagate remote markup/control text."""

    if not isinstance(value, str):
        return ""
    text = unicodedata.normalize("NFKC", value).replace("\u200b", "").replace("\ufeff", "")
    text = _WHITESPACE_RE.sub(" ", text).strip()
    if not text or len(text) > maximum or _UNSAFE_TEXT_RE.search(text):
        return ""
    if any(unicodedata.category(char).startswith("C") for char in text):
        return ""
    return text


def _title_key(value: Any) -> str:
    text = _safe_text(value, maximum=MAX_TITLE_LENGTH)
    if not text:
        return ""
    return _TITLE_COMPARISON_RE.sub("", text).casefold()


def _is_item_id(value: Any) -> bool:
    return isinstance(value, str) and bool(_ITEM_ID_RE.fullmatch(value.strip()))


def _normalise_item_ids(values: Iterable[Any]) -> list[str]:
    """Dedupe and sort item IDs to make generated request packets stable."""

    found = {str(value).strip() for value in values if _is_item_id(value)}
    return sorted(found, key=lambda item_id: (int(item_id[1:]), item_id))


def _valid_endpoint(endpoint: Any) -> str:
    text = str(endpoint or "").strip()
    parsed = urlparse(text)
    if (
        parsed.scheme != "https"
        or parsed.hostname != "www.wikidata.org"
        or parsed.path != "/w/api.php"
        or parsed.query
        or parsed.fragment
    ):
        return ""
    return text


def build_wikidata_search_request(
    title: str,
    *,
    endpoint: str = WIKIDATA_API_ENDPOINT,
    language: str = DEFAULT_LANGUAGE,
    limit: int = MAX_SEARCH_RESULTS,
) -> dict[str, Any]:
    """Build a credential-free ``wbsearchentities`` request packet.

    ``request(packet)`` gets this dictionary verbatim.  A production caller
    can map it to ``requests.get(packet['url'], params=packet['params'])``;
    tests can simply return a mapping.  No auth headers or credentials belong
    in this contract because Wikidata's public entity API does not require
    them for this lookup.
    """

    query = _safe_text(title, maximum=MAX_TITLE_LENGTH)
    if not query or not _title_key(query):
        raise ValueError("title must be safe non-empty display text")
    trusted_endpoint = _valid_endpoint(endpoint)
    if not trusted_endpoint:
        raise ValueError("endpoint must be the official HTTPS Wikidata API")
    requested_language = _safe_text(language, maximum=12) or DEFAULT_LANGUAGE
    bounded_limit = max(1, min(int(limit), MAX_SEARCH_RESULTS))
    return {
        "url": trusted_endpoint,
        "params": {
            "action": "wbsearchentities",
            "search": query,
            "language": requested_language,
            "type": "item",
            "limit": bounded_limit,
            "format": "json",
            "formatversion": "2",
            "origin": "*",
        },
    }


def build_wikidata_entities_request(
    entity_ids: Iterable[str],
    *,
    endpoint: str = WIKIDATA_API_ENDPOINT,
) -> dict[str, Any]:
    """Build a bounded, credential-free ``wbgetentities`` request packet."""

    ids = _normalise_item_ids(entity_ids)
    if not ids:
        raise ValueError("at least one Wikidata item ID is required")
    if len(ids) > MAX_RELATED_ENTITIES:
        raise ValueError("too many Wikidata item IDs")
    trusted_endpoint = _valid_endpoint(endpoint)
    if not trusted_endpoint:
        raise ValueError("endpoint must be the official HTTPS Wikidata API")
    return {
        "url": trusted_endpoint,
        "params": {
            "action": "wbgetentities",
            "ids": "|".join(ids),
            "props": "labels|aliases|claims",
            "languages": f"{DEFAULT_LANGUAGE}|{FALLBACK_LANGUAGE}",
            "format": "json",
            "formatversion": "2",
            "origin": "*",
        },
    }


def _request_mapping(request: Callable[[dict[str, Any]], Any], packet: dict[str, Any]) -> Mapping[str, Any] | None:
    """Call the injected boundary without leaking a transport exception."""

    try:
        payload = request({"url": packet["url"], "params": dict(packet["params"])})
    except Exception:
        return None
    return payload if isinstance(payload, Mapping) else None


def _entity_id_from_snak(value: Any) -> str:
    if not isinstance(value, Mapping) or value.get("snaktype") != "value":
        return ""
    data_value = value.get("datavalue")
    if not isinstance(data_value, Mapping) or data_value.get("type") != "wikibase-entityid":
        return ""
    entity = data_value.get("value")
    entity_id = entity.get("id") if isinstance(entity, Mapping) else ""
    return str(entity_id).strip() if _is_item_id(entity_id) else ""


def _term_value(value: Any) -> str:
    if not isinstance(value, Mapping):
        return ""
    return _safe_text(value.get("value"), maximum=MAX_NAME_LENGTH)


def _entity_label_and_aliases(entity: Any) -> tuple[str, list[str]] | None:
    """Return only zh/en canonical terms from one ``wbgetentities`` item."""

    if not isinstance(entity, Mapping) or entity.get("type") != "item":
        return None
    labels = entity.get("labels")
    if not isinstance(labels, Mapping):
        return None
    name = ""
    for language in (DEFAULT_LANGUAGE, FALLBACK_LANGUAGE):
        candidate = _term_value(labels.get(language))
        if candidate:
            name = candidate
            break
    if not name:
        return None
    aliases_node = entity.get("aliases")
    aliases: list[str] = []
    seen = {name.casefold()}
    if isinstance(aliases_node, Mapping):
        for language in (DEFAULT_LANGUAGE, FALLBACK_LANGUAGE):
            entries = aliases_node.get(language)
            if not isinstance(entries, list):
                continue
            for entry in entries:
                alias = _term_value(entry)
                key = alias.casefold()
                if alias and key not in seen:
                    aliases.append(alias)
                    seen.add(key)
                if len(aliases) >= MAX_ALIASES:
                    return name, aliases
    return name, aliases


def _entity_from_response(payload: Mapping[str, Any] | None, entity_id: str) -> Mapping[str, Any] | None:
    """Fetch only the entity requested by ID; never trust an arbitrary key."""

    if not isinstance(payload, Mapping):
        return None
    entities = payload.get("entities")
    if not isinstance(entities, Mapping):
        return None
    entity = entities.get(entity_id)
    if not isinstance(entity, Mapping):
        return None
    returned_id = entity.get("id")
    if returned_id not in (None, "") and str(returned_id).strip() != entity_id:
        return None
    return entity


def _title_search_matches(payload: Mapping[str, Any] | None, title: str) -> tuple[str, str]:
    """Return one exact title match, or a stable failure reason.

    We intentionally do not accept search ranking, descriptions, or fuzzy
    matching as title confirmation: any of those could bind a video to the
    wrong work and make otherwise valid P453 roles incorrect.
    """

    if not isinstance(payload, Mapping) or not isinstance(payload.get("search"), list):
        return "", "invalid_search_response"
    query_key = _title_key(title)
    matches: list[str] = []
    for raw_entry in payload["search"][:MAX_SEARCH_RESULTS]:
        if not isinstance(raw_entry, Mapping):
            continue
        entity_id = str(raw_entry.get("id") or "").strip()
        if not _is_item_id(entity_id):
            continue
        candidates = [raw_entry.get("label")]
        aliases = raw_entry.get("aliases")
        if isinstance(aliases, list):
            candidates.extend(aliases[:MAX_ALIASES])
        if any(_title_key(candidate) == query_key for candidate in candidates):
            if entity_id not in matches:
                matches.append(entity_id)
    if len(matches) == 1:
        return matches[0], "ok"
    if len(matches) > 1:
        return "", "ambiguous_title_match"
    return "", "title_not_matched"


def _cast_claims(work_entity: Mapping[str, Any]) -> tuple[list[dict[str, Any]], bool] | None:
    """Extract actor IDs and P453 IDs from trusted-shaped statement data."""

    claims = work_entity.get("claims")
    if not isinstance(claims, Mapping):
        return None
    statements = claims.get(WIKIDATA_CAST_MEMBER_PROPERTY, [])
    if not isinstance(statements, list):
        return None
    truncated = len(statements) > MAX_CAST_STATEMENTS
    by_actor: dict[str, list[str]] = {}
    actor_order: list[str] = []
    for statement in statements[:MAX_CAST_STATEMENTS]:
        if not isinstance(statement, Mapping):
            continue
        if str(statement.get("rank") or "").strip().casefold() == "deprecated":
            continue
        actor_id = _entity_id_from_snak(statement.get("mainsnak"))
        if not actor_id:
            continue
        if actor_id not in by_actor:
            by_actor[actor_id] = []
            actor_order.append(actor_id)
        qualifiers = statement.get("qualifiers")
        role_snaks = qualifiers.get(WIKIDATA_CHARACTER_ROLE_PROPERTY, []) if isinstance(qualifiers, Mapping) else []
        if not isinstance(role_snaks, list):
            continue
        for role_snak in role_snaks:
            role_id = _entity_id_from_snak(role_snak)
            if role_id and role_id not in by_actor[actor_id]:
                by_actor[actor_id].append(role_id)
    return ([{"actorId": actor_id, "roleIds": by_actor[actor_id]} for actor_id in actor_order], truncated)


def _related_ids(cast_rows: list[dict[str, Any]]) -> list[str]:
    return _normalise_item_ids(
        item_id
        for cast_row in cast_rows
        for item_id in [cast_row.get("actorId"), *(cast_row.get("roleIds") or [])]
    )


def _related_term_catalog(
    payload: Mapping[str, Any] | None,
    related_ids: list[str],
) -> dict[str, tuple[str, list[str]]] | None:
    values: dict[str, tuple[str, list[str]]] = {}
    for entity_id in related_ids:
        entity = _entity_from_response(payload, entity_id)
        terms = _entity_label_and_aliases(entity)
        if not entity or not terms:
            return None
        values[entity_id] = terms
    return values


def _build_catalog(cast_skeleton: list[dict[str, Any]], terms: Mapping[str, tuple[str, list[str]]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    cast: list[dict[str, Any]] = []
    role_to_actor_ids: dict[str, list[str]] = {}
    role_order: list[str] = []
    for row in cast_skeleton:
        actor_id = str(row["actorId"])
        actor_name, actor_aliases = terms[actor_id]
        role_ids = [str(role_id) for role_id in row["roleIds"] if str(role_id) in terms]
        cast.append(
            {
                "actorId": actor_id,
                "name": actor_name,
                "aliases": list(actor_aliases),
                "roleIds": role_ids,
            }
        )
        for role_id in role_ids:
            if role_id not in role_to_actor_ids:
                role_to_actor_ids[role_id] = []
                role_order.append(role_id)
            if actor_id not in role_to_actor_ids[role_id]:
                role_to_actor_ids[role_id].append(actor_id)
    role_catalog = [
        {
            "roleId": role_id,
            "name": terms[role_id][0],
            "aliases": list(terms[role_id][1]),
            "actorIds": role_to_actor_ids[role_id],
        }
        for role_id in role_order
    ]
    return cast, role_catalog


def lookup_subtitle_identity_metadata(
    title: str,
    request: Callable[[dict[str, Any]], Any],
    *,
    endpoint: str = WIKIDATA_API_ENDPOINT,
) -> dict[str, Any]:
    """Lookup a safe title/cast/role catalogue through an injected transport.

    The function makes at most three small public-API calls: title search,
    work entity, and a batched actor/role entity query.  No user selection is
    needed.  On uncertainty or malformed data the complete result becomes an
    empty catalogue so the caller can retain its existing visual/text fallback.
    """

    if not callable(request):
        raise TypeError("metadata request transport must be callable")
    safe_title = _safe_text(title, maximum=MAX_TITLE_LENGTH)
    if not safe_title or not _title_key(safe_title):
        return _empty_result("invalid_title")
    if not _valid_endpoint(endpoint):
        return _empty_result("invalid_endpoint")

    try:
        search_packet = build_wikidata_search_request(safe_title, endpoint=endpoint)
    except (TypeError, ValueError):
        return _empty_result("invalid_title")
    search_payload = _request_mapping(request, search_packet)
    if search_payload is None:
        return _empty_result("transport_error")
    work_id, search_reason = _title_search_matches(search_payload, safe_title)
    if not work_id:
        return _empty_result(search_reason)

    work_packet = build_wikidata_entities_request([work_id], endpoint=endpoint)
    work_payload = _request_mapping(request, work_packet)
    if work_payload is None:
        return _empty_result("transport_error")
    work_entity = _entity_from_response(work_payload, work_id)
    title_terms = _entity_label_and_aliases(work_entity)
    if not work_entity or not title_terms or _title_key(safe_title) not in {
        _title_key(title_terms[0]),
        *(_title_key(alias) for alias in title_terms[1]),
    }:
        return _empty_result("invalid_work_entity")
    extracted = _cast_claims(work_entity)
    if extracted is None:
        return _empty_result("invalid_work_entity")
    cast_skeleton, truncated = extracted
    if len(cast_skeleton) > MAX_RELATED_ENTITIES:
        return _empty_result("metadata_limit_exceeded", truncated=True)
    related_ids = _related_ids(cast_skeleton)
    if len(related_ids) > MAX_RELATED_ENTITIES:
        return _empty_result("metadata_limit_exceeded", truncated=truncated)

    terms: dict[str, tuple[str, list[str]]] = {}
    if related_ids:
        related_packet = build_wikidata_entities_request(related_ids, endpoint=endpoint)
        related_payload = _request_mapping(request, related_packet)
        if related_payload is None:
            return _empty_result("transport_error", truncated=truncated)
        parsed_terms = _related_term_catalog(related_payload, related_ids)
        if parsed_terms is None:
            return _empty_result("invalid_related_entities", truncated=truncated)
        terms = parsed_terms

    cast, role_catalog = _build_catalog(cast_skeleton, terms)
    return {
        "version": SUBTITLE_IDENTITY_METADATA_LOOKUP_VERSION,
        "provider": "wikidata",
        "available": True,
        "reason": "ok",
        "truncated": bool(truncated),
        "title": {"entityId": work_id, "name": title_terms[0], "aliases": title_terms[1]},
        "cast": cast,
        "roleCatalog": role_catalog,
    }


__all__ = [
    "DEFAULT_LANGUAGE",
    "FALLBACK_LANGUAGE",
    "SUBTITLE_IDENTITY_METADATA_LOOKUP_VERSION",
    "WIKIDATA_API_ENDPOINT",
    "WIKIDATA_CAST_MEMBER_PROPERTY",
    "WIKIDATA_CHARACTER_ROLE_PROPERTY",
    "build_wikidata_entities_request",
    "build_wikidata_search_request",
    "lookup_subtitle_identity_metadata",
]
