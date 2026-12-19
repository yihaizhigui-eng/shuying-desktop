# -*- coding: utf-8 -*-
"""Video copywriting project dialogue segment matching."""

from __future__ import annotations

import re

from shuying_app.features.video_copywriting.asr_noise import (
    assess_video_copywriting_asr_dialogue_quality,
)
from shuying_app.features.video_copywriting.project_dialogue_segments_config import (
    configure_project_dialogue_segments_dependencies,
)


class VideoCopywritingProjectDialogueSegmentsMixin:

    def find_video_copywriting_dialogue_segments_for_range(self, index, start, end, max_lines=24, window=0.45):
        segments = []
        try:
            start = float(start or 0.0)
            end = float(end or start)
        except (TypeError, ValueError):
            start = 0.0
            end = 0.0
        window_start = max(start - float(window or 0.0), 0.0)
        window_end = max(end + float(window or 0.0), window_start)
        seen = set()
        for item in index or []:
            item_start = float(item.get("start", 0.0) or 0.0)
            item_end = float(item.get("end", item_start) or item_start)
            if item_end < window_start:
                continue
            if item_start > window_end:
                break
            overlap = min(window_end, item_end) - max(window_start, item_start)
            if overlap < 0.05 and not (window_start <= item_start <= window_end):
                continue
            speaker = self.clean_video_copywriting_speaker_hint(item.get("speaker", "")) if isinstance(item, dict) else ""
            for text in self.split_video_copywriting_multi_dialogue(item.get("text", "")):
                cleaned = self.clean_video_copywriting_writing_dialogue_evidence_line(text)
                if not self.is_video_copywriting_writing_dialogue_line_usable(cleaned):
                    continue
                source = str(item.get("text_source") or item.get("timing_source") or "asr") if isinstance(item, dict) else "asr"
                quality = assess_video_copywriting_asr_dialogue_quality(
                    cleaned,
                    source=source,
                    has_subtitle=source in {"ocr_nearby", "subtitle", "subtitle_nearby"},
                )
                if quality.get("score", 0.0) <= 0.0:
                    continue
                norm = self.normalize_video_copywriting_dialogue_match_text(cleaned)
                if not norm or norm in seen:
                    continue
                seen.add(norm)
                segments.append(
                    {
                        "start": round(max(item_start, 0.0), 3),
                        "end": round(max(item_end, item_start + 0.75), 3),
                        "text": quality.get("text") or cleaned,
                        "speaker": speaker,
                        "timing_source": "asr",
                        "text_source": source,
                        "asr_quality": quality.get("score", 0.0),
                        "quality_issues": list(quality.get("issues") or []),
                        "verbatim_allowed": bool(quality.get("verbatim_allowed")),
                    }
                )
                if len(segments) >= max_lines:
                    return segments
        return segments

    def refine_video_copywriting_dialogue_segments_with_subtitles(self, segments, subtitle_index=None):
        if not segments:
            return []
        if not subtitle_index:
            return [
                dict(segment)
                for segment in segments or []
                if not isinstance(segment, dict) or segment.get("verbatim_allowed", True) is not False
            ]
        refined = []
        for segment in segments:
            item = dict(segment or {})
            text = self.clean_video_copywriting_writing_dialogue_evidence_line(item.get("text", ""))
            try:
                start = float(item.get("start", 0.0) or 0.0)
                end = float(item.get("end", start) or start)
            except (TypeError, ValueError):
                start = 0.0
                end = 0.0
            best_text = ""
            best_score = 0.0
            best_start = None
            best_end = None
            norm_text_repaired = self.normalize_video_copywriting_dialogue_match_text(
                self.repair_video_copywriting_dialogue_text_for_export(text)
            )
            for subtitle in subtitle_index:
                sub_start = float(subtitle.get("start", 0.0) or 0.0)
                sub_end = float(subtitle.get("end", sub_start) or sub_start)
                if sub_end < start - 0.35:
                    continue
                if sub_start > end + 0.35:
                    break
                candidate = self.clean_video_copywriting_writing_dialogue_evidence_line(subtitle.get("text", ""))
                if not candidate or not self.is_video_copywriting_writing_dialogue_line_usable(candidate):
                    continue
                overlap = max(min(end, sub_end) - max(start, sub_start), 0.0)
                similarity = self.video_copywriting_text_similarity(
                    norm_text_repaired,
                    self.normalize_video_copywriting_dialogue_match_text(candidate),
                )
                norm_candidate_repaired = self.normalize_video_copywriting_dialogue_match_text(
                    self.repair_video_copywriting_dialogue_text_for_export(candidate)
                )
                near_anchor = False
                if (
                    similarity < 0.46
                    and norm_text_repaired not in norm_candidate_repaired
                    and norm_candidate_repaired not in norm_text_repaired
                    and not near_anchor
                ):
                    continue
                score = overlap + similarity * 1.8
                if score > best_score:
                    best_score = score
                    best_text = candidate
                    best_start = sub_start
                    best_end = sub_end
            if not best_text and len(self.normalize_video_copywriting_dialogue_match_text(text)) >= 4:
                norm_text = self.normalize_video_copywriting_dialogue_match_text(
                    self.repair_video_copywriting_dialogue_text_for_export(text)
                )
                wide_anchor = False
                window_seconds = 18.0 if wide_anchor else 12.0
                for subtitle in subtitle_index:
                    sub_start = float(subtitle.get("start", 0.0) or 0.0)
                    sub_end = float(subtitle.get("end", sub_start) or sub_start)
                    if sub_end < start - window_seconds:
                        continue
                    if sub_start > end + window_seconds:
                        break
                    candidate = self.clean_video_copywriting_writing_dialogue_evidence_line(subtitle.get("text", ""))
                    if not candidate or not self.is_video_copywriting_writing_dialogue_line_usable(candidate):
                        continue
                    norm_best = self.normalize_video_copywriting_dialogue_match_text(
                        self.repair_video_copywriting_dialogue_text_for_export(candidate)
                    )
                    similarity = self.video_copywriting_text_similarity(norm_text, norm_best)
                    shared_anchor = False
                    if similarity >= 0.58 or norm_text in norm_best or norm_best in norm_text or shared_anchor:
                        score = similarity * 1.8 - abs(((sub_start + sub_end) / 2.0) - ((start + end) / 2.0)) / 30.0
                        if score > best_score:
                            best_score = score
                            best_text = candidate
                            best_start = sub_start
                            best_end = sub_end
            if best_text:
                norm_text = self.normalize_video_copywriting_dialogue_match_text(
                    self.repair_video_copywriting_dialogue_text_for_export(text)
                )
                norm_best = self.normalize_video_copywriting_dialogue_match_text(
                    self.repair_video_copywriting_dialogue_text_for_export(best_text)
                )
                shared_anchor = False
                if (
                    len(norm_best) >= max(len(norm_text) - 1, 2)
                    and (
                        self.video_copywriting_text_similarity(norm_text, norm_best) >= 0.48
                        or norm_text in norm_best
                        or norm_best in norm_text
                        or shared_anchor
                    )
                ):
                    item["text"] = best_text
                    item["text_source"] = "ocr_nearby"
                    item["verbatim_allowed"] = True
                    item["asr_quality"] = max(float(item.get("asr_quality", 0.0) or 0.0), 0.95)
                    item["quality_issues"] = []
                    if best_start is not None and best_end is not None:
                        item["start"] = round(max(float(best_start), 0.0), 3)
                        item["end"] = round(max(float(best_end), float(best_start) + 0.35), 3)
            if item.get("verbatim_allowed", True) is False:
                continue
            refined.append(item)
        return refined

    def score_video_copywriting_dialogue_segment_candidate(self, segment):
        if not isinstance(segment, dict):
            return -999.0
        text = self.repair_video_copywriting_dialogue_text_for_export(segment.get("text", ""))
        norm = self.normalize_video_copywriting_dialogue_match_text(text)
        if not norm:
            return -999.0
        try:
            start = float(segment.get("start", 0.0) or 0.0)
            end = float(segment.get("end", start) or start)
        except (TypeError, ValueError):
            start = 0.0
            end = 0.0
        score = min(len(norm), 18) / 18.0
        if segment.get("text_source") == "ocr_nearby":
            score += 3.0
        if segment.get("verbatim_allowed") is False:
            score -= 4.0
        if segment.get("speaker"):
            score += 0.25
        duration = max(end - start, 0.0)
        if 0.45 <= duration <= 5.5:
            score += 0.25
        elif duration > 8.0:
            score -= 0.6
        if re.search(r"(?:[\"“”「」])", text):
            score += 0.35
        return score

    def dedupe_video_copywriting_dialogue_segments_by_quality(self, segments):
        if not segments:
            return []
        best_by_norm = {}
        order = []
        for segment in segments:
            if not isinstance(segment, dict):
                continue
            text = self.repair_video_copywriting_dialogue_text_for_export(segment.get("text", ""))
            norm = self.normalize_video_copywriting_dialogue_match_text(text)
            if not norm:
                continue
            item = dict(segment)
            item["text"] = text
            if item.get("verbatim_allowed", True) is False:
                continue
            score = self.score_video_copywriting_dialogue_segment_candidate(item)
            replaced_contained = False
            skip_contained = False
            for existing_norm in list(order):
                if existing_norm not in best_by_norm:
                    continue
                if len(norm) < 4 or len(existing_norm) < 4:
                    continue
                if norm == existing_norm or (norm not in existing_norm and existing_norm not in norm):
                    continue
                existing_score, existing_item = best_by_norm[existing_norm]
                try:
                    item_start = float(item.get("start", 0.0) or 0.0)
                    existing_start = float(existing_item.get("start", 0.0) or 0.0)
                except (TypeError, ValueError):
                    item_start = 0.0
                    existing_start = 0.0
                near_same_moment = abs(item_start - existing_start) <= 4.0
                if not near_same_moment:
                    continue
                item_better = len(norm) > len(existing_norm) or score > existing_score + 0.05
                if item_better:
                    best_by_norm.pop(existing_norm, None)
                    best_by_norm[norm] = (score, item)
                    try:
                        order[order.index(existing_norm)] = norm
                    except ValueError:
                        order.append(norm)
                    replaced_contained = True
                else:
                    skip_contained = True
                break
            if replaced_contained or skip_contained:
                continue
            current = best_by_norm.get(norm)
            if current is None:
                best_by_norm[norm] = (score, item)
                order.append(norm)
                continue
            current_score, current_item = current
            try:
                item_start = float(item.get("start", 0.0) or 0.0)
                current_start = float(current_item.get("start", 0.0) or 0.0)
            except (TypeError, ValueError):
                item_start = 0.0
                current_start = 0.0
            if score > current_score + 0.05 or (abs(score - current_score) <= 0.05 and item_start > current_start):
                best_by_norm[norm] = (score, item)
        deduped = [best_by_norm[norm][1] for norm in order if norm in best_by_norm]
        deduped.sort(key=lambda item: (float(item.get("start", 0.0) or 0.0), float(item.get("end", 0.0) or 0.0)))
        return deduped
