# -*- coding: utf-8 -*-
"""Video copywriting writing-shot clause normalization."""

from __future__ import annotations

import re

BASE_DIR = None
FINAL_STORY_TRACK_VERSION = None
LOCAL_SENSING_VERSION = None
VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = None
VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = None
VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = None
VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = None
WRITING_EVENT_TRACK_VERSION = None

_deps = {}


def configure_project_writing_text_clause_dependencies(**deps):
    global BASE_DIR, FINAL_STORY_TRACK_VERSION, LOCAL_SENSING_VERSION, VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS, VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION, VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION, VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE, WRITING_EVENT_TRACK_VERSION
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    FINAL_STORY_TRACK_VERSION = deps.get("FINAL_STORY_TRACK_VERSION", FINAL_STORY_TRACK_VERSION)
    LOCAL_SENSING_VERSION = deps.get("LOCAL_SENSING_VERSION", LOCAL_SENSING_VERSION)
    VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = deps.get("VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS", VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS)
    VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = deps.get("VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION", VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION)
    VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = deps.get("VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION", VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION)
    VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = deps.get("VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE", VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE)
    WRITING_EVENT_TRACK_VERSION = deps.get("WRITING_EVENT_TRACK_VERSION", WRITING_EVENT_TRACK_VERSION)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting project evidence dependency not configured: {name}")
    return value


def SemanticVisionEngine(*args, **kwargs):
    return _dep("SemanticVisionEngine")(*args, **kwargs)


def build_final_story_track(*args, **kwargs):
    return _dep("build_final_story_track")(*args, **kwargs)


def build_writing_event_track(*args, **kwargs):
    return _dep("build_writing_event_track")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoCopywritingProjectWritingTextClauseMixin:
    def normalize_video_copywriting_writing_shot_clause(self, text):
        clause = str(text or "").strip(" ，,；;。")
        if not clause:
            return ""

        generic_replacements = (
            (r"^新闻式切入[:：]?", ""),
            (r"^进入新的社交/交易环境$", ""),
            (r"^引入“([^”]+)”称呼$", ""),
            (r"^作为长转场段$", ""),
            (r"^承接后续人物行动与信息曝光$", ""),
            (r"^紧张感$", ""),
            (r"^车间行进状态$", ""),
            (r"^扩展$", ""),
            (r"^切换到行动组$", ""),
            (r"^抵达危险区域$", ""),
            (r"^连接前后双线叙事$", ""),
            (r"^与对白进入过渡$", ""),
            (r"^过渡(?:段)?$", ""),
            (r"^从(.{1,18})过渡到(.{1,18})$", ""),
            (r"^从(.{1,18})转场到(.{1,18})$", ""),
            (r"^作为.{1,18}过渡(?:段)?$", ""),
            (r"^准备进入下一场地$", ""),
            (r"^(?:交代|说明|解释)(.+)$", r"\1"),
            (r"^(?:强调|强化|突出)(.+)$", r"\1"),
            (r"^(?:暗示|显示|建立|指向|维持|引入|承接|串起)(.+)$", r"\1"),
            (r"(?:，)?(?:过渡到后续对话|形成强烈转场|进入散场阶段)$", ""),
            (r"(?:，)?(?:明确|扩展|紧张感|车间行进状态)$", ""),
        )
        for pattern, replacement in generic_replacements:
            clause = re.sub(pattern, replacement, clause).strip(" ，,；;。")
            if not clause:
                return ""

        clause = re.sub(r"通话者", "拿电话的人", clause)
        clause = re.sub(r"一名女子", "一个女人", clause)
        clause = re.sub(r"几名男子", "几个男人", clause)
        clause = re.sub(r"画面切到|镜头切到|视角切到|场景切到|切到|切至", "转到", clause)
        clause = re.sub(r"\s+", " ", clause)
        clause = re.sub(r"[，,；;]{2,}", "，", clause)
        return clause.strip(" ，,；;。")
