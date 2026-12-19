# -*- coding: utf-8 -*-
"""Bucket proxy and object-storage defaults."""

from __future__ import annotations

VOLCENGINE_STORAGE_CONSOLE_URL = "https://console.volcengine.com/tos"
BUCKET_PROXY_REGION_OPTIONS = (
    ("华北2（北京）", "cn-beijing"),
    ("华东2（上海）", "cn-shanghai"),
    ("华南1（广州）", "cn-guangzhou"),
    ("中国香港", "cn-hongkong"),
)
BUCKET_PROXY_REGION_LABEL_TO_ID = dict(BUCKET_PROXY_REGION_OPTIONS)
BUCKET_PROXY_URL_EXPIRES_SECONDS = 7 * 24 * 3600
BUCKET_PROXY_CACHE_VERSION = "tos-evidence-cache-v4-story-bucket"
BUCKET_PROXY_CACHE_MIN_TTL_SECONDS = 6 * 60 * 60
BUCKET_PROXY_OBJECT_PREFIX = "shuying"
BUCKET_PROXY_RETRY_ATTEMPTS = 3
BUCKET_PROXY_RETRY_BASE_DELAY_SECONDS = 0.8
