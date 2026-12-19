# -*- coding: utf-8 -*-
"""Layer extraction and formatting for video bucket sidecar text evidence."""

from __future__ import annotations

import re

VIDEO_COPYWRITING_BUCKET_RAW_START = "<<<RAW_RECOGNITION_START>>>"
VIDEO_COPYWRITING_BUCKET_RAW_END = "<<<RAW_RECOGNITION_END>>>"
VIDEO_COPYWRITING_BUCKET_CORRECTED_START = "<<<CORRECTED_EVIDENCE_START>>>"
VIDEO_COPYWRITING_BUCKET_CORRECTED_END = "<<<CORRECTED_EVIDENCE_END>>>"
VIDEO_COPYWRITING_BUCKET_WRITING_START = "<<<WRITING_TRACK_START>>>"
VIDEO_COPYWRITING_BUCKET_WRITING_END = "<<<WRITING_TRACK_END>>>"
VIDEO_COPYWRITING_RECOGNITION_PROMPT_CONTRACT_VERSION = "source-media-context-v7-neutral-sensitive-life-events"
VIDEO_COPYWRITING_RECOGNITION_PROMPT_CONTRACT_MARKER = (
    f"<<<RECOGNITION_PROMPT_CONTRACT:"
    f"{VIDEO_COPYWRITING_RECOGNITION_PROMPT_CONTRACT_VERSION}>>>"
)


def has_current_video_copywriting_recognition_prompt_contract(text):
    return VIDEO_COPYWRITING_RECOGNITION_PROMPT_CONTRACT_MARKER in str(text or "")


class VideoCopywritingEvidenceSidecarLayersMixin:
    def has_current_video_copywriting_recognition_prompt_contract(self, text):
        return has_current_video_copywriting_recognition_prompt_contract(text)

    def is_video_copywriting_standard_video_bucket_text(self, text):
        text = str(text or "")
        return (
            VIDEO_COPYWRITING_BUCKET_RAW_START in text
            and VIDEO_COPYWRITING_BUCKET_RAW_END in text
            and VIDEO_COPYWRITING_BUCKET_WRITING_START in text
            and VIDEO_COPYWRITING_BUCKET_WRITING_END in text
        )

    def extract_video_copywriting_video_bucket_text_layer(self, text, layer="writing"):
        text = str(text or "")
        markers = {
            "raw": (VIDEO_COPYWRITING_BUCKET_RAW_START, VIDEO_COPYWRITING_BUCKET_RAW_END),
            "corrected": (VIDEO_COPYWRITING_BUCKET_CORRECTED_START, VIDEO_COPYWRITING_BUCKET_CORRECTED_END),
            "writing": (VIDEO_COPYWRITING_BUCKET_WRITING_START, VIDEO_COPYWRITING_BUCKET_WRITING_END),
        }
        start_marker, end_marker = markers.get(str(layer or "").lower(), markers["writing"])
        layer_name = str(layer or "").lower()
        current = text
        for _depth in range(3):
            if start_marker not in current or end_marker not in current:
                return ""
            start_index = current.rfind(start_marker)
            if start_index < 0:
                return ""
            content_start = start_index + len(start_marker)
            end_index = current.find(end_marker, content_start)
            if end_index < 0:
                return ""
            extracted = self.clean_video_copywriting_ai_text(current[content_start:end_index]).strip()
            if (
                layer_name in {"raw", "corrected", "writing"}
                and self.is_video_copywriting_standard_video_bucket_text(extracted)
            ):
                nested = self.extract_video_copywriting_video_bucket_text_layer(extracted, layer_name)
                if nested:
                    return nested
            return extracted
        return ""

    def extract_valid_video_copywriting_video_bucket_recognition_raw(self, text, item=None, clip_index=None):
        if not self.is_video_copywriting_standard_video_bucket_text(text):
            return ""
        raw_text = self.extract_video_copywriting_video_bucket_text_layer(text, "raw")
        cleaned = self.clean_video_copywriting_recognition_result_text(raw_text)
        if not cleaned:
            return ""
        if " | " not in cleaned and "｜" not in cleaned:
            return ""
        if "视频桶txt伴随证据" in cleaned or "镜头 |" in cleaned:
            return ""
        if item is not None and hasattr(self, "validate_video_copywriting_clip_result_text"):
            try:
                quality = self.validate_video_copywriting_clip_result_text(cleaned, item=item, clip_index=clip_index)
            except Exception:
                quality = {"ok": True}
            if not quality.get("ok"):
                return ""
        return cleaned

    def filter_video_copywriting_bucket_entries_for_item(self, entries, item, pad_seconds=0.35):
        item = item or {}
        clip = item.get("clip") or {}
        try:
            start = float(clip.get("start_time", 0.0) or 0.0)
            end = float(clip.get("end_time", start) or start)
        except (TypeError, ValueError):
            start, end = 0.0, 0.0
        result = []
        for entry in entries or []:
            if not isinstance(entry, dict):
                continue
            try:
                entry_start = float(entry.get("start", 0.0) or 0.0)
                entry_end = float(entry.get("end", entry_start) or entry_start)
            except (TypeError, ValueError):
                continue
            if entry_end < start - pad_seconds:
                continue
            if entry_start > end + pad_seconds:
                continue
            result.append(entry)
        return result

    def format_video_copywriting_bucket_entry_time(self, entry):
        try:
            start = float((entry or {}).get("start", 0.0) or 0.0)
            end = float((entry or {}).get("end", start) or start)
        except (TypeError, ValueError):
            start, end = 0.0, 0.0
        if end < start:
            end = start
        return f"{self.format_video_copywriting_time(start)} -> {self.format_video_copywriting_time(end)}"

    def format_video_copywriting_bucket_corrected_layer(self, entries):
        lines = []
        for entry in entries or []:
            if not isinstance(entry, dict):
                continue
            visual = self.clean_video_copywriting_ai_text(
                entry.get("text") or entry.get("visual") or entry.get("sentence") or entry.get("narrative") or ""
            )
            narrative = self.clean_video_copywriting_ai_text(entry.get("narrative") or visual)
            dialogues = []
            raw_dialogues = list(entry.get("dialogues") or []) if isinstance(entry.get("dialogues"), list) else []
            raw_dialogues.extend(self.split_video_copywriting_multi_dialogue(entry.get("dialogue") or entry.get("voice") or ""))
            for dialogue in raw_dialogues:
                dialogue = self.clean_video_copywriting_ai_text(dialogue)
                if dialogue and dialogue not in dialogues:
                    dialogues.append(dialogue)
            voice = " / ".join(dialogues[:6]) if dialogues else "无明显原声对白"
            if not visual and not voice:
                continue
            lines.append(f"[{self.format_video_copywriting_bucket_entry_time(entry)}] 校正 | {visual or narrative} | {voice}")
        return "\n".join(lines).strip()

    def format_video_copywriting_bucket_writing_layer(self, entries):
        lines = []
        for entry in entries or []:
            if not isinstance(entry, dict):
                continue
            sentence = self.clean_video_copywriting_ai_text(
                entry.get("sentence") or entry.get("cut_text") or entry.get("text") or entry.get("visual") or ""
            ).strip(" 。；;|")
            if sentence and hasattr(self, "normalize_video_copywriting_story_spine_piece"):
                try:
                    sentence = self.normalize_video_copywriting_story_spine_piece(sentence, reference_text=str(entry), limit=220)
                except Exception:
                    pass
            if not sentence:
                continue
            dialogues = []
            raw_dialogues = list(entry.get("dialogues") or []) if isinstance(entry.get("dialogues"), list) else []
            raw_dialogues.extend(self.split_video_copywriting_multi_dialogue(entry.get("dialogue") or entry.get("voice") or ""))
            sentence_key = self.normalize_video_copywriting_organizer_similarity_text(sentence)
            def dialogue_body_key(value):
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

            def append_dialogue(value):
                value = str(value or "").strip()
                key = dialogue_body_key(value)
                if not value or not key:
                    return
                for index, old in enumerate(list(dialogues)):
                    old_key = dialogue_body_key(old)
                    if value == old or key == old_key:
                        return
                    if len(key) >= 6 and len(old_key) >= 6 and (key in old_key or old_key in key):
                        if len(key) > len(old_key):
                            dialogues[index] = value
                        return
                dialogues.append(value)

            for dialogue in raw_dialogues:
                dialogue = self.clean_video_copywriting_ai_text(dialogue)
                if dialogue and hasattr(self, "normalize_video_copywriting_evidence_dialogue_text"):
                    try:
                        dialogue = self.normalize_video_copywriting_evidence_dialogue_text(dialogue)
                    except Exception:
                        pass
                if not dialogue:
                    continue
                role = ""
                body = dialogue
                context_text = "；".join(
                    str(part or "")
                    for part in (
                        sentence,
                        entry.get("text"),
                        entry.get("visual"),
                        entry.get("narrative"),
                    )
                    if str(part or "").strip()
                )
                if hasattr(self, "split_video_copywriting_inline_dialogue_role"):
                    try:
                        role, body = self.split_video_copywriting_inline_dialogue_role(dialogue, reference_text=context_text)
                    except Exception:
                        role, body = "", dialogue
                if not role and hasattr(self, "infer_video_copywriting_stable_identity_from_context"):
                    try:
                        role = self.infer_video_copywriting_stable_identity_from_context(
                            "；".join(part for part in (body, context_text) if str(part or "").strip())
                        )
                    except Exception:
                        role = ""
                if role and hasattr(self, "normalize_video_copywriting_role_alias"):
                    try:
                        role = self.normalize_video_copywriting_role_alias(role, body, context_text)
                    except Exception:
                        pass
                if role and body and not getattr(self, "is_video_copywriting_invalid_dialogue_role", lambda value: False)(role):
                    dialogue = f"[{role}]{body}"
                else:
                    dialogue = body
                dialogue_key = self.normalize_video_copywriting_organizer_similarity_text(dialogue)
                if dialogue_key and dialogue_key in sentence_key:
                    continue
                append_dialogue(dialogue)
            line = f"[{self.format_video_copywriting_bucket_entry_time(entry)}] {sentence}"
            if dialogues:
                line += " 可用对白：" + " / ".join(dialogues[:4])
            lines.append(line)
        return "\n".join(lines).strip()
