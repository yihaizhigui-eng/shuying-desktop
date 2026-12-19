# -*- coding: utf-8 -*-
"""Noise filters for ASR lines used as video-copywriting evidence."""

from __future__ import annotations

import re


_VIDEO_COPYWRITING_ASR_LOW_CONFIDENCE_FRAGMENTS = (
    "泄露什么粉笔",
    "什么粉笔",
    "梁回",
    "见得光头",
    "抓地桑",
    "干什么什么",
    "别小子行啊",
    "卖卖伙计",
    "不能再留在正卿",
    "警察清了他的底盘",
    "大概警察清了他的底盘",
    "没人可以阻止他是林萨",
    "你就一把枪打",
    "看上了看他",
    "在哪儿机场",
    "赶球",
    "品指点睛",
    "万户兴宁",
    "残忍生意兴隆",
    "镜小哥证",
    "争取什么呢",
    "想想一下",
    "东西时间点",
    "车战把手拿出来",
    "现场监控录像拍照",
    "阿巴斯在那里马上向上面申请搜查令通缉",
    "现场低声交谈",
    "警方初步证实",
    "被枪杀死者",
    "帮会背景",
    "毒品分销商",
)

_VIDEO_COPYWRITING_ASR_NON_DIALOGUE_FRAGMENTS = (
    "背景音乐",
    "环境音",
    "环境声",
    "低语",
    "脚步声",
    "枪声",
    "音效",
    "杂音",
    "噪声",
    "喘息声",
    "新闻播报",
    "广播声",
    "电视声",
    "画外音",
    "旁白",
    "无明显对白",
    "无明显原声对白",
    "无明确对白",
    "未识别",
    "听不清",
    "声音模糊",
)

_VIDEO_COPYWRITING_ASR_TRUSTED_SOURCES = {
    "ai_audio",
    "asr_ai_audio",
    "audio_model",
    "ocr",
    "ocr_nearby",
    "subtitle",
    "subtitle_nearby",
    "manual",
}


def normalize_video_copywriting_asr_noise_text(text):
    current = str(text or "").strip()
    current = re.sub(r"^\s*\[[^\]]+\]\s*", "", current)
    current = re.sub(
        r"^\s*\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*(?:->|-)\s*"
        r"\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*",
        "",
        current,
    )
    return re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]+", "", current)


def is_video_copywriting_noisy_asr_line(text):
    compact = normalize_video_copywriting_asr_noise_text(text)
    if not compact:
        return True
    lowered = compact.lower()
    if re.search(r"(字幕组|字幕志愿者|中文字幕|文字幕|翻译|校对|时间轴|压制|片源|听译|仅供学习|请勿|版权所有|关注|订阅)", compact):
        return True
    if re.fullmatch(r"(?:字幕|中文字幕|文字幕|李宗盛|中文字幕李宗盛|文字幕李宗盛)+", compact):
        return True
    if "字幕" in compact and len(compact) <= 14:
        return True
    if re.search(r"(?:www|http|com|net|org|bilibili|youtube|douyin|kuaishou)", lowered):
        return True
    return False


def filter_video_copywriting_asr_noise_lines(lines):
    return [
        str(line or "").strip()
        for line in lines or []
        if str(line or "").strip()
        and not is_video_copywriting_noisy_asr_line(line)
    ]


def assess_video_copywriting_asr_dialogue_quality(text, source="", has_subtitle=False):
    """Return whether an ASR/subtitle line may be quoted as verbatim dialogue."""
    raw_text = str(text or "").strip()
    text = re.sub(r"\s+", " ", raw_text).strip()
    compact = normalize_video_copywriting_asr_noise_text(text)
    issues = []
    score = 1.0

    if not text or not compact:
        return {
            "text": "",
            "compact": "",
            "score": 0.0,
            "issues": ["empty"],
            "verbatim_allowed": False,
        }

    source_key = str(source or "").strip().lower()
    trusted_source = bool(has_subtitle or source_key in _VIDEO_COPYWRITING_ASR_TRUSTED_SOURCES)

    if is_video_copywriting_noisy_asr_line(text):
        issues.append("noise")
        score -= 1.0

    if re.search(r"(?:�|鍥|瀛|鏂|缁|骞|厊|墊|潯|勫|犳|枃|噺)", text):
        issues.append("mojibake")
        score -= 1.0

    if any(fragment in compact for fragment in _VIDEO_COPYWRITING_ASR_NON_DIALOGUE_FRAGMENTS):
        issues.append("non_dialogue")
        score -= 0.9

    if any(fragment in compact for fragment in _VIDEO_COPYWRITING_ASR_LOW_CONFIDENCE_FRAGMENTS):
        issues.append("known_low_confidence_asr")
        score -= 0.9

    if re.search(r"(?:我打断他的|打断他的)$", compact):
        issues.append("truncated_clause")
        score -= 0.8

    chinese_chars = len(re.findall(r"[\u4e00-\u9fff]", compact))
    latin_chars = len(re.findall(r"[A-Za-z]", compact))
    if chinese_chars < 2:
        issues.append("too_short")
        score -= 0.9
    if latin_chars >= 4 and (chinese_chars < 2 or latin_chars >= chinese_chars):
        issues.append("foreign_noise")
        score -= 0.8

    punctuation_count = len(re.findall(r"[，,。！？!?；;：:、]", text))
    if len(compact) > 88:
        issues.append("overlong_dialogue")
        score -= 0.55
    if len(compact) > 62 and punctuation_count >= 4:
        issues.append("overmerged_dialogue")
        score -= 0.45
    if re.search(r"(.{2,8})\1{2,}", compact):
        issues.append("loop_repetition")
        score -= 0.55

    if re.search(
        r"(?:转身|拿起|递给|接过|拔出|开枪|追|跑|撞|倒地|上车|下车|推门|坐下|站起|看向|"
        r"盯着|进入|走进|表情|眼神|画面|镜头|记者围堵|闪光灯|火力|轨道|对着|背影|身影|"
        r"记者提问|回答|现场|发声|喊话|继续说话|警察阻拦|摄像机|合影|摄影师)",
        compact,
    ) and not re.search(r"(?:我|你|他|她|咱|我们|你们|他们|吗|呢|吧|啊|呀|别|不准|求你|告诉|为什么|怎么)", compact):
        issues.append("visual_description")
        score -= 0.65

    if trusted_source:
        score += 0.45

    verbatim_allowed = score >= 0.35 and not any(
        issue in {
            "noise",
            "mojibake",
            "non_dialogue",
            "known_low_confidence_asr",
            "too_short",
            "foreign_noise",
            "visual_description",
        }
        for issue in issues
    )

    return {
        "text": text,
        "compact": compact,
        "score": max(min(score, 1.0), 0.0),
        "issues": issues,
        "verbatim_allowed": bool(verbatim_allowed),
    }
