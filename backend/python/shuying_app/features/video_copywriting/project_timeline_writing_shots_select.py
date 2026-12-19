# -*- coding: utf-8 -*-
"""Writing-shot summary, scoring, and selection helpers."""

from __future__ import annotations

import re


def summarize_video_copywriting_writing_shot_text(self, entry, group_parsed=None):
    entry = entry if isinstance(entry, dict) else {}
    group_parsed = group_parsed if isinstance(group_parsed, dict) else {}
    visual = self.strip_video_copywriting_story_beat_prefix(entry.get("visual", ""))
    narrative = self.strip_video_copywriting_story_beat_prefix(entry.get("narrative", ""))
    text = self.strip_video_copywriting_story_beat_prefix(entry.get("text", ""))
    group_visual = self.strip_video_copywriting_story_beat_prefix(group_parsed.get("visual", ""))
    group_narrative = self.strip_video_copywriting_story_beat_prefix(group_parsed.get("narrative", ""))
    if self.is_video_copywriting_weak_story_beat_visual_text(visual):
        visual = ""
    if self.is_video_copywriting_weak_story_beat_visual_text(narrative):
        narrative = ""
    if self.is_video_copywriting_weak_story_beat_visual_text(group_visual):
        group_visual = ""
    if self.is_video_copywriting_weak_story_beat_visual_text(group_narrative):
        group_narrative = ""
    if self.is_video_copywriting_weak_story_beat_visual_text(text):
        text = ""
    candidates = []
    for value in (visual, narrative, text, group_visual, group_narrative):
        value = self.strip_video_copywriting_story_beat_prefix(value)
        if not value:
            continue
        if self.is_video_copywriting_ocr_noise_text(value):
            continue
        if self.is_video_copywriting_dialogue_like_story_text(value):
            continue
        if not any(self.video_copywriting_text_similarity(value, existing) >= 0.88 for existing in candidates):
            candidates.append(value)
    if not candidates:
        dialogue_hint = self.summarize_video_copywriting_dialogue_evidence_text(
            self.split_video_copywriting_multi_dialogue(entry.get("voice", "")) or self.split_video_copywriting_multi_dialogue(group_parsed.get("voice", "")),
            limit=1,
        )
        if dialogue_hint:
            candidates.append("人物围绕原声对白继续交锋，矛盾关系继续推进")
    text = candidates[0] if candidates else "镜头继续推进人物行动与剧情关系"
    if len(candidates) >= 2 and len(text) < 72 and self.video_copywriting_text_similarity(text, candidates[1]) < 0.74:
        text = f"{text}，{candidates[1]}"
    text = re.sub(r"^(?:画面显示|镜头显示|可以看到)", "", text).strip(" ，,；;。")
    return self.rewrite_video_copywriting_story_index_sentence(
        text,
        narrative or group_narrative,
        entry.get("voice", "") or group_parsed.get("voice", ""),
    )


def score_video_copywriting_writing_shot_entry(self, entry, group_start, group_end):
    try:
        start = float((entry or {}).get("start", 0.0) or 0.0)
        end = float((entry or {}).get("end", start) or start)
    except (TypeError, ValueError):
        return -999.0
    duration = max(end - start, 0.01)
    overlap = max(min(group_end, end) - max(group_start, start), 0.0)
    if overlap <= 0.02 and not (group_start <= start <= group_end):
        return -999.0
    text = self.summarize_video_copywriting_writing_shot_text(entry)
    if not text or self.is_video_copywriting_ocr_noise_text(text):
        return -999.0
    kind = str((entry or {}).get("event_kind") or "")
    score = overlap / duration
    if kind == "visual_change":
        score += 0.55
    elif kind == "mixed":
        score += 0.34
    elif kind == "dialogue":
        score += 0.18
    if (entry or {}).get("video_pic"):
        score += 0.18
    if 1.2 <= duration <= 6.8:
        score += 0.26
    elif duration > 9.0:
        score -= 0.32
    if self.is_video_copywriting_dialogue_like_story_text((entry or {}).get("text", "")):
        score -= 0.42
    return score


def select_video_copywriting_writing_shot_candidates(self, candidates, group_start, group_end, max_count):
    ranked = []
    for entry in candidates or []:
        score = self.score_video_copywriting_writing_shot_entry(entry, group_start, group_end)
        if score <= -100:
            continue
        try:
            start = float(entry.get("start", 0.0) or 0.0)
            end = float(entry.get("end", start) or start)
        except (TypeError, ValueError):
            continue
        ranked.append((score, start, end, entry))
    if not ranked:
        return []
    ranked.sort(key=lambda item: (-item[0], item[1]))
    max_count = max(1, int(max_count or 1))
    selected = []
    selected_keys = set()
    if max_count == 1:
        chosen = ranked[0][3]
        return [chosen]
    anchors = [
        group_start + (group_end - group_start) * (index + 0.5) / max_count
        for index in range(max_count)
    ]
    for anchor in anchors:
        best = None
        best_distance = None
        for score, start, end, entry in ranked:
            key = (round(start, 2), round(end, 2), self.normalize_video_copywriting_organizer_similarity_text(entry.get("text", ""))[:80])
            if key in selected_keys:
                continue
            midpoint = (start + end) / 2.0
            distance = abs(midpoint - anchor) - score * 0.35
            if best is None or distance < best_distance:
                best = (key, entry)
                best_distance = distance
        if best is not None:
            selected_keys.add(best[0])
            selected.append(best[1])
    selected.sort(key=lambda item: (float(item.get("start", 0.0) or 0.0), float(item.get("end", 0.0) or 0.0)))
    return selected
