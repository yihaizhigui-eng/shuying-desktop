# -*- coding: utf-8 -*-
"""Text normalization helpers for voice clone TTS input."""

from __future__ import annotations

import re
from typing import Any


_CJK_RE = re.compile(r"[\u3400-\u9fff]")
_LINE_PAUSE_RE = re.compile(r"[。！？!?；;，,、：:.\u2026]+[\"'”’」』）)\]】]*$")
_SENTENCE_END_RE = re.compile(r"[。！？!?；;.\u2026]+[\"'”’」』）)\]】]*$")
_SOFT_PAUSE_END_RE = re.compile(r"[，,、：:]\s*([\"'”’」』）)\]】]*)$")
_CJK_INTERNAL_SPACE_RE = re.compile(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])")
_CJK_SPACE_BEFORE_PUNCT_RE = re.compile(r"(?<=[\u3400-\u9fff])\s+(?=[，,、：:；;。！？!?.\u2026])")
_CJK_SPACE_AFTER_PUNCT_RE = re.compile(r"(?<=[，,、：:；;。！？!?.\u2026])\s+(?=[\u3400-\u9fff])")
_REPEATED_PAUSE_RE = re.compile(r"([，,、：:；;。！？!?.])\1+")
_REPEATED_ELLIPSIS_RE = re.compile(r"\u2026{3,}")
_CLOSING_QUOTES = "\"'”’」』）)]】"
_TIGHT_TEMPORAL_SUFFIX_RE = re.compile(
    r"([\u3400-\u9fff]{2,})[，,、]\s*(后|前|时)(?=$|[再才就也还却都的把被将要会能可不仍正终继开马立直回去来找夺拿抢救])"
)
_CONTINUATION_TAIL_RE = re.compile(
    r"(?:"
    r"之前|之后|以后|之时|的时候|期间|"
    r"借着|趁着|为了|因为|由于|如果|虽然|但是|于是|所以|然后|接着|直到|"
    r"正要|准备|打算|想要|开始|继续|发现|看到|听到|以为|觉得|认为|知道|明白|"
    r"后|前|时|把|被|让|给|对|向|朝|往|从|在|到|和|跟|与|为|替|将|用|拿"
    r")$"
)
_NEXT_TEMPORAL_SUFFIX_RE = re.compile(
    r"^(?:后|前|时)(?=$|[再才就也还却都的把被将要会能可不仍正终继开马立直回去来找夺拿抢救])"
)
_NEXT_CONTINUATION_START_RE = re.compile(
    r"^(?:确定|确认|证明|说明|查到|查出|发现|看见|看到|听见|听到|意识到|意味着)"
)
_NEXT_PAUSE_START_RE = re.compile(
    r"^(?:"
    r"但|但是|可|可是|却|然而|不过|只是|"
    r"结果|没想到|谁知|于是|所以|然后|接着|随后|紧接着|"
    r"这时|此时|当时|当场|后来|现在|马上|立刻|终于|突然|"
    r"另一边|与此同时|而|而且|为了|因为|如果|虽然|直到|等到|从一开始|"
    r"冷静下来以后|回到|转头|谁也没想到|只见|镜头|画面|想让"
    r")"
)
_COMPLETE_ACTION_TAIL_RE = re.compile(
    r"(?:了|起来|下去|过去|回来|出来|上来|下来|不轻|清醒|明白|结束|成功|失败|没戏|降温|醒了)$"
)

_PLAN_VERSION = "voice-clone-tts-plan-v4"
_PRONUNCIATION_VERSION = "voice-clone-pronunciation-v1"
_SOFT_PAUSE_MS = 90
_LINE_PAUSE_MS = 120
_HARD_PAUSE_MS = 150
_PARAGRAPH_PAUSE_MS = 190
_MIN_SOFT_SEGMENT_CHARS = 18
_MAX_SOFT_SEGMENT_CHARS = 34
_TARGET_LONG_SEGMENT_CHARS = 96
_MAX_LONG_SEGMENT_CHARS = 140
_LONG_SEGMENT_SOFT_SPLIT_CHARS = 56

_TERMINAL_PUNCTUATION = "。！？!?；;"
_SOFT_PUNCTUATION = "，,、：:"
_SUPPORTED_PINYIN_RE = re.compile(
    r"^(?:[bpmfdtnlgkhjqxzcsryw]|[zcs]h)?"
    r"(?:[aeiouüv]|[ae]i|u[aio]|ao|ou|i[aue]|[uüv]e|[uvü]ang?|uai|[aeiuv]n|[aeio]ng|ia[no]|i[ao]ng|er)"
    r"[1-5]$",
    re.IGNORECASE,
)
_ERHUA_TERMS = (
    "一会儿",
    "会儿",
    "这儿",
    "那儿",
    "哪儿",
    "点儿",
    "事儿",
    "玩儿",
    "门儿",
    "味儿",
    "片儿",
    "角儿",
    "劲儿",
    "空儿",
)
_NON_ERHUA_TERMS = (
    "儿子",
    "女儿",
    "儿童",
    "少儿",
    "幼儿",
    "婴儿",
    "孤儿",
    "胎儿",
    "儿科",
    "幼儿园",
)
_PINYIN_PRONUNCIATION_OVERRIDES: dict[str, tuple[str, ...]] = {
    # Keep this list intentionally small. IndexTTS 1.5 supports ordinary
    # pinyin+tone tokens through its tokenizer, but r-colored finals such as
    # dianr3 are not in the bundled vocabulary and are deliberately avoided.
    "哪吒": ("ne2", "zha1"),
}


def _clean_tts_line(value: str) -> str:
    line = re.sub(r"[\t\u3000]+", " ", str(value or ""))
    line = re.sub(r"\s+", " ", line).strip()
    line = _CJK_INTERNAL_SPACE_RE.sub("", line)
    line = _CJK_SPACE_BEFORE_PUNCT_RE.sub("", line)
    line = _CJK_SPACE_AFTER_PUNCT_RE.sub("", line)
    line = _TIGHT_TEMPORAL_SUFFIX_RE.sub(r"\1\2", line)
    line = _REPEATED_PAUSE_RE.sub(r"\1", line)
    return _REPEATED_ELLIPSIS_RE.sub("……", line)


def _finish_soft_pause(line: str, hard_mark: str) -> str:
    return _SOFT_PAUSE_END_RE.sub(hard_mark + r"\1", line)


def _strip_closing_quotes(value: str) -> str:
    return str(value or "").rstrip(_CLOSING_QUOTES)


def _attach_without_pause(line: str, next_line: str, uses_cjk: bool) -> bool:
    if not uses_cjk or not next_line:
        return False
    current = _strip_closing_quotes(line)
    if _LINE_PAUSE_RE.search(current) or _COMPLETE_ACTION_TAIL_RE.search(current):
        return False
    following = next_line.lstrip(_CLOSING_QUOTES)
    return bool(
        _CONTINUATION_TAIL_RE.search(current)
        or _NEXT_TEMPORAL_SUFFIX_RE.search(following)
        or _NEXT_CONTINUATION_START_RE.search(following)
    )


def _prefer_tight_line_join(
    line: str,
    next_line: str,
    uses_cjk: bool,
    chars_in_sentence: int,
    max_clause_chars: int,
) -> bool:
    if not uses_cjk or not next_line:
        return False
    current = _strip_closing_quotes(line)
    following = next_line.lstrip(_CLOSING_QUOTES)
    if _LINE_PAUSE_RE.search(current):
        return False
    if chars_in_sentence >= max_clause_chars:
        return False
    if _NEXT_PAUSE_START_RE.search(following) or _COMPLETE_ACTION_TAIL_RE.search(current):
        return False
    return True


def _pause_ms(kind: str) -> int:
    if kind == "paragraph":
        return _PARAGRAPH_PAUSE_MS
    if kind == "line":
        return _LINE_PAUSE_MS
    if kind == "hard":
        return _HARD_PAUSE_MS
    if kind == "soft":
        return _SOFT_PAUSE_MS
    return 0


def _segment_text(parts: list[str], uses_cjk: bool) -> str:
    text = "".join(parts) if uses_cjk else " ".join(parts)
    return re.sub(r"\s+", " ", text).strip() if not uses_cjk else text.strip()


def _supported_pinyin_sequence(value: tuple[str, ...]) -> bool:
    return bool(value) and all(_SUPPORTED_PINYIN_RE.fullmatch(item) for item in value)


def apply_voice_clone_pronunciation_overrides(value: str) -> tuple[str, dict[str, Any]]:
    text = str(value or "")
    applied: list[dict[str, str]] = []
    protected: list[str] = []
    blocked: list[str] = []
    for term in _ERHUA_TERMS:
        if term in text:
            protected.append(term)
    for term in _NON_ERHUA_TERMS:
        if term in text:
            blocked.append(term)
    for source, pinyin in _PINYIN_PRONUNCIATION_OVERRIDES.items():
        if source not in text or not _supported_pinyin_sequence(pinyin):
            continue
        replacement = " ".join(pinyin)
        text = text.replace(source, replacement)
        applied.append({"source": source, "replacement": replacement, "type": "pinyin"})
    return text, {
        "version": _PRONUNCIATION_VERSION,
        "applied": applied,
        "protected_erhua": protected,
        "blocked_non_erhua": blocked,
    }


def clean_voice_clone_tts_text(value: str) -> str:
    """Clean TTS text without adding punctuation or merging user line breaks."""
    raw_text = str(value or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw_text:
        return ""
    raw_text = re.sub(r"[ \t\u3000]+\n", "\n", raw_text)
    raw_text = re.sub(r"\n[ \t\u3000]+", "\n", raw_text)
    paragraphs: list[str] = []
    for paragraph in re.split(r"\n\s*\n+", raw_text):
        lines = [_clean_tts_line(line) for line in paragraph.splitlines()]
        lines = [line for line in lines if line]
        if lines:
            paragraphs.append("\n".join(lines))
    return "\n\n".join(paragraphs).strip()


def _split_text_after_punctuation(text: str, punctuation: str) -> list[str]:
    chunks: list[str] = []
    start = 0
    index = 0
    while index < len(text):
        char = text[index]
        if char in punctuation:
            index += 1
            while index < len(text) and text[index] in _CLOSING_QUOTES:
                index += 1
            chunk = text[start:index].strip()
            if chunk:
                chunks.append(chunk)
            start = index
            continue
        index += 1
    tail = text[start:].strip()
    if tail:
        chunks.append(tail)
    return chunks or [text]


def _hard_chunk_text(text: str, limit: int = _MAX_LONG_SEGMENT_CHARS) -> list[str]:
    text = str(text or "").strip()
    if len(text) <= limit:
        return [text] if text else []
    return [text[index : index + limit].strip() for index in range(0, len(text), limit) if text[index : index + limit].strip()]


def _long_form_units(text: str) -> list[str]:
    units: list[str] = []
    for terminal_chunk in _split_text_after_punctuation(text, _TERMINAL_PUNCTUATION):
        if len(terminal_chunk) <= _MAX_LONG_SEGMENT_CHARS:
            units.append(terminal_chunk)
            continue
        soft_chunks = _split_text_after_punctuation(terminal_chunk, _SOFT_PUNCTUATION)
        if len(soft_chunks) <= 1:
            units.extend(_hard_chunk_text(terminal_chunk))
            continue
        buffer = ""
        for chunk in soft_chunks:
            if not buffer:
                buffer = chunk
                continue
            if len(buffer) >= _LONG_SEGMENT_SOFT_SPLIT_CHARS or len(buffer) + len(chunk) > _MAX_LONG_SEGMENT_CHARS:
                units.extend(_hard_chunk_text(buffer))
                buffer = chunk
            else:
                buffer += chunk
        if buffer:
            units.extend(_hard_chunk_text(buffer))
    return [unit for unit in units if unit]


def _segment_pause_kind_from_text(text: str) -> str:
    stripped = _strip_closing_quotes(text.strip())
    if stripped.endswith(tuple(_TERMINAL_PUNCTUATION)):
        return "hard"
    if stripped.endswith(tuple(_SOFT_PUNCTUATION)):
        return "soft"
    return "soft"


def _refine_long_form_segments(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    refined: list[dict[str, Any]] = []
    for segment in segments:
        text = str(segment.get("text") or "").strip()
        if not text:
            continue
        units = _long_form_units(text)
        if len(units) <= 1:
            refined.append(dict(segment))
            continue
        groups: list[str] = []
        current = ""
        for unit in units:
            if not current:
                current = unit
                continue
            if len(current) >= _TARGET_LONG_SEGMENT_CHARS or len(current) + len(unit) > _MAX_LONG_SEGMENT_CHARS:
                groups.append(current)
                current = unit
            else:
                current += unit
        if current:
            groups.append(current)
        for index, group in enumerate(groups):
            is_last_group = index == len(groups) - 1
            pause_kind = str(segment.get("pause_kind") or "none") if is_last_group else _segment_pause_kind_from_text(group)
            refined.append({"text": group, "pause_ms": _pause_ms(pause_kind), "pause_kind": pause_kind})
    return refined


def _should_soft_segment_break(
    *,
    line: str,
    next_line: str,
    uses_cjk: bool,
    segment_parts: list[str],
    segment_lines: int,
) -> bool:
    if not uses_cjk or not next_line:
        return False
    current = _strip_closing_quotes(line)
    following = next_line.lstrip(_CLOSING_QUOTES)
    segment_chars = len(re.sub(r"\s+", "", _segment_text(segment_parts, uses_cjk)))
    if _NEXT_PAUSE_START_RE.search(following) or _COMPLETE_ACTION_TAIL_RE.search(current):
        return True
    if segment_lines >= 2 and segment_chars >= _MIN_SOFT_SEGMENT_CHARS:
        return True
    if segment_chars >= _MAX_SOFT_SEGMENT_CHARS and not _NEXT_CONTINUATION_START_RE.search(following):
        return True
    return False


def build_voice_clone_tts_plan(
    value: str,
    *,
    max_clause_chars: int = 36,
    max_lines_per_sentence: int = 3,
) -> dict[str, Any]:
    """Build normalized text plus deterministic audio pause segments."""
    raw_text = str(value or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not raw_text:
        return {"version": _PLAN_VERSION, "text": "", "segments": [], "uses_cjk": False}

    raw_text = re.sub(r"[ \t\u3000]+\n", "\n", raw_text)
    raw_text = re.sub(r"\n[ \t\u3000]+", "\n", raw_text)
    uses_cjk = bool(_CJK_RE.search(raw_text))
    soft_mark = "，" if uses_cjk else ","
    hard_mark = "。" if uses_cjk else "."
    joiner = "" if uses_cjk else " "
    paragraphs: list[str] = []
    segments: list[dict[str, Any]] = []

    def flush_segment(parts: list[str], kind: str) -> None:
        text = _segment_text(parts, uses_cjk)
        parts.clear()
        if text:
            segments.append({"text": text, "pause_ms": _pause_ms(kind), "pause_kind": kind})

    for paragraph in re.split(r"\n\s*\n+", raw_text):
        lines = [_clean_tts_line(line) for line in paragraph.splitlines()]
        lines = [line for line in lines if line]
        if not lines:
            continue

        pieces: list[str] = []
        segment_parts: list[str] = []
        segment_lines = 0
        chars_in_sentence = 0
        lines_in_sentence = 0
        for index, line in enumerate(lines):
            is_last = index == len(lines) - 1
            next_line = "" if is_last else lines[index + 1]
            has_sentence_end = bool(_SENTENCE_END_RE.search(line))
            has_pause_end = bool(_LINE_PAUSE_RE.search(line))
            chars_in_sentence += len(re.sub(r"\s+", "", line))
            lines_in_sentence += 1
            attach_without_pause = _attach_without_pause(line, next_line, uses_cjk)
            prefer_tight_join = _prefer_tight_line_join(
                line,
                next_line,
                uses_cjk,
                chars_in_sentence,
                max_clause_chars,
            )
            attach_to_next = attach_without_pause or prefer_tight_join
            remaining_lines = len(lines) - index - 1

            if has_sentence_end:
                piece = line
                pause_kind = "paragraph" if is_last else "line"
                should_finish = True
            else:
                should_finish = (
                    is_last
                    or (
                        uses_cjk
                        and not attach_without_pause
                        and lines_in_sentence >= max_lines_per_sentence
                        and remaining_lines >= max_lines_per_sentence
                    )
                    or (
                        not uses_cjk
                        and not attach_to_next
                        and (
                            chars_in_sentence >= max_clause_chars
                            or lines_in_sentence >= max_lines_per_sentence
                        )
                    )
                )
                if has_pause_end:
                    piece = _finish_soft_pause(line, hard_mark) if should_finish else line
                    pause_kind = "hard" if should_finish else "soft"
                elif attach_without_pause:
                    piece = line
                    pause_kind = "none"
                else:
                    piece = line + (hard_mark if should_finish else soft_mark)
                    pause_kind = "hard" if should_finish else "soft"

            pieces.append(piece)
            segment_parts.append(piece)
            segment_lines += 1

            if is_last:
                flush_segment(segment_parts, "paragraph")
            elif pause_kind in {"hard", "line"}:
                flush_segment(segment_parts, pause_kind)
                segment_lines = 0
            elif pause_kind == "soft" and _should_soft_segment_break(
                line=line,
                next_line=next_line,
                uses_cjk=uses_cjk,
                segment_parts=segment_parts,
                segment_lines=segment_lines,
            ):
                flush_segment(segment_parts, "soft")
                segment_lines = 0

            if should_finish:
                chars_in_sentence = 0
                lines_in_sentence = 0

        paragraph_text = joiner.join(pieces) if not uses_cjk else "".join(pieces)
        paragraph_text = re.sub(r"\s+", " ", paragraph_text).strip() if not uses_cjk else paragraph_text.strip()
        if paragraph_text:
            paragraphs.append(paragraph_text)

    if segments:
        segments = _refine_long_form_segments(segments)
    if segments:
        segments[-1]["pause_ms"] = 0
        segments[-1]["pause_kind"] = "none"
    pronunciation_text, pronunciation = apply_voice_clone_pronunciation_overrides("\n".join(paragraphs).strip())
    if pronunciation_text != "\n".join(paragraphs).strip():
        for segment in segments:
            updated_text, _info = apply_voice_clone_pronunciation_overrides(str(segment.get("text") or ""))
            segment["text"] = updated_text
    return {
        "version": _PLAN_VERSION,
        "text": pronunciation_text,
        "segments": segments,
        "uses_cjk": uses_cjk,
        "pronunciation": pronunciation,
    }


def normalize_voice_clone_tts_text(
    value: str,
    *,
    max_clause_chars: int = 36,
    max_lines_per_sentence: int = 3,
) -> str:
    """Clean TTS narration text without adding punctuation or auto sentence breaks."""
    del max_clause_chars, max_lines_per_sentence
    return clean_voice_clone_tts_text(value)
