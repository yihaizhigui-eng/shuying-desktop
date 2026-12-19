# -*- coding: utf-8 -*-
"""Intent routing for video-recognition follow-up chat."""

from __future__ import annotations

import re


RECOGNITION_CHAT_MODE_COPYWRITING = "copywriting"
RECOGNITION_CHAT_MODE_EVIDENCE = "evidence_chat"


_COPYWRITING_INTENT_RE = re.compile(
    r"(?:写|生成|输出|改写|重写|重新写|再写|续写|扩写|压缩|精简|润色|优化|仿写|洗稿|整理成|做成)"
    r".{0,16}(?:文案|口播|解说|解说稿|成稿|脚本|旁白|配音稿)"
    r"|(?:文案|口播文案|解说文案|解说稿|电影解说|影视解说|短剧解说|成稿|配音稿|爆款|洗稿|"
    r"增量占比|相似度|有效字数|字数|开头|结尾|原片占比|对白占比|原声占比)",
    re.IGNORECASE,
)

_ANTI_COPYWRITING_RE = re.compile(
    r"(?:不要|不用|不需要|无需|别)(?:润色|改写|包装|加工|文案|口播|解说稿|成稿|脚本|分析|讲解)"
    r"|(?:只|仅)(?:讲清楚|记录|描述|还原)",
    re.IGNORECASE,
)

_EVIDENCE_DETAIL_RE = re.compile(
    r"(?:第几秒|几秒到几秒|每一秒|逐秒|按秒|时间轴|时间码|拉片|分镜记录|分镜清单|镜头记录|镜头清单|"
    r"原片剧情|原片内容|看到了什么|画面里|画面中|一一记录|记录下来|只讲清楚|从头到尾)",
    re.IGNORECASE,
)

_SCENE_INVENTORY_RE = re.compile(
    r"(?:画面|场景|人物|对白|台词|道具|背景).{0,24}(?:记录|标记|有哪些|是什么|看到|讲清楚)"
    r"|(?:记录|讲清楚|还原).{0,24}(?:画面|场景|人物|对白|台词|道具|背景)",
    re.IGNORECASE,
)

_DIRECT_QUESTION_RE = re.compile(
    r"(?:是什么原因|为什么|怎么回事|告诉我|能明白|能不能|可以吗|是否|有没有|是谁|是什么|哪里|哪一段|"
    r"第几秒.{0,12}(?:什么|出现|发生)|怎么|如何)",
    re.IGNORECASE,
)


def compact_recognition_chat_text(text: str) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def is_video_recognition_copywriting_request(text: str) -> bool:
    compact = compact_recognition_chat_text(text)
    if not compact:
        return False
    return bool(_COPYWRITING_INTENT_RE.search(compact))


def is_video_recognition_evidence_chat_request(text: str) -> bool:
    compact = compact_recognition_chat_text(text)
    if not compact:
        return False
    copywriting_requested = is_video_recognition_copywriting_request(compact)
    anti_copywriting = bool(_ANTI_COPYWRITING_RE.search(compact))
    evidence_detail = bool(_EVIDENCE_DETAIL_RE.search(compact) or _SCENE_INVENTORY_RE.search(compact))
    direct_question = bool(_DIRECT_QUESTION_RE.search(compact))
    if copywriting_requested and not anti_copywriting:
        return False
    if anti_copywriting and (evidence_detail or direct_question):
        return True
    if evidence_detail:
        return True
    if direct_question and not copywriting_requested:
        return True
    return False


def recognition_chat_mode_for_user_text(text: str) -> str:
    if is_video_recognition_evidence_chat_request(text):
        return RECOGNITION_CHAT_MODE_EVIDENCE
    return RECOGNITION_CHAT_MODE_COPYWRITING
