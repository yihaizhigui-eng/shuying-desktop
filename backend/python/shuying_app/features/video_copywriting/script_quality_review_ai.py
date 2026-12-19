# -*- coding: utf-8 -*-
"""Deterministic and optional AI review for video-recognition script delivery."""

from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path

from shuying_app.features.copywriting_increment_contract import (
    build_increment_audit_contract,
    build_increment_counting_contract,
)
from shuying_app.features.copywriting_increment_taxonomy import (
    validate_increment_coverage_evidence,
)
from shuying_app.features.video_copywriting.agent_quality_gate import (
    VideoCopywritingAgentQualityGateMixin,
)
from shuying_app.features.ai_metrics import merge_script_metrics
from shuying_app.features.video_copywriting.generation_targets import (
    split_video_copywriting_dialogue_role_line,
    video_copywriting_requires_dialogue_output_format,
)
from shuying_app.features.video_copywriting.generation_prompt_messages import (
    build_video_copywriting_evidence_conflict_verification_block,
    sanitize_video_copywriting_writing_evidence_presentation,
)
from shuying_app.features.video_copywriting.fact_source_mapping import (
    validate_video_copywriting_fact_sources,
)
from shuying_app.features.video_copywriting.humanization_review import (
    VideoCopywritingHumanizationReviewMixin,
)
from shuying_app.services.story_evidence_policy import (
    format_story_research_enrichment_prompt_block,
)

_deps = {}


_FORMAL_REVIEW_SCORE_FIELDS = (
    "overall_score",
    "story_complete_score",
    "style_match_score",
    "opening_score",
    "ending_score",
    "dialogue_score",
    "increment_score",
)


def _normalize_formal_ten_point_score(value):
    try:
        score = float(value)
    except (TypeError, ValueError):
        return 0
    if score > 10 and score <= 100:
        score = score / 10
    score = max(0.0, min(10.0, score))
    if abs(score - round(score)) < 0.0001:
        return int(round(score))
    return round(score, 1)


_COMMERCIAL_STYLE_EXPLICIT_REQUEST_RE = re.compile(
    r"(钩子|黄金三秒|冷开场|爆款|网感|高能|强悬念|悬念感|短视频|开头抓|开场抓|"
    r"风格|口吻|语气|人设|口癖|台前幕后|影评|幽默|搞笑|唯美|严肃|深度解析)"
)
_COMMERCIAL_STYLE_SOFT_PREF_RE = re.compile(
    r"(钩子|黄金三秒|冷开场|爆款|网感|强悬念|悬念感|短视频|短平快|开头抓|开场抓|"
    r"抓手感|情绪起伏|情绪渲染|不够抓人|高光)"
)
_COMMERCIAL_STYLE_HARD_ROOT_RE = re.compile(
    r"(事实错误|假对白|伪造对白|编造|人物混淆|张冠李戴|范围内结果没写完|故事范围|"
    r"结局错误|主线断裂|剧情断裂|逻辑崩塌|前后矛盾|重大矛盾|因果错误|没有交代|未交代|遗漏|"
    r"后台说明|过程话|时间码|桶编号|识别资料摘要|资料摘要|拉片清单|百科概述|流水账|"
    r"书面剧情概述|书面剧情梗概|书面化剧情概述|剧情资料摘要|"
    r"不适合(?:直接)?配音|无法配音|不可配音|音画同步感极弱)"
)
_SHORT_VIDEO_STYLE_EXPLICIT_REQUEST_RE = re.compile(
    r"(短视频|爆款|短平快|短句|固定短句|一行一段|逐句分行|按句分行|明快节奏)"
)
_SHORT_VIDEO_STYLE_PREFERENCE_RE = re.compile(
    r"(短视频|爆款|短平快|固定短句|机械短句|短句节奏|逐句分行|按句分行|"
    r"一行一段|明快节奏|节奏明快)"
)
_DIALOGUE_REVIEW_SUBJECT_RE = re.compile(
    r"(对白|台词|原声(?:对白|台词)?|原片(?:对白|台词|原声)|直接对话|引用原声)"
)
_DIALOGUE_REVIEW_PENALTY_RE = re.compile(
    r"(无|没有|未|缺|少|低|不足|偏低|过少|未达|不达标|占比|比例|引用|保留|再现|"
    r"插入|加入|增加|增强|补充|建议|应当|应该|需要|需|扣分|减分|不合格|不通过)"
)
_DIALOGUE_FACT_ERROR_RE = re.compile(
    r"(假对白|伪造对白|虚构对白|捏造对白|编造.{0,12}(?:对白|台词)|"
    r"(?:对白|台词).{0,12}(?:编造|捏造|虚构|与证据冲突|不符合证据|事实错误))"
)
_UNREQUESTED_INCREMENT_PREFERENCE_RE = re.compile(
    r"(增量类型|类型覆盖|四种不同类型|4\s*种不同类型|作者个人感悟|个人感悟|author_personal_insight|"
    r"character_psychology|plot_interpretation|character_motive|dialogue_analysis)"
)


def _is_unrequested_commercial_style_preference_issue(issue, user_text=""):
    text = str(issue or "").strip()
    if not text:
        return False
    if _COMMERCIAL_STYLE_EXPLICIT_REQUEST_RE.search(str(user_text or "")):
        return False
    if _COMMERCIAL_STYLE_HARD_ROOT_RE.search(text):
        return False
    if _COMMERCIAL_STYLE_SOFT_PREF_RE.search(text):
        return True
    return bool(
        re.search(r"(书面剧情概述|书面化|剧情概述|平铺直叙|不像可售卖)", text)
        and re.search(r"(网感|悬念感|情绪起伏|情绪渲染|爆款|短视频|抓手感|口播感)", text)
    )


def _is_unrequested_short_video_style_issue(issue, user_text=""):
    text = str(issue or "").strip()
    if not text or _SHORT_VIDEO_STYLE_EXPLICIT_REQUEST_RE.search(str(user_text or "")):
        return False
    if _COMMERCIAL_STYLE_HARD_ROOT_RE.search(text):
        return False
    return bool(_SHORT_VIDEO_STYLE_PREFERENCE_RE.search(text))


def _is_unrequested_dialogue_review_clause(value):
    text = str(value or "").strip()
    if not text or not _DIALOGUE_REVIEW_SUBJECT_RE.search(text):
        return False
    if _DIALOGUE_FACT_ERROR_RE.search(text):
        return False
    return bool(_DIALOGUE_REVIEW_PENALTY_RE.search(text))


def _remove_unrequested_dialogue_review_content(value):
    text = str(value or "").strip()
    if not text:
        return ""
    if _DIALOGUE_FACT_ERROR_RE.search(text):
        return text
    return "" if _is_unrequested_dialogue_review_clause(text) else text


_INCOMPLETE_SCRIPT_TAIL_RE = re.compile(
    r"(?:没有|还没|尚未|不会|不能|不是|不敢|不肯|刚要|正在|准备|打算|试图|开始|继续|"
    r"突然|终于|直接|立刻|马上|因为|但是|可是|然而|却|而|于是|结果|直到|等到|如果|为了|随着|同时|"
    r"这时|就在|当|把|被|让|向|对|从|在|给|跟|和|用|拿|将|朝|往|到|比|连|为|替|像|而是|就是|只是|"
    r"还有|甚至|已经|才|又|再|更|最|也|都|就|并|仍|依然|必须|需要|想要|表示|告诉|发现|看见|意识到|明白)$"
)

_MODEL_META_TAIL_STRONG_PHRASES = (
    "请选择生成文案",
    "请配音",
    "电影解说成稿",
    "电影解说稿到此",
    "最终成稿如下",
    "下面是成稿",
    "以上就是本次文案",
    "故事停在这里",
    "电影结束了吗",
)
_MODEL_META_TAIL_WEAK_PHRASES = (
    "谢谢",
    "辛苦了",
    "好的",
    "请继续",
    "完成",
    "结束",
)
_PROMPT_INSTRUCTION_LEAK_PHRASES = (
    "［角色名］台词 格式",
    "[角色名]台词 格式",
    "不得输出额外说明",
    "现在写成完整口播文案",
    "不要列大纲",
    "不要写片名外资料",
    "不要出现时间码",
    "不要出现证据字样",
    "不要输出计数说明",
    "不要输出服务话术",
    "只输出正文",
    "文案要紧凑",
    "6000字左右",
    "2000字左右",
    "注意终段要写清",
    "不要把终段压成一句话",
    "不要编造",
)

_IRRELEVANT_PLATFORM_CODA_PHRASES = (
    "炒作扰乱网络秩序",
    "扰乱网络秩序",
    "被依法关闭",
    "妈妈我爱你",
)


def _video_recognition_script_meta_tail_issue(script):
    current = str(script or "").strip()
    if not current:
        return ""
    compact = re.sub(r"\s+", "", current)
    if not compact:
        return ""
    tail = compact[-180:]
    for phrase in _MODEL_META_TAIL_STRONG_PHRASES:
        if phrase in tail:
            return f"正文混入模型服务/后台话术尾巴：{phrase}"
    weak_hits = [phrase for phrase in _MODEL_META_TAIL_WEAK_PHRASES if phrase in tail]
    if len(weak_hits) >= 3 and re.search(r"(?:谢谢|辛苦了|好的|请继续|完成|结束)[。.!！?？、，,；;：:]*$", tail):
        return "正文混入模型服务/后台话术尾巴：" + "、".join(weak_hits[:4])
    return ""


def _video_recognition_script_instruction_leak_issue(script):
    current = str(script or "").strip()
    if not current:
        return ""
    compact = re.sub(r"\s+", "", current)
    if not compact:
        return ""
    tail = compact[-1400:]
    for phrase in _PROMPT_INSTRUCTION_LEAK_PHRASES:
        phrase_compact = re.sub(r"\s+", "", phrase)
        if phrase_compact and phrase_compact in tail:
            return f"正文混入提示词/格式规则：{phrase}"
    return ""


def _video_recognition_script_irrelevant_coda_issue(script):
    current = str(script or "").strip()
    if not current:
        return ""
    compact = re.sub(r"\s+", "", current)
    if not compact:
        return ""
    tail = compact[-1400:]
    hits = [phrase for phrase in _IRRELEVANT_PLATFORM_CODA_PHRASES if phrase in tail]
    if hits:
        return "正文尾部混入无关平台/模型污染话术：" + "、".join(hits[:3])
    return ""


def _video_recognition_script_repeated_glyph_tail_issue(script):
    current = str(script or "").strip()
    if not current:
        return ""
    compact = re.sub(r"\s+", "", current)
    if not compact:
        return ""
    tail = compact[-1800:]
    match = re.search(r"([^\u4e00-\u9fffA-Za-z0-9])\1{23,}$", tail)
    if not match:
        return ""
    glyph = match.group(1)
    count = len(match.group(0))
    codepoint = f"U+{ord(glyph):04X}"
    return f"正文混入重复乱码/填充字符：{codepoint} x{count}"


_VIDEO_RECOGNITION_RTL_CONTAMINATION_RE = re.compile(
    r"[\u0590-\u05ff\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff]"
)


def _video_recognition_script_rtl_contamination_issue(script):
    current = str(script or "").strip()
    if not current:
        return ""
    matches = _VIDEO_RECOGNITION_RTL_CONTAMINATION_RE.findall(current[-1800:])
    if not matches:
        return ""
    codepoints = []
    for glyph in matches:
        codepoint = f"U+{ord(glyph):04X}"
        if codepoint not in codepoints:
            codepoints.append(codepoint)
        if len(codepoints) >= 6:
            break
    return "正文尾部混入阿拉伯/希伯来 RTL 异常字符：" + " ".join(codepoints)


_VIDEO_RECOGNITION_SCRIPT_PADDING_CODA_RE = re.compile(
    r"(?:故事到这里(?:暂时)?落下|"
    r"故事到这里收住|"
    r"(?:真正)?(?:残酷的)?[^。！？!?]{0,18}(?:之路|故事|危险|牌桌)[^。！？!?]{0,18}才刚刚开始|"
    r"此后谁再想|"
    r"通向更大的危险|"
    r"牌桌下面[^。！？!?]{0,24}(?:火药|危险)|"
    r"未来还会|"
    r"接下来[^。！？!?]{0,24}(?:更大|更多|真正)|"
    r"不再求谁给她一条路|"
    r"开始让别人替她让路|"
    r"从逃亡到掌权|"
    r"迈阿密[^。！？!?]{0,24}让路)"
)


_VIDEO_RECOGNITION_HAN_RE = re.compile(r"[\u4e00-\u9fff]")
_VIDEO_RECOGNITION_SENTENCE_END_RE = re.compile(r"[。！？!?]+[”’\"]?")
_VIDEO_RECOGNITION_SINGLE_PARAGRAPH_REQUEST_RE = re.compile(
    r"(?:不要换行|不需要换行|别换行|单段输出|一段话输出|只要一段)"
)
_VIDEO_RECOGNITION_TAIL_ABSTRACT_CLOSE_PHRASES = (
    "到这里",
    "从这一刻开始",
    "这一晚过后",
    "终于有了她的位置",
    "属于自己的生意",
    "属于自己的位置",
    "没人还能把她当成",
    "不是谁的马子",
    "不是谁的妻子",
    "她是格丽塞尔达布兰科",
    "开局抢出来",
    "接下来每一步",
    "所有看不起她的人",
)
_VIDEO_RECOGNITION_TAIL_REPEAT_TERMS = (
    "清理",
    "清干净",
    "谈",
    "谈话",
    "残局",
    "现场",
    "迈阿密",
    "格丽塞尔达",
    "达里奥",
    "规则",
    "规矩",
    "命令",
    "生意",
    "位置",
    "开局",
)
_VIDEO_RECOGNITION_TAIL_LOOP_ACTION_TERMS = (
    "清理",
    "清干净",
    "谈",
    "谈话",
    "残局",
    "现场",
)
_VIDEO_RECOGNITION_TAIL_LOOP_STATUS_TERMS = (
    "迈阿密",
    "规则",
    "规矩",
    "命令",
    "生意",
    "位置",
    "开局",
)
_VIDEO_RECOGNITION_REPEATABLE_TAIL_SENTENCE_RE = re.compile(r"[。！？!?；;]+")


def _video_recognition_han_len(text):
    return len(_VIDEO_RECOGNITION_HAN_RE.findall(str(text or "")))


def _video_recognition_dialogue_match_norm(text):
    text = re.sub(r"^\s*\[[^\]\n]{1,40}\]\s*", "", str(text or ""))
    text = re.sub(r"^\s*(?:字幕|声音|字幕/声音|台词|对白|说话人/身份|说话人|身份)\s*[:：]\s*", "", text)
    text = re.sub(r"[^\w\u4e00-\u9fff]", "", text)
    return text.lower()


def _video_recognition_clean_dialogue_role(role):
    role = str(role or "").strip()
    role = re.sub(r"^(?:说话人|身份|发声者)\s*[:：]\s*", "", role)
    role = re.sub(r"(?:台词|对白)$", "", role)
    role = role.strip("[]【】()（）:：；;，,。.!！?？\"'“”‘’ ")
    role = re.sub(r"\s+", "", role)
    return role


def _video_recognition_is_specific_dialogue_role(role):
    role = _video_recognition_clean_dialogue_role(role)
    if not role:
        return False
    if role in {"未确认", "无法确认", "未知", "不确定"}:
        return False
    if len(role) > 16:
        return False
    return not bool(
        re.fullmatch(
            r"(?:男人|女人|男子|女子|男主|女主|警察|警员|手下|小弟|毒贩|记者|医生|服务员|司机|路人)",
            role,
        )
    )


def _video_recognition_iter_bracket_dialogue_candidates(line):
    current = str(line or "")
    matches = list(re.finditer(r"\[([^\]\n]{1,40})\]\s*([^\[\]\n\r]*)", current))
    for match in matches:
        role = _video_recognition_clean_dialogue_role(match.group(1))
        body_text = str(match.group(2) or "")
        body_text = re.split(r"\s+\|\s+", body_text, maxsplit=1)[0]
        for chunk in re.split(r"(?:/|／|\n|\\n|\|)+", body_text):
            body = str(chunk or "").strip()
            if body:
                yield role, body


def _video_recognition_iter_plain_dialogue_candidates(line):
    for chunk in re.split(r"(?:/|／|\n|\\n|\|)+", str(line or "")):
        body = str(chunk or "").strip()
        if body:
            yield "", body


def _video_recognition_script_oral_line_density_issue(script, user_text=""):
    if _VIDEO_RECOGNITION_SINGLE_PARAGRAPH_REQUEST_RE.search(str(user_text or "")):
        return ""
    current = str(script or "").strip()
    if not current:
        return ""
    lines = [line.strip() for line in current.splitlines() if line.strip()]
    total_han = _video_recognition_han_len(current)
    if total_han < 1500 or len(lines) < 2:
        return ""
    line_lengths = [_video_recognition_han_len(line) for line in lines]
    if not line_lengths:
        return ""
    avg_line_han = total_han / max(len(lines), 1)
    long_lines = [line for line, length in zip(lines, line_lengths) if length >= 90]
    multi_sentence_long_lines = [
        line
        for line, length in zip(lines, line_lengths)
        if length >= 90 and len(_VIDEO_RECOGNITION_SENTENCE_END_RE.findall(line)) >= 3
    ]
    expected_min_lines = max(24, min(96, int(total_han / 70)))
    long_ratio = len(long_lines) / max(len(lines), 1)
    if (
        len(lines) < expected_min_lines
        and (avg_line_han >= 72 or long_ratio >= 0.35)
        and len(multi_sentence_long_lines) >= max(3, len(lines) // 5)
    ):
        return (
            "正文口播句群过密："
            f"{total_han} 字仅 {len(lines)} 行，平均每行约 {avg_line_han:.0f} 字，"
            f"检测到 {len(multi_sentence_long_lines)} 行同时承载多句长场面"
        )
    return ""


def _video_recognition_script_repetitive_abstract_tail_issue(script):
    current = str(script or "").strip()
    if not current or _video_recognition_han_len(current) < 2500:
        return ""
    tail = re.sub(r"\s+", "", current[-1000:])
    if not tail:
        return ""
    close_hits = [
        phrase for phrase in _VIDEO_RECOGNITION_TAIL_ABSTRACT_CLOSE_PHRASES if phrase in tail
    ]
    repeat_hits = [
        term for term in _VIDEO_RECOGNITION_TAIL_REPEAT_TERMS if tail.count(term) >= 3
    ]
    if len(close_hits) >= 3 or (len(close_hits) >= 2 and len(repeat_hits) >= 2):
        return "正文尾部混入重复抽象收束/主题撑篇幅"
    return ""


def _video_recognition_script_tail_term_cluster_loop_issue(script):
    current = str(script or "").strip()
    if not current or _video_recognition_han_len(current) < 2500:
        return ""
    tail = re.sub(r"\s+", "", current[-1800:])
    if not tail:
        return ""
    sentence_count = len(_VIDEO_RECOGNITION_SENTENCE_END_RE.findall(tail))
    if sentence_count < 8:
        return ""
    term_counts = {
        term: tail.count(term)
        for term in (*_VIDEO_RECOGNITION_TAIL_LOOP_ACTION_TERMS, *_VIDEO_RECOGNITION_TAIL_LOOP_STATUS_TERMS)
    }
    repeated_action_terms = [
        term for term in _VIDEO_RECOGNITION_TAIL_LOOP_ACTION_TERMS if term_counts.get(term, 0) >= 3
    ]
    repeated_status_terms = [
        term for term in _VIDEO_RECOGNITION_TAIL_LOOP_STATUS_TERMS if term_counts.get(term, 0) >= 2
    ]
    repeated_terms = [*repeated_action_terms, *repeated_status_terms]
    weighted_total = sum(
        min(count, 8)
        for term, count in term_counts.items()
        if (
            (term in _VIDEO_RECOGNITION_TAIL_LOOP_ACTION_TERMS and count >= 3)
            or (term in _VIDEO_RECOGNITION_TAIL_LOOP_STATUS_TERMS and count >= 2)
        )
    )
    if (
        len(repeated_terms) >= 4
        and repeated_action_terms
        and repeated_status_terms
        and weighted_total >= 16
    ):
        return "正文尾部围绕少数动作/状态词循环撑篇幅：" + "、".join(repeated_terms[:6])
    return ""


def _video_recognition_script_repeated_sentence_tail_issue(script):
    current = str(script or "").strip()
    if not current or _video_recognition_han_len(current) < 1200:
        return ""
    tail = re.sub(r"\s+", "", current[-2200:])
    if not tail:
        return ""
    pieces = [
        re.sub(r"[，,、：:“”\"'‘’（）()《》【】\[\]\s]+", "", piece).strip()
        for piece in _VIDEO_RECOGNITION_REPEATABLE_TAIL_SENTENCE_RE.split(tail)
    ]
    counts = {}
    order = []
    for piece in pieces:
        if _video_recognition_han_len(piece) < 16:
            continue
        if piece not in counts:
            order.append(piece)
            counts[piece] = 0
        counts[piece] += 1
    repeated = [
        piece
        for piece in order
        if counts.get(piece, 0) >= 3
    ]
    if repeated:
        sample = repeated[0][:36]
        return f"正文尾部重复同一句/同一结论撑篇幅：{sample}"

    # Some providers truncate after repeating one long clause without final
    # punctuation. Detect rolling phrase loops in the tail as well.
    compact_tail = re.sub(r"[，,。！？!?；;、：:“”\"'‘’（）()《》【】\[\]\s]+", "", tail)
    for size in (28, 24, 20, 16):
        if len(compact_tail) < size * 3:
            continue
        seen = {}
        for index in range(0, max(0, len(compact_tail) - size + 1), max(1, size // 2)):
            chunk = compact_tail[index : index + size]
            if _video_recognition_han_len(chunk) < size - 2:
                continue
            seen[chunk] = seen.get(chunk, 0) + 1
            if seen[chunk] >= 3:
                return f"正文尾部重复同一片段撑篇幅：{chunk[:36]}"
    return ""


def _video_recognition_script_padding_coda_issue(script):
    current = str(script or "").strip()
    if not current:
        return ""
    tail = re.sub(r"\s+", "", current[-900:])
    if _VIDEO_RECOGNITION_SCRIPT_PADDING_CODA_RE.search(tail):
        return "正文尾部混入未来预告/主题撑篇幅"
    return ""


def _video_recognition_script_tail_issue(script):
    current = str(script or "").strip()
    if not current:
        return ""
    compact = re.sub(r"\s+", "", current)
    if not compact:
        return ""
    bracket_pairs = (("“", "”"), ("‘", "’"), ("《", "》"), ("（", "）"), ("(", ")"))
    for opening, closing in bracket_pairs:
        if compact.count(opening) > compact.count(closing):
            return "正文疑似断尾：末尾存在未闭合引号或括号"
    tail_base = compact.rstrip("。！？!?；;…，,、：:）》」』】”’\"'")
    if not tail_base:
        return ""
    if _INCOMPLETE_SCRIPT_TAIL_RE.search(tail_base):
        return f"正文疑似断尾：末尾停在未完成短语“{tail_base[-18:]}”"
    return ""


def configure_video_recognition_script_quality_review_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video recognition script quality review dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoRecognitionScriptQualityReviewMixin(
    VideoCopywritingHumanizationReviewMixin,
    VideoCopywritingAgentQualityGateMixin,
):
    def normalize_video_recognition_dialogue_match_text(self, text):
        normalizer = getattr(self, "normalize_video_copywriting_dialogue_match_text", None)
        if callable(normalizer):
            try:
                return str(normalizer(text) or "")
            except Exception:
                pass
        return _video_recognition_dialogue_match_norm(text)

    def clean_video_recognition_dialogue_role(self, role):
        cleaner = getattr(self, "clean_video_copywriting_speaker_hint", None)
        if callable(cleaner):
            try:
                cleaned = str(cleaner(role) or "").strip()
            except Exception:
                cleaned = ""
            if cleaned:
                return cleaned
        return _video_recognition_clean_dialogue_role(role)

    def is_video_recognition_specific_dialogue_role(self, role):
        role = self.clean_video_recognition_dialogue_role(role)
        if not _video_recognition_is_specific_dialogue_role(role):
            return False
        invalid_checker = getattr(self, "is_video_copywriting_invalid_dialogue_role", None)
        if callable(invalid_checker):
            try:
                if invalid_checker(role):
                    return False
            except Exception:
                pass
        return True

    def get_video_recognition_dialogue_validation_source_texts(self, chat_context=None):
        context = chat_context if isinstance(chat_context, dict) else {}
        source_keys = (
            "writing_evidence_reference",
            "recognized_text",
            "video_content_reference",
            "full_writing_evidence",
            "source_evidence_text",
            "raw_video_bucket_timeline_text",
            "raw_video_bucket_timeline",
            "final_story_track_timeline",
            "writing_event_track_timeline",
        )
        sources = []
        seen = set()

        def add_text(source_name, text):
            current = str(text or "")
            if not current.strip():
                return
            key = (source_name, len(current), current[:200], current[-200:])
            if key in seen:
                return
            seen.add(key)
            sources.append((source_name, current))

        for key in source_keys:
            add_text(key, context.get(key))

        evidence_dir_value = (
            context.get("project_evidence_path")
            or context.get("project_manifest_path")
            or context.get("project_manifest")
            or getattr(self, "video_copywriting_project_evidence_path", "")
            or ""
        )
        evidence_dir = None
        if evidence_dir_value:
            resolver = getattr(self, "resolve_video_copywriting_project_evidence_dir", None)
            if callable(resolver):
                try:
                    evidence_dir = resolver(evidence_dir_value)
                except Exception:
                    evidence_dir = None
            if evidence_dir is None:
                try:
                    evidence_dir = Path(evidence_dir_value)
                    if evidence_dir.is_file():
                        evidence_dir = evidence_dir.parent
                except Exception:
                    evidence_dir = None
        for filename in (
            "raw_video_bucket_timeline.txt",
            "final_story_track_timeline.txt",
            "writing_event_track_timeline.txt",
        ):
            try:
                if not evidence_dir:
                    continue
                path = Path(evidence_dir) / filename
                if not path.exists():
                    continue
                add_text(filename, path.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
        return sources

    def find_video_recognition_context_dialogue_evidence_match(self, body, role="", chat_context=None):
        target_norm = self.normalize_video_recognition_dialogue_match_text(body)
        if len(target_norm) < 4:
            return None
        target_role = self.clean_video_recognition_dialogue_role(role)
        target_role_specific = self.is_video_recognition_specific_dialogue_role(target_role)
        for source_name, source_text in self.get_video_recognition_dialogue_validation_source_texts(chat_context):
            for line_number, raw_line in enumerate(str(source_text or "").splitlines(), start=1):
                line = str(raw_line or "").strip()
                if not line:
                    continue
                bracket_candidates = list(_video_recognition_iter_bracket_dialogue_candidates(line))
                if bracket_candidates:
                    for source_role, source_body in bracket_candidates:
                        source_norm = self.normalize_video_recognition_dialogue_match_text(source_body)
                        if source_norm != target_norm:
                            continue
                        source_role = self.clean_video_recognition_dialogue_role(source_role)
                        source_role_specific = self.is_video_recognition_specific_dialogue_role(source_role)
                        if target_role_specific and source_role_specific and source_role != target_role:
                            continue
                        return {
                            "source": source_name,
                            "line_number": line_number,
                            "role": source_role,
                            "dialogue": source_body,
                            "norm": source_norm,
                        }
                    continue
                for source_role, source_body in _video_recognition_iter_plain_dialogue_candidates(line):
                    source_norm = self.normalize_video_recognition_dialogue_match_text(source_body)
                    if source_norm != target_norm:
                        continue
                    return {
                        "source": source_name,
                        "line_number": line_number,
                        "role": source_role,
                        "dialogue": source_body,
                        "norm": source_norm,
                    }
        return None

    def build_video_recognition_increment_line_catalog(self, script):
        """Number only normal narration lines eligible for V2 increments."""

        catalog = []
        for raw_line in str(script or "").splitlines():
            line = str(raw_line or "").strip()
            if not line:
                continue
            try:
                is_dialogue = bool(self.is_video_copywriting_dialogue_line(line))
            except Exception:
                is_dialogue = bool(split_video_copywriting_dialogue_role_line(line))
            if is_dialogue:
                continue
            catalog.append({"id": f"L{len(catalog) + 1}", "line": line})
        return catalog

    def get_video_recognition_script_quality_review_stats(self, script, user_text="", target_info=None, chat_context=None):
        current = str(script or "")
        lines = [str(line or "").strip() for line in current.splitlines() if str(line or "").strip()]
        try:
            script_chars = int(
                self.count_video_copywriting_script_chars_by_generation_rules(
                    current,
                    user_text=user_text,
                    target_info=target_info,
                )
                or 0
            )
        except Exception:
            try:
                script_chars = int(self.count_video_copywriting_script_chars(current) or 0)
            except Exception:
                script_chars = len(re.sub(r"\s+", "", current))
        line_han_lengths = [_video_recognition_han_len(line) for line in lines]
        long_line_count = sum(1 for length in line_han_lengths if length >= 90)
        multi_sentence_long_line_count = sum(
            1
            for line, length in zip(lines, line_han_lengths)
            if length >= 90 and len(_VIDEO_RECOGNITION_SENTENCE_END_RE.findall(line)) >= 3
        )

        non_dialogue_label_re = re.compile(
            r"增量|逻辑|动机|伏笔|镜头|导演|人物心理|剧情|影评|观后感|金句|感悟|升华|互动|转折|铺垫|悬念|反转"
        )
        dialogue_items = []
        for line in lines:
            dialogue_split = split_video_copywriting_dialogue_role_line(line)
            label = str(dialogue_split[0] or "").strip() if dialogue_split else ""
            if label and non_dialogue_label_re.search(label):
                continue
            is_dialogue = False
            if hasattr(self, "is_video_copywriting_dialogue_line"):
                try:
                    is_dialogue = bool(self.is_video_copywriting_dialogue_line(line))
                except Exception:
                    is_dialogue = False
            if not is_dialogue:
                is_dialogue = bool(dialogue_split)
            if not is_dialogue:
                continue
            body = str(dialogue_split[1] or "").strip() if dialogue_split else line
            dialogue_items.append((label, body, line))

        dialogue_matched_count = None
        dialogue_unmatched_count = None
        dialogue_unmatched_sample = []
        context = chat_context if isinstance(chat_context, dict) else {}
        dialogue_evidence = []
        if hasattr(self, "get_video_copywriting_dialogue_evidence"):
            try:
                dialogue_evidence = self.get_video_copywriting_dialogue_evidence(context, max_items=1000)
            except Exception:
                dialogue_evidence = []
        if not dialogue_evidence:
            dialogue_evidence = context.get("dialogue_evidence") or []
        context_dialogue_sources = self.get_video_recognition_dialogue_validation_source_texts(context)
        if dialogue_items and (
            (dialogue_evidence and hasattr(self, "find_video_copywriting_complete_dialogue_evidence_match"))
            or context_dialogue_sources
        ):
            dialogue_matched_count = 0
            dialogue_unmatched_count = 0
            for role, body, line in dialogue_items:
                evidence_match = None
                try:
                    if dialogue_evidence and hasattr(self, "find_video_copywriting_complete_dialogue_evidence_match"):
                        evidence_match = self.find_video_copywriting_complete_dialogue_evidence_match(
                            body,
                            dialogue_evidence,
                            role=role,
                        )
                except Exception:
                    evidence_match = None
                if not evidence_match:
                    try:
                        evidence_match = self.find_video_recognition_context_dialogue_evidence_match(
                            body,
                            role=role,
                            chat_context=context,
                        )
                    except Exception:
                        evidence_match = None
                if evidence_match:
                    dialogue_matched_count += 1
                else:
                    dialogue_unmatched_count += 1
                    if len(dialogue_unmatched_sample) < 5:
                        dialogue_unmatched_sample.append(line[:120])

        return {
            "script_chars": script_chars,
            "raw_nonspace_chars": len(re.sub(r"\s+", "", current)),
            "line_count": len(lines),
            "avg_han_per_line": round(script_chars / max(len(lines), 1), 1) if lines else 0,
            "long_line_count": long_line_count,
            "multi_sentence_long_line_count": multi_sentence_long_line_count,
            "dialogue_line_count": len(dialogue_items),
            "dialogue_matched_count": dialogue_matched_count,
            "dialogue_unmatched_count": dialogue_unmatched_count,
            "dialogue_unmatched_sample": dialogue_unmatched_sample,
        }

    def is_video_recognition_script_quality_review_ai_enabled(self, chat_context=None):
        context = chat_context if isinstance(chat_context, dict) else {}
        if context.get("disable_video_recognition_script_quality_review_ai") is True:
            return False
        if context.get("enable_video_recognition_script_quality_review_ai") is True:
            return True
        return str(
            os.environ.get("SHUYING_VIDEO_RECOGNITION_SCRIPT_QUALITY_REVIEW_AI")
            or ""
        ).strip().lower() in {"1", "true", "yes", "on"}

    def build_video_recognition_script_local_deterministic_review(
        self,
        script,
        *,
        user_text="",
        target_info=None,
        chat_context=None,
    ):
        current = str(script or "").strip()
        context = chat_context if isinstance(chat_context, dict) else {}
        resolved_target = dict(context.get("target_info") or {}) if isinstance(context.get("target_info"), dict) else {}
        if isinstance(target_info, dict):
            resolved_target.update(target_info)
        stats = self.get_video_recognition_script_quality_review_stats(
            current,
            user_text=user_text,
            target_info=resolved_target,
            chat_context=context,
        )
        issues = []
        quality_issues = []
        if not current:
            issues.append("正文为空")
        else:
            tail_issue = _video_recognition_script_tail_issue(current)
            if tail_issue:
                issues.append(tail_issue)
            meta_tail_issue = _video_recognition_script_meta_tail_issue(current)
            if meta_tail_issue:
                issues.append(meta_tail_issue)
            instruction_leak_issue = _video_recognition_script_instruction_leak_issue(current)
            if instruction_leak_issue:
                issues.append(instruction_leak_issue)
            irrelevant_coda_issue = _video_recognition_script_irrelevant_coda_issue(current)
            if irrelevant_coda_issue:
                issues.append(irrelevant_coda_issue)
            repeated_glyph_tail_issue = _video_recognition_script_repeated_glyph_tail_issue(current)
            if repeated_glyph_tail_issue:
                issues.append(repeated_glyph_tail_issue)
            rtl_contamination_issue = _video_recognition_script_rtl_contamination_issue(current)
            if rtl_contamination_issue:
                issues.append(rtl_contamination_issue)
            padding_coda_issue = _video_recognition_script_padding_coda_issue(current)
            if padding_coda_issue:
                issues.append(padding_coda_issue)
            repeated_sentence_tail_issue = _video_recognition_script_repeated_sentence_tail_issue(current)
            if repeated_sentence_tail_issue:
                issues.append(repeated_sentence_tail_issue)
            tail_term_cluster_loop_issue = _video_recognition_script_tail_term_cluster_loop_issue(current)
            if tail_term_cluster_loop_issue:
                issues.append(tail_term_cluster_loop_issue)
            repetitive_tail_issue = _video_recognition_script_repetitive_abstract_tail_issue(current)
            if repetitive_tail_issue:
                issues.append(repetitive_tail_issue)
            oral_line_density_issue = _video_recognition_script_oral_line_density_issue(
                current,
                user_text=user_text,
            )
            if oral_line_density_issue:
                quality_issues.append(oral_line_density_issue)
        if hasattr(self, "find_video_copywriting_timecode_evidence_leak_lines"):
            try:
                timecode_leaks = self.find_video_copywriting_timecode_evidence_leak_lines(current)
            except Exception:
                timecode_leaks = []
            if timecode_leaks:
                issues.append(
                    "正文混入时间码/证据行："
                    + "；".join(str(item or "").strip() for item in timecode_leaks[:3] if str(item or "").strip())
                )

        if resolved_target.get("explicit"):
            try:
                minimum = int(resolved_target.get("min", 0) or 0)
                maximum = int(resolved_target.get("max", 0) or 0)
                chars = int(stats.get("script_chars") or 0)
            except (TypeError, ValueError):
                minimum = maximum = chars = 0
            if minimum and maximum and not minimum <= chars <= maximum:
                quality_issues.append(
                    f"字数参考偏差（仅透明统计）：实际 {chars} 字，参考范围 {minimum}-{maximum} 字；不影响交付"
                )

        dialogue_requested = self.is_video_recognition_dialogue_audit_required(
            user_text=user_text,
            target_info=resolved_target,
            chat_context=context,
        )
        dialogue_review_applicable = bool(
            dialogue_requested or int(stats.get("dialogue_line_count") or 0) > 0
        )
        if dialogue_review_applicable and stats.get("dialogue_unmatched_count"):
            issues.append(
                "引用对白未全部命中证据："
                f"未匹配 {stats.get('dialogue_unmatched_count')} 条"
            )

        fact_source_validation = {}
        if context.get("model_fact_sources"):
            try:
                fact_source_validation = validate_video_copywriting_fact_sources(
                    current,
                    context.get("model_fact_sources") or [],
                    context.get("project_evidence_path") or "",
                )
            except Exception as error:
                fact_source_validation = {"ok": False, "error": str(error)[:180]}
            context["model_fact_source_validation"] = fact_source_validation
            if not fact_source_validation.get("ok"):
                issues.append(
                    "事实来源映射未通过："
                    f"有效 {fact_source_validation.get('valid_mapping_count', 0)}/"
                    f"{fact_source_validation.get('submitted_mapping_count', 0)}，"
                    f"无效 {fact_source_validation.get('invalid_mapping_count', 0)}"
                )

        passed = not issues
        level = "pass" if passed and not quality_issues else ("warning" if passed else "fail")
        return {
            "ok": passed,
            "pass": passed,
            "level": level,
            "score": 100 if level == "pass" else (85 if passed else 0),
            "commercial_oral_fit": None,
            "learning_library_fit": None,
            "story_flow_fit": None,
            "opening_hook_fit": None,
            "blocking_issues": issues,
            "quality_issues": quality_issues,
            "suggestions": [],
            "strengths": ["本地确定性检查通过"] if passed else [],
            "reason": (
                "本地确定性检查通过"
                if level == "pass"
                else ("；".join(quality_issues[:3]) if passed else "；".join(issues[:3]))
            ),
            "model": "local-deterministic",
            "provider_key": "",
            "source": "local_deterministic_validation",
            "metrics_review_attempt": "local_deterministic",
            "metrics": stats,
            "script_chars": stats.get("script_chars"),
            "word_count": stats.get("script_chars"),
            "effective_word_count": stats.get("script_chars"),
            "body_word_count": stats.get("script_chars"),
            "dialogue_review_applicable": dialogue_review_applicable,
            "fact_source_validation": fact_source_validation,
            "metricsAuditReadOnly": True,
            "metricsAuditCallCount": 0,
        }

    def parse_video_recognition_script_quality_review_json(self, raw):
        text = str(raw or "").strip()
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            return {}
        try:
            data = json.loads(match.group(0))
        except (TypeError, ValueError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def is_video_recognition_increment_audit_required(
        self,
        user_text="",
        target_info=None,
        chat_context=None,
    ):
        target_info = target_info if isinstance(target_info, dict) else {}
        context = chat_context if isinstance(chat_context, dict) else {}
        ratio_contract = target_info.get("ratio_contract")
        if not isinstance(ratio_contract, dict):
            ratio_contract = context.get("ratio_contract") if isinstance(context.get("ratio_contract"), dict) else {}
        increment_contract = ratio_contract.get("increment_ratio") if isinstance(ratio_contract, dict) else None
        return bool(
            re.search(r"(增量|信息占比|语义占比|深度解析|作者感悟|个人感悟)", str(user_text or ""))
            or (isinstance(increment_contract, dict) and increment_contract)
        )

    def is_video_recognition_dialogue_audit_required(
        self,
        user_text="",
        target_info=None,
        chat_context=None,
    ):
        context = dict(chat_context) if isinstance(chat_context, dict) else {}
        resolved_target = dict(context.get("target_info") or {}) if isinstance(context.get("target_info"), dict) else {}
        if isinstance(target_info, dict):
            resolved_target.update(target_info)
        if resolved_target:
            context["target_info"] = resolved_target
        return bool(video_copywriting_requires_dialogue_output_format(user_text, context))

    def normalize_video_recognition_script_quality_review(
        self,
        data,
        *,
        user_text="",
        available_line_ids=None,
        increment_audit_required=True,
        dialogue_requested=True,
        hook_required=True,
    ):
        data = data if isinstance(data, dict) else {}

        def as_list(value, limit=8):
            result = []
            for item in value or []:
                if isinstance(item, dict):
                    text = str(
                        item.get("detail")
                        or item.get("message")
                        or item.get("reason")
                        or item.get("issue")
                        or item.get("type")
                        or ""
                    ).strip()
                    issue_type = str(item.get("type") or "").strip()
                    if issue_type and text and issue_type not in text:
                        text = f"{issue_type}：{text}"
                else:
                    text = str(item or "").strip()
                if text:
                    result.append(text[:180])
            return result[:limit]

        def as_score(value):
            try:
                return max(0, min(100, int(round(float(value)))))
            except (TypeError, ValueError):
                return 0

        level = str(data.get("level") or "").strip().lower()
        if level not in {"pass", "warning", "fail"}:
            level = "warning"
        review = {
            "ok": level != "fail",
            "level": level,
            "score": as_score(data.get("score")),
            "commercial_oral_fit": as_score(data.get("commercial_oral_fit")),
            "learning_library_fit": as_score(data.get("learning_library_fit")),
            "story_flow_fit": as_score(data.get("story_flow_fit")),
            "opening_hook_fit": as_score(data.get("opening_hook_fit")),
            "blocking_issues": as_list(data.get("blocking_issues"), limit=5),
            "quality_issues": as_list(data.get("quality_issues"), limit=8),
            "suggestions": as_list(data.get("suggestions"), limit=8),
            "strengths": as_list(data.get("strengths"), limit=5),
            "reason": str(data.get("reason") or "").strip()[:260],
            "model": str(data.get("model") or "").strip()[:80],
            "raw": data,
        }
        if isinstance(data.get("pass"), bool):
            review["pass"] = data.get("pass")
        review["major_issues"] = as_list(data.get("major_issues"), limit=8)
        review["fix_advice"] = as_list(data.get("fix_advice"), limit=8)
        unrequested_dialogue_issue_removed = False
        unrequested_short_video_issues = []
        for key in ("blocking_issues", "major_issues"):
            retained = []
            for item in review.get(key) or []:
                if _is_unrequested_short_video_style_issue(item, user_text=user_text):
                    unrequested_short_video_issues.append(item)
                else:
                    retained.append(item)
            review[key] = retained
        if unrequested_short_video_issues:
            review["quality_issues"] = list(
                dict.fromkeys(
                    [
                        *list(review.get("quality_issues") or []),
                        *unrequested_short_video_issues,
                    ]
                )
            )[:8]
        if not dialogue_requested:
            for key in ("blocking_issues", "quality_issues", "suggestions", "major_issues", "fix_advice"):
                original_items = list(review.get(key) or [])
                review[key] = [
                    cleaned
                    for item in original_items
                    if (cleaned := _remove_unrequested_dialogue_review_content(item))
                ]
                if review[key] != original_items:
                    unrequested_dialogue_issue_removed = True
            original_reason = review.get("reason")
            review["reason"] = _remove_unrequested_dialogue_review_content(original_reason)[:260]
            if review["reason"] != original_reason:
                unrequested_dialogue_issue_removed = True
            review["dialogue_review_applicable"] = False
        if not hook_required:
            for key in ("blocking_issues", "quality_issues", "suggestions", "major_issues", "fix_advice"):
                review[key] = [
                    item
                    for item in review.get(key) or []
                    if (
                        not _is_unrequested_commercial_style_preference_issue(item, user_text="")
                        or _is_unrequested_short_video_style_issue(item, user_text=user_text)
                    )
                ]
        if not increment_audit_required:
            for key in ("blocking_issues", "quality_issues", "suggestions", "major_issues", "fix_advice"):
                review[key] = [
                    item
                    for item in review.get(key) or []
                    if not _UNREQUESTED_INCREMENT_PREFERENCE_RE.search(str(item or ""))
                ]
        for key in _FORMAL_REVIEW_SCORE_FIELDS:
            review[key] = _normalize_formal_ten_point_score(data.get(key))
        if not dialogue_requested:
            review.pop("dialogue_score", None)
        coverage_evidence = validate_increment_coverage_evidence(
            data.get("increment_type_coverage"),
            available_line_ids=available_line_ids,
        )
        review["increment_type_coverage"] = [
            {
                "type": str(item["type"]),
                "line_ids": list(item["line_ids"]),
                "anchor": str(item["anchor"]),
                "evidence": str(item["evidence"]),
            }
            for item in coverage_evidence.valid_records
        ]
        review["increment_type_coverage_passed"] = coverage_evidence.passed
        review["integration_naturalness_score"] = as_score(
            data.get("integration_naturalness_score")
        )
        for key in (
            "dialogue_retention_score",
            "knowledge_gain_score",
            "surprise_score",
            "expression_score",
            "emotional_resonance_score",
            "conflict_strength",
            "rhythm_density",
        ):
            review[key] = as_score(data.get(key))
        if not dialogue_requested:
            review.pop("dialogue_retention_score", None)
        dedupe_risk = str(data.get("dedupe_risk") or "").strip()
        if dedupe_risk in {"低", "中", "高"}:
            review["dedupe_risk"] = dedupe_risk
        increment_v2_issues = [
            *coverage_evidence.coverage_report.issues,
            *coverage_evidence.issues,
        ]
        if increment_audit_required and review["integration_naturalness_score"] < 75:
            increment_v2_issues.append(
                f"增量自然融入分 {review['integration_naturalness_score']} 低于 75"
            )
        if increment_audit_required and increment_v2_issues:
            review["quality_issues"] = list(
                dict.fromkeys([*review["quality_issues"], *increment_v2_issues])
            )[:8]
            if review["level"] == "pass":
                review["level"] = "warning"
        metrics = merge_script_metrics(data)
        for key in (
            "increment_ratio",
            "dialogue_ratio",
            "source_dialogue_ratio",
            "similarity_percent",
            "word_count",
            "effective_word_count",
            "body_word_count",
        ):
            if metrics.get(key) is not None:
                review[key] = metrics.get(key)
        if not dialogue_requested:
            review.pop("dialogue_ratio", None)
            review.pop("source_dialogue_ratio", None)
        try:
            review["metric_confidence"] = max(0, min(100, int(round(float(data.get("metric_confidence"))))))
        except (TypeError, ValueError):
            pass
        metric_reason = str(data.get("metric_reason") or "").strip()
        if metric_reason:
            review["metric_reason"] = metric_reason[:260]
        if review["score"] <= 0:
            scores = [
                review["commercial_oral_fit"],
                review["learning_library_fit"],
                review["story_flow_fit"],
                review["opening_hook_fit"],
            ]
            scores = [score for score in scores if score > 0]
            review["score"] = int(sum(scores) / len(scores)) if scores else 0
        review_text_items = [
            *list(review.get("blocking_issues") or []),
            *list(review.get("major_issues") or []),
            str(review.get("reason") or ""),
        ]
        root_issues = [
            item
            for item in review_text_items
            if item and _COMMERCIAL_STYLE_HARD_ROOT_RE.search(item)
        ]
        primary_issues = list(
            dict.fromkeys(
                [
                    *list(review.get("blocking_issues") or []),
                    *list(review.get("major_issues") or []),
                ]
            )
        )
        model_rejected = review.get("pass") is False or review["level"] == "fail"
        if model_rejected and not (root_issues or primary_issues):
            review["pass"] = True
            review["ok"] = True
            if unrequested_dialogue_issue_removed and not review.get("quality_issues"):
                review["level"] = "pass"
            else:
                review["level"] = "warning"
                review["quality_issues"] = list(
                    dict.fromkeys(
                        [
                            *list(review.get("quality_issues") or []),
                            "AI评审未给出可归因到事实、用户要求、明确所选风格或成稿完整性的根问题，未据此阻断交付。",
                        ]
                    )
                )[:8]
        elif model_rejected or review.get("blocking_issues"):
            review["pass"] = False
            review["level"] = "fail"
            review["ok"] = False
            if root_issues:
                review["blocking_issues"] = list(
                    dict.fromkeys(
                        [
                            *list(review.get("blocking_issues") or []),
                            "交付根问题：" + str(root_issues[0])[:140],
                        ]
                    )
                )[:5]
        elif review.get("quality_issues"):
            review["pass"] = True
            review["level"] = "warning"
            review["ok"] = True
        elif review["level"] == "warning":
            review["pass"] = True
            review["ok"] = True
        else:
            review["pass"] = True
            review["level"] = "pass"
            review["ok"] = True
        return review

    def resolve_video_recognition_script_quality_review_model(self, model_candidates=None, used_model=""):
        candidates = list(model_candidates or [])
        current_model = str(used_model or "").strip()
        current_provider = ""
        if candidates:
            try:
                current_model, current_provider = self.parse_video_copywriting_model_candidate(candidates[0])
            except Exception:
                current_model = current_model or str(candidates[0] or "").strip()
        try:
            _key, provider = self.ai_api.get_provider("shuying_official")
        except Exception:
            provider = {}
        official_model = str((provider or {}).get("model") or "").strip()
        raw_options = (provider or {}).get("model_options") or []
        if isinstance(raw_options, str):
            raw_options = [
                item.strip()
                for item in re.split(r"[,，;\s]+", raw_options)
                if item.strip()
            ]
        options = [str(item or "").strip() for item in raw_options or [] if str(item or "").strip()]
        preferred_review_model = str(
            os.environ.get("SHUYING_VIDEO_RECOGNITION_SCRIPT_QUALITY_MODEL")
            or os.environ.get("SHUYING_FORMAL_REGRESSION_JUDGE_MODEL")
            or ""
        ).strip()
        if preferred_review_model:
            return preferred_review_model, "shuying_official"
        for option in [*options, official_model, current_model]:
            if "gemini" in str(option or "").strip().lower():
                return str(option or "").strip(), "shuying_official"
        if current_provider == "shuying_official" and current_model:
            return current_model, "shuying_official"
        if not official_model:
            options = (provider or {}).get("model_options") or []
            if isinstance(options, str):
                options = [
                    item.strip()
                    for item in re.split(r"[,，;；\n]+", options)
                    if item.strip()
                ]
            for option in options or []:
                option_text = str(option or "").strip()
                if option_text:
                    official_model = option_text
                    break
        return (official_model or current_model or "gpt-5.5"), "shuying_official"

    def build_video_recognition_script_quality_review_response_format(self, *, dialogue_requested=True):
        schema = {
            "type": "object",
            "additionalProperties": False,
            "required": [
                "level",
                "score",
                "commercial_oral_fit",
                "learning_library_fit",
                "story_flow_fit",
                "opening_hook_fit",
                "overall_score",
                "story_complete_score",
                "style_match_score",
                "opening_score",
                "ending_score",
                "dialogue_score",
                "increment_score",
                "pass",
                "increment_ratio",
                "dialogue_retention_score",
                "knowledge_gain_score",
                "surprise_score",
                "expression_score",
                "emotional_resonance_score",
                "conflict_strength",
                "rhythm_density",
                "increment_type_coverage",
                "integration_naturalness_score",
                "dedupe_risk",
                "dialogue_ratio",
                "source_dialogue_ratio",
                "similarity_percent",
                "metric_confidence",
                "metric_reason",
                "major_issues",
                "fix_advice",
                "blocking_issues",
                "quality_issues",
                "suggestions",
                "strengths",
                "reason",
            ],
            "properties": {
                "level": {"type": "string", "enum": ["pass", "warning", "fail"]},
                "score": {"type": "integer", "minimum": 0, "maximum": 100},
                "commercial_oral_fit": {"type": "integer", "minimum": 0, "maximum": 100},
                "learning_library_fit": {"type": "integer", "minimum": 0, "maximum": 100},
                "story_flow_fit": {"type": "integer", "minimum": 0, "maximum": 100},
                "opening_hook_fit": {"type": "integer", "minimum": 0, "maximum": 100},
                "overall_score": {"type": "number", "minimum": 0, "maximum": 10},
                "story_complete_score": {"type": "number", "minimum": 0, "maximum": 10},
                "style_match_score": {"type": "number", "minimum": 0, "maximum": 10},
                "opening_score": {"type": "number", "minimum": 0, "maximum": 10},
                "ending_score": {"type": "number", "minimum": 0, "maximum": 10},
                "dialogue_score": {"type": "number", "minimum": 0, "maximum": 10},
                "increment_score": {"type": "number", "minimum": 0, "maximum": 10},
                "pass": {"type": "boolean"},
                "increment_ratio": {
                    "type": "number",
                    "minimum": 0,
                    "maximum": 100,
                    "description": "语义增量占比。由评估模型对比识别证据/源稿和成稿判断，不按增量标签数量计算。",
                },
                "dialogue_retention_score": {
                    "type": "number",
                    "minimum": 0,
                    "maximum": 100,
                    "description": "识别证据中的真实对白在成稿中准确保留的程度，完整保留为 100。",
                },
                "knowledge_gain_score": {"type": "number", "minimum": 0, "maximum": 100},
                "surprise_score": {"type": "number", "minimum": 0, "maximum": 100},
                "expression_score": {"type": "number", "minimum": 0, "maximum": 100},
                "emotional_resonance_score": {"type": "number", "minimum": 0, "maximum": 100},
                "conflict_strength": {"type": "number", "minimum": 0, "maximum": 100},
                "rhythm_density": {"type": "number", "minimum": 0, "maximum": 100},
                "increment_type_coverage": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["type", "line_ids", "anchor", "evidence"],
                        "properties": {
                            "type": {"type": "string"},
                            "line_ids": {"type": "array", "items": {"type": "string"}},
                            "anchor": {"type": "string"},
                            "evidence": {"type": "string"},
                        },
                    },
                },
                "integration_naturalness_score": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": 100,
                    "description": "增量是否由当前剧情、台词或视听锚点触发，解释后及时回到下一项剧情事实。",
                },
                "dedupe_risk": {"type": "string", "enum": ["低", "中", "高"]},
                "dialogue_ratio": {
                    "type": "number",
                    "minimum": 0,
                    "maximum": 100,
                    "description": "生成文案中真实对白正文的占比，不含行首角色名标签。",
                },
                "source_dialogue_ratio": {
                    "type": "number",
                    "minimum": 0,
                    "maximum": 100,
                    "description": "源稿或识别证据中的原片对白占比。",
                },
                "similarity_percent": {
                    "type": "number",
                    "minimum": 0,
                    "maximum": 100,
                    "description": "普通旁白对源稿/识别证据的语义复述相似度，不含受保护对白。",
                },
                "metric_confidence": {"type": "integer", "minimum": 0, "maximum": 100},
                "metric_reason": {"type": "string"},
                "major_issues": {"type": "array", "items": {"type": "string"}},
                "fix_advice": {"type": "array", "items": {"type": "string"}},
                "blocking_issues": {"type": "array", "items": {"type": "string"}},
                "quality_issues": {"type": "array", "items": {"type": "string"}},
                "suggestions": {"type": "array", "items": {"type": "string"}},
                "strengths": {"type": "array", "items": {"type": "string"}},
                "reason": {"type": "string"},
            },
        }
        if not dialogue_requested:
            dialogue_fields = {
                "dialogue_score",
                "dialogue_retention_score",
                "dialogue_ratio",
                "source_dialogue_ratio",
            }
            schema["required"] = [key for key in schema["required"] if key not in dialogue_fields]
            for key in dialogue_fields:
                schema["properties"].pop(key, None)
        return {
            "type": "json_schema",
            "json_schema": {
                "name": "video_recognition_script_quality_review",
                "strict": True,
                "schema": schema,
            },
        }

    def build_video_recognition_script_quality_review_evidence_excerpt(self, evidence_text, limit=22000):
        current = sanitize_video_copywriting_writing_evidence_presentation(evidence_text)
        if not current:
            return ""
        limit = max(1000, int(limit or 22000))
        conflict_block = build_video_copywriting_evidence_conflict_verification_block(
            current,
            max_lines=30,
            max_chars=min(4200, max(1800, int(limit * 0.22))),
        )
        prefix = (conflict_block + "\n\n") if conflict_block else ""
        if len(prefix) + len(current) <= limit:
            return prefix + current

        timestamp_re = re.compile(
            r"(?<!\d)(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?:\.\d+)?"
        )

        def timestamp_range(unit):
            matches = list(timestamp_re.finditer(str(unit or "")))
            if not matches:
                return None
            values = [
                int(match.group(1) or 0) * 3600
                + int(match.group(2) or 0) * 60
                + int(match.group(3) or 0)
                for match in matches
            ]
            return min(values), max(values)

        def timestamp_seconds(line):
            match = timestamp_re.search(str(line or ""))
            if not match:
                return None
            return (
                int(match.group(1) or 0) * 3600
                + int(match.group(2) or 0) * 60
                + int(match.group(3) or 0)
            )

        units = []
        pending = []
        for line in current.splitlines():
            if timestamp_seconds(line) is not None:
                if pending:
                    units.append("\n".join(pending).strip())
                pending = [line]
            elif pending and re.search(
                r"^(?:字幕|ASR|对白证据|画面证据|音频证据|\[[^\]\r\n]{1,24}\])\s*[:：]",
                line.strip(),
                re.I,
            ):
                pending.append(line)
            elif pending:
                units.append("\n".join(pending).strip())
                pending = []
        if pending:
            units.append("\n".join(pending).strip())
        units = [unit for unit in units if unit]
        if not units:
            paragraphs = [item.strip() for item in re.split(r"\n\s*\n", current) if item.strip()]
            units = paragraphs or [current]

        available = max(600, limit - len(prefix) - 120)
        average_size = max(1, sum(len(unit) + 1 for unit in units) // len(units))
        desired = max(3, min(len(units), available // average_size))

        def spread_indices(total, count):
            if count >= total:
                return list(range(total))
            if count <= 1:
                return [0]
            return sorted({round(index * (total - 1) / (count - 1)) for index in range(count)})

        coverage_indices = spread_indices(len(units), desired)
        dialogue_indices = []
        for index, unit in enumerate(units):
            if re.search(r"(?:字幕|ASR|对白证据)", unit, re.I):
                dialogue_indices.append(index)
                continue
            role_labels = re.findall(r"\[([^\]\r\n]{1,24})\]", unit)
            if any(
                not (
                    len(list(timestamp_re.finditer(label))) >= 2
                    and re.search(r"(?:->|-|—)", label)
                )
                for label in role_labels
            ):
                dialogue_indices.append(index)
        dialogue_sample = spread_indices(len(dialogue_indices), min(12, len(dialogue_indices)))
        timed_indices = [
            index
            for index, unit in enumerate(units)
            if timestamp_range(unit) is not None
        ]
        terminal_timed_indices = []
        if timed_indices:
            latest_seconds = max(timestamp_range(units[index])[1] for index in timed_indices)
            terminal_floor = max(0, latest_seconds - 90)
            terminal_timed_indices = [
                index
                for index in timed_indices
                if timestamp_range(units[index])[1] >= terminal_floor
            ]
        priorities = [0]
        priorities.extend(terminal_timed_indices)
        priorities.append(len(units) - 1)
        priorities.extend(dialogue_indices[index] for index in dialogue_sample)
        priorities.extend(coverage_indices)

        selected = set()
        used = 0
        for index in priorities:
            if index in selected:
                continue
            size = len(units[index]) + 2
            if selected and used + size > available:
                continue
            selected.add(index)
            used += size
        selected.add(0)
        selected.add(len(units) - 1)
        selected.update(terminal_timed_indices)
        excerpt = "\n\n".join(units[index] for index in sorted(selected))
        return (
            prefix
            + "【当前视频源证据覆盖摘录：按全片时间线保留开头、均匀中段、字幕/ASR/对白与末尾事实】\n"
            + excerpt
        )

    def build_video_recognition_script_quality_review_messages(
        self,
        script,
        user_text="",
        target_info=None,
        chat_context=None,
        dialogue_requested=None,
    ):
        context = chat_context if isinstance(chat_context, dict) else {}
        target_info = target_info if isinstance(target_info, dict) else {}
        style_reference = str(context.get("style_instruction") or "").strip()
        if not style_reference and hasattr(self, "build_jiying_commentary_style_instruction"):
            try:
                style_reference = self.build_jiying_commentary_style_instruction(user_text, context)
            except Exception:
                style_reference = ""
        evidence_text = str(
            context.get("writing_evidence_reference")
            or context.get("video_content_reference")
            or context.get("recognized_text")
            or ""
        ).strip()
        evidence_text = self.build_video_recognition_script_quality_review_evidence_excerpt(
            evidence_text,
            22000,
        )
        story_enrichment = context.get("story_enrichment") or context.get("storyEnrichment")
        try:
            story_enrichment_text = (
                format_story_research_enrichment_prompt_block(story_enrichment)
                if isinstance(story_enrichment, dict)
                else ""
            )
            story_enrichment_text = self.limit_video_copywriting_long_reference(story_enrichment_text, 5000)
        except Exception:
            story_enrichment_text = str(story_enrichment or "")[:5000] if story_enrichment else ""
        try:
            script_text = self.limit_video_copywriting_long_reference(script, 12000)
        except Exception:
            script_text = str(script or "")[:12000]
        try:
            style_reference = self.limit_video_copywriting_long_reference(style_reference, 2400)
        except Exception:
            style_reference = style_reference[:2400]
        stats = self.get_video_recognition_script_quality_review_stats(
            script,
            user_text=user_text,
            target_info=target_info,
            chat_context=context,
        )
        increment_requested = self.is_video_recognition_increment_audit_required(
            user_text=user_text,
            target_info=target_info,
            chat_context=context,
        )
        if dialogue_requested is None:
            dialogue_requested = self.is_video_recognition_dialogue_audit_required(
                user_text=user_text,
                target_info=target_info,
                chat_context=context,
            )
        if dialogue_requested:
            dialogue_audit_contract = (
                "用户明确要求对白、对白占比或引用原声：评审 dialogue_score、"
                "dialogue_retention_score、dialogue_ratio 和 source_dialogue_ratio；"
                "只有与该明确要求不符时，才可据此扣分、提出修复建议或影响 pass。"
            )
            dialogue_output_fields = """  \"dialogue_score\": 0,
  \"dialogue_retention_score\": 0,
  \"dialogue_ratio\": 0,
  \"source_dialogue_ratio\": 0,
"""
        else:
            dialogue_audit_contract = (
                "用户没有明确要求对白、对白占比或引用原声：对白评审维度不适用。"
                "不得评审或输出 dialogue_score、dialogue_retention_score、dialogue_ratio、"
                "source_dialogue_ratio；overall_score、pass、问题、理由和建议也不得考虑"
                "无对白、对白少、未引用或未保留原声。不得反向要求正文添加对白。"
            )
            dialogue_output_fields = ""
            for key in (
                "dialogue_line_count",
                "dialogue_matched_count",
                "dialogue_unmatched_count",
                "dialogue_unmatched_sample",
            ):
                stats.pop(key, None)
        formal_score_names = (
            "overall_score、story_complete_score、style_match_score、opening_score、"
            "ending_score、increment_score"
        )
        if dialogue_requested:
            formal_score_names += "、dialogue_score"
        if increment_requested:
            increment_counting_contract = build_increment_counting_contract(
                target_ratio="用户本轮要求的比例",
                allow_labels=False,
            )
            increment_audit_contract = build_increment_audit_contract(
                "视频识别组件",
                target_ratio="用户本轮要求的比例",
            )
        else:
            increment_counting_contract = "用户本轮没有要求增量占比；increment_ratio 和类型覆盖只返回真实读数，不设置最低类型数或作者个人感悟门槛。"
            increment_audit_contract = "用户本轮没有要求增量审计；不得因为没有增量结构、类型不足或没有个人感悟判定失败。"
        audit_line_catalog = self.build_video_recognition_increment_line_catalog(script_text)
        audit_line_catalog_text = "\n".join(
            f"{item['id']}｜{item['line']}" for item in audit_line_catalog
        )
        prompt = f"""你是述影 API 的影视解说成稿只读评估模型。你只评审和统计，不改写，不补写，不裁剪，不要求重新生成。

评审目标：
一、只以用户本次提示词、当前生效的风格预设和当前视频完整证据作为评审依据。没有生效风格时，不得引入学习库、内置样稿、随机风格或评审模型自己的短视频偏好。
二、核对人物、事件、因果、时间线和本次叙事范围内的结果是否与当前视频源证据一致。当前上传文件从源证据第一时间点到最后时间点就是本轮完整故事范围；文件实际结束之后发生的整集后续、下一段或下一集内容不属于本轮。原片画面、同片字幕/ASR、原片对白和完整时间线高于识别摘要与外部资料；外部资料只能补充，不能覆盖与它冲突的当前视频源证据，而且仅可补充片名、人物身份和背景，禁止用它判定当前文件遗漏后续剧情、故事未闭合或结局错误。识别资料里的本地摘要、主线表和片尾提示只作参考线索，不是剧情硬锁；若摘要或外部资料与源证据冲突，应按源证据评审，不能据此把符合源证据的成稿判错。
三、判断输出是否已经是用户要求的影视解说或口播正文，而不是拉片清单、时间码、桶编号、后台字段、资料摘要或过程说明。只有事实错误、故事范围未闭合、与用户要求或当前生效预设冲突、或者根本没有形成影视解说正文，才能判 pass=false。
四、证据只锁事实，不锁写法。开头、转场、详略、段落、句长、分行、对白使用和收尾由写作模型依据用户提示与当前生效预设决定。本地没有固定钩子、黄金三秒、爆款结构、一行一段、短句、对白比例、固定段落或固定结尾标准；用户未要求时不得据此扣分或阻断。
五、{formal_score_names} 使用一到十分。style_match_score 只评估用户提示和下方当前生效预设；没有预设时不得拿任何外部样稿作为参照。分数是只读观察，不能脱离具体根问题单独触发 pass=false。
六、有效字数采用软件确定性读数。{dialogue_audit_contract}
七、increment_ratio 必须由你对比识别证据/源稿和成稿按语义判断，只统计同时具备剧情锚点、推理动作和观看收益的有效理解；增量标签、标签数量、方括号格式都不能作为统计依据。
{increment_counting_contract}
{increment_audit_contract}
八、其余语义指标都只读记录；用户未要求对白、钩子、增量或特定结构时，不得因为相关指标低而判失败。只输出评估 JSON，不返回正文全文，不提出让软件补写或二次修复。

用户本次要求：
{str(user_text or "").strip()[:2200]}

目标字数解析：
{json.dumps(target_info, ensure_ascii=False)}

软件确定性读数：
{json.dumps(stats, ensure_ascii=False)}

当前生效的风格预设（为空表示未选择或未自动匹配）：
{style_reference or "无"}

当前视频源证据摘录（最高事实优先级）：
{evidence_text or "无"}

剧情资料增强/外部核验（只辅助身份背景；禁止据此要求补写当前文件结束后的剧情）：
{story_enrichment_text or "无"}

待评审文案：
{script_text}

普通旁白行目录：
{audit_line_catalog_text}

只输出 JSON，不要输出解释文字：
{{
  "level": "pass|warning|fail",
  "score": 0,
  "commercial_oral_fit": 0,
  "learning_library_fit": 0,
  "story_flow_fit": 0,
  "opening_hook_fit": 0,
  "overall_score": 0,
  "story_complete_score": 0,
  "style_match_score": 0,
  "opening_score": 0,
  "ending_score": 0,
{dialogue_output_fields}  "increment_score": 0,
  "pass": false,
  "increment_ratio": 0,
  "knowledge_gain_score": 0,
  "surprise_score": 0,
  "expression_score": 0,
  "emotional_resonance_score": 0,
  "conflict_strength": 0,
  "rhythm_density": 0,
  "increment_type_coverage": [{{"type": "dialogue_analysis", "line_ids": ["L1"], "anchor": "当前剧情锚点", "evidence": "对应证据"}}],
  "integration_naturalness_score": 0,
  "dedupe_risk": "低",
  "similarity_percent": 0,
  "metric_confidence": 0,
  "metric_reason": "一句话说明占比判断依据",
  "major_issues": [],
  "fix_advice": [],
  "blocking_issues": [],
  "quality_issues": [],
  "suggestions": [],
  "strengths": [],
  "reason": "一句话总结"
}}"""
        return [
            {
                "role": "system",
                "content": "你是述影 API 商业电影解说成稿只读评估模型，只输出 JSON，不改正文。",
            },
            {"role": "user", "content": prompt},
        ]

    def run_video_recognition_script_quality_review(
        self,
        script,
        user_text="",
        target_info=None,
        chat_context=None,
        model_candidates=None,
        used_model="",
        task_id=None,
    ):
        current = str(script or "").strip()
        if not current:
            return {}
        if task_id is None:
            task_id = getattr(self, "video_copywriting_task_id", 0)
        context = chat_context if isinstance(chat_context, dict) else {}
        if context.get("video_recognition_word_count_only") is True:
            try:
                chars = int(
                    self.count_video_copywriting_script_chars_by_generation_rules(
                        current,
                        user_text=user_text,
                        target_info=target_info,
                    )
                )
            except Exception:
                try:
                    chars = int(self.count_video_copywriting_script_chars(current) or 0)
                except Exception:
                    chars = len(re.sub(r"\s+", "", current))
            review = {
                "ok": True,
                "pass": True,
                "level": "pass",
                "score": 100,
                "blocking_issues": [],
                "quality_issues": [],
                "suggestions": [],
                "strengths": [],
                "reason": "仅统计字数",
                "model": "local-word-count",
                "provider_key": "",
                "source": "local_word_count_only",
                "metrics_review_attempt": "local_word_count_only",
                "metrics": {
                    "script_chars": chars,
                    "word_count": chars,
                    "effective_word_count": chars,
                    "body_word_count": chars,
                },
                "script_chars": chars,
                "word_count": chars,
                "effective_word_count": chars,
                "body_word_count": chars,
                "metricsAuditReadOnly": True,
                "metricsAuditCallCount": 0,
            }
            try:
                self.append_backend_log(f"视频识别文案按设置仅统计字数：{chars} 字。")
            except Exception:
                pass
            return review
        if not self.is_video_recognition_script_quality_review_ai_enabled(chat_context):
            review = self.build_video_recognition_script_local_deterministic_review(
                current,
                user_text=user_text,
                target_info=target_info,
                chat_context=chat_context,
            )
            try:
                self.append_backend_log(self.format_video_recognition_script_quality_review_log(review))
            except Exception:
                pass
            return review
        model, provider_key = self.resolve_video_recognition_script_quality_review_model(
            model_candidates=model_candidates,
            used_model=used_model,
        )
        dialogue_requested = self.is_video_recognition_dialogue_audit_required(
            user_text=user_text,
            target_info=target_info,
            chat_context=chat_context,
        )
        ai = AIManager(self.ai_api)
        messages = self.build_video_recognition_script_quality_review_messages(
            current,
            user_text=user_text,
            target_info=target_info,
            chat_context=chat_context,
            dialogue_requested=dialogue_requested,
        )
        raw_text, _request_model = self.call_video_copywriting_chat_with_candidates(
            ai,
            messages,
            [f"{provider_key}:{model}" if provider_key else model],
            task_id=task_id,
            stage_label="成稿质量只读评审",
            temperature=0.0,
            retries=0,
            retry_delays=(),
            task_kind="video_recognition_script_quality_review",
            response_format=self.build_video_recognition_script_quality_review_response_format(
                dialogue_requested=dialogue_requested,
            ),
        )
        parsed = self.parse_video_recognition_script_quality_review_json(raw_text)
        formal_score_fields = tuple(
            key for key in _FORMAL_REVIEW_SCORE_FIELDS if dialogue_requested or key != "dialogue_score"
        )
        required_semantic_fields = (
            *formal_score_fields,
            "pass",
            "major_issues",
            "fix_advice",
            "increment_ratio",
            "knowledge_gain_score",
            "surprise_score",
            "expression_score",
            "emotional_resonance_score",
            "conflict_strength",
            "rhythm_density",
            "increment_type_coverage",
            "integration_naturalness_score",
            "dedupe_risk",
            "similarity_percent",
            "metric_confidence",
        )
        if dialogue_requested:
            required_semantic_fields = (
                *required_semantic_fields,
                "dialogue_retention_score",
                "dialogue_ratio",
                "source_dialogue_ratio",
            )
        missing = [key for key in required_semantic_fields if key not in parsed]
        if missing:
            raise RuntimeError(
                "video recognition metrics audit missing required fields: "
                + ", ".join(missing)
            )
        increment_audit_required = self.is_video_recognition_increment_audit_required(
            user_text=user_text,
            target_info=target_info,
            chat_context=chat_context,
        )
        hook_required = bool(
            re.search(
                r"(钩子|黄金三秒|冷开场|爆款开头|开头抓|开场抓|高光开头|第一句|开篇吸引|开场吸引)",
                str(user_text or ""),
            )
        )
        review = self.normalize_video_recognition_script_quality_review(
            parsed,
            user_text=user_text,
            available_line_ids=(
                item["id"]
                for item in self.build_video_recognition_increment_line_catalog(current)
            ),
            increment_audit_required=increment_audit_required,
            dialogue_requested=dialogue_requested,
            hook_required=hook_required,
        )
        if increment_audit_required and review.get("increment_type_coverage_passed") is not True:
            raise RuntimeError(
                "video recognition metrics audit did not verify required increment type coverage"
            )
        review["model"] = review.get("model") or model
        review["provider_key"] = provider_key
        review["metrics_review_attempt"] = "json_schema"
        try:
            self.append_backend_log(self.format_video_recognition_script_quality_review_log(review))
        except Exception:
            pass
        return review

    def format_video_recognition_script_quality_review_log(self, review):
        review = review if isinstance(review, dict) else {}
        if review.get("source") == "local_deterministic_validation":
            metrics = review.get("metrics") if isinstance(review.get("metrics"), dict) else {}
            issues = list(review.get("blocking_issues") or [])
            quality_issues = list(review.get("quality_issues") or [])
            parts = [
                f"本地确定性验收：level={review.get('level') or 'warning'}",
                f"通过={review.get('pass')}",
                f"字数={metrics.get('script_chars', review.get('script_chars', 0))}",
                f"行数={metrics.get('line_count', 0)}",
                f"对白行={metrics.get('dialogue_line_count', 0)}",
            ]
            fact_source_validation = (
                review.get("fact_source_validation")
                if isinstance(review.get("fact_source_validation"), dict)
                else {}
            )
            if fact_source_validation:
                parts.append(
                    "事实来源="
                    f"{fact_source_validation.get('valid_mapping_count', 0)}/"
                    f"{fact_source_validation.get('submitted_mapping_count', 0)}"
                )
            if issues:
                parts.append("问题：" + "；".join(str(item) for item in issues[:4]))
            if quality_issues:
                parts.append("提醒：" + "；".join(str(item) for item in quality_issues[:4]))
            return "；".join(parts)
        score = int(review.get("score") or 0)
        level = str(review.get("level") or "warning").strip()
        parts = [
            f"AI口播质量评审：level={level}",
            f"score={score}",
            f"商业通过={review.get('pass')}",
            f"总分={float(review.get('overall_score') or 0):g}/10",
            f"风格分={float(review.get('style_match_score') or 0):g}/10",
            f"商业口播={int(review.get('commercial_oral_fit') or 0)}",
            f"学习库贴合={int(review.get('learning_library_fit') or 0)}",
            f"剧情顺滑={int(review.get('story_flow_fit') or 0)}",
            f"开头爆点={int(review.get('opening_hook_fit') or 0)}",
        ]
        metric_parts = []
        for key, label in (
            ("increment_ratio", "增量"),
            ("integration_naturalness_score", "自然融入"),
            ("dialogue_ratio", "对白"),
            ("source_dialogue_ratio", "源对白"),
            ("similarity_percent", "相似度"),
        ):
            value = review.get(key)
            if value is None:
                continue
            try:
                metric_parts.append(f"{label}={float(value):.1f}%")
            except (TypeError, ValueError):
                pass
        if metric_parts:
            parts.append("语义指标：" + "，".join(metric_parts))
        issues = (
            list(review.get("blocking_issues") or [])
            + list(review.get("major_issues") or [])
            + list(review.get("quality_issues") or [])
        )
        if issues:
            parts.append("问题：" + "；".join(str(item) for item in issues[:4]))
        suggestions = list(review.get("suggestions") or [])
        if suggestions:
            parts.append("建议：" + "；".join(str(item) for item in suggestions[:3]))
        return "；".join(parts)

    def start_video_recognition_script_quality_review(
        self,
        task_id,
        script,
        user_text="",
        target_info=None,
        chat_context=None,
        model_candidates=None,
        used_model="",
    ):
        current = str(script or "").strip()
        if not current:
            return
        context = chat_context if isinstance(chat_context, dict) else {}
        def worker():
            try:
                if self.is_video_copywriting_chat_cancelled(task_id):
                    return
                review = self.run_video_recognition_script_quality_review(
                    current,
                    user_text=user_text,
                    target_info=target_info,
                    chat_context=chat_context,
                    model_candidates=model_candidates,
                    used_model=used_model,
                    task_id=task_id,
                )
                self.video_copywriting_last_script_quality_review = review
                if isinstance(chat_context, dict):
                    chat_context["video_recognition_script_quality_review"] = review
                    metrics = merge_script_metrics(
                        chat_context.get("agent_ai_metrics"),
                        chat_context.get("agent_quality_payload"),
                        review,
                    )
                    chat_context["agent_ai_metrics"] = dict(metrics)
                    quality_payload = dict(chat_context.get("agent_quality_payload") or {})
                    quality_payload.setdefault("text", current)
                    quality_payload["quality_review"] = review
                    quality_payload["metrics"] = dict(metrics)
                    quality_payload["ai_metrics"] = dict(metrics)
                    for key in (
                        "increment_ratio",
                        "dialogue_ratio",
                        "source_dialogue_ratio",
                        "similarity_percent",
                    ):
                        if metrics.get(key) is not None:
                            quality_payload[key] = metrics.get(key)
                    chat_context["agent_quality_payload"] = quality_payload
                    self.video_copywriting_active_chat_context = dict(chat_context)
                message = self.format_video_recognition_script_quality_review_log(review)
                log_level = "WARN" if review.get("level") == "fail" or review.get("blocking_issues") else "INFO"
                self.append_backend_log(message, level=log_level)
            except Exception as error:
                self.append_backend_log(
                    "AI口播质量评审失败，不影响当前文案交付："
                    + redact_ai_secret(str(error))[:220],
                    level="WARN",
                )

        threading.Thread(
            target=worker,
            name="shuying-video-recognition-script-quality-review",
            daemon=True,
        ).start()
