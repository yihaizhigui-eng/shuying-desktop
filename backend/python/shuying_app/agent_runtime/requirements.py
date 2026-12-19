# -*- coding: utf-8 -*-
"""Build a stable task contract from UI options and natural-language requests."""

from __future__ import annotations

import re
from typing import Any

from .contracts import AgentComponent, AgentRequirements
from shuying_app.features.script_workspace.ending_contract import resolve_ending_contract


_RANGE_SEP = r"(?:-|~|～|—|–|至|到)"
_COUNT_NUMBER_PATTERN = r"\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千万]+"


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _boolean(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "是", "开启", "勾选"}:
        return True
    if text in {"0", "false", "no", "否", "关闭", "未勾选"}:
        return False
    return None


def _count_number(value: Any, unit: str = "") -> int | None:
    text = str(value or "").strip().replace(",", "").replace("，", "")
    unit = str(unit or "").strip()
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        number = float(text)
        if unit == "万" and number < 10000:
            number *= 10000
        elif unit == "千" and number < 1000:
            number *= 1000
        return int(round(number))
    digit_map = {
        "零": 0,
        "〇": 0,
        "一": 1,
        "二": 2,
        "两": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
    }
    total = 0
    section = 0
    number = 0
    unit_map = {"十": 10, "百": 100, "千": 1000}
    for char in text:
        if char in digit_map:
            number = digit_map[char]
        elif char in unit_map:
            section += (number or 1) * unit_map[char]
            number = 0
        elif char == "万":
            total += (section + number or 1) * 10000
            section = 0
            number = 0
    parsed = int(total + section + number)
    if parsed <= 0:
        return None
    if unit == "万" and parsed < 10000:
        parsed *= 10000
    elif unit == "千" and parsed < 1000:
        parsed *= 1000
    return parsed


def _ratio_from_text(text: str, labels: tuple[str, ...]) -> tuple[float | None, float | None]:
    label_pattern = "|".join(re.escape(item) for item in labels)
    pattern = re.compile(
        rf"(?:{label_pattern})[^\d%。！？\n]{{0,24}}?"
        rf"(\d+(?:\.\d+)?)\s*%\s*(?:{_RANGE_SEP}\s*(\d+(?:\.\d+)?)\s*%)?",
        re.I,
    )
    match = pattern.search(text)
    if not match:
        return None, None
    low = float(match.group(1))
    high = float(match.group(2)) if match.group(2) else low
    return min(low, high), max(low, high)


def _ratio_range_from_value(value: Any, default: tuple[float, float]) -> tuple[float, float]:
    if isinstance(value, (list, tuple)) and len(value) >= 2:
        low = _number(value[0])
        high = _number(value[1])
        if low is not None and high is not None:
            return min(low, high), max(low, high)
    text = str(value or "").strip()
    if not text:
        return default
    numbers = [float(item) for item in re.findall(r"\d+(?:\.\d+)?", text)]
    if not numbers:
        return default
    if "+" in text or "以上" in text or "不低于" in text:
        return numbers[0], 100.0
    if len(numbers) >= 2:
        return min(numbers[0], numbers[1]), max(numbers[0], numbers[1])
    return numbers[0], numbers[0]


def _word_target_from_text(text: str) -> tuple[int | None, int | None, int | None]:
    range_match = re.search(
        rf"(?P<left>{_COUNT_NUMBER_PATTERN})\s*(?P<left_unit>万|千)?\s*{_RANGE_SEP}\s*"
        rf"(?P<right>{_COUNT_NUMBER_PATTERN})\s*(?P<right_unit>万|千)?\s*字",
        text,
    )
    if range_match:
        left_unit = range_match.group("left_unit") or range_match.group("right_unit") or ""
        right_unit = range_match.group("right_unit") or left_unit
        low = _count_number(range_match.group("left"), left_unit)
        high = _count_number(range_match.group("right"), right_unit)
        if low and high:
            return None, min(low, high), max(low, high)
    exact_patterns = (
        rf"(?:字数|篇幅|全文)\s*(?:为|是|控制在|达到|：|:)?\s*(?P<num>{_COUNT_NUMBER_PATTERN})\s*(?P<unit>万|千)?\s*字",
        rf"(?:生成|写|输出)(?:一篇)?\s*(?P<num>{_COUNT_NUMBER_PATTERN})\s*(?P<unit>万|千)?\s*字",
    )
    for pattern in exact_patterns:
        match = re.search(pattern, text)
        if match:
            target = _count_number(match.group("num"), match.group("unit") or "")
            if target:
                return target, None, None
    return None, None, None


def build_agent_requirements(
    component: AgentComponent,
    instruction: str = "",
    context: dict[str, Any] | None = None,
    account_name: str = "",
) -> AgentRequirements:
    context = dict(context or {})
    text = str(instruction or "")
    exact, word_min, word_max = _word_target_from_text(text)
    context_exact = _number(context.get("word_exact"))
    context_word_min = _number(context.get("word_min"))
    context_word_max = _number(context.get("word_max"))
    if context_exact is not None:
        exact = int(context_exact)
        word_min = word_max = None
    elif context_word_min is not None or context_word_max is not None:
        exact = None
        word_min = int(context_word_min) if context_word_min is not None else None
        word_max = int(context_word_max) if context_word_max is not None else None
    if (
        component in {AgentComponent.SELECTED, AgentComponent.MERGE, AgentComponent.WASH}
        and context_exact is None
        and context_word_min is None
        and context_word_max is None
    ):
        # Ignore incidental length wording in rewrite prompts, but honor the
        # explicit range calculated by the local length-target controller.
        exact = word_min = word_max = None
    original_min, original_max = _ratio_from_text(
        text,
        ("原片", "原声", "对白", "台词", "真实对白", "白占比"),
    )
    increment_min, increment_max = _ratio_from_text(
        text,
        ("增量", "信息增量", "剧情增量", "语义增量", "非剧情信息", "能量"),
    )
    if component in {AgentComponent.SELECTED, AgentComponent.WASH}:
        # 爆款/精选 use product-owned increment budgets. 二合一 can honor an
        # explicit user increment ratio when the merge strategy passes it in.
        increment_min = increment_max = None

    context_original = _number(
        context.get("original_ratio")
        or context.get("original_ratio_target")
        or context.get("target_original_ratio")
    )
    if context_original is not None and original_min is None and original_max is None:
        original_min = original_max = context_original
    else:
        context_original_min = _number(context.get("original_ratio_min"))
        context_original_max = _number(context.get("original_ratio_max"))
        if (
            original_min is None
            and original_max is None
            and (context_original_min is not None or context_original_max is not None)
        ):
            original_min = context_original_min
            original_max = context_original_max
    context_increment = _number(
        context.get("increment_ratio")
        or context.get("increment_ratio_target")
        or context.get("target_increment_ratio")
    )
    if context_increment is not None and increment_min is None and increment_max is None:
        increment_min = increment_max = context_increment
    else:
        context_increment_min = _number(context.get("increment_ratio_min"))
        context_increment_max = _number(context.get("increment_ratio_max"))
        if (
            increment_min is None
            and increment_max is None
            and (context_increment_min is not None or context_increment_max is not None)
        ):
            increment_min = context_increment_min
            increment_max = context_increment_max

    if increment_min is None and component == AgentComponent.WASH:
        increment_min, increment_max = 25.0, 30.0
    elif increment_min is None and component == AgentComponent.SELECTED:
        increment_min, increment_max = 35.0, 40.0
    main_control_min = main_control_max = None
    secondary_material_min = secondary_material_max = None
    front_structure_min = front_structure_max = None
    tail_rewrite_min = tail_rewrite_max = None
    if component == AgentComponent.MERGE:
        main_control_min, main_control_max = _ratio_range_from_value(
            context.get("main_control_ratio_target")
            or context.get("main_control_ratio")
            or context.get("mainControlRatio"),
            (68.0, 72.0),
        )
        secondary_material_min, secondary_material_max = _ratio_range_from_value(
            context.get("secondary_material_ratio_target")
            or context.get("secondary_material_ratio")
            or context.get("secondaryMaterialRatio"),
            (28.0, 32.0),
        )
        front_structure_min, front_structure_max = _ratio_range_from_value(
            context.get("front_structure_preserve_ratio_target")
            or context.get("front_structure_preserve_ratio")
            or context.get("frontStructurePreserveRatio"),
            (60.0, 70.0),
        )
        tail_rewrite_min, tail_rewrite_max = _ratio_range_from_value(
            context.get("tail_rewrite_ratio_target")
            or context.get("tail_rewrite_ratio")
            or context.get("tailRewriteRatio"),
            (80.0, 100.0),
        )

    supplement_opening = _boolean(context.get("supplement_opening"))
    movie_opening = _boolean(
        context.get("movie_opening")
        if "movie_opening" in context
        else context.get("movieOpening")
    )
    tv_opening = _boolean(
        context.get("tv_opening")
        if "tv_opening" in context
        else context.get("tvOpening")
    )
    opening_type = str(
        context.get("opening_type") or context.get("openingType") or ""
    ).strip().lower()
    if opening_type not in {"movie", "tv"}:
        opening_type = ""
    supplement_ending = _boolean(context.get("supplement_ending"))
    tv_ending = _boolean(context.get("tv_ending"))
    if supplement_opening is None:
        if re.search(r"(?:不要|不需要|无需|禁止|不)\s*补(?:充)?开头", text):
            supplement_opening = False
        elif re.search(r"补(?:充)?开头", text):
            supplement_opening = True
    if movie_opening:
        tv_opening = False
        supplement_opening = True
        opening_type = "movie"
    elif tv_opening:
        movie_opening = False
        supplement_opening = True
        opening_type = "tv"
    elif supplement_opening:
        # Legacy supplement_opening means the existing TV opening contract.
        movie_opening = False
        tv_opening = True
        opening_type = "tv"
    elif supplement_opening is False:
        movie_opening = False
        tv_opening = False
        opening_type = ""
    if supplement_ending is None:
        if re.search(r"(?:不要|不需要|无需|禁止|不)\s*补(?:充)?结尾", text):
            supplement_ending = False
        elif re.search(r"补(?:充)?结尾", text):
            supplement_ending = True
    if tv_ending is None:
        tv_ending_phrase = r"(?:电视剧|剧集)(?:专用)?结尾"
        if re.search(
            rf"(?:不要|不需要|不用|无需|禁止|不默认|不强制)\s*(?:生成|添加|补充?|使用|启用|采用)?\s*{tv_ending_phrase}",
            text,
        ):
            tv_ending = False
        elif re.search(
            rf"(?:生成|添加|补充?|使用|启用|采用|需要|要|做)\s*(?:一个|一段)?\s*{tv_ending_phrase}"
            rf"|{tv_ending_phrase}\s*(?:开启|启用|生成|添加|补充?|需要|勾选)"
            rf"|电视剧专用结尾",
            text,
        ):
            tv_ending = True
    if tv_ending:
        supplement_ending = False
    ending_contract = None
    if component in {AgentComponent.SELECTED, AgentComponent.WASH}:
        ending_contract = resolve_ending_contract(
            component,
            supplement_ending=bool(supplement_ending),
            tv_ending=bool(tv_ending),
        )

    opening_style = str(context.get("opening_style") or "").strip()
    if not opening_style:
        for label in ("悬念提问", "原片对白", "对白开头", "冲突开头", "反常识开头", "结果前置"):
            if label in text:
                opening_style = label
                break
    similarity_limit = _number(context.get("similarity_limit"))
    if similarity_limit is None and component not in {AgentComponent.SELECTED, AgentComponent.WASH}:
        similarity_match = re.search(
            r"(?:相似度|查重(?:率|占比)?)\s*(?:最高|不能超过|低于|控制在|≤|<=|：|:)?\s*(\d+(?:\.\d+)?)\s*%",
            text,
        )
        if similarity_match:
            similarity_limit = float(similarity_match.group(1))
    output_format = str(context.get("output_format") or "").strip()
    if not output_format:
        if component == AgentComponent.VIDEO_COPYWRITING:
            try:
                from shuying_app.features.video_copywriting.generation_targets import (
                    video_copywriting_requires_dialogue_output_format,
                )

                if video_copywriting_requires_dialogue_output_format(text, context):
                    output_format = "[角色名]台词"
            except Exception:
                output_format = ""
        elif "[角色名]" in text or "角色名]台词" in text:
            output_format = "[角色名]台词"

    return AgentRequirements(
        movie_name=str(context.get("movie_name") or "").strip(),
        presenter_name=str(context.get("presenter_name") or context.get("signature") or "").strip(),
        account_name=str(account_name or context.get("account_name") or "").strip(),
        word_exact=exact,
        word_min=word_min,
        word_max=word_max,
        original_ratio_min=original_min,
        original_ratio_max=original_max,
        increment_ratio_min=increment_min,
        increment_ratio_max=increment_max,
        main_control_ratio_min=main_control_min,
        main_control_ratio_max=main_control_max,
        secondary_material_ratio_min=secondary_material_min,
        secondary_material_ratio_max=secondary_material_max,
        front_structure_preserve_ratio_min=front_structure_min,
        front_structure_preserve_ratio_max=front_structure_max,
        tail_rewrite_ratio_min=tail_rewrite_min,
        tail_rewrite_ratio_max=tail_rewrite_max,
        similarity_limit=similarity_limit,
        supplement_opening=supplement_opening,
        movie_opening=movie_opening,
        tv_opening=tv_opening,
        opening_type=opening_type,
        opening_style=opening_style,
        supplement_ending=supplement_ending,
        tv_ending=tv_ending,
        ending_type=ending_contract.ending_type if ending_contract else "",
        ending_word_target=ending_contract.target_chars if ending_contract else None,
        ending_word_min=ending_contract.min_chars if ending_contract else None,
        ending_word_max=ending_contract.max_chars if ending_contract else None,
        output_format=output_format,
    )


def format_agent_requirements(requirements: AgentRequirements) -> str:
    parts = []
    if requirements.word_exact is not None:
        parts.append(f"字数 {requirements.word_exact} 字")
    elif requirements.word_min is not None or requirements.word_max is not None:
        parts.append(f"字数 {requirements.word_min or 0}-{requirements.word_max or '不限'} 字")
    if requirements.original_ratio_min is not None:
        if requirements.original_ratio_max == requirements.original_ratio_min:
            parts.append(f"原片 {requirements.original_ratio_min:g}%")
        else:
            parts.append(f"原片 {requirements.original_ratio_min:g}%-{requirements.original_ratio_max:g}%")
    if requirements.increment_ratio_min is not None:
        if requirements.increment_ratio_max == requirements.increment_ratio_min:
            parts.append(f"增量 {requirements.increment_ratio_min:g}%")
        else:
            parts.append(f"增量 {requirements.increment_ratio_min:g}%-{requirements.increment_ratio_max:g}%")
    if requirements.main_control_ratio_min is not None:
        parts.append(
            f"主稿控制 {requirements.main_control_ratio_min:g}%-{requirements.main_control_ratio_max:g}%"
        )
    if requirements.secondary_material_ratio_min is not None:
        parts.append(
            f"辅稿素材 {requirements.secondary_material_ratio_min:g}%-{requirements.secondary_material_ratio_max:g}%"
        )
    if requirements.front_structure_preserve_ratio_min is not None:
        parts.append(
            f"前段结构 {requirements.front_structure_preserve_ratio_min:g}%-{requirements.front_structure_preserve_ratio_max:g}%"
        )
    if requirements.tail_rewrite_ratio_min is not None:
        parts.append(
            f"尾段重写不低于 {requirements.tail_rewrite_ratio_min:g}%"
        )
    if requirements.similarity_limit is not None:
        parts.append(f"相似度不超过 {requirements.similarity_limit:g}%")
    if requirements.supplement_opening is not None:
        opening_label = "电影补开头" if requirements.opening_type == "movie" else "电视剧补开头"
        parts.append(opening_label if requirements.supplement_opening else "不生成电影/电视剧补开头")
    if requirements.opening_style:
        opening_label = "电影开头" if requirements.opening_type == "movie" else "电视剧开头"
        parts.append(f"{opening_label}风格 {requirements.opening_style}")
    if requirements.supplement_ending is not None and not requirements.tv_ending:
        parts.append("补结尾" if requirements.supplement_ending else "不补结尾")
    if requirements.tv_ending:
        parts.append("电视剧专用结尾")
    if requirements.ending_type and (
        requirements.ending_word_min is not None or requirements.ending_word_max is not None
    ):
        ending_label = "电视剧结尾" if requirements.ending_type == "tv" else "电影结尾"
        parts.append(
            f"{ending_label}参考 {requirements.ending_word_min or 0}-"
            f"{requirements.ending_word_max or '不限'} 字"
        )
    if requirements.output_format:
        parts.append(f"格式 {requirements.output_format}")
    if requirements.account_name:
        parts.append(f"账号 {requirements.account_name}")
    return "、".join(parts) or "按当前组件设置执行"
