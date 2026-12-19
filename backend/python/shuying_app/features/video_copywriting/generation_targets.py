# -*- coding: utf-8 -*-
"""Video copywriting target length parsing and generation trigger helpers."""

from __future__ import annotations

import re

from shuying_app.services.output_length_control import (
    AUTONOMOUS_OUTPUT_LENGTH_TOLERANCE_CHARS,
    VIDEO_RECOGNITION_SCRIPT_TASK_KIND,
    single_target_length_tolerance_chars,
)

_deps = {}
VIDEO_COPYWRITING_LONG_SCRIPT_DEFAULT_TARGET_CHARS = 9000
VIDEO_COPYWRITING_LONG_SCRIPT_PRECISE_TARGET_TRIGGER_CHARS = 3500
VIDEO_COPYWRITING_LONG_SCRIPT_SINGLE_TARGET_TOLERANCE = 0.04
VIDEO_COPYWRITING_LONG_SCRIPT_TRIGGER_CHARS = 6000
VIDEO_COPYWRITING_SPOKEN_CHARS_PER_SECOND = 4.0
VIDEO_COPYWRITING_DURATION_TARGET_MIN_RATIO = 0.88
VIDEO_COPYWRITING_DURATION_TARGET_MAX_RATIO = 1.10
VIDEO_COPYWRITING_SINGLE_TARGET_TOLERANCE_CHARS = 100
VIDEO_COPYWRITING_CHINESE_CHARACTER_COUNT_MODE = "unicode_unified_ideograph"
VIDEO_COPYWRITING_CHINESE_CHARACTER_COUNT_RULE = (
    "Count one Unicode Unified_Ideograph code point as one Chinese character; "
    "exclude punctuation, whitespace, line breaks, Latin letters, digits, symbols, "
    "and leading [role]/【role】 labels."
)

# Unicode 17.0 PropList.txt, property Unified_Ideograph.  Python's built-in
# ``re`` has no property escape for this set, so keep the normative ranges
# explicit and count supplementary-plane ideographs as single code points.
_VIDEO_COPYWRITING_UNIFIED_IDEOGRAPH_RANGES = (
    (0x3400, 0x4DBF),
    (0x4E00, 0x9FFF),
    (0x20000, 0x2A6DF),
    (0x2A700, 0x2B81D),
    (0x2B820, 0x2CEAD),
    (0x2CEB0, 0x2EBE0),
    (0x2EBF0, 0x2EE5D),
    (0x30000, 0x3134A),
    (0x31350, 0x33479),
)
_VIDEO_COPYWRITING_UNIFIED_IDEOGRAPH_COMPATIBILITY_POINTS = frozenset(
    {
        0xFA0E,
        0xFA0F,
        0xFA11,
        0xFA13,
        0xFA14,
        0xFA1F,
        0xFA21,
        0xFA23,
        0xFA24,
        0xFA27,
        0xFA28,
        0xFA29,
    }
)

_VIDEO_COPYWRITING_CONTEXTUAL_LENGTH_RE = re.compile(
    r"(字数|篇幅|长度|没达到|没有达到|达不到|不到|不够|太短|太长|重写|重新写|重新生成|从头写|再写一版|再来一版|上一版|刚才|这个|这版|继续)"
)
_VIDEO_COPYWRITING_APPROX_TARGET_RE = re.compile(r"(约|大约|大概|左右|上下|差不多|附近)", re.I)
_VIDEO_COPYWRITING_LONG_FORM_RE = re.compile(r"(长文案|长篇|超长|完整文案|完整流水账|一整篇|万字)")
_VIDEO_COPYWRITING_DURATION_TARGET_CONTEXT_RE = re.compile(
    r"(压缩|控制|限制|缩短|精简|浓缩|做成|写成|改成|生成|输出|成片|口播|文案|解说|时长|"
    r"秒内|分钟内|以内|之内|不超过|别超过|最多|左右|上下|大约|约)"
)
_VIDEO_COPYWRITING_DURATION_TARGET_EXCLUSION_SUFFIX_RE = re.compile(r"^\s*(?:处|位置|时间点|镜头|片段|节点|内容|时)")
_VIDEO_COPYWRITING_INCREMENT_RATIO_LABELS = ("语义增量", "信息增量", "剧情增量", "非剧情信息", "增量", "能量")
_VIDEO_COPYWRITING_DIALOGUE_RATIO_LABELS = ("真实对白", "白占比", "原声", "原片", "对白", "台词")

_VIDEO_COPYWRITING_DIALOGUE_ROLE_PREFIX_RE = re.compile(
    r"^\s*(?:\[([^\]\n]{1,40})\]|【([^】\n]{1,40})】)\s*(.*?)\s*$"
)
_VIDEO_COPYWRITING_DIALOGUE_REQUEST_RE = re.compile(
    r"(\[角色名\]|【角色名】|角色名格式|原片开头|对白开头|台词开头|高光对白|爆款对白|"
    r"(?:原片对白|原片台词|真实对白|真实台词|原声)(?:占比|比例|格式|开头|输出|呈现|保留|还原)?|"
    r"(?:对白|台词)(?:占比|比例|格式|开头|输出|段落|行)|"
    r"(?:输出|生成|加入|插入|使用|采用|保留|还原|呈现|按|用)"
    r"[^。！？；;\n]{0,16}(?:原片对白|原片台词|真实对白|真实台词|对白|台词|原声))"
)
_VIDEO_COPYWRITING_DIALOGUE_NEGATION_RE = re.compile(
    r"(?:不要|不需要|不用|不输出|不采用|不使用|别|无需|纯旁白|只要旁白|未要求|没有要求|不强制|不默认)"
    r"[^。！？；;\n]{0,48}(?:原声|原片对白|原片台词|对白|台词)"
    r"|(?:原声|原片对白|原片台词|对白|台词)"
    r"[^。！？；;\n]{0,32}(?:不要|不需要|不用|不输出|不采用|不使用|别|无需|纯旁白|只要旁白|未要求|没有要求|不强制|不默认|由模型(?:自然|自主)?决定)"
)
_VIDEO_COPYWRITING_DIALOGUE_AUTONOMY_RE = re.compile(
    r"(?:原声|原片对白|原片台词|对白|台词)"
    r"[^。！？；;\n]{0,24}(?:由|交给)(?:当前)?(?:大)?模型(?:自然|自主)?(?:决定|处理|创作)"
    r"|(?:原声|原片对白|原片台词|对白|台词)"
    r"[^。！？；;\n]{0,40}(?:由|交给)(?:当前)?(?:大)?模型"
    r"(?:按|结合)[^。！？；;\n]{0,32}(?:自然|自主)?(?:决定|处理|创作)"
)
_VIDEO_COPYWRITING_NON_DIALOGUE_LABEL_RE = re.compile(
    r"(增量|逻辑|动机|镜头|伏笔|导演|人物|剧情|影评|观后感|金句|感悟|升华|互动|"
    r"转折|铺垫|悬念|反转|分析|解说|旁白|情绪|节奏|结构|标题|潜台词|立场|因果|"
    r"局势|风险|后台|证据|素材|写作|内部|任务|统计|质检|提示|规则|合同|预算|"
    r"输出|用户|识别|资料|软件|字段|质量|系统|要求|开头|结尾|格式|参考|正文|"
    r"摘要|总结|占比|比例|Agent|JSON)",
    re.IGNORECASE,
)
_VIDEO_COPYWRITING_NON_ROLE_LABEL_RE = re.compile(
    r"^(?:\d{1,2}[:：]\d{2}(?:[:：]\d{2})?|S\d+|D\d+|第[一二三四五六七八九十百千万\d]+(?:段|幕|场|章)?)$",
    re.IGNORECASE,
)


def is_video_copywriting_dialogue_role_label_name(label):
    compact = re.sub(r"\s+", "", str(label or ""))
    if not compact:
        return False
    if _VIDEO_COPYWRITING_NON_DIALOGUE_LABEL_RE.search(compact):
        return False
    if _VIDEO_COPYWRITING_NON_ROLE_LABEL_RE.fullmatch(compact):
        return False
    return not bool(re.search(r"[。！？!?，,；;：:/\\|<>《》“”\"'‘’()（）\[\]【】]", compact))


def split_video_copywriting_dialogue_role_line(line):
    current = str(line or "").strip()
    if current.startswith("`") and current.endswith("`") and len(current) > 2:
        current = current[1:-1].strip()
    match = _VIDEO_COPYWRITING_DIALOGUE_ROLE_PREFIX_RE.match(current)
    if not match:
        return None
    role = str(match.group(1) or match.group(2) or "").strip()
    if not is_video_copywriting_dialogue_role_label_name(role):
        return None
    return role, str(match.group(3) or "").strip()


def strip_video_copywriting_dialogue_role_label_from_line(line):
    split = split_video_copywriting_dialogue_role_line(line)
    if not split:
        return str(line or "").strip()
    _role, body = split
    return body


def strip_video_copywriting_dialogue_role_labels(text):
    return "\n".join(
        strip_video_copywriting_dialogue_role_label_from_line(line)
        for line in str(text or "").splitlines()
    )


def video_copywriting_requires_dialogue_output_format(user_text="", chat_context=None):
    text = re.sub(r"\s+", "", str(user_text or ""))
    context = chat_context if isinstance(chat_context, dict) else {}
    if text and (
        _VIDEO_COPYWRITING_DIALOGUE_NEGATION_RE.search(text)
        or _VIDEO_COPYWRITING_DIALOGUE_AUTONOMY_RE.search(text)
    ):
        return False
    ratio_contract = context.get("ratio_contract") if isinstance(context.get("ratio_contract"), dict) else {}
    if isinstance(ratio_contract.get("dialogue_ratio"), dict) and ratio_contract.get("dialogue_ratio"):
        return True
    target_info = context.get("target_info") if isinstance(context.get("target_info"), dict) else {}
    target_ratio_contract = target_info.get("ratio_contract") if isinstance(target_info.get("ratio_contract"), dict) else {}
    if isinstance(target_ratio_contract.get("dialogue_ratio"), dict) and target_ratio_contract.get("dialogue_ratio"):
        return True
    original_requirement = context.get("original_ratio_requirement")
    if isinstance(original_requirement, dict) and original_requirement.get("target") is not None:
        return True
    try:
        if float(context.get("original_ratio", 0) or 0) > 0:
            return True
    except (TypeError, ValueError):
        pass
    return bool(text and _VIDEO_COPYWRITING_DIALOGUE_REQUEST_RE.search(text))


def count_video_copywriting_script_chars_without_dialogue_role_labels(text):
    value = strip_video_copywriting_dialogue_role_labels(text)
    return len(re.sub(r"\s+", "", value))


def count_video_copywriting_visible_script_chars(text):
    """Count every non-whitespace character that will be shown to the user.

    This deliberately differs from the historical dialogue-ratio counter above:
    a role label such as ``[张三]`` is visible in a delivered script, so it must
    count toward an explicit one-number delivery ceiling.
    """
    return sum(1 for char in str(text or "") if not char.isspace())


def count_video_copywriting_content_chars(text):
    """Count delivered Unicode Han content with the model-facing contract.

    One code point carrying Unicode's ``Unified_Ideograph`` property is one
    Chinese character.  Presentation labels are removed first; punctuation,
    whitespace, letters, digits and symbols are outside that property.
    """

    value = strip_video_copywriting_dialogue_role_labels(text)
    total = 0
    for char in value:
        code_point = ord(char)
        if code_point in _VIDEO_COPYWRITING_UNIFIED_IDEOGRAPH_COMPATIBILITY_POINTS:
            total += 1
            continue
        if any(start <= code_point <= end for start, end in _VIDEO_COPYWRITING_UNIFIED_IDEOGRAPH_RANGES):
            total += 1
    return total



def configure_video_copywriting_generation_targets_dependencies(**deps):
    global VIDEO_COPYWRITING_LONG_SCRIPT_DEFAULT_TARGET_CHARS, VIDEO_COPYWRITING_LONG_SCRIPT_PRECISE_TARGET_TRIGGER_CHARS, VIDEO_COPYWRITING_LONG_SCRIPT_SINGLE_TARGET_TOLERANCE, VIDEO_COPYWRITING_LONG_SCRIPT_TRIGGER_CHARS
    _deps.update(deps)
    VIDEO_COPYWRITING_LONG_SCRIPT_DEFAULT_TARGET_CHARS = deps.get("VIDEO_COPYWRITING_LONG_SCRIPT_DEFAULT_TARGET_CHARS", VIDEO_COPYWRITING_LONG_SCRIPT_DEFAULT_TARGET_CHARS)
    VIDEO_COPYWRITING_LONG_SCRIPT_PRECISE_TARGET_TRIGGER_CHARS = deps.get("VIDEO_COPYWRITING_LONG_SCRIPT_PRECISE_TARGET_TRIGGER_CHARS", VIDEO_COPYWRITING_LONG_SCRIPT_PRECISE_TARGET_TRIGGER_CHARS)
    VIDEO_COPYWRITING_LONG_SCRIPT_SINGLE_TARGET_TOLERANCE = deps.get("VIDEO_COPYWRITING_LONG_SCRIPT_SINGLE_TARGET_TOLERANCE", VIDEO_COPYWRITING_LONG_SCRIPT_SINGLE_TARGET_TOLERANCE)
    VIDEO_COPYWRITING_LONG_SCRIPT_TRIGGER_CHARS = deps.get("VIDEO_COPYWRITING_LONG_SCRIPT_TRIGGER_CHARS", VIDEO_COPYWRITING_LONG_SCRIPT_TRIGGER_CHARS)


class VideoCopywritingGenerationTargetsMixin:
    def parse_video_copywriting_count_number(self, value):
        value = str(value or "").strip().replace(",", "").replace("，", "")
        if not value:
            return 0
        zh_digit_map = {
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
        if re.fullmatch(r"\d+(?:\.\d+)?", value):
            return int(float(value))
        if value in zh_digit_map:
            return zh_digit_map[value]
        total = 0
        section = 0
        number = 0
        unit_map = {"十": 10, "百": 100, "千": 1000}
        for char in value:
            if char in zh_digit_map:
                number = zh_digit_map[char]
            elif char in unit_map:
                section += (number or 1) * unit_map[char]
                number = 0
            elif char == "万":
                total += (section + number or 1) * 10000
                section = 0
                number = 0
        return int(total + section + number)

    def apply_video_copywriting_count_unit(self, value, unit):
        value = int(value or 0)
        unit = str(unit or "").strip()
        if unit == "万" and value < 10000:
            return value * 10000
        if unit == "千" and value < 1000:
            return value * 1000
        return value

    def parse_video_copywriting_duration_number(self, value):
        value = str(value or "").strip().replace(",", "").replace("，", "")
        if not value:
            return 0.0
        if value in {"半", "半个"}:
            return 0.5
        if re.fullmatch(r"\d+(?:\.\d+)?", value):
            return float(value)
        return float(self.parse_video_copywriting_count_number(value))

    def is_video_copywriting_duration_target_context(self, text, start, end):
        text = str(text or "")
        prefix = text[max(0, int(start or 0) - 6) : int(start or 0)]
        suffix = text[int(end or 0) : min(len(text), int(end or 0) + 8)]
        if re.search(r"第\s*$", prefix):
            return False
        if _VIDEO_COPYWRITING_DURATION_TARGET_EXCLUSION_SUFFIX_RE.search(suffix):
            return False
        window = text[max(0, int(start or 0) - 14) : min(len(text), int(end or 0) + 14)]
        return bool(_VIDEO_COPYWRITING_DURATION_TARGET_CONTEXT_RE.search(window))

    def parse_video_copywriting_duration_target_seconds(self, text):
        text = re.sub(r"\s+", "", str(text or ""))
        if not text:
            return 0
        number_pattern = r"\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千万]+"
        candidates = []

        def add_candidate(seconds, start, end):
            try:
                seconds_value = float(seconds or 0)
            except (TypeError, ValueError):
                return
            if seconds_value < 10 or seconds_value > 60 * 60:
                return
            if not self.is_video_copywriting_duration_target_context(text, start, end):
                return
            candidates.append(int(round(seconds_value)))

        combined_pattern = re.compile(
            rf"(?P<minute>{number_pattern})\s*(?:分钟|分)\s*"
            rf"(?:(?P<half>半)|(?P<second>{number_pattern})\s*(?:秒钟|秒))?"
        )
        for match in combined_pattern.finditer(text):
            minutes = self.parse_video_copywriting_duration_number(match.group("minute"))
            seconds = minutes * 60.0
            if match.group("half"):
                seconds += 30.0
            elif match.group("second"):
                seconds += self.parse_video_copywriting_duration_number(match.group("second"))
            add_candidate(seconds, match.start(), match.end())

        half_minute_pattern = re.compile(r"半\s*(?:分钟|分)")
        for match in half_minute_pattern.finditer(text):
            add_candidate(30, match.start(), match.end())

        second_pattern = re.compile(rf"(?P<second>{number_pattern})\s*(?:秒钟|秒|s|S)")
        for match in second_pattern.finditer(text):
            seconds = self.parse_video_copywriting_duration_number(match.group("second"))
            add_candidate(seconds, match.start(), match.end())

        return max(candidates) if candidates else 0

    def parse_video_copywriting_duration_target_word_range(self, text):
        seconds = self.parse_video_copywriting_duration_target_seconds(text)
        if seconds <= 0:
            return {}
        target = max(1, int(round(seconds * VIDEO_COPYWRITING_SPOKEN_CHARS_PER_SECOND)))
        minimum = max(1, int(round(target * VIDEO_COPYWRITING_DURATION_TARGET_MIN_RATIO)))
        maximum = max(minimum, int(round(target * VIDEO_COPYWRITING_DURATION_TARGET_MAX_RATIO)))
        return {
            "min": int(minimum),
            "max": int(maximum),
            "target": int(target),
            "exact": None,
            "explicit": True,
            "is_range": True,
            "source": "duration_target",
            "duration_target": True,
            "duration_seconds": int(seconds),
            "target_seconds": int(seconds),
            "count_mode": "spoken_duration_estimate",
        }

    def normalize_video_copywriting_target_word_range(
        self,
        target,
        minimum=None,
        maximum=None,
        explicit=False,
        is_range=False,
        approximate=False,
    ):
        target = int(target or 0)
        minimum = int(minimum if minimum is not None else target)
        maximum = int(maximum if maximum is not None else target)
        if minimum > maximum:
            minimum, maximum = maximum, minimum
        if target <= 0:
            target = int((minimum + maximum) / 2) if maximum > 0 else 0
        if not is_range and target > 0:
            if explicit:
                tolerance = single_target_length_tolerance_chars(
                    task_kind=VIDEO_RECOGNITION_SCRIPT_TASK_KIND,
                    target_chars=target,
                    approximate=bool(approximate),
                )
                minimum = max(1, target - tolerance)
                maximum = target + tolerance
            else:
                tolerance = max(80, int(target * VIDEO_COPYWRITING_LONG_SCRIPT_SINGLE_TARGET_TOLERANCE))
                minimum = max(1, target - tolerance)
                maximum = target + tolerance
        target = max(minimum, min(maximum, target)) if maximum > 0 else target
        if maximum > 0:
            minimum = min(minimum, maximum)
            target = min(target, maximum)
        exact = target if explicit and not is_range and target > 0 else None
        result = {
            "min": int(minimum),
            "max": int(maximum),
            "target": int(target),
            "exact": int(exact) if exact is not None else None,
            "explicit": bool(explicit),
            "is_range": bool(is_range),
        }
        if approximate:
            result["approximate"] = True
        if explicit and target > 0:
            result["count_mode"] = VIDEO_COPYWRITING_CHINESE_CHARACTER_COUNT_MODE
            result["count_unit"] = "中文汉字"
            result["count_rule"] = VIDEO_COPYWRITING_CHINESE_CHARACTER_COUNT_RULE
        return result

    def parse_video_copywriting_target_word_range(self, text):
        text = str(text or "").strip()
        if not text:
            return self.normalize_video_copywriting_target_word_range(0)

        def has_nearby_length_context(start, end):
            window = text[max(0, int(start or 0) - 24) : min(len(text), int(end or 0) + 24)]
            return bool(_VIDEO_COPYWRITING_CONTEXTUAL_LENGTH_RE.search(window))

        def has_nearby_approx_marker(start, end):
            window = text[max(0, int(start or 0) - 8) : min(len(text), int(end or 0) + 8)]
            return bool(_VIDEO_COPYWRITING_APPROX_TARGET_RE.search(window))

        def is_inside_title_or_filename_number(start, end):
            start = int(start or 0)
            end = int(end or 0)
            for opener, closer in (("《", "》"), ("〈", "〉"), ("“", "”"), ("\"", "\""), ("'", "'")):
                open_index = text.rfind(opener, 0, start + 1)
                if open_index < 0:
                    continue
                close_before = text.rfind(closer, 0, start + 1)
                close_after = text.find(closer, end)
                if open_index > close_before and close_after >= end:
                    return True
            previous_char = text[start - 1] if start > 0 else ""
            next_char = text[end] if end < len(text) else ""
            filename_token_re = re.compile(r"[A-Za-z0-9_#@.]")
            if filename_token_re.match(previous_char) or filename_token_re.match(next_char):
                return True
            window = text[max(0, start - 24) : min(len(text), end + 24)]
            return bool(
                re.search(r"[A-Za-z]:[\\/]", window)
                or re.search(r"\.(?:mp4|mov|mkv|avi|m4v|webm)\b", window, re.I)
            )

        def is_non_length_number(start, end):
            prefix = text[max(0, int(start or 0) - 3) : int(start or 0)]
            suffix = text[int(end or 0) : min(len(text), int(end or 0) + 5)]
            return bool(
                re.search(r"第\s*$", prefix)
                or re.search(r"[0-9零〇一二两三四五六七八九十百千万]\s*(?:-|~|—|到|至)\s*$", prefix)
                or re.match(r"\s*(?:-|~|—|到|至)\s*\d", suffix)
                or re.match(r"\s*(?:年|版|版本|集|季|期|号|部|章|幕|场|岁|分钟|分|秒|%|％)", suffix)
                or is_inside_title_or_filename_number(start, end)
            )

        duration_info = self.parse_video_copywriting_duration_target_word_range(text)
        if int(duration_info.get("target", 0) or 0) > 0:
            return duration_info
        number_pattern = r"\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千万]+"
        range_candidates = []
        range_pattern = re.compile(
            rf"(?P<left>{number_pattern})\s*(?P<left_unit>万|千)?\s*(?:-|~|—|到|至)\s*"
            rf"(?P<right>{number_pattern})\s*(?P<right_unit>万|千)?\s*(?:字|字符|中文字符)?"
        )
        for match in range_pattern.finditer(text):
            left = self.parse_video_copywriting_count_number(match.group("left"))
            right = self.parse_video_copywriting_count_number(match.group("right"))
            left_unit = match.group("left_unit")
            right_unit = match.group("right_unit")
            inherited_unit = right_unit or left_unit
            left = self.apply_video_copywriting_count_unit(left, left_unit or inherited_unit)
            right = self.apply_video_copywriting_count_unit(right, right_unit or inherited_unit)
            if left and right:
                lower, upper = sorted((left, right))
                has_word_unit = bool(re.search(r"(字|字符|中文字符)", match.group(0)))
                if (
                    (has_word_unit or (upper >= 100 and has_nearby_length_context(match.start(), match.end())))
                    and not is_non_length_number(match.start(), match.end())
                ):
                    range_candidates.append((lower, upper))
        if range_candidates:
            minimum, maximum = max(range_candidates, key=lambda item: item[1])
            target = int((minimum + maximum) / 2)
            return self.normalize_video_copywriting_target_word_range(
                target,
                minimum=minimum,
                maximum=maximum,
                explicit=True,
                is_range=True,
            )

        ascii_single_matches = list(re.finditer(r"(?<!\d)(\d{3,9})(?!\d)\s*(?:字|字符|中文字符)", text))
        if ascii_single_matches:
            valid_matches = [
                match
                for match in ascii_single_matches
                if not is_non_length_number(match.start(), match.end())
            ]
            if valid_matches:
                best = max(valid_matches, key=lambda item: int(item.group(1)))
                target = int(best.group(1))
                return self.normalize_video_copywriting_target_word_range(
                    target,
                    explicit=True,
                    is_range=False,
                    approximate=has_nearby_approx_marker(best.start(), best.end()),
                )

        single_candidates = []
        single_pattern = re.compile(
            rf"(?P<num>{number_pattern})\s*(?P<unit>万|千)?\s*(?:字|字符|中文字符)"
        )
        for match in single_pattern.finditer(text):
            value = self.parse_video_copywriting_count_number(match.group("num"))
            value = self.apply_video_copywriting_count_unit(value, match.group("unit"))
            if value and not is_non_length_number(match.start(), match.end()):
                single_candidates.append((value, match.start(), match.end()))
        if single_candidates:
            target, start, end = max(single_candidates, key=lambda item: item[0])
            return self.normalize_video_copywriting_target_word_range(
                target,
                explicit=True,
                is_range=False,
                approximate=has_nearby_approx_marker(start, end),
            )
        if _VIDEO_COPYWRITING_CONTEXTUAL_LENGTH_RE.search(text):
            bare_candidates = []
            for match in re.finditer(rf"(?P<num>{number_pattern})\s*(?P<unit>万|千)?", text):
                value = self.parse_video_copywriting_count_number(match.group("num"))
                value = self.apply_video_copywriting_count_unit(value, match.group("unit"))
                if (
                    value >= 100
                    and has_nearby_length_context(match.start(), match.end())
                    and not is_non_length_number(match.start(), match.end())
                ):
                    bare_candidates.append((value, match.start(), match.end()))
            if bare_candidates:
                target, start, end = max(bare_candidates, key=lambda item: item[0])
                return self.normalize_video_copywriting_target_word_range(
                    target,
                    explicit=True,
                    is_range=False,
                    approximate=has_nearby_approx_marker(start, end),
                )
        if _VIDEO_COPYWRITING_LONG_FORM_RE.search(text):
            target = VIDEO_COPYWRITING_LONG_SCRIPT_DEFAULT_TARGET_CHARS
            tolerance = AUTONOMOUS_OUTPUT_LENGTH_TOLERANCE_CHARS
            return {
                "min": target - tolerance,
                "max": target + tolerance,
                "target": target,
                "explicit": False,
                "is_range": False,
            }
        return self.normalize_video_copywriting_target_word_range(0)


    def is_video_copywriting_contextual_rewrite_request(self, text):
        current = re.sub(r"\s+", "", str(text or ""))
        if not current:
            return False
        return bool(_VIDEO_COPYWRITING_CONTEXTUAL_LENGTH_RE.search(current))

    def is_video_copywriting_explicit_long_form_request(self, text):
        return bool(_VIDEO_COPYWRITING_LONG_FORM_RE.search(str(text or "")))

    def find_video_copywriting_previous_explicit_target_info(self, chat_context=None):
        context = chat_context if isinstance(chat_context, dict) else {}
        messages = context.get("contract_history_messages")
        if not isinstance(messages, list):
            messages = context.get("history_messages") or []
        if not isinstance(messages, list):
            messages = []
        for message in reversed(messages):
            if not isinstance(message, dict):
                continue
            if str(message.get("role") or "").strip().lower() != "user":
                continue
            content = str(message.get("content") or "").strip()
            if not content:
                continue
            try:
                info = dict(self.parse_video_copywriting_target_word_range(content) or {})
            except Exception:
                info = {}
            if info.get("explicit") and int(info.get("target", 0) or 0) > 0:
                info["source"] = "previous_user_message"
                return info
        return {}

    def resolve_video_copywriting_generation_target_info_for_chat(
        self,
        user_text,
        chat_context=None,
        current_target_info=None,
    ):
        current = current_target_info if isinstance(current_target_info, dict) else self.get_video_copywriting_generation_target_info(user_text)
        current = dict(current or {})
        if current.get("explicit") and not current.get("is_range"):
            try:
                target = int(current.get("target", 0) or 0)
            except (TypeError, ValueError):
                target = 0
            if target > 0:
                # Rebuild older queued single-value jobs onto this component's
                # current Chinese-character contract.
                current.update(
                    self.normalize_video_copywriting_target_word_range(
                        target,
                        explicit=True,
                        is_range=False,
                    )
                )
        if current.get("explicit") or self.is_video_copywriting_explicit_long_form_request(user_text):
            current.setdefault("source", "current_user_message")
            return current
        inherited = self.find_video_copywriting_previous_explicit_target_info(chat_context)
        if inherited:
            inherited["inherited"] = True
            inherited["source"] = inherited.get("source") or "previous_user_message"
            return inherited
        current.setdefault("source", "default_long_form")
        return current

    def format_video_copywriting_ratio_contract_label(self, low, high):
        try:
            low_value = float(low)
            high_value = float(high)
        except (TypeError, ValueError):
            return ""
        low_value, high_value = min(low_value, high_value), max(low_value, high_value)
        if abs(low_value - high_value) <= 0.0001:
            return f"{low_value:g}%"
        return f"{low_value:g}%-{high_value:g}%"

    def normalize_video_copywriting_ratio_contract_item(self, low, high=None, source="", raw=""):
        try:
            low_value = float(low)
            high_value = float(high if high is not None else low)
        except (TypeError, ValueError):
            return {}
        low_value, high_value = min(low_value, high_value), max(low_value, high_value)
        low_value = max(0.0, min(100.0, low_value))
        high_value = max(0.0, min(100.0, high_value))
        if low_value > high_value:
            low_value, high_value = high_value, low_value
        label = self.format_video_copywriting_ratio_contract_label(low_value, high_value)
        if not label:
            return {}
        return {
            "min": low_value,
            "max": high_value,
            "target": (low_value + high_value) / 2.0,
            "label": label,
            "source": str(source or ""),
            "raw": str(raw or ""),
        }

    def extract_video_copywriting_ratio_contract_item_from_text(self, text, labels=(), source=""):
        text = str(text or "")
        if not text.strip():
            return {}
        if hasattr(self, "extract_video_copywriting_percent_range") and hasattr(self, "parse_video_copywriting_percent_range_numbers"):
            for label in labels:
                try:
                    raw = self.extract_video_copywriting_percent_range(text, label)
                    if not raw:
                        continue
                    low, high = self.parse_video_copywriting_percent_range_numbers(raw)
                except Exception:
                    low = high = None
                item = self.normalize_video_copywriting_ratio_contract_item(
                    low,
                    high,
                    source=source,
                    raw=raw,
                )
                if item:
                    return item

        label_pattern = "|".join(
            re.escape(str(item))
            for item in sorted(labels, key=lambda item: len(str(item)), reverse=True)
            if str(item)
        )
        if not label_pattern:
            return {}
        number_pattern = r"\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千万]+"
        clauses = re.split(r"[。！？!?；;，,、\n\r]+", text)
        range_pattern = re.compile(
            rf"(?:百分之\s*)?(?P<left>{number_pattern})\s*(?P<left_mark>%|％)?\s*"
            rf"(?:-|~|—|到|至)\s*"
            rf"(?:百分之\s*)?(?P<right>{number_pattern})\s*(?P<right_mark>%|％)?"
        )
        single_pattern = re.compile(rf"(?:百分之\s*)?(?P<num>{number_pattern})\s*(?P<mark>%|％)?")
        for clause in clauses:
            if not re.search(label_pattern, clause):
                continue
            if not re.search(r"(占比|比例|百分比|%|％|百分之)", clause):
                continue
            for match in range_pattern.finditer(clause):
                has_percent = bool(
                    match.group("left_mark")
                    or match.group("right_mark")
                    or "百分之" in match.group(0)
                    or re.search(r"(占比|比例|百分比|%|％|百分之)", clause)
                )
                if not has_percent:
                    continue
                left = self.parse_video_copywriting_count_number(match.group("left"))
                right = self.parse_video_copywriting_count_number(match.group("right"))
                item = self.normalize_video_copywriting_ratio_contract_item(
                    left,
                    right,
                    source=source,
                    raw=match.group(0),
                )
                if item:
                    return item
            for match in single_pattern.finditer(clause):
                has_percent = bool(
                    match.group("mark")
                    or "百分之" in match.group(0)
                    or re.search(r"(占比|比例|百分比|%|％|百分之)", clause)
                )
                if not has_percent:
                    continue
                value = self.parse_video_copywriting_count_number(match.group("num"))
                item = self.normalize_video_copywriting_ratio_contract_item(
                    value,
                    value,
                    source=source,
                    raw=match.group(0),
                )
                if item:
                    return item
        return {}

    def parse_video_copywriting_ratio_contract_from_text(self, text, source=""):
        increment = self.extract_video_copywriting_ratio_contract_item_from_text(
            text,
            _VIDEO_COPYWRITING_INCREMENT_RATIO_LABELS,
            source=source,
        )
        dialogue = self.extract_video_copywriting_ratio_contract_item_from_text(
            text,
            _VIDEO_COPYWRITING_DIALOGUE_RATIO_LABELS,
            source=source,
        )
        contract = {}
        if increment:
            contract["increment_ratio"] = increment
        if dialogue:
            contract["dialogue_ratio"] = dialogue
        return contract

    def find_video_copywriting_previous_ratio_contract(self, chat_context=None):
        context = chat_context if isinstance(chat_context, dict) else {}
        messages = context.get("contract_history_messages")
        if not isinstance(messages, list):
            messages = context.get("history_messages") or []
        if not isinstance(messages, list):
            messages = []
        resolved = {}
        for message in reversed(messages):
            if not isinstance(message, dict):
                continue
            if str(message.get("role") or "").strip().lower() != "user":
                continue
            content = str(message.get("content") or "").strip()
            if not content:
                continue
            contract = self.parse_video_copywriting_ratio_contract_from_text(
                content,
                source="previous_user_message",
            )
            if contract:
                for name, item in contract.items():
                    if name in resolved:
                        continue
                    if isinstance(item, dict):
                        item["inherited"] = True
                        resolved[name] = item
                if "increment_ratio" in resolved and "dialogue_ratio" in resolved:
                    break
        return resolved

    def resolve_video_copywriting_ratio_contract_for_chat(self, user_text, chat_context=None):
        current = self.parse_video_copywriting_ratio_contract_from_text(
            user_text,
            source="current_user_message",
        )
        inherited = self.find_video_copywriting_previous_ratio_contract(chat_context)
        if not inherited:
            return current
        resolved = dict(inherited)
        resolved.update(current)
        return resolved

    def apply_video_copywriting_ratio_contract_to_chat_context(
        self,
        user_text,
        chat_context=None,
        target_info=None,
    ):
        context = chat_context if isinstance(chat_context, dict) else {}
        ratio_contract = self.resolve_video_copywriting_ratio_contract_for_chat(
            user_text,
            chat_context=context,
        )
        if not ratio_contract:
            return {}
        context["ratio_contract"] = dict(ratio_contract)
        active_contract = context.get("active_task_contract")
        if not isinstance(active_contract, dict):
            active_contract = {}
            context["active_task_contract"] = active_contract
        active_contract["ratio_contract"] = dict(ratio_contract)
        if isinstance(target_info, dict):
            target_info["ratio_contract"] = dict(ratio_contract)
            active_contract["target_info"] = dict(target_info)
            context["target_info"] = dict(target_info)

        increment = ratio_contract.get("increment_ratio") if isinstance(ratio_contract, dict) else {}
        if isinstance(increment, dict) and increment:
            low = float(increment.get("min", 0.0) or 0.0)
            high = float(increment.get("max", low) or low)
            if abs(low - high) <= 0.0001:
                context["increment_ratio"] = low
                context.pop("increment_ratio_min", None)
                context.pop("increment_ratio_max", None)
            else:
                context["increment_ratio_min"] = low
                context["increment_ratio_max"] = high
                context.pop("increment_ratio", None)

        dialogue = ratio_contract.get("dialogue_ratio") if isinstance(ratio_contract, dict) else {}
        if isinstance(dialogue, dict) and dialogue:
            low = float(dialogue.get("min", 0.0) or 0.0)
            high = float(dialogue.get("max", low) or low)
            target = float(dialogue.get("target", (low + high) / 2.0) or 0.0)
            context["original_ratio_min"] = low
            context["original_ratio_max"] = high
            context["original_ratio"] = target
            context["original_ratio_requirement"] = {
                "source": dialogue.get("source") or "chat_contract",
                "target": target,
                "lower": low,
                "upper": high,
                "label": dialogue.get("label") or self.format_video_copywriting_ratio_contract_label(low, high),
                "raw": dialogue.get("raw") or "",
                "strict": True,
                "inherited": bool(dialogue.get("inherited")),
            }
        return ratio_contract


    def get_video_copywriting_long_target_info(self, user_text):
        info = dict(self.parse_video_copywriting_target_word_range(user_text))
        if int(info.get("target", 0) or 0) <= 0:
            info = self.parse_video_copywriting_target_word_range("长文案")
        info["min"] = max(1, int(info.get("min", 0) or 0))
        info["max"] = max(info["min"], int(info.get("max", info["min"]) or info["min"]))
        info["target"] = max(info["min"], min(info["max"], int(info.get("target", info["min"]) or info["min"])))
        return info


    def format_video_copywriting_target_word_label(self, target_info):
        target_info = target_info if isinstance(target_info, dict) else {}
        minimum = int(target_info.get("min", 0) or 0)
        maximum = int(target_info.get("max", 0) or 0)
        target = int(target_info.get("target", 0) or 0)
        if target_info.get("is_range") and minimum and maximum and minimum != maximum:
            return f"{minimum}-{maximum} 字"
        if target:
            return f"{target} 字"
        return f"{VIDEO_COPYWRITING_LONG_SCRIPT_DEFAULT_TARGET_CHARS} 字"

    def count_video_copywriting_script_chars(self, text):
        return count_video_copywriting_script_chars_without_dialogue_role_labels(text)

    def count_video_copywriting_visible_script_chars(self, text):
        return count_video_copywriting_visible_script_chars(text)

    def count_video_copywriting_content_chars(self, text):
        return count_video_copywriting_content_chars(text)

    def get_video_copywriting_generation_target_info(self, user_text):
        info = self.get_video_copywriting_long_target_info(user_text)
        return info
