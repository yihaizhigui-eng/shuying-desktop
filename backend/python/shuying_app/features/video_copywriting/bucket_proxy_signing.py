# -*- coding: utf-8 -*-
"""Video copywriting bucket proxy signing and readiness probes."""

from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from shuying_app.services.tls_context import open_verified_url

_deps = {}
BASE_DIR = Path(".")
BUCKET_PROXY_CACHE_MIN_TTL_SECONDS = 600
BUCKET_PROXY_CACHE_VERSION = ""
BUCKET_PROXY_OBJECT_PREFIX = "video_copywriting"
BUCKET_PROXY_REGION_OPTIONS = ()
BUCKET_PROXY_RETRY_ATTEMPTS = 3
BUCKET_PROXY_RETRY_BASE_DELAY_SECONDS = 1.5
BUCKET_PROXY_URL_EXPIRES_SECONDS = 3600


def configure_bucket_proxy_signing_dependencies(**deps):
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


class VideoCopywritingBucketProxySigningMixin:
    def presign_bucket_proxy_object(self, client, bucket_name, key):
        tos_module = get_tos_module()
        if tos_module is None:
            raise RuntimeError("当前环境未安装 tos SDK")
        output = client.pre_signed_url(
            tos_module.HttpMethodType.Http_Method_Get,
            bucket_name,
            key,
            expires=BUCKET_PROXY_URL_EXPIRES_SECONDS,
        )
        return getattr(output, "signed_url", "") or ""

    def presign_bucket_proxy_object_with_retry(self, client, bucket_name, key, task_id=None):
        return self.run_bucket_proxy_operation_with_retry(
            "刷新签名",
            lambda: self.presign_bucket_proxy_object(client, bucket_name, key),
            task_id=task_id,
        )

    def bucket_proxy_object_exists(self, client, bucket_name, key):
        head_object = getattr(client, "head_object", None)
        if not callable(head_object):
            return False
        try:
            head_object(bucket_name, key)
            return True
        except Exception:
            return False


    def probe_video_copywriting_bucket_url_get_ready(self, url, timeout=4):
        url = str(url or "").strip()
        if not url:
            return False, "空URL"
        try:
            request = urllib.request.Request(url, method="GET", headers={"User-Agent": "ShuYingAI/1.0"})
            with open_verified_url(request, timeout=timeout) as response:
                status = int(getattr(response, "status", 200) or 200)
                if status >= 400:
                    return False, f"GET HTTP {status}"
                response.read(64)
        except urllib.error.HTTPError as error:
            error.close()
            return False, f"GET HTTP {getattr(error, 'code', '') or error.__class__.__name__}"
        except Exception as error:
            return False, f"GET {redact_ai_secret(str(error) or error.__class__.__name__)[:100]}"
        return True, ""
