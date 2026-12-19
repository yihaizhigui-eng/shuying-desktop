# -*- coding: utf-8 -*-
"""Video copywriting increment ratio estimation and markup helpers."""

from __future__ import annotations

import re

class VideoCopywritingIncrementRatioMixin:

    def strip_video_copywriting_increment_work_marks(self, text):
        raw_lines = str(text or "").splitlines()
        output = []
        index = 0
        while index < len(raw_lines):
            raw_line = raw_lines[index]
            line = self.clean_wash_line_spacing(raw_line)
            if self.is_increment_label_line(line):
                block = [raw_line]
                open_bold = self.increment_line_has_unclosed_bold(raw_line)
                inline_body = self.get_increment_label_inline_body(line)
                continue_after_inline = self.increment_inline_body_needs_continuation(raw_line)
                index += 1
                while index < len(raw_lines):
                    next_line = self.clean_wash_line_spacing(raw_lines[index])
                    if not next_line or self.is_increment_label_line(next_line) or re.match(r"^\[[^\]]+\]", next_line):
                        break
                    if inline_body and not open_bold and not continue_after_inline:
                        break
                    block.append(raw_lines[index])
                    index += 1
                    if open_bold and self.line_closes_increment_bold(block[-1]):
                        break
                    if re.search(r"[。！？!?；;]$", next_line):
                        break
                body_lines = []
                for block_line in block:
                    clean_line = self.clean_wash_line_spacing(block_line)
                    match = self.match_increment_label_line(clean_line)
                    if match:
                        clean_line = match.group(1)
                    clean_line = self.clean_wash_line_spacing(clean_line).lstrip("：:，,、")
                    if clean_line:
                        body_lines.append(clean_line)
                if body_lines:
                    output.extend(body_lines)
                continue
            output.append(line)
            index += 1
        cleaned = "\n".join(output)
        cleaned = cleaned.replace("**", "")
        cleaned = re.sub(
            r"(?m)^\s*\[(?!(?:增量判断|增量占比|增量统计|增量说明|增量审查)[^\]]*\])"
            r"(?:增量(?:[：:][^\]]*)?|[^\]\n]{0,30}增量[^\]\n]{0,30})\]\s*",
            "",
            cleaned,
        )
        return cleaned.strip()

    def calculate_video_copywriting_increment_ratio_best_effort(self, api, model, text):
        ratio = None
        selected_model = str(model or "").strip()
        if not selected_model:
            try:
                provider = self.get_active_ai_provider_settings()
                selected_model = self.resolve_ai_runtime_model(self.video_copywriting_chat_model_var.get().strip(), provider)
                if not selected_model:
                    selected_model = self.resolve_ai_runtime_model(self.dialogue_model_var.get().strip(), provider)
                if not selected_model:
                    selected_model = self.get_saved_ai_model("aggregator", fallback=False)
            except Exception:
                selected_model = ""
        try:
            ratio = (
                self.calculate_wash_increment_ratio_by_ai(
                    api,
                    selected_model,
                    text,
                    task_kind="video_copywriting_increment_ratio",
                )
                if selected_model
                else None
            )
        except Exception:
            ratio = None
        return ratio
