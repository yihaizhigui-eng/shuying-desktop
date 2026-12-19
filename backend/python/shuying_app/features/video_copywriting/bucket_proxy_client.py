# -*- coding: utf-8 -*-
"""Video copywriting bucket proxy TOS client helpers."""

from __future__ import annotations

import hashlib
import re
import time
import uuid
from pathlib import Path

_deps = {}
BASE_DIR = Path(".")
BUCKET_PROXY_CACHE_MIN_TTL_SECONDS = 600
BUCKET_PROXY_CACHE_VERSION = ""
BUCKET_PROXY_OBJECT_PREFIX = "video_copywriting"
BUCKET_PROXY_REGION_OPTIONS = ()
BUCKET_PROXY_RETRY_ATTEMPTS = 3
BUCKET_PROXY_RETRY_BASE_DELAY_SECONDS = 1.5
BUCKET_PROXY_URL_EXPIRES_SECONDS = 3600


def configure_bucket_proxy_client_dependencies(**deps):
    global BASE_DIR, BUCKET_PROXY_CACHE_MIN_TTL_SECONDS, BUCKET_PROXY_CACHE_VERSION, BUCKET_PROXY_OBJECT_PREFIX, BUCKET_PROXY_REGION_OPTIONS, BUCKET_PROXY_RETRY_ATTEMPTS, BUCKET_PROXY_RETRY_BASE_DELAY_SECONDS, BUCKET_PROXY_URL_EXPIRES_SECONDS
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    BUCKET_PROXY_CACHE_MIN_TTL_SECONDS = deps.get("BUCKET_PROXY_CACHE_MIN_TTL_SECONDS", BUCKET_PROXY_CACHE_MIN_TTL_SECONDS)
    BUCKET_PROXY_CACHE_VERSION = deps.get("BUCKET_PROXY_CACHE_VERSION", BUCKET_PROXY_CACHE_VERSION)
    BUCKET_PROXY_OBJECT_PREFIX = deps.get("BUCKET_PROXY_OBJECT_PREFIX", BUCKET_PROXY_OBJECT_PREFIX)
    BUCKET_PROXY_REGION_OPTIONS = deps.get("BUCKET_PROXY_REGION_OPTIONS", BUCKET_PROXY_REGION_OPTIONS)
    BUCKET_PROXY_RETRY_ATTEMPTS = deps.get("BUCKET_PROXY_RETRY_ATTEMPTS", BUCKET_PROXY_RETRY_ATTEMPTS)
    BUCKET_PROXY_RETRY_BASE_DELAY_SECONDS = deps.get("BUCKET_PROXY_RETRY_BASE_DELAY_SECONDS", BUCKET_PROXY_RETRY_BASE_DELAY_SECONDS)
    BUCKET_PROXY_URL_EXPIRES_SECONDS = deps.get("BUCKET_PROXY_URL_EXPIRES_SECONDS", BUCKET_PROXY_URL_EXPIRES_SECONDS)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting bucket proxy dependency not configured: {name}")
    return value



def expand_bucket_proxy_text_candidates(*args, **kwargs):
    return _dep("expand_bucket_proxy_text_candidates")(*args, **kwargs)


def format_bucket_proxy_error_summary(*args, **kwargs):
    return _dep("format_bucket_proxy_error_summary")(*args, **kwargs)


def get_tos_module(*args, **kwargs):
    return _dep("get_tos_module")(*args, **kwargs)


def normalize_bucket_proxy_settings(*args, **kwargs):
    return _dep("normalize_bucket_proxy_settings")(*args, **kwargs)


def normalize_ai_base_url(*args, **kwargs):
    return _dep("normalize_ai_base_url")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


def split_internal_model_options(*args, **kwargs):
    return _dep("split_internal_model_options")(*args, **kwargs)


class VideoCopywritingBucketProxyClientMixin:
    def get_bucket_proxy_effective_settings(self):
        settings = normalize_bucket_proxy_settings(getattr(self, "bucket_proxy_settings", {}) or {})
        if not settings.get("enabled"):
            return {}
        return settings

    def get_bucket_proxy_endpoint(self, settings):
        region_id = str((settings or {}).get("region_id") or "").strip()
        if not region_id:
            return ""
        return f"tos-{region_id}.volces.com"

    def create_bucket_proxy_tos_client(self, settings, access_key=None, secret_key=None, region_id=None):
        tos_module = get_tos_module()
        if tos_module is None:
            return None
        active_settings = dict(settings or {})
        if access_key is not None:
            active_settings["access_key"] = access_key
        if secret_key is not None:
            active_settings["secret_key"] = secret_key
        if region_id is not None:
            active_settings["region_id"] = region_id
        endpoint = self.get_bucket_proxy_endpoint(active_settings)
        if not endpoint:
            return None
        return tos_module.TosClientV2(
            str(active_settings.get("access_key") or ""),
            str(active_settings.get("secret_key") or ""),
            endpoint,
            str(active_settings.get("region_id") or ""),
            request_timeout=30,
            connection_time=10,
        )

    def iter_bucket_proxy_credential_pairs(self, settings):
        access_candidates = expand_bucket_proxy_text_candidates((settings or {}).get("access_key"))
        secret_candidates = expand_bucket_proxy_text_candidates((settings or {}).get("secret_key"))
        seen = set()
        for access_key in access_candidates:
            for secret_key in secret_candidates:
                pair = (access_key, secret_key)
                if pair in seen:
                    continue
                seen.add(pair)
                yield pair

    def iter_bucket_proxy_region_ids(self, settings):
        seen = set()
        current_region_id = str((settings or {}).get("region_id") or "").strip()
        if current_region_id:
            seen.add(current_region_id)
            yield current_region_id
        for _region_label, region_id in BUCKET_PROXY_REGION_OPTIONS:
            if region_id in seen:
                continue
            seen.add(region_id)
            yield region_id

    def probe_bucket_proxy_tos_client(self, client, bucket_name, probe_key):
        tos_module = get_tos_module()
        if tos_module is None:
            raise RuntimeError("当前环境未安装 tos SDK")
        client.put_object(bucket_name, probe_key, content=b"ok", content_type="text/plain; charset=utf-8")
        try:
            client.delete_object(bucket_name, probe_key)
        except Exception:
            pass
        return True

    def resolve_bucket_proxy_tos_client(self, settings):
        bucket_name = str((settings or {}).get("bucket_name") or "").strip()
        if not bucket_name:
            return None, None, RuntimeError("存储桶名称为空")
        tos_module = get_tos_module()
        if tos_module is None:
            return None, None, RuntimeError("当前环境未安装 tos SDK")
        probe_key = f"_shuying_system/_probe/{uuid.uuid4().hex}.txt"
        last_error = None
        for region_id in self.iter_bucket_proxy_region_ids(settings):
            for access_key, secret_key in self.iter_bucket_proxy_credential_pairs(settings):
                client = self.create_bucket_proxy_tos_client(
                    settings,
                    access_key=access_key,
                    secret_key=secret_key,
                    region_id=region_id,
                )
                if client is None:
                    continue
                try:
                    self.probe_bucket_proxy_tos_client(client, bucket_name, probe_key)
                except Exception as error:
                    last_error = error
                    continue
                resolved = dict(normalize_bucket_proxy_settings(settings))
                resolved["access_key"] = access_key
                resolved["secret_key"] = secret_key
                resolved["region_id"] = region_id
                for region_label, candidate_region_id in BUCKET_PROXY_REGION_OPTIONS:
                    if candidate_region_id == region_id:
                        resolved["region"] = region_label
                        break
                return client, resolved, None
        if last_error is None:
            last_error = RuntimeError("桶代理预检失败")
        return None, None, last_error

    def build_video_copywriting_bucket_prefix(self, video_path):
        prefix = self.sanitize_video_copywriting_bucket_path_segment(BUCKET_PROXY_OBJECT_PREFIX, limit=48)
        digest_builder = getattr(self, "build_video_copywriting_video_cache_digest", None)
        digest = ""
        if callable(digest_builder):
            try:
                digest = str(digest_builder(video_path) or "").strip()
            except Exception:
                digest = ""
        if not digest:
            path = Path(str(video_path or ""))
            try:
                stat = path.stat()
                source = f"{path.resolve()}|{stat.st_size}|{getattr(stat, 'st_mtime_ns', int(stat.st_mtime * 1000000000))}"
            except OSError:
                source = str(path)
            digest = hashlib.sha1(source.encode("utf-8", errors="ignore")).hexdigest()[:24]
        return f"{prefix}/{digest[:24]}".strip("/")

    def sanitize_video_copywriting_bucket_path_segment(self, text, limit=72):
        text = str(text or "").strip()
        if not text:
            return "video"
        chars = []
        for char in text:
            if char.isalnum() or char in {"-", "_", "."} or "\u4e00" <= char <= "\u9fff":
                chars.append(char)
            else:
                chars.append("_")
        cleaned = re.sub(r"_+", "_", "".join(chars)).strip("._-")
        return cleaned[: max(int(limit or 72), 8)].strip("._-") or "video"


    def run_bucket_proxy_operation_with_retry(self, description, operation, task_id=None, attempts=BUCKET_PROXY_RETRY_ATTEMPTS):
        attempts = max(1, int(attempts or 1))
        last_error = None
        for attempt in range(1, attempts + 1):
            if task_id is not None and task_id != getattr(self, "video_copywriting_task_id", None):
                raise RuntimeError("全感知识别任务已取消。")
            try:
                return operation()
            except Exception as error:
                last_error = error
                message = redact_ai_secret(format_bucket_proxy_error_summary(error))
                if attempt >= attempts:
                    break
                self.append_backend_log(f"桶证据包{description}失败，第 {attempt}/{attempts} 次：{message}，准备重试。", level="WARN")
                self.append_video_copywriting_backend_progress(
                    "桶证据包",
                    getattr(self, "backend_live_progress_target_ratio", 0.0),
                    f"{description}失败，正在重试 {attempt + 1}/{attempts} | {message[:70]}",
                    task_id=task_id,
                    force=True,
                    level="WARN",
                    task_key=f"bucket-retry-{description}-{attempt}",
                )
                time.sleep(BUCKET_PROXY_RETRY_BASE_DELAY_SECONDS * attempt)
        raise last_error or RuntimeError(f"桶证据包{description}失败")

    def resolve_bucket_proxy_tos_client_with_retry(self, settings, task_id=None, attempts=BUCKET_PROXY_RETRY_ATTEMPTS):
        attempts = max(1, int(attempts or 1))
        last_error = None
        for attempt in range(1, attempts + 1):
            if task_id is not None and task_id != getattr(self, "video_copywriting_task_id", None):
                return None, None, RuntimeError("全感知识别任务已取消。")
            client, resolved_settings, error = self.resolve_bucket_proxy_tos_client(settings)
            if client is not None and resolved_settings is not None:
                return client, resolved_settings, None
            last_error = error or RuntimeError("桶代理预检失败")
            if attempt < attempts:
                summary = redact_ai_secret(format_bucket_proxy_error_summary(last_error))
                self.append_backend_log(f"桶证据包预检失败，第 {attempt}/{attempts} 次：{summary}，准备重试。", level="WARN")
                self.append_video_copywriting_backend_progress(
                    "桶证据包",
                    getattr(self, "backend_live_progress_target_ratio", 0.0),
                    f"预检失败，正在重试 {attempt + 1}/{attempts} | {summary[:70]}",
                    task_id=task_id,
                    force=True,
                    level="WARN",
                    task_key=f"bucket-probe-retry-{attempt}",
                )
                time.sleep(BUCKET_PROXY_RETRY_BASE_DELAY_SECONDS * attempt)
        return None, None, last_error or RuntimeError("桶代理预检失败")
