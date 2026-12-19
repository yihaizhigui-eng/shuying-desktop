# -*- coding: utf-8 -*-
"""Video copywriting dialogue evidence matching and restoration."""

from __future__ import annotations

import difflib
import re

class VideoCopywritingDialogueEvidenceMatchMixin:

    def find_video_copywriting_complete_dialogue_evidence_match(self, body, evidence, role=""):
        body_norm = self.normalize_video_copywriting_dialogue_match_text(body)
        if not body_norm:
            return None
        role = self.clean_video_copywriting_speaker_hint(role)
        best = None
        best_score = 0.0
        for item in evidence or []:
            ev_norm = str((item or {}).get("norm") or "")
            if not ev_norm:
                ev_text = str(
                    (item or {}).get("dialogue")
                    or (item or {}).get("text")
                    or (item or {}).get("quote")
                    or ""
                )
                ev_norm = self.normalize_video_copywriting_dialogue_match_text(ev_text)
            if not ev_norm:
                continue
            speaker = self.clean_video_copywriting_speaker_hint(
                (item or {}).get("speaker", "")
                or (item or {}).get("role", "")
                or (item or {}).get("speaker_name", "")
            )
            role_is_specific = bool(role and not self.is_video_copywriting_invalid_dialogue_role(role))
            speaker_is_specific = bool(
                speaker
                and speaker != "未确认"
                and not self.is_video_copywriting_invalid_dialogue_role(speaker)
            )
            role_mismatch = bool(role_is_specific and (not speaker_is_specific or role != speaker))
            if role_mismatch:
                continue
            if body_norm == ev_norm:
                return item
            if len(body_norm) >= 6 and body_norm in ev_norm:
                source_text = str(
                    (item or {}).get("dialogue")
                    or (item or {}).get("text")
                    or (item or {}).get("quote")
                    or ""
                )
                source_norms = [
                    self.normalize_video_copywriting_dialogue_match_text(part)
                    for part in re.split(r"(?:/|／|\n|\\n)+", source_text)
                ]
                if body_norm in {part for part in source_norms if part}:
                    return item
            if len(ev_norm) >= 5 and body_norm.startswith(ev_norm) and len(body_norm) > len(ev_norm) + 4:
                return item
            if len(body_norm) >= 2 and ev_norm.endswith(body_norm) and len(ev_norm) > len(body_norm):
                score = min(0.98, 0.86 + len(body_norm) / max(len(ev_norm), 1) * 0.12)
            elif len(ev_norm) >= 3 and ev_norm in body_norm:
                score = len(ev_norm) / max(len(body_norm), 1)
            elif len(body_norm) >= 3 and body_norm in ev_norm:
                score = len(body_norm) / max(len(ev_norm), 1) * 0.84
            else:
                score = difflib.SequenceMatcher(None, body_norm, ev_norm, autojunk=False).ratio()
            if score > best_score:
                best_score = score
                best = item
        return best if best_score >= 0.84 else None
