# -*- coding: utf-8 -*-
"""Upload worker for queued data feedback public learning cards."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any

from shuying_app.features.data_feedback import cloud_learning_deps as deps
from shuying_app.services.tls_context import read_http_error_body


class DataFeedbackCloudLearningUploadMixin:
    def try_upload_data_feedback_cloud_learning_queue(self):
        if getattr(self, "_data_feedback_cloud_learning_uploading", False):
            return False
        self._data_feedback_cloud_learning_uploading = True
        try:
            queue = self.load_data_feedback_cloud_learning_queue()
            pending = [item for item in queue.get("pending", []) if isinstance(item, dict)]
            if not pending:
                return True
            config = self.get_public_learning_upload_config()
            if not config.get("enabled"):
                return False
            original_batch = pending[:deps.CLOUD_LEARNING_MAX_BATCH]
            batch = [self.enrich_data_feedback_cloud_learning_payload(dict(item)) for item in original_batch]
            request_payload = {
                "version": 2,
                "client": "shuying_desktop",
                "event": "data_feedback_public_learning_batch",
                "sent_at": datetime.now().isoformat(timespec="seconds"),
                "cards": batch,
            }
            response = self.post_public_learning_json(config, deps.CLOUD_LEARNING_ENDPOINT, request_payload)
            if not isinstance(response, dict) or not response.get("ok"):
                raise RuntimeError("learning server returned non-ok response")

            failed_indexes = set()
            for error in response.get("errors") or []:
                if isinstance(error, dict):
                    try:
                        failed_indexes.add(int(error.get("index")))
                    except (TypeError, ValueError):
                        pass

            uploaded = list(queue.get("uploaded_digests") or [])
            uploaded_set = set(uploaded)
            sent_digests = set()
            retry_items = []
            for index, item in enumerate(original_batch):
                digest = str(item.get("script_digest") or item.get("sample_id") or item.get("cardId") or "").strip()
                if index in failed_indexes:
                    retry = dict(item)
                    retry["last_upload_error"] = "server_item_error"
                    retry_items.append(retry)
                    continue
                if digest:
                    sent_digests.add(digest)
                    if digest not in uploaded_set:
                        uploaded.append(digest)
                        uploaded_set.add(digest)

            remaining = [
                item for item in pending[len(original_batch):]
                if str(item.get("script_digest") or item.get("sample_id") or item.get("cardId") or "").strip() not in sent_digests
            ]
            queue["pending"] = retry_items + remaining
            queue["uploaded_digests"] = uploaded[-300:]
            self.save_data_feedback_cloud_learning_queue(queue)
            self._append_data_feedback_cloud_log(f"公共学习增强同步完成：{len(sent_digests)} 条。")
            return True
        except Exception as error:
            self._append_data_feedback_cloud_log(f"公共学习增强暂未同步，已保留队列等待下次自动补传：{error}", level="WARN")
            return False
        finally:
            self._data_feedback_cloud_learning_uploading = False

    def get_public_learning_upload_config(self) -> dict[str, Any]:
        raw = deps.load_public_learning_config()
        raw = raw if isinstance(raw, dict) else {}
        base_url = (
            os.environ.get("SHUYING_PUBLIC_LEARNING_BASE_URL")
            or raw.get("baseUrl")
            or raw.get("base_url")
            or deps.CLOUD_LEARNING_BASE_URL
        )
        token = (
            os.environ.get("SHUYING_PUBLIC_LEARNING_TOKEN")
            or raw.get("clientToken")
            or raw.get("client_token")
            or raw.get("token")
            or ""
        )
        status = deps.load_license_status() if deps.optional_dep("load_license_status") else {}
        status = deps.normalize_license_status(status) if deps.optional_dep("normalize_license_status") else status
        status = status if isinstance(status, dict) else {}
        auth_token = str(status.get("access_token") or "").strip()
        device_id = str(deps.get_local_device_id() if deps.optional_dep("get_local_device_id") else "").strip()
        authenticated_device = bool(
            auth_token
            and status.get("logged_in")
            and status.get("subscription_active")
            and status.get("device_authorized")
            and device_id
        )
        return {
            "enabled": bool(str(token or "").strip()) or authenticated_device,
            "baseUrl": str(base_url or deps.CLOUD_LEARNING_BASE_URL).strip().rstrip("/"),
            "token": str(token or "").strip(),
            "authToken": auth_token if authenticated_device else "",
            "deviceId": device_id if authenticated_device else "",
            "timeout": int(raw.get("timeoutSeconds") or deps.CLOUD_LEARNING_TIMEOUT_SECONDS),
        }

    def exchange_public_learning_upload_token(self, config: dict[str, Any]) -> str:
        auth_token = str(config.get("authToken") or "").strip()
        device_id = str(config.get("deviceId") or "").strip()
        if not auth_token or not device_id:
            raise RuntimeError("请先登录有效会员账号并完成当前设备授权")
        base_url = str(config.get("baseUrl") or deps.CLOUD_LEARNING_BASE_URL).rstrip("/")
        request = urllib.request.Request(
            base_url + deps.CLOUD_LEARNING_TOKEN_ENDPOINT,
            data=b"{}",
            method="POST",
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json; charset=utf-8",
                "Authorization": f"Bearer {auth_token}",
                "X-ShuYing-Device-ID": device_id,
                "User-Agent": "ShuYingAI-PC public-learning/2.1",
            },
        )
        try:
            with urllib.request.urlopen(
                request,
                timeout=max(3, int(config.get("timeout") or deps.CLOUD_LEARNING_TIMEOUT_SECONDS)),
            ) as response:
                payload = json.loads(response.read().decode("utf-8", errors="replace") or "{}")
        except urllib.error.HTTPError as error:
            detail = read_http_error_body(error).decode("utf-8", errors="replace")[:240]
            raise RuntimeError(f"上传授权失败 HTTP {error.code}: {detail}") from error
        token = str(payload.get("access_token") or "").strip() if isinstance(payload, dict) else ""
        if (
            not token
            or str(payload.get("token_type") or "").casefold() != "bearer"
            or str(payload.get("scope") or "") != "cards:write"
        ):
            raise RuntimeError("学习库返回了无效的短期上传凭证")
        return token

    def post_public_learning_json(self, config: dict[str, Any], endpoint: str, payload: dict[str, Any]) -> Any:
        base_url = str(config.get("baseUrl") or deps.CLOUD_LEARNING_BASE_URL).rstrip("/")
        path = endpoint if str(endpoint).startswith("/") else f"/{endpoint}"
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": "ShuYingAI-PC public-learning/2.1",
        }
        static_token = str(config.get("token") or "").strip()
        if static_token:
            headers["X-ShuYing-Token"] = static_token
        else:
            headers["Authorization"] = f"Bearer {self.exchange_public_learning_upload_token(config)}"
        request = urllib.request.Request(
            base_url + path,
            data=body,
            method="POST",
            headers=headers,
        )
        try:
            with urllib.request.urlopen(request, timeout=max(3, int(config.get("timeout") or deps.CLOUD_LEARNING_TIMEOUT_SECONDS))) as response:
                response_body = response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as error:
            detail = read_http_error_body(error).decode("utf-8", errors="replace")[:240]
            raise RuntimeError(f"HTTP {error.code}: {detail}") from error
        return json.loads(response_body or "{}")
