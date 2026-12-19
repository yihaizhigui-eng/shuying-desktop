# -*- coding: utf-8 -*-
"""Video copywriting bucket proxy client, cache, signing, and AI route helpers."""

from __future__ import annotations

from pathlib import Path

from shuying_app.features.video_copywriting.bucket_proxy_client import (
    VideoCopywritingBucketProxyClientMixin,
    configure_bucket_proxy_client_dependencies,
)
from shuying_app.features.video_copywriting.bucket_proxy_upload import (
    VideoCopywritingBucketProxyUploadMixin,
    configure_bucket_proxy_upload_dependencies,
)
from shuying_app.features.video_copywriting.bucket_proxy_cache import (
    VideoCopywritingBucketProxyCacheMixin,
    configure_bucket_proxy_cache_dependencies,
)
from shuying_app.features.video_copywriting.bucket_proxy_signing import (
    VideoCopywritingBucketProxySigningMixin,
    configure_bucket_proxy_signing_dependencies,
)
from shuying_app.features.video_copywriting.bucket_proxy_routes import (
    VideoCopywritingBucketProxyRoutesMixin,
    configure_bucket_proxy_routes_dependencies,
)

_deps = {}
BASE_DIR = Path(".")
BUCKET_PROXY_CACHE_MIN_TTL_SECONDS = 600
BUCKET_PROXY_CACHE_VERSION = ""
BUCKET_PROXY_OBJECT_PREFIX = "video_copywriting"
BUCKET_PROXY_REGION_OPTIONS = ()
BUCKET_PROXY_RETRY_ATTEMPTS = 3
BUCKET_PROXY_RETRY_BASE_DELAY_SECONDS = 1.5
BUCKET_PROXY_URL_EXPIRES_SECONDS = 3600


def configure_video_copywriting_bucket_proxy_dependencies(**deps):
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
    configure_bucket_proxy_client_dependencies(**deps)
    configure_bucket_proxy_upload_dependencies(**deps)
    configure_bucket_proxy_cache_dependencies(**deps)
    configure_bucket_proxy_signing_dependencies(**deps)
    configure_bucket_proxy_routes_dependencies(**deps)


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


class VideoCopywritingBucketProxyMixin(
    VideoCopywritingBucketProxyRoutesMixin,
    VideoCopywritingBucketProxySigningMixin,
    VideoCopywritingBucketProxyCacheMixin,
    VideoCopywritingBucketProxyUploadMixin,
    VideoCopywritingBucketProxyClientMixin,
):
    pass
