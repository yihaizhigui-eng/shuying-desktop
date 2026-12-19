# -*- coding: utf-8 -*-
"""Video copywriting prewrite user instruction overrides."""

from __future__ import annotations


class VideoCopywritingPrewriteReviewOverridesMixin:
    def build_video_copywriting_lightweight_prewrite_review(self, chat_context=None, summary=""):
        chat_context = chat_context if isinstance(chat_context, dict) else {}
        recognized_text = str(chat_context.get("recognized_text") or self.video_copywriting_last_result or "").strip()
        confirmed_roles = self.extract_video_copywriting_confirmed_role_names(recognized_text)
        current_roles = []
        for role in confirmed_roles + self.extract_video_copywriting_dialogue_roles(recognized_text):
            normalized = self.normalize_video_copywriting_role_alias(role, recognized_text, recognized_text)
            normalized = self.clean_video_copywriting_speaker_hint(normalized)
            if normalized and normalized not in current_roles and not self.is_video_copywriting_invalid_dialogue_role(normalized):
                current_roles.append(normalized)
        aliases = {}
        for role in self.extract_video_copywriting_dialogue_roles(recognized_text):
            normalized = self.normalize_video_copywriting_role_alias(role, recognized_text, recognized_text)
            if (
                normalized
                and normalized != role
                and not self.is_video_copywriting_invalid_dialogue_role(normalized)
            ):
                aliases[role] = normalized
        suspicious = []
        for role in self.extract_video_copywriting_dialogue_roles(recognized_text):
            if self.is_unknown_dialogue_role(role) or self.is_video_copywriting_invalid_dialogue_role(role):
                suspicious.append({"role": role, "reason": "统称、占位或不可用角色名", "suggest": ""})
        title = self.get_video_copywriting_role_lookup_title(chat_context)
        return {
            "title": title,
            "role_context": {"title": title, "snippets": [], "roles": current_roles},
            "verified_roles": current_roles,
            "suspicious_roles": suspicious[:24],
            "role_aliases": aliases,
            "instruction_overrides": [],
            "confidence": 0.25 if current_roles else 0.0,
            "source_summary": summary or "已从本地识别证据整理角色候选。",
            "current_roles": current_roles,
            "lightweight": True,
        }
