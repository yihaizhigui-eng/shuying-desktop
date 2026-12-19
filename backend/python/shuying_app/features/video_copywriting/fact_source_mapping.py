# -*- coding: utf-8 -*-
"""Model-authored fact-source maps for video-copywriting scripts."""

from __future__ import annotations

import json
import hashlib
import re
import unicodedata
from pathlib import Path


SCRIPT_FACT_SOURCE_MAP_VERSION = "2026-08-14-model-authored-fact-sources-v1"


def _resolve_evidence_dir(project_evidence_path):
    path_text = str(project_evidence_path or "").strip()
    if not path_text:
        return None
    path = Path(path_text)
    return path.parent if path.suffix else path


def _read_track_entries(evidence_dir, filename):
    if not evidence_dir:
        return []
    path = Path(evidence_dir) / filename
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig", errors="replace") or "{}")
    except (OSError, json.JSONDecodeError):
        return []
    entries = payload.get("entries") if isinstance(payload, dict) else []
    return [item for item in entries or [] if isinstance(item, dict)]


def _fact_source_text(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return " / ".join(filter(None, (_fact_source_text(item) for item in value)))
    if isinstance(value, dict):
        return " / ".join(
            filter(
                None,
                (
                    _fact_source_text(value.get(key))
                    for key in ("text", "sentence", "narrative", "dialogue", "visual")
                ),
            )
        )
    return str(value).strip()


def _entry_catalog_line(entry):
    event_id = str(entry.get("event_id") or "").strip()
    if not event_id:
        return ""
    start_text = str(entry.get("start_text") or "").strip()
    end_text = str(entry.get("end_text") or "").strip()
    time_range = f"{start_text}-{end_text}".strip("-")
    parts = [event_id]
    if time_range:
        parts.append(time_range)
    return " | ".join(parts)


def build_video_copywriting_fact_source_catalog(project_evidence_path):
    """Return an ID/time index for the already supplied final story track."""

    evidence_dir = _resolve_evidence_dir(project_evidence_path)
    entries = _read_track_entries(evidence_dir, "final_story_track.json")
    lines = [line for line in (_entry_catalog_line(entry) for entry in entries) if line]
    return {
        "version": SCRIPT_FACT_SOURCE_MAP_VERSION,
        "evidence_dir": str(evidence_dir or ""),
        "track": "final_story_track",
        "entry_count": len(lines),
        "event_ids": [
            str(entry.get("event_id") or "").strip()
            for entry in entries
            if str(entry.get("event_id") or "").strip()
        ],
        "text": "\n".join(lines),
    }


def normalize_video_copywriting_fact_sources(value):
    normalized = []
    for item in value or []:
        if not isinstance(item, dict):
            continue
        script_quote = str(item.get("script_quote") or "").strip()
        source_event_ids = []
        for event_id in item.get("source_event_ids") or []:
            event_id = str(event_id or "").strip()
            if event_id and event_id not in source_event_ids:
                source_event_ids.append(event_id)
        if script_quote or source_event_ids:
            normalized.append(
                {
                    "script_quote": script_quote,
                    "source_event_ids": source_event_ids,
                }
            )
    return normalized


def validate_video_copywriting_fact_sources(script, fact_sources, project_evidence_path):
    """Validate literal script quotes and source IDs without semantic guessing."""

    script = str(script or "")
    evidence_dir = _resolve_evidence_dir(project_evidence_path)
    known_entries = {}
    for filename, track in (
        ("final_story_track.json", "final_story_track"),
        ("writing_event_track.json", "writing_event_track"),
    ):
        for entry in _read_track_entries(evidence_dir, filename):
            event_id = str(entry.get("event_id") or "").strip()
            if event_id:
                known_entries[event_id] = {"track": track, **entry}

    normalized = normalize_video_copywriting_fact_sources(fact_sources)
    valid = []
    invalid = []
    covered_spans = []
    for item in normalized:
        script_quote = item["script_quote"]
        event_ids = item["source_event_ids"]
        unknown_ids = [event_id for event_id in event_ids if event_id not in known_entries]
        quote_start = script.find(script_quote) if script_quote else -1
        quote_occurrences = script.count(script_quote) if script_quote else 0
        reasons = []
        if quote_start < 0:
            reasons.append("script_quote_not_verbatim")
        elif quote_occurrences > 1:
            reasons.append("script_quote_ambiguous")
        if not event_ids:
            reasons.append("source_event_ids_empty")
        if unknown_ids:
            reasons.append("unknown_source_event_ids")
        record = {
            **item,
            "script_quote_occurrences": quote_occurrences,
            "unknown_source_event_ids": unknown_ids,
            "source_records": [known_entries[event_id] for event_id in event_ids if event_id in known_entries],
        }
        if reasons:
            record["reasons"] = reasons
            invalid.append(record)
            continue
        record["script_start"] = quote_start
        record["script_end"] = quote_start + len(script_quote)
        valid.append(record)
        covered_spans.append((record["script_start"], record["script_end"]))

    covered_indexes = set()
    for start, end in covered_spans:
        covered_indexes.update(range(max(start, 0), max(end, 0)))
    script_content_indexes = {
        index
        for index, char in enumerate(script)
        if not char.isspace()
        and not unicodedata.category(char).startswith(("P", "Z", "C"))
    }
    covered_content = len(script_content_indexes.intersection(covered_indexes))
    coverage_ratio = covered_content / max(len(script_content_indexes), 1)
    return {
        "version": SCRIPT_FACT_SOURCE_MAP_VERSION,
        "source": "model_authored_fact_sources",
        "script_hash": hashlib.sha1(script.encode("utf-8", errors="ignore")).hexdigest()[:16],
        "project_evidence_path": str(project_evidence_path or ""),
        "evidence_dir": str(evidence_dir or ""),
        "known_event_count": len(known_entries),
        "submitted_mapping_count": len(normalized),
        "valid_mapping_count": len(valid),
        "invalid_mapping_count": len(invalid),
        "quote_character_coverage_ratio": round(coverage_ratio, 4),
        "ok": bool(script and known_entries and valid and not invalid),
        "valid_mappings": valid,
        "invalid_mappings": invalid,
    }
