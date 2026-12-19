# -*- coding: utf-8 -*-
"""Dynamic presenter-name guidance and text-only opening assembly."""

from __future__ import annotations

import re
from typing import Any


_LINE_BREAK_RE = re.compile(r"[\r\n\v\f\x1c-\x1e\x85\u2028\u2029]+")
_SPOKEN_UNIT_RE = re.compile(r"[^\n。！？!?]+[。！？!?]?|\n+")
_GENERIC_PRESENTER_INTRO_RE = re.compile(
    r"(?:大家好\s*[，,、：:]?\s*我是|"
    r"我是\s*[^\n，,。！？!?]{1,48}(?:\s*[，,]?\s*接下来让我们|\s*[，,]\s*"
    r"(?:今天|这次|本期|下面|继续|带你|陪你|和你|跟你|这里|专注|咱们))|"
    r"这里是\s*[^\n，,。！？!?]{1,48}\s*[，,]\s*"
    r"(?:今天|这次|本期|接下来|下面|继续|带你|陪你|和你|跟你|专注|咱们))"
)


def clean_presenter_name(presenter_name: Any) -> str:
    """Return the user's exact visible presenter name on one line.

    Only line separators and outer whitespace are cleaned. Characters inside
    the supplied name are neither renamed nor replaced with a product default.
    """

    if presenter_name is None:
        return ""
    return _LINE_BREAK_RE.sub(" ", str(presenter_name)).strip()


def build_opening_presenter_instruction(presenter_name: Any) -> str:
    """Build model guidance for an optional, exact presenter introduction."""

    name = clean_presenter_name(presenter_name)
    if not name:
        return (
            "【开头署名/IP】用户未提供署名或IP名称。不要编造默认名称，不要生成自我介绍；"
            "完成主题钩子后直接自然承接正文。"
        )
    return (
        "【开头署名/IP】先完整写完本篇的主题或悬念钩子，再写自我介绍。"
        f"固定自我介绍开头“大家好我是{name}”只能放在主题或悬念钩子完成后，并且在整段开头中只出现一次；"
        "紧接着使用“接下来让我们深度分析[根据当前正文核心矛盾自然提炼的主题]”完成承接。"
        "用户名称必须保持原字、原大小写和原符号。"
        "方括号内容必须临场写成自然口播，不能原样输出占位符，也不能改名、加别名或重复介绍。"
    )


def _presenter_intro_pattern(name: str) -> re.Pattern[str]:
    return re.compile(
        rf"大家好\s*[，,、：:]?\s*我是\s*{re.escape(name)}"
    )


def _dedupe_presenter_introductions(text: str, name: str) -> tuple[str, bool]:
    pattern = _presenter_intro_pattern(name)
    units = _SPOKEN_UNIT_RE.findall(text)
    if not units:
        return text, False

    seen = False
    kept: list[str] = []
    presenter_unit = ""
    for unit in units:
        if unit.startswith("\n"):
            kept.append(unit)
            continue
        matches = list(pattern.finditer(unit))
        if not matches:
            kept.append(unit)
            continue
        if seen:
            continue
        seen = True
        if len(matches) > 1:
            unit = unit[: matches[1].start()].rstrip(" ，,；;：:")
            if unit and not re.search(r"[。！？!?]$", unit):
                unit += "。"
        presenter_unit = unit.strip()

    result = "".join(kept).strip()
    result = re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", result)
    if presenter_unit:
        result = f"{result}\n{presenter_unit}".strip()
    return result, seen


def _strip_unapproved_presenter_introductions(text: str, approved_name: str = "") -> str:
    """Remove model-invented account introductions without naming a default."""

    approved_pattern = _presenter_intro_pattern(approved_name) if approved_name else None
    approved_variant_pattern = (
        re.compile(
            rf"^(?:我是|这里是)\s*{re.escape(approved_name)}(?:[，,。！？!?]|$)"
        )
        if approved_name
        else None
    )
    kept: list[str] = []
    for unit in _SPOKEN_UNIT_RE.findall(str(text or "")):
        if unit.startswith("\n"):
            kept.append(unit)
            continue
        if approved_variant_pattern and approved_variant_pattern.search(unit.strip()):
            # Noncanonical self-introductions are removed here; the canonical
            # user-supplied line is appended after the completed hook below.
            continue
        if _GENERIC_PRESENTER_INTRO_RE.search(unit):
            if approved_pattern is None or not approved_pattern.search(unit):
                continue
        kept.append(unit)
    result = "".join(kept).strip()
    return re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", result)


def _format_movie_name(movie_name: Any) -> str:
    value = clean_presenter_name(movie_name)
    if not value:
        return ""
    if value.startswith("《") and value.endswith("》"):
        return value
    return f"《{value.strip('《》')}》"


def _dynamic_presenter_line(opening_text: str, name: str, movie_name: Any) -> str:
    title = _format_movie_name(movie_name)
    has_question = bool(re.search(r"[？?]", opening_text))
    if title and has_question:
        subject = f"{title}抛出的这个问题"
    elif title:
        subject = f"{title}里人物为何走到这一步"
    elif has_question:
        subject = "眼前这个问题"
    else:
        subject = "人物走到这一步的真正原因"
    return f"大家好我是{name}，接下来让我们深度分析{subject}。"


def ensure_opening_presenter(
    opening_text: Any,
    presenter_name: Any,
    movie_name: Any = "",
) -> str:
    """Ensure one exact presenter introduction without quality rejection.

    Existing exact introductions are retained once. If the model omitted the
    exact user name, a dynamic transition is appended after the hook. With no
    user-supplied name, the opening is returned without inventing an identity.
    """

    opening = str(opening_text or "").strip()
    name = clean_presenter_name(presenter_name)
    if not name:
        return _strip_unapproved_presenter_introductions(opening)

    approved_only = _strip_unapproved_presenter_introductions(opening, name)
    deduped, found = _dedupe_presenter_introductions(approved_only, name)
    if found:
        return deduped

    presenter_line = _dynamic_presenter_line(deduped, name, movie_name)
    if not deduped:
        return presenter_line
    return f"{deduped}\n{presenter_line}"


__all__ = [
    "build_opening_presenter_instruction",
    "clean_presenter_name",
    "ensure_opening_presenter",
]
