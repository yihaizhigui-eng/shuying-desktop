# -*- coding: utf-8 -*-
"""Raw video bucket text evidence construction."""

from __future__ import annotations

import re


class VideoCopywritingEvidenceSidecarRawMixin:
    def build_video_copywriting_video_bucket_raw_text_evidence(self, item):
        item = item or {}
        clip = item.get("clip") or {}
        try:
            start = float(clip.get("start_time", 0.0) or 0.0)
            end = float(clip.get("end_time", start) or start)
        except (TypeError, ValueError):
            start, end = 0.0, 0.0
        bucket_start = start

        def rel_time(value):
            try:
                value = float(value or 0.0)
            except (TypeError, ValueError):
                value = bucket_start
            return self.format_video_copywriting_time(max(value - bucket_start, 0.0))

        def compact_bucket_text(value, allow_dialogue=False):
            text = self.clean_video_copywriting_ai_text(value)
            text = re.sub(r"^\[[0-9:.]+\s*->\s*[0-9:.]+\]\s*", "", text).strip()
            text = re.sub(r"\b(?:visual_cluster|semantic_cluster|source|frames|OCR_low|ASR)\s*[:：][^，。；|]*", "", text, flags=re.IGNORECASE)
            text = re.sub(r"\b(?:ASR|OCR|COR|OCR_low)\b", "", text, flags=re.IGNORECASE)
            text = re.sub(r"\s*\|\s*", "，", text)
            text = re.sub(r"\s+", " ", text).strip(" ，,；;。")
            if not text:
                return ""
            if allow_dialogue:
                return text[:160]
            if self.is_video_copywriting_ocr_noise_text(text, strong_only=True):
                return ""
            return text[:220]

        lines = []
        for node in [node for node in list(item.get("event_nodes") or []) if isinstance(node, dict)][:90]:
            try:
                node_start = float(node.get("start", start) or start)
                node_end = float(node.get("end", node_start) or node_start)
            except (TypeError, ValueError):
                node_start, node_end = start, start
            if node_end < node_start:
                node_end = node_start
            text, _org, visual, narrative = self.build_video_copywriting_project_text_from_event_node(node, [])
            frame_reasons = []
            for frame in list(node.get("frame_refs") or [])[:3]:
                if not isinstance(frame, dict):
                    continue
                reason = compact_bucket_text(frame.get("reason") or "")
                if reason and reason not in frame_reasons:
                    frame_reasons.append(reason)
            visual_text = compact_bucket_text(visual or text or narrative) or "；".join(frame_reasons[:2])
            if not visual_text:
                visual_text = "镜头继续推进人物行动与剧情变化"
            dialogue_parts = []
            for raw_line in list(node.get("dialogue_asr") or [])[:4]:
                dialogue = compact_bucket_text(raw_line, allow_dialogue=True)
                if dialogue and dialogue not in dialogue_parts:
                    dialogue_parts.append(dialogue)
            if not dialogue_parts:
                for raw_line in list(node.get("ocr_check_low") or [])[:2]:
                    dialogue = compact_bucket_text(raw_line, allow_dialogue=True)
                    if dialogue and dialogue not in dialogue_parts:
                        dialogue_parts.append(dialogue)
            voice_text = " / ".join(f"“{line}”" for line in dialogue_parts[:4]) if dialogue_parts else "无明显对白"
            lines.append(
                f"[{rel_time(node_start)} -> {rel_time(node_end)}] 镜头 | {visual_text or '镜头继续推进'} | {voice_text}"
            )

        if not lines:
            scene_lines = []
            for scene_index, scene in enumerate(clip.get("scenes") or [], 1):
                try:
                    scene_start = float(scene.get("start_time", start) or start)
                    scene_end = float(scene.get("end_time", scene_start) or scene_start)
                except (AttributeError, TypeError, ValueError):
                    continue
                scene_lines.append(
                    f"[{rel_time(scene_start)} -> {rel_time(scene_end)}] 镜头 | 镜头{scene_index:02d}继续推进 | 无明显对白"
                )
                if len(scene_lines) >= 60:
                    break
            lines.extend(scene_lines)

        if not lines:
            lines.append(f"[00:00.000 -> {rel_time(max(end, start))}] 镜头 | 视频桶画面连续推进 | 无明显对白")

        return "\n\n".join(lines).strip()
