# -*- coding: utf-8 -*-
"""Video copywriting project index text and dialogue evidence helpers."""

from __future__ import annotations

import re

from shuying_app.features.video_copywriting.asr_noise import (
    assess_video_copywriting_asr_dialogue_quality,
)

BASE_DIR = None
FINAL_STORY_TRACK_VERSION = None
LOCAL_SENSING_VERSION = None
VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = None
VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = None
VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = None
VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = None
WRITING_EVENT_TRACK_VERSION = None

_deps = {}


def configure_project_records_text_dependencies(**deps):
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

class VideoCopywritingProjectRecordsTextMixin:
    def clean_video_copywriting_project_index_text(self, text, allow_dialogue=False):
        text = self.clean_video_copywriting_ai_text(text)
        if not text:
            return ""
        text = re.sub(r"^\[[0-9:.]+\s*->\s*[0-9:.]+\]\s*", "", text).strip()
        text = re.sub(r"\b(?:visual_cluster|semantic_cluster|source|frames|OCR_low|ASR)\s*[:：][^，。；|]*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"(?:字幕\s*/\s*)?ASR\s*(?:连续)?(?:为|提示)?\s*[“\"]([^”\"]+)[”\"]", r"有人反复说“\1”", text, flags=re.IGNORECASE)
        text = re.sub(r"OCR\s*(?:提示|显示)?\s*[“\"]([^”\"]+)[”\"]", r"现场出现“\1”的提示", text, flags=re.IGNORECASE)
        text = re.sub(r"(?:字幕\s*/\s*)?ASR\s*(?:连续)?(?:提示|显示)?", "声音里", text, flags=re.IGNORECASE)
        text = re.sub(r"OCR\s*(?:提示|显示)?", "字幕里", text, flags=re.IGNORECASE)
        text = re.sub(r"\b(?:ASR|OCR|COR|OCR_low)\b", "", text, flags=re.IGNORECASE)
        text = re.sub(r"(?:本地)?视觉(?:特征|语义)?(?:变化|稳定)?", "", text)
        text = re.sub(r"相邻画面高度相似", "", text)
        text = re.sub(r"视觉簇\s*\d+", "", text)
        text = re.sub(r"语义簇\s*\d+", "", text)
        text = re.sub(r"相邻差异\s*\d+(?:\.\d+)?", "", text)
        text = re.sub(r"近重复帧", "", text)
        text = re.sub(r"\s*\|\s*", "，", text)
        text = re.sub(r"[;；?？]{2,}", "；", text)
        text = re.sub(r"\s+", " ", text).strip(" ，,；;。")
        if not allow_dialogue and self.is_video_copywriting_ocr_noise_text(text):
            return ""
        if allow_dialogue and self.is_video_copywriting_ocr_noise_text(text):
            return ""
        return text

    def strip_video_copywriting_story_beat_prefix(self, text):
        text = self.clean_video_copywriting_project_index_text(text, allow_dialogue=True)
        if not text:
            return ""
        text = re.sub(r"^\s*(?:原声对白|对白|字幕台词|声音|事件推进|叙事作用|线索|画面动作|视觉)\s*[:：]\s*", "", text)
        text = re.sub(r"\s+", " ", text).strip(" ，,；;。")
        return text

    def is_video_copywriting_weak_story_beat_visual_text(self, text):
        text = self.strip_video_copywriting_story_beat_prefix(text)
        if not text:
            return True
        weak_patterns = (
            "综合镜头",
            "画面证据不足",
            "保留该时间段",
            "后续上下文衔接",
            "按画面顺序承接下一场动作",
            "画面继续推进人物行动与剧情关系",
            "无明显原声对白",
            "无明显对白",
            "无明确新动作",
            "声音模糊",
            "背景噪声",
            "误识别",
            "后期混入",
            "对剧情贡献低",
        )
        return any(pattern in text for pattern in weak_patterns)

    def summarize_video_copywriting_dialogue_evidence_text(self, dialogues, limit=3):
        dialogue_lines = []
        for item in dialogues or []:
            cleaned = self.clean_video_copywriting_writing_dialogue_evidence_line(item)
            if cleaned and not self.is_video_copywriting_ocr_noise_text(cleaned) and self.is_video_copywriting_clean_dialogue_evidence(cleaned):
                dialogue_lines.append(cleaned)
            if len(dialogue_lines) >= limit:
                break
        return " / ".join(dialogue_lines)

    def is_video_copywriting_clean_dialogue_evidence(self, text):
        text = self.clean_video_copywriting_writing_dialogue_evidence_line(text)
        if not text:
            return False
        compact = re.sub(r"\s+", "", text)
        if not compact:
            return False
        if hasattr(self, "is_video_copywriting_commentary_narration_dialogue_text"):
            try:
                if self.is_video_copywriting_commentary_narration_dialogue_text(text):
                    return False
            except Exception:
                pass
        if compact in {"无明显原声对白", "无明显对白", "无对白", "没有对白", "背景噪声", "环境音", "音乐", "背景音乐"}:
            return False
        if "误识别" in compact or "无明显" in compact:
            return False
        if re.search(r"[A-Za-zА-Яа-яІіЇїЄє]{4,}", text) and len(re.findall(r"[\u4e00-\u9fff]", text)) < 2:
            return False
        if re.search(r"(?:relatively|where are you|feels like|hiding|dark|light|sleeping|owl|вид)", text, flags=re.IGNORECASE):
            return False
        if re.search(r"[$]{1,}|[іє]{1,}", text, flags=re.IGNORECASE):
            return False
        normalized = self.normalize_video_copywriting_dialogue_match_text(text)
        if len(normalized) < 2:
            return False
        if len(normalized) <= 4 and not re.search(r"[\u4e00-\u9fff]{2,}", text):
            return False
        quality = assess_video_copywriting_asr_dialogue_quality(text)
        if not quality.get("verbatim_allowed"):
            return False
        return True

    def clean_video_copywriting_writing_dialogue_evidence_line(self, text):
        text = self.strip_video_copywriting_story_beat_prefix(text)
        if not text:
            return ""
        if hasattr(self, "normalize_video_copywriting_evidence_dialogue_text"):
            try:
                text = self.normalize_video_copywriting_evidence_dialogue_text(text)
            except Exception:
                pass
        text = re.sub(r"\[(?:声纹|speaker|spk|SPEAKER)[^\]\n]{0,16}\]\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"^\s*原声\s*", "", text)
        text = re.sub(r"(?:\s*/\s*){2,}", " / ", text)
        text = re.sub(r"\s*/\s*$", "", text)
        text = re.sub(r"^\s*/\s*", "", text)
        text = re.sub(r"\s+", " ", text).strip(" /，,；;。")
        if not text:
            return ""
        if len(self.normalize_video_copywriting_dialogue_match_text(text)) < 2:
            return ""
        return text
