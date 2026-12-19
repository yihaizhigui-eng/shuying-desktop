# -*- coding: utf-8 -*-
"""Causal gap diagnostics for video-copywriting evidence tracks."""

from __future__ import annotations

import re
from typing import Any, Mapping, Sequence


_RELATION_ALIASES = {
    "老婆": {"老婆", "妻子", "太太", "爱人", "伴侣"},
    "妻子": {"老婆", "妻子", "太太", "爱人", "伴侣"},
    "太太": {"老婆", "妻子", "太太", "爱人", "伴侣"},
    "丈夫": {"丈夫", "老公", "爱人", "伴侣"},
    "老公": {"丈夫", "老公", "爱人", "伴侣"},
    "父亲": {"父亲", "爸爸", "父母", "家人", "亲人"},
    "爸爸": {"父亲", "爸爸", "父母", "家人", "亲人"},
    "母亲": {"母亲", "妈妈", "父母", "家人", "亲人"},
    "妈妈": {"母亲", "妈妈", "父母", "家人", "亲人"},
    "儿子": {"儿子", "孩子", "子女", "家人", "亲人"},
    "女儿": {"女儿", "孩子", "子女", "家人", "亲人"},
    "孩子": {"孩子", "儿子", "女儿", "子女", "家人", "亲人"},
    "家人": {"家人", "亲人", "父母", "孩子", "兄弟", "姐妹", "爱人"},
    "亲人": {"家人", "亲人", "父母", "孩子", "兄弟", "姐妹", "爱人"},
    "兄弟": {"兄弟", "哥哥", "弟弟", "家人", "亲人"},
    "姐妹": {"姐妹", "姐姐", "妹妹", "家人", "亲人"},
    "哥哥": {"兄弟", "哥哥", "弟弟", "家人", "亲人"},
    "弟弟": {"兄弟", "哥哥", "弟弟", "家人", "亲人"},
    "姐姐": {"姐妹", "姐姐", "妹妹", "家人", "亲人"},
    "妹妹": {"姐妹", "姐姐", "妹妹", "家人", "亲人"},
    "朋友": {"朋友", "同伴", "兄弟", "姐妹"},
    "同事": {"同事", "同伴", "朋友"},
}
_RELATION_TERMS = tuple(sorted(_RELATION_ALIASES, key=len, reverse=True))
_RELATION_RE = re.compile("|".join(re.escape(term) for term in _RELATION_TERMS))
_CAUSAL_VERBS_RE = r"(?:杀(?:了|死)?|害(?:了|死|惨)?|毁(?:了|掉)?|连累|逼死|导致|造成|害得|害成)"
_CONSEQUENCE_RE = r"(?:被杀|被害|遇害|身亡|死亡|死了|丧命|没命|重伤|受伤|出事|出车祸|被撞|昏迷|失踪|被毁)"
_STRONG_CAUSAL_TRIGGER_RE = re.compile(
    r"(?:"
    r"(?:你|他|她|他们|她们|对方|凶手|反派|这个人|那个人|[一-龥]{2,4}).{0,10}"
    + _CAUSAL_VERBS_RE
    + r".{0,18}(?:我|他|她|他们|她们|自己)?(?:的)?(?:"
    + "|".join(re.escape(term) for term in _RELATION_TERMS)
    + r")"
    r"|(?:我|他|她|他们|她们|自己)?(?:的)?(?:"
    + "|".join(re.escape(term) for term in _RELATION_TERMS)
    + r").{0,18}"
    + _CONSEQUENCE_RE
    + r"|[一-龥]{2,4}.{0,8}"
    + _CONSEQUENCE_RE
    + r")"
)
_EVIDENCE_BRIDGE_RE = re.compile(
    r"(?:中枪|枪伤|开枪|被枪|被杀|被害|杀死|杀了|害死|死亡|身亡|死了|倒下|倒地|抢救|抢救无效|"
    r"流血|血泊|遇害|丧命|丧生|没命|被撞|撞死|车祸|重伤|受伤|昏迷|住院|急救|葬礼|遗体|"
    r"失踪|出事|离世|新闻|记者|追问|质问|指控|对峙|哭诉|复仇|报仇)"
)
_COMMON_NAME_FALSE_POSITIVES = {
    "这个人",
    "那个人",
    "所有人",
    "自己人",
    "一个人",
    "被害人",
    "受害者",
    "遇害者",
    "对方",
    "凶手",
    "反派",
}
_NAME_CANDIDATE_NOISE_RE = re.compile(r"(?:你|我|他|她|它|这|那|谁|害|杀|死|被|把|让|导致|造成|就是|因为)")


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _format_time(seconds: Any) -> str:
    seconds = max(_safe_float(seconds), 0.0)
    total = int(seconds)
    millis = int(round((seconds - total) * 1000))
    hours = total // 3600
    minutes = (total % 3600) // 60
    sec = total % 60
    if hours:
        return f"{hours:02d}:{minutes:02d}:{sec:02d}.{millis:03d}"
    return f"{minutes:02d}:{sec:02d}.{millis:03d}"


def _format_span(start: Any, end: Any) -> str:
    start_value = _safe_float(start)
    end_value = max(_safe_float(end, start_value), start_value)
    return f"{_format_time(start_value)} -> {_format_time(end_value)}"


def _clip_text(value: Any, limit: int = 80) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip(" ，。；;")
    if len(text) <= limit:
        return text
    return text[: max(limit - 1, 1)].rstrip() + "..."


def _dialogue_items(value: Any) -> list[str]:
    if isinstance(value, list):
        raw_items = value
    else:
        raw_items = re.split(r"\s*(?:/|｜|\||\n)\s*", str(value or ""))
    return [str(item or "").strip() for item in raw_items if str(item or "").strip()]


def _entry_text(entry: Mapping[str, Any]) -> str:
    parts: list[str] = []
    for key in ("sentence", "cut_text", "evidence_sentence", "text", "visual", "narrative", "dialogue"):
        value = entry.get(key)
        if value:
            parts.append(str(value))
    for dialogue in _dialogue_items(entry.get("dialogues")):
        parts.append(dialogue)
    return "\n".join(part for part in parts if str(part or "").strip())


def _extract_victim_terms(text: str) -> list[str]:
    value = str(text or "")
    terms = set(_RELATION_RE.findall(value))
    for match in re.finditer(r"([一-龥]{2,4}).{0,8}" + _CONSEQUENCE_RE, value):
        candidate = str(match.group(1) or "").strip()
        if candidate and candidate not in _COMMON_NAME_FALSE_POSITIVES and not _NAME_CANDIDATE_NOISE_RE.search(candidate):
            terms.add(candidate)
    for match in re.finditer(_CAUSAL_VERBS_RE + r".{0,8}([一-龥]{2,4})", value):
        candidate = str(match.group(1) or "").strip("的了把被")
        if (
            candidate
            and candidate not in _COMMON_NAME_FALSE_POSITIVES
            and not _RELATION_RE.search(candidate)
            and not _NAME_CANDIDATE_NOISE_RE.search(candidate)
        ):
            terms.add(candidate)
    return sorted(terms, key=lambda item: (-len(item), item))


def _expand_victim_terms(terms: Sequence[str] | None) -> set[str]:
    expanded: set[str] = set()
    for term in terms or ():
        value = str(term or "").strip()
        if not value:
            continue
        expanded.add(value)
        expanded.update(_RELATION_ALIASES.get(value, set()))
    return expanded


def _has_related_victim_text(text: str, terms: Sequence[str] | None) -> bool:
    value = str(text or "")
    expanded = _expand_victim_terms(terms)
    if not expanded:
        return bool(_RELATION_RE.search(value))
    return any(term and term in value for term in expanded)


def _has_corroborating_bridge(text: str, victim_terms: Sequence[str] | None) -> bool:
    value = str(text or "")
    return bool(_has_related_victim_text(value, victim_terms) and _EVIDENCE_BRIDGE_RE.search(value))


def _prior_victim_mentions(
    entries: Sequence[Mapping[str, Any]],
    trigger_index: int,
    victim_terms: Sequence[str] | None,
    *,
    limit: int = 3,
) -> list[str]:
    mentions: list[str] = []
    for entry in reversed(list(entries[:trigger_index])):
        text = _entry_text(entry)
        if not _has_related_victim_text(text, victim_terms):
            continue
        mentions.append(f"[{_format_span(entry.get('start'), entry.get('end'))}] {_clip_text(text, 64)}")
        if len(mentions) >= limit:
            break
    return list(reversed(mentions))


def _nearby_victim_mentions(
    entries: Sequence[Mapping[str, Any]],
    trigger_index: int,
    victim_terms: Sequence[str] | None,
    *,
    limit: int = 4,
    window: int = 4,
) -> list[str]:
    mentions: list[str] = []
    start = max(0, trigger_index - window)
    end = min(len(entries), trigger_index + window + 1)
    for index in range(start, end):
        if index == trigger_index:
            continue
        entry = entries[index]
        text = _entry_text(entry)
        if not _has_related_victim_text(text, victim_terms):
            continue
        mentions.append(f"[{_format_span(entry.get('start'), entry.get('end'))}] {_clip_text(text, 64)}")
        if len(mentions) >= limit:
            break
    return mentions


def detect_video_copywriting_causal_gap_diagnostics(entries: Sequence[Mapping[str, Any]] | None) -> list[dict[str, Any]]:
    """Detect strong consequence claims that lack a prior evidence bridge."""

    ordered = [entry for entry in entries or [] if isinstance(entry, Mapping)]
    diagnostics: list[dict[str, Any]] = []
    seen: set[tuple[str, int, str]] = set()
    for index, entry in enumerate(ordered):
        text = _entry_text(entry)
        match = _STRONG_CAUSAL_TRIGGER_RE.search(text)
        if not match:
            continue
        trigger = _clip_text(match.group(0), 48)
        victim_terms = _extract_victim_terms(match.group(0))
        has_prior_bridge = any(_has_corroborating_bridge(_entry_text(prior), victim_terms) for prior in ordered[:index])
        if has_prior_bridge:
            continue
        start = _safe_float(entry.get("start"))
        key = ("strong_causal_accusation", int(start), trigger)
        if key in seen:
            continue
        seen.add(key)
        diagnostics.append(
            {
                "type": "strong_causal_accusation",
                "severity": "warning",
                "start": round(start, 3),
                "end": round(max(_safe_float(entry.get("end"), start), start), 3),
                "time": _format_span(entry.get("start"), entry.get("end")),
                "trigger": trigger,
                "victim_terms": victim_terms,
                "reason": "后文出现强因果指控或伤亡结论，但前文写作证据没有找到同一对象的清晰因果桥。",
                "instruction": (
                    "写作时必须回查相邻原始证据、对白、画面和时间线；证据不足时只能写成某角色在后文作出指控、质问或怀疑，"
                    "不得提前写成已确认客观事实，也不得在结局写出相反状态。"
                ),
                "prior_victim_mentions": _prior_victim_mentions(ordered, index, victim_terms),
                "nearby_victim_mentions": _nearby_victim_mentions(ordered, index, victim_terms),
            }
        )
    return diagnostics


def format_video_copywriting_causal_gap_diagnostics(diagnostics: Sequence[Mapping[str, Any]] | None) -> str:
    items = [item for item in diagnostics or [] if isinstance(item, Mapping)]
    if not items:
        return ""
    lines = [
        "证据因果诊断：",
        "使用规则：本段只提示识别证据里的因果缺口，正文不得把缺证据事件写成客观事实；请按用户提示词自然组织文案。",
    ]
    for item in items:
        line = (
            f"- [{item.get('time') or _format_span(item.get('start'), item.get('end'))}] "
            f"{item.get('reason')} 触发证据：“{item.get('trigger') or ''}”。"
            f"{item.get('instruction') or ''}"
        )
        lines.append(line)
        mentions = item.get("prior_victim_mentions")
        if isinstance(mentions, list) and mentions:
            lines.append("  前文相关对象证据：" + "；".join(str(value) for value in mentions[:3]))
        nearby = item.get("nearby_victim_mentions")
        if isinstance(nearby, list) and nearby:
            lines.append("  相邻片段可回查：" + "；".join(str(value) for value in nearby[:4]))
    return "\n".join(lines).strip()
