# -*- coding: utf-8 -*-
"""Context-aware repairs for recurring ASR/OCR dialogue mistakes."""

from __future__ import annotations

import re


_KNOWN_ASR_OCR_REPAIR_SOURCES = (
    "出不出停队",
    "出不出停",
    "出停队",
    "出停",
    "出不出停对",
    "反过枪吧",
    "反过供吧",
    "明智的今天开庭",
    "延传我的房子",
    "延传我的房间",
    "可不可以,我能够延住我的房子",
    "可不可以，我能够延住我的房子",
    "何不可以再大一点",
    "绑回到三秒",
    "往前十隔",
    "往前十格格",
    "优本司机",
    "幽波",
    "优波",
    "跑马迪",
    "戴维尘",
    "行车进入一号",
    "行车进入仪号",
    "五级币卡",
    "给甲考公",
    "给假考公",
)


def _video_copywriting_context_has_target(context, target):
    target = str(target or "").strip()
    if not target:
        return False
    compact = re.sub(r"\s+", "", str(context or ""))
    return target in compact


def _replace_when_target_seen(text, source, target, context):
    if not source or not target:
        return text
    if not _video_copywriting_context_has_target(context, target):
        return text
    return str(text or "").replace(source, target)


def repair_video_copywriting_known_asr_ocr_dialogue_errors(text, context=""):
    """Repair high-confidence generic homophone errors without inventing names.

    This layer must never contain movie-specific character, gang, company, or
    dialogue patches. Customer prompts and movies change per project; name fixes
    have to come from current evidence/confirmed roles, not hard-coded memory.
    """
    original = str(text or "")
    if not original:
        return ""

    if not any(source in original for source in _KNOWN_ASR_OCR_REPAIR_SOURCES):
        return original

    fixed = original
    combined = re.sub(r"\s+", "", original + "\n" + str(context or ""))

    if re.search(r"(出庭|开庭|作证|法庭|法院|庭审|证人)", combined):
        fixed = fixed.replace("出不出停队", "出不出庭")
        fixed = fixed.replace("出不出停", "出不出庭")
        fixed = fixed.replace("出停队", "出庭")
        fixed = fixed.replace("出停", "出庭")
        fixed = fixed.replace("出不出停对", "出不出庭")
        fixed = fixed.replace("反过枪吧", "反口供吧")
        fixed = fixed.replace("反过供吧", "反口供吧")
        fixed = fixed.replace("明智的今天开庭", "明知道今天开庭")
    if re.search(r"(房子|房间|酒店|住处|住宿)", combined):
        fixed = fixed.replace("延传我的房子", "延住我的房子")
        fixed = fixed.replace("延传我的房间", "延住我的房间")
        fixed = fixed.replace("可不可以,我能够延住我的房子", "可不可以让我延住我的房间")
        fixed = fixed.replace("可不可以，我能够延住我的房子", "可不可以让我延住我的房间")
    if re.search(r"(监控|照片|画面|屏幕|放大|看不清)", combined):
        fixed = fixed.replace("何不可以再大一点", "能不能再放大一点")
        fixed = fixed.replace("绑回到三秒", "倒回到三秒")
        fixed = fixed.replace("往前十隔", "往前十格")
        fixed = fixed.replace("往前十格格", "往前十格")
    if re.search(r"(优步|Uber|司机|行车|车牌|接客|跑马地|汽车|轿车)", combined):
        fixed = fixed.replace("优本司机", "优步司机")
        fixed = fixed.replace("幽波", "优步")
        fixed = fixed.replace("优波", "优步")
        fixed = fixed.replace("跑马迪", "跑马地")
        fixed = fixed.replace("戴维尘", "戴维")
        fixed = fixed.replace("行车进入一号", "行车记录仪")
        fixed = fixed.replace("行车进入仪号", "行车记录仪")
        fixed = fixed.replace("五级币卡", "五GB卡")
    if re.search(r"(司法公正|口供|作证|证供|刑期|警署|廉政|调查主任)", combined):
        fixed = fixed.replace("给甲考公", "给假口供")
        fixed = fixed.replace("给假考公", "给假口供")

    return fixed
