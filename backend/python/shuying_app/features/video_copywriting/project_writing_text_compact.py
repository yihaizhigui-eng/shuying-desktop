# -*- coding: utf-8 -*-
"""Video copywriting writing-shot fitting and compaction."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import uuid
from datetime import datetime
from pathlib import Path

BASE_DIR = None
FINAL_STORY_TRACK_VERSION = None
LOCAL_SENSING_VERSION = None
VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = None
VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = None
VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = None
VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = None
WRITING_EVENT_TRACK_VERSION = None

_deps = {}


def configure_project_writing_text_compact_dependencies(**deps):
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


class VideoCopywritingProjectWritingTextCompactMixin:
    def fit_video_copywriting_writing_shot_clauses(self, clauses, limit):
        normalized = []
        for clause in clauses or []:
            clause = self.normalize_video_copywriting_writing_shot_clause(clause)
            if clause and clause not in normalized:
                normalized.append(clause)
        meaningful = [clause for clause in normalized if not self.is_video_copywriting_writing_shot_meta_clause(clause)]
        if meaningful:
            normalized = meaningful
        if not normalized:
            return ""
        limit = max(int(limit or 36), 12)
        kept = []
        for clause in normalized:
            candidate = "，".join(kept + [clause])
            if not kept or len(candidate) <= limit:
                kept.append(clause)
                continue
            break
        return "，".join(kept)

    def finalize_video_copywriting_writing_shot_text(self, text, limit):
        text = re.sub(r"\s+", " ", str(text or "")).strip(" ，,；;。")
        if not text:
            return ""
        text = re.sub(r"(?:，|,)?(?:作为|为后续|为下一场|为接下来|给后续|给下一步)[^，。；;]*$", "", text)
        text = re.sub(r"[，,；;]\s*(?:作|为|将|把|被|向|在|到|从|和|与|及)$", "", text)
        text = text.strip(" ，,；;。")
        if not text:
            return ""
        limit = int(limit or 36)
        if len(text) <= limit:
            return text
        clauses = [part.strip(" ，,；;。") for part in re.split(r"[，,；;。]", text) if part.strip(" ，,；;。")]
        if len(clauses) > 1:
            kept = []
            for clause in clauses:
                candidate = "，".join(kept + [clause])
                if not kept or len(candidate) <= limit:
                    kept.append(clause)
                    continue
                break
            trimmed = "，".join(kept).strip(" ，,；;。")
            if trimmed:
                return re.sub(r"[，,；;]\s*(?:作|为|将|把|被|向|在|到|从|和|与|及)$", "", trimmed).strip(" ，,；;。")
        return self.truncate_inline_text(text, limit)

    def compact_video_copywriting_writing_shot_text(self, text):
        text = self.strip_video_copywriting_writing_shot_technical_terms(text)
        if not text:
            return ""
        narrative_replacements = ()
        text = re.sub(r"^(?:画面|镜头|场景|视角|画面中|镜头里|场景里)\s*", "", text)
        text = re.sub(r"(?:，|,)?(?:交代|说明|强化|制造|形成|营造|呈现|体现|暗示|引出|推动|承接)(?:[^，。；;]{0,28})$", "", text)
        text = re.sub(r"(?:，|,)?(?:为后续|为下一场|为接下来|给后续|给下一步)(?:[^，。；;]{0,28})$", "", text)
        text = re.sub(r"(?:，|,)?(?:气氛|氛围|关系|冲突|矛盾|悬念|节奏)(?:[^，。；;]{0,18})(?:升级|加重|推进|收束|铺垫)$", "", text)
        text = re.sub(r"(?:，|,)?(?:背景|周围|前景|屋内|场内|现场)[^，。；;]{0,18}(?:可见|仍在|穿行|围拢|密集|凌乱)", "", text)
        text = re.sub(r"人物群像", "众人", text)
        for pattern, replacement in narrative_replacements:
            text = re.sub(pattern, replacement, text)
        parts = [part.strip(" ，,；;。") for part in re.split(r"[；;。]", text) if part.strip(" ，,；;。")]
        if parts:
            text = parts[0]
        text_limit = self.get_video_copywriting_writing_shot_text_limit(text)
        clauses = [part.strip(" ，,") for part in re.split(r"[，,]", text) if part.strip(" ，,")]
        if len(clauses) >= 3:
            keep = []
            for clause in clauses:
                if re.search(r"(?:收拾|冲进|拦|抢|追|跑|问|说|看|拿|递|接|开枪|撞|倒|坐|站|离开|下令|求情|制止|动手|确认|发现|切回|带走|抓|找|剁|砍|发誓|比赛)", clause):
                    keep.append(clause)
                if len(keep) >= 3:
                    break
            if keep:
                text = self.fit_video_copywriting_writing_shot_clauses(keep, text_limit)
            else:
                text = self.fit_video_copywriting_writing_shot_clauses(clauses, text_limit)
        text_limit = self.get_video_copywriting_writing_shot_text_limit(text)
        if text_limit and len(text) > text_limit:
            clauses = [part.strip(" ，,") for part in re.split(r"[，,]", text) if part.strip(" ，,")]
            if len(clauses) > 1:
                text = self.fit_video_copywriting_writing_shot_clauses(clauses, text_limit)
        for pattern, replacement in narrative_replacements:
            text = re.sub(pattern, replacement, text)
        if "，" in text:
            clauses = [part.strip(" ，,") for part in re.split(r"[，,]", text) if part.strip(" ，,")]
            deduped = []
            for clause in clauses:
                clause = self.normalize_video_copywriting_writing_shot_clause(clause)
                if self.is_video_copywriting_writing_shot_meta_clause(clause) and len(clauses) > 1:
                    continue
                if clause and clause not in deduped:
                    deduped.append(clause)
            text = "，".join(deduped)
        text = re.sub(r"\s+", " ", text)
        text = re.sub(r"[，,；;]{2,}", "，", text)
        text = text.strip(" ，,；;。")
        text = self.normalize_video_copywriting_writing_shot_clause(text)
        if not text:
            return ""
        text_limit = self.get_video_copywriting_writing_shot_text_limit(text)
        return self.finalize_video_copywriting_writing_shot_text(text, text_limit or 36)
