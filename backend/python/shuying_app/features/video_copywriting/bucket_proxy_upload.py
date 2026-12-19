# -*- coding: utf-8 -*-
"""Video copywriting bucket proxy upload helpers."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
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


def configure_bucket_proxy_upload_dependencies(**deps):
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


class VideoCopywritingBucketProxyUploadMixin:
    def upload_bucket_proxy_file(self, client, bucket_name, key, path, content_type="application/octet-stream"):
        tos_module = get_tos_module()
        if tos_module is None:
            raise RuntimeError("当前环境未安装 tos SDK")
        client.put_object_from_file(bucket_name, key, str(path), content_type=content_type)
        output = client.pre_signed_url(
            tos_module.HttpMethodType.Http_Method_Get,
            bucket_name,
            key,
            expires=BUCKET_PROXY_URL_EXPIRES_SECONDS,
        )
        return getattr(output, "signed_url", "") or ""

    def upload_bucket_proxy_file_with_retry(self, client, bucket_name, key, path, content_type="application/octet-stream", task_id=None):
        return self.run_bucket_proxy_operation_with_retry(
            "上传桶文件",
            lambda: self.upload_bucket_proxy_file(client, bucket_name, key, path, content_type),
            task_id=task_id,
        )

    def upload_bucket_proxy_json(self, client, bucket_name, key, payload):
        tos_module = get_tos_module()
        if tos_module is None:
            raise RuntimeError("当前环境未安装 tos SDK")
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        client.put_object(bucket_name, key, content=data, content_type="application/json; charset=utf-8")
        output = client.pre_signed_url(
            tos_module.HttpMethodType.Http_Method_Get,
            bucket_name,
            key,
            expires=BUCKET_PROXY_URL_EXPIRES_SECONDS,
        )
        return getattr(output, "signed_url", "") or ""

    def upload_bucket_proxy_json_with_retry(self, client, bucket_name, key, payload, task_id=None):
        return self.run_bucket_proxy_operation_with_retry(
            "上传manifest",
            lambda: self.upload_bucket_proxy_json(client, bucket_name, key, payload),
            task_id=task_id,
        )
