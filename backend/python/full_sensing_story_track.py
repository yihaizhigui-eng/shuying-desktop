# -*- coding: utf-8 -*-
from __future__ import annotations

import difflib
import math
import re
from typing import Any

from shuying_app.features.video_copywriting.asr_noise import (
    assess_video_copywriting_asr_dialogue_quality,
)
from shuying_app.features.video_copywriting.dialogue_text_repairs import (
    repair_video_copywriting_known_asr_ocr_dialogue_errors,
)

FINAL_STORY_TRACK_VERSION = "shuying-final-story-track-v14-visual-micro-detail"


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _format_time(seconds: Any) -> str:
    seconds = max(_safe_float(seconds), 0.0)
    total = int(seconds)
    ms = int(round((seconds - total) * 1000))
    if ms >= 1000:
        total += 1
        ms -= 1000
    sec = total % 60
    minute_total = total // 60
    minute = minute_total % 60
    hour = minute_total // 60
    if hour:
        return f"{hour:02d}:{minute:02d}:{sec:02d}.{ms:03d}"
    return f"{minute:02d}:{sec:02d}.{ms:03d}"


def _format_time_short(seconds: Any) -> str:
    seconds = max(_safe_float(seconds), 0.0)
    total = int(round(seconds))
    sec = total % 60
    minute_total = total // 60
    minute = minute_total % 60
    hour = minute_total // 60
    if hour:
        return f"{hour:02d}:{minute:02d}:{sec:02d}"
    return f"{minute:02d}:{sec:02d}"


def _parse_timecode_seconds(value: Any) -> float:
    text = str(value or "").strip()
    if not text:
        return 0.0
    parts = text.split(":")
    try:
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        return float(text)
    except (TypeError, ValueError):
        return 0.0


def _text(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return repair_video_copywriting_known_asr_ocr_dialogue_errors(text)


def _norm(value: Any) -> str:
    text = re.sub(r"^\s*\[[^\]]{1,20}\]\s*", "", str(value or ""))
    return re.sub(r"[\s，。！？、,.!?:：；;|/\\\"'“”‘’（）()【】\[\]-]+", "", text.lower())


def _similar(left: str, right: str) -> float:
    left_key = _norm(left)
    right_key = _norm(right)
    if not left_key or not right_key:
        return 0.0
    if left_key == right_key:
        return 1.0
    return difflib.SequenceMatcher(None, left_key, right_key).ratio()


_DIALOGUE_PERFORMANCE_WORDS = (
    "哽咽", "哽住", "哭腔", "带哭腔", "抽泣", "哭泣", "啜泣", "含泪", "流泪",
    "低声", "小声", "轻声", "压低声音", "低沉", "柔声", "喃喃", "颤声", "颤抖", "喘息", "低声喘",
    "冷笑", "苦笑", "笑", "怒吼", "吼", "喊", "大喊", "尖叫",
    "沉默", "停顿", "叹气", "叹息", "迟疑", "犹豫", "激动",
    "愤怒", "生气", "害怕", "恐惧", "慌张", "崩溃", "无奈",
    "画外", "继续", "反问", "逼问", "质疑", "辩解", "语气讥讽", "语气转冷",
)


def _dialogue_performance_pattern() -> str:
    return "|".join(re.escape(word) for word in _DIALOGUE_PERFORMANCE_WORDS)


def _strip_dialogue_performance_prefix(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    pattern = _dialogue_performance_pattern()
    text = re.sub(rf"^[（(]\s*(?:{pattern})\s*[）)]\s*[:：]?\s*", "", text)
    text = re.sub(rf"^(?:{pattern})(?:地)?(?:说|问|喊|吼|叫|回答|回应|开口|哭|笑)?\s*[:：]\s*", "", text)
    return text.strip()


def _org(value: Any) -> str:
    return _text(value)


def _is_original(entry: dict[str, Any]) -> bool:
    value = _org(entry.get("org"))
    return value in {"原片", "原声", "original", "鍘熺墖", "鍘熷０"}


def _is_dialogue_evidence(entry: dict[str, Any]) -> bool:
    if bool(entry.get("_silent_original")):
        return False
    return bool(
        _is_original(entry)
        or _is_dialogue_text(entry.get("text"))
        or _split_dialogues(entry.get("dialogue"))
        or _split_dialogues(entry.get("voice"))
    )


def _visual_candidate_text(entry: dict[str, Any]) -> str:
    text = _clean_visual_text(entry.get("text"))
    visual = _clean_visual_text(entry.get("visual"))
    narrative = _clean_visual_text(entry.get("narrative"))
    if _is_dialogue_text(text) and (visual or narrative):
        text = ""
    if _looks_like_nonverbal_sound(text) and (visual or narrative):
        text = ""
    return text or visual or narrative


def _visual_candidate_narrative(entry: dict[str, Any], fallback: str = "") -> str:
    narrative = _clean_visual_text(entry.get("narrative"))
    visual = _clean_visual_text(entry.get("visual"))
    text = _clean_visual_text(entry.get("text"))
    if _is_dialogue_text(text):
        text = ""
    return narrative or visual or text or fallback


_SCENE_ID_KEYS = (
    "scene_id",
    "scene_index",
    "shot_group_id",
    "chapter_id",
    "story_bucket_id",
    "bucket_id",
)


def _entry_scene_signature(entry: dict[str, Any]) -> str:
    if not isinstance(entry, dict):
        return ""
    for key in _SCENE_ID_KEYS:
        value = entry.get(key)
        if value is None or isinstance(value, (dict, list, tuple, set)):
            continue
        normalized = str(value).strip()
        if normalized:
            return f"{key}:{normalized}"
    return ""


def _group_scene_signature(group: list[dict[str, Any]]) -> str:
    for item in reversed(group or []):
        signature = _entry_scene_signature(item)
        if signature:
            return signature
    return ""


def _groups_have_scene_break(left: list[dict[str, Any]], right: list[dict[str, Any]]) -> bool:
    left_signature = _group_scene_signature(left)
    right_signature = _group_scene_signature(right)
    return bool(left_signature and right_signature and left_signature != right_signature)


def _is_dialogue_text(value: Any) -> bool:
    text = _text(value)
    match = re.match(r"^\s*\[([^\]]{1,20})\]\s*\S+", text)
    if not match:
        return False
    speaker = _normalize_speaker_name(match.group(1))
    return _is_allowed_dialogue_speaker(speaker)


def _clean_dialogue(value: Any) -> str:
    text = _text(value)
    if _is_legacy_evidence_markup_text(text):
        text = _clean_legacy_evidence_text(text)
    text = re.sub(r"^(?:原声对白|对白|voice)\s*[:：]\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*/\s*$", "", text)
    text = _strip_dialogue_performance_prefix(text)
    text = _strip_unbalanced_quote_tail(text)
    return text.strip()


def _dialogue_key(value: Any) -> str:
    text = _clean_dialogue(value)
    text = re.sub(r"^\s*\[[^\]]{1,20}\]\s*", "", text)
    return _norm(text)


def _speaker_from_dialogue(value: Any) -> str:
    match = re.match(r"^\s*\[([^\]]{1,20})\]\s*", str(value or ""))
    return _normalize_speaker_name(match.group(1)) if match else ""


_GENERIC_SPEAKER_MARKS = (
    "男声",
    "女声",
    "画外",
    "旁白",
    "众人",
    "人群",
    "路人",
    "旁人",
    "男孩",
    "女孩",
    "男子",
    "女子",
    "男人",
    "女人",
    "人声",
    "画外",
    "含混",
    "惊叫",
    "白衣女助理",
    "助理",
    "秘书",
    "手下",
    "下属",
    "保镖",
    "警察",
    "警员",
    "队长官",
    "主持人",
    "司仪",
    "解说员",
    "主播",
    "播报",
    "广播",
    "电视",
    "新闻",
    "财经",
    "记者",
    "护士",
    "工作人员",
    "年轻毒贩",
    "吸毒者",
    "提问者",
    "胖姐",
    "擦姐",
    "靓叔",
    "西装中年",
    "西装男性",
    "棕发女性",
    "灰开衫女性",
    "灰色开衫女性",
    "灰针织开衫女性",
    "军绿色夹克男性",
    "军绿色夹克男子",
    "白色连帽衫女孩",
    "黑发女孩",
    "少女",
    "哽咽",
    "哽住",
    "低沉",
    "柔声",
    "喃喃",
    "带哭腔",
    "长辈",
    "总台",
    "女儿",
)


def _normalize_speaker_name(value: Any) -> str:
    speaker = str(value or "").strip()
    speaker = re.sub(r"^(?:speaker|spk|voice|说话人|身份|发声者)\s*[:：#-]?\s*", "", speaker, flags=re.IGNORECASE)
    speaker = re.sub(rf"\s*[（(]\s*(?:{_dialogue_performance_pattern()})\s*[）)]\s*$", "", speaker)
    speaker = speaker.strip(" []【】()（）:：；;，,。.!！?？\"'“”‘’")
    speaker = re.sub(r"\s+", " ", speaker).strip()
    if re.search(r"[\u4e00-\u9fff]", speaker):
        speaker = speaker.replace(" ", "")
    if not speaker:
        return ""
    if speaker in _DIALOGUE_PERFORMANCE_WORDS:
        return ""
    if len(speaker) > 32 or re.search(r"[？?！!。；;，,、]", speaker):
        return ""
    return speaker


def _is_allowed_dialogue_speaker(value: Any) -> bool:
    speaker = _normalize_speaker_name(value)
    if not speaker:
        return False
    lowered = speaker.lower()
    if any(mark in lowered for mark in ("speaker", "voice", "spk", "unknown")):
        return False
    if any(mark in speaker for mark in ("未确认", "无法确认", "未知", "不确定", "原声", "对白", "声纹")):
        return False
    if any(mark == speaker or mark in speaker for mark in _GENERIC_SPEAKER_MARKS):
        return False
    if re.fullmatch(r"(?:男|女|老|小|中年)?(?:人|孩|男子|女子|男人|女人|青年|老人|角色)\d*", speaker):
        return False
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9.'’-]*(?: [A-Za-z][A-Za-z0-9.'’-]*){0,3}", speaker):
        return True
    return bool(re.search(r"[\u4e00-\u9fff]", speaker) and 1 < len(speaker) <= 16)


def _normalize_dialogue_speaker_for_prompt(value: Any) -> str:
    text = _clean_dialogue(value)
    match = re.match(r"^\s*\[([^\]]{1,20})\]\s*(.+)$", text)
    if not match:
        match = re.match(r"^\s*([^：:\n]{1,24})\s*[:：]\s*(.+)$", text)
        if not match:
            return text
    speaker = _normalize_speaker_name(match.group(1))
    body = _strip_dialogue_performance_prefix(match.group(2))
    if not body:
        return ""
    invalid_marks = ("speaker", "voice", "spk", "unknown", "未确认", "无法确认", "未知", "不确定", "原声", "对白", "声纹")
    if speaker and not any(mark in speaker.lower() or mark in speaker for mark in invalid_marks):
        return f"[{speaker}]{body}"
    return body


def _replace_dialogue_speaker(value: Any, alias_map: dict[str, str]) -> str:
    text = _normalize_dialogue_speaker_for_prompt(value)
    speaker = _speaker_from_dialogue(text)
    canonical = alias_map.get(speaker)
    if not speaker or not canonical or canonical == speaker:
        return text
    return re.sub(r"^\s*\[[^\]]{1,20}\]\s*", f"[{canonical}]", text, count=1)


def _replace_visual_aliases(value: Any, alias_map: dict[str, str]) -> str:
    text = str(value or "")
    if not text:
        return ""
    for alias, canonical in sorted(alias_map.items(), key=lambda item: len(item[0]), reverse=True):
        if not alias or not canonical or alias == canonical:
            continue
        text = text.replace(alias, canonical)
    return _clean_visual_text(text)


_ALIAS_CONTAINER_KEYS = (
    "character_aliases",
    "character_alias_map",
    "speaker_aliases",
    "alias_map",
    "aliases",
)
_CHARACTER_COLLECTION_KEYS = ("characters", "speakers", "entities", "cast")
_CANONICAL_NAME_KEYS = ("canonical", "canonical_name", "name", "character_name", "speaker_name")
_ALIAS_NAME_KEYS = ("alias", "aliases", "nickname", "nicknames", "also_known_as")


def _normalize_character_identity(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    text = re.sub(r"^(?:角色|人物|姓名|正式名|标准名|canonical)\s*[:：]\s*", "", text, flags=re.IGNORECASE)
    text = text.strip(" []【】()（）:：；;，,。.!！?？\"'“”‘’")
    if re.search(r"[\u4e00-\u9fff]", text):
        text = text.replace(" ", "")
    if not text or len(text) > 40:
        return ""
    if re.search(r"[\n\r/|=<>→]", text) or re.search(r"[。！？!?；;]", text):
        return ""
    if any(mark in text.lower() for mark in ("unknown", "speaker", "voice", "未确认", "无法确认", "未知", "不确定")):
        return ""
    if not re.search(r"[A-Za-z\u4e00-\u9fff]", text):
        return ""
    return text


def _alias_values(value: Any) -> list[str]:
    values = value if isinstance(value, (list, tuple, set)) else [value]
    result: list[str] = []
    for item in values:
        if isinstance(item, str):
            parts = re.split(r"\s*(?:、|/|\||，|,)\s*", item)
        else:
            parts = [item]
        for part in parts:
            normalized = _normalize_character_identity(part)
            if normalized and normalized not in result:
                result.append(normalized)
    return result


def _structured_alias_pairs(value: Any):
    if isinstance(value, dict):
        canonical = next(
            (_normalize_character_identity(value.get(key)) for key in _CANONICAL_NAME_KEYS if value.get(key)),
            "",
        )
        explicit_aliases: list[str] = []
        for key in _ALIAS_NAME_KEYS:
            if key in value and key not in _CANONICAL_NAME_KEYS:
                explicit_aliases.extend(_alias_values(value.get(key)))
        if canonical and explicit_aliases:
            for alias in explicit_aliases:
                yield alias, canonical
            return
        for alias_value, canonical_value in value.items():
            if isinstance(canonical_value, (list, tuple, set)):
                canonical_name = _normalize_character_identity(alias_value)
                for alias in _alias_values(canonical_value):
                    yield alias, canonical_name
                continue
            alias = _normalize_character_identity(alias_value)
            canonical_name = _normalize_character_identity(canonical_value)
            if alias and canonical_name:
                yield alias, canonical_name
        return
    if isinstance(value, (list, tuple, set)):
        for item in value:
            yield from _structured_alias_pairs(item)


def _text_alias_pairs(value: Any):
    text = str(value or "")
    if not text:
        return
    name = r"[A-Za-z\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff·.'’\- ]{0,31}?"
    patterns = (
        rf"(?:^|[\n，,；;])\s*(?:角色|人物|姓名)?\s*[:：]?\s*(?P<canonical>{name})\s*[（(]\s*(?:又名|别名|昵称|也叫)\s*[:：]?\s*(?P<alias>[^）)\n]{{1,40}})[）)]",
        rf"(?:^|[\n，,；;])\s*(?:角色|人物|姓名)?\s*[:：]?\s*(?P<canonical>{name})\s*(?:又名|也叫|别名为|昵称为)\s*(?P<alias>{name})(?=$|[\n，,。；;])",
        rf"(?:^|[\n，,；;])\s*(?:角色|人物|说话人)?别名\s*[:：]\s*(?P<alias>{name})\s*(?:=>|->|→|=)\s*(?P<canonical>{name})(?=$|[\n，,。；;])",
        rf"(?:^|[\n，,；;])\s*(?P<alias>{name})\s*(?:是|为)\s*(?P<canonical>{name})\s*的(?:别名|昵称)(?=$|[\n，,。；;])",
    )
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            canonical = _normalize_character_identity(match.group("canonical"))
            for alias in _alias_values(match.group("alias")):
                if alias and canonical:
                    yield alias, canonical


def _build_character_alias_map(entries: list[dict[str, Any]]) -> dict[str, str]:
    claims: dict[str, set[str]] = {}

    def add_claim(alias_value: Any, canonical_value: Any) -> None:
        alias = _normalize_character_identity(alias_value)
        canonical = _normalize_character_identity(canonical_value)
        if not alias or not canonical or alias == canonical:
            return
        claims.setdefault(alias, set()).add(canonical)

    for item in entries or []:
        if not isinstance(item, dict):
            continue
        for key in _ALIAS_CONTAINER_KEYS:
            for alias, canonical in _structured_alias_pairs(item.get(key)):
                add_claim(alias, canonical)
        for key in _CHARACTER_COLLECTION_KEYS:
            for alias, canonical in _structured_alias_pairs(item.get(key)):
                add_claim(alias, canonical)
        for key in ("text", "visual", "narrative", "dialogue", "voice", "character_notes", "identity"):
            for alias, canonical in _text_alias_pairs(item.get(key)):
                add_claim(alias, canonical)

    unambiguous = {alias: next(iter(names)) for alias, names in claims.items() if len(names) == 1}
    resolved: dict[str, str] = {}
    for alias, canonical in unambiguous.items():
        seen = {alias}
        while canonical in unambiguous and canonical not in seen:
            seen.add(canonical)
            canonical = unambiguous[canonical]
        if canonical not in seen and canonical != alias:
            resolved[alias] = canonical
    return resolved


def _apply_character_aliases_to_final_story(
    entries: list[dict[str, Any]],
    alias_map: dict[str, str] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    alias_map = dict(alias_map) if alias_map is not None else _build_character_alias_map(entries)
    if not alias_map:
        return entries, {
            "enabled": True,
            "aliases": {},
            "changed_rows": 0,
            "changed_dialogues": 0,
            "policy": "explicit_input_evidence_only",
        }
    changed_rows = 0
    changed_dialogues = 0
    result: list[dict[str, Any]] = []
    for item in entries or []:
        copied = dict(item)
        changed = False
        for key in ("text", "narrative"):
            new_value = _replace_visual_aliases(copied.get(key), alias_map)
            if new_value != (copied.get(key) or ""):
                copied[key] = new_value
                changed = True
        new_dialogues: list[str] = []
        for dialogue in copied.get("dialogues") or _split_dialogues(copied.get("dialogue")):
            fixed = _replace_dialogue_speaker(dialogue, alias_map)
            if fixed != dialogue:
                changed_dialogues += 1
                changed = True
            new_dialogues.append(fixed)
        copied["dialogues"] = new_dialogues
        copied["dialogue"] = " / ".join(new_dialogues)
        if changed:
            copied["character_alias_normalized"] = True
            changed_rows += 1
        result.append(copied)
    return result, {
        "enabled": True,
        "aliases": alias_map,
        "changed_rows": changed_rows,
        "changed_dialogues": changed_dialogues,
        "policy": "explicit_input_evidence_only",
    }


def _looks_like_dialogue_noise(value: Any) -> bool:
    text = _clean_dialogue(value)
    if not text:
        return True
    if _looks_like_nonverbal_sound(text):
        return True
    key = _dialogue_key(text)
    if len(key) < 2:
        return True
    quality = assess_video_copywriting_asr_dialogue_quality(text, source="final_story_track")
    if not quality.get("verbatim_allowed"):
        return True
    body = re.sub(r"^\s*\[[^\]]{1,20}\]\s*", "", text).strip()
    if re.search(r"(?:中文字幕|文字幕|字幕|翻译|校对|时间轴|压制|后期|制作)\s*[\u4e00-\u9fff]{2,4}\s*$", body):
        return True
    # Speaker labels may legitimately use their original Latin spelling.
    if _looks_like_mixed_language_noise(body):
        return True
    if re.search(r"[#$%^*_={}<>]{2,}", text):
        return True
    compact = _norm(text)
    if compact:
        odd_phrases = ("没有准备七", "正在怒练", "我的练习", "咖啡疾症", "立刻赠援", "校计抗读")
        if any(_norm(phrase) in compact for phrase in odd_phrases):
            return True
    if not _is_dialogue_text(text):
        visual_phrases = (
            "闭上眼睛",
            "深呼吸",
            "睁开眼",
            "举起刀",
            "砍完后",
            "神情",
            "表情",
            "眼神",
            "看着",
            "站在",
            "坐在",
            "走向",
            "转身",
            "拿着",
            "车内人物",
            "车厢",
            "桌面",
            "草地",
            "建筑",
            "新闻页面",
            "手机",
            "被按在",
            "被绑在",
            "现场",
            "镜头",
            "画面",
        )
        if len(_norm(text)) >= 8 and any(phrase in text for phrase in visual_phrases):
            return True
    return False


def _looks_like_nonverbal_sound(value: Any) -> bool:
    text = _text(value)
    if not text or _is_dialogue_text(text):
        return False
    if re.search(r"[:：]\s*[\u4e00-\u9fffA-Za-z]{2,}", text):
        speech_heads = ("男声", "女声", "旁人", "众人", "路人", "主持人", "记者", "新闻播报", "财经播报", "广播", "电视", "手机")
        if any(head in text for head in speech_heads):
            return False
    compact = re.sub(r"[\s/，,、。；;:：|]+", "", text)
    if not compact:
        return True
    sound_marks = (
        "环境声",
        "音乐",
        "电子乐",
        "人群声",
        "嘈杂声",
        "现场嘈杂",
        "警笛",
        "脚步声",
        "拉扯声",
        "关门声",
        "雨声",
        "翻书声",
        "掌声",
        "婚礼进行曲",
        "酒杯",
        "雪茄声",
        "呼吸声",
        "街声",
        "车辆声",
        "车声",
        "车厢行驶声",
        "轰然撞击",
        "金属摩擦",
        "撞击",
        "爆响",
        "海浪声",
        "办公室里",
        "老师讲课声",
        "人声起",
        "人声含",
        "旁白",
        "旁白仍在",
        "旁白持续",
        "旁白尾音",
        "回声",
        "低噪",
        "提示音",
        "空调声",
        "机器",
        "运动场喧闹",
        "哨声",
        "哀乐",
        "室内安静",
        "声音增强",
        "声延续",
        "渐弱",
    )
    if not any(mark in text for mark in sound_marks):
        return False
    speech_chars = re.search(r"(我|你|他|她|谁|什么|为什么|怎么|不要|不准|快|救|警察|谢谢|对不起|答应|告诉|找|来见|动手)", text)
    return not bool(speech_chars)


def _looks_like_mixed_language_noise(value: Any) -> bool:
    text = _text(value)
    if not text:
        return False
    if "\ufffd" in text or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", text):
        return True
    if not re.search(r"[\u4e00-\u9fff]", text):
        return False
    latin_chunks = re.findall(r"[A-Za-z]{3,}", text)
    if not latin_chunks:
        return False
    common = {
        "the", "and", "for", "with", "from", "look", "police", "sir",
        "yes", "not", "hello", "sorry", "thanks", "video", "audio",
    }
    suspicious = []
    for chunk in latin_chunks:
        lower = chunk.lower()
        proper_name = bool(re.fullmatch(r"[A-Z][a-z]{2,}", chunk) or re.fullmatch(r"[A-Z]{2,8}", chunk))
        if lower not in common and not proper_name:
            suspicious.append(lower)
    # A mixed script is not itself corruption. Require several non-name Latin
    # fragments before discarding recognized evidence.  The same technical
    # term can legitimately appear in text/dialogue/narrative projections of
    # one event, so repeated copies are one signal rather than three.
    distinct_suspicious = set(suspicious)
    if len(distinct_suspicious) < 3:
        return False
    cjk_count = len(re.findall(r"[\u4e00-\u9fff]", text))
    latin_total = sum(len(chunk) for chunk in distinct_suspicious)
    return latin_total >= 9 and cjk_count >= 4


def _split_dialogues(value: Any) -> list[str]:
    text = _clean_dialogue(value)
    if not text:
        return []
    parts = [part.strip() for part in re.split(r"\s*/\s*", text) if part.strip()]
    cleaned: list[str] = []
    for part in parts:
        if _looks_like_dialogue_noise(part):
            continue
        part = _normalize_dialogue_speaker_for_prompt(part)
        if not part:
            continue
        if not _is_dialogue_text(part) and len(part) <= 2:
            continue
        key = _dialogue_key(part)
        replaced = False
        for index, old in enumerate(cleaned):
            old_key = _dialogue_key(old)
            if key and old_key and (key == old_key or _similar(key, old_key) >= 0.94):
                if _is_dialogue_text(part) and not _is_dialogue_text(old):
                    cleaned[index] = part
                replaced = True
                break
            if key and old_key and len(key) >= 4 and len(old_key) >= 4 and (key in old_key or old_key in key):
                if len(key) > len(old_key):
                    cleaned[index] = part
                replaced = True
                break
        if not replaced:
            cleaned.append(part)
    return cleaned


def _raw_entry_time_range(entry: dict[str, Any]) -> tuple[float, float]:
    time_range = entry.get("time_range") if isinstance(entry.get("time_range"), dict) else {}
    clip = entry.get("clip") if isinstance(entry.get("clip"), dict) else {}
    source_clips = entry.get("source_clip_summary") or entry.get("source_clips") or []
    start = _safe_float(entry.get("start"), _safe_float(time_range.get("start"), _safe_float(clip.get("start_time"))))
    end = _safe_float(entry.get("end"), _safe_float(time_range.get("end"), _safe_float(clip.get("end_time"), start)))
    if isinstance(source_clips, list) and source_clips:
        starts = [_safe_float(item.get("start"), start) for item in source_clips if isinstance(item, dict)]
        ends = [_safe_float(item.get("end"), end) for item in source_clips if isinstance(item, dict)]
        if starts:
            start = min(starts)
        if ends:
            end = max(ends)
    return start, max(end, start)


def _iter_raw_dialogue_text_sources(entry: dict[str, Any]):
    for key in ("audio_asr_text", "audio_text", "ocr_dialogue_check_text", "dialogue", "voice", "voice_full", "text"):
        value = entry.get(key)
        if value:
            yield str(value)
    for container_key in ("structure_card", "manifest", "recognition"):
        container = entry.get(container_key)
        if not isinstance(container, dict):
            continue
        for key in ("audio_asr_text", "audio_text", "ocr_dialogue_check_text", "dialogue", "voice", "text"):
            value = container.get(key)
            if value:
                yield str(value)
        for key in ("dialogue_turns", "audio_lines", "dialogue_asr"):
            values = container.get(key)
            if isinstance(values, list):
                for value in values:
                    if value:
                        yield str(value)


def _repair_final_story_track_text_fields(entries: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    result: list[dict[str, Any]] = []
    changed_rows = 0
    changed_dialogues = 0
    for item in entries or []:
        copied = dict(item)
        context = " ".join(str(copied.get(key) or "") for key in ("text", "narrative", "dialogue", "voice"))
        changed = False
        for key in ("text", "narrative", "dialogue", "voice"):
            if not copied.get(key):
                continue
            fixed = repair_video_copywriting_known_asr_ocr_dialogue_errors(copied.get(key), context)
            if fixed != copied.get(key):
                copied[key] = fixed
                changed = True
        fixed_dialogues: list[str] = []
        for dialogue in copied.get("dialogues") or _split_dialogues(copied.get("dialogue")):
            fixed = repair_video_copywriting_known_asr_ocr_dialogue_errors(dialogue, context)
            for part in _split_dialogues(fixed):
                if part and not any(_dialogue_key(part) == _dialogue_key(old) for old in fixed_dialogues):
                    fixed_dialogues.append(part)
            if fixed != dialogue:
                changed_dialogues += 1
                changed = True
        if fixed_dialogues:
            copied["dialogues"] = fixed_dialogues
            copied["dialogue"] = " / ".join(fixed_dialogues)
        if changed:
            copied["dialogue_text_repaired"] = True
            changed_rows += 1
        result.append(copied)
    return result, {
        "enabled": True,
        "changed_rows": changed_rows,
        "changed_dialogues": changed_dialogues,
    }


_LEGACY_EVIDENCE_STRIP_CHARS = (
    " \t\r\n|,;:[](){}\"'"
    "\uff0c\u3002\uff1b\uff1a\u3001\uff01\uff1f\uff08\uff09\u201c\u201d\u2018\u2019"
)
_LEGACY_EVIDENCE_META_PREFIXES = (
    "\u6e90\u8bc1\u636e\u6bb5",
    "\u5199\u4f5c\u7ea6\u675f",
    "\u4f4e\u7f6e\u4fe1\u8865\u5f3a",
    "\u4f4e\u7f6e\u4fe1\u8865\u5f3a\u6765\u6e90",
    "\u5267\u60c5\u6876\u4fdd\u5b88\u8bc1\u636e\u8865\u5f3a",
)
_LEGACY_EVIDENCE_META_EXACT = {
    "\u5b57\u5e55/\u97f3\u9891\u672a\u6807\u660e",
    "\u65e0\u660e\u663e\u539f\u58f0\u5bf9\u767d",
}


def _is_legacy_evidence_markup_text(value: Any) -> bool:
    text = str(value or "")
    lower = text.lower()
    return bool(
        "|" in text
        or "source:" in lower
        or "shots:" in lower
        or "ocr_low:" in lower
        or "visual_change" in lower
        or re.search(r"^\s*\]\s*", text)
        or re.search(r"\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*->\s*\d{1,2}:\d{2}", text)
        or any(mark in text for mark in _LEGACY_EVIDENCE_META_PREFIXES)
    )


def _legacy_evidence_piece_is_meta_only(value: Any) -> bool:
    text = re.sub(r"\s+", " ", str(value or "")).strip(_LEGACY_EVIDENCE_STRIP_CHARS)
    if not text:
        return True
    lower = text.lower()
    if text in _LEGACY_EVIDENCE_META_EXACT:
        return True
    if re.fullmatch(r"(?:\u6e90\u8bc1\u636e\u6bb5|source)\s*[:：]?\s*[\d,]*", text, flags=re.IGNORECASE):
        return True
    if any(text.startswith(prefix) for prefix in _LEGACY_EVIDENCE_META_PREFIXES):
        return True
    if "source:" in lower and not re.search(r"[\u4e00-\u9fff]", text):
        return True
    if re.fullmatch(r"(?:source\s*:\s*[\d,\s]+)?[\s\uff0c,;:\uff1a\uff1b]*(?:shots\s*:\s*\d+)?[\s\uff0c,;:\uff1a\uff1b]*(?:visual_change|mixed)?", lower):
        return True
    if lower in {"visual_change", "mixed"}:
        return True
    return False


def _clean_legacy_evidence_piece(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip(_LEGACY_EVIDENCE_STRIP_CHARS)
    if not text:
        return ""
    if _legacy_evidence_piece_is_meta_only(text):
        return ""
    text = re.sub(r"^\s*\]\s*", "", text).strip(_LEGACY_EVIDENCE_STRIP_CHARS)
    text = re.sub(r"^\s*\u6e90\u8bc1\u636e\u6bb5\s*\d+\s*", "", text).strip(_LEGACY_EVIDENCE_STRIP_CHARS)
    had_machine_markup = bool(re.search(r"(?i)\b(?:source|shots|ocr_low|asr)\s*:", text) or "visual_change" in text.lower())
    text = re.sub(r"(?i)\bsource\s*:\s*[\d,\s]+", " ", text)
    text = re.sub(r"(?i)\bshots\s*:\s*\d+", " ", text)
    text = re.sub(r"(?i)\b(?:OCR_low|ASR)\s*:\s*", " ", text)
    text = re.sub(r"(?i)\b(?:visual_change|mixed)\b", " ", text)
    text = re.sub(
        r"\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*->\s*\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?",
        " ",
        text,
    )
    if had_machine_markup:
        text = re.sub(r"^\s*\u955c\u5934\s*[\uff0c,;:\uff1a\uff1b]*\s*", "", text)
    text = re.sub(r"\s+", " ", text).strip(_LEGACY_EVIDENCE_STRIP_CHARS)
    if _legacy_evidence_piece_is_meta_only(text):
        return ""
    if text in _LEGACY_EVIDENCE_META_EXACT:
        return ""
    return text


def _clean_legacy_evidence_text(value: Any) -> str:
    text = str(value or "")
    if not text:
        return ""
    if "|" not in text:
        return _clean_legacy_evidence_piece(text)
    cleaned: list[str] = []
    for part in text.split("|"):
        piece = _clean_legacy_evidence_piece(part)
        if not piece:
            continue
        if any(piece == old or _similar(piece, old) >= 0.9 for old in cleaned):
            continue
        cleaned.append(piece)
        if len(cleaned) >= 3:
            break
    return "\uff1b".join(cleaned)


def _clean_visual_text(value: Any) -> str:
    text = _text(value)
    if _is_legacy_evidence_markup_text(text):
        text = _clean_legacy_evidence_text(text)
    text = re.sub(r"^(?:写作镜头|画面|镜头|视觉|原片保留)\s*[:：|]\s*", "", text)
    text = re.sub(r"^(?:依据|推进作用)\s*[:：]\s*", "", text)
    text = re.sub(r"\s+", " ", text).strip(" ，。；;|")
    if _looks_like_evidence_meta_text(text):
        return ""
    if _looks_like_mixed_language_noise(text):
        return ""
    return text


def _looks_like_evidence_meta_text(value: Any) -> bool:
    text = re.sub(r"\s+", " ", str(value or "")).strip(" ，。；;|")
    if not text:
        return False
    if re.fullmatch(r"源证据段\d+", text):
        return True
    if text.startswith(("写作约束", "低置信补强", "低置信补强来源", "剧情桶保守证据补强")):
        return True
    if text.startswith("模型原始稀疏输出摘要") and len(text) <= 220:
        return True
    return bool("只使用本行源证据" in text or "不扩写未落盘细节" in text)


_GENERIC_STORY_TEXTS = {
    "原声对白推进当前人物关系",
    "对白推进当前人物关系",
    "原片对白推进当前人物关系",
    "字幕/音频未标明",
}


def _is_generic_story_text(value: Any) -> bool:
    text = _clean_visual_text(value)
    return not text or text in _GENERIC_STORY_TEXTS


def _clip_text(value: Any, max_chars: int) -> str:
    text = _clean_visual_text(value)
    if not text:
        return ""
    max_chars = max(4, int(max_chars or 0))
    text = _strip_unbalanced_quote_tail(text)
    if len(text) <= max_chars:
        return text
    units = [part.strip(" ，。；、,.;:：") for part in re.split(r"[，。；,.;:：]+", text) if part.strip()]
    if units:
        kept: list[str] = []
        for unit in units:
            candidate = "，".join(kept + [unit])
            if len(candidate) > max_chars:
                break
            kept.append(unit)
        if kept:
            joined = "，".join(kept)
            joined = _strip_unbalanced_quote_tail(joined)
            if joined:
                return joined
    cut = text[:max_chars].rstrip(" ，。；、,.;:：")
    return _strip_unbalanced_quote_tail(cut)


def _extract_story_spine_field(body: str, field_name: str) -> str:
    pattern = rf"(?:^|[；;|])\s*{re.escape(field_name)}\s*=\s*(.*?)(?=(?:[；;|]\s*(?:场面锚点|画面时长|解说重点|同段细节顺序|文字/字幕锚点|可用原声段)\s*=)|$)"
    match = re.search(pattern, str(body or ""))
    return _clean_visual_text(match.group(1)) if match else ""


def _normalize_story_spine_focus(value: Any, fallback_visual: Any = "") -> str:
    text = _clean_visual_text(value)
    if not text:
        return ""
    text = re.sub(r"^(?:解说重点|事件推进)\s*[:：=]\s*", "", text).strip(" ，。；;")
    if "本场人物被什么事卡住" in text:
        return ""
    text = re.sub(r"^先讲清", "", text)
    text = re.sub(r"^先讲", "", text)
    text = re.sub(r"^讲清", "", text)
    text = re.sub(r"^讲", "", text)
    text = text.replace("，再讲", "，")
    text = text.replace("再讲", "，")
    text = text.replace("，最后落到", "，")
    text = text.replace("最后落到", "，")
    text = text.replace("，最后回到", "，")
    text = text.replace("最后回到", "，")
    text = text.replace("怎么挽留", "试图挽留")
    text = text.replace("怎样改变", "改变")
    text = re.sub(r"(.{1,14})为什么([^，。；;]+)", r"\1\2的原因", text)
    text = _dedupe_sentence_units(text).strip(" ，。；;")
    if _looks_like_visual_label_text(text):
        projected = _visual_group_story_projection({"text": fallback_visual or text})
        return projected if projected != text else ""
    if len(_norm(text)) < 6:
        return ""
    return _clip_text(text, 86)


def _organized_story_spine_entries(organized_timeline: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for index, raw_line in enumerate(str(organized_timeline or "").splitlines(), 1):
        line = raw_line.strip()
        if "解说重点=" not in line:
            continue
        match = re.match(
            r"^\s*(?:\d+\.\s*)?\[(?P<start>[\d:.]+)\s*(?:->|-|—|–)\s*(?P<end>[\d:.]+)\]\s*(?P<body>.+)$",
            line,
        )
        if not match:
            continue
        body = match.group("body")
        focus_text = _extract_story_spine_field(body, "解说重点")
        scene_anchor = _extract_story_spine_field(body, "场面锚点")
        detail_text = _extract_story_spine_field(body, "同段细节顺序")
        dialogue_text = _extract_story_spine_field(body, "可用原声段")
        story_text = _normalize_story_spine_focus(focus_text, scene_anchor or detail_text)
        if not story_text and (scene_anchor or detail_text):
            story_text = _visual_group_story_projection({"text": scene_anchor or detail_text})
        if not story_text:
            continue
        start = _parse_timecode_seconds(match.group("start"))
        end = max(_parse_timecode_seconds(match.group("end")), start)
        raw_clues = []
        for clue in (scene_anchor, detail_text):
            clipped = _clip_text(clue, 120)
            if clipped and not any(_similar(clipped, old) >= 0.88 for old in raw_clues):
                raw_clues.append(clipped)
        entries.append(
            {
                "event_id": f"ORG-SPINE-{index:04d}",
                "track_kind": "story_spine",
                "event_kind": "copywriting_story_spine",
                "org": "剧情骨架",
                "start": round(start, 3),
                "end": round(end, 3),
                "start_text": _format_time(start),
                "end_text": _format_time(end),
                "text": story_text,
                "visual": story_text,
                "narrative": story_text,
                "dialogue": dialogue_text,
                "dialogues": _split_dialogues(dialogue_text),
                "raw_visual_text": "；".join(raw_clues),
                "cut_visual_clues": raw_clues,
                "story_spine_candidate": True,
                "source_rows": 1,
                "source_event_ids": [],
                "evidence_priority": "copywriting story spine > visual anchor",
            }
        )
    return entries


def _strip_unbalanced_quote_tail(value: Any) -> str:
    text = _clean_visual_text(value)
    if not text:
        return ""
    quote_pairs = (("“", "”"), ("《", "》"), ("「", "」"), ("（", "）"), ("(", ")"))
    for left, right in quote_pairs:
        if text.count(left) > text.count(right):
            text = text.rsplit(left, 1)[0].rstrip(" ，。；、,.;:：")
        elif text.count(right) > text.count(left):
            text = text.replace(right, "", text.count(right) - text.count(left)).rstrip(" ，。；、,.;:：")
    weak_verbs = ("引向", "转入", "交代", "推进", "呈现", "展示", "说明", "明确", "点出", "进入", "形成", "制造")
    while text:
        units = [part.strip(" ，。；、,.;:：") for part in re.split(r"[，。；、,.;:：]+", text) if part.strip()]
        if not units:
            return ""
        tail = units[-1]
        if any(tail.endswith(verb) for verb in weak_verbs):
            units = units[:-1]
            text = "，".join(units).rstrip(" ，。；、,.;:：")
            continue
        break
    return text


def _dedupe_sentence_units(value: Any) -> str:
    text = _clean_visual_text(value)
    if not text:
        return ""
    units = [part.strip(" ，。；、,.;:：") for part in re.split(r"[，。；,.;:：]+", text) if part.strip()]
    if len(units) <= 1:
        return text
    kept: list[str] = []
    for unit in units:
        if len(unit) <= 1:
            continue
        if any(unit == old or _similar(unit, old) >= 0.88 for old in kept):
            continue
        kept.append(unit)
    return "，".join(kept) if kept else text


def _merge_story_fragments(primary: str, secondary: str, *, max_chars: int) -> str:
    primary = _dedupe_sentence_units(primary)
    secondary = _dedupe_sentence_units(secondary)
    if not primary:
        return _clip_text(secondary, max_chars)
    if not secondary or _similar(primary, secondary) >= 0.82:
        return _clip_text(primary, max_chars)
    units: list[str] = []
    for source in (primary, secondary):
        for part in re.split(r"[，。；,.;:：]+", source):
            unit = part.strip(" ，。；、,.;:：")
            if not unit or len(unit) <= 1:
                continue
            if any(unit == old or _similar(unit, old) >= 0.86 for old in units):
                continue
            units.append(unit)
            if len("，".join(units)) >= max_chars:
                break
        if len("，".join(units)) >= max_chars:
            break
    return _clip_text("，".join(units), max_chars)


def _is_low_information_story(value: Any) -> bool:
    text = _clean_visual_text(value)
    if not text:
        return True
    compact = _norm(text)
    if len(compact) <= 2:
        return True
    low_phrases = {
        "直接",
        "外部追索",
        "过场",
        "转场",
        "人物分散站位",
        "追逐链条开始成型",
        "追车行动继续升级",
        "追逐进入尾声",
    }
    return text in low_phrases


def _contains_any(text: str, marks: tuple[str, ...]) -> bool:
    return any(mark and mark in text for mark in marks)


_HIGH_VALUE_VISUAL_MICRO_DETAIL_MARKS = (
    "卫生巾", "卫生用品", "卫生棉", "护垫", "纱布", "绷带", "创可贴", "纸巾", "毛巾",
    "伤口", "创口", "腹部", "肚子", "侧腹", "腰侧", "流血", "血迹", "大片血", "浑身是血",
    "止血", "包扎", "处理伤口", "处理血迹", "按住", "按在", "贴上", "贴住", "撕开", "拆开",
    "翻找", "拿出", "塞进", "盖住", "包住",
)

_HIGH_VALUE_MARKS = (
    "杀", "死", "枪", "爆炸", "追", "抓", "逃", "毒", "警", "交易", "医院", "威胁",
    "求情", "家法", "反转", "真相", "身份", "证据", "发现", "决定", "崩溃", "冲突",
    "亲人", "家人", "朋友", "同伴", "对手", "上司", "下属", "兄弟", "姐妹",
) + _HIGH_VALUE_VISUAL_MICRO_DETAIL_MARKS

_LOW_VALUE_MARKS = (
    "远景", "航拍", "外立面", "草地", "园区", "灯光", "建筑", "道路", "人群散开",
    "空间层次", "环境", "过场", "转场",
)

_VISUAL_LABEL_MARKS = (
    "身穿", "男性", "女性", "男子", "女子", "年轻男子", "年轻女性", "中年男性", "中年女性",
    "看向", "看着", "注视", "望向", "前方", "转头", "回头", "低头", "抬头",
    "站在", "坐在", "走在", "行走", "前行", "渐行渐远", "双手", "表情", "神情", "眼神",
    "嘴角", "微笑", "笑容", "眼眶", "眼泪", "流泪", "泛红", "若有所思", "沉思", "凝重",
    "皱眉", "疑惑", "委屈", "不满",
    "镜头转向", "镜头切到", "镜头给到", "画面切至", "镜头", "有人正沿着", "有人", "沿着", "走下",
    "跟在后面", "张望", "身体前倾", "戴帽子", "指着前方", "背着双肩包", "穿梭",
    "挂断电话", "转身", "撑在", "翻看", "查看", "紧随其后", "追赶",
    "旋转楼梯", "楼梯", "室外", "背景模糊", "固定镜头", "跟随镜头", "近景", "中景", "全景", "特写",
    "移动的汽车后座", "汽车后座", "车内", "积雪", "雪地", "户外", "街道", "地下车库", "电梯间",
    "办公室内", "病房内", "室内", "走廊", "登机桥", "休息室", "台球室", "酒吧", "黑色背景",
    "纯黑背景", "白色字幕", "白色演职员", "演职员字幕", "字幕滚动", "字幕继续滚动", "屏幕滚动", "画面恢复", "闪回画面",
)

_COPYWRITING_STORY_SIGNAL_MARKS = _HIGH_VALUE_MARKS + (
    "调查", "审讯", "追问", "质问", "交代", "确认", "发现", "查证", "核对", "锁定",
    "证据", "文件", "资料", "证件", "辞职信", "授权证", "照片", "监控", "白板", "电脑",
    "屏幕", "电话", "通话", "医院", "病房", "病床", "氧气", "昏迷", "医生", "手术",
    "离开", "行李", "机场", "登机", "候机", "出租车", "车牌", "行车记录仪",
    "枪", "手枪", "血迹", "警戒线", "警察", "制服", "墓碑", "白菊", "危险",
)


def _visual_label_score(value: Any) -> int:
    text = _clean_visual_text(value)
    if not text:
        return 0
    return sum(1 for mark in _VISUAL_LABEL_MARKS if mark and mark in text)


def _story_signal_score(value: Any) -> int:
    text = _clean_visual_text(value)
    if not text:
        return 0
    return sum(1 for mark in _COPYWRITING_STORY_SIGNAL_MARKS if mark and mark in text)


def _looks_like_bracketed_visual_action_text(value: Any) -> bool:
    text = str(value or "").strip()
    match = re.match(r"^\s*\[[^\]]{1,20}\]\s*(?P<body>.+)$", text)
    if not match:
        return False
    body = match.group("body")
    return bool(
        re.search(
            r"(身穿|看向|看着|转头|回头|低头|抬头|皱眉|疑惑|神色|表情|眼神|拿着|挂断电话|转身|走到|坐在|站在|撑在|翻看|查看|打电话|走动|台球室|酒吧)",
            body,
        )
    )


def _looks_like_visual_label_text(value: Any) -> bool:
    text = _clean_visual_text(value)
    if not text:
        return False
    if _is_dialogue_text(text) and not _looks_like_bracketed_visual_action_text(text):
        return False
    visual_score = _visual_label_score(text)
    story_score = _story_signal_score(text)
    if _contains_any(text, _HIGH_VALUE_VISUAL_MICRO_DETAIL_MARKS):
        return False
    if ("黑色背景" in text or "纯黑背景" in text) and ("字幕" in text or "演职员" in text):
        return True
    if "移动的汽车后座" in text and story_score <= 2:
        return True
    if re.search(r"(镜头(?:转向|切到|给到)|画面切至|有人正沿着|旋转楼梯|沿着楼梯|走下楼梯|走下旋转楼梯|地下车库|电梯间|车窗外背景模糊)", text):
        return True
    if "身穿" in text:
        return True
    if visual_score >= 1 and re.search(r"(嘴角|微笑|笑容|眼眶|眼泪|流泪|泛红|沉思|凝重|若有所思|皱眉|疑惑|委屈|不满|表情|神情|眼神)", text):
        return True
    if visual_score >= 3 and story_score <= 3:
        return True
    if visual_score >= 2 and re.search(r"(看向|看着|注视|站在|坐在|走在|行走|转头|回头|前方|渐行渐远|张望|跟在后面)", text):
        return True
    return False


def _visual_story_tags_from_text(value: Any) -> set[str]:
    text = _clean_visual_text(value)
    tags: set[str] = set()
    if not text:
        return tags
    if any(mark in text for mark in ("黑色背景", "纯黑背景", "白色字幕", "白色演职员", "演职员字幕", "字幕滚动", "字幕继续滚动", "片尾")):
        tags.add("credits")
    if any(mark in text for mark in ("医院", "病房", "病床", "病号服", "氧气", "昏迷", "医生", "手术")):
        tags.add("hospital")
    if any(mark in text for mark in ("文件", "资料", "证件", "辞职信", "授权证", "电脑", "屏幕", "白板", "照片", "监控", "行车记录仪")):
        tags.add("evidence")
    if any(mark in text for mark in ("廉政公署", "调查", "审讯", "审讯室", "调查员", "警察", "警服", "警戒线", "办公室", "办公区")):
        tags.add("investigation")
    if any(mark in text for mark in ("机场", "登机", "候机", "登机桥")):
        tags.add("airport")
    if any(mark in text for mark in ("雪地", "积雪", "行李", "离开")):
        tags.add("departure")
    if any(mark in text for mark in ("汽车", "车内", "后座", "出租车", "车牌", "街道", "路上", "驾驶", "地下车库", "电梯间")):
        tags.add("transit")
    if any(mark in text for mark in ("大学", "学生", "休息室", "校园")):
        tags.add("campus")
    if any(mark in text for mark in ("推搡", "愤怒", "指着前方", "冲突", "争吵", "争执", "打起来", "对峙", "追赶", "紧随其后")):
        tags.add("conflict")
    if any(mark in text for mark in ("镜头转向", "镜头切到", "镜头给到", "画面切至", "旋转楼梯", "楼梯", "走廊", "室外", "室内", "地下车库", "电梯间", "台球室", "酒吧", "跟在后面", "张望", "穿梭")):
        tags.add("staging")
    if any(mark in text for mark in ("电话", "手机", "通话")):
        tags.add("phone")
    if any(mark in text for mark in ("枪", "手枪", "血迹", "墓碑", "白菊", "警戒线", "现场")):
        tags.add("danger")
    if _contains_any(text, _HIGH_VALUE_VISUAL_MICRO_DETAIL_MARKS):
        tags.add("wound_detail")
        tags.add("danger")
    if any(mark in text for mark in ("嘴角", "微笑", "笑容", "眼眶", "眼泪", "流泪", "泛红", "沉思", "凝重", "若有所思")):
        tags.add("emotion")
    return tags


def _visual_group_story_projection(group: list[dict[str, Any]] | dict[str, Any] | None) -> str:
    rows = [group] if isinstance(group, dict) else list(group or [])
    tags: set[str] = set()
    for item in rows:
        if not isinstance(item, dict):
            continue
        for key in ("text", "visual", "narrative", "shot"):
            tags.update(_visual_story_tags_from_text(item.get(key)))
    if not tags:
        return "这段画面把人物带出上一场关系压力，继续往下一处剧情推"
    if "credits" in tags and ("danger" in tags or "evidence" in tags or "investigation" in tags):
        return "片尾字幕一边滚动，一边用回闪补出案件后果，把前面埋下的账逐步结清"
    if "credits" in tags:
        return "片尾字幕滚起，故事进入最后收束"
    if "airport" in tags:
        return "登机桥这场离别，把人物关系推到告别后的空白里"
    if "hospital" in tags and ("departure" in tags or "transit" in tags):
        return "病房、车内和雪地来回切，把几个人的命运分成几条岔路"
    if "evidence" in tags and "investigation" in tags:
        return "调查线从怀疑走到查证，文件、屏幕和证件开始把线索钉实"
    if "wound_detail" in tags:
        return "角色处理伤口或血迹的细节把危险处境直接亮出来"
    if "danger" in tags:
        return "回闪把危险后果亮出来，案件不再只是暗线追查"
    if "hospital" in tags:
        return "病房这条线压住人物命运，后面的选择也被逼得更紧"
    if "departure" in tags:
        return "雪地里的离开不是普通转场，而是把这段关系推向告别"
    if "evidence" in tags:
        return "文件、屏幕和照片把调查往前钉了一步，疑点开始有了落点"
    if "campus" in tags and "conflict" in tags:
        return "休息室里的冲突被推到明面上，年轻角色的关系开始撕开口子"
    if "campus" in tags and "staging" in tags:
        return "校园支线从室内转到走廊，冲突暂时换了位置但关系没有缓下来"
    if "campus" in tags:
        return "校园支线接上主线，年轻角色之间的冲突被推到台前"
    if "phone" in tags:
        return "电话把两个空间拧到一起，人物关系也被继续追问"
    if "transit" in tags:
        return "车内和路上的转场把人物带向下一处线索"
    if "staging" in tags:
        return "场面从上一处冲突转到下一处，人物关系继续往前挪"
    if "emotion" in tags:
        return "人物情绪短暂露出来，给这段关系的变化垫了一下"
    return "这一段把场面换过去，也把人物情绪往下一场推"


def _project_visual_label_entry_text(entry: dict[str, Any]) -> str:
    if not isinstance(entry, dict):
        return ""
    if _split_dialogues(entry.get("dialogue")) or _split_dialogues(entry.get("voice")):
        raw = _clean_visual_text(entry.get("text") or entry.get("visual") or entry.get("narrative"))
        if _looks_like_visual_label_text(raw):
            projected = _visual_group_story_projection(entry)
            if projected and not projected.startswith("这一段"):
                return f"{projected}，对白把矛盾继续往前推"
            return "这场对话把矛盾继续往前推，人物关系没有松下来"
        return ""
    raw_text = _clean_visual_text(entry.get("text") or entry.get("visual") or entry.get("narrative") or entry.get("shot"))
    if not _looks_like_visual_label_text(raw_text):
        return ""
    return _visual_group_story_projection(entry)


def _is_visual_projection_entry(entry: dict[str, Any]) -> bool:
    return isinstance(entry, dict) and bool(entry.get("_visual_story_projection"))


def _group_visual_projection_runs(candidates: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []

    def flush_current() -> None:
        nonlocal current
        if current:
            groups.append(current)
            current = []

    for item in candidates or []:
        if not _is_visual_projection_entry(item):
            flush_current()
            groups.append([item])
            continue
        if not current:
            current = [item]
            continue
        last_end = max(row["_end"] for row in current)
        gap = item["_start"] - last_end
        next_span = max(item["_end"], last_end) - current[0]["_start"]
        has_emotion_only = bool(
            "emotion" in _visual_story_tags_from_text(item.get("raw_visual_text") or item.get("text"))
            or any("emotion" in _visual_story_tags_from_text(row.get("raw_visual_text") or row.get("text")) for row in current[-2:])
        )
        max_projection_span = 56.0 if has_emotion_only else 42.0
        if gap <= 8.0 and next_span <= max_projection_span and not _groups_have_scene_break(current, [item]):
            current.append(item)
        else:
            flush_current()
            current = [item]
    flush_current()
    return groups


def _entry_duration(entry: dict[str, Any]) -> float:
    return max(_safe_float(entry.get("end")) - _safe_float(entry.get("start")), 0.0)


def _entry_score(entry: dict[str, Any]) -> float:
    text = " ".join(
        _text(entry.get(key))
        for key in ("text", "visual", "narrative", "voice", "speaker", "shot", "event_kind")
    )
    duration = _entry_duration(entry)
    score = 1.0
    if _is_dialogue_evidence(entry):
        score += 3.0
    else:
        score += 2.0
    if _is_dialogue_text(entry.get("text")) or _is_dialogue_text(entry.get("voice")):
        score += 1.3
    if entry.get("video_pic"):
        score += 0.3
    if entry.get("story_spine_candidate"):
        score += 2.2
    if 1.0 <= duration <= 8.0:
        score += 0.35
    elif duration > 20.0:
        score -= 0.35
    if _contains_any(text, _HIGH_VALUE_MARKS):
        score += 1.2
    if _contains_any(text, _LOW_VALUE_MARKS):
        score -= 0.45
    if not _norm(text):
        score -= 3.0
    return score


def _target_rows(duration_seconds: float, candidates: list[dict[str, Any]]) -> int:
    duration_seconds = max(duration_seconds, 0.0)
    if duration_seconds <= 0 and candidates:
        duration_seconds = max(_safe_float(item.get("end")) for item in candidates)
    minutes = max(duration_seconds / 60.0, 0.1)
    if minutes <= 30:
        target = minutes * 4.6 + 18
    elif minutes <= 60:
        target = minutes * 4.45 + 35
    elif minutes <= 150:
        target = minutes * 4.35 + 18
    else:
        # Long films and drama collections scale by chapter instead of a fixed cap.
        target = minutes * 3.85 + min(minutes / 120.0, 8.0) * 24
    density = len(candidates) / minutes
    if density >= 10.0:
        target *= 1.08
    target = int(round(target))
    target = max(target, min(len(candidates), 18))
    return max(1, min(target, len(candidates)))


def _target_row_band(duration_seconds: float, candidates: list[dict[str, Any]]) -> dict[str, Any]:
    duration_seconds = max(duration_seconds, 0.0)
    if duration_seconds <= 0 and candidates:
        duration_seconds = max(_safe_float(item.get("end")) for item in candidates)
    minutes = max(duration_seconds / 60.0, 0.1)
    center = _target_rows(duration_seconds, candidates)
    density = len(candidates) / minutes if minutes else 0.0
    dialogue_density = sum(1 for item in candidates if _is_dialogue_evidence(item)) / minutes if minutes else 0.0
    action_density = sum(
        1
        for item in candidates
        if _contains_any(" ".join(str(item.get(key) or "") for key in ("text", "narrative", "voice")), _HIGH_VALUE_MARKS)
    ) / minutes if minutes else 0.0
    tolerance = 0.12
    if density >= 7.0 or dialogue_density >= 2.4:
        tolerance += 0.04
    if action_density >= 0.7:
        tolerance += 0.03
    if minutes > 180:
        tolerance += 0.03
    lower = int(round(center * max(0.72, 1.0 - tolerance)))
    upper = int(round(center * (1.0 + tolerance)))
    lower = max(1, min(lower, len(candidates)))
    upper = max(lower, min(upper, len(candidates)))
    return {
        "center": center,
        "lower": lower,
        "upper": upper,
        "duration_minutes": round(minutes, 3),
        "candidate_density_per_minute": round(density, 3),
        "dialogue_density_per_minute": round(dialogue_density, 3),
        "action_density_per_minute": round(action_density, 3),
        "policy": "adaptive_range_by_duration_density_dialogue_and_action",
    }


def _adaptive_long_split_seconds(duration_seconds: float, candidates: list[dict[str, Any]]) -> float:
    duration_seconds = max(duration_seconds, 0.0)
    if duration_seconds <= 0 and candidates:
        duration_seconds = max(_safe_float(item.get("end")) for item in candidates)
    minutes = max(duration_seconds / 60.0, 0.1)
    density = len(candidates) / minutes if minutes else 0.0
    if minutes <= 30:
        base = 14.5
    elif minutes <= 150:
        base = 16.5
    elif minutes <= 360:
        base = 18.5
    else:
        base = 21.0
    if density >= 7.0:
        base -= 1.0
    elif density <= 3.5:
        base += 1.0
    return max(12.0, min(base, 24.0))


def _meaningful_candidates(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for raw in entries or []:
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        text = _clean_visual_text(item.get("text"))
        visual = _clean_visual_text(item.get("visual"))
        narrative = _clean_visual_text(item.get("narrative"))
        voice = _clean_dialogue(item.get("voice"))
        dialogue_text = _clean_dialogue(text or voice)
        if _is_original(item):
            if dialogue_text and not _split_dialogues(item.get("voice")):
                item["voice"] = dialogue_text
            visual_text = visual or narrative
            if visual_text:
                item["text"] = visual_text
                item["visual"] = visual_text
                item["narrative"] = narrative or visual_text
            elif dialogue_text:
                item["text"] = dialogue_text
            else:
                item["_silent_original"] = True
                item["text"] = narrative or visual or text
            if not _norm(item["text"]):
                continue
        else:
            item["text"] = _visual_candidate_text(item)
            item["visual"] = visual or item["text"]
            item["narrative"] = narrative or visual or item["text"]
            has_dialogue = bool(_split_dialogues(item.get("dialogue")) or _split_dialogues(item.get("voice")))
            if not _norm(item["text"]) and not has_dialogue:
                continue
        item["_score"] = _entry_score(item)
        item["_start"] = _safe_float(item.get("start"))
        item["_end"] = max(_safe_float(item.get("end"), item["_start"]), item["_start"])
        candidates.append(item)
    candidates.sort(key=lambda item: (item["_start"], item["_end"], -float(item.get("_score", 0.0))))
    deduped: list[dict[str, Any]] = []
    for item in candidates:
        recent = deduped[-5:]
        if any(abs(item["_start"] - old["_start"]) <= 0.2 and _similar(item.get("text", ""), old.get("text", "")) >= 0.92 for old in recent):
            continue
        deduped.append(item)
    return deduped


def _group_candidates(candidates: list[dict[str, Any]], duration_seconds: float, target: int) -> list[list[dict[str, Any]]]:
    if not candidates:
        return []
    visual_projection_groups = _group_visual_projection_runs(candidates)
    if len(candidates) <= max(int(target * 1.4), target + 180):
        return visual_projection_groups
    duration_seconds = max(duration_seconds, candidates[-1]["_end"])
    target_seconds = max(duration_seconds / max(target, 1), 3.0)
    max_group_seconds = min(max(target_seconds * 1.35, 8.0), 28.0)
    max_gap_seconds = min(max(target_seconds * 0.65, 2.8), 9.0)
    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    for block in visual_projection_groups:
        block_is_projection_run = len(block) > 1 and all(_is_visual_projection_entry(row) for row in block)
        if block_is_projection_run:
            if current:
                groups.append(current)
                current = []
            groups.append(block)
            continue
        for item in block:
            if not current:
                current = [item]
                continue
            start = current[0]["_start"]
            last_end = max(row["_end"] for row in current)
            next_span = max(item["_end"], last_end) - start
            gap = item["_start"] - last_end
            current_dialogues = sum(1 for row in current if _is_dialogue_evidence(row))
            next_is_dialogue = _is_dialogue_evidence(item)
            high_value_break = item.get("_score", 0.0) >= 5.8 and next_span >= target_seconds * 1.05 and len(current) >= 2
            dialogue_overflow = next_is_dialogue and current_dialogues >= 6 and next_span > 18.0
            scene_break = _groups_have_scene_break(current, [item])
            if next_span > max_group_seconds or gap > max_gap_seconds or high_value_break or dialogue_overflow or scene_break:
                groups.append(current)
                current = [item]
            else:
                current.append(item)
    if current:
        groups.append(current)
    return groups


def _select_visual(group: list[dict[str, Any]]) -> tuple[str, str]:
    visual_group = group
    target_signature = _group_scene_signature(group)
    if target_signature:
        signed_rows = [item for item in group if _entry_scene_signature(item) == target_signature and _visual_candidate_text(item)]
        if signed_rows:
            visual_group = [item for item in group if _entry_scene_signature(item) in {"", target_signature}]
    ranked = sorted(
        [item for item in visual_group if _visual_candidate_text(item)],
        key=lambda item: (-float(item.get("_score", 0.0)), item["_start"]),
    )
    texts: list[str] = []
    narratives: list[str] = []
    for item in ranked:
        text = _visual_candidate_text(item)
        narrative = _visual_candidate_narrative(item, fallback=text)
        if text and not any(_similar(text, old) >= 0.86 for old in texts):
            texts.append(text)
        if narrative and not any(_similar(narrative, old) >= 0.86 for old in narratives):
            narratives.append(narrative)
        if len(texts) >= 2 and len(narratives) >= 1:
            break
    visual = "，".join(texts[:2]).strip("，")
    narrative = "，".join(narratives[:2]).strip("，")
    return visual, narrative


def _select_dialogues(group: list[dict[str, Any]]) -> list[str]:
    selected: list[str] = []
    group_start = min(item["_start"] for item in group)
    group_end = max(item["_end"] for item in group)
    if group_end - group_start > 30.0:
        group_end = group_start + 30.0
    for item in sorted(group, key=lambda row: (row["_start"], -float(row.get("_score", 0.0)))):
        if item["_start"] > group_end + 0.2:
            continue
        parts = []
        if _is_dialogue_text(item.get("text")) or _is_original(item):
            parts.extend(_split_dialogues(item.get("text")))
        parts.extend(_split_dialogues(item.get("dialogue")))
        parts.extend(_split_dialogues(item.get("voice")))
        for part in parts:
            if len(selected) >= 8:
                return selected
            if not any(_similar(part, old) >= 0.92 for old in selected):
                selected.append(part)
    return selected


def _merge_group(group: list[dict[str, Any]], index: int, video_name: str = "") -> dict[str, Any]:
    start = min(item["_start"] for item in group)
    end = max(item["_end"] for item in group)
    visual, narrative = _select_visual(group)
    dialogues = _select_dialogues(group)
    if group and all(_is_visual_projection_entry(item) for item in group):
        projected = _visual_group_story_projection(group) or visual or narrative
        if projected:
            visual = projected
            narrative = projected
    visual = _strip_unbalanced_quote_tail(visual)
    narrative = _strip_unbalanced_quote_tail(narrative)
    dialogue_only = bool(dialogues) and not visual
    if not visual and not dialogues:
        visual = _strip_unbalanced_quote_tail(group[0].get("text"))
    if not narrative:
        narrative = visual
    source_ids: list[str] = []
    for item in group:
        raw_source_ids = item.get("source_event_ids")
        if not isinstance(raw_source_ids, list):
            raw_source_ids = [item.get("event_id") or item.get("source_event_id")]
        for source_id in raw_source_ids:
            source_id = str(source_id or "").strip()
            if source_id and source_id not in source_ids:
                source_ids.append(source_id)
    raw_visual_clues: list[str] = []
    for item in group:
        clue_values: list[Any] = []
        existing_clues = item.get("cut_visual_clues")
        if isinstance(existing_clues, list):
            clue_values.extend(existing_clues)
        elif existing_clues:
            clue_values.append(existing_clues)
        clue_values.extend((item.get("raw_visual_text"), item.get("visual"), item.get("narrative")))
        for clue_value in clue_values:
            clue = _clean_visual_text(clue_value)
            if not clue or _similar(clue, visual) >= 0.92:
                continue
            if not any(_similar(clue, old) >= 0.88 for old in raw_visual_clues):
                raw_visual_clues.append(_clip_text(clue, 160))
            if len(raw_visual_clues) >= 6:
                break
        if len(raw_visual_clues) >= 6:
            break
    pics: list[Any] = []
    for item in group:
        raw_pics = item.get("video_pic")
        if isinstance(raw_pics, list):
            pics.extend(raw_pics)
        elif raw_pics:
            pics.append(raw_pics)
        if len(pics) >= 4:
            break
    org = "原片" if dialogues and not visual else "成片轨"
    if visual and dialogues:
        org = "混合"
    cut_window_start = max(0.0, start - 1.2)
    cut_window_end = max(end + 1.2, cut_window_start + 4.0)
    return {
        "event_id": f"FST-{index:04d}",
        "layer": "final_story_track",
        "track_kind": "dialogue_only" if dialogue_only else "story_event",
        "visual_story_projection": bool(group and all(_is_visual_projection_entry(item) for item in group)),
        "terminal_event_node_rescue": any(bool(item.get("terminal_event_node_rescue")) for item in group),
        "start": round(start, 3),
        "end": round(max(end, start), 3),
        "start_text": _format_time(start),
        "end_text": _format_time(max(end, start)),
        "text": visual,
        "dialogue": " / ".join(dialogues),
        "dialogues": dialogues,
        "narrative": narrative,
        "org": org,
        "video": video_name,
        "video_pic": pics[:4],
        "cut_visual_clues": raw_visual_clues,
        "cut_window_start": round(cut_window_start, 3),
        "cut_window_end": round(cut_window_end, 3),
        "cut_window_text": f"{_format_time(cut_window_start)} -> {_format_time(cut_window_end)}",
        "source_rows": len(group),
        "source_event_ids": source_ids[:12],
        "score": round(max(float(item.get("_score", 0.0)) for item in group), 3),
        "evidence_priority": "vision > asr > ocr/cor",
    }


def _compress_groups(groups: list[list[dict[str, Any]]], target: int) -> list[list[dict[str, Any]]]:
    if len(groups) <= target:
        return groups
    hard_limit = max(target, int(target * 1.06))
    merged: list[list[dict[str, Any]]] = []
    idx = 0
    while idx < len(groups):
        current = list(groups[idx])
        while len(groups) - idx + len(merged) > hard_limit and idx + 1 < len(groups):
            nxt = groups[idx + 1]
            start = min(item["_start"] for item in current)
            end = max(item["_end"] for item in nxt)
            score = max(float(item.get("_score", 0.0)) for item in current + nxt)
            dialogue_count = sum(1 for item in current + nxt if _is_dialogue_evidence(item))
            silent_original_count = sum(1 for item in current + nxt if item.get("_silent_original"))
            visual_count = sum(1 for item in current + nxt if not _is_dialogue_evidence(item))
            max_span = 13.5
            if dialogue_count >= 2:
                max_span = 8.5
            elif silent_original_count or visual_count >= 2:
                max_span = 11.5
            if end - start > max_span:
                break
            if score >= 6.4 and dialogue_count >= 3:
                break
            if _groups_have_scene_break(current, nxt):
                break
            current.extend(nxt)
            idx += 1
        merged.append(current)
        idx += 1
    return merged


def _dedupe_final_story_dialogues(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    recent_dialogues: list[tuple[float, str]] = []
    for raw in entries or []:
        item = dict(raw)
        start = _safe_float(item.get("start"))
        dialogues = []
        for dialogue in list(item.get("dialogues") or _split_dialogues(item.get("dialogue"))):
            key = _dialogue_key(dialogue)
            if not key:
                continue
            if any(key == old_key and abs(start - old_start) <= 12.0 for old_start, old_key in recent_dialogues[-24:]):
                continue
            dialogues.append(dialogue)
            recent_dialogues.append((start, key))
        item["dialogues"] = dialogues
        item["dialogue"] = " / ".join(dialogues)
        if item.get("track_kind") == "dialogue_only" and not dialogues:
            continue
        result.append(item)
    return result


def _enforce_final_story_time_order(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered: list[dict[str, Any]] = []
    previous_end = 0.0
    for raw in sorted(entries or [], key=lambda item: (_safe_float(item.get("start")), _safe_float(item.get("end")))):
        item = dict(raw)
        start = _safe_float(item.get("start"))
        end = max(_safe_float(item.get("end"), start), start)
        if ordered and start < previous_end:
            if item.get("terminal_event_node_rescue"):
                previous_item = ordered[-1]
                previous_start = _safe_float(previous_item.get("start"))
                previous_span = max(0.0, previous_end - previous_start)
                rescue_span = max(0.0, end - start)
                if (
                    start > previous_start + 0.45
                    and end <= previous_end + 0.001
                    and previous_span > rescue_span + 0.45
                ):
                    for key in ("text", "narrative"):
                        rescue_text = _clean_visual_text(item.get(key))
                        previous_text = _clean_visual_text(previous_item.get(key))
                        if rescue_text and (
                            not previous_text or _similar(rescue_text, previous_text) < 0.92
                        ):
                            previous_item[key] = (
                                f"{previous_text}，{rescue_text}" if previous_text else rescue_text
                            )
                    previous_dialogues = list(
                        previous_item.get("dialogues")
                        or _split_dialogues(previous_item.get("dialogue"))
                    )
                    for dialogue in (
                        item.get("dialogues") or _split_dialogues(item.get("dialogue"))
                    ):
                        if not any(_similar(dialogue, old) >= 0.92 for old in previous_dialogues):
                            previous_dialogues.append(dialogue)
                    previous_item["dialogues"] = previous_dialogues
                    previous_item["dialogue"] = " / ".join(previous_dialogues)
                    previous_source_ids = list(previous_item.get("source_event_ids") or [])
                    for source_id in item.get("source_event_ids") or []:
                        if source_id and source_id not in previous_source_ids:
                            previous_source_ids.append(source_id)
                    previous_item["source_event_ids"] = previous_source_ids[:12]
                    previous_item["terminal_event_node_rescue"] = True
                    continue
                if start > previous_start + 0.45 and previous_span > rescue_span + 0.45:
                    previous_item["end"] = round(start, 3)
                    previous_item["end_text"] = _format_time(start)
                    previous_end = start
            adjusted = previous_end
            if start >= previous_end - 0.001:
                pass
            elif end - adjusted >= 0.45:
                start = adjusted
            elif item.get("track_kind") == "dialogue_only" or end <= previous_end + 0.15:
                continue
            else:
                start = adjusted
                end = start + 0.45
        item["start"] = round(start, 3)
        item["end"] = round(max(end, start), 3)
        item["start_text"] = _format_time(start)
        item["end_text"] = _format_time(max(end, start))
        ordered.append(item)
        previous_end = max(previous_end, max(end, start))
    for index, item in enumerate(ordered, 1):
        item["event_id"] = f"FST-{index:04d}"
    return ordered


def _split_text_units(value: Any) -> list[str]:
    text = _dedupe_sentence_units(value)
    if not text:
        return []
    return [part.strip(" ，。；、,.;:：") for part in re.split(r"[；;。]+|(?<=，)", text) if part.strip(" ，。；、,.;:：")]


def _distribute_units(units: list[str], parts: int) -> list[str]:
    parts = max(1, int(parts or 1))
    if not units:
        return [""] * parts
    result: list[list[str]] = [[] for _ in range(parts)]
    for index, unit in enumerate(units):
        bucket = min(int(index * parts / max(len(units), 1)), parts - 1)
        result[bucket].append(unit)
    return [_dedupe_sentence_units("，".join(group)) for group in result]


def _split_long_final_story_entries(entries: list[dict[str, Any]], *, max_seconds: float = 16.5) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    max_seconds = max(4.0, float(max_seconds or 16.5))
    for raw in entries or []:
        item = dict(raw)
        start = _safe_float(item.get("start"))
        end = max(_safe_float(item.get("end"), start), start)
        duration = end - start
        if duration <= max_seconds:
            result.append(item)
            continue
        if item.get("visual_story_projection") and duration <= 30.0:
            result.append(item)
            continue
        dialogues = list(item.get("dialogues") or _split_dialogues(item.get("dialogue")))
        visual_units = _split_text_units(item.get("text"))
        narrative_units = _split_text_units(item.get("narrative"))
        if duration <= 30.0 and len(dialogues) <= 1 and len(visual_units) + len(narrative_units) <= 2:
            result.append(item)
            continue
        duration_parts = int(math.ceil(duration / max_seconds))
        thirty_second_parts = int(math.ceil(duration / 30.0))
        evidence_parts = max(len(dialogues), len(visual_units), len(narrative_units), 2)
        parts = max(2, min(duration_parts, max(evidence_parts, thirty_second_parts), 40))
        visual_chunks = _distribute_units(visual_units, parts)
        narrative_chunks = _distribute_units(narrative_units, parts)
        dialogue_chunks: list[list[str]] = [[] for _ in range(parts)]
        for index, dialogue in enumerate(dialogues):
            bucket = min(int(index * parts / max(len(dialogues), 1)), parts - 1)
            dialogue_chunks[bucket].append(dialogue)
        for index in range(parts):
            part_start = start + duration * index / parts
            part_end = start + duration * (index + 1) / parts
            copied = dict(item)
            copied["start"] = round(part_start, 3)
            copied["end"] = round(part_end, 3)
            copied["start_text"] = _format_time(part_start)
            copied["end_text"] = _format_time(part_end)
            copied["text"] = visual_chunks[index] or narrative_chunks[index] or _clean_visual_text(item.get("text"))
            copied["narrative"] = narrative_chunks[index] or visual_chunks[index] or _clean_visual_text(item.get("narrative"))
            copied["dialogues"] = dialogue_chunks[index]
            copied["dialogue"] = " / ".join(dialogue_chunks[index])
            copied["split_from_event_id"] = item.get("event_id", "")
            copied["split_part"] = index + 1
            copied["split_total"] = parts
            copied["source_rows"] = item.get("source_rows", 1)
            result.append(copied)
    for index, item in enumerate(result, 1):
        item["event_id"] = f"FST-{index:04d}"
    return result


def _compact_dialogue_for_timeline(dialogue: str, max_items: int = 4) -> str:
    parts = _split_dialogues(dialogue)
    if not parts:
        return ""
    max_items = max(1, int(max_items or 4))
    kept = parts[:max_items]
    suffix = " / ..." if len(parts) > max_items else ""
    return " / ".join(kept) + suffix


def _dialogue_body(value: Any) -> str:
    text = _clean_dialogue(value)
    text = re.sub(r"^\s*\[[^\]]{1,20}\]\s*", "", text)
    return _strip_dialogue_performance_prefix(text).strip()


def _compact_dialogue_items_for_prompt(dialogues: list[str], *, max_items: int = 2, max_chars: int = 58) -> str:
    compact: list[str] = []
    seen: list[str] = []
    for dialogue in dialogues:
        body = _dialogue_body(dialogue)
        if not body:
            continue
        key = _dialogue_key(body)
        if not key or any(key == old or _similar(key, old) >= 0.92 for old in seen):
            continue
        seen.append(key)
        text = dialogue.strip()
        if len(text) > max_chars:
            speaker = ""
            match = re.match(r"^(\[[^\]]{1,20}\])\s*(.+)$", text)
            if match:
                speaker = match.group(1)
                body_text = match.group(2)
                text = speaker + body_text[: max(8, max_chars - len(speaker) - 3)].rstrip(" ，。；、,.;:：") + "..."
            else:
                text = text[: max_chars - 3].rstrip(" ，。；、,.;:：") + "..."
        compact.append(text)
        if len(compact) >= max_items:
            break
    return " / ".join(compact)


def _entry_prompt_value(item: dict[str, Any]) -> float:
    text = " ".join(str(item.get(key) or "") for key in ("text", "dialogue", "narrative"))
    value = float(item.get("score") or 0.0)
    if item.get("dialogue"):
        value += 0.8
    if _contains_any(text, _HIGH_VALUE_MARKS):
        value += 1.2
    if _is_generic_story_text(item.get("text")) and not _clean_visual_text(item.get("narrative")):
        value -= 1.0
    return value


def _short_story_sentence(item: dict[str, Any], *, max_chars: int = 42) -> str:
    text = _dedupe_sentence_units(item.get("text"))
    narrative = _dedupe_sentence_units(item.get("narrative"))
    if _is_generic_story_text(text):
        text = ""
    if _is_generic_story_text(narrative):
        narrative = ""
    if _is_low_information_story(text):
        text = ""
    if _is_low_information_story(narrative):
        narrative = ""
    if not text:
        return _clip_text(narrative, max_chars)
    if not narrative or _similar(text, narrative) >= 0.82:
        return _clip_text(text, max_chars)
    prompt_value = _entry_prompt_value(item)
    if prompt_value >= 7.2:
        return _merge_story_fragments(text, narrative, max_chars=max_chars + 6)
    if prompt_value >= 6.6 and len(text) <= 22:
        return _merge_story_fragments(text, narrative, max_chars=max_chars)
    return _clip_text(text, max_chars)


def _dialogue_for_story_sentence(item: dict[str, Any], dialogues: list[str]) -> str:
    if not dialogues:
        return ""
    prompt_value = _entry_prompt_value(item)
    has_named_speaker = any(_is_dialogue_text(dialogue) for dialogue in dialogues)
    is_dialogue_only = item.get("track_kind") == "dialogue_only"
    has_story_mark = _contains_any(" ".join(dialogues), _HIGH_VALUE_MARKS)
    if not (is_dialogue_only or has_named_speaker or has_story_mark or prompt_value >= 7.0):
        return ""
    max_items = 2 if is_dialogue_only or prompt_value >= 7.2 else 1
    return _compact_dialogue_items_for_prompt(dialogues, max_items=max_items, max_chars=44)


def _should_attach_dialogue_to_story_line(item: dict[str, Any], story: str, dialogue: str, dialogues: list[str]) -> bool:
    if not story or not dialogue or item.get("track_kind") == "dialogue_only":
        return False
    prompt_value = _entry_prompt_value(item)
    dialogue_text = " ".join(dialogues or [])
    has_named_speaker = any(_is_dialogue_text(dialogue) for dialogue in dialogues or [])
    has_story_mark = _contains_any(" ".join([story, dialogue_text]), _HIGH_VALUE_MARKS)
    if has_story_mark or prompt_value >= 8.6:
        return len(story) <= 46 and len(dialogue) <= 58
    if has_named_speaker and prompt_value >= 7.6:
        return len(story) <= 36 and len(dialogue) <= 48
    return len(story) <= 18 and len(dialogue) <= 34


def _final_prompt_line(item: dict[str, Any], dialogues: list[str]) -> str:
    story = _short_story_sentence(item)
    dialogue = _dialogue_for_story_sentence(item, dialogues)
    if story and dialogue and item.get("track_kind") != "dialogue_only":
        if _should_attach_dialogue_to_story_line(item, story, dialogue, dialogues):
            return f"{story} | 对白证据：{dialogue}"
        return story
    return dialogue or story


def format_final_story_track_timeline(entries: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    previous_dialogue_keys: list[str] = []
    for item in entries or []:
        start = _format_time_short(item.get("start"))
        end = _format_time_short(item.get("end", item.get("start")))
        raw_dialogues = list(item.get("dialogues") or _split_dialogues(item.get("dialogue")))
        novel_dialogues: list[str] = []
        for dialogue in raw_dialogues:
            key = _dialogue_key(dialogue)
            if not key:
                continue
            if any(key == old or _similar(key, old) >= 0.92 for old in previous_dialogue_keys[-18:]):
                continue
            previous_dialogue_keys.append(key)
            novel_dialogues.append(dialogue)
        line_text = _final_prompt_line(item, novel_dialogues)
        if not line_text:
            continue
        lines.append(f"[{start}-{end}] {line_text}")
    return "\n".join(lines).strip()


def validate_final_story_track(entries: list[dict[str, Any]], stats: dict[str, Any] | None = None, timeline_text: str = "") -> dict[str, Any]:
    stats = dict(stats or {})
    ordered = sorted(entries or [], key=lambda item: (_safe_float(item.get("start")), _safe_float(item.get("end"))))
    source_end_seconds = _safe_float(stats.get("source_end_seconds"))
    output_end_seconds = max((_safe_float(item.get("end")) for item in ordered), default=0.0)
    tail_gap_seconds = max(source_end_seconds - output_end_seconds, 0.0)
    tail_tolerance_seconds = 0.35
    overlaps = 0
    previous = None
    for item in ordered:
        if previous and _safe_float(item.get("start")) < _safe_float(previous.get("end")) - 0.001:
            overlaps += 1
        previous = item
    duplicate_dialogues = 0
    seen_dialogues: list[tuple[float, str]] = []
    for item in ordered:
        start = _safe_float(item.get("start"))
        dialogues = item.get("dialogues")
        if not isinstance(dialogues, list):
            dialogues = _split_dialogues(item.get("dialogue"))
        for dialogue in dialogues:
            key = _dialogue_key(dialogue)
            if not key:
                continue
            if any(key == old_key and abs(start - old_start) <= 12.0 for old_start, old_key in seen_dialogues[-80:]):
                duplicate_dialogues += 1
                continue
            seen_dialogues.append((start, key))
    mixed_noise_rows = 0
    for item in ordered:
        text = " ".join(str(item.get(key) or "") for key in ("text", "dialogue", "narrative"))
        if _looks_like_mixed_language_noise(text):
            mixed_noise_rows += 1
    timeline_lines = [line.strip() for line in str(timeline_text or "").splitlines() if line.strip()]
    timeline_weak_tail_rows = 0
    timeline_quote_bad_rows = 0
    timeline_mixed_noise_rows = 0
    weak_tails = ("引向", "转入", "交代", "推进", "呈现", "展示", "说明", "明确", "点出", "进入", "形成", "制造")
    for line in timeline_lines:
        body = re.sub(r"^\[[^\]]+\]\s*", "", line).strip(" ，。；、,.;:：")
        if any(body.endswith(tail) for tail in weak_tails):
            timeline_weak_tail_rows += 1
        if _looks_like_mixed_language_noise(line):
            timeline_mixed_noise_rows += 1
        for left, right in (("“", "”"), ("《", "》"), ("「", "」"), ("（", "）")):
            if line.count(left) != line.count(right):
                timeline_quote_bad_rows += 1
                break
    durations = [_entry_duration(item) for item in ordered]
    rows_over_30s = sum(1 for duration in durations if duration > 30.0)
    band = stats.get("target_row_band") if isinstance(stats.get("target_row_band"), dict) else {}
    lower = int(band.get("lower", 0) or 0)
    upper = int(band.get("upper", 10**9) or 10**9)
    output_rows = len(ordered)
    in_adaptive_band = bool(lower <= output_rows <= upper) if band else None
    meets_adaptive_floor = bool(output_rows >= lower) if band else True
    passed = bool(
        meets_adaptive_floor
        and overlaps == 0
        and duplicate_dialogues == 0
        and mixed_noise_rows == 0
        and timeline_weak_tail_rows == 0
        and timeline_quote_bad_rows == 0
        and timeline_mixed_noise_rows == 0
        and rows_over_30s == 0
        and tail_gap_seconds <= tail_tolerance_seconds
    )
    return {
        "output_rows": output_rows,
        "adaptive_band": band,
        "in_adaptive_band": in_adaptive_band,
        "meets_adaptive_floor": meets_adaptive_floor,
        "duration_seconds": round(_safe_float(stats.get("duration_seconds")), 3),
        "duration_minutes": round(_safe_float(stats.get("duration_minutes")), 3),
        "timeline_lines": len(timeline_lines),
        "long_split_seconds": stats.get("long_split_seconds"),
        "rows_over_long_split_seconds": stats.get("rows_over_long_split_seconds"),
        "rows_over_30s": rows_over_30s,
        "overlaps": overlaps,
        "duplicate_dialogues": duplicate_dialogues,
        "mixed_noise_rows": mixed_noise_rows,
        "timeline_weak_tail_rows": timeline_weak_tail_rows,
        "timeline_quote_bad_rows": timeline_quote_bad_rows,
        "timeline_mixed_noise_rows": timeline_mixed_noise_rows,
        "source_end_seconds": round(source_end_seconds, 3),
        "output_end_seconds": round(output_end_seconds, 3),
        "tail_gap_seconds": round(tail_gap_seconds, 3),
        "tail_tolerance_seconds": tail_tolerance_seconds,
        "passed": passed,
    }


def _has_precise_tail_candidate_after(candidates: list[dict[str, Any]], output_end_seconds: float) -> bool:
    threshold = _safe_float(output_end_seconds) + 0.35
    for item in candidates or []:
        start = _safe_float(item.get("_start"), item.get("start"))
        end = _safe_float(item.get("_end"), item.get("end"))
        if end <= threshold:
            continue
        duration = max(end - start, 0.0)
        precise_tail = start >= output_end_seconds - 0.35 or duration <= 30.0
        if not precise_tail:
            continue
        text = _clean_visual_text(item.get("text"))
        narrative = _clean_visual_text(item.get("narrative"))
        dialogues = _split_dialogues(item.get("dialogue")) or _split_dialogues(item.get("voice"))
        if text or narrative or dialogues:
            return True
    return False


def build_final_story_track(
    entries: list[dict[str, Any]],
    *,
    raw_entries: list[dict[str, Any]] | None = None,
    organized_timeline: str = "",
    duration_seconds: float = 0.0,
    video_name: str = "",
) -> dict[str, Any]:
    organized_story_entries = _organized_story_spine_entries(organized_timeline)
    if organized_story_entries:
        entries = list(entries or []) + organized_story_entries
    candidates = _meaningful_candidates(entries)
    source_end_seconds = max(
        (_safe_float(item.get("_end"), item.get("end")) for item in candidates or []),
        default=0.0,
    )
    source_rows = len(entries or [])
    target_band = _target_row_band(duration_seconds, candidates)
    target = int(target_band.get("center") or _target_rows(duration_seconds, candidates))
    groups = [[candidate] for candidate in candidates]
    long_split_seconds = _adaptive_long_split_seconds(duration_seconds, candidates)
    final_entries = [_merge_group(group, index, video_name=video_name) for index, group in enumerate(groups, 1)]
    final_entries = _split_long_final_story_entries(final_entries, max_seconds=long_split_seconds)
    final_entries = _dedupe_final_story_dialogues(final_entries)
    final_entries = _enforce_final_story_time_order(final_entries)
    final_entries, character_alias_report = _apply_character_aliases_to_final_story(final_entries)
    contextual_character_report = {
        "enabled": False,
        "changed_rows": 0,
        "policy": "no_cross_movie_character_rules",
    }
    final_entries, dialogue_text_repair_report = _repair_final_story_track_text_fields(final_entries)
    final_entries = _split_long_final_story_entries(final_entries, max_seconds=long_split_seconds)
    final_entries = _dedupe_final_story_dialogues(final_entries)
    final_entries = _enforce_final_story_time_order(final_entries)
    timeline = format_final_story_track_timeline(final_entries)
    output_end_seconds = max((_safe_float(item.get("end")) for item in final_entries), default=0.0)
    if (
        source_end_seconds > output_end_seconds + 0.35
        and not _has_precise_tail_candidate_after(candidates, output_end_seconds)
    ):
        source_end_seconds = output_end_seconds
    duration_seconds = max(
        _safe_float(duration_seconds),
        max((_safe_float(item.get("end")) for item in final_entries), default=0.0),
    )
    stats = {
        "version": FINAL_STORY_TRACK_VERSION,
        "source_rows": source_rows,
        "candidate_rows": len(candidates),
        "raw_rows": len(raw_entries or []),
        "raw_key_dialogue_rescue_rows": 0,
        "organized_story_spine_rows": len(organized_story_entries),
        "organized_timeline_lines": len([line for line in str(organized_timeline or "").splitlines() if line.strip()]),
        "target_rows": target,
        "target_row_band": target_band,
        "output_rows": len(final_entries),
        "duration_seconds": round(duration_seconds, 3),
        "duration_minutes": round(duration_seconds / 60.0, 3) if duration_seconds else 0.0,
        "source_end_seconds": round(source_end_seconds, 3),
        "chapter_count": max(1, int(math.ceil((duration_seconds / 60.0) / 120.0))) if duration_seconds else 1,
        "dialogue_rows": sum(1 for item in final_entries if item.get("dialogue")),
        "visual_rows": sum(1 for item in final_entries if item.get("text")),
        "long_split_seconds": round(long_split_seconds, 3),
        "split_rows": sum(1 for item in final_entries if item.get("split_from_event_id")),
        "rows_over_long_split_seconds": sum(
            1 for item in final_entries if _entry_duration(item) > long_split_seconds
        ),
        "character_alias": character_alias_report,
        "contextual_character_repair": contextual_character_report,
        "dialogue_text_repair": dialogue_text_repair_report,
        "compression_ratio": round((len(final_entries) / source_rows), 4) if source_rows else 0.0,
        "policy": "model_timeline_rows_preserved_with_source_provenance",
    }
    quality = validate_final_story_track(final_entries, stats, timeline)
    return {
        "version": FINAL_STORY_TRACK_VERSION,
        "video": video_name,
        "stats": stats,
        "quality": quality,
        "entries": final_entries,
        "timeline_text": timeline,
    }
