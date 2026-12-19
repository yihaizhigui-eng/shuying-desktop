# -*- coding: utf-8 -*-
"""AI gateway SSE chat response parser."""

from __future__ import annotations

import json
from shuying_app.services.ai_errors import (
    AINoVisibleTextError,
    AIPermanentError,
    AIReasoningBudgetExhaustedError,
    redact_ai_secret,
)

class AggregateAIAPISSEMixin:
    @staticmethod
    def stream_content_satisfies_declared_json_schema(content, payload):
        """Return True only when a missing terminal finish still has a full JSON body."""

        text = str(content or "").strip()
        if not text or not isinstance(payload, dict):
            return False
        response_format = payload.get("response_format")
        if not isinstance(response_format, dict):
            return False
        if str(response_format.get("type") or "").strip().lower() != "json_schema":
            return False
        json_schema = response_format.get("json_schema")
        if not isinstance(json_schema, dict):
            return False
        schema = json_schema.get("schema")
        if not isinstance(schema, dict):
            return False
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError, json.JSONDecodeError):
            return False
        if not isinstance(parsed, dict):
            return False
        required = schema.get("required")
        if isinstance(required, list):
            for key in required:
                if str(key or "") not in parsed:
                    return False
        return True

    @staticmethod
    def sse_payload_with_event_type(payload, event_type):
        """Attach an SSE ``event:`` name when the JSON body omits ``type``.

        Anthropic's native stream uses both the event header and a matching
        payload type.  Some compatible gateways preserve only the header, so
        normalize it before the common text/reasoning parser sees the event.
        """

        if not isinstance(payload, dict) or payload.get("type"):
            return payload
        event_type = str(event_type or "").strip()
        if not event_type:
            return payload
        normalized = dict(payload)
        normalized["type"] = event_type
        return normalized

    def sse_chat_payload_error_message(self, payload):
        """Extract a safe terminal SSE error from an official ``event:error``.

        Anthropic sends an ``error`` event inside an already-started stream.
        It is not an empty completion and cannot be retried as a schema or
        transport fallback, even if text deltas arrived earlier in the same
        response.
        """

        if not isinstance(payload, dict):
            return ""
        event_type = str(payload.get("type") or "").strip().lower()
        if event_type != "error":
            return ""
        try:
            serialized = json.dumps(payload, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            serialized = str(payload)
        extractor = getattr(self, "error_message_extractor", None)
        if callable(extractor):
            try:
                message = str(extractor(serialized) or "").strip()
            except Exception:
                message = ""
            if message:
                return message
        error = payload.get("error")
        if isinstance(error, dict):
            for key in ("message", "detail", "code", "type"):
                value = error.get(key)
                if value:
                    return redact_ai_secret(value)
        for key in ("message", "detail", "error"):
            value = payload.get(key)
            if isinstance(value, str) and value:
                return redact_ai_secret(value)
        return "stream error"

    def extract_sse_chat_payload_finish_metadata(self, payload):
        if not isinstance(payload, dict):
            return {}
        metadata = {}
        choices = payload.get("choices")
        if isinstance(choices, list):
            for choice in choices:
                if not isinstance(choice, dict):
                    continue
                finish_reason = choice.get("finish_reason")
                if finish_reason is not None:
                    metadata["finish_reason"] = finish_reason
                for key in ("finish_details", "native_finish_reason", "safety_ratings"):
                    if key in choice and choice.get(key) is not None:
                        metadata[key] = choice.get(key)
                break
        event_type = str(payload.get("type") or "").strip().lower()
        delta = payload.get("delta") if isinstance(payload.get("delta"), dict) else {}
        if event_type == "message_delta":
            stop_reason = delta.get("stop_reason")
            if stop_reason is not None:
                metadata["finish_reason"] = (
                    "length" if str(stop_reason).strip().lower() == "max_tokens" else stop_reason
                )
        if payload.get("finish_reason") is not None:
            metadata["finish_reason"] = payload.get("finish_reason")
        for key in ("usage", "model", "id", "object", "created"):
            if key in payload and payload.get(key) is not None:
                metadata[key] = payload.get(key)
        return metadata

    def sse_chat_payload_has_reasoning(self, payload):
        """Whether an SSE event contains hidden reasoning, never visible copy."""

        if not isinstance(payload, dict):
            return False

        def source_has_reasoning(source):
            if not isinstance(source, dict):
                return False
            for key in ("reasoning_content", "reasoning", "thinking", "analysis"):
                value = source.get(key)
                if isinstance(value, str) and value:
                    return True
                if isinstance(value, list) and value:
                    return True
            event_type = str(source.get("type") or "").strip().lower()
            return (
                event_type in {
                    "thinking",
                    "redacted_thinking",
                    "reasoning",
                    "thinking_delta",
                    "reasoning_delta",
                    "signature_delta",
                }
                or "thinking" in event_type
                or "reasoning" in event_type
            )

        def content_has_reasoning(content):
            if isinstance(content, dict):
                content = [content]
            if not isinstance(content, list):
                return False
            return any(source_has_reasoning(block) for block in content)

        if (
            source_has_reasoning(payload)
            or source_has_reasoning(payload.get("delta"))
            or content_has_reasoning(payload.get("content"))
            or content_has_reasoning(payload.get("content_block"))
            or content_has_reasoning(payload.get("output"))
        ):
            return True
        choices = payload.get("choices")
        if isinstance(choices, list):
            for choice in choices:
                if not isinstance(choice, dict):
                    continue
                delta = choice.get("delta") if isinstance(choice.get("delta"), dict) else {}
                message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
                if (
                    source_has_reasoning(choice)
                    or source_has_reasoning(delta)
                    or source_has_reasoning(message)
                    or content_has_reasoning(choice.get("content"))
                    or content_has_reasoning(delta.get("content"))
                    or content_has_reasoning(message.get("content"))
                ):
                    return True
        return False

    @staticmethod
    def extract_sse_chat_payload_reasoning_delta(payload):
        if not isinstance(payload, dict):
            return ""
        chunks = []

        def append_from(source):
            if not isinstance(source, dict):
                return
            for key in ("reasoning_content", "reasoning", "thinking", "analysis"):
                value = source.get(key)
                if isinstance(value, str) and value:
                    chunks.append(value)

        event_type = str(payload.get("type") or "").strip().lower()
        native_delta = payload.get("delta") if isinstance(payload.get("delta"), dict) else {}
        if event_type == "content_block_delta":
            delta_type = str(native_delta.get("type") or "").strip().lower()
            if "thinking" in delta_type or "reasoning" in delta_type:
                value = native_delta.get("thinking") or native_delta.get("text")
                if isinstance(value, str) and value:
                    chunks.append(value)
        choices = payload.get("choices")
        if isinstance(choices, list):
            for choice in choices:
                if not isinstance(choice, dict):
                    continue
                append_from(choice.get("delta"))
                append_from(choice.get("message"))
                append_from(choice)
        return "".join(chunks)

    @staticmethod
    def extract_sse_chat_payload_tool_call_deltas(payload):
        if not isinstance(payload, dict):
            return []
        deltas = []

        def append_call(call, position, choice_index=0):
            if not isinstance(call, dict):
                return
            function = call.get("function") if isinstance(call.get("function"), dict) else call
            arguments = function.get("arguments")
            if isinstance(arguments, dict):
                arguments = json.dumps(arguments, ensure_ascii=False, separators=(",", ":"))
            deltas.append(
                {
                    "choice_index": choice_index,
                    "index": call.get("index", position),
                    "id": str(call.get("id") or call.get("call_id") or ""),
                    "name": str(function.get("name") or ""),
                    "arguments": str(arguments or ""),
                }
            )

        choices = payload.get("choices")
        if isinstance(choices, list):
            for choice_index, choice in enumerate(choices):
                if not isinstance(choice, dict):
                    continue
                for source in (choice.get("delta"), choice.get("message")):
                    if not isinstance(source, dict):
                        continue
                    calls = source.get("tool_calls")
                    if isinstance(calls, list):
                        for position, call in enumerate(calls):
                            append_call(call, position, choice_index)
                    function_call = source.get("function_call")
                    if isinstance(function_call, dict):
                        append_call(function_call, 0, choice_index)

        event_type = str(payload.get("type") or "").strip().lower()
        if event_type == "content_block_start":
            block = payload.get("content_block") if isinstance(payload.get("content_block"), dict) else {}
            if str(block.get("type") or "").strip().lower() == "tool_use":
                native_call = dict(block)
                native_call["index"] = payload.get("index", 0)
                native_input = block.get("input")
                native_call["arguments"] = native_input if native_input else ""
                append_call(native_call, int(payload.get("index", 0) or 0))
        elif event_type == "content_block_delta":
            native_delta = payload.get("delta") if isinstance(payload.get("delta"), dict) else {}
            if str(native_delta.get("type") or "").strip().lower() == "input_json_delta":
                append_call(
                    {
                        "index": payload.get("index", 0),
                        "arguments": native_delta.get("partial_json") or "",
                    },
                    int(payload.get("index", 0) or 0),
                )
        return deltas

    def extract_sse_chat_payload_delta(self, payload):
        if not isinstance(payload, dict):
            return ""
        chunks = []
        event_type = str(payload.get("type") or "").strip().lower()
        native_delta = payload.get("delta") if isinstance(payload.get("delta"), dict) else {}
        if event_type == "content_block_delta" and str(native_delta.get("type") or "").strip().lower() == "text_delta":
            text_piece = native_delta.get("text")
            if isinstance(text_piece, str) and text_piece:
                chunks.append(text_piece)
        choices = payload.get("choices")
        if isinstance(choices, list):
            for choice in choices:
                if not isinstance(choice, dict):
                    continue
                delta = choice.get("delta") if isinstance(choice.get("delta"), dict) else {}
                message = choice.get("message") if isinstance(choice.get("message"), dict) else {}
                for source in (delta, message, choice):
                    content = source.get("content") if isinstance(source, dict) else None
                    if isinstance(content, str) and content:
                        chunks.append(content)
                    elif isinstance(content, list):
                        for part in content:
                            if isinstance(part, dict):
                                part_type = str(part.get("type") or "").strip().lower()
                                if (
                                    "thinking" in part_type
                                    or "reasoning" in part_type
                                    or "analysis" in part_type
                                    or part_type in {
                                        "signature",
                                        "signature_delta",
                                        "input_json",
                                        "input_json_delta",
                                        "tool_use",
                                        "tool_call",
                                    }
                                ):
                                    continue
                                value = part.get("text") or part.get("content")
                                if isinstance(value, str) and value:
                                    chunks.append(value)
                            elif isinstance(part, str) and part:
                                chunks.append(part)
                text_piece = choice.get("text")
                if isinstance(text_piece, str) and text_piece:
                    chunks.append(text_piece)
        output_text = payload.get("output_text")
        if isinstance(output_text, str) and output_text:
            chunks.append(output_text)
        return "".join(chunks)

    def parse_sse_chat_response(self, body, *, model="", provider=None, max_tokens=None):
        text = str(body or "")
        if not text.lstrip().startswith(("data:", "event:")):
            return None
        chunks = []
        usage = None
        last_payload = None
        finish_metadata = {}
        saw_reasoning = False
        event_count = 0
        event_types = set()
        pending_event_type = ""
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                pending_event_type = ""
                continue
            if line.startswith("event:"):
                pending_event_type = line[6:].strip()
                continue
            if not line.startswith("data:"):
                continue
            payload_text = line[5:].strip()
            if not payload_text or payload_text == "[DONE]":
                continue
            try:
                payload = json.loads(payload_text)
            except json.JSONDecodeError:
                continue
            payload = self.sse_payload_with_event_type(payload, pending_event_type)
            error_message = self.sse_chat_payload_error_message(payload)
            if error_message:
                raise AIPermanentError(f"AI 接口 SSE 流式响应错误：{error_message}")
            last_payload = payload
            if isinstance(payload, dict) and payload.get("usage"):
                usage = payload.get("usage")
            if isinstance(payload, dict):
                event_count += 1
                event_type = str(payload.get("type") or "").strip().lower()
                if event_type:
                    event_types.add(event_type)
                finish_metadata.update(self.extract_sse_chat_payload_finish_metadata(payload))
                saw_reasoning = saw_reasoning or self.sse_chat_payload_has_reasoning(payload)
            piece = self.extract_sse_chat_payload_delta(payload)
            if piece:
                chunks.append(piece)
        content = "".join(chunks).strip()
        if not content:
            finish_reason = str(finish_metadata.get("finish_reason") or "").strip().lower()
            if (
                saw_reasoning
                and finish_reason in {"length", "max_tokens", "max_output_tokens", "max_completion_tokens"}
            ):
                raise AIReasoningBudgetExhaustedError(
                    model=model,
                    finish_reason=finish_reason,
                    usage=usage if isinstance(usage, dict) else {},
                    max_tokens=max_tokens,
                )
            raise AINoVisibleTextError(
                model=model,
                finish_reason=finish_reason,
                usage=usage if isinstance(usage, dict) else {},
                event_count=event_count,
                event_types=sorted(event_types),
                saw_reasoning=saw_reasoning,
                max_tokens=max_tokens,
            )
        choice = {"message": {"content": content}}
        if finish_metadata.get("finish_reason") is not None:
            choice["finish_reason"] = finish_metadata.get("finish_reason")
        for key in ("finish_details", "native_finish_reason", "safety_ratings"):
            if finish_metadata.get(key) is not None:
                choice[key] = finish_metadata.get(key)
        response = {"choices": [choice]}
        if usage is not None:
            response["usage"] = usage
        elif finish_metadata.get("usage") is not None:
            response["usage"] = finish_metadata.get("usage")
        if isinstance(last_payload, dict):
            for key in ("id", "model", "object", "created"):
                if key in last_payload:
                    response[key] = last_payload.get(key)
        for key in ("id", "model", "object", "created"):
            if key in finish_metadata and key not in response:
                response[key] = finish_metadata.get(key)
        return response
