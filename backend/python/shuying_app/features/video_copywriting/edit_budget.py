# -*- coding: utf-8 -*-
"""Local edit budget map for matching copywriting lines to source visuals."""

from __future__ import annotations

import csv
import json
import re
import threading
from collections import Counter
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

EDIT_BUDGET_VERSION = "shuying_edit_budget_v1"
EDIT_BUDGET_JSON_NAME = "shuying_edit_budget_map.json"
EDIT_BUDGET_CSV_NAME = "shuying_edit_budget_map.csv"
VOICEOVER_CHARS_PER_SECOND = 4.6
DIALOGUE_CHARS_PER_SECOND = 5.2
PRIMARY_VISUAL_TOLERANCE_SECONDS = 1.15
MAX_BROLL_RECOMMENDATIONS = 6
NARRATION_MATCH_THRESHOLD = 0.30

SCRIPT_DIALOGUE_RE = re.compile(r"^\s*[\[【]([^\]】\r\n]{1,36})[\]】]\s*(.+?)\s*$")
MATCH_CHAR_RE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9]")
SENTENCE_RE = re.compile(r"[^。！？!?；;]+[。！？!?；;]?")
TIMELINE_RANGE_RE = re.compile(
    r"^\s*\[(?P<start>\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?)\s*(?:->|-)\s*"
    r"(?P<end>\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?)\]\s*(?P<text>.+?)\s*$"
)


def _safe_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _round_seconds(value):
    return round(float(value or 0.0), 3)


def normalize_video_copywriting_edit_match_text(text):
    text = str(text or "")
    text = re.sub(r"[\[【][^\]】\r\n]{1,36}[\]】]", "", text)
    return "".join(MATCH_CHAR_RE.findall(text)).lower()


def count_video_copywriting_edit_chars(text):
    return len(MATCH_CHAR_RE.findall(str(text or "")))


def parse_video_copywriting_edit_dialogue_line(line):
    match = SCRIPT_DIALOGUE_RE.match(str(line or "").strip())
    if not match:
        return "", ""
    return match.group(1).strip(), match.group(2).strip()


def _coerce_text_list(value):
    if isinstance(value, list):
        items = value
    elif isinstance(value, tuple):
        items = list(value)
    elif value is None:
        items = []
    else:
        items = re.split(r"\s*/\s*|\n+", str(value))
    return [str(item or "").strip() for item in items if str(item or "").strip()]


def _join_event_texts(event):
    texts = []
    for key in (
        "sentence",
        "cut_text",
        "evidence_sentence",
        "text",
        "narrative",
        "visual",
        "shot",
        "dialogue",
    ):
        value = event.get(key) if isinstance(event, dict) else ""
        if isinstance(value, list):
            texts.extend(_coerce_text_list(value))
        elif value:
            texts.append(str(value))
    texts.extend(_coerce_text_list(event.get("dialogues") if isinstance(event, dict) else []))
    return " ".join(text.strip() for text in texts if text and text.strip())


def _event_summary(event, limit=120):
    if not isinstance(event, dict):
        return ""
    for key in ("sentence", "cut_text", "text", "narrative", "evidence_sentence"):
        value = event.get(key)
        if isinstance(value, str) and value.strip():
            text = re.sub(r"\s+", " ", value).strip()
            return text[:limit]
    dialogues = _coerce_text_list(event.get("dialogues") or event.get("dialogue"))
    if dialogues:
        return " / ".join(dialogues)[:limit]
    return ""


def _normalize_event(event, index):
    start = max(_safe_float(event.get("start"), 0.0), 0.0)
    end = max(_safe_float(event.get("end"), start), start)
    dialogues = _coerce_text_list(event.get("dialogues") or event.get("dialogue"))
    text = _join_event_texts(event)
    norm = normalize_video_copywriting_edit_match_text(text)
    dialogue_norms = [
        normalize_video_copywriting_edit_match_text(dialogue)
        for dialogue in dialogues
        if normalize_video_copywriting_edit_match_text(dialogue)
    ]
    visual_text = " ".join(
        str(event.get(key) or "").strip()
        for key in ("sentence", "cut_text", "text", "narrative", "visual", "shot")
        if str(event.get(key) or "").strip()
    )
    return {
        "index": index,
        "event_id": str(event.get("event_id") or event.get("id") or f"EV-{index + 1:04d}"),
        "start": start,
        "end": end,
        "duration": max(end - start, 0.0),
        "track_kind": str(event.get("track_kind") or event.get("event_kind") or ""),
        "event_kind": str(event.get("event_kind") or ""),
        "sentence": str(event.get("sentence") or event.get("cut_text") or "").strip(),
        "summary": _event_summary(event),
        "text": text,
        "norm": norm,
        "dialogues": dialogues,
        "dialogue_norms": dialogue_norms,
        "source_event_ids": [
            str(item)
            for item in _coerce_text_list(event.get("source_event_ids"))
        ],
        "split_from_event_id": str(event.get("split_from_event_id") or ""),
        "video_pic": _coerce_text_list(event.get("video_pic")),
        "has_visual": bool(normalize_video_copywriting_edit_match_text(visual_text)),
    }


def _parse_time_to_seconds(value):
    parts = str(value or "").split(":")
    try:
        if len(parts) == 2:
            minutes = int(parts[0])
            seconds = float(parts[1])
            return minutes * 60 + seconds
        if len(parts) == 3:
            hours = int(parts[0])
            minutes = int(parts[1])
            seconds = float(parts[2])
            return hours * 3600 + minutes * 60 + seconds
    except (TypeError, ValueError):
        return 0.0
    return 0.0


def _load_timeline_text_events(evidence_dir):
    candidates = ("writing_event_track_timeline.txt", "final_story_track_timeline.txt")
    for name in candidates:
        path = Path(evidence_dir) / name
        if not path.exists() or not path.is_file():
            continue
        events = []
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            match = TIMELINE_RANGE_RE.match(line)
            if not match:
                continue
            start = _parse_time_to_seconds(match.group("start"))
            end = max(_parse_time_to_seconds(match.group("end")), start)
            text = match.group("text").strip()
            if not text:
                continue
            events.append(
                {
                    "event_id": f"TXT-{len(events) + 1:04d}",
                    "start": start,
                    "end": end,
                    "sentence": text,
                    "text": text,
                    "narrative": text,
                }
            )
        if events:
            return [_normalize_event(event, index) for index, event in enumerate(events)], name
    return [], ""


def load_video_copywriting_edit_events(evidence_dir):
    evidence_dir = Path(evidence_dir) if evidence_dir else None
    if not evidence_dir or not evidence_dir.exists():
        return [], ""
    for name in ("writing_event_track.json", "final_story_track.json"):
        path = evidence_dir / name
        if not path.exists() or not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8", errors="replace") or "{}")
        except (OSError, json.JSONDecodeError):
            continue
        entries = payload.get("entries") if isinstance(payload, dict) else payload
        if not isinstance(entries, list):
            continue
        events = [
            _normalize_event(entry, index)
            for index, entry in enumerate(entries)
            if isinstance(entry, dict)
        ]
        events = [event for event in events if event.get("duration", 0.0) > 0.05 and event.get("norm")]
        events.sort(key=lambda item: (item["start"], item["end"], item["index"]))
        for index, event in enumerate(events):
            event["index"] = index
        if events:
            return events, name
    return _load_timeline_text_events(evidence_dir)


def split_video_copywriting_script_units(script):
    units = []
    for line_index, raw_line in enumerate(str(script or "").splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        role, dialogue = parse_video_copywriting_edit_dialogue_line(line)
        if role and dialogue:
            units.append(
                {
                    "line_index": line_index,
                    "unit_index": 1,
                    "kind": "dialogue",
                    "role": role,
                    "text": line,
                    "dialogue_text": dialogue,
                }
            )
            continue
        parts = [item.group(0).strip() for item in SENTENCE_RE.finditer(line) if item.group(0).strip()]
        if not parts:
            parts = [line]
        if len(parts) == 1:
            parts = [line]
        merged = []
        buffer = ""
        for part in parts:
            candidate = (buffer + part).strip() if buffer else part
            if count_video_copywriting_edit_chars(candidate) < 10:
                buffer = candidate
                continue
            merged.append(candidate)
            buffer = ""
        if buffer:
            if merged:
                merged[-1] = (merged[-1] + buffer).strip()
            else:
                merged.append(buffer)
        for unit_index, text in enumerate(merged or [line], start=1):
            units.append(
                {
                    "line_index": line_index,
                    "unit_index": unit_index,
                    "kind": "narration",
                    "role": "",
                    "text": text,
                    "dialogue_text": "",
                }
            )
    return units


def _char_overlap_score(a, b):
    if not a or not b:
        return 0.0
    left = Counter(a)
    right = Counter(b)
    common = sum(min(left[char], right[char]) for char in left.keys() & right.keys())
    return common / max(min(len(a), len(b)), 1)


def _ngram_set(text, size=2):
    text = str(text or "")
    if len(text) < size:
        return {text} if text else set()
    return {text[index : index + size] for index in range(0, len(text) - size + 1)}


def _ngram_overlap_score(a, b, size=2):
    left = _ngram_set(a, size=size)
    right = _ngram_set(b, size=size)
    if not left or not right:
        return 0.0
    return len(left & right) / max(min(len(left), len(right)), 1)


def _similarity(a, b):
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    short, long = (a, b) if len(a) <= len(b) else (b, a)
    contain_score = 0.0
    if len(short) >= 6 and short in long:
        contain_score = 0.72 + min(len(short) / max(len(long), 1), 1.0) * 0.24
    overlap = _char_overlap_score(a, b)
    bigram = _ngram_overlap_score(a, b, size=2)
    trigram = _ngram_overlap_score(a, b, size=3) if min(len(a), len(b)) >= 8 else 0.0
    length_balance = min(len(a), len(b)) / max(len(a), len(b), 1)
    phrase_score = max(bigram, trigram * 1.08)
    overlap_score = phrase_score * 0.78 + overlap * 0.12 + length_balance * 0.08
    if contain_score <= 0 and phrase_score < 0.08:
        return overlap_score
    ratio = SequenceMatcher(None, a, b, autojunk=False).ratio()
    return max(contain_score, ratio * 0.82, overlap_score)


def _iter_window_indices(event_count, cursor, forward=240, back=16):
    start = max(0, int(cursor or 0) - back)
    end = min(event_count, int(cursor or 0) + forward)
    for index in range(start, end):
        yield index


def _find_dialogue_match(unit_norm, events, cursor):
    best = None
    for index in _iter_window_indices(len(events), cursor, forward=260, back=24):
        event = events[index]
        for dialogue_norm in event.get("dialogue_norms") or []:
            score = _similarity(unit_norm, dialogue_norm)
            if len(unit_norm) >= 6 and unit_norm in dialogue_norm:
                score = max(score, 0.94)
            elif len(dialogue_norm) >= 6 and dialogue_norm in unit_norm:
                score = max(score, 0.88)
            if index < cursor:
                score -= min((cursor - index) * 0.003, 0.18)
            if not best or score > best["score"]:
                best = {"index": index, "event": event, "score": score, "match_kind": "dialogue"}
    if (not best or best["score"] < 0.62) and len(events) <= 1600:
        for index, event in enumerate(events):
            if max(0, int(cursor or 0) - 24) <= index < min(len(events), int(cursor or 0) + 260):
                continue
            for dialogue_norm in event.get("dialogue_norms") or []:
                if len(unit_norm) < 6 and unit_norm != dialogue_norm:
                    continue
                if unit_norm not in dialogue_norm and dialogue_norm not in unit_norm:
                    continue
                score = _similarity(unit_norm, dialogue_norm) - min(abs(index - cursor) * 0.0015, 0.22)
                if not best or score > best["score"]:
                    best = {"index": index, "event": event, "score": score, "match_kind": "dialogue"}
    if best and best["score"] >= 0.46:
        if best["score"] >= 0.92:
            best["match_kind"] = "dialogue_exact"
        elif best["score"] >= 0.72:
            best["match_kind"] = "dialogue_strong"
        else:
            best["match_kind"] = "dialogue_fuzzy"
        return best
    return None


def _find_narration_match(unit_norm, events, cursor):
    best = None
    for index in _iter_window_indices(len(events), cursor, forward=180, back=18):
        event = events[index]
        event_norm = event.get("norm") or ""
        if len(event_norm) < 8 and len(unit_norm) > 16 and unit_norm not in event_norm:
            continue
        phrase_overlap = max(
            _ngram_overlap_score(unit_norm, event_norm, size=2),
            _ngram_overlap_score(unit_norm, event_norm, size=3),
        )
        if len(unit_norm) >= 12 and phrase_overlap < 0.045 and unit_norm not in event_norm:
            continue
        score = _similarity(unit_norm, event_norm)
        if len(event_norm) < max(12, int(len(unit_norm) * 0.35)) and unit_norm not in event_norm:
            score = min(score, 0.24)
        summary_norm = normalize_video_copywriting_edit_match_text(event.get("summary") or "")
        if len(summary_norm) < 8:
            score -= 0.16
        if re.match(r"^(画面切换|出现|镜头切到|画面出现)", str(event.get("summary") or "")):
            score -= 0.12
        distance = abs(index - cursor)
        if index < cursor:
            score -= min((cursor - index) * 0.0025, 0.16)
        else:
            score -= min(distance * 0.0008, 0.10)
        if index > cursor + 80 and score < 0.44:
            continue
        if not best or score > best["score"]:
            best = {"index": index, "event": event, "score": score, "match_kind": "narration"}
    if best and best["score"] >= NARRATION_MATCH_THRESHOLD:
        if best["score"] >= 0.62:
            best["match_kind"] = "narration_strong"
        elif best["score"] >= 0.36:
            best["match_kind"] = "narration_fuzzy"
        else:
            best["match_kind"] = "narration_weak"
        return best
    return None


def _event_public_fields(event, match_score=None, match_kind=""):
    if not event:
        return {}
    payload = {
        "event_id": event.get("event_id", ""),
        "start": _round_seconds(event.get("start", 0.0)),
        "end": _round_seconds(event.get("end", 0.0)),
        "duration": _round_seconds(event.get("duration", 0.0)),
        "summary": event.get("summary", ""),
        "sentence": event.get("sentence", ""),
        "source_event_ids": event.get("source_event_ids", []),
        "video_pic": event.get("video_pic", [])[:3],
        "track_kind": event.get("track_kind", ""),
    }
    if match_score is not None:
        payload["match_score"] = round(float(match_score or 0.0), 4)
    if match_kind:
        payload["match_kind"] = match_kind
    return payload


def _broll_candidate_score(primary, candidate, script_norm):
    if not primary or not candidate:
        return -999.0, ""
    primary_ids = set(primary.get("source_event_ids") or [])
    candidate_ids = set(candidate.get("source_event_ids") or [])
    source_overlap = bool(primary_ids and candidate_ids and primary_ids & candidate_ids)
    same_split = (
        primary.get("split_from_event_id")
        and primary.get("split_from_event_id") == candidate.get("split_from_event_id")
    )
    distance_seconds = abs(float(candidate.get("start", 0.0)) - float(primary.get("start", 0.0)))
    proximity = max(0.0, 2.2 - distance_seconds / 18.0)
    keyword = _char_overlap_score(script_norm, candidate.get("norm") or "") if script_norm else 0.0
    score = proximity + keyword * 1.8
    reason = "邻近剧情补画面"
    if source_overlap:
        score += 3.0
        reason = "同一事件组补画面"
    if same_split:
        score += 2.0
        reason = "同一故事节点补画面"
    if candidate.get("has_visual"):
        score += 0.9
    if "dialogue_only" in str(candidate.get("track_kind") or ""):
        score -= 0.8
    if keyword >= 0.45 and not source_overlap and not same_split:
        score += 1.2
        reason = "同角色同场景补画面"
    if candidate.get("index", 0) > primary.get("index", 0):
        score += 0.12
    return score, reason


def _recommend_broll(events, primary_index, missing_seconds, script_norm):
    if primary_index is None or primary_index < 0 or primary_index >= len(events):
        return []
    primary = events[primary_index]
    target = max(float(missing_seconds or 0.0), 0.0)
    if target <= 0.05:
        return []
    candidate_indices = set()
    for index in range(max(0, primary_index - 18), min(len(events), primary_index + 34)):
        candidate_indices.add(index)
    primary_ids = set(primary.get("source_event_ids") or [])
    if primary_ids:
        for event in events:
            if event.get("index") == primary_index:
                continue
            if primary_ids & set(event.get("source_event_ids") or []):
                candidate_indices.add(event.get("index"))
    scored = []
    for index in sorted(candidate_indices):
        if index == primary_index:
            continue
        candidate = events[index]
        duration = float(candidate.get("duration", 0.0) or 0.0)
        if duration <= 0.2:
            continue
        score, reason = _broll_candidate_score(primary, candidate, script_norm)
        if score <= 0.2:
            continue
        scored.append((score, abs(index - primary_index), reason, candidate))
    scored.sort(key=lambda item: (-item[0], item[1], item[3].get("start", 0.0)))
    recommendations = []
    covered = 0.0
    seen_ids = set()
    for score, _distance, reason, candidate in scored:
        event_id = candidate.get("event_id", "")
        if event_id in seen_ids:
            continue
        seen_ids.add(event_id)
        item = _event_public_fields(candidate)
        item["reason"] = reason
        item["score"] = round(score, 4)
        recommendations.append(item)
        covered += float(candidate.get("duration", 0.0) or 0.0)
        if covered >= target + 0.5 or len(recommendations) >= MAX_BROLL_RECOMMENDATIONS:
            break
    return recommendations


def estimate_video_copywriting_edit_seconds(text, kind="narration", primary_event=None, match_kind=""):
    char_count = count_video_copywriting_edit_chars(text)
    if kind == "dialogue":
        if primary_event and str(match_kind).startswith("dialogue"):
            primary_duration = float(primary_event.get("duration", 0.0) or 0.0)
            if primary_duration > 0.25:
                return primary_duration
        return max(char_count / DIALOGUE_CHARS_PER_SECOND, 0.6)
    return max(char_count / VOICEOVER_CHARS_PER_SECOND, 0.6)


def build_video_copywriting_edit_budget_map(script, evidence_dir, created_at=None):
    evidence_dir = Path(evidence_dir) if evidence_dir else None
    units = split_video_copywriting_script_units(script)
    events, evidence_source = load_video_copywriting_edit_events(evidence_dir)
    items = []
    cursor = 0
    matched = 0
    needs_broll = 0
    total_estimated = 0.0
    total_primary = 0.0
    total_missing = 0.0
    unmatched = 0
    unmatched_estimated = 0.0
    for unit in units:
        text = unit.get("text") or ""
        kind = unit.get("kind") or "narration"
        match_text = unit.get("dialogue_text") if kind == "dialogue" else text
        unit_norm = normalize_video_copywriting_edit_match_text(match_text)
        found = None
        if events and unit_norm:
            if kind == "dialogue":
                found = _find_dialogue_match(unit_norm, events, cursor)
            if not found:
                found = _find_narration_match(unit_norm, events, cursor)
        primary_event = found.get("event") if found else None
        primary_index = found.get("index") if found else None
        match_kind = found.get("match_kind", "") if found else ""
        match_score = found.get("score", 0.0) if found else 0.0
        if primary_event:
            matched += 1
            cursor = min(max(int(primary_index or 0) + 1, cursor), max(len(events) - 1, 0))
        else:
            unmatched += 1
        estimated = estimate_video_copywriting_edit_seconds(
            match_text or text,
            kind=kind,
            primary_event=primary_event,
            match_kind=match_kind,
        )
        primary_duration = float(primary_event.get("duration", 0.0) or 0.0) if primary_event else 0.0
        gap = max(0.0, estimated - primary_duration - PRIMARY_VISUAL_TOLERANCE_SECONDS)
        line_needs_broll = bool(primary_event) and gap > 0.35
        broll = _recommend_broll(events, primary_index, gap, unit_norm) if line_needs_broll else []
        if line_needs_broll:
            needs_broll += 1
        total_estimated += estimated
        total_primary += primary_duration
        if primary_event:
            total_missing += gap
        else:
            unmatched_estimated += estimated
        items.append(
            {
                "line_index": unit.get("line_index", 0),
                "unit_index": unit.get("unit_index", 0),
                "kind": kind,
                "role": unit.get("role", ""),
                "script_text": text,
                "text_chars": count_video_copywriting_edit_chars(match_text or text),
                "estimated_seconds": _round_seconds(estimated),
                "primary": _event_public_fields(primary_event, match_score, match_kind),
                "visual_budget": {
                    "primary_seconds": _round_seconds(primary_duration),
                    "tolerance_seconds": _round_seconds(PRIMARY_VISUAL_TOLERANCE_SECONDS),
                    "gap_seconds": _round_seconds(gap),
                    "needs_broll": bool(line_needs_broll),
                },
                "recommended_broll": broll,
            }
        )
    coverage_ratio = (matched / len(units)) if units else 0.0
    return {
        "version": EDIT_BUDGET_VERSION,
        "created_at": created_at or datetime.now().isoformat(timespec="seconds"),
        "evidence_dir": str(evidence_dir) if evidence_dir else "",
        "evidence_source": evidence_source,
        "settings": {
            "voiceover_chars_per_second": VOICEOVER_CHARS_PER_SECOND,
            "dialogue_chars_per_second": DIALOGUE_CHARS_PER_SECOND,
            "primary_visual_tolerance_seconds": PRIMARY_VISUAL_TOLERANCE_SECONDS,
            "max_broll_recommendations": MAX_BROLL_RECOMMENDATIONS,
        },
        "summary": {
            "script_units": len(units),
            "evidence_events": len(events),
            "matched_units": matched,
            "unmatched_units": unmatched,
            "match_coverage": round(coverage_ratio, 4),
            "needs_broll_units": needs_broll,
            "total_estimated_seconds": _round_seconds(total_estimated),
            "total_primary_visual_seconds": _round_seconds(total_primary),
            "total_missing_visual_seconds": _round_seconds(total_missing),
            "unmatched_estimated_seconds": _round_seconds(unmatched_estimated),
        },
        "items": items,
    }


def save_video_copywriting_edit_budget_map(payload, output_dir=None):
    output_dir = Path(output_dir or payload.get("evidence_dir") or ".")
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / EDIT_BUDGET_JSON_NAME
    csv_path = output_dir / EDIT_BUDGET_CSV_NAME
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    fieldnames = [
        "line_index",
        "unit_index",
        "kind",
        "estimated_seconds",
        "primary_seconds",
        "gap_seconds",
        "needs_broll",
        "match_score",
        "match_kind",
        "primary_event_id",
        "primary_time",
        "recommended_event_ids",
        "recommended_times",
        "script_text",
        "primary_summary",
        "recommended_summary",
    ]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for item in payload.get("items") or []:
            primary = item.get("primary") or {}
            budget = item.get("visual_budget") or {}
            broll = item.get("recommended_broll") or []
            writer.writerow(
                {
                    "line_index": item.get("line_index", ""),
                    "unit_index": item.get("unit_index", ""),
                    "kind": item.get("kind", ""),
                    "estimated_seconds": item.get("estimated_seconds", ""),
                    "primary_seconds": budget.get("primary_seconds", ""),
                    "gap_seconds": budget.get("gap_seconds", ""),
                    "needs_broll": budget.get("needs_broll", False),
                    "match_score": primary.get("match_score", ""),
                    "match_kind": primary.get("match_kind", ""),
                    "primary_event_id": primary.get("event_id", ""),
                    "primary_time": f"{primary.get('start', '')}-{primary.get('end', '')}",
                    "recommended_event_ids": " / ".join(str(x.get("event_id", "")) for x in broll),
                    "recommended_times": " / ".join(f"{x.get('start', '')}-{x.get('end', '')}" for x in broll),
                    "script_text": item.get("script_text", ""),
                    "primary_summary": primary.get("summary", ""),
                    "recommended_summary": " / ".join(str(x.get("summary", "")) for x in broll),
                }
            )
    return {"json": str(json_path), "csv": str(csv_path)}


def describe_video_copywriting_edit_budget_summary(payload):
    summary = payload.get("summary") if isinstance(payload, dict) else {}
    if not isinstance(summary, dict):
        summary = {}
    return (
        f"剪辑辅助已生成：文案单元 {summary.get('script_units', 0)}，"
        f"证据命中 {summary.get('matched_units', 0)}，"
        f"未命中 {summary.get('unmatched_units', 0)}，"
        f"需补画面 {summary.get('needs_broll_units', 0)}，"
        f"缺口约 {summary.get('total_missing_visual_seconds', 0)} 秒。"
    )


class VideoCopywritingEditBudgetMixin:
    def schedule_video_copywriting_edit_budget_map(self, script, chat_context=None):
        script = str(script or "").strip()
        if not script:
            return
        context = chat_context if isinstance(chat_context, dict) else {}
        evidence_path = str(context.get("project_evidence_path") or "").strip()
        if not evidence_path:
            evidence_path = str(getattr(self, "video_copywriting_project_evidence_path", "") or "").strip()
        evidence_dir = None
        if evidence_path and hasattr(self, "resolve_video_copywriting_project_evidence_dir"):
            try:
                evidence_dir = self.resolve_video_copywriting_project_evidence_dir(evidence_path)
            except Exception:
                evidence_dir = None
        if evidence_dir is None and evidence_path:
            path = Path(evidence_path)
            evidence_dir = path.parent if path.is_file() else path
        if not evidence_dir or not Path(evidence_dir).exists():
            return
        task_id = int(getattr(self, "_video_copywriting_edit_budget_task_id", 0) or 0) + 1
        self._video_copywriting_edit_budget_task_id = task_id

        def worker():
            try:
                payload = build_video_copywriting_edit_budget_map(script, evidence_dir)
                paths = save_video_copywriting_edit_budget_map(payload, evidence_dir)
                summary_text = describe_video_copywriting_edit_budget_summary(payload)
            except Exception as error:
                def publish_error():
                    if getattr(self, "_video_copywriting_edit_budget_task_id", None) == task_id:
                        self.append_backend_log(f"剪辑辅助生成失败：{error}", level="WARN")

                try:
                    self.after(0, publish_error)
                except Exception:
                    pass
                return

            def publish_success():
                if getattr(self, "_video_copywriting_edit_budget_task_id", None) != task_id:
                    return
                self.video_copywriting_last_edit_budget_paths = paths
                self.video_copywriting_last_edit_budget_summary = payload.get("summary", {})
                self.append_backend_log(
                    f"{summary_text} 文件：{Path(paths.get('json', '')).name} / {Path(paths.get('csv', '')).name}"
                )

            try:
                self.after(0, publish_success)
            except Exception:
                pass

        threading.Thread(target=worker, name="shuying-edit-budget", daemon=True).start()
