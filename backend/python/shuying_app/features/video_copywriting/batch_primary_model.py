# -*- coding: utf-8 -*-
"""Story bucket model escalation helpers for primary batch recognition."""

from __future__ import annotations


class VideoCopywritingBatchPrimaryModelMixin:
    def should_escalate_video_copywriting_story_bucket_model(self, low_quality):
        quality = dict(low_quality or {})
        if not quality:
            return False
        reasons = {
            str((item or {}).get("reason") or "").strip()
            for item in quality.values()
            if isinstance(item, dict)
        }
        escalation_reasons = {
            "timeline_too_sparse_for_story_bucket",
            "repeated_visual_content",
            "low_event_node_coverage",
            "missing_audio_dialogue_overlap",
            "identity_context_conflict",
            "generic_summary",
            "missing_timeline_lines",
            "video_unreadable_or_unconfirmed",
        }
        return bool(reasons & escalation_reasons)

    def choose_video_copywriting_story_bucket_escalation_model(self, current_model, task_id=None):
        allow_switch = getattr(self, "should_allow_video_copywriting_recognition_model_switch", None)
        if callable(allow_switch) and not allow_switch():
            return ""
        current = str(current_model or "").strip()
        current_key = current.lower()
        candidates = self.get_video_copywriting_recognition_model_candidates(current)

        def strength_key(model):
            text = str(model or "").lower()
            normalized = "".join(ch if ch.isalnum() else "-" for ch in text).strip("-")
            tokens = {part for part in normalized.split("-") if part}
            is_lite = bool(tokens & {"lite", "mini", "compact"})
            if "codex" in text:
                tier = 99
            elif "5.5" in text or ("gemini-3.1" in text and "pro" in tokens) or ("pro" in tokens and not is_lite):
                tier = 0
            elif "gpt-5" in text or "gemini-3" in text:
                tier = 1
            elif "gpt-4.1" in text or "gpt-4o" in text or "qwen" in text:
                tier = 2
            elif "flash" in text and "lite" not in text:
                tier = 3
            else:
                tier = 4
            if is_lite:
                tier += 5
            return (tier, len(text), text)

        current_strength = strength_key(current)
        alternatives = [
            model
            for model in candidates
            if str(model or "").strip()
            and str(model or "").strip().lower() != current_key
            and strength_key(model) < current_strength
            and not self.should_avoid_video_copywriting_model(model)
        ]
        if not alternatives:
            return ""
        alternatives.sort(key=strength_key)
        return alternatives[0]
