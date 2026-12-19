# -*- coding: utf-8 -*-
from __future__ import annotations

import difflib
import re
from collections import Counter
from typing import Any

from shuying_app.features.video_copywriting.dialogue_text_repairs import (
    repair_video_copywriting_known_asr_ocr_dialogue_errors,
)
from shuying_app.features.video_copywriting.evidence_causal_diagnostics import (
    detect_video_copywriting_causal_gap_diagnostics,
    format_video_copywriting_causal_gap_diagnostics,
)

WRITING_EVENT_TRACK_VERSION = "shuying-writing-event-track-v16-visual-micro-detail"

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


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _text(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return repair_video_copywriting_known_asr_ocr_dialogue_errors(text)


def _norm(value: Any) -> str:
    text = re.sub(r"^\s*\[[^\]]{1,20}\]\s*", "", str(value or ""))
    return re.sub(r"[\s，。！？、,.!?:：；;|/\\\"'“”‘’（）()【】\[\]-]+", "", text.lower())


def _similar(left: Any, right: Any) -> float:
    left_key = _norm(left)
    right_key = _norm(right)
    if not left_key or not right_key:
        return 0.0
    if left_key == right_key:
        return 1.0
    return difflib.SequenceMatcher(None, left_key, right_key).ratio()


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


def _format_span(start: Any, end: Any) -> str:
    return f"{_format_time(start)} -> {_format_time(max(_safe_float(end), _safe_float(start)))}"


def _split_dialogues(value: Any) -> list[str]:
    if isinstance(value, list):
        raw_items = value
    else:
        raw_items = re.split(r"\s*/\s*|\n+", str(value or ""))
    result: list[str] = []
    for item in raw_items:
        line = _text(item)
        line = re.sub(r"^(?:原声对白|对白|voice)\s*[:：]\s*", "", line, flags=re.IGNORECASE).strip()
        line = _strip_dialogue_performance_prefix(line)
        if not line:
            continue
        if _looks_like_non_dialogue_ocr(line):
            continue
        if _looks_like_nonverbal_sound(line) or _looks_like_visual_dialogue_noise(line):
            continue
        line = _normalize_dialogue_speaker_for_event(line)
        if not line:
            continue
        key = _norm(line)
        if len(key) < 2:
            continue
        _append_non_duplicate_dialogue(result, line)
    return result


def _looks_like_non_dialogue_ocr(value: Any) -> bool:
    text = _text(value)
    if _is_real_speaker_dialogue(text):
        return False
    body = re.sub(r"^\s*\[[^\]]{1,20}\]\s*", "", text).strip()
    if re.search(r"(?:中文字幕|文字幕|字幕|翻译|校对|时间轴|压制|后期|制作)\s*[\u4e00-\u9fff]{2,4}\s*$", body):
        return True
    if re.search(r"(http|www\.|\.com|有限公司|工作室|中心|学校|医院|银行|地址|电话|热线|邮编|马尼拉)", text, re.IGNORECASE):
        return True
    if re.search(r"(入口|出口|大厅|楼层|禁止|请勿|营业|欢迎|康复中心)", text) and not re.search(r"[我你他她它咱您谁吗呢吧啊呀嘛]", text):
        return True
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
    if not text or _is_real_speaker_dialogue(text):
        return False
    if re.search(r"[:：]\s*[\u4e00-\u9fffA-Za-z]{2,}", text):
        speech_heads = ("男声", "女声", "旁人", "众人", "路人", "主持人", "记者", "新闻播报", "财经播报", "广播", "电视", "手机")
        if any(head in text for head in speech_heads):
            return False
    compact = re.sub(r"[\s/，,、。；;:：|]+", "", text)
    if re.search(r"(说|问|喊|叫|骂|求|答|告诉|解释|承认|威胁|命令|对话|对白)", compact):
        if not re.search(r"(声|音|响|噪|轰鸣|摩擦|喘息|旁白|环境|嘈杂|音乐)", compact):
            return False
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
        "声音增强",
        "声延续",
        "渐弱",
        "回声",
        "低噪",
        "提示音",
        "空调声",
        "机器",
        "运动场喧闹",
        "哨声",
    )
    if not any(mark in text for mark in sound_marks):
        return False
    if len(compact) <= 16:
        return True
    return bool(re.search(r"(声|音|响|噪|轰鸣|摩擦|喘息|旁白|环境|嘈杂|音乐|警笛|掌声|回声)", compact))


def _looks_like_visual_dialogue_noise(value: Any) -> bool:
    text = _text(value)
    if not text or _is_real_speaker_dialogue(text):
        return False
    if _looks_like_visual_label_text(text):
        return True
    visual_phrases = (
        "身穿",
        "站在",
        "坐在",
        "走向",
        "转身",
        "拿着",
        "看着",
        "神情",
        "表情",
        "眼神",
        "车内人物",
        "车厢",
        "镜头",
        "画面",
        "现场",
        "桌面",
        "办公室",
        "草地",
        "建筑",
        "新闻页面",
        "手机",
    )
    return len(_norm(text)) >= 8 and any(phrase in text for phrase in visual_phrases)


def _clean_event_text(value: Any) -> str:
    text = _text(value)
    text = _strip_dialogue_performance_prefix(text)
    text = text.replace("新中一名", "新场景中一名")
    text = re.sub(r"^(?:写作镜头|画面|镜头|视觉|原片保留|证据描述)\s*[:：|]\s*", "", text)
    text = re.sub(r"^(?:依据|推进作用|叙事作用|事件)\s*[:：]\s*", "", text)
    text = re.sub(r"这(?:个|一)?(?:镜头|画面)(?:里|中)?", "", text)
    text = re.sub(r"(?:画面|镜头)(?:显示|呈现|拍到|看到|看见)", "", text)
    text = re.sub(r"^\s*(?:可以看到|能看到|我们看到|只见)\s*", "", text)
    text = re.sub(r"\s+", " ", text).strip(" ，。；;|")
    return text


def _clean_narrative(value: Any) -> str:
    text = _clean_event_text(value)
    text = re.sub(r"^(?:交代|说明|体现|呈现|展示|点出|建立)\s*", "", text)
    text = re.sub(r"\s+", " ", text).strip(" ，。；;|")
    return text


def _truncate_by_clause(value: Any, limit: int) -> str:
    text = _clean_event_text(value)
    if len(text) <= limit:
        return text
    units = [part.strip(" ，。；、,.;:：") for part in re.split(r"[，。；,.;:：]+", text) if part.strip()]
    kept: list[str] = []
    for unit in units:
        candidate = "，".join(kept + [unit])
        if len(candidate) > limit:
            break
        kept.append(unit)
    if kept:
        return "，".join(kept)
    return text[:limit].rstrip(" ，。；、,.;:：")


def _split_clauses(value: Any) -> list[str]:
    text = _clean_event_text(value)
    return [part.strip(" ，。；、,.;:：") for part in re.split(r"[，。；,.;:：]+", text) if part.strip()]


def _dedupe_clauses(value: Any) -> str:
    kept: list[str] = []
    for clause in _split_clauses(value):
        key = _norm(clause)
        if len(key) < 2:
            continue
        if any(key == _norm(old) or _similar(clause, old) >= 0.9 for old in kept):
            continue
        kept.append(clause)
    return "，".join(kept)


def _contains_clause(left: Any, right: Any) -> bool:
    left_key = _norm(left)
    right_key = _norm(right)
    if not left_key or not right_key:
        return False
    if left_key in right_key or right_key in left_key:
        return True
    return _similar(left_key, right_key) >= 0.9


def _join_non_duplicate(parts: list[str], limit: int = 74) -> str:
    kept: list[str] = []
    for part in parts:
        part = _truncate_by_clause(_dedupe_clauses(part), limit)
        if not part:
            continue
        if any(_contains_clause(part, old) or _similar(part, old) >= 0.86 for old in kept):
            continue
        part_clauses: list[str] = []
        existing_clauses = [clause for old in kept for clause in _split_clauses(old)]
        for clause in _split_clauses(part):
            if any(_contains_clause(clause, old_clause) for old_clause in existing_clauses + part_clauses):
                continue
            part_clauses.append(clause)
        if part_clauses:
            kept.append("，".join(part_clauses))
    text = _dedupe_clauses("，".join(kept)).strip(" ，。；;|")
    return _truncate_by_clause(text, limit)


def _event_kind_from_entry(entry: dict[str, Any]) -> str:
    if _split_dialogues(entry.get("dialogues") or entry.get("dialogue")):
        return "dialogue_turn"
    raw_kind = str(entry.get("event_kind") or entry.get("track_kind") or entry.get("shot") or "").lower()
    if "action" in raw_kind or "visual" in raw_kind:
        return "action"
    return "story_event"


_VISUAL_LABEL_MARKS = (
    "身穿", "男性", "女性", "男子", "女子", "年轻男子", "年轻女性", "中年男性", "中年女性",
    "看向", "看着", "注视", "望向", "前方", "转头", "回头", "低头", "抬头",
    "站在", "坐在", "走在", "行走", "前行", "渐行渐远", "双手", "表情", "神情", "眼神",
    "嘴角", "微笑", "笑容", "眼眶", "眼泪", "流泪", "泛红", "若有所思", "沉思", "凝重",
    "皱眉", "疑惑", "委屈", "不满", "镜头转向", "镜头切到", "镜头给到", "画面切至",
    "镜头", "跟在后面", "张望", "身体前倾", "戴帽子", "转身", "追赶", "楼梯",
    "室外", "室内", "走廊", "车内", "街道", "近景", "中景", "全景", "特写",
    "黑色背景", "纯黑背景", "白色字幕", "演职员字幕", "字幕滚动", "画面恢复", "闪回画面",
)

_HIGH_VALUE_VISUAL_MICRO_DETAIL_MARKS = (
    "卫生巾", "卫生用品", "卫生棉", "护垫", "纱布", "绷带", "创可贴", "纸巾", "毛巾",
    "伤口", "创口", "腹部", "肚子", "侧腹", "腰侧", "流血", "血迹", "大片血", "浑身是血",
    "止血", "包扎", "处理伤口", "处理血迹", "按住", "按在", "贴上", "贴住", "撕开", "拆开",
    "翻找", "拿出", "塞进", "盖住", "包住",
)

_COPYWRITING_STORY_SIGNAL_MARKS = (
    "调查", "审讯", "追问", "质问", "交代", "确认", "发现", "查证", "核对", "锁定",
    "证据", "文件", "资料", "证件", "照片", "监控", "电话", "通话", "医院", "病房",
    "离开", "行李", "机场", "登机", "枪", "血迹", "警戒线", "警察", "危险",
    "抓", "杀", "逃", "交易", "真相", "威胁", "选择", "决定", "后果", "冲突",
) + _HIGH_VALUE_VISUAL_MICRO_DETAIL_MARKS


def _visual_label_score(value: Any) -> int:
    text = _clean_event_text(value)
    return sum(1 for mark in _VISUAL_LABEL_MARKS if mark in text) if text else 0


def _story_signal_score(value: Any) -> int:
    text = _clean_event_text(value)
    return sum(1 for mark in _COPYWRITING_STORY_SIGNAL_MARKS if mark in text) if text else 0


def _looks_like_bracketed_visual_action_text(value: Any) -> bool:
    text = str(value or "").strip()
    match = re.match(r"^\s*\[[^\]]{1,20}\]\s*(?P<body>.+)$", text)
    if not match:
        return False
    return bool(
        re.search(
            r"(身穿|看向|看着|转头|回头|低头|抬头|皱眉|神色|表情|眼神|拿着|转身|走到|坐在|站在|翻看|查看|走动)",
            match.group("body"),
        )
    )


def _looks_like_visual_label_text(value: Any) -> bool:
    text = _clean_event_text(value)
    if not text:
        return False
    if _is_real_speaker_dialogue(text) and not _looks_like_bracketed_visual_action_text(text):
        return False
    visual_score = _visual_label_score(text)
    story_score = _story_signal_score(text)
    if any(mark in text for mark in _HIGH_VALUE_VISUAL_MICRO_DETAIL_MARKS):
        return False
    if ("黑色背景" in text or "纯黑背景" in text) and ("字幕" in text or "演职员" in text):
        return True
    if re.search(r"(镜头(?:转向|切到|给到)|画面切至|沿着楼梯|走下楼梯|地下车库|电梯间)", text):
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
    text = _clean_event_text(value)
    tags: set[str] = set()
    if not text:
        return tags
    if any(mark in text for mark in ("黑色背景", "纯黑背景", "白色字幕", "演职员字幕", "字幕滚动", "片尾")):
        tags.add("credits")
    if any(mark in text for mark in ("医院", "病房", "病床", "氧气", "昏迷", "医生", "手术")):
        tags.add("hospital")
    if any(mark in text for mark in ("文件", "资料", "证件", "电脑", "屏幕", "白板", "照片", "监控")):
        tags.add("evidence")
    if any(mark in text for mark in ("调查", "审讯", "调查员", "警察", "警服", "警戒线", "办公室")):
        tags.add("investigation")
    if any(mark in text for mark in ("机场", "登机", "候机", "登机桥")):
        tags.add("airport")
    if any(mark in text for mark in ("雪地", "积雪", "行李", "离开")):
        tags.add("departure")
    if any(mark in text for mark in ("汽车", "车内", "后座", "出租车", "街道", "路上", "驾驶")):
        tags.add("transit")
    if any(mark in text for mark in ("推搡", "愤怒", "冲突", "争吵", "争执", "打起来", "对峙", "追赶")):
        tags.add("conflict")
    if any(mark in text for mark in ("镜头转向", "镜头切到", "镜头给到", "画面切至", "楼梯", "走廊", "室外", "室内")):
        tags.add("staging")
    if any(mark in text for mark in ("电话", "手机", "通话")):
        tags.add("phone")
    if any(mark in text for mark in ("枪", "血迹", "墓碑", "警戒线", "危险")):
        tags.add("danger")
    if any(mark in text for mark in _HIGH_VALUE_VISUAL_MICRO_DETAIL_MARKS):
        tags.add("wound_detail")
        tags.add("danger")
    if any(mark in text for mark in ("嘴角", "微笑", "笑容", "眼眶", "眼泪", "流泪", "泛红", "沉思", "凝重")):
        tags.add("emotion")
    return tags


def _visual_group_story_projection(rows: list[dict[str, Any]] | dict[str, Any] | None) -> str:
    items = [rows] if isinstance(rows, dict) else list(rows or [])
    tags: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        for key in ("text", "visual", "narrative", "shot"):
            tags.update(_visual_story_tags_from_text(item.get(key)))
    if not tags:
        return "这段画面承接上一场关系压力，继续推进当前剧情"
    if "credits" in tags and ("danger" in tags or "evidence" in tags or "investigation" in tags):
        return "片尾字幕滚动时，回闪继续补充案件后果"
    if "credits" in tags:
        return "片尾字幕滚起，故事进入最后收束"
    if "airport" in tags:
        return "登机场景把人物关系推向离别后的变化"
    if "hospital" in tags and ("departure" in tags or "transit" in tags):
        return "病房与途中场景交替，人物命运开始分岔"
    if "evidence" in tags and "investigation" in tags:
        return "调查从怀疑走向查证，现有材料让线索逐渐落定"
    if "wound_detail" in tags:
        return "角色处理伤口或血迹的细节直接压紧当前危险处境"
    if "danger" in tags:
        return "危险后果显现，事件不再只是暗线推进"
    if "hospital" in tags:
        return "病房里的变化继续压紧人物处境"
    if "departure" in tags:
        return "人物离开当前地点，关系也随之发生变化"
    if "evidence" in tags:
        return "文件与画面证据让调查继续向前推进"
    if "phone" in tags:
        return "电话把两个空间连在一起，人物关系继续推进"
    if "transit" in tags:
        return "途中场景把人物带向下一处剧情"
    if "staging" in tags:
        return "场面转到下一处，人物关系继续发展"
    if "emotion" in tags:
        return "人物情绪显露，关系变化得到进一步确认"
    return "当前场面继续承接人物行动与剧情变化"


def _project_visual_label_candidate(candidate: dict[str, Any]) -> dict[str, Any]:
    return candidate


def _cut_visual_clues_from_source(source: dict[str, Any]) -> list[str]:
    if not isinstance(source, dict):
        return []
    raw_clues = source.get("cut_visual_clues")
    values: list[Any] = []
    if isinstance(raw_clues, list):
        values.extend(raw_clues)
    elif raw_clues:
        values.append(raw_clues)
    for key in ("raw_visual_text",):
        if source.get(key):
            values.append(source.get(key))
    kept: list[str] = []
    for value in values:
        text = _clip_sentence(_clean_event_text(value), 80)
        if not text:
            continue
        if any(_similar(text, old) >= 0.88 for old in kept):
            continue
        kept.append(text)
        if len(kept) >= 6:
            break
    return kept


def _cut_window_from_source(source: dict[str, Any], start: float, end: float) -> tuple[float, float, str]:
    try:
        window_start = float(source.get("cut_window_start"))
    except (AttributeError, TypeError, ValueError):
        window_start = start - 1.2
    try:
        window_end = float(source.get("cut_window_end"))
    except (AttributeError, TypeError, ValueError):
        window_end = end + 1.2
    window_start = max(0.0, min(window_start, start))
    window_end = max(window_end, end, window_start + 4.0)
    return round(window_start, 3), round(window_end, 3), _format_span(window_start, window_end)


def _is_real_speaker_dialogue(value: Any) -> bool:
    match = re.match(r"^\s*\[([^\]]{1,20})\]\s*", str(value or ""))
    if not match:
        return False
    return _is_valid_confirmed_speaker(match.group(1))


def _speaker_name(value: Any) -> str:
    match = re.match(r"^\s*\[([^\]]{1,20})\]\s*", str(value or ""))
    if not match:
        return ""
    speaker = _clean_speaker_name(match.group(1))
    return speaker if _is_valid_confirmed_speaker(speaker) else ""


def _tag_dialogue_with_speaker(dialogue: str, speaker: str, *, force: bool = False) -> str:
    body = _dialogue_body(dialogue)
    speaker = _clean_speaker_name(speaker)
    if not body or not _is_valid_confirmed_speaker(speaker) or (_is_real_speaker_dialogue(dialogue) and not force):
        return dialogue
    return f"[{speaker}]{body}"


_GENERIC_SPEAKER_LABELS = {
    "男声", "女声", "画外", "旁白", "众人", "人群", "路人", "旁人",
    "男孩", "女孩", "男子", "女子", "男人", "女人", "老人", "青年",
    "助理", "秘书", "手下", "下属", "保镖", "警察", "警员", "护士",
    "医生", "记者", "工作人员", "提问者", "主持人", "司仪", "主播",
    "广播", "电视", "新闻", "角色", "未知角色",
}


def _looks_like_generic_speaker_label(value: Any) -> bool:
    speaker = re.sub(r"\s+", "", str(value or "")).strip()
    if not speaker:
        return True
    if speaker in _GENERIC_SPEAKER_LABELS:
        return True
    return bool(
        re.fullmatch(
            r"(?:年轻|年长|中年|老年|白发|黑发|棕发|长发|短发|穿\S{1,8}|身穿\S{1,8}|戴\S{1,8}|\S{1,8}色|\S{1,8}衣|\S{1,8}夹克|\S{1,8}西装|\S{1,8}连帽衫)?"
            r"(?:男性|女性|男子|女子|男人|女人|男孩|女孩|老人|青年|角色|路人|工作人员|警察|警员|护士|医生|助理|秘书|手下|下属|保镖|记者|主持人|主播|司仪|旁白)\d*",
            speaker,
        )
    )


def _normalize_dialogue_speaker_for_event(value: Any) -> str:
    text = _text(value)
    text = re.sub(r"^(?:原声对白|对白|voice)\s*[:：]\s*", "", text, flags=re.IGNORECASE).strip()
    text = _strip_dialogue_performance_prefix(text)
    match = re.match(r"^\s*\[([^\]]{1,20})\]\s*(.+)$", text)
    if not match:
        match = re.match(r"^\s*([^：:\n]{1,24})\s*[:：]\s*(.+)$", text)
        if not match:
            return text
    speaker = _clean_speaker_name(match.group(1))
    body = _clean_event_text(_strip_dialogue_performance_prefix(match.group(2)))
    if not body:
        return ""
    invalid_marks = ("speaker", "voice", "spk", "unknown", "未确认", "无法确认", "未知", "不确定", "原声", "对白", "字幕", "声纹")
    if speaker and not any(mark in speaker.casefold() or mark in speaker for mark in invalid_marks):
        return f"[{speaker}]{body}"
    return body


def _clean_speaker_name(value: Any) -> str:
    speaker = str(value or "").strip()
    speaker = re.sub(r"^\s*\[([^\]]{1,20})\].*$", r"\1", speaker)
    speaker = re.sub(r"^(?:speaker|spk|voice|说话人|身份|发声者)\s*[:：#-]?\s*", "", speaker, flags=re.IGNORECASE)
    speaker = re.sub(rf"\s*[（(]\s*(?:{_dialogue_performance_pattern()})\s*[）)]\s*$", "", speaker)
    speaker = speaker.strip(" []【】()（）:：；;，,。.!！?？\"'“”‘’")
    speaker = re.sub(r"\s+", " ", speaker).strip()
    if not speaker or speaker in _DIALOGUE_PERFORMANCE_WORDS:
        return ""
    if len(speaker) > 32 or re.search(r"[？?！!。；;，,、]", speaker):
        return ""
    return speaker


def _is_valid_confirmed_speaker(value: Any) -> bool:
    speaker = _clean_speaker_name(value)
    if not speaker:
        return False
    lowered = speaker.casefold()
    invalid_marks = (
        "speaker",
        "voice",
        "spk",
        "unknown",
        "未确认",
        "无法确认",
        "未知",
        "不确定",
        "原声对白",
        "对白",
        "字幕",
        "声纹",
    )
    if any(mark in lowered or mark in speaker for mark in invalid_marks):
        return False
    if _looks_like_generic_speaker_label(speaker):
        return False
    letters = [character for character in speaker if character.isalpha()]
    if not 2 <= len(letters) <= 32:
        return False
    return all(
        character.isalnum() or character.isspace() or character in "·・.'’-_"
        for character in speaker
    )


def _source_confirmed_speaker(source: dict[str, Any]) -> str:
    for key in ("speaker", "role", "character", "speaker_name"):
        speaker = _clean_speaker_name(source.get(key))
        if _is_valid_confirmed_speaker(speaker):
            return speaker
    for key in ("text", "dialogue", "voice"):
        speaker = _speaker_name(source.get(key))
        if _is_valid_confirmed_speaker(speaker):
            return speaker
    return ""


def _source_dialogue_lines_for_speaker(source: dict[str, Any], speaker: str) -> list[str]:
    lines: list[str] = []
    for key in ("voice", "dialogue", "text"):
        value = source.get(key)
        if not value:
            continue
        for line in _split_dialogues(value):
            body = _dialogue_body(line)
            if not body:
                continue
            tagged_speaker = _speaker_name(line)
            if tagged_speaker and tagged_speaker != speaker:
                continue
            if body not in lines:
                lines.append(body)
    return lines


def _build_verified_dialogue_speaker_index(
    split_cam_entries: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    by_key: dict[str, Counter] = {}
    by_source_id: dict[str, list[tuple[str, str]]] = {}
    source_rows = 0
    dialogue_rows = 0
    for source in split_cam_entries or []:
        if not isinstance(source, dict):
            continue
        speaker = _source_confirmed_speaker(source)
        if not _is_valid_confirmed_speaker(speaker):
            continue
        lines = _source_dialogue_lines_for_speaker(source, speaker)
        if not lines:
            continue
        source_rows += 1
        source_id = str(source.get("event_id") or source.get("id") or "").strip()
        for line in lines:
            key = _norm(line)
            if len(key) < 3:
                continue
            dialogue_rows += 1
            by_key.setdefault(key, Counter())[speaker] += 1
            if source_id:
                by_source_id.setdefault(source_id, []).append((key, speaker))
    unique_by_key = {
        key: next(iter(counter))
        for key, counter in by_key.items()
        if len(key) >= 4 and len(counter) == 1
    }
    return {
        "by_key": unique_by_key,
        "by_source_id": by_source_id,
        "source_rows": source_rows,
        "dialogue_rows": dialogue_rows,
        "unique_dialogue_keys": len(unique_by_key),
    }


def _speaker_from_verified_index(
    dialogue: str,
    source_ids: set[str],
    index: dict[str, Any],
) -> tuple[str, str]:
    key = _dialogue_key(dialogue)
    if len(key) >= 4:
        speaker = (index.get("by_key") or {}).get(key)
        if _is_valid_confirmed_speaker(speaker):
            return _clean_speaker_name(speaker), "verified_dialogue_exact"
    matched: list[str] = []
    for source_id in source_ids:
        for source_key, speaker in (index.get("by_source_id") or {}).get(source_id, []):
            if len(key) < 3 or len(source_key) < 3:
                continue
            if key == source_key or key in source_key or source_key in key or _similar(key, source_key) >= 0.92:
                if _is_valid_confirmed_speaker(speaker):
                    matched.append(_clean_speaker_name(speaker))
    matched = list(dict.fromkeys(matched))
    if len(matched) == 1:
        return matched[0], "verified_dialogue_source_match"
    return "", ""


def _apply_verified_dialogue_speakers(
    entries: list[dict[str, Any]],
    split_cam_entries: list[dict[str, Any]] | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    index = _build_verified_dialogue_speaker_index(split_cam_entries)
    tagged_rows = 0
    tagged_dialogues = 0
    result: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            result.append(entry)
            continue
        copied = dict(entry)
        dialogues = _split_dialogues(copied.get("dialogues") or copied.get("dialogue"))
        if not dialogues:
            result.append(copied)
            continue
        source_ids = {
            str(value or "").strip()
            for value in copied.get("source_event_ids") or []
            if str(value or "").strip()
        }
        if copied.get("event_id"):
            source_ids.add(str(copied.get("event_id")))
        fixed: list[str] = []
        changed = 0
        reasons: list[str] = []
        for dialogue in dialogues:
            if _is_real_speaker_dialogue(dialogue):
                fixed.append(dialogue)
                continue
            speaker, reason = _speaker_from_verified_index(dialogue, source_ids, index)
            if speaker:
                fixed.append(_tag_dialogue_with_speaker(dialogue, speaker))
                changed += 1
                if reason not in reasons:
                    reasons.append(reason)
            else:
                fixed.append(dialogue)
        if changed:
            copied["dialogues"] = fixed
            copied["dialogue"] = " / ".join(fixed)
            copied["verified_speaker_tagged_count"] = changed
            copied["verified_speaker_tagged_reason"] = ",".join(reasons)
            tagged_rows += 1
            tagged_dialogues += changed
        result.append(copied)
    return result, {
        "enabled": True,
        "verified_source_rows": index.get("source_rows", 0),
        "verified_dialogue_rows": index.get("dialogue_rows", 0),
        "unique_dialogue_keys": index.get("unique_dialogue_keys", 0),
        "tagged_rows": tagged_rows,
        "tagged_dialogues": tagged_dialogues,
        "policy": "current_evidence_exact_or_same_source_dialogue_only",
    }
def _dialogue_body(value: Any) -> str:
    text = re.sub(r"^\s*\[[^\]]{1,20}\]\s*", "", str(value or ""))
    return _clean_event_text(_strip_dialogue_performance_prefix(text))


def _dialogue_key(value: Any) -> str:
    return _norm(_dialogue_body(value))


def _dialogue_prefix_duplicate(left: Any, right: Any) -> bool:
    left_key = _dialogue_key(left)
    right_key = _dialogue_key(right)
    if len(left_key) < 6 or len(right_key) < 6:
        return False
    return left_key in right_key or right_key in left_key


def _append_non_duplicate_dialogue(items: list[str], dialogue: Any) -> bool:
    text = str(dialogue or "").strip()
    key = _dialogue_key(text)
    if not text or not key:
        return False
    text_speaker = _speaker_name(text)
    for index, old in enumerate(list(items)):
        old_key = _dialogue_key(old)
        if not old_key:
            continue
        if key == old_key or _similar(key, old_key) >= 0.92:
            if text_speaker and not _speaker_name(old):
                items[index] = text
            return False
        if not _dialogue_prefix_duplicate(text, old):
            continue
        old_speaker = _speaker_name(old)
        if len(key) > len(old_key):
            if old_speaker and not text_speaker:
                text = _tag_dialogue_with_speaker(text, old_speaker)
            items[index] = text
            return True
        if text_speaker and not old_speaker:
            items[index] = _tag_dialogue_with_speaker(old, text_speaker)
            return False
        return False
    items.append(text)
    return True


def _dedupe_dialogue_list(dialogues: list[Any]) -> list[str]:
    kept: list[str] = []
    for dialogue in dialogues or []:
        _append_non_duplicate_dialogue(kept, dialogue)
    return kept


def _compact_dialogues_for_cut(dialogues: list[str], *, max_items: int = 2, max_chars: int = 42) -> str:
    kept: list[str] = []
    seen: list[str] = []
    for dialogue in _dedupe_dialogue_list(dialogues):
        body = _dialogue_body(dialogue)
        key = _dialogue_key(dialogue)
        if not body or not key:
            continue
        if any(key == old or _similar(key, old) >= 0.92 for old in seen):
            continue
        seen.append(key)
        text = dialogue.strip()
        if len(text) > max_chars:
            match = re.match(r"^(\[[^\]]{1,20}\])\s*(.+)$", text)
            if match:
                speaker = match.group(1)
                body_text = match.group(2)
                text = speaker + body_text[: max(8, max_chars - len(speaker) - 3)].rstrip(" ，。；、,.;:：") + "..."
            else:
                text = text[: max_chars - 3].rstrip(" ，。；、,.;:：") + "..."
        kept.append(text)
        if len(kept) >= max_items:
            break
    return " / ".join(kept)


def _clip_sentence(value: Any, limit: int = 28) -> str:
    text = _dedupe_clauses(value).strip(" ，。；;|")
    if len(text) <= limit:
        return text
    clauses = _split_clauses(text)
    kept: list[str] = []
    for clause in clauses:
        candidate = "，".join(kept + [clause])
        if len(candidate) > limit:
            break
        kept.append(clause)
    if kept:
        return "，".join(kept)
    return text[:limit].rstrip(" ，。；、,.;:：")


def _story_fragment(entry: dict[str, Any], previous: dict[str, Any] | None, index: int) -> str:
    visual = _dedupe_clauses(_clean_event_text(entry.get("text") or entry.get("visual") or entry.get("shot")))
    narrative = _dedupe_clauses(_clean_narrative(entry.get("narrative") or ""))
    if visual and narrative and _similar(visual, narrative) < 0.86:
        return _dedupe_clauses(f"{visual}，{narrative}").strip(" ，。；;|")
    return (visual or narrative).strip(" ，。；;|")


def _build_evidence_sentence(entry: dict[str, Any], previous: dict[str, Any] | None, index: int) -> str:
    visual = _clean_event_text(entry.get("text") or entry.get("visual") or entry.get("shot"))
    narrative = _clean_narrative(entry.get("narrative") or "")
    dialogues = _split_dialogues(entry.get("dialogues") or entry.get("dialogue"))
    parts: list[str] = [visual] if visual else []
    if narrative and (not visual or _similar(visual, narrative) < 0.86):
        parts.append(narrative)
    sentence = _dedupe_clauses("，".join(parts)).strip(" ，。；;|")
    if not sentence and dialogues:
        sentence = " / ".join(dialogues)
    return sentence + "。" if sentence else ""


def _build_sentence(entry: dict[str, Any], previous: dict[str, Any] | None, index: int) -> str:
    dialogues = _split_dialogues(entry.get("dialogues") or entry.get("dialogue"))
    story = _story_fragment(entry, previous, index)
    sentence = story
    if not sentence and dialogues:
        sentence = " / ".join(dialogues)
    sentence = _dedupe_clauses(sentence).strip(" ，。；;|")
    return sentence + "。" if sentence else ""


def _should_split_key_dialogue(entry: dict[str, Any], dialogues: list[str], start: float, end: float) -> bool:
    if len(dialogues) < 2 or end - start < 4.0:
        return False
    real_speakers = sum(1 for line in dialogues if _is_real_speaker_dialogue(line))
    substantial_dialogues = sum(1 for line in dialogues if len(_dialogue_body(line)) >= 4)
    return bool(real_speakers >= 1 or substantial_dialogues >= 2)


def _dialogue_chunk_count(dialogues: list[str], start: float, end: float) -> int:
    duration = max(end - start, 0.0)
    if len(dialogues) >= 5 and duration >= 8.0:
        return 3
    return 2


def _chunk_dialogues(dialogues: list[str], chunks: int) -> list[list[str]]:
    chunks = max(1, min(chunks, len(dialogues)))
    result: list[list[str]] = [[] for _ in range(chunks)]
    for index, dialogue in enumerate(dialogues):
        bucket = min(int(index * chunks / max(len(dialogues), 1)), chunks - 1)
        result[bucket].append(dialogue)
    return [chunk for chunk in result if chunk]


def _expand_key_dialogue_source(source: dict[str, Any], start: float, end: float) -> list[dict[str, Any]]:
    dialogues = _split_dialogues(source.get("dialogues") or source.get("dialogue"))
    if not _should_split_key_dialogue(source, dialogues, start, end):
        action_expanded = _expand_action_source(source, start, end)
        if action_expanded:
            return action_expanded
        copied = dict(source)
        copied["start"] = start
        copied["end"] = end
        copied["dialogues"] = dialogues
        copied["dialogue"] = " / ".join(dialogues)
        return [copied]

    chunks = _chunk_dialogues(dialogues, _dialogue_chunk_count(dialogues, start, end))
    duration = max(end - start, 0.001)
    expanded: list[dict[str, Any]] = []
    for index, chunk in enumerate(chunks):
        part_start = start + duration * index / len(chunks)
        part_end = start + duration * (index + 1) / len(chunks)
        copied = dict(source)
        copied["start"] = part_start
        copied["end"] = part_end
        copied["dialogues"] = chunk
        copied["dialogue"] = " / ".join(chunk)
        copied["source_event_ids"] = list(source.get("source_event_ids") or ([source.get("event_id")] if source.get("event_id") else []))
        copied["split_from_event_id"] = source.get("event_id")
        copied["split_key_dialogue_index"] = index + 1
        copied["split_key_dialogue_total"] = len(chunks)
        if index > 0:
            copied["text"] = ""
            copied["visual"] = ""
            copied["shot"] = ""
            copied["narrative"] = ""
            copied["track_kind"] = "dialogue_only"
        expanded.append(copied)
    return expanded


def _action_clauses(source: dict[str, Any]) -> list[str]:
    visual = _clean_event_text(source.get("text") or source.get("visual") or source.get("shot"))
    visual = visual.replace("/", "，")
    clauses = _split_clauses(visual)
    return [clause for clause in clauses if len(_norm(clause)) >= 4]


def _expand_action_source(source: dict[str, Any], start: float, end: float) -> list[dict[str, Any]]:
    if source.get("visual_story_projection") or source.get("_visual_story_projection"):
        return []
    if _split_dialogues(source.get("dialogues") or source.get("dialogue")):
        return []
    duration = max(end - start, 0.0)
    clauses = _action_clauses(source)
    if duration < 7.5 or len(clauses) < 2:
        return []
    chunks = min(2, len(clauses))
    expanded: list[dict[str, Any]] = []
    for index in range(chunks):
        part_start = start + duration * index / chunks
        part_end = start + duration * (index + 1) / chunks
        copied = dict(source)
        copied["start"] = part_start
        copied["end"] = part_end
        copied["text"] = clauses[index]
        copied["visual"] = clauses[index]
        copied["shot"] = clauses[index]
        copied["narrative"] = _clean_narrative(source.get("narrative") or "") if index == 0 else ""
        copied["source_event_ids"] = list(source.get("source_event_ids") or ([source.get("event_id")] if source.get("event_id") else []))
        copied["split_from_event_id"] = source.get("event_id")
        copied["split_action_index"] = index + 1
        copied["split_action_total"] = chunks
        expanded.append(copied)
    return expanded


def _adaptive_coverage_gap_seconds(duration_seconds: float, entries: list[dict[str, Any]]) -> float:
    duration_seconds = max(float(duration_seconds or 0.0), 0.0)
    if 0.0 < duration_seconds <= 180.0:
        return max(6.0, min(9.0, duration_seconds / 4.0))
    minutes = max(duration_seconds / 60.0, 1.0)
    density = len(entries) / minutes
    if density >= 6.5:
        return 36.0
    if density >= 4.5:
        return 30.0
    return 24.0


def _coverage_candidate_score(candidate: dict[str, Any], gap_start: float, gap_end: float) -> float:
    text = _clean_event_text(candidate.get("text") or candidate.get("visual") or candidate.get("shot"))
    narrative = _clean_narrative(candidate.get("narrative") or "")
    dialogues = _split_dialogues(candidate.get("dialogues") or candidate.get("dialogue") or candidate.get("voice"))
    score = 0.0
    if text:
        score += min(len(text), 40) / 12.0
    if narrative:
        score += 1.0
    if dialogues:
        score += 1.4
    if any(mark in " ".join((text, narrative)) for mark in _HIGH_VALUE_VISUAL_MICRO_DETAIL_MARKS):
        score += 1.8
    start = _safe_float(candidate.get("start"))
    end = _safe_float(candidate.get("end"), start)
    center = (start + end) / 2.0
    gap_center = (gap_start + gap_end) / 2.0
    gap_span = max(gap_end - gap_start, 1.0)
    score += max(0.0, 1.0 - abs(center - gap_center) / gap_span)
    return score


def _looks_like_mixed_script_noise(value: Any) -> bool:
    text = _text(value)
    if not text:
        return True
    if "\ufffd" in text or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", text):
        return True
    if not re.search(r"[\u4e00-\u9fff]", text):
        return False
    latin_chunks = re.findall(r"[A-Za-z]{3,}", text)
    suspicious = [
        chunk
        for chunk in latin_chunks
        if not re.fullmatch(r"[A-Z][a-z]{2,}", chunk)
        and not re.fullmatch(r"[A-Z]{2,8}", chunk)
    ]
    return bool(
        len(suspicious) >= 3
        and sum(len(chunk) for chunk in suspicious) >= 9
        and len(re.findall(r"[\u4e00-\u9fff]", text)) >= 4
    )


def _dedupe_text_items(values: list[Any], limit: int = 8, *, drop_mixed_noise: bool = False) -> list[str]:
    kept: list[str] = []
    for value in values:
        text = _text(value)
        if not text:
            continue
        if drop_mixed_noise and _looks_like_mixed_script_noise(text):
            continue
        key = _norm(text)
        if len(key) < 2:
            continue
        if any(key == _norm(old) or _similar(text, old) >= 0.92 for old in kept):
            continue
        kept.append(text)
        if len(kept) >= limit:
            break
    return kept


def _event_node_to_coverage_candidate(node: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(node, dict):
        return None
    start = _safe_float(node.get("start"))
    end = max(_safe_float(node.get("end"), start), start)
    if end <= start:
        return None
    asr_lines = _dedupe_text_items(list(node.get("dialogue_asr") or []), limit=8, drop_mixed_noise=True)
    ocr_lines = _dedupe_text_items(list(node.get("ocr_check_low") or []), limit=6, drop_mixed_noise=True)
    text_parts: list[str] = []
    if asr_lines:
        text_parts.extend(asr_lines[:2])
    if ocr_lines:
        text_parts.extend([line for line in ocr_lines[:3] if line not in text_parts])
    summary_text = _clean_event_text(node.get("summary") or "")
    if summary_text and any(mark in summary_text for mark in _HIGH_VALUE_VISUAL_MICRO_DETAIL_MARKS):
        text_parts.insert(0, summary_text)
    if not text_parts:
        return None
    text = _join_non_duplicate(text_parts, limit=86)
    if not text:
        return None
    candidate = {
        "event_id": node.get("event_id") or "",
        "start": round(start, 3),
        "end": round(end, 3),
        "text": text,
        "visual": text,
        "shot": text,
        "dialogues": asr_lines,
        "dialogue": " / ".join(asr_lines),
        "narrative": "",
        "event_kind": "event_node_backfill",
        "track_kind": "copywriting_event",
        "source_event_ids": [node.get("event_id")] if node.get("event_id") else [],
        "source_rows": 1,
        "source_clip_indexes": list(node.get("source_clip_indexes") or []),
        "event_node_backfill": True,
        "event_node_kind": node.get("kind") or "",
        "evidence_priority": "event_node backfill: asr > ocr > visual",
    }
    frame_refs = [dict(frame) for frame in node.get("frame_refs") or [] if isinstance(frame, dict)]
    video_pics = [
        str(frame.get("project_path") or frame.get("path") or frame.get("local_evidence_path") or "").strip()
        for frame in frame_refs
    ]
    video_pics = [path for path in video_pics if path]
    if video_pics:
        candidate["video_pic"] = video_pics[:3]
    return candidate


def _event_node_coverage_candidates(event_timeline_nodes: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for node in event_timeline_nodes or []:
        candidate = _event_node_to_coverage_candidate(node)
        if candidate:
            candidates.append(candidate)
    candidates.sort(key=lambda item: (_safe_float(item.get("start")), _safe_float(item.get("end"))))
    return candidates


def _coverage_bridge_candidates(
    split_cam_entries: list[dict[str, Any]] | None,
    gap_start: float,
    gap_end: float,
    limit: int,
) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for raw in split_cam_entries or []:
        if not isinstance(raw, dict):
            continue
        start = _safe_float(raw.get("start"))
        end = max(_safe_float(raw.get("end"), start), start)
        if end <= gap_start + 0.25 or start >= gap_end - 0.25:
            continue
        text = _clean_event_text(raw.get("text") or raw.get("visual") or raw.get("shot"))
        narrative = _clean_narrative(raw.get("narrative") or "")
        dialogues = _split_dialogues(raw.get("dialogues") or raw.get("dialogue") or raw.get("voice"))
        if not (text or narrative or dialogues):
            continue
        copied = dict(raw)
        copied["start"] = max(start, gap_start)
        copied["end"] = min(end, gap_end)
        copied["dialogues"] = dialogues
        copied["dialogue"] = " / ".join(dialogues)
        copied = _project_visual_label_candidate(copied)
        copied["_coverage_score"] = _coverage_candidate_score(copied, gap_start, gap_end)
        candidates.append(copied)
    merged_candidates: list[dict[str, Any]] = []
    for candidate in candidates:
        sentence = _build_sentence(candidate, None, 0)
        matched = None
        for existing in merged_candidates:
            if _similar(sentence, _build_sentence(existing, None, 0)) >= 0.9:
                matched = existing
                break
        if matched is not None:
            matched["start"] = min(_safe_float(matched.get("start")), _safe_float(candidate.get("start")))
            matched["end"] = max(_safe_float(matched.get("end")), _safe_float(candidate.get("end")))
            matched["_coverage_score"] = max(_safe_float(matched.get("_coverage_score")), _safe_float(candidate.get("_coverage_score")))
            continue
        merged_candidates.append(candidate)
    expanded_merged: list[dict[str, Any]] = []
    for candidate in merged_candidates:
        start = _safe_float(candidate.get("start"))
        end = max(_safe_float(candidate.get("end"), start), start)
        duration = end - start
        if candidate.get("visual_story_projection") or candidate.get("_visual_story_projection"):
            expanded_merged.append(candidate)
            continue
        if duration <= 30.0:
            expanded_merged.append(candidate)
            continue
        chunks = max(2, min(int((duration + 27.999) // 28.0), 4))
        clauses = _action_clauses(candidate) or _split_clauses(candidate.get("text") or candidate.get("visual") or candidate.get("shot"))
        for index in range(chunks):
            copied = dict(candidate)
            copied["start"] = start + duration * index / chunks
            copied["end"] = start + duration * (index + 1) / chunks
            if clauses:
                copied["text"] = clauses[min(index, len(clauses) - 1)]
                copied["visual"] = copied["text"]
                copied["shot"] = copied["text"]
            copied["coverage_repeat_index"] = index + 1
            copied["coverage_repeat_total"] = chunks
            expanded_merged.append(copied)
    candidates = expanded_merged
    candidates.sort(key=lambda item: (-_safe_float(item.get("_coverage_score")), _safe_float(item.get("start"))))
    if limit > 1 and candidates:
        span = max(gap_end - gap_start, 0.001)
        spaced: list[dict[str, Any]] = []
        used_ids: set[int] = set()
        for slot in range(limit):
            left = gap_start + span * slot / limit
            right = gap_start + span * (slot + 1) / limit
            bucket = []
            for candidate in candidates:
                center = (_safe_float(candidate.get("start")) + _safe_float(candidate.get("end"), candidate.get("start"))) / 2.0
                if left - 1.5 <= center <= right + 1.5:
                    bucket.append(candidate)
            for candidate in sorted(bucket, key=lambda item: (-_safe_float(item.get("_coverage_score")), _safe_float(item.get("start")))):
                if id(candidate) in used_ids:
                    continue
                sentence = _build_sentence(candidate, None, 0)
                if any(_similar(sentence, _build_sentence(old, None, 0)) >= 0.86 for old in spaced):
                    continue
                spaced.append(candidate)
                used_ids.add(id(candidate))
                break
        if spaced:
            for candidate in candidates:
                if len(spaced) >= limit:
                    break
                if id(candidate) in used_ids:
                    continue
                sentence = _build_sentence(candidate, None, 0)
                if any(_similar(sentence, _build_sentence(old, None, 0)) >= 0.86 for old in spaced):
                    continue
                spaced.append(candidate)
                used_ids.add(id(candidate))
        if spaced:
            spaced.sort(key=lambda item: (_safe_float(item.get("start")), _safe_float(item.get("end"))))
            return spaced[:limit]
    kept: list[dict[str, Any]] = []
    for candidate in candidates:
        sentence = _build_sentence(candidate, None, 0)
        if any(_similar(sentence, _build_sentence(old, None, 0)) >= 0.86 for old in kept):
            continue
        kept.append(candidate)
        if len(kept) >= limit:
            break
    if len(kept) < limit:
        min_spacing = max((gap_end - gap_start) / max(limit + 1, 2) * 0.55, 6.0)
        kept_ids = {id(item) for item in kept}
        for candidate in sorted(candidates, key=lambda item: _safe_float(item.get("start"))):
            if id(candidate) in kept_ids:
                continue
            center = (_safe_float(candidate.get("start")) + _safe_float(candidate.get("end"), candidate.get("start"))) / 2.0
            if any(abs(center - ((_safe_float(old.get("start")) + _safe_float(old.get("end"), old.get("start"))) / 2.0)) < min_spacing for old in kept):
                continue
            kept.append(candidate)
            kept_ids.add(id(candidate))
            if len(kept) >= limit:
                break
    kept.sort(key=lambda item: (_safe_float(item.get("start")), _safe_float(item.get("end"))))
    return kept


def _coverage_bridge_entry(candidate: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any]:
    start = _safe_float(candidate.get("start"))
    end = max(_safe_float(candidate.get("end"), start), start)
    sentence = _build_sentence(candidate, previous, 0)
    evidence_sentence = _build_evidence_sentence(candidate, previous, 0)
    dialogues = _split_dialogues(candidate.get("dialogues") or candidate.get("dialogue") or candidate.get("voice"))
    cut_window_start, cut_window_end, cut_window_text = _cut_window_from_source(candidate, start, end)
    entry = {
        "event_id": "",
        "layer": "writing_event_track",
        "track_kind": "copywriting_event",
        "event_kind": "coverage_bridge",
        "coverage_repair": True,
        "visual_story_projection": bool(candidate.get("visual_story_projection") or candidate.get("_visual_story_projection")),
        "start": round(start, 3),
        "end": round(end, 3),
        "start_text": _format_time(start),
        "end_text": _format_time(end),
        "sentence": sentence,
        "cut_text": sentence.rstrip("。"),
        "evidence_sentence": evidence_sentence,
        "text": _clean_event_text(candidate.get("text") or candidate.get("visual") or sentence),
        "narrative": _clean_narrative(candidate.get("narrative") or ""),
        "dialogues": dialogues,
        "cut_visual_clues": _cut_visual_clues_from_source(candidate),
        "cut_window_start": cut_window_start,
        "cut_window_end": cut_window_end,
        "cut_window_text": cut_window_text,
        "source_event_ids": list(candidate.get("source_event_ids") or ([candidate.get("event_id")] if candidate.get("event_id") else [])),
        "source_rows": int(candidate.get("source_rows", 1) or 1),
        "score": _entry_score(candidate, sentence) + 0.35,
        "evidence_priority": "coverage guard: vision > asr > ocr/cor",
    }
    if candidate.get("event_node_backfill"):
        entry["event_kind"] = "event_node_backfill"
        entry["event_node_backfill"] = True
        entry["event_node_kind"] = candidate.get("event_node_kind") or ""
        entry["source_clip_indexes"] = list(candidate.get("source_clip_indexes") or [])
        entry["evidence_priority"] = "coverage guard: event_node asr > ocr > visual"
    if candidate.get("video_pic"):
        entry["video_pic"] = list(candidate.get("video_pic") or [])[:3]
    return entry


def _repair_coverage_gaps(
    entries: list[dict[str, Any]],
    split_cam_entries: list[dict[str, Any]] | None,
    duration_seconds: float,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    ordered = sorted(entries, key=lambda item: (_safe_float(item.get("start")), _safe_float(item.get("end"))))
    max_gap = _adaptive_coverage_gap_seconds(duration_seconds, ordered)
    repaired: list[dict[str, Any]] = []
    bridge_rows = 0
    max_gap_before = 0.0
    previous: dict[str, Any] | None = None
    for item in ordered:
        if previous is not None:
            gap_start = _safe_float(previous.get("end"))
            gap_end = _safe_float(item.get("start"))
            gap = gap_end - gap_start
            max_gap_before = max(max_gap_before, gap)
            if gap > max_gap:
                limit = max(1, min(6, int((gap + max_gap - 0.001) // max_gap)))
                bridges = _coverage_bridge_candidates(split_cam_entries, gap_start, gap_end, limit)
                for bridge in bridges:
                    repaired.append(_coverage_bridge_entry(bridge, previous))
                    bridge_rows += 1
        repaired.append(item)
        previous = item
    repaired.sort(key=lambda item: (_safe_float(item.get("start")), _safe_float(item.get("end"))))
    for index, item in enumerate(repaired, 1):
        item["event_id"] = f"WET-{index:04d}"
    gaps_after: list[float] = []
    previous = None
    for item in repaired:
        if previous is not None:
            gaps_after.append(max(_safe_float(item.get("start")) - _safe_float(previous.get("end")), 0.0))
        previous = item
    source_end_seconds = max(
        (_safe_float(item.get("end")) for item in split_cam_entries or [] if isinstance(item, dict)),
        default=max((_safe_float(item.get("end")) for item in repaired), default=0.0),
    )
    output_end_seconds = max((_safe_float(item.get("end")) for item in repaired), default=0.0)
    tail_gap_seconds = max(source_end_seconds - output_end_seconds, 0.0)
    tail_tolerance_seconds = 0.35
    report = {
        "enabled": True,
        "adaptive_gap_seconds": round(max_gap, 3),
        "bridge_rows": bridge_rows,
        "max_gap_before": round(max_gap_before, 3),
        "max_gap_after": round(max(gaps_after), 3) if gaps_after else 0.0,
        "source_end_seconds": round(source_end_seconds, 3),
        "output_end_seconds": round(output_end_seconds, 3),
        "tail_gap_seconds": round(tail_gap_seconds, 3),
        "tail_tolerance_seconds": tail_tolerance_seconds,
    }
    return repaired, report


def _adaptive_rhythm_target_seconds(duration_seconds: float) -> float:
    if duration_seconds >= 3 * 60 * 60:
        return 5.8
    if duration_seconds >= 90 * 60:
        return 4.8
    return 4.6


def _rhythm_split_entry(entry: dict[str, Any], split_cam_entries: list[dict[str, Any]] | None, target_seconds: float) -> list[dict[str, Any]]:
    entry = _project_visual_label_candidate(entry)
    start = _safe_float(entry.get("start"))
    end = max(_safe_float(entry.get("end"), start), start)
    duration = end - start
    if entry.get("visual_story_projection") or entry.get("_visual_story_projection"):
        return [entry]
    if duration <= target_seconds * 1.35:
        return [entry]
    max_chunks = max(2, min(int((duration + target_seconds - 0.001) // target_seconds), 4))
    dialogues = list(entry.get("dialogues") or [])
    chunks: list[dict[str, Any]] = []
    dialogue_chunks = _chunk_dialogues(dialogues, max_chunks) if len(dialogues) >= 2 else []
    clauses = _action_clauses(entry)
    if dialogue_chunks and len(dialogue_chunks) >= 2:
        for index, chunk in enumerate(dialogue_chunks):
            copied = dict(entry)
            copied["start"] = start + duration * index / len(dialogue_chunks)
            copied["end"] = start + duration * (index + 1) / len(dialogue_chunks)
            copied["dialogues"] = chunk
            copied["dialogue"] = " / ".join(chunk)
            if index > 0:
                copied["text"] = ""
                copied["visual"] = ""
                copied["shot"] = ""
                copied["narrative"] = ""
                copied["track_kind"] = "dialogue_only"
            copied["rhythm_split"] = True
            copied["rhythm_split_index"] = index + 1
            copied["rhythm_split_total"] = len(dialogue_chunks)
            copied["sentence"] = _build_sentence(copied, None, 0)
            copied["cut_text"] = copied["sentence"].rstrip("。")
            copied["evidence_sentence"] = _build_evidence_sentence(copied, None, 0)
            chunks.append(copied)
    elif len(clauses) >= 2:
        chunk_count = min(max_chunks, len(clauses))
        for index in range(chunk_count):
            copied = dict(entry)
            copied["start"] = start + duration * index / chunk_count
            copied["end"] = start + duration * (index + 1) / chunk_count
            copied["text"] = clauses[index]
            copied["visual"] = clauses[index]
            copied["shot"] = clauses[index]
            copied["narrative"] = _clean_narrative(entry.get("narrative") or "") if index == 0 else ""
            copied["dialogues"] = []
            copied["dialogue"] = ""
            copied["rhythm_split"] = True
            copied["rhythm_split_index"] = index + 1
            copied["rhythm_split_total"] = chunk_count
            copied["sentence"] = _build_sentence(copied, None, 0)
            copied["cut_text"] = copied["sentence"].rstrip("。")
            copied["evidence_sentence"] = _build_evidence_sentence(copied, None, 0)
            chunks.append(copied)
    else:
        raw_candidates = _coverage_bridge_candidates(split_cam_entries, start, end, min(max_chunks, 3))
        if len(raw_candidates) >= 2:
            previous = None
            for index, candidate in enumerate(raw_candidates):
                copied = _coverage_bridge_entry(candidate, previous)
                copied["coverage_repair"] = bool(entry.get("coverage_repair"))
                copied["rhythm_split"] = True
                copied["rhythm_split_index"] = index + 1
                copied["rhythm_split_total"] = len(raw_candidates)
                chunks.append(copied)
                previous = copied
    if len(chunks) < 2:
        return [entry]
    return chunks


def _apply_rhythm_guard(
    entries: list[dict[str, Any]],
    split_cam_entries: list[dict[str, Any]] | None,
    duration_seconds: float,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    target = _adaptive_rhythm_target_seconds(duration_seconds)
    result: list[dict[str, Any]] = []
    split_rows = 0
    for entry in sorted(entries, key=lambda item: (_safe_float(item.get("start")), _safe_float(item.get("end")))):
        chunks = _rhythm_split_entry(entry, split_cam_entries, target)
        if len(chunks) > 1:
            split_rows += len(chunks) - 1
        result.extend(chunks)
    result.sort(key=lambda item: (_safe_float(item.get("start")), _safe_float(item.get("end"))))
    for index, item in enumerate(result, 1):
        item["event_id"] = f"WET-{index:04d}"
    durations = [
        max(_safe_float(item.get("end")) - _safe_float(item.get("start")), 0.0)
        for item in result
        if _safe_float(item.get("end")) > _safe_float(item.get("start"))
    ]
    durations_sorted = sorted(durations)
    p75 = durations_sorted[int(len(durations_sorted) * 0.75)] if durations_sorted else 0.0
    report = {
        "enabled": True,
        "target_seconds": round(target, 3),
        "split_rows": split_rows,
        "duration_p75": round(p75, 3),
        "max_duration": round(max(durations_sorted), 3) if durations_sorted else 0.0,
    }
    return result, report


def _dedupe_adjacent_entries(entries: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    ordered = sorted(entries, key=lambda item: (_safe_float(item.get("start")), _safe_float(item.get("end"))))
    result: list[dict[str, Any]] = []
    merged = 0
    for item in ordered:
        if result:
            previous_end = _safe_float(result[-1].get("end"))
            item_start = _safe_float(item.get("start"))
            item_end = _safe_float(item.get("end"), item_start)
            contiguous = item_start <= previous_end + 1.25
            merged_duration = max(previous_end, item_end) - min(_safe_float(result[-1].get("start")), item_start)
            similar_sentence = _similar(result[-1].get("sentence") or "", item.get("sentence") or "") >= 0.92
        else:
            contiguous = False
            merged_duration = 0.0
            similar_sentence = False
        if similar_sentence and contiguous and merged_duration <= 30.0:
            result[-1]["end"] = round(max(_safe_float(result[-1].get("end")), _safe_float(item.get("end"))), 3)
            result[-1]["end_text"] = _format_time(result[-1]["end"])
            source_ids = list(result[-1].get("source_event_ids") or [])
            for source_id in item.get("source_event_ids") or []:
                if source_id and source_id not in source_ids:
                    source_ids.append(source_id)
            result[-1]["source_event_ids"] = source_ids
            result[-1]["deduped_adjacent_rows"] = int(result[-1].get("deduped_adjacent_rows", 0) or 0) + 1
            merged += 1
            continue
        result.append(item)
    for index, item in enumerate(result, 1):
        item["event_id"] = f"WET-{index:04d}"
    return result, merged


def _normalize_verified_speaker_flags(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for entry in entries:
        copied = dict(entry)
        tagged_count = sum(
            1
            for dialogue in copied.get("dialogues") or []
            if _is_real_speaker_dialogue(dialogue)
        )
        if copied.get("verified_speaker_tagged_count") and tagged_count <= 0:
            copied.pop("verified_speaker_tagged_count", None)
            copied.pop("verified_speaker_tagged_reason", None)
        normalized.append(copied)
    return normalized


def _compact_track_target_seconds(duration_seconds: float) -> float:
    if duration_seconds >= 6 * 60 * 60:
        return 30.0
    if duration_seconds >= 3 * 60 * 60:
        return 24.0
    if duration_seconds >= 90 * 60:
        return 18.0
    return 16.0


def _entry_main_text(entry: dict[str, Any]) -> str:
    return _clean_event_text(entry.get("cut_text") or entry.get("sentence") or entry.get("text") or entry.get("visual"))


def _join_compact_entry_texts(entries: list[dict[str, Any]], limit: int = 180) -> str:
    parts: list[str] = []
    for entry in entries:
        text = _entry_main_text(entry)
        if not text:
            continue
        text = text.rstrip(" .;|")
        if any(_contains_clause(text, old) or _similar(text, old) >= 0.88 for old in parts):
            continue
        candidate = "; ".join(parts + [text])
        if parts and len(candidate) > limit:
            break
        parts.append(text)
    sentence = _dedupe_clauses("; ".join(parts)).strip(" .;|")
    return sentence + "." if sentence else ""


def _build_compact_track_entries(
    entries: list[dict[str, Any]],
    duration_seconds: float,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    ordered = sorted(entries, key=lambda item: (_safe_float(item.get("start")), _safe_float(item.get("end"))))
    if not ordered:
        return [], {"enabled": False, "output_rows": 0}
    target_seconds = _compact_track_target_seconds(duration_seconds)
    max_seconds = min(max(target_seconds * 1.45, 20.0), 30.0)
    max_items = 5 if duration_seconds >= 3 * 60 * 60 else 4
    max_chars = 170 if duration_seconds >= 3 * 60 * 60 else 150
    compact: list[dict[str, Any]] = []
    group: list[dict[str, Any]] = []

    def flush() -> None:
        if not group:
            return
        start = _safe_float(group[0].get("start"))
        end = max(_safe_float(group[-1].get("end"), start), start)
        sentence = _join_compact_entry_texts(group, limit=max_chars + 45)
        if not sentence:
            group.clear()
            return
        dialogues: list[str] = []
        source_ids: list[str] = []
        event_node_backfill = False
        for item in group:
            event_node_backfill = event_node_backfill or bool(item.get("event_node_backfill"))
            for source_id in item.get("source_event_ids") or [item.get("event_id")]:
                source_id = str(source_id or "").strip()
                if source_id and source_id not in source_ids:
                    source_ids.append(source_id)
            for dialogue in item.get("dialogues") or []:
                dialogue = str(dialogue or "").strip()
                if not dialogue:
                    continue
                _append_non_duplicate_dialogue(dialogues, dialogue)
        compact.append(
            {
                "event_id": f"WCT-{len(compact) + 1:04d}",
                "layer": "compact_writing_track",
                "track_kind": "compact_copywriting_event",
                "event_kind": "compact_event_node_backfill" if event_node_backfill else "compact_story_event",
                "start": round(start, 3),
                "end": round(end, 3),
                "start_text": _format_time(start),
                "end_text": _format_time(end),
                "sentence": sentence,
                "cut_text": sentence.rstrip("."),
                "evidence_sentence": " / ".join(_entry_main_text(item) for item in group if _entry_main_text(item)),
                "dialogues": dialogues[:8],
                "source_event_ids": source_ids,
                "source_rows": sum(int(item.get("source_rows", 1) or 1) for item in group),
                "source_writing_rows": len(group),
                "event_node_backfill": event_node_backfill,
                "evidence_priority": "compact track keeps full evidence ids; full track remains available",
            }
        )
        group.clear()

    previous_end = None
    for entry in ordered:
        start = _safe_float(entry.get("start"))
        end = max(_safe_float(entry.get("end"), start), start)
        if group:
            group_start = _safe_float(group[0].get("start"))
            group_end = max(_safe_float(group[-1].get("end"), group_start), group_start)
            gap = start - group_end
            current_text = _entry_main_text(entry)
            current_chars = sum(len(_entry_main_text(item)) for item in group) + len(current_text)
            should_flush = (
                gap >= 9.0
                or end - group_start > max_seconds
                or len(group) >= max_items
                or current_chars > max_chars
                or (entry.get("event_node_backfill") and len(group) >= 2)
            )
            if should_flush:
                flush()
        if previous_end is not None and start - previous_end >= target_seconds * 2.2:
            flush()
        group.append(entry)
        previous_end = end
    flush()

    gaps: list[float] = []
    prev = None
    for item in compact:
        if prev is not None:
            gaps.append(max(_safe_float(item.get("start")) - _safe_float(prev.get("end")), 0.0))
        prev = item
    report = {
        "enabled": True,
        "source_rows": len(entries),
        "output_rows": len(compact),
        "target_seconds": round(target_seconds, 3),
        "max_seconds": round(max_seconds, 3),
        "avg_rows_per_compact_event": round(len(entries) / max(len(compact), 1), 3),
        "avg_sentence_chars": round(sum(len(str(item.get("sentence") or "")) for item in compact) / max(len(compact), 1), 3),
        "max_gap_seconds": round(max(gaps), 3) if gaps else 0.0,
        "event_node_backfill_rows": sum(1 for item in compact if item.get("event_node_backfill")),
        "policy": "compact_context_track_preserve_source_event_ids",
    }
    return compact, report


def _entry_score(entry: dict[str, Any], sentence: str) -> float:
    score = 1.0
    if _clean_event_text(entry.get("text") or entry.get("visual")):
        score += 1.4
    if _clean_narrative(entry.get("narrative")):
        score += 1.0
    if _split_dialogues(entry.get("dialogues") or entry.get("dialogue")):
        score += 1.2
    duration = max(_safe_float(entry.get("end")) - _safe_float(entry.get("start")), 0.0)
    if 1.5 <= duration <= 30.0:
        score += 0.4
    if re.search(r"(关系|冲突|危机|目的|选择|真相|局面|压力|失控|威胁|交易|复仇)", sentence):
        score += 0.5
    source_text = " ".join(str(entry.get(key) or "") for key in ("text", "visual", "shot", "narrative", "sentence"))
    if any(mark in source_text for mark in _HIGH_VALUE_VISUAL_MICRO_DETAIL_MARKS):
        score += 1.0
    return round(score, 3)


def _quality(entries: list[dict[str, Any]], source_count: int, duration_seconds: float) -> dict[str, Any]:
    lines = len(entries)
    dialogue_rows = sum(1 for item in entries if item.get("dialogues"))
    weak_terms = ("画面显示", "镜头显示", "可以看到", "我们看到", "证据描述")
    weak_rows = sum(1 for item in entries if any(term in str(item.get("sentence") or "") for term in weak_terms))
    over_30s = sum(1 for item in entries if _safe_float(item.get("end")) - _safe_float(item.get("start")) > 30.0)
    duplicate_rows = 0
    internal_duplicate_rows = 0
    total_sentence_chars = 0
    previous = ""
    previous_dialogue_keys: tuple[str, ...] = ()
    for item in entries:
        sentence = str(item.get("sentence") or "")
        total_sentence_chars += len(sentence)
        dialogue_keys = tuple(
            key
            for key in (
                _dialogue_key(value)
                for value in item.get("dialogues") or _split_dialogues(item.get("dialogue"))
            )
            if key
        )
        if (
            previous
            and _similar(previous, sentence) >= 0.92
            and dialogue_keys == previous_dialogue_keys
        ):
            duplicate_rows += 1
        clauses = _split_clauses(sentence)
        clause_keys = [_norm(clause) for clause in clauses if len(_norm(clause)) >= 2]
        if len(set(clause_keys)) < len(clause_keys):
            internal_duplicate_rows += 1
        previous = sentence
        previous_dialogue_keys = dialogue_keys
    duration_minutes = round(duration_seconds / 60.0, 3) if duration_seconds else 0.0
    density = round(lines / max(duration_minutes, 1.0), 3)
    passed = bool(lines and weak_rows == 0 and over_30s == 0 and duplicate_rows == 0)
    return {
        "source_rows": source_count,
        "output_rows": lines,
        "duration_seconds": round(duration_seconds, 3),
        "duration_minutes": duration_minutes,
        "density_per_minute": density,
        "avg_sentence_chars": round(total_sentence_chars / max(lines, 1), 3),
        "dialogue_rows": dialogue_rows,
        "weak_evidence_style_rows": weak_rows,
        "rows_over_30s": over_30s,
        "near_duplicate_rows": duplicate_rows,
        "internal_duplicate_rows": internal_duplicate_rows,
        "passed": passed and internal_duplicate_rows == 0,
        "policy": "evidence_to_copywriting_event_track",
    }


def _repair_writing_event_track_text_fields(entries: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    result: list[dict[str, Any]] = []
    changed_rows = 0
    changed_dialogues = 0
    for item in entries or []:
        copied = dict(item)
        context = " ".join(
            str(copied.get(key) or "")
            for key in ("sentence", "cut_text", "evidence_sentence", "text", "narrative", "dialogue")
        )
        changed = False
        for key in ("sentence", "cut_text", "evidence_sentence", "text", "narrative", "dialogue"):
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
                if part:
                    _append_non_duplicate_dialogue(fixed_dialogues, part)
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


def format_writing_event_timeline(entries: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for item in entries:
        sentence = str(item.get("sentence") or item.get("text") or "").strip()
        line = f"[{_format_span(item.get('start'), item.get('end'))}] {sentence}".strip()
        dialogues = _dedupe_dialogue_list([str(value or "").strip() for value in item.get("dialogues") or [] if str(value or "").strip()])
        sentence_key = _norm(sentence)
        dialogues = [value for value in dialogues if _norm(value) and _norm(value) not in sentence_key]
        if dialogues:
            line += " 可用对白：" + " / ".join(dialogues[:4])
        lines.append(line)
    return "\n".join(line for line in lines if line.strip())


def build_writing_event_track(
    final_story_track: dict[str, Any] | None,
    split_cam_entries: list[dict[str, Any]] | None = None,
    *,
    event_timeline_nodes: list[dict[str, Any]] | None = None,
    duration_seconds: float = 0.0,
    video_name: str = "",
) -> dict[str, Any]:
    source_entries = list((final_story_track or {}).get("entries") or [])
    source_entries.sort(key=lambda item: (_safe_float((item or {}).get("start")), _safe_float((item or {}).get("end"))))
    source_entries, verified_speaker_report = _apply_verified_dialogue_speakers(
        source_entries,
        split_cam_entries,
    )

    entries: list[dict[str, Any]] = []
    previous_source: dict[str, Any] | None = None
    previous_sentence = ""
    previous_dialogue_keys: tuple[str, ...] = ()
    key_dialogue_split_rows = 0
    action_split_rows = 0
    speaker_role_propagated_rows = sum(
        1 for item in source_entries if isinstance(item, dict) and item.get("speaker_role_propagated_count")
    )
    verified_speaker_tagged_rows = sum(
        1 for item in source_entries if isinstance(item, dict) and item.get("verified_speaker_tagged_count")
    )
    for source in source_entries:
        if not isinstance(source, dict):
            continue
        source = _project_visual_label_candidate(source)
        start = _safe_float(source.get("start"))
        end = max(_safe_float(source.get("end"), start), start)
        expanded_source = dict(source)
        expanded_source["start"] = start
        expanded_source["end"] = end
        expanded_sources = [expanded_source]
        for expanded_source in expanded_sources:
            part_start = _safe_float(expanded_source.get("start"))
            part_end = max(_safe_float(expanded_source.get("end"), part_start), part_start)
            evidence_sentence = _build_evidence_sentence(expanded_source, previous_source, len(entries) + 1)
            sentence = _build_sentence(expanded_source, previous_source, len(entries) + 1)
            if not sentence:
                previous_source = expanded_source
                continue
            dialogues = _split_dialogues(expanded_source.get("dialogues") or expanded_source.get("dialogue"))
            dialogue_keys = tuple(
                key for key in (_dialogue_key(value) for value in dialogues) if key
            )
            if (
                previous_sentence
                and _similar(previous_sentence, sentence) >= 0.92
                and dialogue_keys == previous_dialogue_keys
            ):
                previous_source = expanded_source
                continue
            cut_window_start, cut_window_end, cut_window_text = _cut_window_from_source(expanded_source, part_start, part_end)
            entry = {
                "event_id": f"WET-{len(entries) + 1:04d}",
                "layer": "writing_event_track",
                "track_kind": "copywriting_event",
                "event_kind": _event_kind_from_entry(expanded_source),
                "visual_story_projection": bool(expanded_source.get("visual_story_projection") or expanded_source.get("_visual_story_projection")),
                "start": round(part_start, 3),
                "end": round(part_end, 3),
                "start_text": _format_time(part_start),
                "end_text": _format_time(part_end),
                "sentence": sentence,
                "cut_text": sentence.rstrip("。"),
                "evidence_sentence": evidence_sentence,
                "text": _clean_event_text(expanded_source.get("text") or expanded_source.get("visual") or sentence),
                "narrative": _clean_narrative(expanded_source.get("narrative") or ""),
                "dialogues": dialogues,
                "cut_visual_clues": _cut_visual_clues_from_source(expanded_source),
                "cut_window_start": cut_window_start,
                "cut_window_end": cut_window_end,
                "cut_window_text": cut_window_text,
                "source_event_ids": list(expanded_source.get("source_event_ids") or ([expanded_source.get("event_id")] if expanded_source.get("event_id") else [])),
                "source_rows": int(expanded_source.get("source_rows", 1) or 1),
                "score": _entry_score(expanded_source, sentence),
                "evidence_priority": "vision > asr > ocr/cor",
            }
            if expanded_source.get("split_from_event_id"):
                entry["split_from_event_id"] = expanded_source.get("split_from_event_id")
                entry["split_key_dialogue_index"] = expanded_source.get("split_key_dialogue_index")
                entry["split_key_dialogue_total"] = expanded_source.get("split_key_dialogue_total")
                entry["split_action_index"] = expanded_source.get("split_action_index")
                entry["split_action_total"] = expanded_source.get("split_action_total")
            if expanded_source.get("speaker_role_propagation"):
                entry["speaker_role_propagation"] = expanded_source.get("speaker_role_propagation")
                entry["speaker_role_propagated_count"] = expanded_source.get("speaker_role_propagated_count")
            if expanded_source.get("verified_speaker_tagged_count"):
                entry["verified_speaker_tagged_count"] = expanded_source.get("verified_speaker_tagged_count")
                entry["verified_speaker_tagged_reason"] = expanded_source.get("verified_speaker_tagged_reason")
            if expanded_source.get("video_pic"):
                entry["video_pic"] = list(expanded_source.get("video_pic") or [])[:3]
            entries.append(entry)
            previous_source = expanded_source
            previous_sentence = sentence
            previous_dialogue_keys = dialogue_keys

    coverage_sources = list(split_cam_entries or [])
    event_node_candidates = _event_node_coverage_candidates(event_timeline_nodes)
    coverage_sources.extend(event_node_candidates)
    ordered_entries = sorted(entries, key=lambda item: (_safe_float(item.get("start")), _safe_float(item.get("end"))))
    coverage_gaps = [
        max(_safe_float(current.get("start")) - _safe_float(previous.get("end")), 0.0)
        for previous, current in zip(ordered_entries, ordered_entries[1:])
    ]
    source_end_seconds = max(
        (_safe_float(item.get("end")) for item in coverage_sources if isinstance(item, dict)),
        default=max((_safe_float(item.get("end")) for item in ordered_entries), default=0.0),
    )
    output_end_seconds = max((_safe_float(item.get("end")) for item in ordered_entries), default=0.0)
    tail_tolerance_seconds = 0.35
    coverage_report = {
        "enabled": True,
        "mode": "validation_only_no_local_backfill",
        "adaptive_gap_seconds": round(_adaptive_coverage_gap_seconds(duration_seconds, ordered_entries), 3),
        "bridge_rows": 0,
        "max_gap_before": round(max(coverage_gaps), 3) if coverage_gaps else 0.0,
        "max_gap_after": round(max(coverage_gaps), 3) if coverage_gaps else 0.0,
        "source_end_seconds": round(source_end_seconds, 3),
        "output_end_seconds": round(output_end_seconds, 3),
        "tail_gap_seconds": round(max(source_end_seconds - output_end_seconds, 0.0), 3),
        "tail_tolerance_seconds": tail_tolerance_seconds,
    }
    coverage_report["event_node_candidate_rows"] = len(event_node_candidates)
    entries = ordered_entries
    rhythm_report = {
        "enabled": False,
        "mode": "model_timeline_preserved",
        "target_seconds": 0.0,
        "split_rows": 0,
        "duration_p75": 0.0,
        "max_duration": round(
            max((max(_safe_float(item.get("end")) - _safe_float(item.get("start")), 0.0) for item in entries), default=0.0),
            3,
        ),
    }
    adjacent_merge_rows = 0
    entries = _normalize_verified_speaker_flags(entries)
    entries, dialogue_text_repair_report = _repair_writing_event_track_text_fields(entries)
    verified_speaker_tagged_rows = sum(
        1 for item in entries if isinstance(item, dict) and item.get("verified_speaker_tagged_count")
    )
    causal_gap_diagnostics = detect_video_copywriting_causal_gap_diagnostics(entries)
    timeline_text = format_writing_event_timeline(entries)
    causal_gap_text = format_video_copywriting_causal_gap_diagnostics(causal_gap_diagnostics)
    if causal_gap_text:
        timeline_text = (timeline_text.rstrip() + "\n\n" + causal_gap_text).strip()
    compact_entries, compact_report = _build_compact_track_entries(entries, duration_seconds)
    compact_timeline_text = format_writing_event_timeline(compact_entries)
    quality = _quality(entries, len(source_entries), duration_seconds)
    quality["key_dialogue_split_rows"] = key_dialogue_split_rows
    quality["action_split_rows"] = action_split_rows
    quality["verified_speaker"] = verified_speaker_report
    quality["verified_speaker_tagged_rows"] = verified_speaker_tagged_rows
    quality["speaker_role_propagated_rows"] = speaker_role_propagated_rows
    quality["dialogue_text_repair"] = dialogue_text_repair_report
    quality["coverage_guard"] = coverage_report
    if float(coverage_report.get("tail_gap_seconds", 0.0) or 0.0) > float(
        coverage_report.get("tail_tolerance_seconds", 0.35) or 0.35
    ):
        quality["passed"] = False
    quality["rhythm_guard"] = rhythm_report
    quality["adjacent_merge_rows"] = adjacent_merge_rows
    quality["compact_track"] = compact_report
    quality["causal_gap_diagnostic_count"] = len(causal_gap_diagnostics)
    quality["causal_gap_diagnostics"] = causal_gap_diagnostics
    return {
        "version": WRITING_EVENT_TRACK_VERSION,
        "video": str(video_name or (final_story_track or {}).get("video") or ""),
        "stats": {
            "source_rows": len(source_entries),
            "output_rows": len(entries),
            "duration_seconds": round(float(duration_seconds or 0.0), 3),
            "key_dialogue_split_rows": key_dialogue_split_rows,
            "action_split_rows": action_split_rows,
            "verified_speaker": verified_speaker_report,
            "verified_speaker_tagged_rows": verified_speaker_tagged_rows,
            "speaker_role_propagated_rows": speaker_role_propagated_rows,
            "dialogue_text_repair": dialogue_text_repair_report,
            "coverage_guard": coverage_report,
            "rhythm_guard": rhythm_report,
            "adjacent_merge_rows": adjacent_merge_rows,
            "compact_track": compact_report,
            "causal_gap_diagnostic_count": len(causal_gap_diagnostics),
            "causal_gap_diagnostics": causal_gap_diagnostics,
            "hidden_pacing_placeholders": True,
            "policy": "copywriting_event_track_from_final_story_track",
        },
        "quality": quality,
        "entries": entries,
        "timeline_text": timeline_text,
        "compact_track": {
            "version": WRITING_EVENT_TRACK_VERSION,
            "unit": "compact_copywriting_event",
            "quality": compact_report,
            "entries": compact_entries,
            "timeline_text": compact_timeline_text,
        },
        "compact_timeline_text": compact_timeline_text,
    }
