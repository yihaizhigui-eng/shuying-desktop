# -*- coding: utf-8 -*-
"""Dialogue check text cleanup and diff helpers."""

from __future__ import annotations

import concurrent.futures
import difflib
import os
import re
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

_deps = {}
AI_SETTINGS_PATH = Path("ai_settings.json")


def configure_dialogue_ai_review_text_dependencies(**deps):
    global AI_SETTINGS_PATH
    _deps.update(deps)
    AI_SETTINGS_PATH = deps.get("AI_SETTINGS_PATH", AI_SETTINGS_PATH)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"dialogue check AI review dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def AggregateAIAPI(*args, **kwargs):
    return _dep("AggregateAIAPI")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


class DialogueCheckAIReviewTextMixin:
    def clean_subtitle_lines(self, text):
        plain = self.build_plain_subtitle_text([], text)
        lines = []
        for raw_line in plain.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if re.match(r"^\d+$", line):
                continue
            lines.append(line)
        return lines

    def normalize_subtitle_line(self, line):
        line = re.sub(r"[\s　]+", "", str(line or ""))
        line = re.sub(r"[，。！？、,.!?;；:：\"“”'‘’（）()【】\[\]《》<>—-]", "", line)
        return line.lower()

    def get_dialogue_line_match_score(self, left, right):
        left_norm = self.normalize_subtitle_line(left)
        right_norm = self.normalize_subtitle_line(right)
        if not left_norm or not right_norm:
            return 0.0
        if left_norm == right_norm:
            return 1.0
        shorter, longer = (left_norm, right_norm) if len(left_norm) <= len(right_norm) else (right_norm, left_norm)
        if len(shorter) >= 4 and shorter in longer:
            coverage = len(shorter) / max(len(longer), 1)
            return max(0.84, min(0.98, 0.70 + coverage * 0.25))
        return difflib.SequenceMatcher(None, left_norm, right_norm, autojunk=False).ratio()

    def get_best_dialogue_line_match_score(self, line, source_lines):
        best = 0.0
        for source in source_lines or []:
            score = self.get_dialogue_line_match_score(line, source)
            if score > best:
                best = score
            if best >= 0.985:
                break
        return best

    def build_dialogue_asr_repair_candidates(self, audio_text, video_text, txt_text, *, match_threshold=0.78):
        audio_lines = self.clean_subtitle_lines(audio_text)
        if not audio_lines:
            return []
        video_lines = self.clean_subtitle_lines(video_text)
        txt_lines = self.clean_subtitle_lines(txt_text)
        candidates = []
        seen = set()
        for line_number, line in enumerate(audio_lines, 1):
            norm = self.normalize_subtitle_line(line)
            if len(norm) < 2 or norm in seen:
                continue
            seen.add(norm)
            best_video_score = self.get_best_dialogue_line_match_score(line, video_lines)
            best_txt_score = self.get_best_dialogue_line_match_score(line, txt_lines)
            if max(best_video_score, best_txt_score) >= match_threshold:
                continue
            candidates.append(
                {
                    "line": line_number,
                    "text": line,
                    "best_video_score": round(best_video_score, 3),
                    "best_txt_score": round(best_txt_score, 3),
                }
            )
        return candidates

    def filter_dialogue_asr_repair_candidates_for_range(self, candidates, start, end):
        try:
            start_line = int(start or 0)
            end_line = int(end or 0)
        except (TypeError, ValueError):
            return []
        if start_line <= 0 or end_line <= 0:
            return []
        return [
            candidate
            for candidate in candidates or []
            if start_line <= int(candidate.get("line", 0) or 0) <= end_line
        ]

    def format_dialogue_asr_repair_candidates(self, candidates, limit=14):
        lines = []
        for candidate in list(candidates or [])[: max(1, int(limit or 1))]:
            line_number = int(candidate.get("line", 0) or 0)
            text = self.truncate_inline_text(candidate.get("text", ""), 160)
            if text:
                lines.append(f"ASR 第 {line_number} 行：{text}")
        remaining = max(len(candidates or []) - len(lines), 0)
        if remaining:
            lines.append(f"... 还有 {remaining} 条 ASR 补漏候选，请优先处理本段上下文中能确认的句子。")
        return "\n".join(lines)

    def build_dialogue_diff_summary(self, video_text, txt_text):
        video_lines = self.clean_subtitle_lines(video_text)
        txt_lines = self.clean_subtitle_lines(txt_text)
        video_norm = [self.normalize_subtitle_line(line) for line in video_lines]
        txt_norm = [self.normalize_subtitle_line(line) for line in txt_lines]
        matcher = difflib.SequenceMatcher(None, video_norm, txt_norm, autojunk=False)
        equal = replace = delete = insert = 0
        samples = []
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                equal += i2 - i1
                continue
            if tag == "replace":
                replace += max(i2 - i1, j2 - j1)
                label = "内容不一致"
            elif tag == "delete":
                delete += i2 - i1
                label = "TXT 缺少"
            else:
                insert += j2 - j1
                label = "TXT 多出"
            if len(samples) >= 30:
                continue
            video_part = " / ".join(video_lines[i1:i2][:3]) or "无"
            txt_part = " / ".join(txt_lines[j1:j2][:3]) or "无"
            samples.append(
                f"{len(samples) + 1}. {label}\n"
                f"   视频OCR[{i1 + 1}-{i2}]：{self.truncate_inline_text(video_part, 180)}\n"
                f"   TXT[{j1 + 1}-{j2}]：{self.truncate_inline_text(txt_part, 180)}"
            )

        total = max(len(video_lines), len(txt_lines), 1)
        rough_similarity = int(max(0.0, min(equal / total, 1.0)) * 100)
        sample_text = "\n".join(samples) if samples else "未发现明显行级差异。"
        return (
            f"视频 OCR 行数：{len(video_lines)}\n"
            f"TXT 行数：{len(txt_lines)}\n"
            f"本地粗略一致度：{rough_similarity}%\n"
            f"相同行：{equal}，内容不一致：{replace}，TXT 缺少：{delete}，TXT 多出：{insert}\n\n"
            f"差异样本：\n{sample_text}"
        )

    def truncate_inline_text(self, text, limit):
        text = re.sub(r"\s+", " ", str(text or "")).strip()
        if len(text) <= limit:
            return text
        return text[:limit] + "..."

    def limit_dialogue_api_text(self, text, limit=14000):
        return str(text or "").strip()
