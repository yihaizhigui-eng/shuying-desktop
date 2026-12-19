# -*- coding: utf-8 -*-
"""Identity-context conflict checks for video copywriting clip results."""

from __future__ import annotations

import math
import re


class VideoCopywritingEvidenceResultIdentityMixin:
    def get_video_copywriting_result_unit_kind(self, item):
        try:
            unit_kind = str(self.get_video_copywriting_unit_kind(item) or "").strip()
        except Exception:
            unit_kind = ""
        if not unit_kind and isinstance(item, dict):
            unit_kind = str(
                item.get("kind")
                or ((item.get("clip") or {}).get("kind") if isinstance(item.get("clip"), dict) else "")
                or ""
            ).strip()
        return unit_kind

    def get_video_copywriting_clip_bounds_from_item(self, item):
        clip = (item or {}).get("clip") or {}
        try:
            start = float(clip.get("start_time", 0.0) or 0.0)
        except (TypeError, ValueError):
            start = 0.0
        try:
            end = float(clip.get("end_time", start) or start)
        except (TypeError, ValueError):
            end = start
        if end < start:
            end = start
        return start, end

    def get_video_copywriting_min_timeline_lines_for_result(self, item, clip_span):
        if self.get_video_copywriting_result_unit_kind(item) != "story_bucket":
            return 0
        if clip_span >= 160:
            return max(10, min(36, int(math.ceil(clip_span / 14.0))))
        if clip_span >= 80:
            return max(6, min(14, int(math.ceil(clip_span / 16.0))))
        if clip_span >= 60:
            return max(4, int(math.ceil(clip_span / 18.0)))
        if clip_span >= 40:
            return 3
        return 0

    def find_video_copywriting_identity_context_conflict(self, text, item=None):
        evidence_text = "\n".join(
            part
            for part in [
                str((item or {}).get("subtitle_text") or "").strip() if isinstance(item, dict) else "",
                str((item or {}).get("audio_text") or "").strip() if isinstance(item, dict) else "",
                str(text or "").strip(),
            ]
            if part
        )
        if not evidence_text:
            return ""
        target_markers = []
        marker_patterns = (
            r"(?:马上|立刻|现在)?抓(?P<target>[\u4e00-\u9fffA-Za-z0-9]{1,8})来见我",
            r"查一下(?P<target>[\u4e00-\u9fffA-Za-z0-9]{1,8})在哪",
        )
        for raw_line in evidence_text.splitlines():
            line = str(raw_line or "").strip()
            if not line:
                continue
            parsed = self.parse_video_copywriting_timeline_line(line)
            marker_time = None
            if parsed:
                marker_time = self.parse_video_copywriting_srt_time(parsed.get("start"))
                marker_source = parsed.get("raw") or line
            else:
                marker_source = line
            compact_marker = re.sub(r"\s+", "", marker_source)
            for pattern in marker_patterns:
                match = re.search(pattern, compact_marker)
                if not match:
                    continue
                target = str(match.group("target") or "").strip(" ，,。.!！?？：:")
                if 1 <= len(target) <= 8 and not re.fullmatch(r"(?:这个|那个|他们|我们|你们|一下|哪里|哪儿)", target):
                    target_markers.append((target, marker_time))
        if not target_markers:
            return ""

        for target, marker_time in target_markers:
            if marker_time is None:
                continue
            actor_like_lines = []
            for raw_line in str(text or "").splitlines():
                parsed = self.parse_video_copywriting_timeline_line(raw_line)
                if not parsed:
                    continue
                start_seconds = self.parse_video_copywriting_srt_time(parsed.get("start"))
                if marker_time is not None and start_seconds > marker_time + 1.0:
                    continue
                raw = str(parsed.get("raw") or raw_line or "")
                compact = re.sub(r"\s+", "", raw)
                if target not in compact:
                    continue
                if re.search(rf"(?:抓|找|查|带|叫|喊|寻找){re.escape(target)}|{re.escape(target)}在哪|{re.escape(target)}来见我", compact):
                    continue
                actor_pattern = rf"{re.escape(target)}(?:[：:]|在|把|抢|拉|站|看|拍|追|抱|说|问|走|喝|阻止|抢过|试图|满脸|痛苦|撞|坐|闭)"
                if re.search(actor_pattern, compact):
                    actor_like_lines.append(raw.strip())
            if len(actor_like_lines) >= 2:
                return f"人物归因冲突：证据显示要去找/抓“{target}”，但识别结果提前把“{target}”当成现场行动人物"
        return ""
