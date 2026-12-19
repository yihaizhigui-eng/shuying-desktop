# -*- coding: utf-8 -*-
"""Task-scoped confirmed character continuity for story-bucket recognition."""

from __future__ import annotations

import re
import threading

from shuying_app.features.video_copywriting.dialogue_role_filters import (
    is_video_copywriting_functional_dialogue_role,
    normalize_video_copywriting_role_token,
)


_GENERIC_CHARACTER_SUFFIXES = (
    "男人",
    "女人",
    "男子",
    "女子",
    "男性",
    "女性",
    "男孩",
    "女孩",
    "保安",
    "路人",
    "警察",
    "警员",
    "警官",
    "手下",
    "小弟",
    "保镖",
    "司机",
    "服务员",
    "工作人员",
)
_GENERIC_CHARACTER_PREFIXES = (
    "红衣",
    "黑衣",
    "白衣",
    "灰衣",
    "蓝衣",
    "绿衣",
    "黄衣",
    "长发",
    "短发",
    "戴帽",
    "光头",
    "年轻",
    "年长",
    "中年",
    "左侧",
    "右侧",
    "现场",
    "另一名",
)
_NON_CHARACTER_MARKERS = (
    "时间",
    "对白",
    "声音",
    "原声",
    "环境声",
    "无关键",
    "无对白",
    "字幕",
    "画面",
    "镜头",
)


def _continuity_lock(owner):
    lock = getattr(owner, "_video_copywriting_character_continuity_lock", None)
    if lock is None:
        lock = threading.RLock()
        setattr(owner, "_video_copywriting_character_continuity_lock", lock)
    return lock


def _task_key(task_id):
    return str(task_id if task_id is not None else "")


def _normalize_character_name(value):
    raw = str(value or "").strip()
    raw = re.sub(r"\s*[（(][^（）()\r\n]{1,16}[）)]\s*$", "", raw)
    return normalize_video_copywriting_role_token(raw)


def _is_concrete_character_name(value):
    name = _normalize_character_name(value)
    if not name or len(name) > 24:
        return False
    if re.search(r"\d{1,2}:\d{2}|(?:->|-->|→)", name):
        return False
    if any(marker in name for marker in _NON_CHARACTER_MARKERS):
        return False
    if re.fullmatch(
        r"(?:枪|脚步|敲门|撞击|爆炸|环境|人群|电话|广播|哭|笑|喊|喘息|风|雨|雷)声|.*(?:声响|音效|音乐)",
        name,
    ):
        return False
    if is_video_copywriting_functional_dialogue_role(name):
        return False
    if re.fullmatch(
        r"(?:主角|男主角|女主角|男子|女子|男人|女人|男孩|女孩|保安|路人|警察|警员|警官|手下|小弟|保镖|司机|服务员|工作人员)"
        r"(?:[甲乙丙丁戊己庚辛壬癸A-Z0-9一二三四五六七八九十])?",
        name,
    ):
        return False
    if name.endswith(_GENERIC_CHARACTER_SUFFIXES):
        if name.startswith(_GENERIC_CHARACTER_PREFIXES) or len(name) <= 6:
            return False
    if re.fullmatch(r"(?:某|一|两|几|多|众|其他|另一)(?:人|名|个)?.*", name):
        return False
    return bool(re.search(r"[A-Za-z\u4e00-\u9fff]", name))


def extract_confirmed_story_bucket_character_names(text):
    """Extract only concrete names explicitly emitted in model speaker markers."""

    names = []
    for raw in re.findall(r"\[([^\]\r\n]{1,40})\]", str(text or "")):
        name = _normalize_character_name(raw)
        if _is_concrete_character_name(name) and name not in names:
            names.append(name)
    return names


def _compact_identity_anchor(value, limit=260):
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if not text:
        return ""
    limit = max(int(limit or 0), 80)
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def extract_confirmed_story_bucket_character_evidence(text):
    """Keep model-authored scene evidence beside each confirmed name.

    A name by itself is not a global identity key. Later buckets need the
    original scene evidence before deciding whether the same spelling still
    refers to the same person.
    """

    evidence = {}
    for raw_line in str(text or "").splitlines():
        line = _compact_identity_anchor(raw_line)
        if not line:
            continue
        line_names = extract_confirmed_story_bucket_character_names(line)
        if not line_names:
            continue
        for name in line_names:
            anchors = evidence.setdefault(name, [])
            if line not in anchors:
                anchors.append(line)
                del anchors[3:]
    return evidence


def reset_story_bucket_character_continuity(owner, task_id):
    with _continuity_lock(owner):
        state = {
            "task_id": _task_key(task_id),
            "confirmed_characters": [],
        }
        owner.video_copywriting_story_bucket_character_continuity = state
        return state


def register_story_bucket_confirmed_characters(
    owner,
    *,
    task_id,
    bucket_index,
    result_text,
    quality_passed,
    source="quality_passed_story_bucket_result",
):
    """Record explicit names only after the existing recognition quality gate passes."""

    if not quality_passed:
        return []
    try:
        bucket_index = int(bucket_index or 0)
    except (TypeError, ValueError):
        bucket_index = 0
    if bucket_index <= 0:
        return []
    names = extract_confirmed_story_bucket_character_names(result_text)
    if not names:
        return []
    identity_evidence = extract_confirmed_story_bucket_character_evidence(result_text)
    task_key = _task_key(task_id)
    with _continuity_lock(owner):
        state = getattr(owner, "video_copywriting_story_bucket_character_continuity", None)
        if not isinstance(state, dict) or state.get("task_id") != task_key:
            return []
        confirmed = state.setdefault("confirmed_characters", [])
        by_name = {
            str(item.get("name") or "").casefold(): item
            for item in confirmed
            if isinstance(item, dict) and str(item.get("name") or "").strip()
        }
        registered = []
        for name in names:
            key = name.casefold()
            existing = by_name.get(key)
            if existing is not None:
                existing["confirmed_in_story_bucket"] = min(
                    int(existing.get("confirmed_in_story_bucket") or bucket_index),
                    bucket_index,
                )
                anchors = existing.setdefault("identity_evidence", [])
                for anchor in identity_evidence.get(name) or []:
                    if anchor not in anchors:
                        anchors.append(anchor)
                        del anchors[3:]
                continue
            entry = {
                "name": name,
                "confirmed_in_story_bucket": bucket_index,
                "evidence_source": str(source or "quality_passed_story_bucket_result"),
                "identity_evidence": list(identity_evidence.get(name) or []),
            }
            confirmed.append(entry)
            by_name[key] = entry
            registered.append(name)
        confirmed.sort(
            key=lambda item: (
                int((item or {}).get("confirmed_in_story_bucket") or 0),
                str((item or {}).get("name") or "").casefold(),
            )
        )
        return registered


def get_story_bucket_character_continuity_context(
    owner,
    *,
    task_id,
    before_bucket_index,
    item_context=None,
):
    """Return confirmed names from earlier buckets without mutating evidence payloads."""

    try:
        before_bucket_index = int(before_bucket_index or 0)
    except (TypeError, ValueError):
        before_bucket_index = 0
    task_key = _task_key(task_id)
    merged = []
    merged_by_name = {}
    with _continuity_lock(owner):
        state = getattr(owner, "video_copywriting_story_bucket_character_continuity", None)
        runtime_items = (
            list(state.get("confirmed_characters") or [])
            if isinstance(state, dict) and state.get("task_id") == task_key
            else []
        )
    supplied_items = (
        list(item_context.get("confirmed_characters") or [])
        if isinstance(item_context, dict)
        else []
    )
    seen = set()
    for value in supplied_items + runtime_items:
        if not isinstance(value, dict):
            continue
        name = _normalize_character_name(value.get("name"))
        try:
            confirmed_bucket = int(value.get("confirmed_in_story_bucket") or 0)
        except (TypeError, ValueError):
            confirmed_bucket = 0
        if not _is_concrete_character_name(name):
            continue
        if before_bucket_index > 0 and confirmed_bucket >= before_bucket_index:
            continue
        key = name.casefold()
        if key in seen:
            existing = merged_by_name.get(key)
            if existing is not None:
                existing["confirmed_in_story_bucket"] = min(
                    int(existing.get("confirmed_in_story_bucket") or confirmed_bucket),
                    confirmed_bucket,
                )
                anchors = existing.setdefault("identity_evidence", [])
                for anchor in list(value.get("identity_evidence") or []):
                    compact = _compact_identity_anchor(anchor)
                    if compact and compact not in anchors:
                        anchors.append(compact)
                        del anchors[3:]
            continue
        seen.add(key)
        entry = {
            "name": name,
            "confirmed_in_story_bucket": confirmed_bucket,
            "evidence_source": str(value.get("evidence_source") or "prior_story_bucket"),
            "identity_evidence": [
                compact
                for compact in (
                    _compact_identity_anchor(anchor)
                    for anchor in list(value.get("identity_evidence") or [])
                )
                if compact
            ][:3],
        }
        merged.append(entry)
        merged_by_name[key] = entry
    return {"task_id": task_key, "confirmed_characters": merged}
