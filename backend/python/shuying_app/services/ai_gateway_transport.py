# -*- coding: utf-8 -*-
"""AI gateway HTTP JSON transport helpers."""

from __future__ import annotations

import http.client
from contextlib import nullcontext
import json
import os
from pathlib import Path
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from shuying_app.services.ai_errors import (
    AIIncompleteStreamError,
    AINoVisibleTextError,
    AIPermanentError,
    AIReasoningBudgetExhaustedError,
    AITransientError,
    AIVisibleTextTimeoutError,
    extract_ai_error_message,
)
from shuying_app.services.ai_models import detect_ai_model_family, is_claude_model
from shuying_app.services.vision_model_capabilities import is_shuying_official_provider
from shuying_app.services.tls_context import (
    build_certificate_verification_message,
    get_https_context,
    is_certificate_verification_error,
    open_verified_url,
    read_http_error_body,
)


INVALID_API_KEY_MESSAGE = "自定义兼容服务 Key 无效或没有模型权限，请检查令牌后重新保存并检测。"
GEMINI_UPLOAD_BINDING_HEADER = "X-Gemini-Upload-Binding"


def close_response_when_cancelled(cancel_event, response):
    """Close the live supplier socket as soon as its owning task is cancelled."""
    finished = threading.Event()
    if cancel_event is None or not callable(getattr(cancel_event, "wait", None)):
        return finished

    def watch_cancel():
        while not finished.is_set():
            if cancel_event.wait(0.1):
                try:
                    response.close()
                except Exception:
                    pass
                return

    threading.Thread(target=watch_cancel, name="shuying-ai-stream-cancel", daemon=True).start()
    return finished
GEMINI_NATIVE_UPLOAD_HOST = "generativelanguage.googleapis.com"
SHUYING_OFFICIAL_GEMINI_INLINE_MAX_BYTES = 20 * 1024 * 1024
REUSED_CONNECTION_MAX_IDLE_SECONDS = 240.0


def _payload_declared_max_tokens(payload):
    if not isinstance(payload, dict):
        return None
    return payload.get(
        "max_tokens",
        payload.get("max_output_tokens", payload.get("max_completion_tokens")),
    )


def normalize_api_key_for_header(value):
    api_key = str(value or "").strip()
    if api_key.lower().startswith("bearer "):
        api_key = api_key[7:].strip()
    if not api_key:
        return ""
    if api_key.isdigit() or "\r" in api_key or "\n" in api_key:
        raise AIPermanentError(INVALID_API_KEY_MESSAGE)
    if any((ch.isspace() or ord(ch) < 32 or ord(ch) == 127) for ch in api_key):
        raise AIPermanentError(INVALID_API_KEY_MESSAGE)
    try:
        api_key.encode("ascii")
    except UnicodeEncodeError as error:
        raise AIPermanentError(INVALID_API_KEY_MESSAGE) from error
    return api_key


def _clamped_env_int(name, default, minimum, maximum):
    try:
        value = int(float(os.environ.get(str(name or ""), "").strip() or default))
    except (TypeError, ValueError):
        value = int(default)
    return max(int(minimum), min(int(maximum), value))


def _clamped_env_float(name, default, minimum, maximum):
    try:
        value = float(os.environ.get(str(name or ""), "").strip() or default)
    except (TypeError, ValueError):
        value = float(default)
    return max(float(minimum), min(float(maximum), value))


class AggregateAIAPITransportMixin:
    """HTTP transport with an opt-in, short-lived direct HTTPS reuse scope.

    ``urllib.request`` intentionally adds ``Connection: close`` to every
    request.  That is the correct default for arbitrary calls because its
    response wrapper cannot safely keep a socket around.  The subtitle
    identity stage is different: it submits several independent non-streaming
    requests through one shared gateway client, waits for each complete body,
    and closes the scope before returning to the rest of the app.  For that
    narrowly bounded case, a thread-affine ``HTTPSConnection`` preserves TLS
    verification while avoiding a new handshake for every queued batch.

    Proxy-routed traffic deliberately stays on the existing verified urllib
    path.  The direct connection cache is also opt-in and explicitly closable,
    so it cannot leak a socket into unrelated tasks.
    """

    def enable_connection_reuse(self):
        """Enable a bounded direct-HTTPS reuse scope on this API instance.

        The caller must call :meth:`close_reused_connections` in a ``finally``
        block.  Keeping this opt-in prevents changes to ordinary one-off,
        redirect-capable, or proxy-routed gateway requests.
        """

        self._reused_connection_lock = getattr(self, "_reused_connection_lock", None) or threading.RLock()
        self._reused_connections = getattr(self, "_reused_connections", None) or {}
        self._reused_connection_request_locks = (
            getattr(self, "_reused_connection_request_locks", None) or {}
        )
        self._reused_connection_last_used = getattr(self, "_reused_connection_last_used", None) or {}
        self._connection_reuse_enabled = True
        return self

    def close_reused_connections(self):
        """Close every socket created by the current opt-in reuse scope."""

        lock = getattr(self, "_reused_connection_lock", None)
        connections = []
        if lock is not None:
            with lock:
                connections = list(getattr(self, "_reused_connections", {}).values())
                self._reused_connections = {}
                self._reused_connection_request_locks = {}
                self._reused_connection_last_used = {}
                self._connection_reuse_enabled = False
        else:
            self._connection_reuse_enabled = False
        for connection in connections:
            try:
                connection.close()
            except Exception:
                pass

    def _connection_reuse_key(self, endpoint, timeout):
        """Return a per-worker direct HTTPS key, or ``None`` for urllib."""

        if not bool(getattr(self, "_connection_reuse_enabled", False)):
            return None
        try:
            proxies = urllib.request.getproxies() or {}
        except Exception:
            # A proxy lookup failure must never cause us to bypass the
            # established urllib path.
            return None
        if any(str(proxies.get(key) or "").strip() for key in ("https", "all")):
            return None
        parsed = urllib.parse.urlsplit(str(endpoint or ""))
        if parsed.scheme.lower() != "https" or not parsed.hostname or parsed.username or parsed.password:
            return None
        try:
            port = int(parsed.port or 443)
        except ValueError:
            return None
        # A deadline belongs to a request, not to a connection pool. Keep
        # accepting None for an unbounded wait without coercing it to int.
        if timeout is not None:
            try:
                int(timeout)
            except (TypeError, ValueError, OverflowError):
                return None
        # http.client connections carry live response/socket state.  Keep the
        # connection on the worker that created and consumes that state; a
        # global request lock may serialize provider calls but does not make a
        # socket safe to hand from one worker lifecycle to another.
        return (threading.get_ident(), parsed.hostname.casefold(), port)

    @staticmethod
    def _connection_reuse_selector(endpoint):
        parsed = urllib.parse.urlsplit(str(endpoint or ""))
        selector = parsed.path or "/"
        return f"{selector}?{parsed.query}" if parsed.query else selector

    def _reused_connection_for(self, endpoint, timeout):
        key = self._connection_reuse_key(endpoint, timeout)
        if key is None:
            return None, None, None
        lock = getattr(self, "_reused_connection_lock", None)
        connections = getattr(self, "_reused_connections", None)
        if lock is None or not isinstance(connections, dict):
            return None, None, None
        with lock:
            now = time.monotonic()
            connection = connections.get(key)
            last_used = getattr(self, "_reused_connection_last_used", None)
            if not isinstance(last_used, dict):
                last_used = {}
                self._reused_connection_last_used = last_used
            previous_use = last_used.get(key)
            if (
                connection is not None
                and isinstance(previous_use, (int, float))
                and now - float(previous_use) >= REUSED_CONNECTION_MAX_IDLE_SECONDS
            ):
                connections.pop(key, None)
                request_locks = getattr(self, "_reused_connection_request_locks", None)
                if isinstance(request_locks, dict):
                    request_locks.pop(key, None)
                last_used.pop(key, None)
                try:
                    connection.close()
                except Exception:
                    pass
                connection = None
            if connection is None:
                connection = http.client.HTTPSConnection(
                    key[1],
                    key[2],
                    timeout=timeout,
                    context=get_https_context(),
                )
                connections[key] = connection
            last_used[key] = now
            request_locks = getattr(self, "_reused_connection_request_locks", None)
            if not isinstance(request_locks, dict):
                request_locks = {}
                self._reused_connection_request_locks = request_locks
            request_lock = request_locks.get(key)
            if request_lock is None:
                request_lock = threading.Lock()
                request_locks[key] = request_lock
        return key, connection, request_lock

    def _discard_reused_connection(self, key, connection=None):
        if key is None:
            return
        lock = getattr(self, "_reused_connection_lock", None)
        connections = getattr(self, "_reused_connections", None)
        discarded = connection
        if lock is not None and isinstance(connections, dict):
            with lock:
                cached = connections.pop(key, None)
                request_locks = getattr(self, "_reused_connection_request_locks", None)
                if isinstance(request_locks, dict):
                    request_locks.pop(key, None)
                last_used = getattr(self, "_reused_connection_last_used", None)
                if isinstance(last_used, dict):
                    last_used.pop(key, None)
                if cached is not None:
                    discarded = cached
        if discarded is not None:
            try:
                discarded.close()
            except Exception:
                pass

    def _post_json_over_reused_connection(
        self,
        endpoint,
        data,
        timeout,
        *,
        headers=None,
        error_label="AI 接口",
    ):
        """Send a complete JSON request over one serialized verified socket.

        This helper intentionally returns ``None`` when reuse is unavailable;
        callers then use urllib's existing proxy/redirect behavior unchanged.
        """

        key, connection, request_lock = self._reused_connection_for(endpoint, timeout)
        if connection is None:
            return None
        request_headers = {
            key: value
            for key, value in dict(headers or {}).items()
            if str(key).casefold() != "connection"
        }
        try:
            with request_lock if request_lock is not None else nullcontext():
                # Update both future connects and an already connected socket.
                # Otherwise the directory request's deadline would leak into
                # the later classification/video request on this same socket.
                connection.timeout = timeout
                if getattr(connection, "sock", None) is not None:
                    connection.sock.settimeout(timeout)
                connection.request("POST", self._connection_reuse_selector(endpoint), data, request_headers)
                response = connection.getresponse()
                body = response.read()
                status = int(getattr(response, "status", 0) or 0)
            if 300 <= status < 400:
                # urllib is responsible for redirect semantics.  Drop the
                # direct socket and let the normal path make the request once.
                self._discard_reused_connection(key, connection)
                return None
            if status >= 400:
                self._discard_reused_connection(key, connection)
                detail = body.decode("utf-8", errors="replace")
                message = self.error_message_extractor(detail)
                error_message = f"{error_label}返回 {status}：{message}"
                if status in (408, 409, 413, 425, 429, 500, 502, 503, 504):
                    raise AITransientError(error_message)
                raise AIPermanentError(error_message)
            return body.decode("utf-8")
        except (AIPermanentError, AITransientError):
            raise
        except Exception:
            self._discard_reused_connection(key, connection)
            raise

    @staticmethod
    def provider_api_key_for_header(provider):
        provider = provider if isinstance(provider, dict) else {}
        return normalize_api_key_for_header(provider.get("api_key", ""))

    @staticmethod
    def provider_requires_api_key(provider):
        provider = provider if isinstance(provider, dict) else {}
        return provider.get("requires_api_key") is not False

    @staticmethod
    def raise_url_connection_error(label, endpoint, error):
        if is_certificate_verification_error(error):
            raise AIPermanentError(build_certificate_verification_message(endpoint, error)) from error
        raise AITransientError(f"{label}连接失败：{error.reason}") from error

    @staticmethod
    def _read_json_response_body(response):
        body = response.read().decode("utf-8")
        try:
            return json.loads(body or "{}")
        except json.JSONDecodeError as error:
            excerpt = (body or "").strip().replace("\n", " ")[:180]
            raise AITransientError(f"Gemini 文件接口返回非 JSON 响应：{excerpt or 'empty response'}") from error

    def _raise_gemini_file_http_error(self, label, error):
        detail = read_http_error_body(error).decode("utf-8", errors="replace")
        message = self.error_message_extractor(detail)
        error_message = f"{label}返回 {error.code}：{message}"
        if error.code in (408, 409, 413, 425, 429, 500, 502, 503, 504):
            raise AITransientError(error_message) from error
        raise AIPermanentError(error_message) from error

    def _gemini_native_file_upload_cache_key(
        self,
        path,
        mime_type,
        *,
        provider_key="",
        model="",
        upload_binding="",
    ):
        file_path = Path(path)
        stat = file_path.stat()
        mtime_ns = getattr(stat, "st_mtime_ns", None)
        if mtime_ns is None:
            mtime_ns = int(float(stat.st_mtime or 0.0) * 1_000_000_000)
        return (
            str(file_path.resolve()),
            int(stat.st_size),
            int(mtime_ns),
            str(mime_type or ""),
            str(provider_key or ""),
            str(model or ""),
            str(upload_binding or ""),
        )

    def _ensure_gemini_native_file_upload_state(self):
        if getattr(self, "_gemini_native_file_upload_lock", None) is None:
            self._gemini_native_file_upload_lock = threading.RLock()
        if not isinstance(getattr(self, "_gemini_native_file_upload_cache", None), dict):
            self._gemini_native_file_upload_cache = {}
        return self._gemini_native_file_upload_lock, self._gemini_native_file_upload_cache

    def _gemini_native_file_upload_key_lock(self, cache_key):
        state_lock, _cache = self._ensure_gemini_native_file_upload_state()
        with state_lock:
            key_locks = getattr(self, "_gemini_native_file_upload_key_locks", None)
            if not isinstance(key_locks, dict):
                key_locks = {}
                self._gemini_native_file_upload_key_locks = key_locks
            key_lock = key_locks.get(cache_key)
            if key_lock is None:
                key_lock = threading.Lock()
                key_locks[cache_key] = key_lock
            return key_lock

    def _gemini_native_file_upload_coordination_key(
        self,
        path,
        mime_type,
        *,
        provider_key="",
        model="",
        task_id=None,
        upload_binding="",
    ):
        file_identity = self._gemini_native_file_upload_cache_key(
            path,
            mime_type,
            provider_key=provider_key,
            model=model,
            upload_binding="",
        )
        task_key = str(task_id or "").strip()
        if task_key:
            binding_scope = ("task", task_key)
        else:
            binding_scope = ("binding", str(upload_binding or "").strip())
        return (*file_identity, *binding_scope)

    @staticmethod
    def _gemini_native_file_upload_task_binding_bootstrap_key(task_id):
        task_key = str(task_id or "").strip()
        if not task_key:
            return None
        return ("shuying-gemini-upload-task-binding", task_key)

    @staticmethod
    def _is_shuying_gemini_endpoint(endpoint):
        try:
            host = (urllib.parse.urlsplit(str(endpoint or "")).hostname or "").lower()
        except ValueError:
            return False
        return host == "service.invalid" or host.endswith("service.invalid")

    @staticmethod
    def _require_google_gemini_upload_url(upload_url):
        """Reject a resumable media target before any video byte is sent."""

        try:
            parsed = urllib.parse.urlsplit(str(upload_url or "").strip())
        except ValueError as error:
            raise AIPermanentError("Gemini 上传地址格式无效，已停止发送视频。") from error
        if (
            parsed.scheme.lower() != "https"
            or (
                (parsed.hostname or "").lower() != GEMINI_NATIVE_UPLOAD_HOST
                and not (
                    ((parsed.hostname or "").lower() == "service.invalid"
                     or (parsed.hostname or "").lower().endswith("service.invalid"))
                    and parsed.path.startswith("/upload/v1beta/files/relay-upload/")
                )
            )
            or (
                (parsed.hostname or "").lower() == GEMINI_NATIVE_UPLOAD_HOST
                and not parsed.path.startswith("/upload/")
            )
            or (
                (parsed.hostname or "").lower() != GEMINI_NATIVE_UPLOAD_HOST
                and parsed.query
            )
            or parsed.fragment
        ):
            raise AIPermanentError(
                "Gemini 上传地址不是 Google 原生 Files API 或述影签名 relay 上传地址，"
                "已停止发送视频。"
            )
        return parsed.geturl()

    @staticmethod
    def _require_google_gemini_file_uri(file_uri):
        """Accept only a provider-owned Files API URI after upload finalization."""

        try:
            parsed = urllib.parse.urlsplit(str(file_uri or "").strip())
        except ValueError as error:
            raise AIPermanentError("Gemini 文件 URI 格式无效，已停止提交模型。") from error
        path = parsed.path.rstrip("/")
        if (
            parsed.scheme.lower() != "https"
            or (
                (parsed.hostname or "").lower() != GEMINI_NATIVE_UPLOAD_HOST
                and not (
                    ((parsed.hostname or "").lower() == "service.invalid"
                     or (parsed.hostname or "").lower().endswith("service.invalid"))
                    and path.startswith("/upload/v1beta/files/relay-media/")
                )
            )
            or (
                (parsed.hostname or "").lower() == GEMINI_NATIVE_UPLOAD_HOST
                and (
                    "/files/" not in path
                    or path.endswith("/files")
                )
            )
            or parsed.query
            or parsed.fragment
        ):
            raise AIPermanentError(
                "Gemini 文件 URI 不是 Google 原生 Files API 资源或述影签名 relay 资源，已停止提交模型。"
            )
        return parsed.geturl()

    def _gemini_control_headers(self, provider, endpoint, *, upload_binding=""):
        api_key = self.provider_api_key_for_header(provider)
        headers = {}
        if self._is_shuying_gemini_endpoint(endpoint):
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            if str(upload_binding or "").strip():
                headers[GEMINI_UPLOAD_BINDING_HEADER] = str(upload_binding).strip()
        elif api_key:
            headers["x-goog-api-key"] = api_key
        return headers

    @staticmethod
    def _shuying_gemini_video_modes(value, modes=None):
        modes = modes if modes is not None else set()
        if isinstance(value, dict):
            for key, child in value.items():
                normalized_key = str(key or "").strip().lower()
                if normalized_key in {"video_url", "videourl"}:
                    child = child if isinstance(child, dict) else {"url": child}
                    url = str(
                        child.get("url")
                        or child.get("uri")
                        or child.get("fileUri")
                        or child.get("file_uri")
                        or ""
                    ).strip().lower()
                    modes.add("inline" if url.startswith("data:") else "external")
                    continue
                if normalized_key in {"filedata", "file_data"} and isinstance(child, dict):
                    mime_type = str(
                        child.get("mimeType") or child.get("mime_type") or ""
                    ).strip().lower()
                    if mime_type.startswith("video/"):
                        modes.add("file")
                    continue
                if normalized_key == "inlinedata" and isinstance(child, dict):
                    mime_type = str(
                        child.get("mimeType") or child.get("mime_type") or ""
                    ).strip().lower()
                    if mime_type.startswith("video/"):
                        modes.add("inline")
                    continue
                AggregateAIAPITransportMixin._shuying_gemini_video_modes(child, modes)
        elif isinstance(value, (list, tuple)):
            for child in value:
                AggregateAIAPITransportMixin._shuying_gemini_video_modes(child, modes)
        return modes

    def _validate_shuying_gemini_inline_wire_payload(self, payload, provider, data):
        if not is_shuying_official_provider(provider):
            return
        modes = self._shuying_gemini_video_modes(payload)
        if not modes:
            return
        if modes != {"inline"}:
            raise AIPermanentError(
                "述影 API 官方 Gemini 视频请求只允许 inline data URI；"
                "Files、relay URL 和普通 HTTP 视频 URL 均已关闭。"
            )
        try:
            limit = int(self.get_gemini_inline_request_max_bytes(provider) or 0)
        except (TypeError, ValueError):
            limit = 0
        limit = limit or SHUYING_OFFICIAL_GEMINI_INLINE_MAX_BYTES
        if len(data) > limit:
            raise AIPermanentError(
                "述影 API 官方 Gemini inline 视频请求超过 20 MiB 上限，"
                "已在网络请求前停止；不会截断、重试或降级。"
            )

    @staticmethod
    def _gemini_native_redacted_media_size(value):
        text = str(value or "")
        return f"{len(text)}B-base64" if text else "empty"

    def describe_gemini_native_request_shape(self, payload, request_bytes=0, endpoint=""):
        """Describe one rejected native request without exposing media or prompts.

        A provider ``INVALID_ARGUMENT`` names no field, so the only way to repair
        the request is to record its shape before it leaves the process: which
        optional blocks were present, how large the media parts were, and which
        generation controls were set.  Inline base64 and prompt text are never
        included.
        """

        payload = payload if isinstance(payload, dict) else {}
        empty_fields = "未附带"
        lines = []
        if endpoint:
            lines.append(f"endpoint={endpoint}")
        lines.append(f"请求体={int(request_bytes or 0)}B")

        content_shapes = []
        for index, item in enumerate(payload.get("contents") or []):
            if not isinstance(item, dict):
                continue
            part_shapes = []
            for part in item.get("parts") or []:
                if not isinstance(part, dict):
                    continue
                if "inlineData" in part or "inline_data" in part:
                    inline = part.get("inlineData") or part.get("inline_data") or {}
                    part_shapes.append(
                        "inlineData["
                        f"{str(inline.get('mimeType') or inline.get('mime_type') or '未声明')}"
                        f" {self._gemini_native_redacted_media_size(inline.get('data'))}]"
                    )
                elif "fileData" in part or "file_data" in part:
                    file_data = part.get("fileData") or part.get("file_data") or {}
                    part_shapes.append(
                        f"fileData[{str(file_data.get('mimeType') or '未声明')}]"
                    )
                elif part.get("text") is not None:
                    part_shapes.append(f"text[{len(str(part.get('text') or ''))}字]")
                else:
                    part_shapes.append("part[未知类型]")
                if "videoMetadata" in part or "video_metadata" in part:
                    metadata = part.get("videoMetadata") or part.get("video_metadata") or {}
                    if isinstance(metadata, dict) and metadata:
                        rendered = ", ".join(
                            f"{key}={metadata[key]!r}"
                            for key in sorted(metadata)
                        )
                        part_shapes.append(f"videoMetadata{{{rendered}}}")
                if "mediaProcessing" in part or "media_processing" in part:
                    processing = part.get("mediaProcessing") or part.get("media_processing")
                    part_shapes.append(f"mediaProcessing={processing!r}")
            content_shapes.append(
                f"contents[{index}].role={str(item.get('role') or '未声明')} "
                f"parts={'; '.join(part_shapes) or '空'}"
            )
        lines.extend(content_shapes or ["contents=空"])

        system_instruction = payload.get("systemInstruction") or payload.get("system_instruction") or {}
        system_parts = system_instruction.get("parts") if isinstance(system_instruction, dict) else None
        if isinstance(system_parts, list) and system_parts:
            lines.append(
                "systemInstruction="
                + ",".join(
                    f"text[{len(str((part or {}).get('text') or ''))}字]"
                    for part in system_parts
                    if isinstance(part, dict)
                )
            )
        else:
            lines.append(f"systemInstruction={empty_fields}")

        generation_config = payload.get("generationConfig") or payload.get("generation_config") or {}
        if isinstance(generation_config, dict) and generation_config:
            rendered_keys = []
            for key in sorted(generation_config):
                value = generation_config[key]
                if isinstance(value, dict):
                    rendered_keys.append(
                        f"{key}{{{', '.join(sorted(str(item) for item in value))}}}"
                    )
                else:
                    rendered_keys.append(f"{key}={value!r}")
            lines.append(f"generationConfig: {'; '.join(rendered_keys)}")
        else:
            lines.append(f"generationConfig={empty_fields}")

        if payload.get("safetySettings") or payload.get("safety_settings"):
            lines.append("safetySettings=已附带")

        declared_top_level_keys = {"contents", "systemInstruction", "system_instruction"}
        unexpected = sorted(
            key for key in payload if key not in declared_top_level_keys
            and key not in {"generationConfig", "generation_config", "safetySettings", "safety_settings"}
            and key not in {"tools", "toolConfig", "tool_config", "cachedContent", "cached_content"}
        )
        if unexpected:
            lines.append(f"未识别的顶层字段={','.join(unexpected)}")
        return " | ".join(lines)

    @staticmethod
    def _gemini_native_error_field_hints(detail):
        """Return any provider-named field paths from an error body.

        Google and compatible relays sometimes attach ``details`` entries that
        name the rejected field (``fieldViolations``).  When present, quoting it
        ends the guesswork immediately.
        """

        try:
            payload = json.loads(str(detail or ""))
        except (TypeError, ValueError):
            return []
        if not isinstance(payload, dict):
            return []
        error = payload.get("error") if isinstance(payload.get("error"), dict) else payload
        details = error.get("details") if isinstance(error, dict) else None
        hints = []
        for item in details if isinstance(details, list) else []:
            if not isinstance(item, dict):
                continue
            violations = item.get("fieldViolations") or item.get("field_violations")
            for violation in violations if isinstance(violations, list) else []:
                if not isinstance(violation, dict):
                    continue
                field = str(violation.get("field") or "").strip()
                description = str(violation.get("description") or "").strip()
                if field or description:
                    hints.append(f"{field} {description}".strip())
            reason = str(item.get("reason") or "").strip()
            if reason and not violations:
                hints.append(reason)
        return [hint for hint in hints if hint]

    def build_gemini_native_rejection_message(
        self,
        code,
        detail,
        payload,
        request_bytes=0,
        endpoint="",
    ):
        extractor = getattr(self, "error_message_extractor", None)
        message = (
            extractor(detail)
            if callable(extractor)
            else extract_ai_error_message(detail)
        )
        parts = [f"Gemini 原生接口返回 {code}：{message}"]
        hints = self._gemini_native_error_field_hints(detail)
        if hints:
            parts.append("厂商指名字段：" + "；".join(hints[:6]))
        parts.append(
            "请求指纹："
            + self.describe_gemini_native_request_shape(
                payload,
                request_bytes=request_bytes,
                endpoint=endpoint,
            )
        )
        return "；".join(parts)

    def _remember_gemini_upload_binding(self, task_id, binding):
        binding = str(binding or "").strip()
        task_key = str(task_id or "").strip()
        if not binding or not task_key:
            return
        lock, _cache = self._ensure_gemini_native_file_upload_state()
        with lock:
            bindings = getattr(self, "_gemini_native_upload_bindings", None)
            if not isinstance(bindings, dict):
                bindings = {}
                self._gemini_native_upload_bindings = bindings
            existing = str(bindings.get(task_key) or "").strip()
            if existing and existing != binding:
                raise AIPermanentError("同一识别任务收到不一致的 Gemini 上传通道绑定。")
            bindings[task_key] = binding

    def _gemini_upload_binding_for_task(self, task_id, explicit=""):
        binding = str(explicit or "").strip()
        task_key = str(task_id or "").strip()
        if binding or not task_key:
            return binding
        lock, _cache = self._ensure_gemini_native_file_upload_state()
        with lock:
            bindings = getattr(self, "_gemini_native_upload_bindings", None)
            return str((bindings or {}).get(task_key) or "").strip()

    def get_gemini_native_file_upload_chunk_size(self):
        """Keep large video uploads bounded to one provider-sized memory chunk."""

        return _clamped_env_int(
            "SHUYING_GEMINI_FILE_UPLOAD_CHUNK_BYTES",
            8 * 1024 * 1024,
            256 * 1024,
            32 * 1024 * 1024,
        )

    def get_gemini_native_file_upload_request_timeout(self, chunk_bytes, timeout=None):
        """Give each media chunk enough time at the supported minimum uplink rate."""

        configured_timeout = self.get_request_timeout(timeout)
        try:
            configured = max(0, int(configured_timeout)) if configured_timeout is not None else 0
        except (TypeError, ValueError, OverflowError):
            configured = 0
        minimum_rate = _clamped_env_int(
            "SHUYING_GEMINI_FILE_UPLOAD_MIN_BYTES_PER_SECOND",
            64 * 1024,
            8 * 1024,
            1024 * 1024,
        )
        chunk_bytes = max(0, int(chunk_bytes or 0))
        transfer_seconds = (chunk_bytes + minimum_rate - 1) // minimum_rate
        return max(configured, min(1800, transfer_seconds + 30))

    @staticmethod
    def _gemini_upload_response_offset(headers, default):
        from shuying_app.services.media_transfer_reliability import extract_resume_offset

        return extract_resume_offset(headers, default=default)

    def query_gemini_native_file_upload_offset(
        self,
        upload_url,
        *,
        expected_offset=0,
        timeout=None,
    ):
        """Ask the resumable session for its durable byte offset after a retry."""

        upload_url = self._require_google_gemini_upload_url(upload_url)
        headers = {
            "X-Goog-Upload-Command": "query",
            "X-Goog-Upload-Offset": str(max(0, int(expected_offset or 0))),
            "Content-Length": "0",
            "Accept": "application/json",
            "User-Agent": "CineFlow-Pro/1.0",
            "Connection": "close",
        }
        request = urllib.request.Request(
            upload_url,
            data=b"",
            headers=headers,
            method="POST",
        )
        try:
            with open_verified_url(
                request,
                timeout=timeout,
                redirect_url_validator=self._require_google_gemini_upload_url,
            ) as response:
                response.read()
                return self._gemini_upload_response_offset(
                    response.headers,
                    None,
                )
        except urllib.error.HTTPError as error:
            self._raise_gemini_file_http_error("Gemini 文件断点查询接口", error)
        except urllib.error.URLError as error:
            self.raise_url_connection_error("Gemini 文件断点查询接口", upload_url, error)
        except (http.client.RemoteDisconnected, ConnectionResetError, TimeoutError) as error:
            raise AITransientError("Gemini 文件断点查询连接被服务器断开。") from error

    def stream_gemini_native_file_upload(
        self,
        path,
        upload_url,
        *,
        mime_type="video/mp4",
        total_size=None,
        timeout=None,
        cancellation=None,
    ):
        """Upload one file through one resumable session without whole-file reads.

        The Google Gen AI SDK uses an 8 MiB streaming loop for this protocol.
        On an ambiguous network failure we query the provider's durable offset
        before reading the next chunk, so a retry neither duplicates nor skips
        video bytes.
        """

        upload_url = self._require_google_gemini_upload_url(upload_url)
        file_path = Path(path)
        size = int(total_size if total_size is not None else file_path.stat().st_size)
        if size <= 0:
            raise AIPermanentError("Gemini 文件上传失败：文件为空")
        chunk_size = self.get_gemini_native_file_upload_chunk_size()
        max_attempts = _clamped_env_int(
            "SHUYING_GEMINI_FILE_UPLOAD_CHUNK_RETRIES",
            4,
            1,
            8,
        )
        offset = 0
        final_payload = None
        with file_path.open("rb") as source:
            while offset < size:
                self._raise_if_gemini_upload_cancelled(cancellation)
                source.seek(offset)
                chunk = source.read(min(chunk_size, size - offset))
                if not chunk:
                    raise AITransientError(
                        f"Gemini 文件上传失败：本地文件在偏移 {offset} 提前结束"
                    )
                expected_end = offset + len(chunk)
                finalize = expected_end == size
                command = "upload, finalize" if finalize else "upload"
                chunk_timeout = self.get_gemini_native_file_upload_request_timeout(
                    len(chunk),
                    timeout,
                )
                attempt = 0
                while True:
                    self._raise_if_gemini_upload_cancelled(cancellation)
                    attempt += 1
                    headers = {
                        "X-Goog-Upload-Offset": str(offset),
                        "X-Goog-Upload-Command": command,
                        "Content-Length": str(len(chunk)),
                        "Content-Type": mime_type,
                        "Accept": "application/json",
                        "User-Agent": "CineFlow-Pro/1.0",
                        "Connection": "close",
                    }
                    request = urllib.request.Request(
                        upload_url,
                        data=chunk,
                        headers=headers,
                        method="POST",
                    )
                    try:
                        with open_verified_url(
                            request,
                            timeout=chunk_timeout,
                            redirect_url_validator=self._require_google_gemini_upload_url,
                        ) as response:
                            response_body = response.read().decode("utf-8")
                            response_headers = response.headers
                        confirmed = self._gemini_upload_response_offset(
                            response_headers,
                            expected_end,
                        )
                        if confirmed < offset or confirmed > expected_end:
                            raise AITransientError(
                                "Gemini 文件上传返回了不可能的断点偏移："
                                f"{confirmed}，当前范围 {offset}-{expected_end}"
                            )
                        status = str(
                            response_headers.get("X-Goog-Upload-Status")
                            or response_headers.get("x-goog-upload-status")
                            or ""
                        ).strip().lower()
                        if confirmed < expected_end:
                            offset = confirmed
                            break
                        offset = expected_end
                        if finalize:
                            if status != "final":
                                raise AITransientError(
                                    "Gemini 文件字节已发送完成，但上传会话尚未确认完成。"
                                )
                            try:
                                final_payload = json.loads(response_body or "{}")
                            except json.JSONDecodeError as error:
                                raise AITransientError(
                                    "Gemini 文件上传完成接口返回非 JSON 响应。"
                                ) from error
                        elif status != "active":
                            raise AITransientError(
                                "Gemini 文件上传会话在文件发送完成前未保持 active 状态。"
                            )
                        break
                    except AIPermanentError:
                        raise
                    except urllib.error.HTTPError as error:
                        if error.code not in (408, 409, 425, 429, 500, 502, 503, 504):
                            self._raise_gemini_file_http_error("Gemini 文件上传接口", error)
                        caught = error
                        if attempt < max_attempts:
                            error.close()
                    except urllib.error.URLError as error:
                        caught = error
                    except (http.client.RemoteDisconnected, ConnectionResetError, TimeoutError) as error:
                        caught = error
                    except AITransientError:
                        raise
                    if attempt >= max_attempts:
                        if isinstance(caught, urllib.error.HTTPError):
                            self._raise_gemini_file_http_error("Gemini 文件上传接口", caught)
                        if isinstance(caught, urllib.error.URLError):
                            self.raise_url_connection_error("Gemini 文件上传接口", upload_url, caught)
                        raise AITransientError("Gemini 文件上传连接反复中断。") from caught
                    try:
                        confirmed = self.query_gemini_native_file_upload_offset(
                            upload_url,
                            expected_offset=offset,
                            timeout=timeout,
                        )
                    except AITransientError:
                        from shuying_app.services.media_transfer_reliability import cancellable_sleep

                        cancellable_sleep(
                            min(4.0, 0.4 * (2 ** (attempt - 1))),
                            cancellation=cancellation,
                        )
                        continue
                    if confirmed < 0 or confirmed > size:
                        raise AITransientError(
                            f"Gemini 文件断点偏移超出文件范围：{confirmed}/{size}"
                        )
                    offset = confirmed
                    break
        if offset != size or not isinstance(final_payload, dict):
            raise AITransientError("Gemini 文件上传未取得最终文件结果。")
        return final_payload

    @staticmethod
    def _raise_if_gemini_upload_cancelled(cancellation):
        if cancellation is None:
            return
        try:
            if callable(cancellation):
                cancelled = bool(cancellation())
            else:
                is_set = getattr(cancellation, "is_set", None)
                if callable(is_set):
                    cancelled = bool(is_set())
                else:
                    value = getattr(cancellation, "cancelled", False)
                    cancelled = bool(value() if callable(value) else value)
        except Exception:
            cancelled = False
        if cancelled:
            from shuying_app.services.media_transfer_reliability import TransferCancelledError

            raise TransferCancelledError("Gemini 文件上传已取消")

    def wait_gemini_native_file_active(
        self,
        provider,
        file_payload,
        timeout=None,
        upload_binding="",
    ):
        file_payload = dict(file_payload or {})
        file_name = str(file_payload.get("name") or "").strip()
        state = str(file_payload.get("state") or "").strip().upper()
        if not file_name:
            raise AIPermanentError("Gemini 文件响应缺少资源名称，已停止提交模型。")
        if state == "ACTIVE":
            return file_payload
        request_timeout = self.get_request_timeout(timeout)
        deadline = (
            None
            if request_timeout is None
            else time.monotonic() + max(10, int(request_timeout))
        )
        endpoint = self.get_gemini_native_file_endpoint(provider, file_name)
        if not endpoint:
            raise AIPermanentError("当前 Gemini 通道没有文件状态接口，无法确认视频可用。")
        while state in {"", "PROCESSING", "STATE_UNSPECIFIED"} and (
            deadline is None or time.monotonic() < deadline
        ):
            time.sleep(2.0)
            request = urllib.request.Request(
                endpoint,
                headers={
                    **self._gemini_control_headers(
                        provider,
                        endpoint,
                        upload_binding=upload_binding,
                    ),
                    "Accept": "application/json",
                    "User-Agent": "CineFlow-Pro/1.0",
                    "Connection": "close",
                },
                method="GET",
            )
            try:
                with open_verified_url(request, timeout=request_timeout) as response:
                    payload = self._read_json_response_body(response)
            except urllib.error.HTTPError as error:
                self._raise_gemini_file_http_error("Gemini 文件状态接口", error)
            except urllib.error.URLError as error:
                self.raise_url_connection_error("Gemini 文件状态接口", endpoint, error)
            except (http.client.RemoteDisconnected, ConnectionResetError, TimeoutError) as error:
                raise AITransientError("Gemini 文件状态接口连接被服务器断开。") from error
            file_payload = dict(payload.get("file") or payload or {})
            state = str(file_payload.get("state") or "").strip().upper()
        if state == "FAILED":
            raise AIPermanentError(f"Gemini 文件处理失败：{file_name}")
        if state in {"", "PROCESSING", "STATE_UNSPECIFIED"}:
            raise AITransientError(f"Gemini 文件处理超时：{file_name}")
        if state != "ACTIVE":
            raise AIPermanentError(
                f"Gemini 文件返回未知状态 {state or 'EMPTY'}：{file_name}，已停止提交模型。"
            )
        return file_payload

    def get_gemini_native_file_active_settle_seconds(self, provider=None, file_payload=None):
        del provider, file_payload
        return _clamped_env_float(
            "SHUYING_GEMINI_FILE_ACTIVE_SETTLE_SECONDS",
            3.0,
            0.0,
            30.0,
        )

    def settle_gemini_native_file_after_active(self, provider, file_payload):
        seconds = self.get_gemini_native_file_active_settle_seconds(
            provider=provider,
            file_payload=file_payload,
        )
        if seconds > 0:
            time.sleep(seconds)
        return file_payload

    def upload_gemini_native_file_for_path(
        self,
        path,
        provider=None,
        mime_type="video/mp4",
        display_name="",
        timeout=None,
        cancellation=None,
        model="",
        task_id=None,
        upload_binding="",
        force_reupload=False,
    ):
        file_path = Path(path) if path else None
        if not file_path or not file_path.exists() or not file_path.is_file():
            raise AITransientError("Gemini 文件上传失败：本地文件不存在")
        key, active_provider = self.get_provider(provider) if isinstance(provider, str) or provider is None else ("", provider)
        active_provider = active_provider if isinstance(active_provider, dict) else {}
        endpoint = self.get_gemini_native_file_upload_endpoint(active_provider)
        if not endpoint:
            raise AIPermanentError("当前 Gemini 通道不支持 Files API 上传。")
        mime_type = str(mime_type or "video/mp4").strip() or "video/mp4"
        requested_upload_binding = str(upload_binding or "").strip()
        upload_binding = self._gemini_upload_binding_for_task(task_id, requested_upload_binding)
        coordination_key = None
        if (
            self._is_shuying_gemini_endpoint(endpoint)
            and str(task_id or "").strip()
            and not upload_binding
        ):
            coordination_key = self._gemini_native_file_upload_task_binding_bootstrap_key(task_id)
        if coordination_key is None:
            coordination_key = self._gemini_native_file_upload_coordination_key(
                file_path,
                mime_type,
                provider_key=key,
                model=model,
                task_id=task_id,
                upload_binding=upload_binding,
            )
        _state_lock, cache = self._ensure_gemini_native_file_upload_state()
        key_lock = self._gemini_native_file_upload_key_lock(coordination_key)
        with key_lock:
            # The first upload can issue a task binding while concurrent callers
            # wait here. Re-read it under the stable task/file lock before deciding
            # whether this physical source still needs an upload.
            upload_binding = self._gemini_upload_binding_for_task(
                task_id,
                requested_upload_binding,
            )
            cache_key = self._gemini_native_file_upload_cache_key(
                file_path,
                mime_type,
                provider_key=key,
                model=model,
                upload_binding=upload_binding,
            )
            cached = cache.get(cache_key)
            if (
                not force_reupload
                and isinstance(cached, dict)
                and str(cached.get("uri") or "").strip()
            ):
                return dict(cached)

            try:
                size = file_path.stat().st_size
            except OSError as error:
                raise AITransientError(f"Gemini 文件上传失败：无法读取文件大小：{error}") from error
            request_timeout = self.get_request_timeout(timeout)
            upload_retries = _clamped_env_int("SHUYING_GEMINI_FILE_UPLOAD_RETRIES", 3, 0, 5)
            for attempt_index in range(upload_retries + 1):
                try:
                    start_payload = {
                        "file": {
                            "display_name": str(display_name or file_path.name).strip() or file_path.name,
                        }
                    }
                    if self._is_shuying_gemini_endpoint(endpoint):
                        start_payload["model"] = str(model or "").strip()
                        start_payload["task_id"] = str(task_id or "").strip()
                    start_request = urllib.request.Request(
                        endpoint,
                        data=json.dumps(start_payload, ensure_ascii=False).encode("utf-8"),
                        headers={
                            **self._gemini_control_headers(
                                active_provider,
                                endpoint,
                                upload_binding=upload_binding,
                            ),
                            "X-Goog-Upload-Protocol": "resumable",
                            "X-Goog-Upload-Command": "start",
                            "X-Goog-Upload-Header-Content-Length": str(int(size)),
                            "X-Goog-Upload-Header-Content-Type": mime_type,
                            "Content-Type": "application/json",
                            "Accept": "application/json",
                            "User-Agent": "CineFlow-Pro/1.0",
                            "Connection": "close",
                        },
                        method="POST",
                    )
                    try:
                        with open_verified_url(start_request, timeout=request_timeout) as response:
                            response_body = response.read().decode("utf-8", errors="replace")
                            upload_url = (
                                response.headers.get("X-Goog-Upload-URL")
                                or response.headers.get("x-goog-upload-url")
                                or ""
                            )
                            response_binding = str(
                                response.headers.get(GEMINI_UPLOAD_BINDING_HEADER)
                                or response.headers.get(GEMINI_UPLOAD_BINDING_HEADER.lower())
                                or ""
                            ).strip()
                        if not upload_url or (
                            self._is_shuying_gemini_endpoint(endpoint)
                            and not response_binding
                        ):
                            try:
                                start_response_payload = json.loads(response_body or "{}")
                            except json.JSONDecodeError:
                                start_response_payload = {}
                            if isinstance(start_response_payload, dict):
                                upload_url = upload_url or str(
                                    start_response_payload.get("uploadUrl")
                                    or start_response_payload.get("upload_url")
                                    or ""
                                ).strip()
                                response_binding = response_binding or str(
                                    start_response_payload.get("uploadBinding")
                                    or start_response_payload.get("upload_binding")
                                    or ""
                                ).strip()
                    except urllib.error.HTTPError as error:
                        self._raise_gemini_file_http_error("Gemini 文件上传初始化接口", error)
                    except urllib.error.URLError as error:
                        self.raise_url_connection_error("Gemini 文件上传初始化接口", endpoint, error)
                    except (http.client.RemoteDisconnected, ConnectionResetError, TimeoutError) as error:
                        raise AITransientError("Gemini 文件上传初始化接口连接被服务器断开。") from error
                    if not upload_url:
                        raise AITransientError("Gemini 文件上传初始化失败：未返回上传地址")
                    upload_url = self._require_google_gemini_upload_url(upload_url)
                    if self._is_shuying_gemini_endpoint(endpoint):
                        if not response_binding:
                            raise AIPermanentError("述影 API 未返回 Gemini 上传通道绑定。")
                        if upload_binding and response_binding != upload_binding:
                            raise AIPermanentError("述影 API 改变了当前任务的 Gemini 上传通道绑定。")
                        upload_binding = response_binding
                        self._remember_gemini_upload_binding(task_id, upload_binding)
                    try:
                        upload_response = self.stream_gemini_native_file_upload(
                            file_path,
                            upload_url,
                            mime_type=mime_type,
                            total_size=size,
                            timeout=request_timeout,
                            cancellation=cancellation,
                        )
                    except OSError as error:
                        raise AITransientError(f"Gemini 文件上传失败：无法读取文件：{error}") from error
                    file_payload = dict(upload_response.get("file") or upload_response or {})
                    file_payload = self.wait_gemini_native_file_active(
                        active_provider,
                        file_payload,
                        timeout=request_timeout,
                        upload_binding=upload_binding,
                    )
                    file_payload = self.settle_gemini_native_file_after_active(
                        active_provider,
                        file_payload,
                    )
                    uri = str(file_payload.get("uri") or file_payload.get("fileUri") or "").strip()
                    if not uri:
                        raise AITransientError("Gemini 文件上传完成但未返回 fileUri")
                    uri = self._require_google_gemini_file_uri(uri)
                    result = {
                        "uri": uri,
                        "name": str(file_payload.get("name") or "").strip(),
                        "mime_type": str(file_payload.get("mimeType") or file_payload.get("mime_type") or mime_type).strip() or mime_type,
                        "provider_key": key,
                        "upload_binding": upload_binding,
                    }
                    final_cache_key = self._gemini_native_file_upload_cache_key(
                        file_path,
                        mime_type,
                        provider_key=key,
                        model=model,
                        upload_binding=upload_binding,
                    )
                    cache[final_cache_key] = dict(result)
                    return result
                except AIPermanentError:
                    raise
                except AITransientError:
                    if attempt_index >= upload_retries:
                        raise
                    time.sleep(min(8.0, 0.8 * (2 ** attempt_index)))

    def post_gemini_native_json(
        self,
        endpoint,
        payload,
        provider,
        timeout=None,
        upload_binding="",
    ):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._validate_shuying_gemini_inline_wire_payload(payload, provider, data)
        timeout = self.get_request_timeout(timeout)
        headers = {
            **self._gemini_control_headers(
                provider,
                endpoint,
                upload_binding=upload_binding,
            ),
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "CineFlow-Pro/1.0",
            "Connection": "close",
        }
        try:
            reused_body = self._post_json_over_reused_connection(
                endpoint,
                data,
                timeout,
                headers=headers,
                error_label="Gemini 原生接口",
            )
            if reused_body is not None:
                body = reused_body
            else:
                request = urllib.request.Request(
                    endpoint,
                    data=data,
                    headers=headers,
                    method="POST",
                )
                with open_verified_url(request, timeout=timeout) as response:
                    body = response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            detail = read_http_error_body(error).decode("utf-8", errors="replace")
            error_message = self.build_gemini_native_rejection_message(
                error.code,
                detail,
                payload,
                request_bytes=len(data),
                endpoint=endpoint,
            )
            if error.code in (408, 409, 413, 425, 429, 500, 502, 503, 504):
                raise AITransientError(error_message) from error
            raise AIPermanentError(error_message) from error
        except urllib.error.URLError as error:
            self.raise_url_connection_error("Gemini 原生接口", endpoint, error)
        except (http.client.RemoteDisconnected, ConnectionResetError, TimeoutError) as error:
            raise AITransientError("Gemini 原生接口连接被服务器断开，请稍后重试；如果反复出现，请检查模型权限或令牌状态。") from error
        try:
            return json.loads(body)
        except json.JSONDecodeError as error:
            excerpt = (body or "").strip().replace("\n", " ")[:180]
            raise AITransientError(f"Gemini 原生接口返回非 JSON 响应：{excerpt or 'empty response'}") from error

    def post_gemini_native_stream(
        self,
        endpoint,
        payload,
        provider,
        timeout=None,
        on_delta=None,
        should_stop_stream=None,
        stream_activity_callback=None,
        emit_immediately=False,
        cancel_event=None,
        upload_binding="",
        require_terminal_finish_reason=False,
    ):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._validate_shuying_gemini_inline_wire_payload(payload, provider, data)
        timeout = self.get_request_timeout(timeout)
        request = urllib.request.Request(
            endpoint,
            data=data,
            headers={
                **self._gemini_control_headers(
                    provider,
                    endpoint,
                    upload_binding=upload_binding,
                ),
                "Content-Type": "application/json",
                "Accept": "text/event-stream, application/json",
                "User-Agent": "CineFlow-Pro/1.0",
                "Connection": "close",
            },
            method="POST",
        )
        chunks = []
        full_text = ""
        raw_lines = []
        last_payload = None
        finish_reason = None
        finish_message = None
        safety_ratings = None
        usage = None
        stream_chars = 0
        last_emit_at = 0.0
        last_emit_chars = 0

        def emit_delta(piece="", force=False, full_text_value=None):
            nonlocal last_emit_at, last_emit_chars
            if not on_delta or not chunks:
                return True
            now = time.monotonic()
            if (
                not emit_immediately
                and not force
                and now - last_emit_at < 0.18
                and stream_chars - last_emit_chars < 260
            ):
                return True
            last_emit_at = now
            last_emit_chars = stream_chars
            return on_delta(piece, full_text if full_text_value is None else full_text_value) is not False

        try:
            with open_verified_url(request, timeout=timeout) as response:
                cancel_watch_finished = close_response_when_cancelled(cancel_event, response)
                try:
                    for raw_line in response:
                        line = raw_line.decode("utf-8", errors="replace").strip()
                        if not line:
                            continue
                        if not line.startswith("data:"):
                            raw_lines.append(line)
                            continue
                        payload_text = line[5:].strip()
                        if payload_text == "[DONE]":
                            break
                        if not payload_text:
                            continue
                        try:
                            stream_payload = json.loads(payload_text)
                        except json.JSONDecodeError:
                            continue
                        last_payload = stream_payload
                        if callable(stream_activity_callback):
                            stream_activity_callback(
                                event_type=str(stream_payload.get("type") or "").strip().lower(),
                                saw_reasoning=False,
                            )
                        piece = self.extract_gemini_native_text(stream_payload)
                        usage = stream_payload.get("usageMetadata") or usage
                        for candidate in stream_payload.get("candidates") or []:
                            if isinstance(candidate, dict):
                                finish_reason = candidate.get("finishReason") or finish_reason
                                finish_message = candidate.get("finishMessage") or finish_message
                                safety_ratings = candidate.get("safetyRatings") or safety_ratings
                        if not piece:
                            continue
                        chunks.append(piece)
                        full_text += piece
                        stream_chars += len(piece)
                        if callable(should_stop_stream) and should_stop_stream(full_text):
                            break
                        if emit_delta(piece, full_text_value=full_text) is False:
                            break
                finally:
                    cancel_watch_finished.set()
        except urllib.error.HTTPError as error:
            detail = read_http_error_body(error).decode("utf-8", errors="replace")
            error_message = self.build_gemini_native_rejection_message(
                error.code,
                detail,
                payload,
                request_bytes=len(data),
                endpoint=endpoint,
            )
            if error.code in (408, 409, 413, 425, 429, 500, 502, 503, 504):
                raise AITransientError(error_message) from error
            raise AIPermanentError(error_message) from error
        except urllib.error.URLError as error:
            if not bool(cancel_event is not None and cancel_event.is_set()):
                self.raise_url_connection_error("Gemini 原生接口", endpoint, error)
        except (http.client.RemoteDisconnected, ConnectionResetError, TimeoutError) as error:
            if not bool(cancel_event is not None and cancel_event.is_set()):
                raise AITransientError("Gemini 原生接口连接被服务器断开，请稍后重试；如果反复出现，请检查模型权限或令牌状态。") from error
        except (OSError, ValueError) as error:
            if not bool(cancel_event is not None and cancel_event.is_set()):
                raise AITransientError(f"Gemini 原生接口流读取失败：{error}") from error

        emit_delta(force=True)
        content = full_text.strip()
        if content:
            if require_terminal_finish_reason and not str(finish_reason or "").strip():
                raise AIIncompleteStreamError(
                    model=payload.get("model"),
                    content_chars=len(content),
                )
            choice = {
                "message": {"content": content},
                "finish_reason": self.normalize_gemini_native_finish_reason(finish_reason),
                "native_finish_reason": finish_reason,
            }
            if finish_message is not None:
                choice["finish_message"] = finish_message
            if safety_ratings is not None:
                choice["safety_ratings"] = safety_ratings
            response_payload = {"choices": [choice]}
            if usage is not None:
                response_payload["usage"] = usage
            if isinstance(last_payload, dict) and last_payload.get("modelVersion"):
                response_payload["model"] = last_payload.get("modelVersion")
            return response_payload

        if finish_reason:
            choice = {
                "message": {"content": ""},
                "finish_reason": self.normalize_gemini_native_finish_reason(finish_reason),
                "native_finish_reason": finish_reason,
            }
            if finish_message is not None:
                choice["finish_message"] = finish_message
            if safety_ratings is not None:
                choice["safety_ratings"] = safety_ratings
            response_payload = {"choices": [choice]}
            if usage is not None:
                response_payload["usage"] = usage
            if isinstance(last_payload, dict) and last_payload.get("modelVersion"):
                response_payload["model"] = last_payload.get("modelVersion")
            return response_payload

        body = "\n".join(raw_lines).strip()
        try:
            parsed = json.loads(body) if body else {}
        except json.JSONDecodeError as error:
            excerpt = body.replace("\n", " ")[:180]
            raise AITransientError(f"Gemini 原生接口没有返回可展示的实时正文：{excerpt or 'empty response'}") from error
        converted = self.convert_gemini_native_response(parsed)
        if self.extract_text(converted):
            return converted
        raise AITransientError("Gemini 原生接口返回流式响应但没有正文内容。")

    def claude_native_messages_headers(self, provider, *, accept):
        """Build authenticated New API / Anthropic Messages headers.

        The official gateway accepts the same customer API key on this route,
        but the native protocol deliberately uses ``x-api-key`` rather than
        the OpenAI-compatible Bearer header.  Keeping it in one helper makes
        it impossible for a native request to accidentally send both forms.
        """

        api_key = self.provider_api_key_for_header(provider)
        return {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
            "Accept": accept,
            "User-Agent": "CineFlow-Pro/1.0",
            "Connection": "close",
        }

    def get_claude_native_model_info(self, provider, model, timeout=None):
        """Read one native Anthropic ModelInfo document, or return unknown.

        This lookup is only a capability hint and must never make a generation
        request fail or retry.  It therefore has no body and intentionally
        fails closed for malformed responses, non-success statuses, invalid
        credentials, TLS/network failures, and every other ordinary error.
        """

        try:
            endpoint = self.get_claude_native_model_info_endpoint(provider, model)
            if not endpoint:
                return None
            request = urllib.request.Request(
                endpoint,
                headers=self.claude_native_messages_headers(
                    provider,
                    accept="application/json",
                ),
                method="GET",
            )
            with open_verified_url(
                request,
                timeout=self.get_request_timeout(timeout),
            ) as response:
                status = getattr(response, "status", None)
                if status is None:
                    getcode = getattr(response, "getcode", None)
                    status = getcode() if callable(getcode) else None
                if not isinstance(status, int) or not 200 <= status < 300:
                    return None
                body = response.read().decode("utf-8")
            parsed = json.loads(body)
            # Anthropic ModelInfo has a required ``id``.  Some compatible
            # proxies return a 2xx JSON error envelope instead of an HTTP
            # error; do not let that mapping masquerade as a capability answer.
            if not isinstance(parsed, dict) or not str(parsed.get("id") or "").strip():
                return None
            return parsed
        except urllib.error.HTTPError as error:
            # Models discovery is deliberately fail-closed and diagnostic-free,
            # but HTTPError still owns an unread response body.  Close it so a
            # rejected read-only capability probe cannot leak a handle before
            # the subsequent one-shot Messages request.
            try:
                error.close()
            except Exception:
                pass
            return None
        except Exception:
            return None

    @staticmethod
    def _claude_native_pre_generation_http_error(status_code, message):
        """Attach transport-only proof that no Messages response began.

        A native HTTP error is received before a completion body or SSE event.
        Keeping that fact on the exception lets the payload layer distinguish a
        safe request-validation fallback from a potentially billable response
        that merely lacks visible text.
        """

        error = AIPermanentError(message)
        error.http_status_code = int(status_code or 0)
        error.claude_native_pre_generation = True
        error.claude_native_response_started = False
        return error

    def post_claude_native_json(self, endpoint, payload, provider, timeout=None):
        """POST one native Anthropic Messages completion through New API."""

        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        timeout = self.get_request_timeout(timeout)
        request = urllib.request.Request(
            endpoint,
            data=data,
            headers=self.claude_native_messages_headers(provider, accept="application/json"),
            method="POST",
        )
        try:
            with open_verified_url(request, timeout=timeout) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            detail = read_http_error_body(error).decode("utf-8", errors="replace")
            message = self.error_message_extractor(detail)
            error_message = f"Claude 原生接口返回 {error.code}：{message}"
            if error.code in (408, 409, 413, 425, 429, 500, 502, 503, 504):
                raise AITransientError(error_message) from error
            raise self._claude_native_pre_generation_http_error(
                error.code,
                error_message,
            ) from error
        except urllib.error.URLError as error:
            self.raise_url_connection_error("Claude 原生接口", endpoint, error)
        except (http.client.RemoteDisconnected, ConnectionResetError, TimeoutError) as error:
            raise AITransientError("Claude 原生接口连接被服务器断开，请稍后重试；如果反复出现，请检查模型权限或令牌状态。") from error
        try:
            return json.loads(body)
        except json.JSONDecodeError as error:
            excerpt = (body or "").strip().replace("\n", " ")[:180]
            if is_claude_model(payload.get("model"), provider):
                # A 2xx native completion body was returned but cannot expose
                # a customer-visible response.  It may already be billable;
                # preserve the non-retryable Claude signal instead of letting
                # AIManager issue a second paid request.
                raise AINoVisibleTextError(
                    model=payload.get("model"),
                    max_tokens=_payload_declared_max_tokens(payload),
                ) from error
            raise AITransientError(f"Claude 原生接口返回非 JSON 响应：{excerpt or 'empty response'}") from error

    def post_claude_native_stream(
        self,
        endpoint,
        payload,
        provider,
        timeout=None,
        on_delta=None,
        should_stop_stream=None,
        stream_activity_callback=None,
        emit_immediately=False,
        cancel_event=None,
        first_visible_text_timeout=None,
        require_terminal_finish_reason=False,
    ):
        """Stream native Messages events through the common visible-text gate."""

        return self.post_chat_stream(
            endpoint,
            payload,
            provider,
            timeout=timeout,
            on_delta=on_delta,
            should_stop_stream=should_stop_stream,
            stream_activity_callback=stream_activity_callback,
            emit_immediately=emit_immediately,
            cancel_event=cancel_event,
            first_visible_text_timeout=first_visible_text_timeout,
            require_terminal_finish_reason=require_terminal_finish_reason,
            request_headers=self.claude_native_messages_headers(
                provider,
                accept="text/event-stream, application/json",
            ),
            error_label="Claude 原生接口",
            mark_claude_native_pre_generation_error=True,
        )

    def post_json(self, endpoint, payload, provider, timeout=None):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._validate_shuying_gemini_inline_wire_payload(payload, provider, data)
        timeout = self.get_request_timeout(timeout)
        api_key = self.provider_api_key_for_header(provider)
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "CineFlow-Pro/1.0",
            "Connection": "close",
        }
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        response_max_tokens = payload.get(
            "max_tokens",
            payload.get("max_output_tokens", payload.get("max_completion_tokens")),
        )
        try:
            reused_body = self._post_json_over_reused_connection(
                endpoint,
                data,
                timeout,
                headers=headers,
                error_label="AI 接口",
            )
        except (AIPermanentError, AITransientError):
            raise
        except Exception as error:
            if is_certificate_verification_error(error):
                raise AIPermanentError(build_certificate_verification_message(endpoint, error)) from error
            raise AITransientError(f"AI 接口连接失败：{error}") from error
        if reused_body is not None:
            parsed_sse = self.parse_sse_chat_response(
                reused_body,
                model=payload.get("model"),
                provider=provider,
                max_tokens=response_max_tokens,
            )
            if parsed_sse is not None:
                return parsed_sse
            try:
                parsed_body = json.loads(reused_body)
            except json.JSONDecodeError as error:
                excerpt = (reused_body or "").strip().replace("\n", " ")[:180]
                if is_claude_model(payload.get("model"), provider):
                    raise AINoVisibleTextError(
                        model=payload.get("model"),
                        max_tokens=_payload_declared_max_tokens(payload),
                    ) from error
                message = f"AI 接口返回空内容或非 JSON 响应：{excerpt or 'empty response'}"
                raise AITransientError(message) from error
            if is_claude_model(payload.get("model"), provider) and not isinstance(parsed_body, dict):
                raise AINoVisibleTextError(
                    model=payload.get("model"),
                    max_tokens=_payload_declared_max_tokens(payload),
                )
            return parsed_body
        request = urllib.request.Request(
            endpoint,
            data=data,
            headers=headers,
            method="POST",
        )
        try:
            with open_verified_url(request, timeout=timeout) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            detail = read_http_error_body(error).decode("utf-8", errors="replace")
            message = self.error_message_extractor(detail)
            error_message = f"AI 接口返回 {error.code}：{message}"
            if error.code in (408, 409, 413, 425, 429, 500, 502, 503, 504):
                raise AITransientError(error_message) from error
            raise AIPermanentError(error_message) from error
        except urllib.error.URLError as error:
            self.raise_url_connection_error("AI 接口", endpoint, error)
        except TimeoutError as error:
            raise AITransientError(
                f"AI 接口请求等待超时（本地时限 {timeout} 秒），请检查聚合网关上游响应速度。"
            ) from error
        except (http.client.RemoteDisconnected, ConnectionResetError) as error:
            raise AITransientError("AI 聚合网关连接被服务器断开，请稍后重试；如果反复出现，请检查内部网关配置、模型权限或令牌状态。") from error
        parsed_sse = self.parse_sse_chat_response(
            body,
            model=payload.get("model"),
            provider=provider,
            max_tokens=response_max_tokens,
        )
        if parsed_sse is not None:
            return parsed_sse
        try:
            parsed_body = json.loads(body)
        except json.JSONDecodeError as error:
            excerpt = (body or "").strip().replace("\n", " ")[:180]
            if is_claude_model(payload.get("model"), provider):
                raise AINoVisibleTextError(
                    model=payload.get("model"),
                    max_tokens=_payload_declared_max_tokens(payload),
                ) from error
            message = f"AI 接口返回空内容或非 JSON 响应：{excerpt or 'empty response'}"
            raise AITransientError(message) from error
        if is_claude_model(payload.get("model"), provider) and not isinstance(parsed_body, dict):
            raise AINoVisibleTextError(
                model=payload.get("model"),
                max_tokens=_payload_declared_max_tokens(payload),
            )
        return parsed_body

    def post_chat_stream(
        self,
        endpoint,
        payload,
        provider,
        timeout=None,
        on_delta=None,
        on_stream_event=None,
        should_stop_stream=None,
        stream_activity_callback=None,
        emit_immediately=False,
        cancel_event=None,
        first_visible_text_timeout=None,
        stream_total_timeout=None,
        request_headers=None,
        error_label="AI 接口",
        mark_claude_native_pre_generation_error=False,
        require_terminal_finish_reason=False,
    ):
        payload = dict(payload or {})
        payload["stream"] = True
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._validate_shuying_gemini_inline_wire_payload(payload, provider, data)
        request_timeout = self.get_request_timeout(timeout)
        try:
            first_visible_text_timeout = max(0.0, float(first_visible_text_timeout or 0.0))
        except (TypeError, ValueError):
            first_visible_text_timeout = 0.0
        try:
            stream_total_timeout = max(0.0, float(stream_total_timeout or 0.0))
        except (TypeError, ValueError):
            stream_total_timeout = 0.0
        # Anthropic can stream a thinking block for longer than the caller's
        # first-visible-text window before it opens the text block.  Keep the
        # normal transport timeout on the socket so that a valid thinking
        # stream is not cut off before its first ``text_delta`` arrives.
        if stream_total_timeout > 0:
            timeout = (
                stream_total_timeout
                if request_timeout is None
                else min(request_timeout, stream_total_timeout)
            )
        else:
            timeout = request_timeout
        if request_headers is None:
            api_key = self.provider_api_key_for_header(provider)
            request_headers = {
                "Content-Type": "application/json",
                "Accept": "text/event-stream, application/json",
                "User-Agent": "CineFlow-Pro/1.0",
                "Connection": "close",
            }
            if api_key:
                request_headers["Authorization"] = f"Bearer {api_key}"
        request = urllib.request.Request(
            endpoint,
            data=data,
            headers=dict(request_headers),
            method="POST",
        )
        chunks = []
        full_text = ""
        raw_lines = []
        usage = None
        last_payload = None
        finish_metadata = {}
        reasoning_chunks = []
        tool_call_parts = {}
        saw_reasoning = False
        saw_visible_text = False
        stream_started = time.monotonic()
        sse_event_count = 0
        sse_event_types = set()
        pending_event_type = ""
        stream_chars = 0
        last_emit_at = 0.0
        last_emit_chars = 0

        def merge_fragment(current, incoming):
            current = str(current or "")
            incoming = str(incoming or "")
            if not incoming or incoming == current or current.endswith(incoming):
                return current
            if incoming.startswith(current):
                return incoming
            return current + incoming

        def emit_stream_event(event):
            if not callable(on_stream_event):
                return True
            return on_stream_event(dict(event or {})) is not False

        def merge_tool_call_delta(delta):
            choice_index = delta.get("choice_index", 0)
            call_index = delta.get("index", 0)
            key = (str(choice_index), str(call_index))
            current = tool_call_parts.setdefault(
                key,
                {"id": "", "name": "", "arguments": ""},
            )
            for field in ("id", "name", "arguments"):
                current[field] = merge_fragment(current.get(field), delta.get(field))

        def emit_delta(piece="", force=False, full_text_value=None):
            nonlocal last_emit_at, last_emit_chars
            if not on_delta or not chunks:
                return True
            now = time.monotonic()
            if (
                not emit_immediately
                and not force
                and now - last_emit_at < 0.18
                and stream_chars - last_emit_chars < 260
            ):
                return True
            last_emit_at = now
            last_emit_chars = stream_chars
            return on_delta(piece, full_text if full_text_value is None else full_text_value) is not False

        def raise_if_first_visible_text_timed_out():
            if (
                first_visible_text_timeout > 0
                and not saw_visible_text
                and not saw_reasoning
                and time.monotonic() - stream_started >= first_visible_text_timeout
            ):
                raise AIVisibleTextTimeoutError(
                    model=payload.get("model"),
                    deadline_seconds=first_visible_text_timeout,
                    elapsed_seconds=time.monotonic() - stream_started,
                    event_count=sse_event_count,
                    event_types=sorted(sse_event_types),
                    saw_reasoning=saw_reasoning,
                )

        def raise_if_stream_total_timed_out():
            if stream_total_timeout <= 0:
                return
            elapsed = time.monotonic() - stream_started
            if elapsed >= stream_total_timeout:
                raise AITransientError(
                    f"模型流式请求超过 {stream_total_timeout:.1f} 秒仍未完成，已关闭连接；未自动重试。"
                )

        try:
            with open_verified_url(request, timeout=timeout) as response:
                cancel_watch_finished = close_response_when_cancelled(cancel_event, response)
                try:
                    for raw_line in response:
                        raise_if_stream_total_timed_out()
                        line = raw_line.decode("utf-8", errors="replace").strip()
                        if not line:
                            pending_event_type = ""
                            raise_if_first_visible_text_timed_out()
                            continue
                        if line.startswith("event:"):
                            pending_event_type = line[6:].strip()
                            continue
                        if not line.startswith("data:"):
                            raw_lines.append(line)
                            raise_if_first_visible_text_timed_out()
                            continue
                        payload_text = line[5:].strip()
                        if payload_text == "[DONE]":
                            break
                        if not payload_text:
                            continue
                        try:
                            stream_payload = json.loads(payload_text)
                        except json.JSONDecodeError:
                            raise_if_first_visible_text_timed_out()
                            continue
                        stream_payload = self.sse_payload_with_event_type(stream_payload, pending_event_type)
                        stream_error_message = self.sse_chat_payload_error_message(stream_payload)
                        if stream_error_message:
                            stream_error = AIPermanentError(
                                f"{error_label} SSE 流式响应错误：{stream_error_message}"
                            )
                            if mark_claude_native_pre_generation_error:
                                stream_error.claude_native_response_started = True
                                stream_error.claude_native_sse_started = True
                            raise stream_error
                        last_payload = stream_payload
                        if isinstance(stream_payload, dict) and stream_payload.get("usage"):
                            usage = stream_payload.get("usage")
                        if isinstance(stream_payload, dict):
                            sse_event_count += 1
                            event_type = str(stream_payload.get("type") or "").strip().lower()
                            if event_type:
                                sse_event_types.add(event_type)
                            finish_metadata.update(self.extract_sse_chat_payload_finish_metadata(stream_payload))
                            event_has_reasoning = self.sse_chat_payload_has_reasoning(stream_payload)
                            saw_reasoning = saw_reasoning or event_has_reasoning
                            if callable(stream_activity_callback):
                                stream_activity_callback(
                                    event_type=event_type,
                                    saw_reasoning=event_has_reasoning,
                                )
                        reasoning_piece = self.extract_sse_chat_payload_reasoning_delta(stream_payload)
                        if reasoning_piece:
                            reasoning_chunks.append(reasoning_piece)
                            if not emit_stream_event({"type": "reasoning_delta", "delta": reasoning_piece}):
                                break
                        stream_stopped = False
                        for tool_delta in self.extract_sse_chat_payload_tool_call_deltas(stream_payload):
                            merge_tool_call_delta(tool_delta)
                            if not emit_stream_event({"type": "tool_call_delta", **tool_delta}):
                                stream_stopped = True
                                break
                        if stream_stopped:
                            break
                        piece = self.extract_sse_chat_payload_delta(stream_payload)
                        if isinstance(piece, str) and piece.strip():
                            saw_visible_text = True
                        raise_if_first_visible_text_timed_out()
                        if not piece:
                            continue
                        chunks.append(piece)
                        full_text += piece
                        stream_chars += len(piece)
                        raise_if_stream_total_timed_out()
                        if callable(should_stop_stream) and should_stop_stream(full_text):
                            break
                        if emit_delta(piece, full_text_value=full_text) is False:
                            break
                    raise_if_stream_total_timed_out()
                finally:
                    cancel_watch_finished.set()
        except AINoVisibleTextError:
            raise
        except urllib.error.HTTPError as error:
            detail = read_http_error_body(error).decode("utf-8", errors="replace")
            message = self.error_message_extractor(detail)
            error_message = f"{error_label}返回 {error.code}：{message}"
            if error.code in (408, 409, 413, 425, 429, 500, 502, 503, 504):
                raise AITransientError(error_message) from error
            if mark_claude_native_pre_generation_error:
                raise self._claude_native_pre_generation_http_error(
                    error.code,
                    error_message,
                ) from error
            raise AIPermanentError(error_message) from error
        except urllib.error.URLError as error:
            if not bool(cancel_event is not None and cancel_event.is_set()):
                raise_if_stream_total_timed_out()
                if (
                    first_visible_text_timeout > 0
                    and not saw_visible_text
                    and not saw_reasoning
                    and time.monotonic() - stream_started >= first_visible_text_timeout
                ):
                    raise AIVisibleTextTimeoutError(
                        model=payload.get("model"),
                        deadline_seconds=first_visible_text_timeout,
                        elapsed_seconds=time.monotonic() - stream_started,
                        event_count=sse_event_count,
                        event_types=sorted(sse_event_types),
                        saw_reasoning=saw_reasoning,
                    ) from error
                self.raise_url_connection_error(error_label, endpoint, error)
        except (http.client.RemoteDisconnected, ConnectionResetError, TimeoutError) as error:
            if not bool(cancel_event is not None and cancel_event.is_set()):
                raise_if_stream_total_timed_out()
                if (
                    first_visible_text_timeout > 0
                    and not saw_visible_text
                    and not saw_reasoning
                    and time.monotonic() - stream_started >= first_visible_text_timeout
                ):
                    raise AIVisibleTextTimeoutError(
                        model=payload.get("model"),
                        deadline_seconds=first_visible_text_timeout,
                        elapsed_seconds=time.monotonic() - stream_started,
                        event_count=sse_event_count,
                        event_types=sorted(sse_event_types),
                        saw_reasoning=saw_reasoning,
                    ) from error
                raise AITransientError(f"{error_label}连接被服务器断开，请稍后重试；如果反复出现，请检查模型权限或令牌状态。") from error
        except (OSError, ValueError) as error:
            if not bool(cancel_event is not None and cancel_event.is_set()):
                raise AITransientError(f"{error_label}流读取失败：{error}") from error

        emit_delta(force=True)
        content = full_text.strip()
        tool_calls = [
            {
                "id": call.get("id") or f"call_{index + 1}",
                "type": "function",
                "function": {
                    "name": call.get("name") or "",
                    "arguments": call.get("arguments") or "",
                },
            }
            for index, call in enumerate(tool_call_parts.values())
        ]
        if content or tool_calls:
            finish_reason = str(finish_metadata.get("finish_reason") or "").strip()
            if require_terminal_finish_reason and not finish_reason:
                if self.stream_content_satisfies_declared_json_schema(content, payload):
                    finish_reason = "content_complete"
                    finish_metadata["finish_reason"] = finish_reason
                else:
                    raise AIIncompleteStreamError(
                        model=payload.get("model"),
                        content_chars=len(content),
                    )
            message = {"content": content or None}
            if reasoning_chunks:
                message["reasoning_content"] = "".join(reasoning_chunks)
            if tool_calls:
                message["tool_calls"] = tool_calls
            choice = {"message": message}
            if finish_metadata.get("finish_reason") is not None:
                choice["finish_reason"] = finish_metadata.get("finish_reason")
            for key in ("finish_details", "native_finish_reason", "safety_ratings"):
                if finish_metadata.get(key) is not None:
                    choice[key] = finish_metadata.get(key)
            response_payload = {"choices": [choice]}
            if usage is not None:
                response_payload["usage"] = usage
            elif finish_metadata.get("usage") is not None:
                response_payload["usage"] = finish_metadata.get("usage")
            if isinstance(last_payload, dict):
                for key in ("id", "model", "object", "created"):
                    if key in last_payload:
                        response_payload[key] = last_payload.get(key)
            for key in ("id", "model", "object", "created"):
                if key in finish_metadata and key not in response_payload:
                    response_payload[key] = finish_metadata.get(key)
            return response_payload

        body = "\n".join(raw_lines).strip()
        finish_reason = str(finish_metadata.get("finish_reason") or "").strip().lower()
        usage_metadata = usage if isinstance(usage, dict) else finish_metadata.get("usage")
        if body:
            parsed_sse = self.parse_sse_chat_response(
                body,
                model=payload.get("model"),
                provider=provider,
                max_tokens=payload.get(
                    "max_tokens",
                    payload.get("max_output_tokens", payload.get("max_completion_tokens")),
                ),
            )
            if parsed_sse is not None:
                return parsed_sse
            try:
                parsed_body = json.loads(body)
            except json.JSONDecodeError as error:
                excerpt = body.replace("\n", " ")[:180]
                if is_claude_model(payload.get("model"), provider):
                    raise AINoVisibleTextError(
                        model=payload.get("model"),
                        finish_reason=finish_reason,
                        usage=usage_metadata if isinstance(usage_metadata, dict) else {},
                        elapsed_seconds=time.monotonic() - stream_started,
                        event_count=sse_event_count,
                        event_types=sorted(sse_event_types),
                        saw_reasoning=saw_reasoning,
                        max_tokens=_payload_declared_max_tokens(payload),
                    ) from error
                message = f"AI 接口没有返回可展示的实时正文：{excerpt or 'empty response'}"
                raise AITransientError(message) from error
            if is_claude_model(payload.get("model"), provider) and not isinstance(parsed_body, dict):
                raise AINoVisibleTextError(
                    model=payload.get("model"),
                    finish_reason=finish_reason,
                    usage=usage_metadata if isinstance(usage_metadata, dict) else {},
                    elapsed_seconds=time.monotonic() - stream_started,
                    event_count=sse_event_count,
                    event_types=sorted(sse_event_types),
                    saw_reasoning=saw_reasoning,
                    max_tokens=_payload_declared_max_tokens(payload),
                )
            return parsed_body
        if (
            saw_reasoning
            and finish_reason in {"length", "max_tokens", "max_output_tokens", "max_completion_tokens"}
        ):
            raise AIReasoningBudgetExhaustedError(
                model=payload.get("model"),
                finish_reason=finish_reason,
                usage=usage_metadata if isinstance(usage_metadata, dict) else {},
                max_tokens=payload.get(
                    "max_tokens",
                    payload.get("max_output_tokens", payload.get("max_completion_tokens")),
                ),
            )
        raise AINoVisibleTextError(
            model=payload.get("model"),
            finish_reason=finish_reason,
            usage=usage_metadata if isinstance(usage_metadata, dict) else {},
            elapsed_seconds=time.monotonic() - stream_started,
            event_count=sse_event_count,
            event_types=sorted(sse_event_types),
            saw_reasoning=saw_reasoning,
            max_tokens=_payload_declared_max_tokens(payload),
        )

    def get_json(self, endpoint, provider):
        timeout = self.get_request_timeout()
        api_key = self.provider_api_key_for_header(provider)
        headers = {
            "Accept": "application/json",
            "User-Agent": "CineFlow-Pro/1.0",
            "Connection": "close",
        }
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        request = urllib.request.Request(
            endpoint,
            headers=headers,
            method="GET",
        )
        try:
            with open_verified_url(request, timeout=timeout) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            detail = read_http_error_body(error).decode("utf-8", errors="replace")
            message = self.error_message_extractor(detail)
            error_message = f"AI 接口返回 {error.code}：{message}"
            if error.code in (408, 409, 413, 425, 429, 500, 502, 503, 504):
                raise AITransientError(error_message) from error
            raise AIPermanentError(error_message) from error
        except urllib.error.URLError as error:
            self.raise_url_connection_error("AI 接口", endpoint, error)
        except (http.client.RemoteDisconnected, ConnectionResetError, TimeoutError) as error:
            raise AITransientError("AI 聚合网关连接被服务器断开，请稍后重试；如果反复出现，请检查内部网关配置、模型权限或令牌状态。") from error
        if not body.strip():
            return {}
        return json.loads(body)
