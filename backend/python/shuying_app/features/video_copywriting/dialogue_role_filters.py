# -*- coding: utf-8 -*-
"""Shared role filters for video-copywriting dialogue evidence."""

from __future__ import annotations

import re


VIDEO_COPYWRITING_FUNCTIONAL_DIALOGUE_ROLES = {
    "未确认",
    "无法确认",
    "不确定",
    "未知",
    "不明",
    "旁白",
    "画外",
    "画外音",
    "男声",
    "女声",
    "人声",
    "声音",
    "电话",
    "手机",
    "广播",
    "电视",
    "新闻",
    "播报",
    "解说",
    "解说员",
    "男人",
    "女人",
    "男子",
    "女子",
    "男性",
    "女性",
    "男主",
    "女主",
    "角色",
    "人物",
    "众人",
    "人群",
    "路人",
    "旁人",
    "同伴",
    "宾客",
    "旁边宾客",
    "当地人",
    "医生",
    "护士",
    "医护人员",
    "律师",
    "法官",
    "检控官",
    "证人",
    "记者",
    "摄影师",
    "警察",
    "警员",
    "警官",
    "男警",
    "女警",
    "便衣警察",
    "调查员",
    "工作人员",
    "职员",
    "年轻女职员",
    "服务员",
    "司机",
    "主持人",
    "司仪",
    "主播",
    "上级",
    "长官",
    "男长官",
    "队长官",
    "下属",
    "手下",
    "小弟",
    "保镖",
    "毒贩",
    "年轻毒贩",
    "毒枭",
    "年轻毒枭",
    "黑帮头目",
    "头目",
    "卧底",
    "兄弟",
    "旧兄弟",
    "丈夫",
    "妻子",
    "前女友旁白",
    "女儿",
    "上司",
    "老板",
    "看电视的人",
    "现场男子",
    "现场女子",
}


_FUNCTIONAL_ROLE_SUFFIXES = (
    "医生",
    "护士",
    "律师",
    "法官",
    "检控官",
    "记者",
    "警察",
    "警员",
    "警官",
    "调查员",
    "工作人员",
    "职员",
    "服务员",
    "司机",
    "主持人",
    "解说",
    "解说员",
    "司仪",
    "主播",
    "长官",
    "上级",
    "下属",
    "手下",
    "小弟",
    "保镖",
    "毒贩",
    "毒枭",
    "头目",
    "卧底",
    "丈夫",
    "妻子",
)


def normalize_video_copywriting_role_token(role):
    token = re.sub(r"\s+", "", str(role or ""))
    return token.strip("[]【】()（）:：；;，,。.!！?？\"'“”‘’ ")


def is_video_copywriting_functional_dialogue_role(role):
    """Return True for occupation/function labels that are not stable speakers."""
    compact = normalize_video_copywriting_role_token(role)
    if not compact:
        return False
    if compact in VIDEO_COPYWRITING_FUNCTIONAL_DIALOGUE_ROLES:
        return True
    if compact.startswith(("未确认", "无法确认", "不确定", "未知", "不明")):
        return True
    if any(marker in compact for marker in ("旁白", "画外音", "播报声", "电话声", "手机声", "解说")):
        return True
    if re.fullmatch(r"(?:男|女)?(?:声|警|医生|护士|律师|法官|记者|司机|上司|长官|卧底|毒枭|毒贩|头目)", compact):
        return True
    if len(compact) <= 8 and compact.endswith(_FUNCTIONAL_ROLE_SUFFIXES):
        return True
    if re.search(r"(?:黑帮头目|当地人|前女友旁白|电话里的女声|现场男性声)$", compact):
        return True
    return False
