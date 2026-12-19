# -*- coding: utf-8 -*-
"""Video copywriting timeline text normalization and similarity helpers."""

from __future__ import annotations

import difflib
import json
import math
import re
from datetime import datetime
from pathlib import Path

from shuying_app.features.video_copywriting.dialogue_text_repairs import (
    repair_video_copywriting_known_asr_ocr_dialogue_errors,
)

_deps = {}
RAPIDFUZZ_FUZZ = None
VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS = 30.0
VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = ""



def configure_video_copywriting_timeline_text_utils_dependencies(**deps):
    global RAPIDFUZZ_FUZZ, VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS, VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION
    _deps.update(deps)
    RAPIDFUZZ_FUZZ = deps.get("RAPIDFUZZ_FUZZ", RAPIDFUZZ_FUZZ)
    VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS = deps.get("VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS", VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS)
    VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = deps.get("VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION", VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting timeline organizer dependency not configured: {name}")
    return value


def get_video_copywriting_acceleration_label(*args, **kwargs):
    return _dep("get_video_copywriting_acceleration_label")(*args, **kwargs)


class VideoCopywritingTimelineTextUtilsMixin:
    def merge_video_copywriting_clip_texts(self, clip_texts):
        lines = []
        seen = set()
        for text in clip_texts:
            text = self.clean_video_copywriting_recognition_result_text(text)
            for raw in str(text or "").splitlines():
                line = raw.strip()
                if not line:
                    continue
                if re.match(r"^(片段|总结|说明|注意|时间轴|时间轴内容|拉片记录|识别结果|以下是|下面是)[:：]", line):
                    continue
                key = re.sub(r"\s+", " ", line)
                if key in seen:
                    continue
                seen.add(key)
                lines.append(line)
        return "\n".join(lines).strip()

    def normalize_video_copywriting_organizer_text(self, text):
        text = str(text or "").strip()
        if not text:
            return ""
        text = repair_video_copywriting_known_asr_ocr_dialogue_errors(text)
        text = re.sub(
            r"^\s*(?:镜头|画面|视觉|画面动作|人物地点|关键物件|字幕台词|声音|原声对白|对白|台词|字幕|说话人/身份|说话人|身份|叙事作用|线索|置信度)\s*[:：]\s*",
            "",
            text,
        )
        text = text.strip(" \t\r\n\"'“”‘’|;；,，。")
        text = re.sub(r"[\s　]+", " ", text).strip()
        text = repair_video_copywriting_known_asr_ocr_dialogue_errors(text)
        if text in {"无", "没有", "未识别", "无字幕", "无对白", "无明显对白", "环境音", "背景音乐", "音乐"}:
            return ""
        return text

    def normalize_video_copywriting_organizer_similarity_text(self, text):
        text = self.normalize_video_copywriting_organizer_text(text)
        text = re.sub(r"[^\w\u4e00-\u9fff]", "", text)
        return text.lower()

    def video_copywriting_text_similarity(self, left, right):
        left_norm = self.normalize_video_copywriting_organizer_similarity_text(left)
        right_norm = self.normalize_video_copywriting_organizer_similarity_text(right)
        if not left_norm or not right_norm:
            return 0.0
        if left_norm == right_norm:
            return 1.0
        short, long = sorted((left_norm, right_norm), key=len)
        if len(short) >= 4 and short in long:
            return min(0.98, 0.72 + len(short) / max(len(long), 1) * 0.24)
        if RAPIDFUZZ_FUZZ is not None:
            try:
                return float(RAPIDFUZZ_FUZZ.ratio(left_norm, right_norm)) / 100.0
            except Exception:
                pass
        return difflib.SequenceMatcher(None, left_norm, right_norm, autojunk=False).ratio()

    def is_video_copywriting_ocr_noise_text(self, text, strong_only=False):
        compact = re.sub(r"\s+", "", str(text or "")).lower()
        if not compact:
            return True
        strong_patterns = (
            "请不吝点赞",
            "不吝点赞",
            "点赞订阅",
            "订阅转发",
            "转发打赏",
            "点个关注",
            "关注我们",
            "yoyotelevision",
            "优优独播",
            "独播剧场",
            "官方频道",
            "扫描二维码",
            "微信公众号",
            "字幕组",
            "翻译校对",
            "podcast",
            "podcasts",
            "中文字幕",
            "英文字幕",
            "双语字幕",
            "字幕由",
            "字幕制作",
            "字幕校对",
            "字幕不断滚动",
            "字幕持续滚动",
            "字幕排版整齐",
            "黑色背景上字幕",
            "黑色背景字幕",
            "工作人员名单",
            "主创人员名单",
            "版权声明",
            "发行代理",
            "技术支持",
            "品牌支持",
            "联合出品方",
            "出品公司",
            "发行方",
            "后期工作人员",
            "片尾字幕",
            "职员表",
            "仅供学习",
            "严禁转载",
        )
        if any(pattern in compact for pattern in strong_patterns):
            return True
        credit_roll_patterns = (
            r"(?:黑色背景|字幕|画面).{0,18}(?:字幕|名单|版权|声明).{0,18}(?:滚动|展示|列出|呈现)",
            r"(?:字幕|名单).{0,18}(?:工作人员|主创|后期|技术支持|发行|出品|版权|法律)",
            r"(?:工作人员|主创人员|后期人员|发行方|出品公司|版权声明|法律条文).{0,18}(?:名单|字幕|滚动|展示)",
        )
        if any(re.search(pattern, compact) for pattern in credit_roll_patterns):
            return True
        if "字幕" in compact and any(pattern in compact for pattern in ("podcast", "podcasts", "翻译", "校对", "制作")):
            return True
        if compact.strip("。.!！") in {"podcast", "podcasts"}:
            return True
        if strong_only:
            return False
        short_patterns = (
            "点赞",
            "订阅",
            "转发",
            "打赏",
            "关注",
            "弹幕",
            "广告",
            "片头",
            "片尾",
            "未完待续",
            "下集预告",
            "上集回顾",
        )
        if len(compact) <= 28 and any(pattern in compact for pattern in short_patterns):
            return True
        return False

    def append_video_copywriting_unique_organizer_text(self, items, text, limit=180, threshold=0.88, drop_noise=False):
        text = self.normalize_video_copywriting_organizer_text(text)
        if not text:
            return False
        if drop_noise and self.is_video_copywriting_ocr_noise_text(text):
            return False
        for existing in items:
            if self.video_copywriting_text_similarity(existing, text) >= threshold:
                return False
        if len(text) > limit:
            text = self.truncate_inline_text(text, limit)
        items.append(text)
        return True

    def split_video_copywriting_multi_dialogue(self, field):
        field = str(field or "").strip()
        if not field:
            return []
        field = repair_video_copywriting_known_asr_ocr_dialogue_errors(field)
        marked = []
        marker_matches = list(re.finditer(r"\[([^\]\n]{1,32})\]\s*", field))
        if marker_matches:
            for index, match in enumerate(marker_matches):
                role = self.strip_dialogue_marker_word(match.group(1))
                body_start = match.end()
                body_end = marker_matches[index + 1].start() if index + 1 < len(marker_matches) else len(field)
                body = self.normalize_video_copywriting_evidence_dialogue_text(field[body_start:body_end])
                if not body:
                    continue
                prefix = f"[{role}]" if role and not self.is_video_copywriting_invalid_dialogue_role(role) else ""
                candidate = f"{prefix}{body}"
                parts = self.split_video_copywriting_evidence_dialogues(candidate)
                if parts:
                    marked.extend(parts)
                else:
                    marked.append(candidate)
        candidates = marked or self.split_video_copywriting_evidence_dialogues(field)
        result = []
        def body_key(value):
            body = str(value or "")
            if hasattr(self, "split_video_copywriting_inline_dialogue_role"):
                try:
                    _role, parsed_body = self.split_video_copywriting_inline_dialogue_role(body)
                    body = parsed_body or body
                except Exception:
                    body = re.sub(r"^\s*\[[^\]\n]{1,40}\]\s*", "", body)
            else:
                body = re.sub(r"^\s*\[[^\]\n]{1,40}\]\s*", "", body)
            if hasattr(self, "normalize_video_copywriting_dialogue_match_text"):
                try:
                    return self.normalize_video_copywriting_dialogue_match_text(body)
                except Exception:
                    pass
            return re.sub(r"[^\w\u4e00-\u9fff]", "", body).lower()

        for item in candidates:
            item = self.normalize_video_copywriting_evidence_dialogue_text(item)
            if not item:
                continue
            if self.is_video_copywriting_ocr_noise_text(item):
                continue
            if len(self.normalize_video_copywriting_dialogue_match_text(item)) < 2:
                continue
            item_key = body_key(item)
            replaced = False
            duplicate = False
            for index, existing in enumerate(list(result)):
                existing_key = body_key(existing)
                if self.video_copywriting_text_similarity(item, existing) >= 0.92 or item_key == existing_key:
                    duplicate = True
                    break
                if len(item_key) >= 6 and len(existing_key) >= 6 and (item_key in existing_key or existing_key in item_key):
                    if len(item_key) > len(existing_key):
                        result[index] = item
                        replaced = True
                    duplicate = True
                    break
            if replaced or duplicate:
                continue
            result.append(item)
        return result
