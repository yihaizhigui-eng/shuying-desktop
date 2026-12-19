# -*- coding: utf-8 -*-
"""Dialogue check chunk splitting helpers."""

from __future__ import annotations

import math


# This is a per-request evidence budget, not a request-count setting.  The
# actual number of requests is calculated from the current subtitle content.
DIALOGUE_REVIEW_SOURCE_CHAR_BUDGET = 12000


def configure_dialogue_ai_review_chunks_dependencies(**_deps):
    return None


class DialogueCheckAIReviewChunksMixin:
    @staticmethod
    def _dialogue_text_char_count(lines):
        return sum(len(str(line or "")) + 1 for line in lines or [])

    def _dialogue_review_batch_count(self, *texts):
        total_chars = sum(
            self._dialogue_text_char_count(self.clean_subtitle_lines(text))
            for text in texts
            if str(text or "").strip()
        )
        return max(1, math.ceil(total_chars / DIALOGUE_REVIEW_SOURCE_CHAR_BUDGET))

    def split_dialogue_text_chunks(self, text, char_limit=None, *, chunk_count=None):
        lines = self.clean_subtitle_lines(text)
        if not lines:
            plain = str(text or "").strip()
            return [{"start": 1, "end": 1, "text": plain}] if plain else []

        if chunk_count is not None:
            requested_count = max(1, int(chunk_count))
            chunk_count = min(requested_count, len(lines))
            total_chars = self._dialogue_text_char_count(lines)
            chunks = []
            start_index = 0
            for chunk_index in range(chunk_count):
                remaining_chunks = chunk_count - chunk_index
                if remaining_chunks <= 1:
                    end_index = len(lines)
                else:
                    target_chars = total_chars / remaining_chunks
                    end_index = start_index + 1
                    current_chars = len(lines[start_index]) + 1
                    max_end_index = len(lines) - (remaining_chunks - 1)
                    while end_index < max_end_index:
                        next_chars = len(lines[end_index]) + 1
                        if current_chars >= target_chars:
                            break
                        if abs(current_chars + next_chars - target_chars) > abs(current_chars - target_chars):
                            break
                        current_chars += next_chars
                        end_index += 1
                chunks.append(
                    {
                        "start": start_index + 1,
                        "end": end_index,
                        "text": "\n".join(lines[start_index:end_index]),
                    }
                )
                total_chars -= self._dialogue_text_char_count(lines[start_index:end_index])
                start_index = end_index
            return chunks

        char_limit = max(1, int(char_limit or DIALOGUE_REVIEW_SOURCE_CHAR_BUDGET))

        chunks = []
        current = []
        current_len = 0
        start_line = 1
        for index, line in enumerate(lines, 1):
            line_len = len(line) + 1
            if current and current_len + line_len > char_limit:
                chunks.append({"start": start_line, "end": index - 1, "text": "\n".join(current)})
                current = [line]
                current_len = line_len
                start_line = index
            else:
                current.append(line)
                current_len += line_len
        if current:
            chunks.append({"start": start_line, "end": start_line + len(current) - 1, "text": "\n".join(current)})
        return chunks

    def build_dialogue_chunk_pairs(self, video_text, txt_text, audio_text=""):
        batch_count = self._dialogue_review_batch_count(video_text, txt_text, audio_text)
        video_chunks = self.split_dialogue_text_chunks(video_text, chunk_count=batch_count)
        txt_chunks = self.split_dialogue_text_chunks(txt_text, chunk_count=batch_count)
        audio_chunks = (
            self.split_dialogue_text_chunks(audio_text, chunk_count=batch_count)
            if str(audio_text or "").strip()
            else []
        )
        audio_repair_candidates = self.build_dialogue_asr_repair_candidates(audio_text, video_text, txt_text)
        total = max(len(video_chunks), len(txt_chunks), len(audio_chunks), 1)
        pairs = []
        for index in range(total):
            audio_part = audio_chunks[index] if index < len(audio_chunks) else {"start": 0, "end": 0, "text": ""}
            repair_candidates = self.filter_dialogue_asr_repair_candidates_for_range(
                audio_repair_candidates,
                audio_part.get("start", 0),
                audio_part.get("end", 0),
            )
            pairs.append(
                {
                    "index": index + 1,
                    "total": total,
                    "video": video_chunks[index] if index < len(video_chunks) else {"start": 0, "end": 0, "text": ""},
                    "txt": txt_chunks[index] if index < len(txt_chunks) else {"start": 0, "end": 0, "text": ""},
                    "audio": audio_part,
                    "audio_repair": {
                        "candidates": repair_candidates,
                        "text": self.format_dialogue_asr_repair_candidates(repair_candidates),
                        "total_candidates": len(audio_repair_candidates),
                    },
                }
            )
        return pairs
