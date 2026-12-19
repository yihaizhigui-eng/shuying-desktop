# -*- coding: utf-8 -*-
"""AI gateway response text extraction helpers."""

from __future__ import annotations

import json

from shuying_app.services.output_length_control import strip_output_length_control_sentinel


def _is_structured_json_text(text):
    stripped = str(text or "").lstrip()
    if not stripped or stripped[0] not in "{[":
        return False
    try:
        parsed = json.loads(stripped)
    except (TypeError, json.JSONDecodeError):
        return False
    return isinstance(parsed, (dict, list))


def normalize_ai_visible_newline_artifacts(text):
    current = strip_output_length_control_sentinel(str(text or ""))
    if not current or "\\" not in current:
        return current
    if _is_structured_json_text(current):
        return current
    return (
        current.replace("\\r\\n", "\n")
        .replace("\\n", "\n")
        .replace("\\r", "\n")
    )


class AggregateAIAPIExtractMixin:
    def _extract_text_from_content(self, content):
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, str):
                    parts.append(item)
                elif isinstance(item, dict):
                    item_type = str(item.get("type") or "").strip().lower()
                    if (
                        "thinking" in item_type
                        or "reasoning" in item_type
                        or "analysis" in item_type
                    ):
                        continue
                    value = item.get("text") or item.get("content")
                    if isinstance(value, str):
                        parts.append(value)
            return "".join(parts)
        return ""

    def _extract_text_from_choice(self, choice):
        if not isinstance(choice, dict):
            return ""
        message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
        delta = choice.get("delta") if isinstance(choice.get("delta"), dict) else {}
        for source in (message, delta, choice):
            content = source.get("content") if isinstance(source, dict) else None
            text = self._extract_text_from_content(content)
            if text:
                return text
        text = choice.get("text")
        return text if isinstance(text, str) else ""

    @staticmethod
    def _extract_native_message_text(content):
        """Read visible text blocks from an Anthropic Messages response.

        Native Claude responses put hidden thinking and visible text in the
        same top-level ``content`` array.  Only ``text`` blocks are customer
        output; thinking blocks must never leak into the result.
        """

        if not isinstance(content, list):
            return ""
        parts = []
        for block in content:
            if not isinstance(block, dict):
                continue
            if str(block.get("type") or "").strip().lower() != "text":
                continue
            text = block.get("text")
            if isinstance(text, str) and text:
                parts.append(text)
        return "".join(parts)

    def extract_text_raw(self, response):
        """Extract visible response text without rewriting its characters."""

        if hasattr(response, "model_dump"):
            response = response.model_dump()
        elif not isinstance(response, dict) and hasattr(response, "choices"):
            try:
                return self._extract_text_from_content(response.choices[0].message.content)
            except (AttributeError, IndexError, TypeError):
                return ""
        if isinstance(response, dict):
            choices = response.get("choices")
            if isinstance(choices, list):
                for choice in choices:
                    text = self._extract_text_from_choice(choice)
                    if text:
                        return text
            text = response.get("output_text")
            if isinstance(text, str) and text:
                return text
            text = response.get("text")
            if isinstance(text, str) and text:
                return text
            text = self._extract_native_message_text(response.get("content"))
            if text:
                return text
        return ""

    def extract_text(self, response):
        return normalize_ai_visible_newline_artifacts(self.extract_text_raw(response))

    def extract_response_text(self, response):
        if isinstance(response, dict):
            output_text = response.get("output_text")
            if output_text:
                return normalize_ai_visible_newline_artifacts(output_text)
            output = response.get("output", [])
            if isinstance(output, list):
                parts = []
                for item in output:
                    for content in (item.get("content") or []) if isinstance(item, dict) else []:
                        content_type = str(content.get("type") or "").strip().lower() if isinstance(content, dict) else ""
                        if (
                            isinstance(content, dict)
                            and not (
                                "thinking" in content_type
                                or "reasoning" in content_type
                                or "analysis" in content_type
                            )
                            and content.get("text")
                        ):
                            parts.append(content["text"])
                return normalize_ai_visible_newline_artifacts("\n".join(parts))
        return ""
